"""只读取已登记的正文。临时回查和本地匹配不调用阅读、作答或反馈写入流程。"""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from threading import RLock
from unicodedata import normalize

from fastapi import HTTPException

from . import daily_archive as archive, daily_library as library
from .course_models import Resource
from .courses import _library_kind, resource_key
from .inquiry_store import digest, source_key


def today():
    return datetime.now(archive.BEIJING).date().isoformat()


def _normal(text):
    return re.sub(r'\s+', '', library.searchable(text))


def _source(doc):
    return dict(kind='daily', contentVersion=library.content_version(doc['body']),
                **{k: doc[k] for k in ('channel', 'date', 'issue', 'version', 'title', 'fields', 'domain')})


def _clip_source(source, clip):
    mark = '文章摘录'
    if not clip.get('contentVersion'):
        mark = '旧摘录（原版本未知）'
    elif clip['contentVersion'] != source['contentVersion']:
        mark = '修订前的摘录'
    return {**source, **library.clip_location(clip), 'mark': mark}


def _article(folder, source):
    root = archive.connection(folder)['source']
    if not root or archive.source_id(root) != source.get('channel'):
        raise ValueError('当前目录与原归档不同。')
    entry = archive.find_entry(archive.directory(root), source['date'], source['issue'])
    if entry['date'] > today():
        raise ValueError('尚未到归档日期。')
    return archive.article(root, entry)


def _course_anchor(db, item):
    kind = item['kind']
    if kind == 'material' and item.get('ref'):
        kind = _library_kind(db, item['ref'])
    return 'video' if kind == 'video' else 'handout'


def resolve(folder, source, db=None):
    saved = source.model_dump(exclude_none=True, exclude_unset=True)
    if source.kind != 'daily':
        if db is not None and source.courseId and source.lessonId:
            row = db.execute('SELECT body FROM courses WHERE id=?', (source.courseId,)).fetchone()
            if row:
                course = json.loads(row[0])
                lesson = next((l for u in course['units'] for l in u['lessons'] if l['id'] == source.lessonId), None)
                for item in (lesson or {}).get('resources', []):
                    if item['id'] not in (source.videoId, source.handoutId, source.resourceId):
                        continue
                    name = _course_anchor(db, item)
                    identifier = saved.get(name + 'Id') or source.resourceId
                    if identifier == item['id'] and not saved.get(name + 'Key'):
                        saved[name + 'Id'] = identifier
                        saved[name + 'Key'] = resource_key(Resource.model_validate(item))
        return saved
    try:
        doc = _article(folder, saved)
    except (OSError, ValueError):
        raise HTTPException(409, '当前无法核对原文章，请保留选段，检查每日阅读目录后再保存。') from None
    current = _source(doc)
    if source.clipId:
        row = db.execute('SELECT data FROM daily_readings WHERE channel=? AND day=? AND issue=?',
                         (source.channel, source.date, source.issue)).fetchone() if db is not None else None
        clips = json.loads(row[0]).get('clips', []) if row else []
        clip = next((c for c in clips if c['id'] == source.clipId), None)
        if not clip or source.quote and source.quote != clip['quote']:
            raise HTTPException(409, '摘录已更新或无法核对，请重新打开笔记后再保存。')
        return _clip_source(current, clip)
    if (source.version != doc['version'] or source.contentVersion
            and source.contentVersion != current['contentVersion']):
        raise HTTPException(409, '原文或题面已经修订，未替换原有引文。请重新打开文章后核对。')
    return {**saved, **current}


def _visible(text):
    """与阅读页的 dailyText.clean 一致，保留既有线索标识的规范化方式。"""
    return re.sub(r'[\s\u200b\ufeff]+', '', normalize('NFKC', text).lower())


