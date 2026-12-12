"""独立教师问答状态机：持久化后推进，迟到音频和评阅不能改变新状态。"""
import json
import re
import sqlite3
import threading
import time

from . import teacher_models as m, teacher_store as data
from .jobs import Cancelled
from .speech_models import SpeechStart
from .store import now, uid

COMMAND = re.compile(r'(回答完毕|老师暂停|老师重读|老师跳过)[\s，。,.!?！？]*$')
TERMINAL_PLAYBACK = ('done', 'stopped', 'failed')


class Teacher:
    def __init__(self, store, jobs, ai, speech, tts):
        self.store, self.jobs, self.ai, self.speech, self.tts = store, jobs, ai, speech, tts
        self.lock = threading.RLock()
        self._session = None
        self._draining = None
        self._drained_at = None
        self._closing = threading.Event()
        self.speech.teacher_context_validator = self.validate_speech_context
        self.speech.before_start = self.before_speech_start
        self._thread = threading.Thread(target=self._watch, name='teacher-controller', daemon=True)
        self._thread.start()

    def preview(self, request):
        return data.preview(self.store, request)

    def create(self, request):
        with self.lock:
            return data.create_round(self.store, request)

    def list(self, bank_id=''):
        return data.list_rounds(self.store, bank_id)

    def detail(self, round_id):
        return data.detail(self.store, round_id)

    def poll(self, round_id, request):
        with self.lock:
            with self.store.transaction(request.generation) as db:
                data.get_round(db, round_id)
            if self._session and self._session['round_id'] == round_id and self._session['generation'] == request.generation:
                self._session['last_poll'] = time.monotonic()
            return self.detail(round_id)

    def draft(self, round_id, request):
        with self.lock:
            data.save_draft(self.store, round_id, request)
            return self.detail(round_id)

    def _ready(self):
        if self._closing.is_set():
            raise ValueError('应用退出尚未完成，请重试退出并重新打开后继续背诵')
        missing = [name for name, status in (('语音识别', self.speech.status()),
                                              ('AI 评阅', self.ai.status()), ('语音朗读', self.tts.status()))
                   if not status['ready']]
        if missing:
            raise ValueError('请先启用并等待就绪：' + '、'.join(missing))

    def _new_session(self, round_id, generation, item):
        session = dict(round_id=round_id, generation=generation, item_id=item['id'],
                       answer_epoch=item['answer_epoch'], turn_id=uid(), speech_revision=item['revision'],
                       last_poll=time.monotonic(), speech_id=None, playback_id=None, job_id=None,
                       baseline='', command='', after_playback=None, pending=None)
        self._session = session
        return session

    def _persist_phase(self, session, phase, message):
        with self.store.transaction(session['generation']) as db:
            value = data.get_round(db, session['round_id'])
            value.update(phase=phase, message=message)
            data.put_round(db, value)

    def _assert_start(self, db, round_id):
        if data.active_exam(db):
            raise ValueError('进行中的考试优先，请先完成考试')
        for key, raw in db.execute('SELECT id,data FROM teacher_rounds'):
            if key != round_id and json.loads(raw)['status'] == 'active':
                raise ValueError('已有进行中的教师轮次，请先暂停或结束该轮次')

    def start(self, round_id, request):
        with self.lock:
            self._ready()
            if self._session:
                if self._session['round_id'] == round_id:
                    return self.detail(round_id)
                raise ValueError('已有进行中的教师轮次，请先暂停')
            self._check_microphone_free()
            with self.store.transaction(request.generation) as db:
                self._assert_start(db, round_id)
                value, item = data.current(db, round_id)
                value.update(status='active', phase='speaking', message='教师正在准备读题')
                data.put_round(db, value)
            session = self._new_session(round_id, request.generation, item)
            try:
                self._schedule(session, 'question')
            except Exception:
                self._pause_locked(round_id, request.generation, '朗读未能开始，请检查模型后继续')
                raise
            return self.detail(round_id)

    def resume(self, round_id, request):
        return self.start(round_id, request)

    def _drained(self):
        if self._draining:
            state = self.tts.poll(self._draining)
            if state['status'] not in TERMINAL_PLAYBACK:
                return False
            if self._drained_at is None:
                self._drained_at = time.monotonic()
            if time.monotonic() - self._drained_at < .3:
                return False
            self._draining = None
            self._drained_at = None
        return True

    def _schedule(self, session, action):
        if not self._drained():
            session['pending'] = action
            self._persist_phase(session, 'speaking', '正在停止上一段朗读，请稍候')
            return
        session['pending'] = None
        if action == 'question':
            self._read_question(session)
        elif action == 'listen':
            self._listen(session)
        elif action == 'feedback':
            with self.store.transaction(session['generation']) as db:
                value = data.get_round(db, session['round_id'])
            session['playback_id'] = self.tts.speak(session['feedback_text'], value['voice'], value['speed'])
            session['mark_material'] = None
        elif action == 'complete':
            self._persist_phase(session, 'completed', '本轮背诵已完成')
            self._session = None

    def _read_question(self, session):
        with self.store.transaction(session['generation']) as db:
            value, item = data.current(db, session['round_id'])
            session.update(item_id=item['id'], answer_epoch=item['answer_epoch'], turn_id=uid())
            include_material = bool(item['material'] and item['question_id'] not in value['material_read'])
            text = ('案例材料。' + item['material'] + '\n现在请回答。' if include_material else '') + item['prompt']
            value.update(phase='speaking', message='教师正在读题，麦克风已关闭')
            data.put_round(db, value)
        session['mark_material'] = item['question_id'] if include_material else None
        session['after_playback'] = 'listen'
        session['playback_id'] = self.tts.speak(text, value['voice'], value['speed'])

    def _listen(self, session):
        self._ready()
        with self.store.transaction(session['generation']) as db:
            self._assert_start(db, session['round_id'])
            value, item = data.current(db, session['round_id'])
            value.update(status='active', phase='listening', message='现在请回答；说“回答完毕”开始核对')
            data.put_round(db, value)
        session.update(item_id=item['id'], answer_epoch=item['answer_epoch'], turn_id=uid(),
                       baseline=item['draft'], speech_revision=item['revision'], command='', finalized_revision=-1)
        request = SpeechStart(generation=session['generation'], mode='teacher', question_id=item['question_id'],
                              part_id=item['part_id'], teacher_round_id=session['round_id'], teacher_item_id=item['id'],
                              teacher_turn_id=session['turn_id'], teacher_revision=session['speech_revision'])
        recording = self.speech.start(request)
        session['speech_id'] = recording['session_id']
        if recording['status'] == 'failed':
            raise ValueError(recording['message'] or '麦克风未能启动')

    def validate_speech_context(self, context):
        # 识别尾音线程也会调用本方法，不能等待主控制锁（暂停正在等尾音）。
        session = self._session
        if not session or (context.generation, context.teacher_round_id, context.teacher_item_id,
                           context.teacher_turn_id, context.teacher_revision) != (
                session['generation'], session['round_id'], session['item_id'], session['turn_id'], session['speech_revision']):
            raise ValueError('教师会话已改变，迟到语音未写入新答案')
        if not self.store.lock.acquire(timeout=.1):
            raise ValueError('学习数据暂时忙碌，收音已停止，请稍后继续')
        try:
            with sqlite3.connect(self.store.database, timeout=.1) as db:
                if self.store.maintenance or self.store.meta(db, 'generation') != context.generation:
                    raise ValueError('数据代次已改变，迟到语音未写入新数据')
                value, item = data.current(db, session['round_id'], session['item_id'])
                if (value['status'] != 'active' and not session.get('stopping')) or item['answer_epoch'] != session['answer_epoch'] or data.active_exam(db):
                    raise ValueError('教师问答已暂停或考试开始，收音已停止')
                if context.question_id != item['question_id'] or context.part_id != item['part_id']:
                    raise ValueError('教师录音与当前问题不匹配')
        except sqlite3.Error:
            raise ValueError('学习数据暂时无法读取，收音已停止') from None
        finally:
            self.store.lock.release()

    def _check_microphone_free(self):
        recording_id = self.speech.status().get('session_id')
        if recording_id and self.speech.poll(recording_id)['status'] in ('recording', 'stopping'):
            raise ValueError('其他答题页面仍在收音，请先停止背诵并保存答案')

    def before_speech_start(self, request):
        if request.mode != 'teacher' and self._session:
            raise ValueError('教师问答正在运行，请先暂停教师模式再开始其他背诵')

    def _save_transcript(self, session, recording):
        text = recording.get('text', '')
        if session['command']:
            position = text.rfind(session['command'])
            if position >= 0:
                text = (text[:position] + text[position + len(session['command']):]).strip(' \n，。,.!?！？')
        combined = '\n'.join(part for part in (session['baseline'].strip(), text.strip()) if part)
        with self.store.transaction(session['generation']) as db:
            _, item = data.current(db, session['round_id'], session['item_id'])
        if combined != item['draft']:
            data.save_draft(self.store, session['round_id'], m.TeacherDraft(
                generation=session['generation'], item_id=item['id'], answer_epoch=session['answer_epoch'], revision=item['revision'] + 1, text=combined),
                internal=True, answer_epoch=session['answer_epoch'])

    def _halt(self, session):
        """停止播放优先；尾音保存结束后才使当前身份失效。"""
        failure = None
        if session.get('playback_id'):
            self.tts.stop(session['playback_id'])
            self._draining = session['playback_id']
            self._drained_at = None
            session['playback_id'] = None
        if session.get('speech_id'):
            recording = self.speech.stop(session['speech_id'])
            self._save_transcript(session, recording)
            if recording['status'] == 'stopping':
                failure = '收音尾音尚未处理完，已有文字已保留，请稍后继续'
                session['stopping'] = True
            else:
                session['speech_id'] = None
        if session.get('job_id'):
            self.jobs.cancel(session['job_id'])
        if not failure and self._session is session:
            self._session = None
        return failure

    def _pause_locked(self, round_id, generation, message):
        session = self._session
        failure = self._halt(session) if session and session['round_id'] == round_id else None
        with self.store.transaction(generation) as db:
            value = data.get_round(db, round_id)
            if value['status'] not in ('completed', 'finished'):
                value.update(status='paused', phase='paused', message=failure or message)
                data.put_round(db, value)
        if failure:
            raise ValueError(failure)

    def pause(self, round_id, request):
        with self.lock:
            self._pause_locked(round_id, request.generation, '已暂停，转写文字已保留')
            return self.detail(round_id)

    def pause_all(self, reason='问答已暂停'):
        with self.lock:
            if self._session:
                self._pause_locked(self._session['round_id'], self._session['generation'], reason)

    def replay(self, round_id, request):
        with self.lock:
            self._pause_locked(round_id, request.generation, '正在准备重读')
            return self.start(round_id, request)

    def listen(self, round_id, request):
        with self.lock:
            self._ready()
            self._pause_locked(round_id, request.generation, '正在准备收音')
            self._check_microphone_free()
            with self.store.transaction(request.generation) as db:
                self._assert_start(db, round_id)
                value, item = data.current(db, round_id)
                value.update(status='active', message='正在准备收音')
                data.put_round(db, value)
            session = self._new_session(round_id, request.generation, item)
            try:
                self._schedule(session, 'listen')
            except Exception:
                self._pause_locked(round_id, request.generation, '收音未能开始，请检查模型和麦克风')
                raise
            return self.detail(round_id)

    def restart(self, round_id, request):
        with self.lock:
            self._pause_locked(round_id, request.generation, '本题已重新准备，点击继续后重新回答')
            with self.store.transaction(request.generation) as db:
                _, item = data.current(db, round_id)
                item.update(draft='', revision=item['revision'] + 1, answer_epoch=item['answer_epoch'] + 1, status='pending')
                data.put_item(db, item)
            return self.detail(round_id)

    def skip(self, round_id, request):
        with self.lock:
            running = bool(self._session and self._session['round_id'] == round_id)
            self._pause_locked(round_id, request.generation, '当前小问已跳过')
            with self.store.transaction(request.generation) as db:
                value, item = data.current(db, round_id)
                if item['draft'].strip():
                    self._record(db, item, uid(), item['draft'], None)
                data.advance(db, value, item, 'skipped')
            if running and value['status'] != 'completed':
                return self.start(round_id, request)
            return self.detail(round_id)

    def finish(self, round_id, request):
        with self.lock:
            self._pause_locked(round_id, request.generation, '本轮已结束，历史记录已保留')
            with self.store.transaction(request.generation) as db:
                value = data.get_round(db, round_id)
                if value['status'] != 'completed':
                    value.update(status='finished', phase='paused', finished_at=now())
                    data.put_round(db, value)
            return self.detail(round_id)

    @staticmethod
    def _record(db, item, submission_id, text, replaces_attempt_id):
        previous = data.attempts(db, item['id'])
        effective = [a for a in previous if a['answer_epoch'] == item['answer_epoch'] and not a.get('replaced_by')]
        replaced = next((a for a in effective if a['id'] == replaces_attempt_id), None)
        if replaces_attempt_id and not replaced:
            raise ValueError('要修正的回答不存在、已被替换或已重新作答')
        item['revision'] += 1
        record = m.TeacherAttempt(id=submission_id, item_id=item['id'], answer_epoch=item['answer_epoch'],
                                  revision=item['revision'], kind='correction' if replaced else 'supplement' if effective else 'answer',
                                  text=text.strip(), submitted_at=now(), replaces_attempt_id=replaces_attempt_id).model_dump()
        if replaced:
            replaced['replaced_by'] = record['id']
            data.put_attempt(db, replaced)
        data.put_attempt(db, record)
        item.update(draft=item['draft'] if replaced else '', status='pending')
        data.put_item(db, item)
        return record

    def submit(self, round_id, request):
        with self.lock:
            with self.store.transaction(request.generation) as db:
                existing = db.execute('SELECT item_id FROM teacher_attempts WHERE id=?', (request.submission_id,)).fetchone()
                if existing:
                    item = data.get_item(db, existing[0])
                    if item['round_id'] != round_id or item['id'] != request.item_id:
                        raise ValueError('作答编号已被其他问题使用')
                else:
                    _, original = data.current(db, round_id, request.item_id)
                    if original['answer_epoch'] != request.answer_epoch:
                        raise ValueError('本题已重新作答，旧提交未覆盖新回答')
            if existing:
                return self.detail(round_id)
            session = self._session
            recording = bool(session and session['round_id'] == round_id and session.get('speech_id'))
            self._pause_locked(round_id, request.generation, '回答已保存，正在准备核对')
            with self.store.transaction(request.generation) as db:
                self._assert_start(db, round_id)
                value, item = data.current(db, round_id, request.item_id)
            if not recording and not request.replaces_attempt_id:
                if request.revision < item['revision'] and request.text != item['draft']:
                    raise ValueError('转写内容已改变，请重新核对后提交')
                data.save_draft(self.store, round_id, m.TeacherDraft(generation=request.generation,
                    item_id=item['id'], answer_epoch=request.answer_epoch, revision=max(request.revision, item['revision'] + 1), text=request.text))
            with self.store.transaction(request.generation) as db:
                value, item = data.current(db, round_id, request.item_id)
                text = request.text if request.replaces_attempt_id else item['draft']
                if request.replaces_attempt_id and request.revision < item['revision']:
                    raise ValueError('回答已更新，请重新打开转写修订后再提交')
                if not text.strip():
                    raise ValueError('尚未识别到回答，请继续回答后再核对')
            self._ready()
            with self.store.transaction(request.generation) as db:
                value, item = data.current(db, round_id, request.item_id)
                record = self._record(db, item, request.submission_id, text, request.replaces_attempt_id)
                value.update(status='active', phase='evaluating', message='正在逐项核对回答')
                data.put_round(db, value)
            session = self._new_session(round_id, request.generation, item)
            payload = dict(bank_id=value['bank_id'], round_id=round_id, item_id=item['id'], attempt_id=record['id'],
                           answer_epoch=item['answer_epoch'], revision=item['revision'], turn_id=session['turn_id'],
                           message='正在核对教师回答')
            try:
                session['job_id'] = self.ai.create_job('teacher_evaluation', payload, self._evaluate)
            except Exception:
                self._pause_locked(round_id, request.generation, '评阅未能开始，回答已保存，请修改转写后重评')
                raise
            return self.detail(round_id)

    def _matches(self, session, payload, generation):
        return bool(self._session is session and session and session['generation'] == generation
                    and session['turn_id'] == payload['turn_id'] and session['item_id'] == payload['item_id'])

    def _evaluate(self, context, payload):
        from .teacher_evaluation import evaluate_teacher
        context.ai_run_id = payload['ai_run_id']
        session = self._session
        try:
            with self.store.transaction(context.generation) as db:
                unit = data.get_item(db, payload['item_id'])
                history = [a for a in data.attempts(db, unit['id']) if a['answer_epoch'] == payload['answer_epoch']]
                previous = next((a['evaluation'] for a in reversed(history) if a.get('evaluation') and a['evaluation'].get('valid')), None)
            result = m.TeacherEvaluation.model_validate(evaluate_teacher(self.ai, context, unit, history, previous)).model_dump()
            with self.lock:
                if not self._matches(session, payload, context.generation):
                    raise Cancelled('教师问答位置已改变，未应用迟到评阅')
                with self.ai.result_transaction(context, context.ai_run_id) as db:
                    # 等待数据库锁期间也可能失联，写入通过结果前重新核对租约与考试状态。
                    if time.monotonic() - session['last_poll'] >= 5:
                        raise Cancelled('页面连接已中断，未应用迟到评阅，问答已暂停')
                    if data.active_exam(db):
                        raise Cancelled('进行中的考试优先，教师问答已暂停')
                    value, unit = data.current(db, payload['round_id'], payload['item_id'])
                    if unit['revision'] != payload['revision'] or unit['answer_epoch'] != payload['answer_epoch']:
                        raise Cancelled('回答已修订，未应用旧评阅')
                    attempt = next(a for a in data.attempts(db, unit['id']) if a['id'] == payload['attempt_id'])
                    attempt['evaluation'] = result
                    data.put_attempt(db, attempt)
                    if result['passed']:
                        data.advance(db, value, unit, 'passed')
                    elif not result['valid'] or result['uncertain']:
                        unit['status'] = 'uncertain'
                        data.put_item(db, unit)
                        value.update(status='paused', phase='paused', message=result['summary'] or '评判证据不足，请核对转写后重评')
                        data.put_round(db, value)
                    else:
                        value.update(phase='feedback', message=result['hint'] or '还有要点需要补充，请继续回答')
                        data.put_round(db, value)
                session['job_id'] = None
                if not result['valid'] or result['uncertain']:
                    self._session = None
                    return
                session['after_playback'] = ('complete' if value['status'] == 'completed' else 'question') if result['passed'] else 'listen'
                feedback = ('回答正确，本轮背诵已完成。' if value['status'] == 'completed' else '回答正确，进入下一问。') if result['passed'] else (result['hint'] or '还有要点需要补充，请继续回答。')
                if value['status'] != 'completed':
                    self._persist_phase(session, 'feedback', feedback)
                session['feedback_text'] = feedback
                self._schedule(session, 'feedback')
        except Exception as error:
            with self.lock:
                if self._matches(session, payload, context.generation):
                    self._pause_locked(payload['round_id'], context.generation, str(error))
            raise

    def _tick(self, session):
        if session.get('stopping'):
            recording = self.speech.poll(session['speech_id'])
            self._save_transcript(session, recording)
            if recording['status'] in ('stopped', 'failed'):
                session['speech_id'] = None
                self._session = None
            return
        if time.monotonic() - session['last_poll'] >= 5:
            self._pause_locked(session['round_id'], session['generation'], '页面连接已中断，问答自动暂停')
            return
        self._ready()
        with self.store.transaction(session['generation']) as db:
            if data.active_exam(db):
                raise ValueError('进行中的考试优先，教师问答已暂停')
        if session.get('pending'):
            if self._drained():
                action, session['pending'] = session['pending'], None
                self._schedule(session, action)
            return
        if session.get('playback_id'):
            state = self.tts.poll(session['playback_id'])
            if state['status'] == 'failed':
                raise ValueError(state.get('error') or state.get('message') or '教师朗读失败')
            if state['status'] in ('done', 'stopped'):
                if state['status'] == 'stopped':
                    raise ValueError('教师朗读已停止，请点击继续')
                if not session.get('drained_at'):
                    session['drained_at'] = time.monotonic()
                elif time.monotonic() - session['drained_at'] >= .3:
                    session['playback_id'] = None
                    session['drained_at'] = None
                    if session.get('mark_material'):
                        with self.store.transaction(session['generation']) as db:
                            value = data.get_round(db, session['round_id'])
                            if session['mark_material'] not in value['material_read']:
                                value['material_read'].append(session['mark_material'])
                                data.put_round(db, value)
                        session['mark_material'] = None
                    self._schedule(session, session['after_playback'])
            return
        if session.get('speech_id'):
            recording = self.speech.poll(session['speech_id'])
            command = COMMAND.search(recording.get('finalized_text', ''))
            if command and recording.get('finalized_revision', -1) != session.get('finalized_revision'):
                session['command'] = command.group(1)
                session['finalized_revision'] = recording['finalized_revision']
            self._save_transcript(session, recording)
            if recording['status'] == 'failed':
                raise ValueError(recording.get('message') or '收音已中断，已有文字保留')
            if session['command']:
                request = m.TeacherAction(generation=session['generation'])
                if session['command'] == '回答完毕':
                    with self.store.transaction(session['generation']) as db:
                        unit = data.get_item(db, session['item_id'])
                    self.submit(session['round_id'], m.TeacherSubmission(generation=session['generation'],
                        item_id=unit['id'], answer_epoch=unit['answer_epoch'], revision=max(1, unit['revision']), text=unit['draft'], submission_id=uid()))
                else:
                    {'老师暂停': self.pause, '老师重读': self.replay, '老师跳过': self.skip}[session['command']](session['round_id'], request)
            elif recording['status'] == 'stopped':
                raise ValueError(recording.get('message') or '收音已停止，点击继续后重新回答')

    def _watch(self):
        while not self._closing.wait(.15):
            with self.lock:
                session = self._session
                if not session:
                    continue
                try:
                    self._tick(session)
                except Exception as error:
                    if self._session is session:
                        try:
                            self._pause_locked(session['round_id'], session['generation'], str(error))
                        except Exception:
                            # 保存失败时不推进，也不清空当前会话，下一次暂停仍可重试保存。
                            pass

    def shutdown(self):
        # 与开始操作共用锁，关闭监控后不再允许建立新的问答会话。
        with self.lock:
            self.pause_all('应用正在退出，问答已暂停')
            self._closing.set()
        self._thread.join(2)
        if self._thread.is_alive():
            raise ValueError('教师问答尚未完全停止，请稍后再试')
