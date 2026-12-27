"""个人问题随学习库备份。关系只引用问题，不移动文章、资料或正式作答。"""
from hashlib import sha256
import json
import re
import sqlite3

from fastapi import HTTPException
from pydantic import ValidationError

from . import inquiry_models as m
from .store import Store, dumps, now, uid


def create_tables(db):
    for sql in """
        CREATE TABLE IF NOT EXISTS inquiries(
            id TEXT PRIMARY KEY, revision INTEGER NOT NULL, updated_at TEXT NOT NULL, data TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ix_inquiries_recent ON inquiries(updated_at DESC,id);
        CREATE TABLE IF NOT EXISTS inquiry_links(
            first_id TEXT NOT NULL REFERENCES inquiries(id), second_id TEXT NOT NULL REFERENCES inquiries(id),
            relation TEXT NOT NULL, archived INTEGER NOT NULL, PRIMARY KEY(first_id,second_id,relation));
        CREATE INDEX IF NOT EXISTS ix_inquiry_reverse ON inquiry_links(second_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ix_inquiry_merge ON inquiry_links(second_id) WHERE relation='merged';
        CREATE TABLE IF NOT EXISTS inquiry_reactions(
            inquiry_id TEXT NOT NULL REFERENCES inquiries(id), clue_id TEXT NOT NULL, state TEXT NOT NULL,
            updated_at TEXT NOT NULL, PRIMARY KEY(inquiry_id,clue_id));
        CREATE TABLE IF NOT EXISTS inquiry_reminders(id TEXT PRIMARY KEY,data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS inquiry_receipts(
            request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL)
    """.split(';'):
        if sql.strip():
            db.execute(sql)


def guard(db):
    if db.execute("SELECT 1 FROM exam_rounds WHERE json_extract(data,'$.status')='active'").fetchone():
        raise HTTPException(409, '计时考试进行中。交卷后可以继续查看个人问题和资料。')


def preferences(db):
    return m.Preferences.model_validate(Store.meta(db, 'inquiry.preferences') or {}).model_dump()


def check_revision(current, expected):
    if current != expected:
        raise HTTPException(409, '已有新的修改，本次没有覆盖。请保留当前输入，重新打开后核对。')


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def checked_receipt(db, request):
    fingerprint = digest(request.model_dump(exclude_unset=True))
    prior = db.execute('SELECT fingerprint,target FROM inquiry_receipts WHERE request_id=?',
                       (request.requestId,)).fetchone()
    if prior and prior[0] != fingerprint:
        raise HTTPException(409, '本次保存编号对应的内容已经改变，请核对上次保存结果。')
    return fingerprint, prior[1] if prior else None


def read(db, key):
    row = db.execute('SELECT data FROM inquiries WHERE id=?', (key,)).fetchone()
    if not row:
        raise HTTPException(404, '当前学习库里没有这个问题，请刷新后再试。')
    return json.loads(row[0])


def related(db, key):
    return [dict(id=other, title=title, relation=kind, revision=revision)
            for other, title, kind, revision in db.execute("""
        SELECT i.id,json_extract(i.data,'$.title'),l.relation,i.revision
        FROM inquiry_links l JOIN inquiries i ON i.id=l.second_id WHERE l.first_id=?
        UNION ALL
        SELECT i.id,json_extract(i.data,'$.title'),
               CASE l.relation WHEN 'child' THEN 'parent' WHEN 'merged' THEN 'mergedInto' ELSE 'related' END,
               i.revision FROM inquiry_links l JOIN inquiries i ON i.id=l.first_id WHERE l.second_id=?
    """, (key, key))]


def _save(db, data):
    try:
        m.Inquiry.model_validate(data)
    except ValidationError as exc:
        # 只回显固定的业务提示，不把模型异常中的私人选段或草稿写入日志。
        error = exc.errors(include_input=False)[0]
        raise ValueError(str(error.get('ctx', {}).get('error') or '问题内容不完整，请核对后保存。')) from None
    db.execute('''INSERT INTO inquiries VALUES(?,?,?,?) ON CONFLICT(id)
        DO UPDATE SET revision=excluded.revision,updated_at=excluded.updated_at,data=excluded.data''',
               (data['id'], data['revision'], data['updatedAt'], dumps(data)))