def _locate(parts, quote, section):
    """按可见文本连续定位，重叠出现也要计数。章节只能消歧，旧块号不参与猜测。"""
    offsets, fragments, length = [], [], 0
    for _, part, _ in parts:
        offsets.append(length)
        fragments.append(_visible(part))
        length += len(fragments[-1])
    text = ''.join(fragments)
    start = text.find(quote)
    if start < 0:
        return None, '当前正文中找不到这段原句。'
    section = _visible(re.sub(r'^#{1,6}\s+', '', section or ''))
    ambiguous = '原句出现多次，无法唯一定位这段原文。'
    matching = None
    count = 0
    while start >= 0:
        first = bisect_right(offsets, start) - 1
        hit = first, bisect_right(offsets, start + len(quote) - 1) - 1
        count += 1
        if section and _visible(parts[first][0]) == section:
            if matching:
                return None, ambiguous
            matching = hit
        if count > 1 and not section:
            return None, ambiguous
        start = text.find(quote, start + 1)
    if count == 1:
        return hit, ''
    return (matching, '') if matching else (None, ambiguous)


def preview(folder, saved):
    """只在原句能唯一复核时定位。保留原选段，即使原文被替换或移出目录。"""
    result = dict(source=saved, available=False, changed=False, notice='', before='', after='',
                  paragraph=saved.get('quote', ''), body='')
    if saved['kind'] != 'daily':
        result['notice'] = '这里保留了当时的摘录。可从原出处继续查看。'
        return result
    try:
        doc = _article(folder, saved)
    except (ValueError, OSError):
        result['notice'] = '原文章暂时无法核对，已保留当时的选段和个人记录。'
        return result
    source = _source(doc)
    changed = bool(saved.get('contentVersion') and saved['contentVersion'] != source['contentVersion'])
    quote, section = _visible(saved.get('quote', '')), saved.get('section')
    result.update(available=True, changed=changed, body=doc['body'])
    if saved.get('question') is not None:
        number = saved['question']
        if not 1 <= number <= len(doc['questions']) or saved['version'] != doc['version']:
            result.update(available=False, changed=True, notice='检验题面已修订或暂时缺失，已保留当时的记录。')
            return result
        question = doc['questions'][number-1]
        options = [f'{chr(65+i)}. {option}' for i, option in enumerate(question['options'])]
        result.update(paragraph='\n'.join([question['title'], *options]), notice='这里仅显示原题，未读取作答和题解。')
        return result
    if saved.get('mark') == '随手记':
        result.update(notice='这是当时保存的个人随手记。正文供回查，未把个人文字当作原文定位。')
        return result
    if not quote:
        result['notice'] = '原文已有修订，请核对后继续。' if changed else ''
        return result
    blocks = list(library.visible_blocks(doc['body']))
    hit, problem = _locate(blocks, quote, section)
    if not hit:
        result.update(available=False, notice=problem + '这里保留的是当时的选段，请展开全文重新核对。')
        return result
    first, last = hit
    notice = '文章有修订，已按原选段重新定位，请核对上下文。' if changed else ''
    if saved.get('clipId') and not saved.get('contentVersion'):
        notice = '旧摘录没有记录正文版本。已按原句定位，请核对上下文。'
    location = saved if saved.get('clipId') else source
    result.update(source=dict(location, section=blocks[first][0], block=first + 1, quote=saved['quote']),
                  paragraph='\n\n'.join(part for _, part, _ in blocks[first:last+1]),
                  before=next((part for _, part, heading in reversed(blocks[:first]) if not heading), ''),
                  after=next((part for _, part, heading in blocks[last+1:] if not heading), ''), notice=notice)
    return result


