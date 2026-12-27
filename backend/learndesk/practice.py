"""练习提交、历史和进度变更。"""
import json
from .models import Question, Answer, SUBJECTIVE_TYPES
from .store import DraftConflict, dumps, now, uid, empty_progress


def points(question):
    return [{'index': index, 'text': line} for index, line in enumerate(question['reference'].splitlines())
            if line.strip() and not line.strip().startswith('【')]


def answer_valid(question, answer):
    if question['question_type'] == 'case_analysis':
        allowed = {part['id'] for part in question.get('parts', [])}
        if not set(answer.get('parts', {})) <= allowed:
            raise ValueError('案例答案包含不存在的小问')
        if not any(value.strip() for value in answer.get('parts', {}).values()):
            raise ValueError('请至少回答一个案例小问')
    elif question['question_type'] in SUBJECTIVE_TYPES:
        if not answer['text'].strip():
            raise ValueError('请先输入答案')
    else:
        selected = answer['choices']
        allowed = ['true', 'false'] if question['question_type'] == 'true_false' else [o['id'] for o in question['options']]
        if not selected or len(selected) != len(set(selected)) or any(x not in allowed for x in selected):
            raise ValueError('请选择有效且不重复的选项')
        if question['question_type'] != 'multiple_choice' and len(selected) != 1:
            raise ValueError('本题只能选择一个答案')


def submit(store, request):
    with store.transaction(request.generation) as db:
        existing = db.execute('SELECT data FROM attempts WHERE id=?', (request.submission_id,)).fetchone()
        if existing:
            previous = json.loads(existing[0])
            if (previous['question_id'] != request.question_id or Answer.model_validate(previous['answer']) != request.answer or
                    previous.get('peeked', False) != request.peeked):
                raise ValueError('提交标识已用于另一份答案，请重新载入')
            return previous
        question = store.question(db, request.question_id)
        answer = request.answer.model_dump()
        answer_valid(question, answer)
        progress = store.progress(db, request.question_id)
        if (request.expected_revision not in (None, progress['revision']) or
                request.revision < progress['revision'] or request.revision <= progress['committed_revision'] or
                request.revision == progress['revision'] and
                (request.answer != Answer.model_validate(progress['draft']) or request.peeked != progress['peeked'])):
            raise DraftConflict()
        previous = None
        if progress.get('last_id'):
            row = db.execute('SELECT data FROM attempts WHERE id=?', (progress['last_id'],)).fetchone()
            previous = json.loads(row[0]) if row else None
        attempt = {'id': request.submission_id, 'question_id': question['id'], 'submitted_at': now(),
                   'question_snapshot': question, 'answer': answer, 'peeked': request.peeked,
                   'mastery': None, 'mastery_source': None, 'missed_points': [],
                   'previous_missed_points': previous.get('missed_points', []) if previous else [],
                   'evaluation': None, 'origin': 'learndesk', 'revision': request.revision}
        if question['question_type'] not in SUBJECTIVE_TYPES:
            selected, expected = set(answer['choices']), set(question['correct'])
            correct = selected == expected
            rating = 'mastered' if correct else 'learning' if selected < expected else 'unknown'
            if request.peeked and rating == 'mastered':
                rating = 'learning'
            attempt.update(mastery=rating, mastery_source='objective',
                           evaluation={'correct': correct, 'mastery': rating, 'kind': 'objective',
                                       'summary': '答案完全正确' if correct else '有漏选，未选错' if selected < expected else '答案有误'})
        db.execute('INSERT INTO attempts VALUES(?,?,?,?)', (attempt['id'], question['id'], attempt['submitted_at'], dumps(attempt)))
        progress.update(draft=answer, revision=request.revision, committed_revision=request.revision,
                        editing=False, peeked=request.peeked, reveal=True, last_id=attempt['id'],
                        mastery=attempt['mastery'], mastery_source=attempt['mastery_source'])
        store.put_progress(db, question['id'], progress)
        return attempt


def attempt_list(store, question_id=None, bank_id=None):
    with store.transaction() as db:
        sql = 'SELECT data FROM attempts'
        args = ()
        if question_id:
            sql += ' WHERE question_id=?'
            args = (question_id,)
        elif bank_id:
            sql += ' WHERE question_id IN (SELECT id FROM questions WHERE bank_id=?)'
            args = (bank_id,)
        sql += ' ORDER BY submitted_at DESC,rowid DESC'
        return [json.loads(row[0]) for row in db.execute(sql, args)]


def rate(store, attempt_id, request):
    with store.transaction(request.generation) as db:
        row = db.execute('SELECT data FROM attempts WHERE id=?', (attempt_id,)).fetchone()
        if not row:
            raise ValueError('作答记录不存在')
        attempt = json.loads(row[0])
        attempt.update(mastery=request.mastery, mastery_source='manual')
        db.execute('UPDATE attempts SET data=? WHERE id=?', (dumps(attempt), attempt_id))
        progress = store.progress(db, attempt['question_id'])
        if progress['last_id'] == attempt_id:
            progress.update(mastery=request.mastery, mastery_source='manual')
            store.put_progress(db, attempt['question_id'], progress)
        return attempt


