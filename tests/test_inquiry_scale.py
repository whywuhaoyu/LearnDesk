"""按需运行的离线规模检查。使用 python -B tests/test_inquiry_scale.py，不接收真实资料库路径。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient

from learndesk import course_models, daily_archive, inquiry_models, inquiry_store, models
from learndesk.app import create_app
from learndesk.store import dumps, now


def populate(store, directory):
    articles = directory / '文章'
    articles.mkdir(parents=True, exist_ok=False)
    index = ['---', 'kind: index', '---', '# 每日认知拓展', '']
    today = datetime.now(daily_archive.BEIJING).date()
    for i in range(1000):
        day, issue = (today - timedelta(days=(999-i)//3)).isoformat(), f'{i+1:04d}'
        title = f'观察记录第{issue}篇'
        filename = f'{day}-{issue}.md'
        index.append(f'| {day} | {issue} | [{title}](文章/{filename}) | 统计学 × 教育 | 12 分钟 |')
        text = '\n\n'.join(f'## 第{j}节\n\n' + (f'用第{issue}组第{j}段合成资料检查检索和重排。'
                    '这些观察来自隔离样例，因此没有实际的研究结论。' * 4) for j in range(1, 21))
        if i % 50 == 49:
            text += '\n\n## 核对条件\n\n如果样本构成有变化，均分并不能直接用来判断学习成效。'
        (articles / filename).write_text(
            f'---\nkind: article\nstatus: archived\ndate: {day}\nissue: "{issue}"\ntitle: {title}\n---\n# {title}\n\n{text}',
            encoding='utf-8')
    (directory / daily_archive.INDEX).write_text('\n'.join(index), encoding='utf-8')
    stamp = now()
    with store.transaction() as db:
        db.execute("INSERT INTO banks(id,title,created_at) VALUES('practice','合成题目',?)", (stamp,))
        for i in range(10000):
            question = models.Question(id=f't{i}', bank_id='practice', title=f'检查题干检索第{i}题', reference='不得作为检索结果')
            db.execute('INSERT INTO questions VALUES(?,?,?,?)', (question.id, 'practice', question.model_dump_json(), i))
        db.execute("INSERT INTO subjects VALUES('study','合成课程','reading',0,0)")
        for i in range(50):
            lessons = [course_models.Lesson(id=f'L{j}', title=f'小节 {j}', guide=f'原理举例 {i}/{j}') for j in range(20)]
            course = course_models.Course(id=f'C{i}', title=f'课程 {i}', subject='合成课程', template='reading',
                                         units=[course_models.Unit(id='one', title='第一单元', lessons=lessons)])
            db.execute('INSERT INTO courses(id,subject_id,body,revision,updated_at) VALUES(?,?,?,?,?)',
                       (course.id, 'study', course.model_dump_json(), 1, stamp))
            for j, lesson in enumerate(lessons):
                notes = [dict(id=f'n{n}', body=f'课堂笔记 {i}/{j}/{n}', updated_at=stamp, page=n+1, seconds=n*90)
                         for n in range(5)]
                db.execute('INSERT INTO lesson_records VALUES(?,?,?,?,?)',
                           (course.id, lesson.id, lesson.title, dumps(dict(revision=5, notes=notes)), stamp))
        for i in range(3000):
            age = (0, 6, 29, 179, 364)[i % 5]
            created = (datetime.now(timezone.utc) - timedelta(days=age)).isoformat()
            text = '只看平均分提高，能证明教学方法有效吗？' if i % 100 == 0 else '怎样理解这个观察？'
            evidence = [dict(id=f'e{j}', createdAt=created, source=dict(kind='personal', title=f'观察 {i}/{j}'),
                             nature='个人观察', relation='补充背景', note=f'个人证据 {i}/{j}', upstream='', removed=False)
                        for j in range(2)]
            data = inquiry_models.Fields(title=f'问题 {i} · {text}').model_dump()
            data.update(id=f'q{i}', source=None, revision=1, createdAt=created, updatedAt=created, evidence=evidence,
                        versions=[], checks=[])
            inquiry_store._save(db, data)


def benchmark():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root, archive = base / 'data', base / 'archive'
        app = create_app(root)
        populate(app.state.store, archive)
        with TestClient(app) as client:
            generation = app.state.store.generation()
            response = client.post('/api/daily/source', json=dict(generation=generation, source=str(archive), feedback=False))
            response.raise_for_status()

            def get(path, **params):
                start = perf_counter()
                result = client.get('/api/' + path, params=params)
                result.raise_for_status()
                data = result.json()
                print(f'{path} {params}: {1000*(perf_counter()-start):.0f} ms, {len(result.content)} bytes', flush=True)
                return data

            assert get('bootstrap')['generation'] == generation
            assert len(get('courses')['records']) == 1000
            assert len(get('daily')['items']) == 1
            with patch.object(daily_archive, 'article', wraps=daily_archive.article) as parse:
                assert len(get('inquiries/clues', scope='home')['items']) == 30
                assert parse.call_count == 1
                assert get('inquiries')['total'] == 3000
                assert parse.call_count == 1000
                assert len(get('inquiries/q0')['clues']) == 20
                assert get('inquiries', q='个人证据 2999/1')['total'] == 1
                assert get('inquiries', view='clues')['total'] == 30
                assert get('inquiries/search', q='课堂笔记 49/19/4')['total'] == 1
                assert get('inquiries/search', q='第0912组第14段')['total'] == 1
                assert get('inquiries/search', q='不得作为检索结果')['total'] == 0
                assert parse.call_count == 1000
            assert len(get('daily', history=True)['items']) == 1000
            assert len(get('daily', history=True)['items']) == 1000
            for age in (1, 7, 30, 180, 365):
                cut = datetime.now(daily_archive.BEIJING).date() - timedelta(days=age-1)
                assert get('inquiries', fromDay=cut.isoformat(), limit=5)['total'] == 600 * (1, 7, 30, 180, 365).index(age) + 600
            assert get('inquiries', offset=2980, limit=20)['total'] == 3000
            print('规模检查通过，50 门课程、1000 节、1000 篇文章、3000 个个人问题、6000 条证据、5000 条笔记、10000 道题。')


if __name__ == '__main__':
    benchmark()
