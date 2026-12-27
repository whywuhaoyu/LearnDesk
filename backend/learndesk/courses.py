"""科目、版本化课程内容与学习记录。课程更新从不删除学员信息。"""
import json
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

from . import course_models as m
from .course_packages import asset, read_package, stage_local, EXTENSIONS
from .store import now, uid, dumps


def resource_key(resource: m.Resource):
    target = resource.url or resource.file or resource.ref or resource.text
    if resource.ref_version:
        target += ':' + resource.ref_version
    return resource.id + '-' + sha256(target.encode()).hexdigest()[:16]


def _library_kind(db, ref):
    # 旧版把视频、讲义和笔记统一存成 material。只按登记记录还原类型，不凭文件名猜测。
    row = db.execute('SELECT kind FROM materials WHERE id=?', (ref,)).fetchone()
    return {'video': 'video', 'document': 'pdf'}.get(row[0] if row else None, 'material')


def _course_body(db, raw):
    course = json.loads(raw)
    for unit in course['units']:
        for lesson in unit['lessons']:
            for item in lesson.get('resources', []):
                if item['kind'] == 'material' and item.get('ref'):
                    item['kind'] = _library_kind(db, item['ref'])
    return course


def last_material(db):
    """首页只取最近实际阅读或播放的一项。导入、重命名与普通编辑不代表学习过。"""
    row = db.execute("""
        SELECT id, kind, title, page, seconds FROM (
            SELECT m.id, m.kind, m.title, CASE WHEN m.kind='document' THEN r.page END AS page,
                   NULL AS seconds, r.updated_at AS visited
            FROM workbench_reading r JOIN materials m ON m.id=r.material_id
            LEFT JOIN documents d ON d.id=m.document_id
            WHERE m.removed=0 AND (m.kind='note' OR (m.kind='document' AND r.version=d.sha256))
            UNION ALL
            SELECT m.id, m.kind, m.title, NULL, v.position, v.updated_at
            FROM video_progress v JOIN materials m ON m.id=v.material_id
            WHERE m.removed=0 AND m.kind='video' AND v.position>0
            UNION ALL
            SELECT id, 'book', title, NULL, NULL,
                   MAX(COALESCE(json_extract(data,'$.last_opened_at'),''),
                       COALESCE(json_extract(data,'$.state.updated_at'),''))
            FROM books WHERE json_valid(data) AND json_extract(data,'$.removed_at') IS NULL
        ) WHERE visited<>'' ORDER BY visited DESC, id LIMIT 1
    """).fetchone()
    return dict(row) if row else None


def create_tables(db):
    for statement in """
        CREATE TABLE IF NOT EXISTS subjects(
            id TEXT PRIMARY KEY,title TEXT NOT NULL COLLATE NOCASE UNIQUE,template TEXT NOT NULL,
            position INTEGER NOT NULL,archived INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS courses(
            id TEXT PRIMARY KEY,subject_id TEXT NOT NULL REFERENCES subjects(id),body TEXT NOT NULL,
            revision INTEGER NOT NULL,archived INTEGER NOT NULL DEFAULT 0,
            fingerprint TEXT NOT NULL DEFAULT '',edited INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS lesson_records(
            course_id TEXT NOT NULL REFERENCES courses(id),lesson_id TEXT NOT NULL,title TEXT NOT NULL,
            data TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(course_id,lesson_id));
        CREATE TABLE IF NOT EXISTS lesson_attempts(
            id TEXT PRIMARY KEY,course_id TEXT NOT NULL,lesson_id TEXT NOT NULL,
            question_id TEXT NOT NULL,data TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ix_lesson_attempts ON lesson_attempts(course_id,lesson_id,created_at);
        CREATE TABLE IF NOT EXISTS course_imports(
            fingerprint TEXT PRIMARY KEY,course_id TEXT NOT NULL REFERENCES courses(id),
            version INTEGER NOT NULL,created_at TEXT NOT NULL)
    """.split(';'):
        if statement.strip():
            db.execute(statement)


