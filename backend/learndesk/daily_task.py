"""原有每日写作任务的文件入口。无需启动窗口、服务或个人库。"""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
import sys

from . import daily_archive as archive

HEADING = '## 知习作答记录'
HEADER = (HEADING + '\n\n按北京时间逐次记录，仅计入真实提交。与对话、文末作答合并时按同一次行为去重。'
          '\n\n| 时间 | 篇号 | 题目 | 过程 | 表现 |\n|---|---|---|---|---|')
MARKER = re.compile(r'<!--知习:([a-f0-9]{32})-->')


def _settings(folder, source):
    settings = archive.connection(folder)
    if not settings['source'] or Path(settings['source']) != source:
        raise ValueError('写作任务与知习绑定的归档目录不同，未写入。')
    return settings


def _row(event):
    stamp = datetime.fromisoformat(event['at']).astimezone(archive.BEIJING).strftime('%Y-%m-%d %H:%M:%S')
    num = event['number']
    result = '未提交答案'
    if event['action'] == 'submit':
        kind = ('恢复后作答，独立性待核对' if event.get('previous') else
                '首答' if event['attempt'] == 1 else f'第 {event["attempt"]} 次答题')
        help_used = '看过解析' if event['revealed'] else f'提示 {event["hints"]} 级' if event['hints'] else '无提示'
        action = f'{kind}，{help_used}'
        result = event['answer'] + ('，正确' if event['correct'] else '，错误')
    else:
        action = {'hint': f'查看第 {event["hints"]} 级提示', 'pass': '暂时不会',
                  'reveal': '查看解析'}[event['action']]
    return (f'| {stamp} | {event["issue"]} | {num} · {archive.TOPICS[num-1]} | {action} | '
            f'{result} <!--知习:{event["id"]}--> |')


def sync(folder, source, mailbox):
    """只有学习档案中已复读到的事件才签收。中途退出后可用同一命令继续。"""
    inbox = archive.local_file(mailbox / 'events')
    log = archive.local_file(source / archive.LOG)
    original = archive.read_text(log, 16 * 1024 * 1024)
    if not re.search(r'^kind:\s*learning-log\s*$', original, re.M) or '# 学习档案' not in original:
        raise ValueError('学习档案不匹配，未写入。')
    ids = set(MARKER.findall(original))
    try:
        received = archive.received_ids(mailbox)
    except (OSError, ValueError):
        return dict(archived=0, needs_review=1, issues=[], delivery='conflict')
    if received and not received.issubset(ids):
        return dict(archived=0, needs_review=1, issues=[], delivery='conflict')
    entries = archive.directory(source)
    docs, rows, invalid = {}, [], 0
    positions = Counter()

    def position(event):
        return event['date'], event['issue'], event['version'], event['seq']

    for path in sorted(inbox.glob('*.json')):
        try:
            event = archive.read_json(path)
            if path.stem in ids:
                positions[position(event)] += 1
                continue
            key = event['date'], event['issue']
            if key not in docs:
                doc = archive.article(source, archive.find_entry(entries, *key))
                docs[key] = doc, archive.lesson(folder, doc)
            doc, pack = docs[key]
            if event['id'] != path.stem or not pack:
                raise ValueError('找不到对应的题解。')
            archive.validate_fact(doc, event)
            if event['action'] == 'submit':
                i = event['number']-1
                key = archive.normalize(doc['questions'][i], pack['solutions'][i]['answer'])
                if event['correct'] != (event['answer'] == key):
                    raise ValueError('题解与当时的判分不符。')
            positions[position(event)] += 1
            rows.append(event)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            invalid += 1
    unique = [e for e in rows if positions[position(e)] == 1]
    invalid += len(rows) - len(unique)
    rows = unique
    if rows:
        rows.sort(key=lambda e: (e['at'], e['seq']))
        lines = [_row(e) for e in rows]
        if HEADING not in original.splitlines():
            updated = original.rstrip('\n') + '\n\n' + HEADER + '\n' + '\n'.join(lines) + '\n'
        else:
            # 仅向约定的明细表追加，保留表后的用户批注及其他小节。
            if original.count(HEADER) != 1 or original.splitlines().count(HEADING) != 1:
                raise ValueError('知习作答记录的表头有变化，请先核对学习档案。')
            end = original.index(HEADER) + len(HEADER)
            while original.startswith('\n|', end):
                next_line = original.find('\n', end+1)
                end = next_line if next_line >= 0 else len(original)
            updated = original[:end] + '\n' + '\n'.join(lines) + original[end:]
        if archive.read_text(log, 16 * 1024 * 1024) != original:
            raise ValueError('学习档案正在编辑，本次未写入。')
        if not _settings(folder, source)['feedback']:
            return {'feedback': 'off'}
        archive.write_file(log, updated)
        check = archive.read_text(log, 16 * 1024 * 1024)
        if check != updated:
            raise ValueError('请重新核对学习档案，暂不签收。')
        ids = set(MARKER.findall(check))
    result = dict(archived=len(rows), needs_review=invalid, issues=sorted({e['issue'] for e in rows}))
    if ids and ids != received:
        # 归档过程中若有其他进程修改回执，保留现场，待核对后再签收。
        try:
            current = archive.received_ids(mailbox)
        except (OSError, ValueError):
            return dict(result, needs_review=invalid + 1, delivery='conflict')
        if current == ids:
            return result
        if current != received:
            return dict(result, needs_review=invalid + 1, delivery='conflict')
        try:
            archive.write_json(mailbox / 'received.json', {'ids': sorted(ids)}, create_only=received is None)
        except FileExistsError:
            return dict(result, needs_review=invalid + 1, delivery='conflict')
    return result


def run(args):
    parser = argparse.ArgumentParser(description='每日写作前归集知习反馈，归档后核对配套题解。')
    parser.add_argument('action', choices=('sync', 'inspect', 'publish'))
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--date')
    parser.add_argument('--issue', help='同日有多篇时，指定保留前导零的篇号，如 003。')
    opts = parser.parse_args(args)
    folder = archive.local_file(opts.data / 'daily')
    source = archive.local_file(opts.archive)
    settings = _settings(folder, source)
    if opts.action == 'sync':
        if not settings['feedback']:
            return {'feedback': 'off'}
        return sync(folder, source, archive.mailbox(folder, archive.source_id(source)))
    if opts.action == 'publish':
        raw = sys.stdin.buffer.read(128 * 1024 + 1)
        if len(raw) > 128 * 1024:
            raise ValueError('题解超过大小限制，请核对后再交付。')
        draft = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(draft, dict):
            raise ValueError('请给出配套题解对象。')
        _settings(folder, source)
    # 从标准输入接收题解可能需要等待，收到后再核对最新目录、题面和预测行。
    entries = archive.directory(source)
    doc = archive.article(source, archive.find_entry(entries, opts.date, opts.issue))
    if opts.action == 'publish':
        archive.validate_pack(doc, draft)
        path = archive.lesson_path(folder, doc)
        if not path.exists():
            try:
                archive.write_json(path, draft, create_only=True)
            except FileExistsError:
                pass
        if archive.read_json(path) != draft:
            raise ValueError('已有不同题解，需核对后再处理，未覆盖。')
        if archive.lesson(folder, doc) != draft:
            raise ValueError('题解复读未通过。')
    return dict(date=doc['date'], issue=doc['issue'], version=doc['version'],
                questions=len(doc['questions']), ready=bool(archive.lesson(folder, doc)))


def main(args):
    try:
        result = run(args)
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 2 if result.get('needs_review') else 0
