"""独立的小节记录。标记完成、答题掌握、实验验收互不代写。"""
import json
from hashlib import sha256

from fastapi import HTTPException
from fastapi.responses import FileResponse

from . import course_models as m
from .courses import contents, resource_key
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


def _study_position(lesson, position):
    data = position.model_dump(include=set(m.StudyPosition.model_fields))
    if position.resource_id:
        video = _source(lesson, position.resource_id)
        if video.kind != 'video':
            raise ValueError('请选择本节的视频来源')
        data['resource_id_key'] = resource_key(video)
    if position.handout_id:
        handout = _source(lesson, position.handout_id)
        if handout.kind == 'video':
            raise ValueError('请选择本节的讲义或资料')
        data.update(handout_id_key=resource_key(handout), handout_kind=handout.kind)
    return data


def _note_anchor(lesson, state, anchor):
    # 同一笔记只改文字。即使课程更新时复用了资料编号，也不能把旧笔记挂到新文件。
    previous = next((note for note in state['notes'] if note['id'] == anchor.id), None)
    draft = state.get('note_draft_anchor')
    if not previous and draft and draft['id'] == anchor.id:
        previous = draft
    if previous:
        return {k: v for k, v in previous.items() if k not in ('body', 'updated_at')}
    return dict(id=anchor.id or uid(), **_study_position(lesson, anchor))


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
    if request.active:
        state['cursor'] = key
        state['tab'] = 'quiz'
    item = state['practice'].setdefault(key, {})
    if request.action == 'repeat':
        if not item.get('submitted'):
            raise ValueError('当前题目尚未提交，保留原作答')
        item.clear()
        item.update(review=True)
        return
    if request.action == 'review':
        item['review'] = request.review
        return
    if request.action == 'rate':
        if not item.get('submitted') or not request.mastery:
            raise ValueError('请先作答再自评')
        item.update(mastery=request.mastery, self_rated=True, review=request.mastery != 'mastered')
        db.execute('UPDATE lesson_attempts SET data=? WHERE id=?', (dumps(item), item['id']))
        return
    if item.get('submitted'):
        raise ValueError('该题已提交，可选择重新作答')
    if request.action == 'reference':
        item['viewed_reference'] = True
        return
    if request.action == 'hint':
        index = item.get('hint_count', 0)
        if index >= len(lesson.hints):
            raise ValueError('已没有更多本节提示')
        item['hint_count'] = index + 1
        return
    item.update(answer=request.answer.model_dump(), submitted=False)
    if request.action == 'submit':
        answer_valid(question, item['answer'])
        objective = question['question_type'] not in SUBJECTIVE_TYPES
        correct = set(item['answer']['choices']) == set(question['correct']) if objective else None
        attempt_count = db.execute('''SELECT COUNT(*) FROM lesson_attempts
                                      WHERE course_id=? AND lesson_id=? AND question_id=?''',
                                   (request.course_id, request.lesson_id, key)).fetchone()[0]
        # 侧栏作答时视频仍可播放。使用点击提交时的位置，不覆盖个人书签或连续阅读页。
        source, handout = state['source'], state.get('handout', '')
        seconds = state['positions'].get(source, 0)
        pages = {**state['bookmarks'], **state.get('pages', {})}
        if request.position:
            point = _study_position(lesson, request.position)
            source, handout = point.get('resource_id_key', ''), point.get('handout_id_key', '')
            seconds = point['seconds']
            if handout:
                pages[handout] = point['page']
        assisted = bool(item.get('viewed_reference') or item.get('hint_count'))
        item.update(id=uid(), question=question, correct=correct, submitted=True,
                    attempt_number=attempt_count + 1, self_rated=False,
                    hint_count=item.get('hint_count', 0), viewed_reference=bool(item.get('viewed_reference')),
                    mastery=('mastered' if correct and not assisted else 'learning') if objective else None,
                    review=correct is not True or assisted, created_at=now(), source=source,
                    seconds=seconds, bookmarks=pages, handout=handout)
        db.execute('INSERT INTO lesson_attempts VALUES(?,?,?,?,?,?)',
                   (item['id'], request.course_id, request.lesson_id, key, dumps(item), item['created_at']))