def bank_reference(db, bank_id, question_ids):
    # 归档暂时隐藏课程，恢复时仍然需要原来的题目。
    for raw, in db.execute('SELECT body FROM courses'):
        course = json.loads(raw)
        for unit in course['units']:
            for lesson in unit['lessons']:
                if (bank_id in lesson.get('bank_ids', []) or
                        not question_ids.isdisjoint(lesson.get('question_ids', []))):
                    return course['title'], lesson['title']
    return None


def _validate_questions(db, lesson):
    for bank in lesson.bank_ids:
        if not db.execute('SELECT 1 FROM banks WHERE id=?', (bank,)).fetchone():
            raise ValueError('所选题库已失效')
    for qid in lesson.question_ids:
        if not db.execute('SELECT 1 FROM questions WHERE id=?', (qid,)).fetchone():
            raise ValueError('所选题目已失效')


def validate_courses(db, directory):
    from .course_packages import STORED_FILE
    for raw, in db.execute("SELECT body FROM courses"):
        course = m.Course.model_validate_json(raw)
        for unit in course.units:
            for lesson in unit.lessons:
                _validate_questions(db, lesson)
                for resource in lesson.resources:
                    if resource.file and (not STORED_FILE.fullmatch(resource.file)
                            or not (directory / 'assets' / 'courses' / resource.file).is_file()):
                        raise ValueError('课程附件缺失')
                    if (resource.ref and resource.kind in ('video', 'pdf')
                            and _library_kind(db, resource.ref) != resource.kind):
                        raise ValueError('课程引用的资料不存在或类型不符')
    for raw, in db.execute("SELECT data FROM lesson_records"):
        if not isinstance(json.loads(raw), dict):
            raise ValueError('小节记录格式错误')


def _of(db, course_id):
    row = db.execute('SELECT * FROM courses WHERE id=?', (course_id,)).fetchone()
    if not row:
        raise ValueError('未找到这门课程')
    return row, m.Course.model_validate_json(row['body'])


def contents(db, course_id, lesson_id):
    row, course = _of(db, course_id)
    subject = db.execute('SELECT * FROM subjects WHERE id=?', (row['subject_id'],)).fetchone()
    if row['archived'] or subject['archived']:
        raise ValueError('此科目或课程已归档，请先恢复')
    lesson = course.lesson(lesson_id)
    for resource in lesson.resources:
        if resource.kind == 'material' and resource.ref:
            resource.kind = _library_kind(db, resource.ref)
    return lesson, row['revision']


def _subject(db, title, template, key=None):
    if key:
        row = db.execute('SELECT * FROM subjects WHERE id=?', (key,)).fetchone()
    else:
        row = db.execute('SELECT * FROM subjects WHERE title=?', (title,)).fetchone()
    if row:
        if row['archived']:
            raise ValueError('请先恢复已归档的科目')
        return row['id']
    if key:
        raise ValueError('科目不存在')
    key = uid()
    db.execute('INSERT INTO subjects(id,title,template,position) VALUES(?,?,?,(SELECT count(*) FROM subjects))',
               (key, title, template))
    return key


def _bind_reference(db, materials, resource):
    if resource.kind == 'book':
        if not db.execute("SELECT 1 FROM books WHERE id=? AND json_extract(data,'$.removed_at') IS NULL",
                          (resource.ref,)).fetchone():
            raise ValueError('所选教材已移除或不存在')
        return
    if resource.kind == 'material':
        resource.kind = _library_kind(db, resource.ref)
    if resource.kind == 'material':
        if not db.execute("SELECT 1 FROM materials WHERE id=? AND kind='note' AND removed=0",
                          (resource.ref,)).fetchone():
            raise ValueError('所选笔记已移除或不存在')
        return
    try:
        _, _, resource.ref_version, _ = materials.course_media(db, resource, verify_pdf=True)
    except (OSError, HTTPException) as exc:
        raise ValueError('资料原件已失联，请先在资料馆核对。') from exc


