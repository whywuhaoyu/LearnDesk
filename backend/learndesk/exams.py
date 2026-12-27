"""独立考试：固定试卷、后台截止时间、草稿修订、封卷及复盘。"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import random
import re

from . import exam_models as m
from .models import Answer, SUBJECTIVE_TYPES, ReviewCreate
from .practice import answer_valid, points
from .store import DraftConflict, atomic_json, dumps, now, uid


def create_tables(db):
    # 不使用 executescript，保证表结构和版本号同属调用方事务。
    for sql in (
        'CREATE TABLE IF NOT EXISTS exam_rounds(id TEXT PRIMARY KEY,bank_id TEXT NOT NULL REFERENCES banks(id),created_at TEXT NOT NULL,data TEXT NOT NULL)',
        'CREATE INDEX IF NOT EXISTS ix_exam_bank ON exam_rounds(bank_id,created_at)',
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_exam_request ON exam_rounds(json_extract(data,'$.request_id'))",
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_exam_active ON exam_rounds((1)) WHERE json_extract(data,'$.status')='active'",
        'CREATE TABLE IF NOT EXISTS exam_items(exam_id TEXT NOT NULL REFERENCES exam_rounds(id),question_id TEXT NOT NULL REFERENCES questions(id),position INTEGER NOT NULL,data TEXT NOT NULL,PRIMARY KEY(exam_id,question_id))',
    ):
        db.execute(sql)


def characters(text):
    return sum(c.isalnum() for c in text)


def estimate(question, timing):
    kind = question['question_type']
    base = {'true_false': 20, 'single_choice': 40, 'multiple_choice': 60,
            'short_answer': 30, 'case_analysis': 60, 'essay': 600}[kind]
    reading = characters(question['title'] + question.get('material', '') +
                         ''.join(p['title'] for p in question.get('parts', [])) +
                         ''.join(o['text'] for o in question.get('options', [])))
    references = []
    if kind == 'short_answer':
        references = points(question)
    elif kind == 'case_analysis':
        references = [p for part in question['parts'] for p in points(part)]
    writing = timing.essay_characters if kind == 'essay' else sum(characters(p['text']) for p in references)
    seconds = base + reading / 5 + 15 * len(references) + writing * 60 / timing.typing_speed
    if kind == 'case_analysis':
        seconds += 20 * len(question['parts'])
    return max(15, math.ceil(seconds * timing.multiplier / 15) * 15)


def filled(answer):
    return bool(answer['text'].strip() or answer['choices'] or any(t.strip() for t in answer.get('parts', {}).values()))


def _round(db, exam_id):
    row = db.execute('SELECT data FROM exam_rounds WHERE id=?', (exam_id,)).fetchone()
    if not row:
        raise ValueError('考试记录不存在')
    return json.loads(row[0])


def _items(db, exam_id):
    return {r['question_id']: json.loads(r['data']) for r in db.execute(
        'SELECT question_id,data FROM exam_items WHERE exam_id=? ORDER BY position', (exam_id,))}


def _put_round(db, value):
    db.execute('UPDATE exam_rounds SET data=? WHERE id=?', (dumps(value), value['id']))


def _put_item(db, exam_id, value):
    db.execute('UPDATE exam_items SET data=? WHERE exam_id=? AND question_id=?',
               (dumps(value), exam_id, value['question_id']))


def _active(db):
    row = db.execute("SELECT id,bank_id FROM exam_rounds WHERE json_extract(data,'$.status')='active'").fetchone()
    return dict(row) if row else None


def _seal(db, value, reason):
    if value['status'] != 'active':
        return
    finished = now()
    if finished >= value['deadline']:
        reason = 'timeout'
    value.update(status='submitted', finish_reason=reason,
                 finished_at=value['deadline'] if reason == 'timeout' else finished)
    for item in _items(db, value['id']).values():
        q, answer = item['question_snapshot'], item['answer']
        if q['question_type'] not in SUBJECTIVE_TYPES:
            selected, expected = set(answer['choices']), set(q['correct'])
            correct = selected == expected
            mastery = 'mastered' if correct else 'learning' if selected and selected < expected else 'unknown'
            item.update(correct=correct, mastery=mastery,
                        evaluation={'summary': '未填写' if not selected else '答案完全正确' if correct else '有漏选，未选错' if selected < expected else '答案有误',
                                    'kind': 'objective', 'correct': correct, 'mastery': mastery})
        _put_item(db, value['id'], item)
    _put_round(db, value)


def _expire(db):
    current = now()
    for row in db.execute("SELECT data FROM exam_rounds WHERE json_extract(data,'$.status')='active'").fetchall():
        value = json.loads(row[0])
        if value['deadline'] <= current:
            _seal(db, value, 'timeout')


def _view(db, value, include_items=True):
    result = deepcopy(value)
    result['server_time'] = now()
    result['items'] = _items(db, value['id']) if include_items and value['status'] != 'prepared' else {}
    if value['status'] == 'active':
        for item in result['items'].values():
            q = item['question_snapshot']
            q.update(reference='', correct=[], explanation='', source=None)
            for part in q.get('parts', []):
                part.update(reference='', explanation='')
    return result


def catalog(store, bank_id):
    with store.transaction() as db:
        _expire(db)
        active = _active(db)
        rows = [_view(db, json.loads(r[0]), False) for r in db.execute(
            'SELECT data FROM exam_rounds WHERE bank_id=? ORDER BY created_at DESC,id DESC', (bank_id,))]
        return {'rounds': rows, 'active_id': active['id'] if active else None,
                'active_bank_id': active['bank_id'] if active else None,
                'config': store.meta(db, 'exam_config:' + bank_id)}


def active_status(store):
    with store.transaction() as db:
        _expire(db)
        return {'generation': store.meta(db, 'generation'), 'exam': _active(db)}


def get(store, exam_id):
    with store.transaction() as db:
        _expire(db)
        return _view(db, _round(db, exam_id))


def _insert(db, config, selected, questions, request_id, previous=None):
    exam_id = uid()
    kind_counts = dict(Counter(q['question_type'] for q in questions))
    chapter_counts = dict(Counter(q['chapter'] for q in questions))
    budgets = {q['id']: estimate(q, config.timing) for q in questions}
    if previous:
        budgets = {qid: item['suggested_seconds'] for qid, item in previous['items'].items()}
    value = m.ExamRound(id=exam_id, bank_id=config.bank_id, paper_id=previous['paper_id'] if previous else exam_id,
                        request_id=request_id, config=config, status='prepared', created_at=now(),
                        selected_chapters=selected, covered_chapters=list(chapter_counts), type_counts=kind_counts,
                        chapter_counts=chapter_counts, queue=[q['id'] for q in questions], total_seconds=sum(budgets.values())).model_dump(exclude={'items', 'server_time'})
    for row in db.execute("SELECT data FROM exam_rounds WHERE bank_id=? AND json_extract(data,'$.status')='prepared'", (config.bank_id,)).fetchall():
        old = json.loads(row[0]); old.update(status='abandoned', finish_reason='replaced', finished_at=now()); _put_round(db, old)
    db.execute('INSERT INTO exam_rounds VALUES(?,?,?,?)', (exam_id, config.bank_id, value['created_at'], dumps(value)))
    for position, q in enumerate(questions):
        item = m.ExamItem(question_id=q['id'], question_snapshot=q, suggested_seconds=budgets[q['id']]).model_dump()
        db.execute('INSERT INTO exam_items VALUES(?,?,?,?)', (exam_id, q['id'], position, dumps(item)))
    return _view(db, value)


def prepare(store, request):
    config = request.config
    with store.transaction(request.generation) as db:
        _expire(db)
        previous = db.execute("SELECT data FROM exam_rounds WHERE json_extract(data,'$.request_id')=?", (request.request_id,)).fetchone()
        if previous:
            value = json.loads(previous[0])
            if value['config'] != config.model_dump():
                raise ValueError('组卷标识已经用于另一份设置')
            return _view(db, value)
        if _active(db):
            raise ValueError('请先完成或结束正在进行的考试')
        if not db.execute('SELECT 1 FROM banks WHERE id=?', (config.bank_id,)).fetchone():
            raise ValueError('题库不存在')
        groups = defaultdict(list)
        for row in db.execute('SELECT data FROM questions WHERE bank_id=?', (config.bank_id,)):
            q = json.loads(row[0])
            if not q['archived'] and q['question_type'] in config.question_types:
                groups[q['chapter']].append(q)
        if config.chapter_mode == 'random':
            if config.chapter_count > len(groups):
                raise ValueError(f'当前题型只有 {len(groups)} 个可用章节，请调整章数')
            selected = random.sample(list(groups), config.chapter_count)
        else:
            selected = config.chapters
            if not selected or not set(selected) <= set(groups):
                raise ValueError('请选择包含当前题型的有效章节')
        pool = [q for chapter in selected for q in groups[chapter]]
        if config.count > len(pool):
            raise ValueError(f'本次章节范围只有 {len(pool)} 道可用题，请调整题量、范围或重新抽章')
        if config.distribution == 'random':
            chosen = random.sample(pool, config.count)
        else:
            buckets = {c: random.sample(groups[c], len(groups[c])) for c in selected}
            chosen = []
            while len(chosen) < config.count:
                available = [c for c, bucket in buckets.items() if bucket]
                random.shuffle(available)
                for c in available:
                    chosen.append(buckets[c].pop())
                    if len(chosen) == config.count:
                        break
        random.shuffle(chosen)
        store.set_meta(db, 'exam_config:' + config.bank_id, config.model_dump())
        return _insert(db, config, selected, chosen, request.request_id)


def start(store, exam_id, request):
    with store.transaction(request.generation) as db:
        _expire(db)
        value = _round(db, exam_id)
        if value['status'] in ('active', 'submitted'):
            return _view(db, value)
        if value['status'] != 'prepared' or _active(db):
            raise ValueError('无法开始这份试卷，请先完成正在进行的考试')
        started = datetime.now(timezone.utc)
        value.update(status='active', started_at=started.isoformat(), deadline=(started + timedelta(seconds=value['total_seconds'])).isoformat())
        _put_round(db, value)
        return _view(db, value)


def save_draft(store, exam_id, request):
    with store.transaction(request.generation) as db:
        _expire(db)
        value = _round(db, exam_id)
        items = _items(db, exam_id)
        item = items.get(request.question_id)
        if not item:
            raise ValueError('该题不在本场考试中')
        if value['status'] == 'prepared':
            raise ValueError('考试尚未开始')
        if value['status'] == 'active':
            elapsed_ms = (datetime.now(timezone.utc) - datetime.fromisoformat(value['started_at'])).total_seconds() * 1000
            other_ms = sum(i['active_ms'] for qid, i in items.items() if qid != request.question_id)
            active_ms = max(item['active_ms'], min(request.active_ms, max(0, int(elapsed_ms) - other_ms)))
            # 心跳只更新用时，不把失焦窗口里旧的答案或标记写回。
            if request.timing_only and active_ms > item['active_ms']:
                item['active_ms'] = active_ms
                _put_item(db, exam_id, item)
        if request.timing_only:
            return _view(db, value)
        answer = request.answer.model_dump()
        if request.revision <= item['revision'] or request.expected_revision not in (None, item['revision']):
            if request.answer == Answer.model_validate(item['answer']) and request.flagged == item['flagged']:
                return _view(db, value)
            raise DraftConflict()
        if filled(answer):
            answer_valid(item['question_snapshot'], answer)
        payload = dict(request.model_dump(), kind='exam', exam_id=exam_id, saved_at=now())
        path = store.directory / 'journal' / f"exam-{exam_id}-{request.question_id.replace(':', '_')}.json"
        existing = json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
        if existing and existing.get('generation') == request.generation:
            if existing.get('exam_id') != exam_id or existing.get('question_id') != request.question_id:
                raise ValueError('考试恢复日志标识冲突，原日志已保留')
            if existing['revision'] > request.revision or (existing['revision'] == request.revision and
                    (Answer.model_validate(existing['answer']) != request.answer or existing.get('flagged', False) != request.flagged)):
                raise DraftConflict()
        atomic_json(path, payload)
        if value['status'] != 'active':
            if answer != item['answer']:
                item['recovery_available'] = True
                _put_item(db, exam_id, item)
            return _view(db, value)
        item.update(answer=answer, revision=request.revision, flagged=request.flagged, active_ms=active_ms)
        _put_item(db, exam_id, item)
        return _view(db, value)


def position(store, exam_id, request):
    with store.transaction(request.generation) as db:
        _expire(db)
        value = _round(db, exam_id)
        if value['status'] != 'active' or request.index >= len(value['queue']):
            raise ValueError('当前无法切换考试题目')
        value['index'] = request.index
        _put_round(db, value)
        return _view(db, value)


def submit(store, exam_id, request, abandon=False):
    with store.transaction(request.generation) as db:
        _expire(db)
        value = _round(db, exam_id)
        if value['status'] == 'active':
            _seal(db, value, 'ended' if abandon else 'manual')
        elif value['status'] == 'prepared' and abandon:
            value.update(status='abandoned', finished_at=now(), finish_reason='cancelled'); _put_round(db, value)
        elif value['status'] == 'prepared':
            raise ValueError('请先开始考试')
        return _view(db, value)


def _stats(items):
    result = m.ExamStats(count=len(items)).model_dump()
    writing_ms = 0
    for item in items:
        answer, q = item['answer'], item['question_snapshot']
        has_answer = filled(answer)
        result['answered'] += int(has_answer)
        result['active_seconds'] += item['active_ms'] / 1000
        result['overtime'] += int(item['active_ms'] > item['suggested_seconds'] * 1000)
        if q['question_type'] not in SUBJECTIVE_TYPES:
            result['objective_count'] += 1
            result['correct_count'] += int(item['correct'] is True)
        else:
            result['characters'] += characters(answer['text'] + ''.join(answer.get('parts', {}).values()))
            writing_ms += item['active_ms']
            if item['mastery']:
                result[item['mastery']] += 1
            elif has_answer:
                result['pending'] += 1
    if result['objective_count']:
        result['objective_accuracy'] = round(result['correct_count'] * 100 / result['objective_count'], 1)
    if writing_ms > 0 and result['characters']:
        result['output_speed'] = round(result['characters'] * 60000 / writing_ms, 1)
    return result


def report(store, exam_id):
    with store.transaction() as db:
        _expire(db)
        value = _round(db, exam_id)
        if value['status'] != 'submitted':
            raise ValueError('交卷后才能查看报告')
        items = list(_items(db, exam_id).values())
        chapters, kinds = defaultdict(list), defaultdict(list)
        for item in items:
            q = item['question_snapshot']; chapters[q['chapter']].append(item); kinds[q['question_type']].append(item)
        elapsed = max(0, (datetime.fromisoformat(value['finished_at']) - datetime.fromisoformat(value['started_at'])).total_seconds())
        total = _stats(items)
        previous = db.execute("SELECT id FROM exam_rounds WHERE json_extract(data,'$.paper_id')=? AND json_extract(data,'$.status')='submitted' AND created_at<? ORDER BY created_at DESC LIMIT 1", (value['paper_id'], value['created_at'])).fetchone()
        return {'exam': _view(db, value), 'total': total, 'by_chapter': {k: _stats(v) for k, v in chapters.items()},
                'by_type': {k: _stats(v) for k, v in kinds.items()}, 'elapsed_seconds': elapsed,
                'away_seconds': max(0, elapsed - total['active_seconds']),
                'unanswered_parts': sum(not item['answer'].get('parts', {}).get(p['id'], '').strip() for item in items for p in item['question_snapshot'].get('parts', [])),
                'previous_same_paper': _stats(list(_items(db, previous[0]).values())) if previous else None}


def rate(store, exam_id, request):
    with store.transaction(request.generation) as db:
        value = _round(db, exam_id)
        if value['status'] != 'submitted':
            raise ValueError('交卷后才能自评')
        item = _items(db, exam_id).get(request.question_id)
        if not item or item['question_snapshot']['question_type'] not in SUBJECTIVE_TYPES:
            raise ValueError('请选择本场主观题自评')
        item['mastery'] = request.mastery
        _put_item(db, exam_id, item)
        return _view(db, value)


def _selection(db, exam_id, ids):
    value = _round(db, exam_id)
    if value['status'] != 'submitted' or len(set(ids)) != len(ids) or not set(ids) <= set(value['queue']):
        raise ValueError('请选择已交卷考试中的有效题目')
    items = _items(db, exam_id)
    selected = []
    for qid in ids:
        row = db.execute('SELECT data FROM questions WHERE id=?', (qid,)).fetchone()
        current = json.loads(row[0]) if row else None
        valid = bool(current and not current['archived'] and current['version'] == items[qid]['question_snapshot']['version'])
        selected.append((items[qid], current, valid))
    return value, selected


def _sync_preview(store, db, exam_id, ids):
    _, selected = _selection(db, exam_id, ids)
    entries, states = [], []
    for item, current, valid in selected:
        progress = store.progress(db, item['question_id']) if current else None
        entries.append({'question_id': item['question_id'], 'title': item['question_snapshot']['title'],
                        'current': progress['mastery'] if progress else None, 'proposed': item['mastery'],
                        'eligible': valid and item['mastery'] is not None,
                        'reason': '题目已归档、删除或版本发生变化' if not valid else '尚未自评' if not item['mastery'] else ''})
        states.append([current, progress, item['mastery']])
    token = hashlib.sha256(dumps([exam_id, ids, states]).encode('utf-8')).hexdigest()
    return {'state_token': token, 'entries': entries}


def sync_preview(store, exam_id, request):
    with store.transaction(request.generation) as db:
        return _sync_preview(store, db, exam_id, request.question_ids)


def sync(store, exam_id, request):
    with store.transaction(request.generation) as db:
        receipt_key = 'exam_sync:' + exam_id + ':' + request.state_token
        receipt = store.meta(db, receipt_key)
        if receipt:
            if receipt['question_ids'] != request.question_ids:
                raise ValueError('同步标识与所选题目不一致')
            return {'synced': receipt['synced']}
        preview = _sync_preview(store, db, exam_id, request.question_ids)
        if preview['state_token'] != request.state_token:
            raise ValueError('题目或掌握状态已变化，请重新预览后同步')
        items = _items(db, exam_id)
        count = 0
        for entry in preview['entries']:
            if entry['eligible']:
                progress = store.progress(db, entry['question_id'])
                progress.update(mastery=entry['proposed'], mastery_source='manual')
                store.put_progress(db, entry['question_id'], progress)
                item = items[entry['question_id']]
                item.update(synced_mastery=entry['proposed'], synced_at=now())
                _put_item(db, exam_id, item); count += 1
        store.set_meta(db, receipt_key, {'synced': count, 'question_ids': request.question_ids})
        return {'synced': count}


def review_preview(store, exam_id, request):
    with store.transaction(request.generation) as db:
        value, selected = _selection(db, exam_id, request.question_ids)
        active = db.execute("SELECT id FROM review_rounds WHERE bank_id=? AND json_extract(data,'$.status')='active'", (value['bank_id'],)).fetchone()
        eligible = [item['question_id'] for item, _, valid in selected if valid]
        return {'active_review_id': active[0] if active else None, 'eligible_ids': eligible, 'skipped': len(selected) - len(eligible)}


def make_review(store, exam_id, request):
    from . import review
    # 同一 store 锁覆盖预览核对和现有复习创建，避免确认期间替换了新轮次。
    with store.lock:
        preview = review_preview(store, exam_id, request)
        if preview['active_review_id'] != request.expected_active_review_id or (preview['active_review_id'] and not request.end_existing):
            raise ValueError('当前复习轮次已变化，请重新确认')
        if not preview['eligible_ids']:
            raise ValueError('所选题目已变化，没有可建立复习的题目')
        with store.transaction(request.generation) as db:
            value, selected = _selection(db, exam_id, preview['eligible_ids'])
        result = review.create(store, ReviewCreate(generation=request.generation, bank_id=value['bank_id'],
                               chapters=list(dict.fromkeys(q['chapter'] for _, q, _ in selected)), scope='all', order='random',
                               method='written', question_ids=preview['eligible_ids']))
        return {'round_id': result['id']}


def repeat(store, exam_id, request):
    with store.transaction(request.generation) as db:
        _expire(db)
        existing = db.execute("SELECT data FROM exam_rounds WHERE json_extract(data,'$.request_id')=?", (request.request_id,)).fetchone()
        source = _round(db, exam_id)
        if existing:
            result = json.loads(existing[0])
            if result['paper_id'] != source['paper_id']:
                raise ValueError('重考标识已用于其他试卷')
            return _view(db, result)
        if source['status'] != 'submitted' or _active(db):
            raise ValueError('请完成当前考试后再进行同卷重考')
        source['items'] = _items(db, exam_id)
        return _insert(db, m.ExamConfig.model_validate(source['config']), source['selected_chapters'],
                       [source['items'][qid]['question_snapshot'] for qid in source['queue']], request.request_id, source)


def ai_attempt(db, exam_id, question_id):
    value = _round(db, exam_id)
    item = _items(db, exam_id).get(question_id)
    if value['status'] != 'submitted' or not item or not filled(item['answer']):
        raise ValueError('只能评阅已交卷且已填写的考试答案')
    return {'id': question_id, 'exam_id': exam_id, 'question_snapshot': item['question_snapshot'],
            'answer': item['answer'], 'peeked': False, 'mastery': item['mastery'],
            'finished_at': value['finished_at']}


def save_evaluation(db, attempt, evaluation):
    # 调用者已通过本次 AI 运行门禁，并持有数据代次事务。
    item = _items(db, attempt['exam_id']).get(attempt['id'])
    if item:
        item.update(evaluation=evaluation, evaluation_notice='')
        _put_item(db, attempt['exam_id'], item)


def queue_evaluations(store, ai):
    since = ai.automatic_since()
    with store.transaction() as db:
        _expire(db)
        if not since:
            return
        generation = store.meta(db, 'generation')
        pending = [(r['exam_id'], r['question_id']) for r in db.execute("SELECT i.exam_id,i.question_id,i.data FROM exam_items i JOIN exam_rounds e ON e.id=i.exam_id WHERE json_extract(e.data,'$.status')='submitted' AND json_extract(e.data,'$.finished_at')>=?", (since,))
                   if (lambda i: i['question_snapshot']['question_type'] in SUBJECTIVE_TYPES and filled(i['answer']) and not i['evaluation'] and not i['evaluation_job_id'] and not i['evaluation_notice'])(json.loads(r['data']))]
    for exam_id, question_id in pending:
        evaluate(store, ai, exam_id, question_id, generation, auto=True)


def evaluate(store, ai, exam_id, question_id, generation, auto=False):
    # 与恢复/任务创建保持 jobs -> store 的锁顺序，并覆盖创建及编号回写。
    with ai.jobs.lock, store.lock:
        with store.transaction(generation) as db:
            ai_attempt(db, exam_id, question_id)
        try:
            job_id = ai.evaluate_exam(exam_id, question_id, generation, auto=auto)
            message = ''
        except ValueError as error:
            job_id, message = None, str(error)
        with store.transaction(generation) as db:
            item = _items(db, exam_id).get(question_id)
            if not item:
                raise ValueError('考试题目不存在')
            item.update(evaluation_job_id=job_id, evaluation_notice=message)
            _put_item(db, exam_id, item)
    return {'job_id': job_id, 'message': message}


def recovery(store, exam_id, question_id):
    with store.transaction() as db:
        item = _items(db, exam_id).get(question_id)
        if not item:
            raise ValueError('考试题目不存在')
        generation = store.meta(db, 'generation')
    candidates = []
    for prefix in ('exam', 'native-exam'):
        path = store.directory / 'journal' / f"{prefix}-{exam_id}-{question_id.replace(':', '_')}.json"
        if path.exists():
            raw = json.loads(path.read_text(encoding='utf-8'))
            if raw.get('generation') == generation and raw.get('exam_id') == exam_id and raw.get('question_id') == question_id and raw.get('revision', 0) > item['revision']:
                candidates.append(raw)
    raw = max(candidates, key=lambda x: x['revision']) if candidates else None
    return {'available': raw is not None, 'answer': raw['answer'] if raw else None, 'revision': raw['revision'] if raw else None}
