"""生成逐周积累的隔离示例。新建 .qa/<批次>/desktop/years*，从不复用或修改现有库。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sys
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from learndesk import daily, daily_archive as archive, inquiry_store, lessons
from learndesk.app import create_app
from scripts.demo import populate

WINDOWS = (1, 7, 30, 180, 365)
# 上个月第 29 天后停用 22 天，再次打开时仍有旧文章、解释和笔记。
AGES = sorted({364, 179, 29, 6, 3, 0, *range(36, 360, 7)}, reverse=True)
CASES = (
    ('R', '统计学 × 交通', '等车时间为什么不同？站台上的观察',
     '环线车连续两班间隔两分钟，接下来要等十八分钟。把这个二十分钟的片段重复几次。',
     '站台上的蓝色长椅旁，每隔一分钟记录一次下一辆车还要多久。',
     '平均间隔十分钟，随机到站一定只等五分钟吗？', '平均等候时间应该是间隔的一半。',
     '长间隔覆盖了更多到站时刻。先按各段所占时间加权，再比较等候时间。'),
    ('P', '城市交通 × 规划', '等车时间为什么不同？时刻表上的约定',
     '小镇末班接驳车在整点发车。一组人看了公告，另一组人从广场随时出发。',
     '广场上的铜钟响过后，错过末班车的人没有进入候车记录。',
     '只统计成功上车的人会漏掉谁？', '只要把乘客的等候时间相加就行。',
     '还应该记录未能上车和放弃等待的人，先说明统计对象。'),
    ('E', '数学 × 几何', '同样长的围栏能圈出多大一块地？',
     '有二十四米围栏，可以围成四米乘八米或六米乘六米的菜地。',
     '把两块地都铺成一平方米的方格，前者有三十二格，后者有三十六格。',
     '两块地周长相同，面积也相同吗？', '围栏一样长，圈住的地应该一样大。',
     '周长约束两条相邻边的和，面积取决于它们的乘积。'),
    ('S', '计算机 × 文本', '文件名相同，内容就一样吗？',
     '两份手稿都叫观察记录，第一份记录下午的天气，第二份增加了傍晚的风向。',
     '末页的风向标由东北改成了西南，文件的名称和页码都保持原样。',
     '只用文件名能找回旧段落吗？', '名称和页码足够定位。',
     '先保留引用片段和版本，原文发生变化时重新对照。'),
    ('L', '视觉艺术 × 构图', '移一步之后，画框里少了什么？',
     '把两只杯子摆在桌上，从不同方向画两张速写，杯子一直没有挪动。',
     '窗边的白瓷杯遮住了黑色杯柄，换到门口又能看见杯柄。',
     '速写里少了杯柄，实物也少了吗？', '画下来就是全部景象。',
     '画面记录特定角度的投影，物体之间的遮挡会改变可见部分。'),
    ('F', '历史 × 史料', '两封信都说下雨，描述的是同一天吗？',
     '两封虚构家书一封写于山城，一封从渡口寄出。两个信封盖着同一天的邮戳。',
     '渡口家书写着前天傍晚，山城手稿写的却是今天上午。',
     '邮戳上的日期能代表事件日期吗？', '邮戳相同就可以对齐时间。',
     '分别列出事件、书写和寄送三个时间，再比较两份记载。'),
    ('O', '日常生活 × 测量', '两只水杯的刻度相同吗？',
     '把一小杯水倒进另一只更宽的量杯，没有洒出，也没有另加水。',
     '宽口杯的液面下降了，杯底覆盖的面积同时变大。',
     '液面低了就表示水少了吗？', '水面越高应该装得越多。',
     '比较水量需要知道容器形状，不能只看液面高度。'),
    ('J', '社会观察 × 抽样', '邮局门口的人能代表全镇吗？',
     '同一张出行调查表，一次在周一上午发放，一次在周六下午发放。',
     '上午班次的工人很少出现在邮局门口，周末才能遇到他们。',
     '回收问卷越多就越有代表性吗？', '问卷多了，遗漏自然会变少。',
     '数量增加不能修复固定地点和时间造成的覆盖缺口。'),
)


def articles(source, today, days):
    folder = source / '文章'
    folder.mkdir(parents=True)
    index = ['---', 'kind: index', '---', '# 每日认知拓展', '']
    rows = []
    for i, age in enumerate(a for a in AGES if a < days):
        day, issue = (today - timedelta(days=age)).isoformat(), f'{i+1:03d}'
        domain, fields, title, background, quote, question, initial, answer = CASES[i % len(CASES)]
        cycle = i // len(CASES)
        variant = ('观察原例', '比较两次记录', '寻找遗漏', '改变一个前提', '画出时间线', '回到原有解释', '换一个场景')[cycle]
        if cycle:
            title += ' · ' + variant
            question = variant + ' · ' + question
            quote = '复查第' + str(cycle) + '组记录。' + quote.replace('蓝色长椅', '公交站牌').replace('广场上的铜钟', '塔楼时钟')
        name = f'{day}-{issue}.md'
        index.append(f'| {day} | {issue} | [{title}](文章/{name}) | {fields} | 3 分钟 |')
        header = (f'---\nkind: article\nstatus: archived\ndate: {day}\nissue: "{issue}"\ntitle: {title}\n'
                  f'domain: {domain}\ndifficulty: 2\nprinciple: {variant}\n---\n# {title}\n\n')
        body = f'{background}\n\n## {variant}\n\n{quote}\n\n## 留下问题\n\n{question}\n\n## 核对条件\n\n{answer}\n'
        (folder / name).write_text(header + body, encoding='utf-8')
        rows.append((day, issue, question, initial, answer, quote))
    (source / archive.INDEX).write_text('\n'.join(index) + '\n', encoding='utf-8')
    return rows


def seed(root, days=365):
    qa = Path(__file__).resolve().parents[1] / '.qa'
    root = root.absolute()
    parts = root.relative_to(qa).parts
    if (days not in WINDOWS or root.resolve() != root or len(parts) != 3 or parts[1] != 'desktop'
            or not re.fullmatch(r'years[-_a-zA-Z0-9]*', parts[2]) or not root.parent.is_dir()):
        raise ValueError('仅允许在本项目已有 .qa/<批次>/desktop 下新建 years 开头的示例目录')
    root.mkdir(exist_ok=False)
    started = perf_counter()
    now = datetime.now(archive.BEIJING)
    source = root / 'reading-sample'
    rows = articles(source, now.date(), days)
    with TestClient(create_app(root / 'data')) as client:
        def get(route, **params):
            reply = client.get('/api/' + route, params=params)
            reply.raise_for_status()
            return reply.json()

        def post(route, **payload):
            reply = client.post('/api/' + route, json={'generation': generation, **payload})
            reply.raise_for_status()
            return reply.json()

        def write(action, row=None, **values):
            if row:
                values.update(id=row['id'], revision=row['revision'])
            return post('inquiries', action=action, requestId=str(uuid4()), **values)

        populate(client)
        generation = get('bootstrap')['generation']
        post('daily/source', source=str(source), feedback=False)
        lesson = 'lessons/open-evidence/evidence-02'
        notes = 0
        for i, (day, issue, title, initial, answer, quote) in enumerate(rows):
            midnight = datetime.fromisoformat(day).replace(tzinfo=archive.BEIJING)
            step = min(timedelta(minutes=1), (now - midnight) / 6)
            at = min(midnight + timedelta(hours=9, minutes=10), now - step * 5)

            def stamp(delta):
                return (at + step * delta).astimezone(timezone.utc).isoformat()
            doc = get('daily/' + day, issue=issue)
            source_ref = {k: doc[k] for k in ('date', 'channel', 'title', 'version', 'issue', 'contentVersion')}
            source_ref.update(kind='daily', quote=quote)
            with patch.object(daily, 'now', return_value=stamp(0)):
                post('daily/' + day + '/reading', **{k: doc[k] for k in ('issue', 'version', 'channel', 'revision')},
                     read=True, unfolded=True, offset=0, percent=100, favorite=i % 5 == 0,
                     note=f'复查第 {issue} 篇，{title}', reflection='deeper' if i % 7 == 0 else '')
            with patch.object(inquiry_store, 'now', return_value=stamp(1)):
                row = write('create', title=title, initial=initial, source=source_ref)
            if i % 3 == 0:
                with patch.object(inquiry_store, 'now', return_value=stamp(2)):
                    row = write('addEvidence', row, source=source_ref, relation='补充背景', nature='教学演示')
                with patch.object(inquiry_store, 'now', return_value=stamp(3)):
                    row = write('explain', row, text=answer, reason='重新核对了原文中的观察条件。', evidenceIds=[row['evidence'][0]['id']])
                if i == 0:
                    with patch.object(inquiry_store, 'now', return_value=stamp(4)):
                        row = write('explain', row, text='二十分钟里有十八分钟落在长间隔中，不能给两个间隔相同权重。',
                                    reason='用站台记录算了一次时间占比。', evidenceIds=[row['evidence'][0]['id']])
                    preview = post('inquiries/preview', source=row['evidence'][0]['source'])
                    assert preview['available'] and quote in preview['paragraph']
            if i % 4 == 0:
                detail = get(lesson)
                with patch.object(lessons, 'now', return_value=stamp(5)):
                    post('lessons/notes', course_id='open-evidence', lesson_id='evidence-02',
                         revision=detail['record']['revision'], course_revision=detail['course_revision'],
                         resource_id='movie', seconds=15+i, active=False, body=f'第 {issue} 篇课堂旁注 · {answer}')
                notes += 1
        index = get('daily', history=True)
        assert len(index['items']) == len(rows) and not index['feedback']
        assert len(get(lesson)['record']['notes']) == notes
        counts = {}
        for period in WINDOWS:
            cutoff = (now.date() - timedelta(days=period-1)).isoformat()
            counts[period] = get('inquiries', fromDay=cutoff, limit=1)['total']
            assert counts[period] == sum(day >= cutoff for day, *_ in rows)
        print('分层天数及问题数', counts, '文章', len(rows), '课堂笔记', notes,
              '初始化与接口核验耗时', round(perf_counter()-started, 2), '秒')


if __name__ == '__main__':
    seed(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 365)