def _save(db, store, course, subject, revision, *, archived=False, fingerprint='', edited=True, materials=None):
    current = db.execute('SELECT revision,body FROM courses WHERE id=?', (course.id,)).fetchone()
    if (current[0] if current else 0) != revision:
        raise HTTPException(409, '课程已变化，请重新打开后核对')
    # 原关联失联时仍可整理目录。旧版未记录文件版本，不能因修改课名而换掉原有位置键。
    retained = {(lesson['id'], r['id'], r['kind'], r['ref'], r.get('ref_version', ''))
                for unit in _course_body(db, current['body'])['units'] for lesson in unit['lessons']
                for r in lesson.get('resources', []) if r.get('ref')} if current else set()
    for unit in course.units:
        for lesson in unit.lessons:
            for res in lesson.resources:
                if res.file and (EXTENSIONS.get(Path(res.file).suffix) != res.kind or not asset(store, res.file).is_file()):
                    raise ValueError('请重新选择缺失的课程附件')
                if res.ref and (lesson.id, res.id, res.kind, res.ref, res.ref_version) not in retained:
                    if materials is None:
                        raise ValueError('课程包不能直接指定本机资料或教材')
                    _bind_reference(db, materials, res)
            _validate_questions(db, lesson)
    db.execute('''INSERT INTO courses(id,subject_id,body,revision,archived,fingerprint,edited,updated_at)
                  VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                  subject_id=excluded.subject_id,body=excluded.body,revision=excluded.revision,
                  archived=excluded.archived,fingerprint=excluded.fingerprint,edited=excluded.edited,
                  updated_at=excluded.updated_at''',
               (course.id, subject, course.model_dump_json(), revision + 1, archived, fingerprint, edited, now()))
    if fingerprint:
        db.execute('INSERT OR IGNORE INTO course_imports VALUES(?,?,?,?)', (fingerprint, course.id, course.version, now()))
    return {'id': course.id, 'revision': revision + 1, 'subject_id': subject, 'changed': True}


def _diff(db, course, fingerprint):
    previous = db.execute('SELECT * FROM courses WHERE id=?', (course.id,)).fetchone()
    before = m.Course.model_validate_json(previous['body']) if previous else None
    old = {s.id: s for u in before.units for s in u.lessons} if before else {}
    new = {s.id: s for u in course.units for s in u.lessons}
    rows = []
    def index(c):
        return {s.id: (u.title, i+1, j+1) for i, u in enumerate(c.units) for j, s in enumerate(u.lessons)} if c else {}
    before_index, after_index = index(before), index(course)
    for k, lesson in new.items():
        change = ('added' if k not in old else 'changed' if old[k] != lesson
                  else 'moved' if before_index[k] != after_index[k] else 'unchanged')
        rows.append({'id': k, 'title': lesson.title, 'section': after_index[k], 'status': change,
                     'resources': len(lesson.resources), 'questions': len(lesson.questions)})
    for k in old:
        if k not in new:
            rows.append({'id': k, 'title': old[k].title, 'section': before_index[k], 'status': 'removed',
                         'resources': len(old[k].resources), 'questions': len(old[k].questions)})
    seen = db.execute('SELECT 1 FROM course_imports WHERE fingerprint=?', (fingerprint,)).fetchone()
    return {'id': course.id, 'title': course.title, 'subject': course.subject,
            'author': course.author, 'version': course.version, 'units': len(course.units),
            'lessons': len(new), 'added': sorted(new.keys()-old.keys()),
            'changed': sorted(r['id'] for r in rows if r['status'] == 'changed'), 'items': rows,
            'moved': sorted(k for k in new.keys() & old.keys() if before_index[k] != after_index[k]),
            'removed': sorted(old.keys()-new.keys()), 'fingerprint': fingerprint,
            'existing': bool(seen), 'revision': previous['revision'] if previous else 0,
            'subject_id': previous['subject_id'] if previous else None,
            'conflict': bool(previous and (previous['edited'] or course.version <= before.version) and not seen),
            'resources': sum(len(x.resources) for x in new.values()),
            'questions': sum(len(x.questions) for x in new.values())}


