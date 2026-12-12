"""将本机导出的课堂记录转为知习分拣包，只迁移已能对应到课程的小节。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
import zipfile


def player_key(value):
    url = urlsplit(value)
    host = re.sub(r'^(www\.|m\.)', '', url.hostname or '')
    query = parse_qs(url.query)
    if host in ('youtube.com', 'youtube-nocookie.com', 'youtu.be'):
        video = (url.path[1:] if host == 'youtu.be' else query.get('v', [url.path.split('/')[-1]])[0])
        return 'yt-' + video if re.fullmatch(r'[\w-]{11}', video) else None
    if host == 'bilibili.com' and (match := re.match(r'^/video/(BV[0-9A-Za-z]+)', url.path)):
        return f'bv-{match[1]}-{int(query.get("p", [1])[0]) or 1}'
    if host == 'douyin.com' and (match := re.match(r'^/video/(\d+)', url.path)):
        return 'dy-' + match[1]
    return None


def page_key(value):
    value = value.split('#')[0].encode('utf-16-le')
    digest = 2166136261
    for index in range(0, len(value), 2):
        digest = ((digest ^ int.from_bytes(value[index:index+2], 'little')) * 16777619) & 0xffffffff
    return format(digest, 'x')


def converted(course, old_lessons, state):
    lookup = {x['id']: x for unit in course['units'] for x in unit['lessons']}
    completed = state.get('shortDone')
    if completed is None:
        completed = [s['id'] for s in old_lessons if s['unit'] in state.get('done', []) or
                     s['legacySession'] - 1 in state.get('sessions', {}).get(str(s['unit']), [])]
    rows, unresolved = [], []
    known = set(lookup)
    old_by_id = {s['id']: s for s in old_lessons}
    first_in_unit = {}
    for old in old_lessons:
        if old['id'] in lookup:
            first_in_unit.setdefault(str(old['unit']), old['id'])
    if state.get('lastLesson') and state['lastLesson'] not in known:
        unresolved.append('lastLesson')
    unit_notes = {}
    for field in ('notes', 'tasks'):
        for unit, value in state.get(field, {}).items():
            if not value:
                continue
            target = first_in_unit.get(str(unit))
            if not target:
                unresolved.append(f'{field}/{unit}')
                continue
            title = '笔记' if field == 'notes' else '任务索引'
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            unit_notes.setdefault(target, []).append(f'原单元 {unit} · {title}\n{text}')
    for ref in state.get('wrong', []):
        unit = str(ref).partition(':')[0]
        target = first_in_unit.get(unit)
        if not target:
            unresolved.append('wrong/' + str(ref))
        else:
            unit_notes.setdefault(target, []).append('待核对的旧版单元错题 · ' + str(ref))
    for resource in state.get('saved', []):
        anchor = next((s['id'] for s in old_lessons if s['id'] in lookup and
                       resource in (s.get('resource'), s.get('videoResource'))), None)
        if not anchor:
            unresolved.append('saved/' + str(resource))
        else:
            unit_notes.setdefault(anchor, []).append('原资源收藏 · ' + str(resource))
    if state.get('shortDone') is None:
        for unit in set(map(str, state.get('done', []))) | set(state.get('sessions', {})):
            if unit not in first_in_unit:
                unresolved.append('sessions/' + unit)
    for field in ('lessonNotes', 'lessonDrafts', 'lessonSourcesUsed', 'savedLessons', 'lessonWrong'):
        if set(state.get(field, [])) - known:
            unresolved.append(field)
    if set(completed) - known:
        unresolved.append('shortDone')
    for lesson_id, lesson in lookup.items():
        row = dict(course_id=course['id'], lesson_id=lesson_id)
        notes = []
        if lesson_id in completed:
            row['done'] = True
        if lesson_id in state.get('savedLessons', []):
            row['starred'] = True
        if lesson_id in state.get('lessonWrong', []):
            row['review'] = True
        if (note := state.get('lessonNotes', {}).get(lesson_id)):
            notes.append(note)
        if (draft := state.get('lessonDrafts', {}).get(lesson_id)):
            row['draft'] = draft
        old = old_by_id.get(lesson_id, {})
        if row.get('draft') or row.get('review'):
            # 只在原题文本和稳定标识都对应时挂接，其他记录保留来源并由本人核对。
            match = next((q for q in lesson.get('questions', [])
                          if q['id'] == 'transfer-' + lesson_id and old.get('transfer') == q.get('title')), None)
            if match:
                row['question_id'] = match['id']
                row['question_title'] = match['title']
            if old.get('action') and row.get('draft'):
                notes.append('原课堂任务 · ' + lesson_id + '\n' + old['action'])
        notes.extend(unit_notes.get(lesson_id, []))
        if notes:
            row['notes'] = notes
        videos = {player_key(r['url']): r['id'] for r in lesson.get('resources', [])
                  if r['kind'] == 'video' and r.get('url')}
        handouts = {page_key(r['url']): r['id'] for r in lesson.get('resources', [])
                    if r['kind'] == 'pdf' and r.get('url')}
        for field, output, options in [('mediaPositions', 'positions', videos), ('materialPages', 'bookmarks', handouts)]:
            for k, location in state.get(field, {}).items():
                owner, _, ref = k.partition('~')
                if owner != lesson_id:
                    continue
                if ref not in options:
                    unresolved.append(field + '/' + lesson_id)
                    continue
                row.setdefault(output, {})[options[ref]] = location
        if (source := state.get('lessonSourcesUsed', {}).get(lesson_id)):
            if source in videos:
                row['source'] = videos[source]
            else:
                unresolved.append('lessonSourcesUsed/' + lesson_id)
        if len(row) > 2:
            rows.append(row)
    for field in ('mediaPositions', 'materialPages'):
        if any(k.partition('~')[0] not in known for k in state.get(field, {})):
            unresolved.append(field)
    data = dict(tables={}, progress=rows)
    if state.get('lastLesson') in lookup:
        data['active'] = dict(course_id=course['id'], lesson_id=state['lastLesson'])
    elif not state.get('lastLesson') and state.get('last') and (rows or 'shortDone' not in state):
        anchor = first_in_unit.get(str(state['last']))
        if not anchor:
            unresolved.append('last')
        else:
            data['active'] = dict(course_id=course['id'], lesson_id=anchor)
    if unresolved:
        raise ValueError('下列记录找不到对应来源，请保留导出文件并核对课程：' + '、'.join(unresolved[:10]))
    return data


def write_package(out, data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    manifest = dict(format='deskpack', product='LearnDesk', version=1,
                    created_at=datetime.now(timezone.utc).isoformat(),
                    records_sha256=hashlib.sha256(raw).hexdigest(), files={})
    with zipfile.ZipFile(out, 'x', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('records.json', raw)
        archive.writestr('manifest.json', json.dumps(manifest))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('course_json', type=Path)
    p.add_argument('short_lessons_json', type=Path)
    p.add_argument('exported_json', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    converted_data = converted(*(json.loads(path.read_text(encoding='utf-8-sig')) for path in
                                 (args.course_json, args.short_lessons_json, args.exported_json)))
    write_package(args.output, converted_data)
    print('已生成分拣包，涉及', len(converted_data['progress']), '个小节')
