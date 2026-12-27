"""独立复习轮次：书面提交写入真实作答，口头自评只留下复习记录。"""
import json
import random

from fastapi import HTTPException

from .models import Answer, SUBJECTIVE_TYPES
from .practice import answer_valid
from .store import DraftConflict, atomic_json, dumps, now, uid


def blank_item(prior_id=None):
    return {'draft': {'text': '', 'choices': [], 'parts': {}}, 'revision': 0,
            'peeked': False, 'revealed': False, 'attempt_id': None,
            'prior_attempt_id': prior_id, 'mastery': None, 'note': '', 'finished_at': None}


def _round(db, round_id):
    row = db.execute('SELECT data FROM review_rounds WHERE id=?', (round_id,)).fetchone()
    if not row:
        raise ValueError('复习轮次不存在')
    return json.loads(row[0])


def _item(db, round_id, question_id):
    row = db.execute('SELECT data FROM review_items WHERE round_id=? AND question_id=?', (round_id, question_id)).fetchone()
    if not row:
        raise ValueError('本题不属于当前复习轮次')
    return json.loads(row[0])


def _put_item(db, round_id, question_id, value):
    db.execute('UPDATE review_items SET data=? WHERE round_id=? AND question_id=?', (dumps(value), round_id, question_id))


def _active(db, round_id, method=None):
    value = _round(db, round_id)
    if value['status'] != 'active':
        raise HTTPException(409, '复习轮次已结束或已另开新轮，请先核对旧轮次的记录。')
    if method and value['method'] != method:
        raise ValueError('复习方式不匹配')
    return value


def _finish_if_complete(db, value):
    if value['index'] != len(value['queue']):
        return
    count = db.execute('SELECT COUNT(*) FROM review_items WHERE round_id=? AND json_extract(data,\'$.finished_at\') IS NOT NULL', (value['id'],)).fetchone()[0]
    if count == len(value['queue']):
        value['status'] = 'completed'
        value['finished_at'] = now()
        db.execute('UPDATE review_rounds SET data=? WHERE id=?', (dumps(value), value['id']))


def list_rounds(store, bank_id):
    with store.transaction() as db:
        rows = [json.loads(r[0]) for r in db.execute('SELECT data FROM review_rounds WHERE bank_id=? ORDER BY created_at DESC,id DESC', (bank_id,))]
        for value in rows:
            value['items'] = {r['question_id']: json.loads(r['data']) for r in db.execute('SELECT question_id,data FROM review_items WHERE round_id=?', (value['id'],))}
        return rows


def create(store, request):
    with store.transaction(request.generation) as db:
        if not db.execute('SELECT 1 FROM banks WHERE id=?', (request.bank_id,)).fetchone():
            raise ValueError('题库不存在')
        questions = [json.loads(r[0]) for r in db.execute('SELECT data FROM questions WHERE bank_id=? ORDER BY position,id', (request.bank_id,))]
        available = {q['chapter'] for q in questions if not q['archived']}
        if len(set(request.chapters)) != len(request.chapters) or not set(request.chapters) <= available:
            raise ValueError('请选择当前题库中的有效章节')
        selected = []
        for q in questions:
            if q['archived'] or q['chapter'] not in request.chapters:
                continue
            progress = store.progress(db, q['id'])
            if request.scope == 'answered' and not progress['last_id']:
                continue
            if request.scope == 'weak' and progress['mastery'] not in ('unknown', 'learning', 'familiar'):
                continue
            selected.append(q)
        if request.question_ids is not None:
            if len(set(request.question_ids)) != len(request.question_ids) or not set(request.question_ids) <= {q['id'] for q in selected}:
                raise ValueError('所选本轮题目不属于当前筛选范围')
            selected = [q for q in selected if q['id'] in request.question_ids]
        if not selected:
            raise ValueError('当前章节与范围没有可复习的题目')
        if request.order == 'random':
            random.shuffle(selected)
        for row in db.execute("SELECT id,data FROM review_rounds WHERE bank_id=?", (request.bank_id,)).fetchall():
            old = json.loads(row['data'])
            if old['status'] == 'active':
                old['status'] = 'abandoned'
                db.execute('UPDATE review_rounds SET data=? WHERE id=?', (dumps(old), row['id']))
        value = {'id': uid(), 'bank_id': request.bank_id, 'chapters': request.chapters,
                 'scope': request.scope, 'order': request.order, 'method': request.method,
                 'queue': [q['id'] for q in selected], 'index': 0, 'status': 'active',
                 'created_at': now(), 'finished_at': None}
        db.execute('INSERT INTO review_rounds VALUES(?,?,?,?)', (value['id'], request.bank_id, value['created_at'], dumps(value)))
        for position, q in enumerate(selected):
            prior = store.progress(db, q['id'])['last_id']
            db.execute('INSERT INTO review_items VALUES(?,?,?,?)', (value['id'], q['id'], position, dumps(blank_item(prior))))
        value['items'] = {q['id']: blank_item(store.progress(db, q['id'])['last_id']) for q in selected}
        return value