# 两侧采用不同的判据。提问端识别希望解释的现象，原文端必须出现能回查的机制或条件。
# 不用标题里的共同词、同一学科、阅读次数或一个“平均数”触发提醒。
_MECHANISMS = [
    ('样本构成和分组比较',
     r'样本构成|样本差异|分组比较|辛普森悖论|(?:平均[分数值]?|均分|成绩|通过率).{0,30}(?:提高|提升|变化|证明|效果|有效|比较|相反)',
     r'样本(?:的)?(?:组成|构成|差异|选择|分布)|(?:不同组|各组|学生|参与者|受试者|人群).{0,14}(?:构成|组成|比例|占比|人数变化)|'
     r'(?:是否|不是|并非|不再是)同一批|分组(?:后|比较)|辛普森悖论'),
    ('对照实验与其他影响因素',
     r'因果|(?:能否|能不能|如何|怎么|能|不能|足以|是否).{0,12}(?:证明|导致|引起)|'
     r'(?:方法|干预|实验).{0,16}(?:效果|有效|作用)|(?:相关|同时发生).{0,12}(?:原因|导致|证明)',
     r'对照实验|随机(?:分组|分配|对照)|对照组|混杂(?:因素|变量)|其他(?:的)?(?:影响因素|可能的原因)|'
     r'控制(?:了)?(?:其他|变量)|相关.{0,9}(?:不等于|不能证明|并非).{0,6}因果'),
    ('主动回忆和熟悉感',
     r'记不住|总是忘|想不起|记忆|反复(?:看|读)|过几天.{0,6}忘|主动回忆|提取练习|熟悉感',
     r'主动回忆|提取练习|提取失败|熟悉感.{0,18}(?:回忆|记忆|提取|学会)|(?:间隔|分散)(?:练习|复习|效应)'),
    ('偏好排序与多数表决',
     r'多数(?:投票|决|表决)|投票偏好|偏好(?:排序|循环)|孔多塞|循环多数',
     r'两两(?:比较|表决)|循环(?:偏好|多数)|偏好循环|孔多塞'),
    ('测量误差与观测条件',
     r'测量误差|观测偏差|重复测量|仪器精度|测不准',
     r'校准(?:误差|仪器)|系统误差|随机误差|测量不确定度|重复测量'),
    ('基础概率与条件概率',
     r'基准率|基础概率|条件概率|贝叶斯|假阳性|阳性.{0,12}概率',
     r'先验概率|后验概率|条件概率|基准率|假阳性率|贝叶斯'),
    ('选择偏差与缺失样本',
     r'幸存者|幸存偏差|幸存者偏差|选择偏差|只看.{0,10}(?:成功|幸存|留下)',
     r'幸存者偏差|选择偏差|样本选择|未被观察|被排除的样本'),
]
_RULES = [(label, re.compile(question), re.compile(passage)) for label, question, passage in _MECHANISMS]
_PHRASE = re.compile(r'[a-z0-9][a-z0-9_.+-]{3,}|[\u3400-\u9fff]{4,}')
_COMMON = re.compile(r'为什么|怎么办|什么是|如何|能不能|是否|可以|忘记|这句话|没弄懂|这个问题|有什么|这里还|想知道|为什么会')
_ARGUMENT = re.compile(r'由于|因为|因此|导致|意味着|取决于|只有|前提|条件|实验|发现|表明|机制|原理|例如|反例|但|然而|不一定|不能|并非|如果')


def _phrases(text):
    for match in _PHRASE.finditer(text):
        word = match[0]
        if word[0].isascii():
            yield word
        else:
            for index in range(len(word)-3):
                phrase = word[index:index+4]
                if not _COMMON.search(phrase):
                    yield phrase


def _concepts(text, side):
    return {label for label, question, paragraph in _RULES if (question if side == 'ask' else paragraph).search(text)}


def current(data):
    return next((v['text'] for v in reversed(data['versions']) if v['kind'] == 'explain'), '')


def _signals(data, channel):
    text = '\n'.join([data['title'], data['initial'], current(data),
                      *((item['note'] or item['source'].get('quote', ''))[:300]
                        for item in data['evidence'] if not item['removed']
                        and (item['source']['kind'] != 'daily' or item['source']['channel'] == channel))])
    text = library.searchable(text)
    return _concepts(text, 'ask'), set(_phrases(text))


def _feature(section, quote):
    text = library.searchable(quote)
    return (section, quote, _concepts(text, 'passage'), bool(_ARGUMENT.search(text)), text)


