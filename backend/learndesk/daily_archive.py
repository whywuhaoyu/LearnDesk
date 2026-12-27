"""每日认知拓展的本机文件约定。知习与写作任务共用解析和核对逻辑，不依赖应用数据库。"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote
from uuid import uuid4

BEIJING = timezone(timedelta(hours=8))
INDEX = '00-每日阅读.md'
LOG = '01-学习档案.md'
TOPICS = ('辨别机制', '陌生迁移', '适用边界')
DAY = r'\d{4}-\d{2}-\d{2}'
ISSUE = r'\d{3,6}'
ROW = re.compile(rf'^\|\s*({DAY})(?:（加更）)?\s*\|\s*({ISSUE})\s*\|\s*\[([^\]]+)\]\(文章/([^)]+)\)\s*\|'
                 r'\s*([^|]+)\|\s*([^|]+)\|', re.M)
QUESTION = re.compile(r'^\*\*([1-3])[．.、]\s*(.+?)\*\*\s*$', re.M)
CHOICE = re.compile(r'^[-*]\s+([A-Z])[.．、]\s*(.+?)\s*$', re.M)
REFERENCE = re.compile(r'(?m)^##[ \t]+(?:资料与原文|原文与资料|参考资料|参考文献|资料来源)[ \t]*$')
ARTICLE_LINK = re.compile(r'(?<!!)\[([^\]\n]+)\]\(([^()\n]+\.md)\)')
LINK = re.compile(r'!?\[([^\]\n]*)\]\([^()\n]*\)')


def local_file(path):
    """输入只允许本地绝对路径。系列目录、单篇、题解、交换文件都不跟随联接。"""
    path = Path(path)
    if (not path.is_absolute() or '..' in path.parts or str(path).startswith(('\\\\', '//'))
            or ':' in str(path)[len(path.anchor):]):
        raise ValueError('请选择本机的正式归档目录。')
    for part in (*reversed(path.parents), path):
        if part.is_symlink() or part.is_junction():
            raise ValueError('请使用原始目录，不能使用联接或符号链接。')
    return path


def read_text(path, limit=1024 * 1024):
    path = local_file(path)
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f'{path.name} 缺失或超过大小限制。')
    return path.read_text(encoding='utf-8-sig')


def write_file(path, content, *, create_only=False):
    path = local_file(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{uuid4().hex}.pending')
    with tmp.open('x', encoding='utf-8', newline='') as out:
        out.write(content)
        out.flush()
        os.fsync(out.fileno())
    if not create_only:
        os.replace(tmp, path)
        return
    # 题解和作答文件只允许新建。另一进程在核对之后抢先交付时，不替换它的原件。
    try:
        if os.name == 'nt':
            os.rename(tmp, path)
        else:
            os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_json(path, data, *, create_only=False):
    write_file(path, json.dumps(data, ensure_ascii=False, indent=2) + '\n', create_only=create_only)


def read_json(path):
    value = json.loads(read_text(path))
    if not isinstance(value, dict):
        raise ValueError('每日阅读文件格式不正确。')
    return value


def connection(folder):
    path = local_file(folder / 'source.json')
    if not path.exists():
        return {'source': '', 'feedback': False}
    data = read_json(path)
    if not isinstance(data.get('source'), str) or type(data.get('feedback')) is not bool:
        raise ValueError('请重新选择每日阅读目录。')
    return {'source': data['source'], 'feedback': data['feedback']}


def source_id(source):
    """同一篇文章可能存在于不同归档。换目录时隔离作答与交付，不把历史反馈发给新目录。"""
    return sha256(os.path.normcase(str(Path(source))).encode('utf-8')).hexdigest()


def mailbox(folder, channel_id):
    return folder / 'feedback' / channel_id


def received_ids(folder):
    """回执缺失可以从档案补签，已存在但不可核对的原件必须保留。"""
    path = local_file(folder / 'received.json')
    try:
        path.stat()
    except FileNotFoundError:
        return None
    try:
        data = json.loads(read_text(path, 16 * 1024 * 1024))
        if isinstance(data, dict) and set(data) == {'ids'}:
            ids = data['ids']
            if (isinstance(ids, list) and all(isinstance(key, str) and re.fullmatch('[0-9a-f]{32}', key)
                                              for key in ids) and len(ids) == len(set(ids))):
                return set(ids)
    except (ValueError, RecursionError):
        pass
    raise ValueError('签收回执格式异常，请核对原件。')


def directory(source):
    """目录是唯一清单。只认已列出的单层日期文件名，避免半成品和任意相对路径。"""
    text = read_text(Path(source) / INDEX, 4 * 1024 * 1024)
    if not re.search(r'^kind:\s*index\s*$', text, re.M) or '# 每日认知拓展' not in text:
        raise ValueError('请选择每日认知拓展系列的 00-每日阅读.md。')
    entries, files = {}, set()
    for day, issue, title, name, fields, minutes in ROW.findall(text):
        date.fromisoformat(day)
        name = unquote(name)
        if (not name.startswith(day + '-') or not name.endswith('.md')
                or re.search(r'[/\\:\x00-\x1f]', name) or len(name) > 240):
            raise ValueError('目录中的文章文件名不符合日期命名规则。')
        if issue in entries or os.path.normcase(name) in files:
            raise ValueError('每日阅读目录中有重复篇号或文件，请先核对。')
        files.add(os.path.normcase(name))
        entries[issue] = dict(date=day, issue=issue, title=title.strip(), filename=name,
                              fields=fields.strip(), minutes=minutes.strip())
    if not entries:
        raise ValueError('目录里还没有可识别的已归档文章。')
    return entries


def find_entry(entries, day, issue=None):
    """旧调用可按日期打开唯一一篇。同日有加更时，必须按篇号核对，不能猜测目标。"""
    if issue is not None:
        entry = entries.get(issue)
        if entry and entry['date'] == day:
            return entry
    else:
        matches = [r for r in entries.values() if r['date'] == day]
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise ValueError('同日有多篇文章，请同时指定篇号。')
    raise ValueError('请核对每日阅读目录中的日期和篇号。')


def reading_order(entry):
    return entry['date'], int(entry['issue'])


def parse_questions(section):
    matches = list(QUESTION.finditer(section))
    if [x[1] for x in matches] != ['1', '2', '3']:
        return []
    result = []
    for i, match in enumerate(matches):
        block = section[match.end():matches[i+1].start() if i < 2 else None].strip()
        options = CHOICE.findall(block)
        if ((block and not options) or len(options) == 1 or len(options) > 8
                or any(k != chr(65+j) for j, (k, _) in enumerate(options))
                or CHOICE.sub('', block).strip()):
            return []
        result.append({'title': match[2].strip(), 'options': [v.strip() for _, v in options]})
    return result


def _description(meta, text, fields):
    """从正文取导读与汉字数。保留原文，不将题目、书目、网址和技术注释算进篇幅。"""
    main = REFERENCE.split(text, maxsplit=1)[0]
    main = re.sub(r'<!--.*?-->', '', main, flags=re.S)
    main = re.sub(r'(?m)^(?:#{1,6}\s+|\[返回每日阅读\]).*$', '', main)
    main = LINK.sub(r'\1', main)
    main = re.sub(r'https?://\S+', '', main)
    words = len(re.findall(r'[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]', main))
    first = re.split(r'\n\s*\n', main.strip(), maxsplit=1)[0]
    lead = re.sub(r'\s+', ' ', first.replace('**', '').replace('`', '')).strip()
    subjects = meta.get('discipline', '').strip('[]')
    disciplines = [s.strip(" \"'") for s in re.split(r'[,，、×]', subjects or fields) if s.strip(" \"'")]
    domain = meta.get('domain', '')
    return dict(words=words, lead=lead[:180] + ('…' if len(lead) > 180 else ''),
                principle=meta.get('principle', ''), disciplines=list(dict.fromkeys(disciplines)),
                domain=domain if re.fullmatch('[A-T]', domain) else '')


def article(source, entry):
    raw = read_text(Path(source) / '文章' / entry['filename'])
    head = re.match(r'^---\n(.*?)\n---\n(.*)', raw, re.S)
    if not head:
        raise ValueError('文章开头缺少归档信息。')
    meta = {k: v.strip().strip('"\'') for k, v in re.findall(r'^(\w+):[ \t]*([^\n]+)', head[1], re.M)}
    if (meta.get('kind') != 'article' or meta.get('status') != 'archived'
            or meta.get('date') != entry['date'] or meta.get('issue') != entry['issue']
            or meta.get('title') != entry['title']):
        raise ValueError('文章尚未归档或与目录的日期、篇号、标题不一致。')
    body = head[2].strip()
    # 文末作答属于原渠道，既不当题面，也不作为知习的首次提交。
    full = re.split(r'(?m)^\*\*我的作答\*\*', body, maxsplit=1)[0].strip()
    parts = re.split(r'(?m)^## 三道检验题[ \t]*$', full, maxsplit=1)
    questions = parse_questions(parts[1]) if len(parts) == 2 else []
    text = parts[0].strip()
    title = re.search(r'(?m)^# ' + re.escape(entry['title']) + r'[ \t]*$', text)
    if title:
        text = text[title.end():].strip()
    text = re.sub(r'^\*\*[^\n]+\*\*[^\n]*难度[^\n]*\n', '', text).strip()
    difficulty = meta.get('difficulty', '')
    digest = sha256(json.dumps(questions, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return dict(**entry, channel=source_id(source), body=text, original=full, questions=questions, version=digest,
                **_description(meta, text, entry['fields']),
                difficulty=int(difficulty) if difficulty in ('1', '2', '3', '4', '5') else None)


def article_markup(text):
    """示例代码和隐藏注释内的链接不代表实际引用。"""
    return re.sub(r'<!--.*?-->|~~~.*?~~~|\x60{3}.*?\x60{3}|\x60[^\x60\n]*\x60', '', text, flags=re.S)


def references(text):
    """保留作者同段解释。单独的篇名链接可跳转，不作为知识联系。"""
    text = article_markup(text)
    for paragraph in re.split(r'\n[ \t]*\n', text):
        if '.md)' not in paragraph:
            continue
        plain = LINK.sub(r'\1', paragraph).replace('**', '').strip()
        plain = re.sub(r'\s+', ' ', plain)
        explanation = ARTICLE_LINK.sub('', paragraph).strip(' \n\t·/｜|:：、。-*#→←')
        if not explanation or explanation in ('上一篇', '下一篇', '返回', '往期', '目录', '相关阅读'):
            plain = ''
        for link in ARTICLE_LINK.finditer(paragraph):
            yield unquote(link[2]), plain if len(plain) <= 600 else ''


def normalize(question, answer):
    if not isinstance(answer, str):
        raise ValueError('请填写有效答案。')
    answer = answer.strip().upper()
    if question['options']:
        if len(answer) != 1 or not 'A' <= answer <= chr(64+len(question['options'])):
            raise ValueError('请选择本题已有的选项。')
        return answer
    if not re.fullmatch(r'-?\d{1,16}(?:\.\d{1,12})?', answer):
        raise ValueError('请填写整数或小数，不含单位。')
    return '0' if not Decimal(answer) else format(Decimal(answer).normalize(), 'f')


def _paragraph(text):
    return isinstance(text, str) and 0 < len(text.strip()) <= 2000


def validate_pack(doc, data):
    if any(data.get(k) != doc[k] for k in ('date', 'issue', 'version')):
        raise ValueError('题解与原文的日期、篇号或题面版本不同。')
    solutions = data.get('solutions')
    if len(doc['questions']) != 3 or not isinstance(solutions, list) or len(solutions) != 3:
        raise ValueError('请核对文末三道题和配套题解。')
    for question, item in zip(doc['questions'], solutions):
        if not isinstance(item, dict) or not _paragraph(item.get('explanation')):
            raise ValueError('每题都需要解析。')
        normalize(question, item.get('answer'))
        hints = item.get('hints')
        if not isinstance(hints, list) or len(hints) != 2 or not all(map(_paragraph, hints)):
            raise ValueError('每题需要两级提示。')
    pause, guesses = data.get('pause'), data.get('guesses')
    if (not _paragraph(pause) or doc['body'].splitlines().count(pause) != 1
            or not isinstance(guesses, list) or not 2 <= len(guesses) <= 4
            or not all(_paragraph(g) and len(g) <= 80 for g in guesses)):
        raise ValueError('请用正文中唯一的一整行设置预测点，并给出两到四个选项。')
    if data.get('cover', 'book') not in ('book', 'sound', 'rings'):
        raise ValueError('插图类型无效。')
    if 'recall' in data and (not _paragraph(data['recall']) or len(data['recall']) > 180):
        raise ValueError('回顾问题请控制在 180 字以内。')
    return data


def lesson_names(doc):
    return f"{doc['date']}-{doc['issue']}.json", doc['date'] + '.json'


def lesson_path(folder, doc):
    # 已交付的单日题解原位保留。新题解按日期与篇号命名，互不占用。
    base = folder / 'lessons' / doc['channel']
    current_name, legacy_name = lesson_names(doc)
    target = local_file(base / current_name)
    if target.exists():
        return target
    try:
        legacy = local_file(base / legacy_name)
        if legacy.exists() and read_json(legacy).get('issue') == doc['issue']:
            return legacy
    except (ValueError, OSError):
        # 无法核实归属的旧文件保持原样，不让它阻断同日其他篇的独立交付。
        pass
    return target


def lesson(folder, doc):
    try:
        data = read_json(lesson_path(folder, doc))
        return validate_pack(doc, data)
    except (ValueError, OSError):
        return None


def fact_id(doc, event):
    """标识包含交付的全部事实，防止同名文件内容被意外改写后误签收。"""
    fields = {k: v for k, v in event.items() if k != 'id'}
    payload = json.dumps([doc['channel'], fields], sort_keys=True, ensure_ascii=False)
    return sha256(payload.encode('utf-8')).hexdigest()[:32]


def validate_fact(doc, event):
    """交换目录是输入边界。只接收可核对的题号与事实，绝不把自由文本当作反馈。"""
    if (set(event) - {'previous'} != {'date', 'issue', 'version', 'id', 'seq', 'at', 'number', 'action', 'attempt',
                        'hints', 'revealed', 'answer', 'correct'}
            or type(event.get('previous', False)) is not bool
            or any(event[k] != doc[k] for k in ('date', 'issue', 'version'))
            or not isinstance(event['id'], str) or not re.fullmatch('[0-9a-f]{32}', event['id'])
            or event['id'] != fact_id(doc, event)
            or any(type(event[k]) is not int for k in ('number', 'seq', 'attempt', 'hints'))
            or not 1 <= event['number'] <= 3 or not 0 <= event['hints'] <= 2
            or event['attempt'] < 0 or event['seq'] < 1
            or event['attempt'] + event['hints'] + int(bool(event['revealed'])) > event['seq']
            or type(event['revealed']) is not bool
            or event['action'] not in ('submit', 'hint', 'pass', 'reveal')
            or not isinstance(event['at'], str) or not datetime.fromisoformat(event['at']).tzinfo):
        raise ValueError('学习反馈字段不匹配。')
    if event['action'] == 'submit':
        if (not event['attempt'] or type(event['correct']) is not bool or
                event['answer'] != normalize(doc['questions'][event['number']-1], event['answer'])):
            raise ValueError('学习反馈的作答值无效。')
    elif event['correct'] is not None or event['answer'] != '':
        raise ValueError('未作答的反馈不能含判分。')
    elif (event['action'] == 'hint' and (not event['hints'] or event['revealed'])
          or event['action'] == 'pass' and event['revealed']
          or event['action'] == 'reveal' and not event['revealed']):
        raise ValueError('学习反馈与求助过程不符。')
