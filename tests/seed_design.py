"""在全新验收库准备认知档案、三种回想和图文课笔记。只通过应用接口写入。"""
import re
import sys
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from learndesk.app import create_app
from seed_reading import seed as seed_reading


def seed(root: Path):
    qa = Path(__file__).resolve().parents[1] / '.qa'
    root = root.absolute()
    parts = root.relative_to(qa).parts
    if (root.resolve() != root or len(parts) != 3 or parts[1] != 'desktop'
            or not re.fullmatch(r'studio-[a-z0-9-]+', parts[0]) or not re.fullmatch(r'r[0-9]+', parts[2])):
        raise ValueError('请在本项目 .qa/studio-批次/desktop 下指定新的 r数字 目录')
    seed_reading(root)
    with TestClient(create_app(root / 'data')) as client:
        def get(route):
            response = client.get('/api/' + route)
            response.raise_for_status()
            return response.json()

        generation = get('bootstrap')['generation']

        def post(route, **payload):
            response = client.post('/api/' + route, json=dict(generation=generation, **payload))
            response.raise_for_status()
            return response.json()

        def update(article, endpoint, **fields):
            stamp = {k: article[k] for k in ('version', 'channel', 'issue', 'revision')}
            article.update(post('daily/' + article['date'] + '/' + endpoint, **stamp, **fields))

        def write(action, row=None, **fields):
            if row:
                fields.update(id=row['id'], revision=row['revision'])
            return post('inquiries', action=action, requestId=str(uuid4()), **fields)

        def learn(number, route, **fields):
            lesson_id = f'evidence-{number:02}'
            lesson = get('lessons/open-evidence/' + lesson_id)
            if route == 'lesson-practice':
                fields['question_id'] = next(iter(lesson['questions']))
            return post(route, course_id='open-evidence', lesson_id=lesson_id, active=False,
                        revision=lesson['record']['revision'], course_revision=lesson['course_revision'], **fields)

        doc = get('daily/2026-01-05?issue=024')
        quote = '参加两次考试的可能并不是同一批学生'
        update(doc, 'reading', read=True, percent=100, offset=0, unfolded=True, note='先查同一批学生的两次成绩。',
               clips=[dict(id='selected', quote=quote, thought='先看两张花名册。', section='容易忽略的条件',
                           block=9, contentVersion=doc['contentVersion'], version=doc['version'])])
        update(doc, 'answer', number=1, action='submit', answer='A')
        update(doc, 'answer', number=2, action='hint')
        update(doc, 'answer', number=2, action='submit', answer='75')
        update(doc, 'answer', number=3, action='submit', answer='B')
        for other in ('2026-01-03?issue=021', '2026-01-04?issue=022'):
            update(get('daily/' + other), 'reading', read=True, percent=100, offset=0, unfolded=True, note='')
        source = {k: doc[k] for k in ('date', 'issue', 'version', 'contentVersion', 'channel', 'title')}
        source.update(kind='daily', quote=quote)
        item = write('create', title='只看平均分提高，能证明新教学方法有效吗？',
                     initial='我觉得两次考试的平均分提高就说明方法有效。', source=source)
        item = write('addEvidence', item, source=source, relation='补充背景', nature='教学演示')
        write('explain', item, text='先核对参加两次考试的人。即使每个人的成绩不变，只要参与的人变了，平均分也会变。',
              reason='重算了三个人的平均分。', evidenceIds=[item['evidence'][0]['id']])
        learn(2, 'lesson-practice', action='submit', answer={'text': '不能。还可能是没电或显示屏坏了。'})
        for line in ('关键词适合初步筛选，不能单凭一个词判断紧急程度。', '第 5 条没有任何提示词，但我得马上改变路线。'):
            learn(3, 'lessons/notes', body=line)
        handout = get('lessons/open-evidence/evidence-03')['lesson']['resources'][0]
        assert handout['kind'] == 'article' and handout['file'].endswith('.md')
        assert get('daily?history=true')['items'][0]['evidence'][0].get('title')


if __name__ == '__main__':
    seed(Path(sys.argv[1]))