def _reason(concepts, phrases, quote, argument):
    if concepts:
        label = sorted(concepts)[0]
        if re.search('反例|不成立|并不总是', quote):
            return '值得核对的反例', f'这段以「{label}」为例，值得核对原有判断的适用范围。', 'strong'
        if re.search('前提|取决于|条件|如果|只有|同一批|构成|组成|比例', quote):
            return '补充一个条件', f'这段讨论了「{label}」，可以核对比较时的前提。', 'strong'
        return '相关机制', f'这一段具体讨论了「{label}」，可以对照你的问题。', 'strong'
    if not argument or len(phrases) < 2:
        return None
    common = sorted(phrases, key=lambda word: (quote.find(word), word))
    first = common[0]
    another = next((p for p in common[1:] if quote.find(p) >= quote.find(first) + len(first)), None)
    if another:
        return '相近论述', f'原段同时提到「{first}」与「{another}」。请核对讨论条件是否相同。', 'candidate'
    return None


def reaction_state(reaction):
    if not reaction:
        return 'new'
    state, stamp = reaction
    if state == 'later' and datetime.fromisoformat(stamp) + timedelta(days=7) <= datetime.now(archive.BEIJING):
        return 'new'
    return state


def _clue(data, source, section, quote, block, reason, states, scope):
    locations = [e['source'] for e in data['evidence'] if not e['removed']]
    if data.get('source'):
        locations.append(data['source'])
    region = source_key(source)
    normalized = _normal(quote)
    if any(source_key(s) == region and s.get('quote') and _normal(s['quote']) in normalized for s in locations):
        return None
    key = digest([data['id'], region, normalized])
    state = reaction_state(states.get((data['id'], key)))
    if state in ('dismissed', 'muted') or state == 'later' and scope != 'manual':
        return None
    if scope == 'home' and (reason[2] != 'strong' or state != 'new'):
        return None
    if scope != 'manual' and data['status'] == 'verified' and reason[0] not in ('值得核对的反例', '补充一个条件', '原文有修订'):
        return None
    return dict(id=key, inquiryId=data['id'], title=data['title'], initial=data['initial'],
                current=current(data), origin=data.get('source'), createdAt=data['createdAt'], updatedAt=data['updatedAt'],
                source=dict(**source, section=section, quote=quote[:20000], block=block),
                kind=reason[0], reason=reason[1], level=reason[2], state=state)


