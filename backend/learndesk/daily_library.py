"""每日阅读书目。只缓存归档元数据和检索文本，本机笔记、作答与题解不进入缓存。"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISREG
from unicodedata import normalize

from . import daily_archive as archive
from .daily_study import assess, decode, empty, quiz_for, review_plan


def _stamp(path):
    info = path.stat(follow_symlinks=False)
    if not S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('归档文件不能是联接或符号链接。')
    return info.st_mtime_ns, info.st_size, info.st_ino


def searchable(text):
    return normalize('NFKC', text).casefold()


def plain(text):
    visible = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    visible = archive.LINK.sub(r'\1', visible).replace('**', '').replace('`', '')
    return re.sub(r'\s+', ' ', visible).strip()


def content_version(text):
    """题面版本只保护正式作答，另以正文可见文字核对个人引用。"""
    return sha256(re.sub(r'\s+', '', plain(text)).encode()).hexdigest()


def visible_blocks(text):
    """保留正文中的小标题，跨段选文时不能跳过中间的标题拼接出不存在的原句。"""
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    section = ''
    for block in re.split(r'\n\s*\n|\n(?=#{1,6}\s)', text):
        heading = re.match(r'^#{1,6}\s+([^\n]+)', block.strip())
        if heading:
            label = plain(heading[1])
            section = label[:2000]
            yield section, label, True
            block = block.strip()[heading.end():]
        quote = plain(re.sub(r'(?m)^\s*(?:>\s*|[-*+]\s+|\d+\.\s+)', '', block))
        if quote:
            yield section, quote, False


def paragraphs(text):
    return [(section, quote) for section, quote, heading in visible_blocks(text) if not heading]


def snippet(value, words, length=170):
    normal = searchable(value)
    start = min((normal.find(word) for word in words if word in normal), default=0)
    start = max(0, start - length // 4)
    return ('…' if start else '') + value[start:start+length] + ('…' if len(value) > start+length else '')


def clip_location(clip):
    """摘录和想法共用原句的位置。旧摘录没有版本时不借用现在的正文版本。"""
    return dict(clipId=clip['id'], quote=clip['quote'], section=clip.get('section', ''), block=clip['block'],
                version=clip.get('version') or '', contentVersion=clip.get('contentVersion') or '')


def match_detail(words, page, item, state):
    """优先呈现同时命中多个检索词的片段，不把原网址、答案或题解加入检索。"""
    matches = []

    def collect(kind, text, **location):
        normal = searchable(text)
        hits = sum(word in normal for word in words)
        if hits:
            matches.append((hits, dict(kind=kind, snippet=snippet(text, words), **location)))

    if page:
        for section, quote in page['paragraphs']:
            collect('body', quote, section=section, quote=quote[:20000])
    collect('note', state['note'])
    for clip in state.get('clips', []):
        location = clip_location(clip)
        collect('clip', clip['quote'], **location)
        collect('thought', clip['thought'], **location)
    metadata = ' · '.join(filter(None, [item['title'], item['date'], item['issue'], item['fields'],
                                        item.get('principle'), *item.get('disciplines', [])]))
    collect('metadata', metadata)
    return max(matches, key=lambda pair: pair[0])[1] if matches else dict(kind='metadata', snippet=item['title'])


def page_summary(doc, pack):
    public = {k: doc[k] for k in ('date', 'issue', 'channel', 'filename', 'title', 'fields', 'minutes', 'domain',
                                   'disciplines', 'principle', 'lead', 'words', 'difficulty')}
    public.update(available=True, ready=bool(pack), contentVersion=content_version(doc['body']),
                  cover=pack.get('cover') if pack else None,
                  recall=pack.get('recall', '') if pack else '')
    visible = re.sub(r'<!--.*?-->', '', doc['body'], flags=re.S)
    visible = archive.LINK.sub(r'\1', visible).replace('**', '')
    text = '\n'.join([doc['date'], doc['issue'], doc['title'], doc['fields'], *doc['disciplines'],
                      doc['principle'], visible])
    references = {}
    for name, explanation in archive.references(doc['body']):
        if explanation or name not in references:
            references[name] = explanation
    return dict(item=public, version=doc['version'], references=references, text=searchable(text),
                question_titles=[q['title'] for q in doc['questions']],
                paragraphs=paragraphs(doc['body']))


def reader(folder):
    """按服务实例限量保存。归档/题解有变化即重读，详情、写入与判分始终直接核对原件。"""
    def load(source, metadata, article_stamp, lesson_stamp):
        doc = archive.article(source, dict(metadata))
        return page_summary(doc, archive.lesson(folder, doc))

    # 千篇书目按日期顺序访问时，过小的缓存会使下一次遍历全部失效。大稿直接核对，不挤占常用篇目。
    cached = lru_cache(maxsize=1200)(load)

    def batch(source):
        # 同一次书目查询只核对一次父目录。叶节点每次均不跟随联接，缓存未命中再完整校验原件。
        try:
            articles = archive.local_file(Path(source) / '文章')
        except (ValueError, OSError):
            articles = None
        try:
            lessons = archive.local_file(folder / 'lessons' / archive.source_id(source))
        except (ValueError, OSError):
            lessons = None

        def read(entry):
            if articles is None:
                raise ValueError('请核对文章目录。')
            stamp = _stamp(articles / entry['filename'])
            lesson_stamp = None
            if lessons:
                try:
                    name, legacy = archive.lesson_names(entry)
                    try:
                        lesson_stamp = name, _stamp(lessons / name)
                    except FileNotFoundError:
                        lesson_stamp = legacy, _stamp(lessons / legacy)
                except (ValueError, OSError):
                    pass
            get = cached if stamp[1] <= 64 * 1024 else load
            return get(source, tuple(entry.items()), stamp, lesson_stamp)

        return read

    return batch


def matching(query, page, item, state):
    if not query:
        return True
    fields = [item['title'], item['issue'], item['date'], state['note']]
    for clip in state.get('clips', []):
        fields.extend((clip['quote'], clip['thought']))
    local = searchable('\n'.join(fields))
    return all(word in local or page and word in page['text'] for word in query)


def connections(pages):
    """双向展示作者已经写明的关联。两个端点都必须是本次可核对的有效归档。"""
    lookup = {p['item']['filename']: p['item'] for p in pages}
    related = {item['issue']: [] for item in lookup.values()}
    links = {item['issue']: {} for item in lookup.values()}

    def link(item, explanation, backlink):
        return dict(date=item['date'], title=item['title'], issue=item['issue'], text=explanation, backlink=backlink)

    for page in pages:
        current = page['item']
        for filename, text in page['references'].items():
            other = lookup.get(filename)
            if not other or archive.reading_order(other) >= archive.reading_order(current):
                continue
            links[current['issue']][filename] = other['issue']
            if text:
                related[current['issue']].append(link(other, text, False))
                related[other['issue']].append(link(current, text, True))
    return related, links


def minutes(item, percent):
    match = re.fullmatch(r'(?:约\s*)?(\d{1,4})\s*分钟?', item['minutes'])
    if match and int(match[1]) > 0:
        return int(match[1]) * (100 - percent) / 100
    return None


def records(db, channel, history):
    """一次批量读取。首页只用记录摘要，避免加载全文笔记、摘录。"""
    if history:
        rows = db.execute('SELECT day,issue,title,revision,data FROM daily_readings WHERE channel=?', (channel,))
    else:
        rows = db.execute('''SELECT day,issue,title,revision,json_remove(data,'$.note','$.clips') AS data,
            length(json_extract(data,'$.note')) AS noted,json_array_length(data,'$.clips') AS clipCount
            FROM daily_readings WHERE channel=? AND revision>0''', (channel,))
    result = {}
    for row in rows:
        state = decode(row['data'])
        quizzes = state['quizzes'].values()
        if not state['updatedAt']:
            state['updatedAt'] = max((q['events'][-1]['at'] for q in quizzes if q['events']), default='')
        state['clipCount'] = len(state['clips']) if history else row['clipCount'] or 0
        state['noted'] = bool(state['clipCount'] or (state['note'] if history else row['noted']))
        state['revision'] = row['revision']
        state['opened'] = state.get('opened', row['revision'] > 0)
        state['title'] = row['title']
        result[(row['day'], row['issue'])] = state
    return result


def _activity(quiz):
    attempts = {e['number'] for e in quiz['events'] if e['action'] == 'submit'}
    touched = {e['number'] for e in quiz['events'] if e['action'] in ('submit', 'pass')}
    return dict(answered=len(attempts), done=len(touched) == 3, started=bool(quiz['events'] or any(quiz['drafts'])))


def _summary(page, state, history):
    item = page['item']
    quiz = quiz_for(state, page['version'])
    summary = dict(**item, version=page['version'], revision=state.get('revision', 0),
                   opened=state.get('opened', False), read=state['read'], noted=state.get('noted', False),
                   favorite=state['favorite'], percent=state['percent'], clipCount=state.get('clipCount', 0),
                   updatedAt=state['updatedAt'], reflection=state['reflection'], related=[],
                   **_activity(quiz), **assess(quiz))
    # 档案只引用与本次作答同一版本的题面。未作答的题目不随书目下发。
    for fact, title in zip(summary['evidence'], page['question_titles']):
        if fact.get('lastAt'):
            fact['title'] = title
    if item['recall'] or quiz.get('reviews'):
        summary['review'] = review_plan(state, quiz)
    if history and state['note']:
        summary['note'] = state['note'][:160] + ('…' if len(state['note']) > 160 else '')
    return summary


def _home(entries, states, lookup, pages, result):
    """先按目录与本机事实筛选，再向硬盘核对候选。缺少时长、反馈或回忆题时不猜测。"""
    today = result['today']
    recent, due, short = [], [], []
    references = {}
    for entry in entries:
        if item := lookup(entry):
            result['items'].append(item)
            references = pages[item['issue']]['references']
            break
    for index, entry in enumerate(entries):
        day, issue = entry['date'], entry['issue']
        state = states.get((day, issue))
        if index < 30 and not (state and state['read']):
            remaining = minutes(entry, state['percent'] if state else 0)
            if remaining:
                short.append((remaining, index))
        if not state or not state['opened']:
            continue
        unfinished = not state['read']
        for quiz in state['quizzes'].values():
            activity = _activity(quiz)
            unfinished |= activity['started'] and not activity['done']
            plan = review_plan(state, quiz)
            if plan['due'] and plan['due'] <= today:
                needs_help = (plan['result'] in ('again', 'effort') or state['reflection'] == 'unsure'
                              or not plan['count'] and any(not e['correct'] for e in quiz['events']))
                connected = bool(references.get(entry['filename'])) or state['reflection'] == 'deeper'
                due.append((not needs_help, not connected, plan['due'], index))
        if unfinished:
            recent.append((state['updatedAt'] or day, index))
    for _, index in sorted(recent, key=lambda row: row[0], reverse=True):
        item = lookup(entries[index])
        if item and (not item['read'] or item['ready'] and item['started'] and not item['done']):
            result['resume'] = item
            break
    for *_, index in sorted(due):
        item = lookup(entries[index])
        if item and item['recall'] and item.get('review') and item['review']['due'] and item['review']['due'] <= today:
            result['due'] = item
            break
    for _, index in sorted(short):
        if item := lookup(entries[index]):
            result['short'] = item
            break


def catalogue(entries, states, result, batch, history, query):
    pages, items = {}, {}
    read = batch(result['source'])
    active = sorted((r for r in entries.values() if r['date'] <= result['today']),
                    key=archive.reading_order, reverse=True)

    def lookup(entry):
        issue = entry['issue']
        if issue not in items:
            try:
                page = read(entry)
            except (OSError, ValueError):
                result['notice'] = '部分文章尚未归档完成或与目录不符，刷新后再试。'
                items[issue] = None
            else:
                pages[issue] = page
                state = states.get((entry['date'], issue)) or empty()
                items[issue] = _summary(page, state, history)
        return items[issue]

    if not history:
        _home(active, states, lookup, pages, result)
        return result

    words = searchable(query).split()
    seen = set()
    for entry in active:
        item = lookup(entry)
        if not item:
            continue
        key = item['date'], item['issue']
        seen.add(key)
        state = states.get(key) or empty()
        page = pages[item['issue']]
        if not matching(words, page, item, state):
            continue
        if words:
            item['match'] = match_detail(words, page, item, state)
        result['items'].append(item)
        quiz = quiz_for(state, page['version'])
        if item['ready'] and quiz['events'] and 'practice' not in result:
            result['practice'] = dict(issue=item['issue'], steps=[
                dict(events=[e for e in quiz['events'] if e['number'] == n], draft='') for n in range(1, 4)])
    related, _ = connections(pages.values())
    for item in result['items']:
        item['related'] = related[item['issue']]
        if 'connection' not in result:
            other = next((r for r in item['related'] if not r['backlink']), None)
            if other:
                result['connection'] = dict(first=other['issue'], second=item['issue'], text=other['text'])
    channel = archive.source_id(result['source'])
    for (day, issue), state in states.items():
        if (day, issue) in seen or day > result['today'] or not (state['opened'] or state['favorite']):
            continue
        item = dict(date=day, issue=issue, channel=channel, title=state['title'], read=state['read'], available=False,
                    favorite=state['favorite'], noted=state['noted'], note=state['note'],
                    clips=state['clips'], clipCount=state['clipCount'],
                    updatedAt=state['updatedAt'], percent=state['percent'], opened=state['opened'], fields='', minutes='',
                    disciplines=[], related=[], judgments=[], evidence=[], reflection=state['reflection'],
                    domain='', lead='', words=0, principle='', ready=False, done=False, started=False, answered=0)
        if matching(words, None, item, state):
            if words:
                item['match'] = match_detail(words, None, item, state)
            result['items'].append(item)
    result['items'].sort(key=archive.reading_order, reverse=True)
    return result


def related_pages(source, entries, doc, pack, batch, today):
    current = page_summary(doc, pack)
    pages = [current]
    read = batch(source)
    for other in entries.values():
        if other['issue'] == doc['issue'] or other['date'] > today:
            continue
        if other['filename'] not in current['references'] and archive.reading_order(other) < archive.reading_order(doc):
            continue
        try:
            pages.append(read(other))
        except (OSError, ValueError):
            continue
    related, links = connections(pages)
    forward = links[doc['issue']]
    navigation = {issue: dict(issue=issue, date=entries[issue]['date']) for issue in forward.values()}
    return dict(related=related[doc['issue']], links=forward, navigation=navigation)