def _merged(db, key):
    return db.execute("SELECT 1 FROM inquiry_links WHERE second_id=? AND relation='merged'", (key,)).fetchone()


def _link(db, first, second, kind):
    if first == second or not second or kind not in ('related', 'child'):
        raise ValueError('请另选一个问题，并指定关联或子问题。')
    read(db, second)
    if _merged(db, first) or _merged(db, second):
        raise ValueError('该问题已合并，请先还原后再编辑。')
    if kind == 'child' and db.execute("""WITH RECURSIVE descendants(id) AS (
            SELECT ? UNION SELECT second_id FROM inquiry_links l JOIN descendants d ON l.first_id=d.id
            WHERE l.relation='child')
            SELECT 1 FROM descendants WHERE id=?""", (second, first)).fetchone():
        raise ValueError('上级问题不能再作为子问题。')
    if kind == 'related':
        first, second = sorted((first, second))
    db.execute('INSERT OR IGNORE INTO inquiry_links VALUES(?,?,?,0)', (first, second, kind))


def _merge(db, request):
    first, second = request.id, request.otherId
    if not second or first == second:
        raise ValueError('请选择另一个问题。')
    other = read(db, second)
    check_revision(other['revision'], request.otherRevision)
    if request.action == 'merge':
        if _merged(db, second) or db.execute(
                "SELECT 1 FROM inquiry_links WHERE first_id=? AND relation='merged'", (second,)).fetchone():
            raise ValueError('这个问题已有合并关系，请先还原后再合并。')
        db.execute("INSERT INTO inquiry_links VALUES(?,?,'merged',?)", (first, second, int(other['archived'])))
        other['archived'] = True
    else:
        row = db.execute("SELECT archived FROM inquiry_links WHERE first_id=? AND second_id=? AND relation='merged'",
                         (first, second)).fetchone()
        if not row:
            raise ValueError('这两个问题没有合并关系。')
        db.execute("DELETE FROM inquiry_links WHERE first_id=? AND second_id=? AND relation='merged'", (first, second))
        other['archived'] = bool(row[0])
    other.update(revision=other['revision'] + 1, updatedAt=now())
    _save(db, other)


def source_key(source):
    if source['kind'] == 'daily':
        return ['daily', source['channel'], source['date'], source['issue']]
    if source.get('courseId') and source.get('lessonId'):
        return ['lesson', source['courseId'], source['lessonId']]
    for key in ('inquiryId', 'materialId', 'bookId', 'questionId', 'noteId', 'fileId', 'url'):
        if source.get(key):
            return [key, source[key]]
    return [source['kind'], source['title']]


def evidence_key(source):
    quote = re.sub(r'\s+', '', source.get('quote', ''))
    location = ['noteId', 'clipId', 'questionId', 'question', 'resourceId', 'videoId', 'videoKey', 'handoutId',
                'handoutKey', 'seconds', 'page']
    if not quote:
        location.extend(['section', 'block', 'position', 'offset'])
    return source_key(source), quote, [source.get(k) for k in location]


def _evidence(data, request, source):
    items = data['evidence']
    if request.action == 'addEvidence':
        if not source:
            raise ValueError('请选择证据的原始来源。')
        key = evidence_key(source)
        if any(not item['removed'] and evidence_key(item['source']) == key for item in items):
            return False
        items.append(dict(id=uid(), createdAt=now(), source=source, relation=request.relation, nature=request.nature,
                          note=request.note, upstream=request.upstream, removed=False))
        if data['status'] == 'new':
            data['status'] = 'exploring'
        return True
    item = next((e for e in items if e['id'] == request.evidenceId), None)
    if not item:
        raise ValueError('没有找到这条证据，请刷新问题。')
    if request.action == 'editEvidence':
        item.update(request.model_dump(exclude_unset=True, include={'relation', 'nature', 'note', 'upstream'}))
    else:
        removing = request.action == 'removeEvidence'
        if not removing and any(e['id'] != item['id'] and not e['removed']
                                and evidence_key(e['source']) == evidence_key(item['source']) for e in items):
            raise ValueError('同一选段已经加入了这个问题，无需重复恢复。')
        item['removed'] = removing
    return True