class ArticleIndex:
    """按学习库和归档隔离的内存索引。只缓存原文段落，不缓存问题、个人笔记、解释或题解。"""

    def __init__(self, folder):
        self.folder = folder
        self.owner = None
        self.pages = {}
        self.lock = RLock()

    def pages_for(self, generation, day='', issue='', channel='', latest=False):
        with self.lock:
            try:
                root = archive.connection(self.folder)['source']
                bound = archive.source_id(root)
                if self.owner != (generation, bound):
                    self.pages.clear()
                    self.owner = generation, bound
                if not root or channel and channel != bound:
                    return []
                entries = archive.directory(root)
                articles = archive.local_file(Path(root) / '文章')
            except (OSError, ValueError):
                self.pages.clear()
                return []
            for key in self.pages.keys() - entries.keys():
                del self.pages[key]
            active, cutoff = [], today()
            for entry in sorted(entries.values(), key=archive.reading_order, reverse=True):
                if entry['date'] > cutoff or day and day != entry['date'] or issue and issue != entry['issue']:
                    continue
                key = entry['issue']
                try:
                    stamp = tuple(entry.items()), library._stamp(articles / entry['filename'])
                    previous = self.pages.get(key)
                    if not previous or stamp != previous[0]:
                        doc = archive.article(root, entry)
                        text = archive.REFERENCE.split(doc['body'], maxsplit=1)[0]
                        sections = [_feature(*part) for part in library.paragraphs(text)]
                        self.pages[key] = (stamp, _source(doc), sections)
                    active.append(self.pages[key][1:])
                    if latest:
                        break
                except (OSError, ValueError):
                    self.pages.pop(key, None)
            return active

    def find(self, db, generation, rows, scope, prefs, day='', issue='', channel=''):
        if scope != 'manual':
            if not prefs['enabled'] or not prefs['history' if scope == 'list' else scope]:
                return {}
            rows = [r for r in rows if not r['archived'] and not r['paused']
                    and (prefs['solved'] or r['status'] != 'verified')]
        if not rows:
            return {}
        pages = self.pages_for(generation, day, issue, channel, latest=scope == 'home')
        if not pages:
            return {}
        # 反向索引只在本次请求存在。逐段查找可能相关的问题，不做问题数 × 全部正文的两两扫描。
        by_term = defaultdict(set)
        by_article = defaultdict(list)
        profiles = {}
        found = defaultdict(int if scope == 'list' else list)
        active_channel = pages[0][0]['channel']
        vocabulary = set()
        for row in rows:
            origin = row.get('source') or {}
            if scope != 'manual' and origin.get('kind') == 'daily' and origin['channel'] != active_channel:
                continue
            key = row['id']
            concepts, phrases = _signals(row, active_channel)
            vocabulary.update(phrases)
            profiles[key] = (row, concepts, phrases)
            for term in concepts | phrases:
                by_term[term].add(key)
            for item in row['evidence']:
                source = item['source']
                if source['kind'] == 'daily' and not item['removed'] and source.get('contentVersion'):
                    by_article[tuple(source_key(source))].append((key, source))
        states = {(r[0], r[1]): (r[2], r[3]) for r in db.execute(
            'SELECT inquiry_id,clue_id,state,updated_at FROM inquiry_reactions') if r[0] in profiles}
        if not profiles:
            return {}
        for source, sections in pages:
            revisions = defaultdict(set)
            visible = None
            for key, saved in by_article.get(tuple(source_key(source)), []):
                if source['contentVersion'] == saved['contentVersion'] or not saved.get('quote') or not saved.get('section'):
                    continue
                if visible is None:
                    # 只在已有引文涉及修订时拼接一次，避免把跨段引文误报为丢失。
                    visible = _visible(''.join((section if not i or sections[i-1][0] != section else '') + part
                                               for i, (section, part, *_) in enumerate(sections)))
                if _visible(saved['quote']) not in visible:
                    revisions[saved['section']].add(key)
            best = {}
            for block, (section, quote, mechanisms, argument, normal) in enumerate(sections, 1):
                if len(quote) < 6:
                    continue
                if not argument:
                    phrases = set()
                elif len(vocabulary) < 80:
                    phrases = {p for p in vocabulary if p in normal}
                else:
                    phrases = {p for p in _phrases(normal) if p in by_term}
                candidates = set(revisions.get(section, ()))
                for term in mechanisms | phrases:
                    candidates.update(by_term.get(term, ()))
                for key in candidates:
                    row, ask, words = profiles[key]
                    if key in revisions.get(section, ()):
                        reason = ('原文有修订', '保存的选段已无法在原文中找到。请核对这一节，原引文仍保留。', 'strong')
                    else:
                        reason = _reason(ask & mechanisms, words & phrases, normal, argument)
                    if not reason:
                        continue
                    clue = _clue(row, source, section, quote, block, reason, states, scope)
                    if not clue:
                        continue
                    # 每篇只提示一处可用的原段。手动探索允许另行展开暂放项，不能挤掉正常线索。
                    group = key, clue['state'] == 'later'
                    score = (clue['state'] == 'new', reason[0] == '原文有修订', reason[2] == 'strong', len(ask & mechanisms),
                             len(words & phrases), argument)
                    if group not in best or score > best[group][0]:
                        best[group] = score, clue
            for (key, _), (_, clue) in best.items():
                if scope == 'list':
                    found[key] += int(clue['state'] == 'new')
                else:
                    found[key].append(clue)
        if scope == 'list':
            return found
        for values in found.values():
            values.sort(key=lambda c: (c['state'] == 'new', c['level'] == 'strong', c['source']['date'],
                                       int(c['source']['issue'])), reverse=True)
        return found


