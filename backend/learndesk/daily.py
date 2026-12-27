"""每日阅读独立于课程续学和正式题库。答题证据只在用户启用时进入本机交换目录。"""
from datetime import datetime
import json
import re
import sqlite3
from typing import Literal

from fastapi import HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import daily_archive as archive
from . import daily_library as library
from . import daily_media
from .inquiry_store import daily_counts
from .daily_study import decode, empty, quiz_for, record_review, review_plan
from .store import dumps, now


def create_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS daily_readings(
        channel TEXT NOT NULL, day TEXT NOT NULL, issue TEXT NOT NULL, title TEXT NOT NULL,
        revision INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(channel, day, issue))''')


class DailyWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    generation: str = Field(min_length=1, max_length=64)


class DailySource(DailyWrite):
    source: str = Field(min_length=1, max_length=1024)
    feedback: bool


class DailyUpdate(DailyWrite):
    issue: str = Field(pattern='^' + archive.ISSUE + '$')
    version: str = Field(pattern='^[0-9a-f]{64}$')
    channel: str = Field(pattern='^[0-9a-f]{64}$')
    revision: int = Field(ge=0)


class DailyAnchor(BaseModel):
    model_config = ConfigDict(extra='forbid')
    section: str = Field(max_length=500)
    block: int = Field(ge=0, le=1000000)
    ratio: float = Field(ge=0, le=1)


class DailyClip(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(min_length=1, max_length=80)
    quote: str = Field(min_length=1, max_length=4000)
    thought: str = Field(default='', max_length=4000)
    section: str = Field(default='', max_length=500)
    block: int = Field(ge=0, le=1000000)
    version: str | None = Field(default=None, pattern='^[0-9a-f]{64}$')
    contentVersion: str | None = Field(default=None, pattern='^[0-9a-f]{64}$')


class DailyReadingFields(BaseModel):
    note: str = Field(max_length=20000)
    offset: int = Field(ge=0, le=10000000)
    read: bool
    unfolded: bool
    guess: int | None = Field(default=None, ge=0, le=4)
    favorite: bool = False
    percent: int = Field(default=0, ge=0, le=100)
    anchor: DailyAnchor | None = None
    reflection: Literal['', 'understood', 'unsure', 'deeper'] = ''
    clips: list[DailyClip] = Field(default_factory=list, max_length=250)

    @field_validator('clips')
    @classmethod
    def unique_clips(cls, clips):
        if len({clip.id for clip in clips}) != len(clips):
            raise ValueError('同一摘录不能重复保存。')
        return clips


# 与备份共用阅读字段约束。请求还需核对当前库、题面和修订号。
class DailyReading(DailyReadingFields, DailyUpdate):
    pass


class DailyReview(DailyUpdate):
    result: Literal['again', 'effort', 'easy']


class DailyFavorite(DailyUpdate):
    favorite: bool


class DailyAction(DailyUpdate):
    number: int = Field(ge=1, le=3)
    action: Literal['draft', 'hint', 'pass', 'reveal', 'submit']
    answer: str = Field(default='', max_length=32)


def _entry(db, channel, day, issue):
    row = db.execute('SELECT revision,data FROM daily_readings WHERE channel=? AND day=? AND issue=?',
                     (channel, day, issue)).fetchone()
    if row:
        return row['revision'], decode(row['data'])
    return 0, empty()


def _last_sequence(quiz):
    return max(quiz.get('seqFloor', 0), quiz['events'][-1]['seq'] if quiz['events'] else 0)


def restore_privacy(store, db, prior=None):
    """代次随恢复变化，保留最初代次辨认同库回滚。异库不得沿用本机反馈授权或补送备份中的历史。"""
    identity = store.meta(db, 'library_id') or store.meta(db, 'generation')
    store.set_meta(db, 'library_id', identity)
    if prior is not None and identity and identity == (store.meta(prior, 'library_id') or store.meta(prior, 'generation')):
        if mark_previous(db, prior):
            store.set_meta(db, 'daily_feedback_blocked', bool(store.meta(prior, 'daily_feedback_blocked')))
            return
    store.set_meta(db, 'daily_feedback_blocked', True)
    for channel, day, issue, data in db.execute('SELECT channel,day,issue,data FROM daily_readings'):
        state = json.loads(data)
        changed = False
        for quiz in state['quizzes'].values():
            if quiz['events']:
                quiz['localThrough'] = _last_sequence(quiz)
                changed = True
        if changed:
            db.execute('UPDATE daily_readings SET data=? WHERE channel=? AND day=? AND issue=?',
                       (dumps(state), channel, day, issue))


def mark_previous(db, prior):
    """恢复旧进度时，只保留曾经接触过的题号和序号上界。不能把恢复后的复答当成独立首答。"""
    from .backup_validation import daily_record
    complete = True
    cursor = None
    while True:
        try:
            if cursor is None:
                cursor = prior.execute('SELECT channel,day,issue,title,revision,data,json_valid(data) FROM daily_readings')
            record = cursor.fetchone()
        except sqlite3.DatabaseError:
            # 仅容忍旧库的读取异常。写入新库出错时仍须中止恢复。
            return False
        if record is None:
            break
        try:
            previous = daily_record(record)
        except ValueError:
            # 原库有损坏时保全原件，仍允许从已验证的备份恢复，无法核准的反馈一律暂停。
            complete = False
            continue
        channel, day, issue, title = record[:4]
        row = db.execute('SELECT data FROM daily_readings WHERE channel=? AND day=? AND issue=?',
                         (channel, day, issue)).fetchone()
        state = json.loads(row[0]) if row else empty()
        changed = False
        for key, past in previous['quizzes'].items():
            target = quiz_for(state, key)
            if past.get('localThrough', 0) > target.get('localThrough', 0):
                target['localThrough'] = past['localThrough']
                target['seqFloor'] = max(_last_sequence(past), _last_sequence(target))
                changed = True
            present = {e['id'] for e in target['events']}
            missing = {e['number'] for e in past['events'] if e['id'] not in present}
            missing.update(past.get('previous', []))
            if missing:
                target['previous'] = sorted(missing.union(target.get('previous', [])))
                target['seqFloor'] = max(_last_sequence(past), _last_sequence(target))
                changed = True
        if changed:
            db.execute('''INSERT INTO daily_readings VALUES(?,?,?,?,0,?)
                ON CONFLICT(channel,day,issue) DO UPDATE SET data=excluded.data''',
                       (channel, day, issue, title, dumps(state)))
    return complete


def _published_sequences(folder, channel):
    """只取该归档已投递的序号上界，换库不能继承旧库的答案或首答状态。"""
    result = {}
    try:
        inbox = archive.local_file(archive.mailbox(folder, channel) / 'events')
        for path in inbox.glob('*.json'):
            try:
                event = archive.read_json(path)
                if path.stem != event['id'] or archive.fact_id({'channel': channel}, event) != event['id']:
                    continue
                key = (event['date'], event['issue'], event['version'])
                if type(event['seq']) is int:
                    result[key] = max(result.get(key, 0), event['seq'])
            except (OSError, KeyError, TypeError, ValueError):
                continue  # 交接程序仍单独核对损坏或冲突的原件。
    except (ValueError, OSError):
        pass  # 交换目录不可用不能阻止本机作答。
    return result


def _events(quiz, number):
    return [e for e in quiz['events'] if e['number'] == number]


def _acknowledged(folder):
    try:
        return archive.received_ids(folder) or set()
    except (OSError, ValueError):
        return None


def _event_file(folder, key):
    if not isinstance(key, str) or not re.fullmatch('[0-9a-f]{32}', key):
        raise ValueError('作答标识不正确。')
    return archive.local_file(folder / 'events' / (key + '.json'))


def _fact(doc, event):
    fact = {k: event[k] for k in ('at', 'seq', 'number', 'action', 'answer', 'correct',
                                  'hints', 'revealed', 'attempt')}
    fact.update({k: doc[k] for k in ('date', 'issue', 'version')})
    if event.get('previous'):
        fact['previous'] = True
    fact['id'] = event.get('id') or archive.fact_id(doc, fact)
    archive.validate_fact(doc, fact)
    return fact


def _delivery(folder, doc, quiz):
    shared = [e for e in quiz['events'] if e['shared'] and e['seq'] > quiz.get('localThrough', 0)]
    if not shared:
        return 'local'
    received = _acknowledged(folder)
    if received is None:
        return 'conflict'
    waiting = [e for e in shared if e['id'] not in received]
    if not waiting:
        return 'received'
    try:
        for event in waiting:
            path = _event_file(folder, event['id'])
            if not path.exists():
                return 'failed'
            if archive.read_json(path) != _fact(doc, event):
                return 'conflict'
        return 'pending'
    except ValueError:
        return 'conflict'
    except OSError:
        return 'failed'


def _export(folder, doc, quiz):
    # 先提交本机记录，再投递独立的事实文件。只挑选白名单字段，笔记和草稿不出库。
    received = _acknowledged(folder)
    if received is None:
        return
    for event in quiz['events']:
        if not event['shared'] or event['seq'] <= quiz.get('localThrough', 0) or event['id'] in received:
            continue
        path = _event_file(folder, event['id'])
        if not path.exists():
            try:
                archive.write_json(path, _fact(doc, event), create_only=True)
            except FileExistsError:
                # 交由 _delivery 对照实际内容，区分已交付和冲突。
                pass


def _respond(folder, state, rev, doc, pack, enabled):
    quiz = quiz_for(state, doc['version'])
    questions = []
    if pack:
        for n, (question, solution) in enumerate(zip(doc['questions'], pack['solutions']), 1):
            events = _events(quiz, n)
            hints = sum(e['action'] == 'hint' for e in events)
            reveal = any(e['action'] == 'reveal' or e['correct'] for e in events)
            item = dict(**question, draft=quiz['drafts'][n-1], events=events, hints=solution['hints'][:hints])
            if reveal:
                item.update(answer=solution['answer'], explanation=solution['explanation'])
            questions.append(item)
    return dict(revision=rev, questions=questions, cursor=quiz['cursor'], feedback=enabled,
                recall=pack.get('recall', '') if pack else '', review=review_plan(state, quiz),
                delivery=_delivery(archive.mailbox(folder, doc['channel']), doc, quiz),
                **{k: state[k] for k in empty() if k != 'quizzes'})


def _apply(quiz, request, doc, pack, enabled):
    n, action = request.number, request.action
    events = _events(quiz, n)
    if any(e['correct'] for e in events):
        raise ValueError('本题已经答对，首答和复答已保留。')
    quiz['cursor'] = n
    if action == 'draft':
        if doc and doc['questions'][n-1]['options'] and request.answer:
            archive.normalize(doc['questions'][n-1], request.answer)
        quiz['drafts'][n-1] = request.answer
        return
    question, solution = doc['questions'][n-1], pack['solutions'][n-1]
    hints = sum(e['action'] == 'hint' for e in events)
    revealed = any(e['action'] == 'reveal' for e in events)
    attempts = sum(e['action'] == 'submit' for e in events)
    if action == 'hint':
        if hints >= 2 or revealed:
            raise ValueError('本题没有更多提示。')
        hints += 1
    if action == 'reveal':
        if revealed or not (attempts or any(e['action'] == 'pass' for e in events)):
            raise ValueError('请先尝试作答或选择“暂时不会”。')
        revealed = True
    if action == 'pass' and (revealed or (events and events[-1]['action'] == 'pass')):
        raise ValueError('这一步已经记录，请继续作答。')
    answer, correct = '', None
    if action == 'submit':
        answer = archive.normalize(question, request.answer)
        correct = answer == archive.normalize(question, solution['answer'])
        attempts += 1
    if action != 'hint':
        quiz['drafts'][n-1] = ''
    event = dict(at=now(), seq=_last_sequence(quiz)+1, number=n,
                 action=action, answer=answer, correct=correct, hints=hints,
                 revealed=revealed, attempt=attempts, shared=enabled)
    if n in quiz.get('previous', []):
        event['previous'] = True
    event['id'] = _fact(doc, event)['id']
    quiz['events'].append(event)


def register(app, store):
    folder = store.root / 'daily'
    read_page = library.reader(folder)
    published = {}

    def load(day, issue):
        try:
            if day > datetime.now(archive.BEIJING).date().isoformat():
                raise ValueError('尚未到归档日期。')
            source = archive.connection(folder)
            entries = archive.directory(source['source'])
            doc = archive.article(source['source'], archive.find_entry(entries, day, issue))
            return source, doc, archive.lesson(folder, doc), entries
        except (KeyError, ValueError, OSError) as error:
            raise ValueError('无法读取这篇归档，请在每日阅读中刷新或重新选择目录。') from error

    @app.post('/api/daily/source')
    def connect(request: DailySource):
        with store.transaction(request.generation) as db:
            try:
                previous = archive.connection(folder)
            except ValueError:
                previous = {'source': ''}
            if request.feedback or previous['source'] != request.source:
                try:
                    archive.directory(request.source)
                except (OSError, ValueError) as error:
                    raise ValueError('找不到有效的每日阅读目录。请选择归档中的 00-每日阅读.md，或输入它所在的文件夹。') from error
            archive.write_json(folder / 'source.json', dict(source=request.source, feedback=request.feedback))
            store.set_meta(db, 'daily_feedback_blocked', False)
        return {'ok': True}

    @app.get('/api/daily')
    def catalogue(history: bool = False, q: str = Query('', max_length=200)):
        today = datetime.now(archive.BEIJING).date().isoformat()
        result = dict(today=today, source='', feedback=False, notice='', items=[])
        try:
            source = archive.connection(folder)
            result.update(source)
            if not source['source']:
                with store.read() as db:
                    result['generation'] = store.meta(db, 'generation')
                return result
            entries = archive.directory(source['source'])
        except (ValueError, OSError):
            entries = {}
            result['notice'] = '暂时读不到每日阅读目录，原有记录已保留。请检查归档位置。'
        history = history or bool(q.strip())
        with store.read() as db:
            result['generation'] = store.meta(db, 'generation')
            if store.meta(db, 'daily_feedback_blocked'):
                result['feedback'] = False
            channel = archive.source_id(result['source'])
            states = library.records(db, channel, history)
            linked = daily_counts(db, channel) if history else {}
        catalogue = library.catalogue(entries, states, result, read_page, history, q)
        if history:
            for item in catalogue['items']:
                item['inquiryCount'] = linked.get((item['date'], item['issue']), 0)
        return catalogue

    @app.get('/api/daily/{day}')
    def detail(day: str, issue: str | None = None):
        source, doc, pack, entries = load(day, issue)
        with store.read() as db:
            rev, state = _entry(db, doc['channel'], day, doc['issue'])
            generation = store.meta(db, 'generation')
            if store.meta(db, 'daily_feedback_blocked'):
                source['feedback'] = False
        body = doc['body']
        if pack:
            lines = body.splitlines()
            pause = lines.index(pack['pause'])
            intro = '\n'.join(lines[:pause])
            body = '\n'.join(lines[pause+1:]).strip()
        else:
            intro = ''
        today = datetime.now(archive.BEIJING).date().isoformat()
        return {**doc, 'generation': generation, 'body': body, 'intro': intro.strip(),
                'contentVersion': library.content_version(doc['body']),
                'pause': pack['pause'] if pack else '', 'guesses': pack['guesses'] if pack else [],
                'cover': pack.get('cover') if pack else None,
                'images': daily_media.images(source['source'], doc),
                **library.related_pages(source['source'], entries, doc, pack, read_page, today),
                **_respond(folder, state, rev, doc, pack, source['feedback'])}

    @app.get('/api/daily/{day}/image', response_class=Response)
    def illustration(day: str, issue: str, channel: str, name: str):
        try:
            source, doc, _, _ = load(day, issue)
            data, mime = daily_media.read_image(source['source'], doc, channel, name)
        except (OSError, ValueError) as error:
            raise HTTPException(404, '正文配图暂不可用。') from error
        return Response(data, media_type=mime, headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                                                        'Cross-Origin-Resource-Policy': 'same-origin'})

    def save(day, request):
        local = isinstance(request, DailyReading) or (isinstance(request, DailyAction) and request.action == 'draft')
        with store.lock:
            try:
                source, doc, pack, _ = load(day, request.issue)
                if request.channel != doc['channel']:
                    raise HTTPException(409, '每日阅读目录已经切换，请核对本机记录。')
                if request.issue != doc['issue'] or request.version != doc['version']:
                    if not local:
                        raise HTTPException(409, '原文题目已经变化，请保留笔记并重新打开。')
                    doc = None
            except ValueError:
                if not local:
                    raise
                try:
                    binding = archive.connection(folder)['source']
                except (ValueError, OSError):
                    binding = ''
                if binding and request.channel != archive.source_id(binding):
                    raise HTTPException(409, '每日阅读目录已经切换，请核对本机记录。')
                source, doc, pack = {'feedback': False}, None, None
            with store.transaction(request.generation) as db:
                if store.meta(db, 'daily_feedback_blocked'):
                    source['feedback'] = False
                rev, state = _entry(db, request.channel, day, request.issue)
                if isinstance(request, DailyFavorite) and state['favorite'] == request.favorite:
                    return {'revision': rev, 'favorite': state['favorite']}
                if rev != request.revision:
                    raise HTTPException(409, '这篇文章的记录已更新，请保留笔记并重新打开。')
                if isinstance(request, DailyFavorite):
                    # 在刊头收藏尚未翻开的文章，不能据此推断已经阅读或改写续读排序。
                    state['favorite'] = request.favorite
                    if not rev:
                        state['opened'] = False
                    db.execute('''INSERT INTO daily_readings VALUES(?,?,?,?,?,?)
                        ON CONFLICT(channel,day,issue) DO UPDATE SET revision=excluded.revision,
                        title=excluded.title,data=excluded.data''',
                               (doc['channel'], day, doc['issue'], doc['title'], rev + 1, dumps(state)))
                    return {'revision': rev + 1, 'favorite': state['favorite']}
                # 已打开的文章可能在编辑期间离线。仅按原代次、篇号和已知版本保存本机输入。
                if not doc and request.version not in state['quizzes']:
                    raise ValueError('无法核对原文，请恢复归档后保存。')
                quiz = quiz_for(state, request.version)
                stamp = now()
                if isinstance(request, DailyReading):
                    if request.read and not state['read']:
                        state['readAt'] = stamp
                    # 旧版只提交基础字段，不可清空新版保存的摘录、收藏和阅读定位。
                    fields = request.model_fields_set.intersection(DailyReadingFields.model_fields)
                    changes = request.model_dump(include=fields)
                    if 'clips' in changes:
                        previous = {c['id']: c for c in state['clips']}
                        for clip in changes['clips']:
                            # 修改想法、旧客户端回写或归档修订均不改变摘录当时的版本。无版本的旧记录保持未知。
                            old = previous.get(clip['id'])
                            for key in ('version', 'contentVersion'):
                                if old and old['quote'] == clip['quote']:
                                    clip[key] = old.get(key)
                                if not clip[key]:
                                    clip.pop(key)
                    state.update(changes)
                    if request.read and 'percent' not in request.model_fields_set:
                        state['percent'] = 100
                    # 未配题解时全文可见。题解迟到不能把已读到的后半篇挡在预测点之后。
                    if doc and not pack and (state['read'] or state['offset'] or state['percent'] or state['anchor']):
                        state['unfolded'] = True
                elif isinstance(request, DailyReview):
                    if not pack or not pack.get('recall'):
                        raise ValueError('这篇文章暂时没有可核对的回忆问题。')
                    record_review(quiz, request.result, stamp)
                elif isinstance(request, DailyAction):
                    if not pack and (not local or doc and len(doc['questions']) != 3):
                        raise ValueError('题解暂不可用，本次未判分。请重新打开文章。')
                    if not local and source['feedback'] and store.meta(db, 'library_id'):
                        # 恢复过的库第一次经授权作答时读取一次。同通道后续序号由当前库事件续接。
                        scope = (request.generation, request.channel)
                        if scope not in published:
                            published.clear()
                            published[scope] = _published_sequences(folder, request.channel)
                        floor = published[scope].get((day, request.issue, request.version), 0)
                        if floor > _last_sequence(quiz):
                            quiz['seqFloor'] = floor
                    _apply(quiz, request, doc, pack, source['feedback'])
                else:
                    if not source['feedback']:
                        raise ValueError('请先启用本机学习反馈。')
                if type(request) is not DailyUpdate:
                    rev += 1
                    state.pop('opened', None)
                    state['updatedAt'] = stamp
                    if not doc:
                        db.execute('UPDATE daily_readings SET revision=?,data=? WHERE channel=? AND day=? AND issue=?',
                                   (rev, dumps(state), request.channel, day, request.issue))
                        return {'revision': rev}
                    db.execute('''INSERT INTO daily_readings VALUES(?,?,?,?,?,?)
                        ON CONFLICT(channel,day,issue) DO UPDATE SET revision=excluded.revision,
                        title=excluded.title,data=excluded.data''',
                               (doc['channel'], day, doc['issue'], doc['title'], rev, dumps(state)))
            if not local and not isinstance(request, DailyReview) and source['feedback']:
                try:
                    _export(archive.mailbox(folder, doc['channel']), doc, quiz)
                except (ValueError, OSError):
                    # 提交已生效，不可让界面重交。按事件标识单独补送。
                    response = _respond(folder, state, rev, doc, pack, source['feedback'])
                    return {**response, 'delivery': 'failed'}
            return _respond(folder, state, rev, doc, pack, source['feedback'])

    @app.post('/api/daily/{day}/favorite')
    def favorite(day: str, request: DailyFavorite):
        return save(day, request)

    @app.post('/api/daily/{day}/reading')
    def reading(day: str, request: DailyReading):
        return save(day, request)

    @app.post('/api/daily/{day}/answer')
    def answer(day: str, request: DailyAction):
        return save(day, request)

    @app.post('/api/daily/{day}/review')
    def review(day: str, request: DailyReview):
        return save(day, request)

    @app.post('/api/daily/{day}/deliver')
    def deliver(day: str, request: DailyUpdate):
        return save(day, request)