def mark_missed(store, attempt_id, request):
    with store.transaction(request.generation) as db:
        row = db.execute('SELECT data FROM attempts WHERE id=?', (attempt_id,)).fetchone()
        if not row:
            raise ValueError('作答记录不存在')
        attempt = json.loads(row[0])
        allowed = {point['index'] for point in points(attempt['question_snapshot'])}
        if len(set(request.points)) != len(request.points) or not set(request.points) <= allowed:
            raise ValueError('漏项索引无效')
        attempt['missed_points'] = sorted(request.points)
        db.execute('UPDATE attempts SET data=? WHERE id=?', (dumps(attempt), attempt_id))
        return attempt


def repeat(store, request):
    with store.transaction(request.generation) as db:
        for question_id in request.ids:
            store.question(db, question_id)
            progress = store.progress(db, question_id)
            progress.update(draft={'text': '', 'choices': []}, editing=True, peeked=False, reveal=False,
                            revision=progress['revision'] + 1)
            # 复练将旧草稿确认到本次修订，故障恢复不得复活旧草稿。
            progress['committed_revision'] = progress['revision']
            store.put_progress(db, question_id, progress)


def clear_records(store, request):
    with store.transaction(request.generation) as db:
        from .review import clear_questions
        for question_id in request.ids:
            store.question(db, question_id)
            old = store.progress(db, question_id)
            db.execute('DELETE FROM attempts WHERE question_id=?', (question_id,))
            progress = empty_progress()
            progress['revision'] = old['revision'] + 1
            progress['committed_revision'] = progress['revision']
            store.put_progress(db, question_id, progress)
        clear_questions(db, request.ids)
        for row in db.execute('SELECT bank_id,data FROM sessions').fetchall():
            session = json.loads(row['data'])
            session['round_submitted'] = [key for key in session.get('round_submitted', []) if key not in request.ids]
            db.execute('UPDATE sessions SET data=? WHERE bank_id=?', (dumps(session), row['bank_id']))


def save_question(store, request):
    question = request.question
    question.require_answer()
    with store.transaction(request.generation) as db:
        if not db.execute('SELECT 1 FROM banks WHERE id=?', (question.bank_id,)).fetchone():
            raise ValueError('请选择有效题库')
        if question.source_id:
            for row in db.execute('SELECT id,data FROM questions WHERE bank_id=? AND id<>?', (question.bank_id, question.id)):
                if json.loads(row['data']).get('source_id') == question.source_id:
                    raise ValueError('本题库中已有题目使用这个来源编号')
        if question.id:
            previous = store.question(db, question.id)
            progress = store.progress(db, question.id)
            old_parts = {p['id'] for p in previous.get('parts', [])}
            new_parts = {p.id for p in question.parts}
            structure_changed = previous['question_type'] != question.question_type or not old_parts <= new_parts
            draft = progress['draft']
            has_draft = bool(draft['text'].strip() or draft['choices'] or any(v.strip() for v in draft.get('parts', {}).values()))
            if structure_changed and progress['editing'] and has_draft:
                raise ValueError('本题有未提交草稿，请先提交或明确重练后，再改变题型或移除案例小问；现有草稿已保留')
            if structure_changed and progress['editing']:
                progress['draft'] = {'text': '', 'choices': [], 'parts': {}}
                progress['revision'] += 1
                progress['committed_revision'] = progress['revision']
                store.put_progress(db, question.id, progress)
            if question.id.startswith('legacy:') and question.source_id != previous['source_id']:
                raise ValueError('原始题目来源编号固定，不能修改')
            if previous['bank_id'] != question.bank_id:
                raise ValueError('不能将已有题目移动到其他题库')
            if previous['version'] != question.version:
                raise ValueError('题目已被修改，请重新载入后编辑')
            question.version += 1
            db.execute('UPDATE questions SET data=? WHERE id=?', (dumps(question.model_dump()), question.id))
        else:
            question.id = uid()
            position = db.execute('SELECT COALESCE(MAX(position),0)+1 FROM questions WHERE bank_id=?', (question.bank_id,)).fetchone()[0]
            db.execute('INSERT INTO questions VALUES(?,?,?,?)', (question.id, question.bank_id, dumps(question.model_dump()), position))
        return question.model_dump()


def save_session(store, request):
    session = request.session
    with store.transaction(request.generation) as db:
        available = {row[0] for row in db.execute('SELECT id FROM questions WHERE bank_id=?', (session.bank_id,))}
        if len(session.queue) != len(set(session.queue)) or not set(session.queue) <= available:
            raise ValueError('练习队列包含重复或未知题目')
        if session.queue and session.index >= len(session.queue):
            raise ValueError('练习位置超出范围')
        if not set(session.prepared_ids + session.round_submitted) <= set(session.queue):
            raise ValueError('复练状态不属于本轮题目')
        db.execute('INSERT INTO sessions VALUES(?,?) ON CONFLICT(bank_id) DO UPDATE SET data=excluded.data', (session.bank_id, dumps(session.model_dump())))
        store.set_meta(db, 'selected_bank', session.bank_id)
    return session.model_dump()