def reading_encounters(folder, db, before, week):
    """只看当前归档中有过摘录或提示的旧文章，题面按当时的版本核对。"""
    try:
        root = archive.connection(folder)['source']
        if not root:
            return
        channel = archive.source_id(root)
        entries = archive.directory(root)
    except (ValueError, OSError):
        return
    found, cutoff = set(), today()
    rows = db.execute("""SELECT day,issue,data FROM daily_readings
        WHERE channel=? AND CASE WHEN json_valid(data) THEN json_extract(data,'$.updatedAt') END<?
        AND (json_array_length(data,'$.clips')>0 OR json_extract(data,'$.quizzes')<>'{}')
        ORDER BY day DESC,issue DESC""", (channel, before.isoformat()))
    for day, issue, raw in rows:
        state = library.decode(raw)
        entry = entries.get(issue)
        if not state.get('updatedAt') or not entry or entry['date'] != day or day > cutoff:
            continue
        clips = state.get('clips', []) if 'clip' not in found else []
        quizzes = state.get('quizzes', {}) if 'hint' not in found else {}
        if not clips and not any(e['action'] == 'hint' for q in quizzes.values() for e in q['events']):
            continue
        try:
            doc = archive.article(root, entry)
        except (OSError, ValueError):
            continue
        source = _source(doc)
        if clips:
            clip = clips[week % len(clips)]
            yield dict(id=digest([channel, day, issue, clip['id']]), kind='clip', title=clip['quote'],
                       date=day, source=_clip_source(source, clip))
            found.add('clip')
        for event in reversed(quizzes.get(doc['version'], {}).get('events', [])):
            number = event['number']
            if event['action'] == 'hint' and 1 <= number <= len(doc['questions']):
                title = doc['questions'][number-1]['title']
                yield dict(id=digest([channel, day, issue, doc['version'], number]), kind='hint',
                           title=title, date=day, source=dict(source, question=number))
                found.add('hint')
                break
        if len(found) == 2:
            break