def register(app, store):
    def media_source(db, course_id, lesson_id, resource, *, verify_pdf=False):
        if not resource.ref or resource.kind not in ('video', 'pdf'):
            raise ValueError('这项课程资料没有关联视频或 PDF。')
        try:
            file, mime, version, stamp = app.state.materials.course_media(db, resource, verify_pdf=verify_pdf)
        except OSError as exc:
            raise ValueError('资料原件已失联，请先在资料馆核对。') from exc
        identity = [store.meta(db, 'generation'), course_id, lesson_id, resource_key(resource), version, stamp]
        return file, mime, sha256(dumps(identity).encode()).hexdigest()

    @app.get('/api/lessons/{course_id}/{lesson_id}')
    def detail(course_id: str, lesson_id: str):
        with store.read() as db:
            lesson, revision = contents(db, course_id, lesson_id)
            state = _record(db, course_id, lesson_id)
            view = lesson.model_dump()
            for resource, item in zip(lesson.resources, view['resources']):
                if not resource.ref or resource.kind not in ('video', 'pdf'):
                    continue
                try:
                    _, _, version = media_source(db, course_id, lesson_id, resource, verify_pdf=True)
                    item['media_url'] = f'/api/lessons/{course_id}/{lesson_id}/media/{resource.id}?version={version}'
                except (HTTPException, ValueError) as exc:
                    item['media_error'] = exc.detail if isinstance(exc, HTTPException) else str(exc)
            return {'lesson': view, 'course_revision': revision, 'record': state,
                    'questions': _questions(db, lesson), 'resource_keys': {r.id: resource_key(r) for r in lesson.resources}}

    @app.get('/api/lessons/{course_id}/{lesson_id}/media/{resource_id}')
    def lesson_media(course_id: str, lesson_id: str, resource_id: str, version: str):
        with store.read() as db:
            lesson, _ = contents(db, course_id, lesson_id)
            file, mime, current = media_source(db, course_id, lesson_id, _source(lesson, resource_id))
            if current != version:
                raise HTTPException(409, '课程资料已变化，请重新打开小节。')
        return FileResponse(file, media_type=mime, headers={'Cache-Control': 'no-store',
                            'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'"})

    @app.post('/api/lessons/progress')
    def progress(request: m.ProgressWrite):
        with store.transaction(request.generation) as db:
            lesson, state = _read_for_write(db, request)
            if request.note_draft is not None:
                state['note_draft'] = request.note_draft
                if request.note_draft.strip() and request.note_draft_anchor:
                    state['note_draft_anchor'] = _note_anchor(lesson, state, request.note_draft_anchor)
                else:
                    state.pop('note_draft_anchor', None)
            if request.active and request.cursor:
                if request.cursor not in _questions(db, lesson):
                    raise ValueError('当前题目已移出小节')
                state['cursor'] = request.cursor
            if request.active and request.tab:
                state['tab'] = request.tab
            for field in ('done', 'starred'):
                if getattr(request, field) is not None:
                    state[field] = getattr(request, field)
            if request.resource_id:
                resource = _source(lesson, request.resource_id)
                key = resource_key(resource)
                if request.active and request.seconds is not None:
                    state['positions'][key] = request.seconds
                if request.active and request.page_only and resource.kind in ('pdf', 'article', 'text'):
                    state['handout'] = key
                if request.page is not None:
                    if request.active:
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
            if not request.body.strip():
                raise ValueError('请写下笔记内容')
            note = _note_anchor(lesson, state, request)
            note.update(body=request.body, updated_at=now())
            state['note_draft'] = ''
            state.pop('note_draft_anchor', None)
            state['notes'] = [note] + [n for n in state['notes'] if n['id'] != note['id']]
            return _write(db, store, request, lesson, state, active=request.active)

    @app.post('/api/lesson-practice')
    def practice(request: m.PracticeWrite):
        with store.transaction(request.generation) as db:
            lesson, state = _read_for_write(db, request)
            _practice(db, request, lesson, state)
            return _write(db, store, request, lesson, state, active=request.active)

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
            if request.active:
                state['tab'] = 'lab'
            state['lab'] = {'result': request.result, 'reflection': request.reflection,
                            'completed': request.completed, 'updated_at': now()}
            return _write(db, store, request, lesson, state, active=request.active)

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