def _record(data, request):
    if not request.text.strip():
        raise ValueError('请先写下你自己的想法。')
    if not set(request.evidenceIds) <= {e['id'] for e in data['evidence'] if not e['removed']}:
        raise ValueError('有证据已经解除关联，请重新选择。')
    entry = dict(id=uid(), createdAt=now(), text=request.text, evidenceIds=request.evidenceIds)
    if request.action == 'check':
        if not request.basis.strip():
            raise ValueError('请说明实际观察或验证依据。')
        data['checks'].append(dict(**entry, basis=request.basis, verified=request.verified))
        if request.verified:
            data['status'] = 'verified'
        elif data['status'] in ('new', 'verified'):
            data['status'] = 'exploring'
    else:
        data['versions'].append(dict(**entry, kind=request.action, reason=request.reason, uncertain=request.uncertain))
        if request.action == 'explain':
            data.update(status='explained', draft='', draftReason='', draftUncertain='', draftEvidenceIds=[])


def _change(db, data, request, source):
    action = request.action
    if action == 'edit':
        fields = request.model_dump(include=set(m.Fields.model_fields), exclude_unset=True, exclude_none=True)
        if fields.get('status') == 'verified' and data['status'] != 'verified':
            raise ValueError('请在验证记录里确认验证内容和依据。')
        if 'title' in fields:
            fields['title'] = fields['title'].strip()
        data.update(fields)
    elif action in ('addEvidence', 'editEvidence', 'removeEvidence', 'restoreEvidence'):
        return _evidence(data, request, source)
    elif action == 'saveNote':
        from .materials import insert_material
        name = request.title.strip()
        if not name or len(name) > 200 or not request.text.strip():
            raise ValueError('请填写不超过 200 字的笔记标题，并写下对照结果。')
        material_id = uid()
        insert_material(db, material_id, now(), 'note', name, body=request.text)
        source = dict(kind='note', title=name, materialId=material_id, quote=request.text)
        return _evidence(data, request.model_copy(update={'action': 'addEvidence', 'nature': '个人观察'}), source)
    elif action in ('explain', 'check', 'recall'):
        _record(data, request)
    elif action == 'link':
        _link(db, data['id'], request.otherId, request.relation if 'relation' in request.model_fields_set else 'related')
    elif action == 'unlink':
        db.execute("""DELETE FROM inquiry_links WHERE relation!='merged' AND
                      ((first_id=? AND second_id=?) OR (second_id=? AND first_id=?))""",
                   (request.id, request.otherId, request.otherId, request.id))
    elif action in ('merge', 'unmerge'):
        _merge(db, request)
    return True


def mutate(db, request, resolve):
    fingerprint, prior = checked_receipt(db, request)
    if prior:
        return read(db, prior)
    stamp = now()
    source = resolve(request.source) if request.source else None
    if request.action == 'create':
        title = request.title.strip()
        if not title and source:
            title = '这里还没弄懂 · ' + (source.get('quote') or source['title'])[:120]
        data = m.Fields(title=title, initial=request.initial, next=request.next, draft=request.draft).model_dump()
        data.update(id=uid(), source=source, revision=1, createdAt=stamp, updatedAt=stamp,
                    evidence=[], versions=[], checks=[])
        _save(db, data)
        if request.parentId:
            _link(db, request.parentId, data['id'], 'child')
        if request.relatedId:
            _link(db, request.relatedId, data['id'], 'related')
    else:
        data = read(db, request.id)
        check_revision(data['revision'], request.revision)
        if _merged(db, request.id):
            raise HTTPException(409, '此问题已合并，原记录已保留。请先在主问题中还原。')
        if _change(db, data, request, source):
            data.update(revision=data['revision'] + 1, updatedAt=stamp)
            _save(db, data)
    db.execute("INSERT INTO inquiry_receipts VALUES(?,?,'inquiry',?)", (request.requestId, fingerprint, data['id']))
    return data