def search_sources(db, pages, query):
    """主动检索只读可见资料和本人笔记。课程题解、练习答案、问答历史不进入候选。"""
    words = library.searchable(query).split()
    if not words:
        return

    def matches(*texts):
        joined = library.searchable('\n'.join(t for t in texts if t))
        return all(word in joined for word in words)

    def excerpt(text):
        if len(text) <= 20000:
            return text
        normal = library.searchable(text)
        start = min((normal.find(word) for word in words if word in normal), default=0)
        return text[max(0, start-200):start+600]

    by_issue = {(s['channel'], s['date'], s['issue']): s for s, _ in pages}
    for source, sections in pages:
        found = False
        for index, (section, quote, _, _, normal) in enumerate(sections, 1):
            if all(word in normal or word in library.searchable(section) for word in words):
                found = True
                yield dict(**source, section=section, block=index, quote=excerpt(quote))
        if not found and matches(source['title'], source['fields'], source['date'], source['issue']):
            yield source

    if pages:
        for channel, day, issue, raw in db.execute('SELECT channel,day,issue,data FROM daily_readings WHERE channel=?',
                                                   (pages[0][0]['channel'],)):
            source = by_issue.get((channel, day, issue))
            if not source:
                continue
            state = json.loads(raw)
            if state.get('note') and matches(state['note']):
                yield dict(**source, mark='随手记', section='我的随手记', quote=excerpt(state['note']))
            for clip in state.get('clips', []):
                if matches(clip['quote'], clip.get('thought')):
                    yield _clip_source(source, clip)

    for raw, in db.execute('''SELECT c.body FROM courses c JOIN subjects s ON c.subject_id=s.id
                              WHERE c.archived=0 AND s.archived=0 ORDER BY c.updated_at DESC'''):
        course = json.loads(raw)
        for unit in course['units']:
            for lesson in unit['lessons']:
                base = dict(kind='lesson', courseId=course['id'], lessonId=lesson['id'],
                            title=lesson['title'], courseTitle=course['title'], section=unit['title'])
                if matches(course['title'], unit['title'], lesson['title']):
                    yield base
                for field in ('goal', 'guide', 'example', 'action', 'prerequisite'):
                    if lesson.get(field) and matches(lesson[field]):
                        yield dict(**base, quote=excerpt(lesson[field]))
                for r in lesson.get('resources', []):
                    if matches(r.get('title'), r.get('text')):
                        anchor = _course_anchor(db, r)
                        yield {**base, 'title': r['title'], anchor+'Id': r['id'],
                               anchor+'Key': resource_key(Resource.model_validate(r)), 'quote': excerpt(r.get('text', ''))}
    for course, lesson, title, raw, course_title in db.execute("""
            SELECT r.course_id,r.lesson_id,r.title,r.data,json_extract(c.body,'$.title')
            FROM lesson_records r JOIN courses c ON r.course_id=c.id JOIN subjects s ON c.subject_id=s.id
            WHERE c.archived=0 AND s.archived=0 ORDER BY r.updated_at DESC"""):
        base = dict(courseId=course, lessonId=lesson, title=title, courseTitle=course_title)
        state = json.loads(raw)
        for note in state.get('notes', []):
            if matches(note['body']):
                yield dict(**base, kind='note', noteId=note['id'], quote=excerpt(note['body']),
                           seconds=note.get('seconds') if note.get('resource_id') else None,
                           page=note.get('page') if note.get('handout_id') else None,
                           videoId=note.get('resource_id', ''), handoutId=note.get('handout_id', ''),
                           videoKey=note.get('resource_id_key', ''), handoutKey=note.get('handout_id_key', ''))
        lab = state.get('lab')
        if lab and matches(lab.get('result'), lab.get('reflection')):
            yield dict(**base, kind='lab', quote=excerpt('\n'.join([lab.get('result', ''), lab.get('reflection', '')])))
    for key, kind, title, note, seconds in db.execute("""
            SELECT m.id,m.kind,m.title,n.body,v.position FROM materials m
            LEFT JOIN material_notes n ON n.material_id=m.id LEFT JOIN video_progress v ON v.material_id=m.id
            WHERE m.removed=0 ORDER BY m.updated_at DESC"""):
        if matches(title, note):
            source = dict(kind='note' if kind == 'note' else 'material', title=title, materialId=key)
            if note:
                source['quote'] = excerpt(note)
            if seconds is not None:
                source['seconds'] = seconds
            yield source
    for key, title, page, quote, body, note_id in db.execute("""
            SELECT m.id,m.title,a.page,a.quote,a.body,a.id FROM workbench_annotations a
            JOIN materials m ON a.material_id=m.id WHERE m.removed=0 ORDER BY a.created_at DESC"""):
        if matches(quote, body):
            yield dict(kind='material', title=title, materialId=key, page=page, quote=excerpt(quote), noteId=note_id)
    for key, title, author, raw, mark_id in db.execute("""
            SELECT b.id,b.title,b.author,m.data,m.id FROM books b LEFT JOIN book_marks m ON m.book_id=b.id
            WHERE json_extract(b.data,'$.removed_at') IS NULL ORDER BY b.updated_at DESC,b.id,m.created_at DESC"""):
        base = dict(kind='book', bookId=key, title=title, author=author)
        mark = json.loads(raw) if raw else {}
        if mark and matches(mark.get('quote'), mark.get('body'), mark.get('title')):
            yield dict(**base, quote=excerpt(mark.get('quote', '')), position=mark.get('chapter', 0),
                       offset=mark.get('offset', 0), noteId=mark_id)
        elif matches(title, author):
            yield base
    for key, bank, title in db.execute("""SELECT id,bank_id,json_extract(data,'$.title') FROM questions
            WHERE COALESCE(json_extract(data,'$.archived'),0)=0 ORDER BY bank_id,position"""):
        if title and matches(title):
            yield dict(kind='practice', questionId=key, bankId=bank, title=title[:1000], quote=excerpt(title))
