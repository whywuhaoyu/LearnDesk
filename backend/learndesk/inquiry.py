"""我的问题、留话、本地资料检索与阅读线索。所有命令只写入当前资料库。"""
from datetime import date, datetime, timedelta
import json
from typing import Literal

from fastapi import HTTPException, Query

from . import inquiry_library as library, inquiry_models as m, inquiry_store as records
from .daily_archive import BEIJING
from .daily_library import searchable, snippet
from .store import now


def _day(stamp):
    return datetime.fromisoformat(stamp).astimezone(BEIJING).date()


def _summary(data, clue_count=0, match=''):
    fields = {k: v for k, v in data.items() if k not in ('evidence', 'versions', 'checks', 'trail')}
    return dict(**fields, current=library.current(data), evidenceCount=sum(not e['removed'] for e in data['evidence']),
                clueCount=clue_count, snippet=match)


def _detail(db, generation, data, clues=()):
    return {**data, **_summary(data, sum(c['state'] == 'new' for c in clues)),
            'generation': generation, 'related': records.related(db, data['id']),
            'clues': list(clues)}


def _texts(data):
    yield from (data['title'], data['initial'], data['draft'], data['next'], data['draftReason'], data['draftUncertain'])
    for source in [data.get('source'), *data['trail']]:
        if source:
            yield from (source.get(k, '') for k in ('title', 'quote', 'section', 'courseTitle', 'fields', 'date', 'issue'))
    for e in data['evidence']:
        if not e['removed']:
            yield from (e['note'], e['upstream'], e['source']['title'], e['source'].get('quote', ''))
    for v in data['versions']:
        yield from (v['text'], v['reason'], v['uncertain'])
    for check in data['checks']:
        yield from (check['text'], check['basis'])


def _matching(rows, words, view, source, course, evidence, start, end, status, domain, issue, material, book, channel, source_date):
    recent = date.fromisoformat(library.today()) - timedelta(days=30)
    for data in rows:
        if view != 'any' and (view == 'archived') != data['archived']:
            continue
        if (view == 'paused' and not data['paused']
                or view == 'recent' and (_day(data['updatedAt']) < recent or data['paused'])
                or view == 'explained' and not library.current(data)
                or view == 'verify' and data['status'] != 'explained'
                or status and data['status'] != status):
            continue
        evidence_items = [e for e in data['evidence'] if not e['removed']]
        if evidence is not None and bool(evidence_items) != evidence:
            continue
        if start and _day(data['updatedAt']) < start or end and _day(data['updatedAt']) > end:
            continue
        if source or course or domain or issue or material or book or channel or source_date:
            sources = [data.get('source') or {}, *(e['source'] for e in evidence_items)]
            matches = [s for s in sources
                       if (not source or s.get('kind') == source) and (not course or s.get('courseId') == course)
                       and (not issue or s.get('issue') == issue) and (not material or s.get('materialId') == material)
                       and (not book or s.get('bookId') == book) and (not channel or s.get('channel') == channel)
                       and (not source_date or s.get('date') == source_date)
                       and (not domain or domain == s.get('domain') or domain in s.get('fields', ''))]
            if not matches:
                continue
            if material or book:
                data['relatedSources'] = list({json.dumps(s, sort_keys=True): s for s in matches}.values())
        match = ''
        if words:
            terms = set(words)
            remaining = terms.copy()
            best = (0, 0)
            for text in _texts(data):
                normal = searchable(text)
                hits = {word for word in terms if word in normal}
                if not hits:
                    continue
                # 多个词可以分散在标题与正文中。优先回显同段命中最多内容的字段，
                # 避免标题仅命中编号时，把真正匹配的解释和证据藏起来。
                score = (sum(map(len, hits)), len(hits))
                if score > best:
                    match = snippet(text, hits)
                    best = score
                remaining -= hits
                if hits == terms:
                    break
            if remaining:
                continue
        yield data, match