def position(store, round_id, request):
    with store.transaction(request.generation) as db:
        value = _active(db, round_id)
        if request.index > len(value['queue']):
            raise ValueError('复习位置超出队列')
        value['index'] = request.index
        db.execute('UPDATE review_rounds SET data=? WHERE id=?', (dumps(value), round_id))
        _finish_if_complete(db, value)
        return value


def shuffle(store, round_id, request):
    """重排本轮并回到第一题；逐题草稿、作答和自评按题目身份保留。"""
    with store.transaction(request.generation) as db:
        value = _active(db, round_id)
        old = value['queue']
        queue = list(old)
        random.shuffle(queue)
        if len(queue) > 1 and queue == old:
            queue = queue[1:] + queue[:1]
        value.update(queue=queue, index=0, order='random')
        db.execute('UPDATE review_rounds SET data=? WHERE id=?', (dumps(value), round_id))
        for index, question_id in enumerate(queue):
            db.execute('UPDATE review_items SET position=? WHERE round_id=? AND question_id=?',
                       (index, round_id, question_id))
        return value


def _journal_path(store, round_id, question_id):
    return store.directory / 'journal' / ('review-' + round_id + '-' + question_id.replace(':', '_') + '.json')


def save_draft(store, round_id, request):
    with store.lock:
        with store.transaction(request.generation) as db:
            oral = request.note is not None
            _active(db, round_id, 'oral' if oral else 'written')
            item = _item(db, round_id, request.question_id)
            if oral and request.answer != Answer():
                raise ValueError('口述复习只保存理解笔记，不接收书面答案')
            if item['attempt_id']:
                raise DraftConflict()
            if request.revision <= item['revision']:
                # 兼容旧客户端的迟到请求。带基准版本的客户端只接受同一内容的重放。
                same = request.note == item['note'] if oral else request.answer.model_dump() == item['draft']
                if request.expected_revision is None or (request.revision == item['revision'] and same):
                    return item
                raise DraftConflict()
            if request.expected_revision is not None and request.expected_revision != item['revision']:
                raise DraftConflict()
            # 先持久化恢复日志，再更新数据库；旧修订不能盖过新修订。
            atomic_json(_journal_path(store, round_id, request.question_id), dict(kind='review', round_id=round_id, **request.model_dump()))
            if oral:
                item.update(note=request.note, revision=request.revision)
            else:
                item.update(draft=request.answer.model_dump(), revision=request.revision)
            _put_item(db, round_id, request.question_id, item)
            return item


def reveal(store, round_id, request):
    with store.transaction(request.generation) as db:
        value = _active(db, round_id)
        item = _item(db, round_id, request.question_id)
        item['revealed'] = True
        if value['method'] == 'written' and not item['attempt_id']:
            item['peeked'] = True
        _put_item(db, round_id, request.question_id, item)
        return item


