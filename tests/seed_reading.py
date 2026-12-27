"""真窗口回归用的合成阅读库。仅在项目 .qa 内新建，禁止复用已有库。"""
from pathlib import Path
import sys

from fastapi.testclient import TestClient

from learndesk import daily_archive as archive
from learndesk.app import create_app
from scripts.demo import populate
from test_daily import DAY, create_example, example_pack

TITLE = '平均数变大，结论就变了吗？'
PAUSE = '**你会把这次进步归功于新方法吗？**'
SAMPLE = """班级换了一种作业讲评方式。月初的平均分是 70 分，月底变成了 76 分。老师准备在教研会上介绍这个变化。

{pause}

## 先看看名单

你拿到两张成绩表。第一张有四十行，第二张有三十六行。老师说月底有一场比赛，几名同学去了外地。需要先知道谁参加了两次考试。

## 先算一个小例子

三个人第一次分别考了 60、70 和 80 分，平均分是 70 分。第二次只有后两个人参加，成绩仍然是 70 和 80 分，平均分却变成了 75 分。

## 再核对原始记录

把两张表按学号排在一起，先圈出缺考和新加入的人。接着把两次都参加的学生单独放一列，分别算两次平均分。保留两列名单，才知道比较的是哪些人。

## 平均数回答什么

两份成绩表可以分别描述两次到场者的表现。要比较同一批学生的变化，还需要把他们前后的成绩逐个配对。要判断教学方法的影响，还需要考虑试题难度、练习时间和其他同期变化。

## 容易忽略的条件

这里的关键是，**参加两次考试的可能并不是同一批学生**。即使每个人的分数都没变，只要样本构成发生变化，平均分就可能提高。

## 下一步怎样核对

先核对学号，比较每个学生前后的分数。再看看缺考的学生原本处于什么水平。记下仍然无法确定的条件。

## 三道检验题

**1．两次到场的人数不同时，应该先核对什么？**

- A. 到场名单
- B. 试卷颜色

**2．例子中只剩下两个人时，平均分是多少？**

**3．看到平均分上升就能确认新方法有效吗？**

- A. 能
- B. 不能

**我的作答**　（在这里填写）
"""


def seed(root):
    qa = Path(__file__).resolve().parents[1] / '.qa'
    root = root.resolve()
    if qa.resolve() != qa or not root.is_relative_to(qa) or 'desktop' not in root.relative_to(qa).parts:
        raise ValueError('只能在本项目 .qa 的桌面验收轮次下新建示例库')
    root.mkdir(parents=True, exist_ok=False)
    data, source = root / 'data', root / 'reading-sample'
    create_example(source)
    rows = [('2026-01-03', '021', '温度相同，为什么触感不同？', '热传递', 7),
            ('2026-01-04', '022', '直线距离和步行路程', '路径选择', 4),
            ('2026-01-05', '023', '比较走路用时，起点相同吗？', '观察条件', 3),
            ('2026-01-05', '024', TITLE, '样本构成', 12)]
    with (source / archive.INDEX).open('a', encoding='utf-8') as index:
        for day, issue, title, topic, minutes in rows:
            name = f'{day}-{issue}.md'
            index.write(f'| {day} | {issue} | [{title}](文章/{name}) | {topic} | {minutes} 分钟 |\n')
            header = (f'---\ntitle: {title}\ndate: {day}\nissue: "{issue}"\nkind: article\n'
                      f'status: archived\ndifficulty: 3\ndomain: E\nprinciple: {topic}\n---\n# {title}\n\n')
            body = SAMPLE.format(pause=PAUSE) if issue == '024' else f'从一次日常观察出发，提出有关{topic}的问题。\n'
            (source / '文章' / name).write_text(header + body, encoding='utf-8')
    with TestClient(create_app(data)) as client:
        populate(client)
        generation = client.get('/api/bootstrap').json()['generation']
        attached = client.post('/api/daily/source', json=dict(generation=generation, source=str(source), feedback=False))
        attached.raise_for_status()
        for day, issue in ((DAY, '001'), ('2026-01-05', '024')):
            page = client.get(f'/api/daily/{day}?issue={issue}')
            page.raise_for_status()
            doc = page.json()
            pack = example_pack(doc)
            if issue == '024':
                pack.update(date=day, issue=issue, pause=PAUSE, guesses=['先核对名单', '可以直接判断'],
                            recall='平均分变大时，先核对哪一份记录？')
                for solution, answer in zip(pack['solutions'], ('A', '75', 'B')):
                    solution['answer'] = answer
            archive.write_json(archive.lesson_path(data / 'daily', doc), pack)
        result = client.get('/api/daily?history=true').json()
        assert len(result['items']) == 5 and result['items'][0]['issue'] == '024' and result['items'][0]['ready']
        assert result['feedback'] is False
        print('已建立合成阅读库，共 5 篇，包含同日两篇和两个检验题组。')


if __name__ == '__main__':
    seed(Path(sys.argv[1]))
