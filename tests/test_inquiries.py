"""个人问题端到端接口回归。只使用隔离的合成学习库和归档，不需要网络与模型。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from learndesk.app import create_app
from learndesk import daily_archive as archive, inquiry_store as records


DAY = '2026-01-03'
QUESTION = '为什么只看平均分提高，不能直接证明一种新教学方法有效？'
GUESS = '平均分提高应该说明大家学得更好了。'
LESSON = dict(kind='lesson', courseId='course-a', lessonId='l1', title='如何解释成绩变化',
              videoId='v1', handoutId='h1', seconds=756.5, page=18)
QUOTE = '如果样本构成发生变化，就需要检查参加两次考试的学生是否为同一批人。'
SAMPLE = f'## 一、先提出问题\n\n平均分发生了变化。\n\n## 二、观察两组学生\n\n先看分组人数。\n\n## 三、比较之前\n\n{QUOTE}\n\n还要检查两组基础。'
CONTROL = '## 实验的条件\n\n对照实验要考虑其他影响因素，不能把所有改变都归因于教学方法。'
MATH = '## 怎样计算平均数\n\n把每个数字相加，再除以数字的个数，就可以求得这一组数的平均值。'


class InquiryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root, self.source = base / 'study', base / 'reading'
        self.app = create_app(self.root)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.generation = self.get('/api/bootstrap')['generation']
        self.prefix = '/api/inquiries'

    def get(self, route, **params):
        r = self.client.get(route, params=params)
        self.assertEqual(r.status_code, 200, r.text[:250])
        return r.json()

    def post(self, route, code=200, **params):
        r = self.client.post(route, json=params)
        self.assertEqual(r.status_code, code, r.text[:250])
        return r.json()

    def write(self, action, row=None, code=200, **params):
        data = dict(generation=self.generation, requestId=str(uuid4()), action=action)
        if row:
            data.update(id=row['id'], revision=row['revision'])
        return self.post(self.prefix, code, **{**data, **params})

    def article(self, issue, body, root=None):
        root = root or self.source
        (root / '文章').mkdir(parents=True, exist_ok=True)
        name = f'{DAY}-{issue}.md'
        file = root / '文章' / name
        title = f'对照阅读第{issue}篇'
        index = root / archive.INDEX
        if not index.exists():
            index.write_text('---\nkind: index\n---\n# 每日认知拓展\n\n', encoding='utf-8')
        if not file.exists():
            with index.open('a', encoding='utf-8') as handle:
                handle.write(f'| {DAY} | {issue} | [{title}](文章/{name}) | 统计学 × 教育 | 12 分钟 |\n')
        file.write_text(f'---\nkind: article\nstatus: archived\ntitle: {title}\ndate: {DAY}\nissue: "{issue}"\n---\n'
                        f'# {title}\n\n{body}\n\n## 三道检验题\n\n问题不是正文。\n\n**我的作答** 私人答案',
                        encoding='utf-8')
        return file

    def connect(self, root=None):
        self.post('/api/daily/source', generation=self.generation, source=str(root or self.source), feedback=False)

    def item(self, row):
        return self.get(self.prefix + '/' + row['id'])

    def clues(self, scope='home', **params):
        return self.get(self.prefix + '/clues', scope=scope, **params)['items']

    def react(self, clue, state):
        self.post(self.prefix+'/clues', generation=self.generation, inquiryId=clue['inquiryId'], id=clue['id'], state=state)

    def preview(self, source):
        return self.post(self.prefix+'/preview', generation=self.generation, source=source)

    def test_encounter_respects_age_pause_settings_and_same_day_identity(self):
        route = self.prefix + '/encounter'
        source = dict(kind='note', title='课堂笔记', noteId='local', quote='只在打开出处时查看的文字')
        item = self.write('create', title=QUESTION, initial=GUESS, source=source)
        self.assertIsNone(self.get(route)['item'])
        with self.app.state.store.transaction() as db:
            stamp = '2025-12-03T02:00:00+00:00'
            db.execute("UPDATE inquiries SET updated_at=?,data=json_set(data,'$.updatedAt',?,'$.createdAt',?)",
                       (stamp, stamp, stamp))
        match = self.get(route, courseId='course-a')['item']
        self.assertEqual((match['id'], match['kind']), (item['id'], 'inquiry'))
        self.assertNotIn(GUESS, str(match))
        self.assertTrue(match['hasSource'])
        self.assertNotIn(source['quote'], str(match))
        self.assertNotIn('source', match)
        self.assertIsNone(self.get(route, shown='no-longer-available')['item'])
        self.assertEqual(self.get(route, shown=item['id'])['item'], match)
        self.post(self.prefix+'/preferences', generation=self.generation, revision=0, encounters=False)
        with patch('learndesk.inquiry_library.reading_encounters', side_effect=AssertionError):
            self.assertIsNone(self.get(route)['item'])
        self.post(self.prefix+'/preferences', generation=self.generation, revision=1, enabled=False, encounters=True)
        with patch('learndesk.inquiry_library.reading_encounters', side_effect=AssertionError):
            self.assertIsNone(self.get(route)['item'])
        self.post(self.prefix+'/preferences', generation=self.generation, revision=2, enabled=True, encounters=True)
        with self.app.state.store.transaction() as db:
            db.execute("""UPDATE inquiries SET data=json_set(data,'$.paused',json('true'))""")
        self.assertIsNone(self.get(route)['item'])

    def test_encounter_checks_reading_source_version_without_exposing_answers(self):
        from test_daily import create_example, example_pack, DAY as day
        file = create_example(self.source)
        self.connect()
        route, path = self.prefix + '/encounter', '/api/daily/' + day
        doc = self.get(path)
        archive.write_json(archive.lesson_path(self.root / 'daily', doc), example_pack(doc))
        doc = self.get(path)
        fields = {k: doc[k] for k in ('issue', 'generation', 'version', 'channel', 'revision')}
        self.post(path+'/answer', **fields, action='hint', number=1)
        self.assertIsNone(self.get(route)['item'])

        def older():
            with self.app.state.store.transaction() as db:
                db.execute("""UPDATE daily_readings SET data=json_set(data,'$.updatedAt','2025-12-03T02:00:00+00:00')""")

        older()
        hint = self.get(route)['item']
        self.assertEqual((hint['kind'], hint['source']['question']), ('hint', 1))
        self.assertNotIn('一级提示', str(hint))
        self.assertNotIn('这一题的解析', str(hint))
        self.assertIn('几个间隔', self.preview(hint['source'])['paragraph'])
        file.write_text(file.read_text(encoding='utf-8').replace('几个间隔', '几段距离'), encoding='utf-8')
        self.assertIsNone(self.get(route, shown=hint['id'])['item'])
        doc = self.get(path)
        fields = {k: doc[k] for k in fields}
        clip = dict(id='kept', block=1, section='', quote='从一楼走到三楼。', thought='只在原处查阅的私有想法',
                    version=doc['version'], contentVersion=doc['contentVersion'])
        self.post(path+'/reading', **fields, clips=[clip], read=False, note='', offset=0, unfolded=True)
        older()
        revision = self.get(path)['revision']
        encounter = self.get(route)['item']
        self.assertEqual((encounter['kind'], encounter['source']['clipId']), ('clip', 'kept'))
        self.assertNotIn(clip['thought'], str(encounter))
        self.assertTrue(self.preview(encounter['source'])['available'])
        self.assertEqual(self.get(path)['revision'], revision)
        other = self.root.parent / 'other'
        self.article('001', SAMPLE, root=other)
        self.connect(other)
        self.assertIsNone(self.get(route)['item'])

    def test_search_excerpt_prefers_full_explanation_to_shared_number(self):
        row = self.write('create', title='为什么只看平均分不够？（样例 2）')
        reason = '样本条件和教材变化需要分别核实。（样例 2）'
        self.write('explain', row, text='两组的原始基础不同。', reason=reason)
        for term in (reason, '2 样本条件', '平均分 样本条件和教材变化'):
            result = self.get(self.prefix, q=term)
            self.assertEqual(result['total'], 1)
            self.assertEqual(result['items'][0]['snippet'], reason)
        self.assertEqual(self.get(self.prefix, q='平均分 不存在的限定词')['total'], 0)

    def test_exact_source_filters_and_prompt_preview(self):
        from test_daily import create_example, DAY as day
        file = create_example(self.source)
        self.connect()
        doc = self.get('/api/daily/'+day)
        source = {key: doc[key] for key in ('date', 'channel', 'title', 'version', 'issue', 'contentVersion')}
        source.update(kind='daily', question=1)
        preview = self.preview(source)
        self.assertTrue(preview['available'])
        self.assertIn('从一楼到三楼有几个间隔', preview['paragraph'])
        self.assertIn('A. 两个', preview['paragraph'])
        self.assertNotIn('answer', preview)
        row = self.write('create', source=source, title=QUESTION)
        filters = dict(channel=source['channel'], sourceDate=day, issue='001')
        self.assertEqual(self.get(self.prefix, **filters)['total'], 1)
        for wrong in (dict(channel='e'*64), dict(sourceDate=DAY), dict(issue='002')):
            self.assertEqual(self.get(self.prefix, **{**filters, **wrong})['total'], 0)
        book = dict(kind='book', title='教材', bookId='book-1', page=31)
        row = self.write('addEvidence', row, source=book)
        self.assertEqual(self.get(self.prefix, bookId='book-1')['items'][0]['relatedSources'], [book])
        self.assertEqual(self.get(self.prefix, bookId='book-1', **filters)['total'], 0)
        self.write('removeEvidence', row, evidenceId=row['evidence'][0]['id'])
        self.assertEqual(self.get(self.prefix, bookId='book-1')['total'], 0)
        file.write_text(file.read_text(encoding='utf-8').replace('几个间隔', '几段距离'), encoding='utf-8')
        self.assertFalse(self.preview(source)['available'])

    def test_foreign_daily_feedback_does_not_follow_restore_or_replay(self):
        from test_daily import create_example, example_pack, DAY as day
        create_example(self.source)
        path = '/api/daily/'+day
        def bind(client, root):
            generation = client.get('/api/bootstrap').json()['generation']
            client.post('/api/daily/source', json=dict(generation=generation, source=str(self.source), feedback=True)).raise_for_status()
            doc = client.get(path).json()
            archive.write_json(archive.lesson_path(root / 'daily', doc), example_pack(doc))
        def hint(client, number):
            doc = client.get(path).json()
            payload = {k: doc[k] for k in ('issue', 'generation', 'version', 'channel', 'revision')}
            result = client.post(path+'/answer', json=dict(**payload, action='hint', number=number))
            result.raise_for_status()
            return result.json()
        bind(self.client, self.root)
        other = self.root.parent / 'other'
        with TestClient(create_app(other)) as client:
            bind(client, other)
            self.assertTrue(hint(client, 1)['feedback'])
            backup = client.post('/api/backups', json={}).json()
        preview = self.post('/api/restore/preview', path=backup['path'])
        restore = dict(path=backup['path'], fingerprint=preview['fingerprint'])
        for _ in range(2):
            self.post('/api/restore/commit', generation=self.generation, **restore)
            self.generation = self.get('/api/bootstrap')['generation']
            self.assertFalse(self.get('/api/daily')['feedback'])
            self.assertFalse(self.get(path)['feedback'])
        self.assertEqual(hint(self.client, 2)['delivery'], 'local')
        events = self.root / 'daily' / 'feedback' / self.get(path)['channel'] / 'events'
        self.assertFalse(events.exists())
        self.post('/api/daily/source', generation=self.generation, source=str(self.source), feedback=True)
        self.assertTrue(hint(self.client, 3)['feedback'])
        self.assertEqual([archive.read_json(p)['number'] for p in events.glob('*.json')], [3])

    def test_recall_summary_preserves_pending_rating_and_excludes_unanswered(self):
        with self.app.state.store.transaction() as db:
            db.execute("INSERT INTO banks(id,title,created_at) VALUES('b','隔离','2026')")
            db.execute("INSERT INTO review_rounds VALUES('r','b','2026',?)", (json.dumps(dict(status='active')),))
            for n, (archived, last, mastery) in enumerate([(False, 'a', 'learning'), (False, None, 'learning'),
                                                          (True, 'b', 'unknown'), (False, 'c', 'mastered')]):
                db.execute("INSERT INTO questions VALUES(?,'b',?,?)", (str(n), json.dumps(dict(archived=archived)), n))
                db.execute('INSERT INTO progress VALUES(?,?)', (str(n), json.dumps(dict(last_id=last, mastery=mastery))))
                db.execute("INSERT INTO review_items VALUES('r',?,?,?)",
                           (str(n), n, json.dumps(dict(finished_at='2026' if n else None, attempt_id='a'))))
        self.assertEqual(self.get(self.prefix+'/recall')['banks'],
                         [dict(bankId='b', weak=1, roundId='r', roundTotal=4, roundRemaining=1)])

    def test_full_inquiry_path_and_no_side_effects(self):
        q = self.write('create', title=QUESTION, initial=GUESS, source=LESSON)
        self.assertEqual(q['source'], LESSON)
        self.assertEqual(self.clues(), [])
        self.article('001', MATH)
        self.connect()
        self.assertEqual(self.clues(), [])
        sample = self.article('002', SAMPLE)
        original = sample.read_bytes()
        clue, = self.clues()
        s = clue['source']
        self.assertEqual((s['section'], s['issue'], s['quote']), ('三、比较之前', '002', QUOTE))
        self.assertEqual(self.clues('daily', date=DAY, issue='002', channel=s['channel'])[0]['id'], clue['id'])
        self.assertEqual(self.item(q)['evidence'], [])
        before = self.get('/api/daily/'+DAY, issue='002')
        preview = self.preview(s)
        self.assertEqual((preview['before'], preview['after']), ('先看分组人数。', '还要检查两组基础。'))
        self.assertNotIn('私人答案', preview['body'])
        self.assertNotIn('三道检验题', preview['body'])
        self.react(clue, 'seen')
        self.assertEqual(self.clues(), [])
        q = self.write('addEvidence', q, source=s, relation='说明前提', note='检查参加两次考试的是不是同一批人。')
        self.assertEqual(q['evidenceCount'], 1)
        self.assertEqual(self.item(q)['clues'], [])
        self.assertEqual(self.get('/api/daily/'+DAY, issue='002'), before)
        self.assertEqual(self.write('addEvidence', q, source=s)['revision'], q['revision'])
        first = q['evidence'][0]['id']
        q = self.write('explain', q, text='还要考虑样本构成。', reason='参试者可能不同。', evidenceIds=[first])
        self.article('003', CONTROL)
        other, = self.clues()
        self.assertEqual(other['source']['issue'], '003')
        q = self.write('addEvidence', q, source=other['source'], relation='给出其他解释')
        q = self.write('explain', q, text='需要对照组，并排除其他因素。', evidenceIds=[e['id'] for e in q['evidence']])
        q = self.write('recall', q, text='仅凭均分不能证明因果关系。')
        self.assertEqual((q['initial'], len(q['versions']), q['current']), (GUESS, 3, '需要对照组，并排除其他因素。'))
        self.write('edit', q, 400, status='verified')
        self.write('check', q, 400, verified=True, text='缺少依据')
        q = self.write('check', q, text='分组后均分下降', basis='重算两组对照表', verified=True, evidenceIds=[first])
        self.assertEqual(q['status'], 'verified')
        q = self.write('edit', q, status='exploring', paused=True, pinned=True)
        self.assertEqual(self.get(self.prefix, view='paused')['items'][0]['id'], q['id'])
        day = datetime.now(archive.BEIJING).date().isoformat()
        week = self.get(self.prefix+'/weekly', fromDay=day, toDay=day)['items']
        self.assertEqual([row['id'] for row in week], [q['id']])
        self.assertEqual(week[0]['versions'][0]['evidenceIds'], [first])
        self.assertEqual(self.get(self.prefix, q='排除其他因素')['total'], 1)
        self.assertEqual(self.get(self.prefix, q='重算两组')['total'], 1)
        self.assertEqual(sample.read_bytes(), original)
        self.assertFalse((self.root/'daily'/'feedback').exists())
        with self.app.state.store.read() as db:
            for table in ('attempts', 'progress', 'daily_readings', 'lesson_records', 'lesson_attempts', 'exam_rounds'):
                self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)

    def test_revision_relocation_ambiguity_and_offline_record(self):
        file = self.article('001', SAMPLE)
        self.connect()
        q = self.write('create', title=QUESTION)
        s = self.item(q)['clues'][0]['source']
        q = self.write('addEvidence', q, source=s)
        self.article('001', '## 已移动的一节\n\n前文。\n\n' + QUOTE)
        result = self.preview(s)
        self.assertTrue(result['changed'] and result['available'])
        self.assertEqual(result['source']['section'], '已移动的一节')
        self.write('addEvidence', q, 409, source=s)
        self.article('001', f'## 标题\n\n{QUOTE}\n\n{QUOTE}')
        result = self.preview(s)
        self.assertFalse(result['available'])
        self.assertTrue(result['body'])
        self.article('001', SAMPLE.replace(QUOTE, '经过修订，原来的研究记录无法复核，请对照原论文。'))
        self.assertEqual(self.item(q)['clues'][0]['kind'], '原文有修订')
        self.assertEqual(self.preview(s)['paragraph'], QUOTE)
        other = self.source.parent / 'other'
        self.article('001', SAMPLE, other)
        self.connect(other)
        self.assertFalse(self.preview(s)['available'])
        self.assertEqual(self.get('/api/daily', history=True)['items'][0]['inquiryCount'], 0)
        self.write('addEvidence', q, 409, source=s)
        self.connect()
        file.rename(file.with_suffix('.offline'))
        self.assertFalse(self.preview(s)['available'])
        self.assertEqual(self.item(q)['evidence'][0]['source']['quote'], QUOTE)
        self.assertEqual(self.item(q)['clues'], [])
        self.assertEqual(self.write('edit', q, draft='离线继续写')['draft'], '离线继续写')

    def test_reactions_preferences_and_incremental_scan(self):
        self.article('001', SAMPLE)
        self.connect()
        q = self.write('create', title=QUESTION)
        other = self.write('create', title='比较平均分提高之前，要核对哪些样本构成变化？')
        with patch.object(archive, 'article', wraps=archive.article) as parsed:
            self.assertEqual(len(self.clues()), 2)
            self.assertEqual(len(self.clues()), 2)
            self.assertEqual(parsed.call_count, 1)
            self.article('002', MATH)
            self.assertEqual(self.clues(), [])
            self.assertEqual(parsed.call_count, 2)
        clue = self.item(q)['clues'][0]
        self.react(clue, 'later')
        self.assertEqual(self.item(q)['clues'], [])
        self.assertEqual(self.clues('manual', id=q['id'])[0]['state'], 'later')
        self.react(clue, 'dismissed')
        self.article('001', SAMPLE.replace(QUOTE, '**'+QUOTE+'**   '))
        self.assertEqual(self.item(q)['clues'], [])
        self.assertEqual(len(self.item(other)['clues']), 1)
        prefs = self.post(self.prefix+'/preferences', generation=self.generation, revision=0, enabled=False)
        self.assertEqual(self.item(other)['clues'], [])
        self.assertEqual(self.get(self.prefix, view='clues')['total'], 0)
        self.assertEqual(len(self.clues('manual', id=other['id'])), 1)
        self.post(self.prefix+'/preferences', 409, generation=self.generation, revision=0, enabled=True)
        self.assertEqual(self.get(self.prefix)['preferences'], prefs)

    def test_clues_skip_handled_passages_before_ranking(self):
        body = SAMPLE + '\n\n' + CONTROL
        self.article('001', body)
        self.connect()
        row = self.write('create', title=QUESTION)
        first, = self.clues()
        second_quote = CONTROL.split('\n\n')[1] if first['source']['quote'] == QUOTE else QUOTE
        self.react(first, 'dismissed')
        second, = self.clues()
        self.assertEqual(second['source']['quote'], second_quote)
        self.assertEqual(self.clues(), [second])
        self.assertEqual(self.item(row)['clues'], [second])
        self.assertEqual(self.clues('manual', id=row['id']), [second])
        self.react(first, 'new')
        self.react(first, 'later')
        self.assertEqual(self.clues(), [second])
        self.assertEqual({c['state'] for c in self.clues('manual', id=row['id'])}, {'new', 'later'})
        self.react(first, 'new')
        row = self.write('addEvidence', row, source=first['source'])
        remaining, = self.clues('manual', id=row['id'])
        self.assertEqual(remaining['source']['quote'], second_quote)
        self.assertEqual(self.get(self.prefix, view='clues')['items'][0]['clueCount'], 1)
        self.react(remaining, 'seen')
        self.assertEqual(self.clues(), [])
        self.assertEqual(self.get(self.prefix, view='clues')['total'], 0)
        self.react(remaining, 'muted')
        self.assertEqual(self.clues('manual', id=row['id']), [])

    def test_later_expiry_respects_a_renewal_and_late_seen_writes(self):
        self.article('001', SAMPLE)
        self.connect()
        row = self.write('create', title=QUESTION)
        clue, = self.clues()
        expired = (datetime.now(archive.BEIJING) - timedelta(days=7, seconds=1)).isoformat()
        with patch('learndesk.inquiry.now', return_value=expired):
            self.react(clue, 'later')
        self.assertEqual(self.clues(), [clue])
        self.react(clue, 'later')
        self.react(clue, 'seen')
        self.assertEqual(self.clues(), [])
        self.assertEqual(self.clues('manual', id=row['id'])[0]['state'], 'later')
        with self.app.state.store.transaction() as db:
            db.execute('UPDATE inquiry_reactions SET updated_at=?', (expired,))
        self.assertEqual(self.clues(), [clue])
        self.react(clue, 'seen')
        self.assertEqual(self.item(row)['clues'][0]['state'], 'seen')
        self.react(clue, 'dismissed')
        self.react(clue, 'seen')
        self.react(clue, 'later')
        self.assertEqual(self.item(row)['clues'], [])
        self.assertEqual(self.clues('manual', id=row['id']), [])
        self.react(clue, 'new')
        with patch('learndesk.inquiry.now', return_value=expired):
            self.react(clue, 'later')
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda state: self.react(clue, state), ('later', 'seen')))
        self.assertEqual(self.clues('manual', id=row['id'])[0]['state'], 'later')

    def test_history_preference_covers_counts_and_filter_but_not_manual_or_home(self):
        self.article('001', SAMPLE)
        self.connect()
        row = self.write('create', title=QUESTION)
        self.post(self.prefix+'/preferences', generation=self.generation, revision=0, history=False)
        self.assertEqual(self.item(row)['clues'], [])
        self.assertEqual(self.get(self.prefix)['items'][0]['clueCount'], 0)
        self.assertEqual(self.get(self.prefix, view='clues')['total'], 0)
        self.assertEqual(len(self.clues('manual', id=row['id'])), 1)
        self.assertEqual(len(self.clues()), 1)

    def test_preview_locates_unique_cross_paragraph_quotes_without_guessing(self):
        body = '## 观察\n\n开头。\n\n第一段的**原话**。\n\n第二段的解释。\n\n结尾。'
        self.article('001', body)
        self.connect()
        doc = self.get('/api/daily/'+DAY)
        source = {k: doc[k] for k in ('channel', 'date', 'issue', 'title', 'version', 'contentVersion')}
        source.update(kind='daily', section='观察', quote='原话。\n\n第二段', block=5)
        result = self.preview(source)
        self.assertTrue(result['available'])
        self.assertEqual((result['before'], result['after']), ('开头。', '结尾。'))
        self.assertEqual(result['paragraph'], '第一段的原话。\n\n第二段的解释。')
        self.assertTrue(self.preview(dict(source, quote='原话。\u200b第二段'))['available'])
        row = self.write('create', title='原句是否还在？')
        row = self.write('addEvidence', row, source=source)
        self.article('001', body + '\n\n## 对照\n\n额外补充说明。')
        self.assertEqual(self.item(row)['clues'], [])
        self.assertTrue(self.preview(dict(source, quote='结尾。\n对照\n额外补充'))['available'])
        self.assertFalse(self.preview(dict(source, quote='结尾。额外补充'))['available'])
        self.article('001', body + '\n\n## 对照\n\n原话。第二段')
        self.assertTrue(self.preview(source)['available'])
        self.assertFalse(self.preview(dict(source, section=''))['available'])
        self.article('001', '## 观察\n\n原话。第二段。原话。第二段。')
        result = self.preview(source)
        self.assertFalse(result['available'])
        self.assertIn('唯一', result['notice'])
        self.assertEqual(result['paragraph'], source['quote'])
        missing = self.preview(dict(source, quote='不存在的原文'))
        self.assertFalse(missing['available'])
        self.assertNotEqual(result['notice'], missing['notice'])
        self.article('001', '## 观察\n\n人人人人')
        self.assertFalse(self.preview(dict(source, quote='人人人'))['available'])

    def test_saved_clip_versions_do_not_follow_current_text_or_search(self):
        self.article('001', SAMPLE)
        self.connect()
        path = '/api/daily/'+DAY
        doc = self.get(path)
        old = dict(id='old', block=4, section='三、比较之前', quote=QUOTE, thought='旧摘录')
        clip = dict(old, id='new', version=doc['version'], contentVersion=doc['contentVersion'], thought='今摘录')
        fields = {key: doc[key] for key in ('issue', 'version', 'generation', 'revision', 'channel')}
        self.post(path+'/reading', **fields, clips=[old, clip], read=False, note='', offset=0, unfolded=True)
        self.article('001', SAMPLE.replace(QUOTE, '换了一条不一样的观察。'))
        current = self.get(path)
        self.assertNotEqual(current['contentVersion'], doc['contentVersion'])
        for snapshot in (old, clip):
            found, = self.get(self.prefix+'/search', q=snapshot['thought'])['items']
            self.assertEqual(found['quote'], QUOTE)
            self.assertEqual(found.get('contentVersion', ''), snapshot.get('contentVersion', ''))
            self.assertEqual(found.get('version', ''), snapshot.get('version', ''))
            match = self.get('/api/daily', q=snapshot['thought'])['items'][0]['match']
            self.assertEqual(match['quote'], QUOTE)
            self.assertEqual(match.get('contentVersion', ''), snapshot.get('contentVersion', ''))
            self.assertFalse(self.preview(found)['available'])
            row = self.write('create', source=found)
            self.assertEqual(row['source']['quote'], QUOTE)
            self.assertEqual(row['source'].get('contentVersion', ''), snapshot.get('contentVersion', ''))
            self.write('create', code=409, source=dict(found, quote='另一条摘录'))
            corrected = self.write('addEvidence', row, source=dict(found, version=current['version'],
                                                                    contentVersion=current['contentVersion']))
            self.assertEqual(corrected['evidence'][0]['source'], row['source'])
        self.article('001', '## 新章节\n\n' + QUOTE)
        moved = self.preview(found)
        self.assertTrue(moved['changed'] and moved['available'])
        self.assertEqual(moved['source']['section'], '新章节')
        self.assertEqual(moved['source']['contentVersion'], clip['contentVersion'])
        self.assertEqual(moved['source']['clipId'], clip['id'])

    def test_lost_ack_draft_clear_and_two_window_conflict(self):
        key = str(uuid4())
        q = self.write('create', source=LESSON, requestId=key)
        self.assertIn('这里还没弄懂', q['title'])
        self.assertEqual(self.write('create', source=LESSON, requestId=key), q)
        self.write('create', code=409, title='不同内容', requestId=key)
        current = self.write('edit', q, title=QUESTION, draft='第一行', draftReason='不确定', draftUncertain='样本数量')
        self.write('edit', q, 409, draft='另一窗口')
        current = self.write('edit', current, draft='', draftReason='', draftUncertain='')
        self.assertEqual((current['draft'], current['draftUncertain']), ('', ''))
        params = dict(text='待复查的解释', requestId=str(uuid4()))
        one = self.write('explain', current, **params)
        retry = self.write('explain', current, **params)
        self.assertEqual((retry, len(retry['versions'])), (one, 1))
        self.write('edit', one, 400, generation='different', draft='其他库')
        self.assertEqual(self.get(self.prefix)['total'], 1)
        self.assertEqual(self.item(q)['draft'], '')

    def test_shared_evidence_unlink_merge_and_reopen(self):
        self.article('001', SAMPLE)
        self.connect()
        parent = self.write('create', title=QUESTION)
        child = self.write('create', title='比较的基础相同吗？', parentId=parent['id'])
        self.assertEqual(child['related'][0]['relation'], 'parent')
        self.write('link', child, 400, otherId=parent['id'], relation='child')
        s = self.item(parent)['clues'][0]['source']
        parent = self.write('addEvidence', parent, source=s)
        child = self.write('addEvidence', child, source=s)
        self.assertEqual(self.get('/api/daily', history=True)['items'][0]['inquiryCount'], 2)
        eid = parent['evidence'][0]['id']
        parent = self.write('removeEvidence', parent, evidenceId=eid)
        self.assertEqual(self.item(child)['evidenceCount'], 1)
        self.assertEqual(self.get('/api/daily', history=True)['items'][0]['inquiryCount'], 1)
        parent = self.write('restoreEvidence', parent, evidenceId=eid)
        parent = self.write('unlink', parent, otherId=child['id'])
        self.assertEqual(self.item(child)['related'], [])
        parent = self.write('merge', parent, otherId=child['id'], otherRevision=child['revision'])
        self.assertEqual(self.get(self.prefix)['total'], 1)
        merged = self.item(child)
        self.assertTrue(merged['archived'])
        self.write('edit', merged, 409, title='不应覆盖')
        self.write('unmerge', parent, otherId=child['id'], otherRevision=merged['revision'])
        self.assertEqual(self.item(child)['evidence'], child['evidence'])
        self.assertFalse(self.item(child)['archived'])

    def test_backup_restore_and_exam_boundaries(self):
        q = self.write('create', title=QUESTION)
        q = self.write('addEvidence', q, source=LESSON, note='只保存在本机')
        q = self.write('explain', q, text='个人解释', evidenceIds=[q['evidence'][0]['id']])
        prefs = self.post(self.prefix+'/preferences', generation=self.generation, revision=0, home=False)
        reminder = dict(generation=self.generation, revision=0, requestId=str(uuid4()), source=LESSON, next='先看第十八页。')
        first = self.post(self.prefix+'/reminders', **reminder)
        self.assertEqual(first, self.post(self.prefix+'/reminders', **reminder))
        backup = self.post('/api/backups')
        preview = self.post('/api/restore/preview', path=backup['path'])
        newer = self.write('create', title='快照之后的问题')
        self.post('/api/restore/commit', generation=self.generation, path=backup['path'], fingerprint=preview['fingerprint'])
        self.write('edit', q, 400, title='旧代次不应写入')
        self.generation = self.get('/api/bootstrap')['generation']
        self.assertEqual(self.item(q)['versions'], q['versions'])
        self.assertEqual(self.get(self.prefix)['preferences'], prefs)
        self.assertEqual(self.get(self.prefix+'/reminders')['items'], [first])
        self.assertEqual(self.client.get(self.prefix+'/'+newer['id']).status_code, 404)
        with self.app.state.store.transaction() as db:
            db.execute("INSERT INTO banks(id,title,created_at) VALUES('test','模拟','2026-01-01')")
            db.execute("INSERT INTO exam_rounds VALUES('a','test','2026-01-01',?)",
                       (json.dumps(dict(status='active', deadline='2099-01-01T00:00:00+00:00')),))
        for route in ('', '/reminders', '/recall', '/clues?scope=home', '/search?q=资料', '/'+q['id']):
            self.assertEqual(self.client.get(self.prefix+route).status_code, 409)
        self.write('create', code=409, title='不应保存')
        self.post(self.prefix+'/preview', 409, generation=self.generation, source=LESSON)

    def test_reminder_keeps_its_exact_source_offline_or_after_edit(self):
        file = self.article('001', SAMPLE)
        self.connect()
        source, = self.get(self.prefix+'/search', q='两次考试')['items']
        route = self.prefix+'/reminders'
        def save(origin, revision, done, code=200):
            return self.post(route, code, source=origin, generation=self.generation, revision=revision,
                             next='核对原文', nextDone=done, requestId=str(uuid4()))
        row = save(source, 0, False)
        file.rename(file.with_suffix('.offline'))
        done = save(row['source'], 1, True)
        self.assertTrue(done['nextDone'])
        save(row['source'], 1, False, 409)
        save(dict(row['source'], quote='不是原文'), 2, False, 409)
        file.write_text(file.with_suffix('.offline').read_text(encoding='utf-8').replace(QUOTE, '新版另有表述。'),
                        encoding='utf-8')
        reopened = save(row['source'], 2, False)
        self.assertEqual(reopened['source'], row['source'])
        self.assertFalse(reopened['nextDone'])

    def test_ordinary_backup_rejects_invalid_inquiry_without_blocking_restore(self):
        self.write('create', title='私有测试判断')
        backup = self.post('/api/backups')
        with self.app.state.store.transaction() as db:
            db.execute("UPDATE inquiries SET data=json_set(data,'$.status','verified')")
        failed = self.post('/api/backups', 400)
        self.assertNotIn('私有测试判断', str(failed))
        result = self.post('/api/restore/commit', path=backup['path'], generation=self.generation,
                           fingerprint=backup['sha256'])
        self.assertFalse(result['rollback']['preservation']['restorable'])
        self.assertEqual(self.get(self.prefix)['total'], 1)

    def test_legacy_and_damaged_snapshot(self):
        self.write('create', title='不可在报错中泄漏的私人文字')
        with self.app.state.store.read() as source, closing(sqlite3.connect(':memory:')) as db:
            source.backup(db)
            records.validate_backup(db)
            db.execute("UPDATE inquiries SET data=json_set(data,'$.status','verified')")
            with self.assertRaisesRegex(ValueError, '个人问题') as caught:
                records.validate_backup(db)
            self.assertNotIn('私人文字', str(caught.exception))
            for table in ('inquiry_reminders', 'inquiry_receipts', 'inquiry_reactions', 'inquiry_links', 'inquiries'):
                db.execute(f'DROP TABLE {table}')
            records.validate_backup(db)
            records.create_tables(db)
            records.validate_backup(db)

    def test_paragraph_search_and_query_filters(self):
        self.article('001', SAMPLE)
        self.connect()
        result = self.get('/api/daily', history=True, q='构成发生变化')['items'][0]['match']
        self.assertEqual((result['kind'], result['quote'], result['section']), ('body', QUOTE, '三、比较之前'))
        sources = self.get(self.prefix+'/search', q='考生名单')
        self.assertEqual(sources['total'], 0)
        source, = self.get(self.prefix+'/search', q='两次考试')['items']
        self.assertEqual(self.preview(source)['paragraph'], QUOTE)
        q = self.write('create', source=source)
        self.write('create', source=LESSON)
        self.assertEqual(self.get(self.prefix, issue='001', source='daily')['items'][0]['id'], q['id'])
        self.assertEqual(self.get(self.prefix, courseId='course-a')['total'], 1)
        self.assertEqual(len(self.get(self.prefix, limit=1, offset=1)['items']), 1)
        self.assertEqual(self.get(self.prefix+'/search', q='私人答案')['total'], 0)

    def test_favorite_without_opening_or_moving_reading(self):
        self.article('001', SAMPLE)
        self.connect()
        original = self.get('/api/daily')
        item = original['items'][0]
        self.assertFalse(item['opened'])
        payload = dict(generation=self.generation, issue=item['issue'], version=item['version'], revision=0,
                       channel=item['channel'], favorite=True)
        path = '/api/daily/'+DAY
        first = self.post(path+'/favorite', **payload)
        self.assertEqual(self.post(path+'/favorite', **payload), first)
        shelf = self.get('/api/daily')
        item = shelf['items'][0]
        self.assertTrue(item['favorite'])
        self.assertFalse(item['opened'] or item['read'] or item['updatedAt'] or shelf.get('resume'))
        self.assertEqual(original['generation'], self.generation)
        self.assertEqual(item['contentVersion'], self.get(path, issue='001')['contentVersion'])
        self.post(path+'/reading', **dict(payload, revision=first['revision'], note='第一条笔记', offset=412,
                                         unfolded=True, read=False, guess=None))
        self.post(path+'/favorite', 409, **dict(payload, favorite=False))
        before = self.get('/api/daily')['resume']
        self.post(path+'/favorite', **dict(payload, revision=before['revision'], favorite=False))
        after = self.get('/api/daily')['resume']
        self.assertEqual(before['updatedAt'], after['updatedAt'])
        self.assertFalse(after['favorite'])
        self.assertTrue(after['opened'])
        self.assertEqual(self.get(path, issue='001')['offset'], 412)
        self.assertEqual(self.get(self.prefix+'/search', q='第一条笔记')['items'][0]['mark'], '随手记')

    def test_compare_note_created_once_with_transaction(self):
        q = self.write('create', title=QUESTION)
        payload = dict(title='比较两个样本', text='样本的构成不同，必须分组比较。', requestId=str(uuid4()))
        saved = self.write('saveNote', q, **payload)
        self.assertEqual(self.write('saveNote', q, **payload), saved)
        evidence, = saved['evidence']
        self.assertEqual(evidence['nature'], '个人观察')
        self.assertEqual(evidence['source']['quote'], payload['text'])
        self.write('saveNote', q, 409, title='不应写入', text='新正文')
        with patch.object(records, '_save', side_effect=ValueError('模拟失败')):
            self.write('saveNote', saved, 400, title='应回滚', text='不能留下一条独立笔记')
        with self.app.state.store.read() as db:
            rows = list(db.execute('SELECT material_id,body FROM material_notes'))
            self.assertEqual([tuple(r) for r in rows], [(evidence['source']['materialId'], payload['text'])])
            self.assertEqual(db.execute("SELECT count(*) FROM materials WHERE kind='note'").fetchone()[0], 1)
        self.assertEqual(self.get(self.prefix+'/search', q='必须分组')['total'], 1)

    def test_course_library_video_keeps_its_anchor_for_current_and_legacy_courses(self):
        samples = Path(__file__).resolve().parents[1] / 'examples/evidence/materials'
        video = self.post('/api/materials', generation=self.generation, kind='video', title='演示资料',
                          path=str(samples / 'evidence.webm'))
        pdf = self.post('/api/materials', generation=self.generation, kind='document', title='参考资料',
                        path=str(samples / 'handout.pdf'))
        subject = self.post('/api/subjects', generation=self.generation, title='观察')
        resources = [dict(kind='video', ref=video['id'], title='课堂录像', id='v1'),
                     dict(kind='pdf', ref=pdf['id'], title='课堂讲义', id='h1')]
        course = dict(id='course-a', title='比较实验', subject='观察', units=[dict(id='u', title='实验', lessons=[
            dict(id='l1', title=LESSON['title'], resources=resources)])])
        self.post('/api/courses', generation=self.generation, subject_id=subject['id'], course=course, expected_revision=0)
        for legacy in (False, True):
            if legacy:
                for resource in resources:
                    resource['kind'] = 'material'
                with self.app.state.store.transaction() as db:
                    db.execute("UPDATE courses SET body=? WHERE id='course-a'", (json.dumps(course),))
            keys = self.get('/api/lessons/course-a/l1')['resource_keys']
            source = self.write('create', source=LESSON)['source']
            self.assertEqual((source['videoKey'], source['handoutKey']), (keys['v1'], keys['h1']))
            found = {item['title']: item for item in self.get(self.prefix+'/search', q='课堂')['items']}
            self.assertEqual(found['课堂录像']['videoKey'], keys['v1'])
            self.assertNotIn('handoutId', found['课堂录像'])
            self.assertEqual(found['课堂讲义']['handoutKey'], keys['h1'])

    def test_course_source_identity_and_exam_safe_search(self):
        resources = [dict(kind='video', id='v1', title='讲课', url='https://example.org/lecture'),
                     dict(kind='text', id='h1', title='讲义', text='一份可搜索的讲义。')]
        course = dict(id='course-a', title='方法论', units=[dict(id='u', title='第一单元', lessons=[
            dict(id='l1', title=LESSON['title'], resources=resources)])])
        with self.app.state.store.transaction() as db:
            db.execute("INSERT INTO subjects VALUES('s','课程','reading',0,0)")
            db.execute("INSERT INTO courses(id,subject_id,body,revision,updated_at) VALUES('course-a','s',?,1,?)",
                       (json.dumps(course), '2026-01-01'))
            db.execute("INSERT INTO banks(id,title,created_at) VALUES('test','模拟','2026-01-01')")
            notes = [dict(id='unbound', body='没有位置的笔记', seconds=0, page=1),
                     dict(id='video', body='视频位置的笔记', resource_id='v1', seconds=0, page=1)]
            db.execute("INSERT INTO lesson_records VALUES('course-a','l1','第一节',?,?)",
                       (json.dumps(dict(notes=notes)), '2026-01-01'))
            for key, archived in [('active', False), ('archived', True)]:
                item = dict(title='一条很长的试题' + '题干'*1024, reference='私有答案不应返回', explanation='独立解析不应返回',
                            archived=archived)
                db.execute("INSERT INTO questions VALUES(?,'test',?,1)", (key, json.dumps(item)))
        q = self.write('create', source=LESSON)
        notes = {n['noteId']: n for n in self.get(self.prefix+'/search', q='位置的笔记')['items']}
        self.assertIsNone(notes['unbound'].get('seconds'))
        self.assertIsNone(notes['unbound'].get('page'))
        self.assertEqual(notes['video']['seconds'], 0)
        self.assertIsNone(notes['video'].get('page'))
        self.assertTrue(q['source']['videoKey'].startswith('v1-'))
        handout = q['source']['handoutKey']
        resources[1]['text'] = '换成新讲义。'
        with self.app.state.store.transaction() as db:
            db.execute("UPDATE courses SET body=? WHERE id='course-a'", (json.dumps(course),))
        changed = self.write('addEvidence', q, source=LESSON)
        self.assertNotEqual(changed['evidence'][0]['source']['handoutKey'], handout)
        self.assertEqual(self.item(q)['source']['handoutKey'], handout)
        self.assertEqual(self.get(self.prefix+'/search', q='独立解析')['total'], 0)
        found, = self.get(self.prefix+'/search', q='一条很长的试题')['items']
        self.assertEqual(found['questionId'], 'active')
        self.assertNotIn('私有答案', str(found))
        self.write('create', source=found)