def submit(store, round_id, request):
    with store.transaction(request.generation) as db:
        _active(db, round_id, 'written')
        row = db.execute('SELECT data FROM attempts WHERE id=?', (request.submission_id,)).fetchone()
        if row:
            attempt = json.loads(row[0])
            if attempt.get('review_round_id') != round_id or attempt['question_id'] != request.question_id or attempt['answer'] != request.answer.model_dump():
                raise ValueError('提交标识已用于另一份答案')
            return attempt
        item = _item(db, round_id, request.question_id)
        answer = request.answer.model_dump()
        if (item['attempt_id'] or request.revision < item['revision']
                or request.revision == item['revision'] and answer != item['draft']
                or request.expected_revision is not None and request.expected_revision != item['revision']):
            raise DraftConflict()
        question = store.question(db, request.question_id)
        answer_valid(question, answer)
        progress = store.progress(db, request.question_id)
        previous = None
        if item['prior_attempt_id']:
            row = db.execute('SELECT data FROM attempts WHERE id=?', (item['prior_attempt_id'],)).fetchone()
            previous = json.loads(row[0]) if row else None
        revision = max(progress['revision'], progress['committed_revision']) + 1
        attempt = {'id': request.submission_id, 'question_id': request.question_id, 'submitted_at': now(),
                   'question_snapshot': question, 'answer': answer, 'peeked': item['peeked'],
                   'mastery': None, 'mastery_source': None, 'missed_points': [],
                   'previous_missed_points': previous.get('missed_points', []) if previous else [],
                   'evaluation': None, 'origin': 'learndesk', 'revision': revision,
                   'review_round_id': round_id, 'review_method': 'written'}
        if question['question_type'] not in SUBJECTIVE_TYPES:
            selected, expected = set(answer['choices']), set(question['correct'])
            correct = selected == expected
            rating = 'mastered' if correct else 'learning' if selected < expected else 'unknown'
            if item['peeked'] and rating == 'mastered':
                rating = 'learning'
            attempt.update(mastery=rating, mastery_source='objective', evaluation={
                'correct': correct, 'mastery': rating, 'kind': 'objective',
                'summary': '答案完全正确' if correct else '有漏选，未选错' if selected < expected else '答案有误'})
        db.execute('INSERT INTO attempts VALUES(?,?,?,?)', (attempt['id'], request.question_id, attempt['submitted_at'], dumps(attempt)))
        item.update(draft=answer, revision=request.revision, attempt_id=attempt['id'], revealed=True,
                    mastery=attempt['mastery'], finished_at=now() if attempt['mastery'] else None)
        _put_item(db, round_id, request.question_id, item)
        # 普通练习未提交草稿保持原样；只更新最近一次真实作答和当前掌握标记。
        progress.update(last_id=attempt['id'], mastery=attempt['mastery'], mastery_source=attempt['mastery_source'])
        if not progress['editing']:
            progress.update(draft=answer, peeked=item['peeked'], reveal=True)
        progress['revision'] = revision
        progress['committed_revision'] = revision
        store.put_progress(db, request.question_id, progress)
        return attempt


def repeat_item(store, round_id, request):
    """清空本轮当前题的答题区，保留历次提交和其他题目状态。"""
    with store.transaction(request.generation) as db:
        _active(db, round_id, 'written')
        item = _item(db, round_id, request.question_id)
        if not item['attempt_id']:
            raise ValueError('本题尚未提交，无需再练')
        fresh = blank_item(item['attempt_id'])
        # 高于旧草稿修订，防止迟到的保存或恢复日志重新填入旧答案。
        fresh['revision'] = item['revision'] + 1
        _put_item(db, round_id, request.question_id, fresh)
        return fresh


def rate(store, round_id, request):
    with store.transaction(request.generation) as db:
        value = _active(db, round_id)
        item = _item(db, round_id, request.question_id)
        if request.expected_revision is not None and request.expected_revision != item['revision']:
            raise DraftConflict()
        if value['method'] == 'oral':
            if not item['revealed']:
                raise ValueError('请先看答案再做口头自评')
        elif not item['attempt_id']:
            raise ValueError('请先提交书面作答')
        item.update(mastery=request.mastery, note=request.note, finished_at=now())
        _put_item(db, round_id, request.question_id, item)
        progress = store.progress(db, request.question_id)
        if value['method'] == 'oral':
            progress.update(mastery=request.mastery, mastery_source='oral_review')
        else:
            row = db.execute('SELECT data FROM attempts WHERE id=?', (item['attempt_id'],)).fetchone()
            attempt = json.loads(row[0])
            attempt.update(mastery=request.mastery, mastery_source='manual')
            db.execute('UPDATE attempts SET data=? WHERE id=?', (dumps(attempt), attempt['id']))
            if progress['last_id'] == attempt['id']:
                progress.update(mastery=request.mastery, mastery_source='manual')
        store.put_progress(db, request.question_id, progress)
        _finish_if_complete(db, value)
        return item


def clear_questions(db, question_ids):
    for question_id in question_ids:
        for row in db.execute('SELECT round_id,data FROM review_items WHERE question_id=?', (question_id,)).fetchall():
            old = json.loads(row['data'])
            cleared = blank_item()
            cleared['revision'] = old['revision'] + 1
            _put_item(db, row['round_id'], question_id, cleared)