def register(app, store):
    folder = store.root / 'daily'
    index = library.ArticleIndex(folder)

    def context(db):
        records.guard(db)
        return store.meta(db, 'generation'), records.preferences(db)

    @app.get('/api/inquiries')
    def inquiries(q: str = Query('', max_length=1000), offset: int = Query(0, ge=0), limit: int = Query(40, ge=1, le=200),
                  view: Literal['all', 'any', 'recent', 'clues', 'explained', 'verify', 'paused', 'archived'] = 'all',
                  source: str = '', courseId: str = '', fromDay: date | None = None, toDay: date | None = None,
                  evidence: bool | None = None, sort: Literal['recent', 'oldest'] = 'recent', status: str = '',
                  domain: str = '', issue: str = '', materialId: str = '', bookId: str = '', channel: str = '',
                  sourceDate: str = ''):
        with store.read() as db:
            generation, prefs = context(db)
            order = 'ASC' if sort == 'oldest' else 'DESC'
            rows = db.execute(f"""SELECT data FROM inquiries ORDER BY
                json_extract(data,'$.pinned') DESC,updated_at {order},id""")
            matches = _matching((json.loads(row[0]) for row in rows), searchable(q).split(), view, source, courseId,
                                evidence, fromDay, toDay, status, domain, issue, materialId, bookId, channel, sourceDate)
            selected, total = [], 0
            for row in matches:
                if view == 'clues' or offset <= total < offset + limit:
                    selected.append(row)
                total += 1
            clues = index.find(db, generation, [data for data, _ in selected], 'list', prefs)
            if view == 'clues':
                selected = [(data, match) for data, match in selected if clues.get(data['id'], 0)]
                total = len(selected)
                selected = selected[offset:offset + limit]
            items = [_summary(data, clues.get(data['id'], 0), match) for data, match in selected]
            return dict(generation=generation, items=items, total=total, preferences=prefs)

    @app.post('/api/inquiries')
    def change_inquiry(request: m.Command):
        with store.transaction(request.generation) as db:
            records.guard(db)
            data = records.mutate(db, request, lambda source: library.resolve(folder, source, db))
            # 先提交个人记录，关联检索由问题详情和阅读入口按需进行。
            return _detail(db, request.generation, data)

    @app.post('/api/inquiries/preferences')
    def set_preferences(request: m.PreferenceWrite):
        with store.transaction(request.generation) as db:
            _, prefs = context(db)
            fields = request.model_dump(exclude_unset=True, exclude={'generation', 'revision'})
            if all(prefs[k] == value for k, value in fields.items()):
                return prefs
            records.check_revision(prefs['revision'], request.revision)
            prefs.update(**fields, revision=request.revision + 1)
            store.set_meta(db, 'inquiry.preferences', prefs)
            return prefs

    @app.get('/api/inquiries/reminders')
    def reminders():
        with store.read() as db:
            generation, _ = context(db)
            rows = db.execute("SELECT data FROM inquiry_reminders ORDER BY json_extract(data,'$.updatedAt') DESC")
            return dict(generation=generation, items=[json.loads(row[0]) for row in rows])

    @app.post('/api/inquiries/reminders')
    def change_reminder(request: m.ReminderWrite):
        with store.transaction(request.generation) as db:
            records.guard(db)
            return records.remind(db, request, lambda source: library.resolve(folder, source, db))

    @app.get('/api/inquiries/encounter')
    def encounter(courseId: str = '', shown: str = Query('', max_length=256)):
        """首页只返回一个旧问题、原句或检验题面，不返回作答、题解、笔记或草稿。"""
        with store.read() as db:
            generation, prefs = context(db)
            result = dict(generation=generation, item=None)
            if not prefs['enabled'] or not prefs['encounters']:
                return result
            today = date.fromisoformat(library.today())
            before, week = today - timedelta(days=7), today.toordinal() // 7
            # 只取符合条件的标识，轮换后再加载至多 16 份完整内容。已展示的当天只核对原记录。
            query = """SELECT id FROM inquiries WHERE updated_at<?
                       AND NOT json_extract(data,'$.archived') AND NOT json_extract(data,'$.paused')
                       AND (? OR json_extract(data,'$.status')<>'verified')
                       AND (json_extract(data,'$.initial')<>'' OR json_extract(data,'$.source') IS NOT NULL
                            OR json_array_length(data,'$.versions')>0
                            OR EXISTS (SELECT 1 FROM json_each(data,'$.evidence') e
                                       WHERE NOT json_extract(e.value,'$.removed')))"""
            args = [before.isoformat(), prefs['solved']]
            if shown:
                query += ' AND id=?'
                args.append(shown)
            ids = [r[0] for r in db.execute(query+' ORDER BY updated_at,id', args)]
            candidates = []
            if ids:
                start = week % len(ids)
                sample = [records.read(db, ids[(start+n) % len(ids)]) for n in range(min(len(ids), 16))]
                counts = index.find(db, generation, sample, 'list', prefs) if prefs['home'] else {}
                row = max(sample, key=lambda q: (bool(counts.get(q['id'])),
                          bool(courseId and (q['source'] or {}).get('courseId') == courseId)))
                candidates.append(dict(id=row['id'], kind='inquiry', title=row['title'], hasSource=bool(row['source']),
                                       date=_day(row['createdAt']).isoformat(), clues=bool(counts.get(row['id']))))
            if not shown or not candidates:
                candidates.extend(library.reading_encounters(folder, db, before, week))
            if shown:
                result['item'] = next((c for c in candidates if c['id'] == shown), None)
            elif candidates:
                result['item'] = candidates[0] if candidates[0].get('clues') else candidates[week % len(candidates)]
            return result

    @app.get('/api/inquiries/recall')
    def recall():
        """今天只需要各题库的数量和可续接轮次，避免把题面、解析或作答带到首页。"""
        with store.read() as db:
            generation, _ = context(db)
            banks = {row[0]: dict(bankId=row[0], weak=0, roundTotal=0, roundRemaining=0)
                     for row in db.execute('SELECT id FROM banks ORDER BY created_at,id')}
            for bank, count in db.execute("""
                    SELECT q.bank_id,COUNT(*) FROM progress p JOIN questions q ON q.id=p.question_id
                    WHERE NOT json_extract(q.data,'$.archived') AND json_extract(p.data,'$.last_id')<>''
                    AND json_extract(p.data,'$.mastery') IN ('unknown','learning','familiar') GROUP BY q.bank_id"""):
                banks[bank]['weak'] = count
            for bank, rid, total, remaining in db.execute("""
                    SELECT r.bank_id,r.id,COUNT(*),SUM(json_extract(i.data,'$.finished_at') IS NULL)
                    FROM review_rounds r JOIN review_items i ON i.round_id=r.id
                    WHERE json_extract(r.data,'$.status')='active' GROUP BY r.id HAVING SUM(
                    json_extract(i.data,'$.finished_at') IS NULL)>0 ORDER BY r.created_at,r.id"""):
                banks[bank].update(roundId=rid, roundTotal=total, roundRemaining=remaining)
            return dict(generation=generation, banks=list(banks.values()))

    @app.get('/api/inquiries/weekly')
    def weekly(fromDay: date, toDay: date):
        if fromDay > toDay:
            raise ValueError('起始日期应当早于或等于结束日期。')
        with store.read() as db:
            generation, _ = context(db)
            items = []
            for raw, in db.execute('SELECT data FROM inquiries ORDER BY updated_at DESC,id'):
                data = json.loads(raw)
                moments = [data, *data['versions'], *data['checks'], *(e for e in data['evidence'] if not e['removed'])]
                if any(fromDay <= _day(item['createdAt']) <= toDay for item in moments):
                    items.append(_detail(db, generation, data))
            return dict(generation=generation, items=items)

    @app.get('/api/inquiries/search')
    def search(q: str = Query('', max_length=1000), offset: int = Query(0, ge=0), limit: int = Query(40, ge=1, le=200)):
        with store.read() as db:
            generation, _ = context(db)
            items, total, seen = [], 0, set()
            pages = index.pages_for(generation) if q.strip() else []
            for source in library.search_sources(db, pages, q):
                key = records.digest(source)
                if key not in seen:
                    seen.add(key)
                    if offset <= total < offset+limit:
                        items.append(source)
                    total += 1
            return dict(generation=generation, items=items, total=total)

    @app.get('/api/inquiries/clues')
    def clues(scope: Literal['home', 'daily', 'manual'], date: str = '', issue: str = '', channel: str = '', id: str = ''):
        if scope == 'daily' and not (date and issue and channel):
            raise ValueError('请同时指定归档、日期和篇号。')
        with store.read() as db:
            generation, prefs = context(db)
            if scope == 'manual':
                rows = [records.read(db, id)]
            elif prefs['enabled'] and prefs[scope]:
                rows = [json.loads(row[0]) for row in db.execute("""SELECT data FROM inquiries
                        WHERE json_extract(data,'$.paused')=0 AND json_extract(data,'$.archived')=0
                        ORDER BY updated_at DESC,id""")]
            else:
                rows = []
            found = index.find(db, generation, rows, scope, prefs, date, issue, channel)
            items = [clue for group in found.values() for clue in group]
            items.sort(key=lambda c: (c['state'] == 'new', c['level'] == 'strong', c['source']['date'],
                                      c['updatedAt']), reverse=True)
            return dict(generation=generation, items=items, preferences=prefs)

    @app.post('/api/inquiries/clues')
    def change_clue(request: m.ClueWrite):
        import re
        if not re.fullmatch('[0-9a-f]{64}', request.id):
            raise ValueError('线索标识无效，请刷新后再试。')
        with store.transaction(request.generation) as db:
            records.guard(db)
            records.read(db, request.inquiryId)
            # 事务已持有写锁。在同一事务中按七天时限核对，迟到的已读回执不能覆盖新的暂放或忽略。
            key = request.inquiryId, request.id
            previous = db.execute('SELECT state,updated_at FROM inquiry_reactions WHERE inquiry_id=? AND clue_id=?',
                                  key).fetchone()
            state = library.reaction_state(previous)
            stale = (request.state == 'seen' and state != 'new'
                     or request.state == 'later' and state in ('dismissed', 'muted'))
            if state != request.state and not stale:
                db.execute("""INSERT INTO inquiry_reactions VALUES(?,?,?,?)
                    ON CONFLICT(inquiry_id,clue_id) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at""",
                           (*key, request.state, now()))
        return {'ok': True}

    @app.post('/api/inquiries/preview')
    def preview(request: m.Origin):
        with store.read() as db:
            generation, _ = context(db)
            if generation != request.generation:
                raise HTTPException(409, '资料库已切换，请重新选择资料。')
            return library.preview(folder, request.source.model_dump(exclude_none=True, exclude_unset=True))

    @app.get('/api/inquiries/{inquiry_id}')
    def detail(inquiry_id: str):
        with store.read() as db:
            generation, prefs = context(db)
            data = records.read(db, inquiry_id)
            found = index.find(db, generation, [data], 'history', prefs)
            return _detail(db, generation, data, found.get(inquiry_id, ()))
