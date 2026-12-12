"""独立的小节记录。标记完成、答题掌握、实验验收互不代写。"""
import json
from hashlib import sha256

from fastapi import HTTPException

from . import course_models as m
from .courses import contents
from .models import SUBJECTIVE_TYPES
from .practice import answer_valid
from .store import dumps, now, uid


def _record(db, course_id, lesson_id):
    row = db.execute('SELECT data FROM lesson_records WHERE course_id=? AND lesson_id=?',
                     (course_id, lesson_id)).fetchone()
    if row:
        return json.loads(row[0])
    return {'done': False, 'starred': False, 'positions': {}, 'bookmarks': {}, 'pages': {}, 'handout': '', 'notes': [],
            'practice': {}, 'lab': None, 'tab': 'guide', 'source': '', 'revision': 0}


def _source(lesson, key):
    resource = next((r for r in lesson.resources if r.id == key), None)
    if not resource:
        raise ValueError('关联资源已更换，请重新打开小节')
    return resource


def resource_key(resource):
    target = resource.url or resource.file or resource.ref or resource.text
    return resource.id + '-' + sha256(target.encode()).hexdigest()[:16]


def _questions(db, lesson):
    result = {q.id: q.model_dump() for q in lesson.questions}
    for bank in lesson.bank_ids:
        for key, raw in db.execute('SELECT id,data FROM questions WHERE bank_id=? ORDER BY position', (bank,)):
            item = json.loads(raw)
            if not item.get('archived'):
                result['bank:' + key] = item
    for key in lesson.question_ids:
        row = db.execute('SELECT data FROM questions WHERE id=?', (key,)).fetchone()
        if row:
            result['bank:' + key] = json.loads(row[0])
    return result


def _write(db, store, request, lesson, state, *, active=True):
    key = request.course_id, request.lesson_id
    state['revision'] += 1
    db.execute('''INSERT INTO lesson_records VALUES(?,?,?,?,?)
                  ON CONFLICT(course_id,lesson_id) DO UPDATE SET title=excluded.title,
                  data=excluded.data,updated_at=excluded.updated_at''',
               (*key, lesson.title, dumps(state), now()))
    if active:
        store.set_meta(db, 'active_lesson', {'course_id': key[0], 'lesson_id': key[1]})
    return state


def _read_for_write(db, request):
    lesson, revision = contents(db, request.course_id, request.lesson_id)
    if request.course_revision is not None and revision != request.course_revision:
        raise HTTPException(409, '课程内容已经更新，请保留未提交内容再打开小节')
    state = _record(db, request.course_id, request.lesson_id)
    if state['revision'] != request.revision:
        raise HTTPException(409, '此小节已有新记录，请保留草稿并重新打开')
    return lesson, state


def _practice(db, request, lesson, state):
    key = request.question_id
    question = _questions(db, lesson).get(key)
    if not question:
        raise ValueError('这道题已不属于当前小节')
    state['cursor'] = key
    state['tab'] = 'quiz'
    item = state['practice'].setdefault(key, {})
    if request.action == 'repeat':
        item.clear()
        item.update(review=True)
        return
    if request.action == 'review':
        item['review'] = request.review
        return
    if request.action == 'rate':
        if not item.get('submitted') or not request.mastery:
            raise ValueError('请先作答再自评')
        item.update(mastery=request.mastery, review=request.mastery != 'mastered')
        db.execute('UPDATE lesson_attempts SET data=? WHERE id=?', (dumps(item), item['id']))
        return
    if item.get('submitted'):
        raise ValueError('该题已提交，可选择重新作答')
    item.update(answer=request.answer.model_dump(), submitted=False)
    if request.action == 'submit':
        answer_valid(question, item['answer'])
        objective = question['question_type'] not in SUBJECTIVE_TYPES
        correct = set(item['answer']['choices']) == set(question['correct']) if objective else None
        item.update(id=uid(), question=question, correct=correct, submitted=True,
                    mastery=('mastered' if correct else 'learning') if objective else None,
                    review=correct is not True, created_at=now(), source=state['source'],
                    seconds=state['positions'].get(state['source'], 0), bookmarks={**state['bookmarks'], **state.get('pages', {})}, handout=state.get('handout', ''))
        db.execute('INSERT INTO lesson_attempts VALUES(?,?,?,?,?,?)',
                   (item['id'], request.course_id, request.lesson_id, key, dumps(item), item['created_at']))