def remind(db, request, resolve):
    fingerprint, prior = checked_receipt(db, request)
    supplied = request.source.model_dump(exclude_none=True, exclude_unset=True)
    key = prior or digest(source_key(supplied))
    row = db.execute('SELECT data FROM inquiry_reminders WHERE id=?', (key,)).fetchone()
    current = json.loads(row[0]) if row else {}
    if prior:
        return current
    check_revision(current.get('revision', 0), request.revision)
    # 留话可以在原文离线时处理。新增或更换位置仍然必须核对真实来源。
    source = current['source'] if supplied == current.get('source') else resolve(request.source)
    stamp = now()
    data = dict(id=key, source=source, next=request.next, nextDone=request.nextDone, revision=request.revision + 1,
                createdAt=current.get('createdAt', stamp), updatedAt=stamp)
    db.execute('''INSERT INTO inquiry_reminders VALUES(?,?) ON CONFLICT(id)
                  DO UPDATE SET data=excluded.data''', (key, dumps(data)))
    db.execute("INSERT INTO inquiry_receipts VALUES(?,?,'reminder',?)", (request.requestId, fingerprint, key))
    return data


def daily_counts(db, channel):
    """用稳定身份统计仍有关联的问题，同一篇的多条证据只算一个问题。"""
    if db.execute("SELECT 1 FROM exam_rounds WHERE json_extract(data,'$.status')='active'").fetchone():
        return {}
    rows = db.execute("""
        WITH sources(id,s) AS (
            SELECT id,json_extract(data,'$.source') FROM inquiries
            UNION ALL
            SELECT i.id,json_extract(e.value,'$.source') FROM inquiries i, json_each(i.data,'$.evidence') e
            WHERE json_extract(e.value,'$.removed')=0)
        SELECT json_extract(s,'$.date'),json_extract(s,'$.issue'),count(DISTINCT id)
        FROM sources WHERE json_extract(s,'$.kind')='daily' AND json_extract(s,'$.channel')=?
        GROUP BY 1,2""", (channel,))
    return {(day, issue): count for day, issue, count in rows}


def validate_backup(db):
    """无此功能的旧库可直接恢复。已存在的表要一起核验，原文离线不影响个人资料恢复。"""
    tables = {row[0].lower() for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {'inquiries', 'inquiry_reactions', 'inquiry_links', 'inquiry_receipts', 'inquiry_reminders'}
    try:
        preferences(db)
        if not expected.intersection(tables):
            return
        if expected - tables:
            raise ValueError
        ids = set()
        for key, revision, stamp, raw, valid in db.execute('SELECT *,json_valid(data) FROM inquiries'):
            data = m.Inquiry.model_validate_json(raw)
            if (not valid or key != data.id or revision != data.revision or stamp != data.updatedAt
                    or key in ids or not 0 < revision < 2**63-1 or data.model_fields_set != m.Inquiry.model_fields.keys()
                    or any('removed' not in e.model_fields_set for e in data.evidence)):
                raise ValueError
            ids.add(key)
        reminders = set()
        for key, raw in db.execute('SELECT id,data FROM inquiry_reminders'):
            item = m.Reminder.model_validate_json(raw)
            if key != item.id or key != digest(source_key(item.source.model_dump())) or key in reminders:
                raise ValueError
            reminders.add(key)
        for first, second, kind, archived in db.execute('SELECT * FROM inquiry_links'):
            if (first == second or first not in ids or second not in ids or kind not in ('child', 'related', 'merged')
                    or archived not in (0, 1)):
                raise ValueError
        for key, clue, state, stamp in db.execute('SELECT * FROM inquiry_reactions'):
            if key not in ids or not re.fullmatch('[0-9a-f]{64}', clue):
                raise ValueError
            m.ClueWrite(generation='check', inquiryId=key, id=clue, state=state)
            m.Record(id=clue, createdAt=stamp)
        for key, fingerprint, kind, target in db.execute('SELECT * FROM inquiry_receipts'):
            if (not key or not re.fullmatch('[0-9a-f]{64}', fingerprint)
                    or target not in {'inquiry': ids, 'reminder': reminders}[kind]):
                raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError, RecursionError, sqlite3.DatabaseError):
        raise ValueError('备份中的个人问题、证据或留话损坏，请核对备份。') from None