def register(app, store):
    @app.get('/api/subjects')
    def subjects():
        with store.read() as db:
            return [dict(row) for row in db.execute('SELECT * FROM subjects ORDER BY archived,position,rowid')]

    @app.post('/api/subjects')
    def write_subject(request: m.SubjectWrite):
        with store.transaction(request.generation) as db:
            if db.execute('SELECT 1 FROM subjects WHERE title=? AND id<>?', (request.title, request.id or '')).fetchone():
                raise ValueError('此科目名称已经使用')
            key = request.id or _subject(db, request.title, request.template)
            if not db.execute('UPDATE subjects SET title=?,template=?,archived=? WHERE id=?',
                              (request.title, request.template, request.archived, key)).rowcount:
                raise ValueError('找不到科目')
            if request.position is not None:
                ids = [row[0] for row in db.execute('SELECT id FROM subjects WHERE id<>? ORDER BY position,rowid', (key,))]
                ids.insert(request.position, key)
                db.executemany('UPDATE subjects SET position=? WHERE id=?', enumerate(ids))
            return {'id': key}

    @app.get('/api/courses')
    def list_courses():
        with store.read() as db:
            courses = []
            for row in db.execute('SELECT * FROM courses ORDER BY rowid'):
                item = _course_body(db, row['body'])
                item.update(subject_id=row['subject_id'], revision=row['revision'], archived=bool(row['archived']))
                courses.append(item)
            resources = {(course['id'], lesson['id']): lesson.get('resources', [])
                         for course in courses for unit in course['units'] for lesson in unit['lessons']}
            records = []
            for row in db.execute('SELECT * FROM lesson_records ORDER BY updated_at DESC'):
                value = dict(row)
                value.update(json.loads(value.pop('data')))
                # 概览和课堂使用同一份来源键。仅附在响应中，历史文件的页码和书签原样保留。
                current = resources.get((row['course_id'], row['lesson_id']), [])
                value['resource_keys'] = {r['id']: resource_key(m.Resource.model_validate(r)) for r in current}
                records.append(value)
            exam = db.execute("SELECT id,bank_id FROM exam_rounds WHERE json_extract(data,'$.status')='active'").fetchone()
            return {'subjects': subjects(), 'courses': courses, 'records': records,
                    'active': store.meta(db, 'active_lesson'), 'exam': dict(exam) if exam else None,
                    'last_material': last_material(db),
                    'generation': store.meta(db, 'generation')}

    @app.post('/api/courses')
    def save_course(request: m.CourseWrite):
        with store.transaction(request.generation) as db:
            c = request.course
            key = _subject(db, c.subject, c.template, request.subject_id)
            return _save(db, store, c, key, request.expected_revision, archived=request.archived,
                         materials=app.state.materials)

    @app.post('/api/courses/attachments')
    def add_local_file(request: m.FileSelect):
        return stage_local(store, request)

    @app.get('/api/courses/attachments/{key}')
    def show_attachment(key: str):
        path = asset(store, key)
        if not path.is_file():
            raise ValueError('请重新关联课程资料')
        return FileResponse(path, headers={'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'"})

    @app.post('/api/course-packages/preview')
    def preview(request: m.FileSelect):
        with read_package(store, request.path) as (course, fingerprint, _), store.read() as db:
            return _diff(db, course, fingerprint)

    @app.post('/api/course-packages/commit')
    def commit(request: m.CoursePackageCommit):
        with read_package(store, request.path, extract=True) as (course, fingerprint, staged):
            if request.fingerprint != fingerprint:
                raise HTTPException(409, '课程包已变化，请重新预览')
            with store.transaction(request.generation) as db:
                diff = _diff(db, course, fingerprint)
                if diff['existing']:
                    return {'id': course.id, 'revision': diff['revision'], 'changed': False}
                if diff['revision'] != request.expected_revision or diff['conflict'] and not request.replace_edited:
                    raise HTTPException(409, '课程存在本机修改或版本冲突，请核对差异')
                subject = _subject(db, course.subject, course.template, request.subject_id or diff['subject_id'])
                for key, file in staged.items():
                    target = asset(store, key)
                    target.parent.mkdir(exist_ok=True)
                    file.replace(target)
                return _save(db, store, course, subject, diff['revision'], fingerprint=fingerprint, edited=False)