def register(app, store):
    @app.get('/api/lessons/{course_id}/{lesson_id}')
    def detail(course_id: str, lesson_id: str):
        with store.read() as db:
            lesson, revision = contents(db, course_id, lesson_id)
            state = _record(db, course_id, lesson_id)
            return {'lesson': lesson, 'course_revision': revision, 'record': state,
                    'questions': _questions(db, lesson), 'resource_keys': {r.id: resource_key(r) for r in lesson.resources}}

    @app.post('/api/lessons/progress')
    def progress(request: m.ProgressWrite):
        with store.transaction(request.generation) as db:
            lesson, state = _read_for_write(db, request)
            if request.note_draft is not None:
                state['note_draft'] = request.note_draft
            if request.cursor:
                if request.cursor not in _questions(db, lesson):
                    raise ValueError('当前题目已移出小节')
                state['cursor'] = request.cursor
            if request.tab:
                state['tab'] = request.tab
            for field in ('done', 'starred'):
                if getattr(request, field) is not None:
                    state[field] = getattr(request, field)
            if request.resource_id:
                resource = _source(lesson, request.resource_id)
                key = resource_key(resource)
                if request.seconds is not None:
                    state['positions'][key] = request.seconds
                if request.page is not None:
                    state.setdefault('pages', {})[key] = request.page
                    state['handout'] = key
                    if not request.page_only:
                        state['bookmarks'][key] = request.page
                if request.active and (resource.kind == 'video' or resource.primary):
                    state['source'] = key
            return _write(db, store, request, lesson, state, active=request.active)

    @app.post('/api/lessons/notes')
    def notes(request: m.NoteWrite):
        with store.transaction(request.generation) as db:
            lesson, state = _read_for_write(db, request)
            note = request.model_dump(exclude={'course_id', 'lesson_id', 'revision', 'course_revision', 'generation'})
            if not note['body'].strip():
                raise ValueError('请写下笔记内容')
            for field in ('resource_id', 'handout_id'):
                if note[field]:
                    note[field + '_key'] = resource_key(_source(lesson, note[field]))
            note.update(id=request.id or uid(), updated_at=now())
            state['note_draft'] = ''
            state['notes'] = [note] + [n for n in state['notes'] if n['id'] != note['id']]
            return _write(db, store, request, lesson, state)

    @app.post('/api/lesson-practice')
    def practice(request: m.PracticeWrite):
        with store.transaction(request.generation) as db:
            lesson, state = _read_for_write(db, request)
            _practice(db, request, lesson, state)
            return _write(db, store, request, lesson, state)

    @app.get('/api/lesson-practice/history')
    def history(course_id: str, lesson_id: str):
        with store.read() as db:
            return [json.loads(row[0]) for row in db.execute('''SELECT data FROM lesson_attempts
                    WHERE course_id=? AND lesson_id=? ORDER BY created_at DESC''', (course_id, lesson_id))]

    @app.post('/api/labs')
    def lab(request: m.LabWrite):
        with store.transaction(request.generation) as db:
            lesson, state = _read_for_write(db, request)
            if not lesson.lab:
                raise ValueError('当前小节没有实验任务')
            if request.completed and not request.result.strip():
                raise ValueError('请先记录实际结果，再确认实验完成')
            if request.completed and lesson.expected and request.result.strip() != lesson.expected.strip():
                raise ValueError('实际结果与预期不符，请核对后再确认完成')
            state['tab'] = 'lab'
            state['lab'] = {'result': request.result, 'reflection': request.reflection,
                            'completed': request.completed, 'updated_at': now()}
            return _write(db, store, request, lesson, state)

    @app.post('/api/tutor/prepare')
    def tutor(request: m.TutorRequest):
        with store.read() as db:
            lesson, _ = contents(db, request.course_id, request.lesson_id)
            if store.meta(db, 'generation') != request.generation:
                raise ValueError('数据已恢复，请重新打开课程')
        if not request.confirmed:
            return {'hints': lesson.hints, 'send': False}
        if not request.excerpt.strip() or len(request.question) > 1500:
            raise ValueError('请提供选段，问题不超过 1500 字')
        return {'excerpt': request.excerpt, 'question': request.question, 'send': True}
