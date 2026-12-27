"""每日阅读和写作任务之间的文件往返。测试不需要个人库或联网。"""
from contextlib import closing
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from fastapi.testclient import TestClient
from PIL import Image

from learndesk.app import create_app
from learndesk import daily_archive as archive
from learndesk.daily_task import run

DAY = '2026-01-02'
ARTICLE = """---
title: 一段台阶
date: 2026-01-02
issue: "001"
kind: article
status: archived
difficulty: 3
---
# 一段台阶

从一楼走到三楼。

**要上几层？**

先数间隔。

## 三道检验题

**1．从一楼到三楼有几个间隔？**

- A. 两个
- B. 三个

**2．从六楼到十楼有几个间隔？**

**3．每层的高度是否必然相同？**

- A. 是
- B. 否

**我的作答**　（在这里填写）
"""
INDEX = """---
kind: index
---
# 每日认知拓展

| 2026-01-02 | 001 | [一段台阶](文章/2026-01-02-一段台阶.md) | 数学 × 观察 | 5 分钟 |
"""
LOG = """---
kind: learning-log
---
# 学习档案

原有笔记
"""


def create_example(source):
    """自动化与发行包冒烟检查共用一篇隔离样文。只在新目录下创建。"""
    source.mkdir()
    (source / '文章').mkdir()
    file = source / '文章' / f'{DAY}-一段台阶.md'
    file.write_text(ARTICLE, encoding='utf-8')
    (source / archive.INDEX).write_text(INDEX, encoding='utf-8')
    (source / archive.LOG).write_text(LOG, encoding='utf-8')
    return file


def example_pack(doc):
    return dict(date=DAY, issue='001', version=doc['version'], pause='**要上几层？**',
                guesses=['两层', '三层'], solutions=[
                    dict(answer=a, hints=['一级提示', '二级提示'], explanation='这一题的解析')
                    for a in ['A', '4', 'B']])


class DailyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.source, self.root = base / 'archive', base / 'data'
        self.daily = self.root / 'daily'
        self.file = create_example(self.source)
        self.log = self.source / archive.LOG
        self.app = create_app(self.root)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.api = '/api/daily/' + DAY
        self.generation = self.get('/api/bootstrap')['generation']
        self.assertEqual(self.get('/api/daily')['items'], [])
        self.connect()
        self.doc = self.get(self.api)
        self.assertFalse(self.doc['questions'])
        self.pack = example_pack(self.doc)
        archive.write_json(archive.lesson_path(self.daily, self.doc), self.pack)
        self.doc = self.get(self.api)

    def get(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, response.text[:180])
        return response.json()

    def connect(self, feedback=True):
        r = self.client.post('/api/daily/source', json=dict(generation=self.generation, source=str(self.source),
                                                           feedback=feedback))
        self.assertEqual(r.status_code, 200, r.text[:180])

    def send(self, route, status=200, **payload):
        data = {k: self.doc[k] for k in ('issue', 'generation', 'version', 'channel', 'revision')}
        r = self.client.post(self.api + '/' + route, json={**data, **payload})
        self.assertEqual(r.status_code, status, r.text[:180])
        if status == 200:
            self.doc.update(r.json())
        return r.json()

    def answer(self, action, number=1, answer='', status=200):
        return self.send('answer', status, action=action, number=number, answer=answer)

    def sync(self):
        return run(['sync', '--data', str(self.root), '--archive', str(self.source)])

    def files(self):
        return list((self.daily / 'feedback' / self.doc['channel'] / 'events').glob('*.json'))

    def test_foreign_restore_pauses_file_delivery_without_losing_pending_events(self):
        self.answer('hint')
        pending = {path.name: path.read_bytes() for path in self.files()}
        self.assertEqual(len(pending), 1)
        before = self.log.read_bytes()
        with TestClient(create_app(self.root.parent / 'new-library')) as other:
            path = other.post('/api/backups', json={}).json()['path']
        request = {'path': path, 'generation': self.generation,
                   'fingerprint': self.client.post('/api/restore/preview', json={'path': path}).json()['fingerprint']}
        restored = self.client.post('/api/restore/commit', json=request)
        self.assertEqual(restored.status_code, 200)
        self.generation = self.get('/api/bootstrap')['generation']
        self.assertFalse(self.get('/api/daily')['feedback'])
        self.assertEqual(self.sync(), {'feedback': 'off'})
        self.assertEqual(before, self.log.read_bytes())
        self.assertEqual(pending, {path.name: path.read_bytes() for path in self.files()})
        self.doc = self.get(self.api)
        self.answer('hint', number=2)
        self.connect(feedback=True)
        self.assertEqual(self.sync()['archived'], 1)
        self.assertEqual(pending, {path.name: path.read_bytes() for path in self.files()})

    def test_foreign_restore_keeps_pending_and_received_feedback_sequences(self):
        self.answer('hint')
        for number in (2, 3):
            with TestClient(create_app(self.root.parent / f'another-{number}')) as other:
                path = other.post('/api/backups', json={}).json()['path']
            preview = self.client.post('/api/restore/preview', json={'path': path}).json()
            restored = self.client.post('/api/restore/commit', json=dict(
                path=path, generation=self.generation, fingerprint=preview['fingerprint']))
            self.assertEqual(restored.status_code, 200)
            self.generation = restored.json()['generation']
            self.assertFalse(self.get('/api/daily')['feedback'])
            self.connect(feedback=True)
            self.doc = self.get(self.api)
            self.assertTrue(all(not q['events'] for q in self.doc['questions']))
            self.answer('hint', number=number)
            event, = self.doc['questions'][number-1]['events']
            self.assertNotIn('previous', event)
            self.assertEqual(event['seq'], number)
            result = self.sync()
            self.assertEqual((result['archived'], result['needs_review']), (2 if number == 2 else 1, 0))
        self.assertEqual(len(self.files()), 3)

    def test_bad_current_reading_can_be_preserved_while_restoring_a_good_backup(self):
        self._restore_good_reading("UPDATE daily_readings SET data='{'")

    def test_unreadable_title_can_be_preserved_while_restoring_a_good_backup(self):
        self._restore_good_reading("UPDATE daily_readings SET title=CAST(X'80' AS TEXT)")

    def _restore_good_reading(self, damage):
        self.answer('hint')
        backup = self.client.post('/api/backups', json={}).json()
        with self.app.state.store.transaction() as db:
            db.execute(damage)
        bad = self.client.post('/api/backups', json={})
        self.assertEqual(bad.status_code, 400)
        self.assertIn('每日阅读', bad.text)
        result = self.client.post('/api/restore/commit', json=dict(
            path=backup['path'], generation=self.generation, fingerprint=backup['sha256']))
        self.assertEqual(result.status_code, 200)
        copy = result.json()['rollback']
        self.assertFalse(copy['preservation']['restorable'])
        self.assertEqual(self.client.post('/api/restore/preview', json={'path': copy['path']}).status_code, 400)
        self.assertFalse(self.get('/api/daily')['feedback'])
        self.assertEqual(self.get(self.api)['questions'][0]['hints'], ['一级提示'])

    def test_display_preferences_follow_database_generation(self):
        path = '/api/preferences'
        key = 'learndesk.daily.display'
        request = dict(generation=self.generation, items={key: {'size': 21}})
        self.assertEqual(self.client.post(path, json=request).status_code, 200)
        request.update(generation='previous', items={key: {'size': 17}})
        self.assertEqual(self.client.post(path, json=request).status_code, 400)
        self.assertEqual(self.get(path)['items'][key], {'size': 21})
        self.assertEqual(self.client.post(path, json={'items': {'other': True}}).status_code, 200)

    def test_staged_hints_first_try_partial_answers_and_replay(self):
        for url in ('/api/daily', '/api/daily?history=true', '/api/daily?q=001'):
            self.assertEqual(self.get(url)['items'][0]['channel'], self.doc['channel'])
        course = self.get('/api/courses')
        self.assertNotIn('一级提示', json.dumps(self.doc, ensure_ascii=False))
        self.assertNotIn('这一题的解析', json.dumps(self.doc, ensure_ascii=False))
        self.answer('reveal', status=400)
        self.answer('submit', answer='Z', status=400)
        self.answer('submit', answer='B')
        self.assertNotIn('answer', self.doc['questions'][0])
        self.send('answer', 409, revision=0, action='submit', number=1, answer='B')
        self.answer('hint')
        self.assertEqual(self.doc['questions'][0]['hints'], ['一级提示'])
        self.answer('hint')
        self.answer('hint', status=400)
        self.answer('submit', answer='A')
        self.answer('submit', answer='A', status=400)
        self.assertEqual(self.doc['delivery'], 'pending')
        self.assertEqual(self.doc['questions'][0]['answer'], 'A')
        self.assertNotIn('answer', self.doc['questions'][2])
        self.assertEqual(self.get('/api/daily')['items'][0]['answered'], 1)
        self.assertEqual(self.get('/api/courses'), course)
        self.assertEqual(self.sync()['archived'], 4)
        recorded = self.log.read_bytes()
        self.assertEqual(self.sync()['archived'], 0)
        self.assertEqual(recorded, self.log.read_bytes())
        self.assertIn('原有笔记', recorded.decode())
        self.assertEqual(self.get(self.api)['delivery'], 'received')
        self.assertEqual(self.file.read_text(encoding='utf-8'), ARTICLE)

    def test_reader_notes_drafts_privacy_and_feedback_switch(self):
        self.send('reading', note='本机摘录', offset=288, read=True, unfolded=True, guess=1)
        self.answer('draft', 2, '15.6')
        self.assertEqual(self.get(self.api)['note'], '本机摘录')
        self.assertEqual(self.get(self.api)['questions'][1]['draft'], '15.6')
        self.assertFalse((self.daily / 'feedback').exists())
        self.answer('submit', 2, '文字', 400)
        self.connect(False)
        self.answer('hint', 2)
        self.answer('submit', 2, '4.00')
        self.assertTrue(self.doc['questions'][1]['events'][-1]['correct'])
        self.assertEqual(self.sync(), {'feedback': 'off'})
        self.connect()
        self.answer('pass', 3)
        self.answer('reveal', 3)
        self.answer('submit', 3, 'B')
        self.assertTrue(self.doc['questions'][2]['events'][-1]['revealed'])
        self.assertEqual(len(self.files()), 3)
        for path in self.files():
            event = archive.read_json(path)
            self.assertEqual(event['number'], 3)
            self.assertNotIn('note', event)
            self.assertNotIn('guess', event)
            self.assertNotIn('15.6', event['answer'])
        self.assertEqual(self.sync()['archived'], 3)
        self.assertNotIn('本机摘录', self.log.read_text(encoding='utf-8'))

    def test_disconnected_favorite_is_kept_without_inventing_a_visit(self):
        self.send('favorite', favorite=True)
        (self.source / archive.INDEX).write_text(INDEX.replace('文章/', '文章/../'), encoding='utf-8')
        item, = self.get('/api/daily?history=true')['items']
        self.assertTrue(item['favorite'])
        self.assertFalse(item['opened'])
        self.assertFalse(item['available'])
        self.assertEqual(item['evidence'], [])

    def test_saved_draft_does_not_hide_last_skip_in_profile(self):
        self.answer('pass')
        self.answer('draft', 1, 'A')
        item, = self.get('/api/daily?history=true')['items']
        self.assertEqual(item['judgments'][0], '草稿')
        self.assertTrue(item['evidence'][0]['skipped'])
        self.assertEqual(item['evidence'][0]['attempts'], 0)
        self.assertEqual(item['answered'], 0)

    def test_source_versions_and_disconnected_archive(self):
        self.answer('hint')
        self.file.write_text(ARTICLE.replace('在这里填写', '稍后填写'), encoding='utf-8')
        self.assertEqual(len(self.get(self.api)['questions']), 3)
        self.file.write_text(ARTICLE.replace('几个间隔', '多少个间隔'), encoding='utf-8')
        self.answer('submit', answer='A', status=409)
        self.assertEqual(self.get(self.api)['questions'], [])
        self.assertEqual(self.sync()['needs_review'], 1)
        self.file.write_text(ARTICLE, encoding='utf-8')
        self.assertEqual(self.get(self.api)['questions'][0]['hints'], ['一级提示'])
        (self.source / archive.INDEX).write_text(INDEX.replace('文章/', '文章/../'), encoding='utf-8')
        listing = self.get('/api/daily?history=true')
        self.assertTrue(listing['notice'])
        self.assertFalse(listing['items'][0]['available'])
        self.assertEqual(self.client.get(self.api).status_code, 400)

    def test_disconnected_reader_saves_local_changes_but_does_not_grade(self):
        self.send('reading', note='', offset=0, read=False, unfolded=False, guess=None)
        self.file.write_text('正在归档', encoding='utf-8')
        self.send('reading', note='离线时编辑', offset=360, read=True, unfolded=True, guess=2)
        self.answer('draft', 2, '4')
        self.answer('submit', 2, '4', 400)
        self.assertFalse((self.daily / 'feedback').exists())
        self.file.write_text(ARTICLE, encoding='utf-8')
        restored = self.get(self.api)
        self.assertEqual(restored['note'], '离线时编辑')
        self.assertEqual(restored['questions'][1]['draft'], '4')
        self.assertEqual(restored['questions'][1]['events'], [])
        self.answer('submit', 2, '4')
        self.assertEqual(self.sync()['archived'], 1)

    def test_only_append_to_event_table_and_skip_invalid_input(self):
        self.answer('hint')
        self.assertEqual(self.sync()['archived'], 1)
        suffix = '\n个人批注仍应在表格外。\n\n## 另外的章节\n\n原有内容\n'
        original = self.log.read_text(encoding='utf-8') + suffix
        self.log.write_text(original, encoding='utf-8')
        self.answer('submit', answer='A')
        path = self.files()[0]
        fake = archive.read_json(path)
        fake.update(id='c'*32, answer='| 不应写入 |', correct=True, action='submit', attempt=1)
        archive.write_json(path.with_name(fake['id']+'.json'), fake)
        result = self.sync()
        self.assertEqual((result['archived'], result['needs_review']), (1, 1))
        log = self.log.read_text(encoding='utf-8')
        self.assertTrue(log.endswith(suffix))
        self.assertNotIn('不应写入', log)
        self.assertEqual(self.sync()['archived'], 0)

    def test_publish_roundtrip_is_idempotent_and_does_not_disclose_solutions(self):
        args = ['--date', DAY, '--data', str(self.root), '--archive', str(self.source)]
        info = run(['inspect', *args])
        self.assertEqual(info['questions'], 3)
        self.assertEqual(info['version'], self.doc['version'])
        self.assertNotIn('solutions', info)
        def publish(data):
            with patch('learndesk.daily_task.sys.stdin') as stdin:
                stdin.buffer = io.BytesIO(json.dumps(data, ensure_ascii=False).encode('utf-8'))
                return run(['publish', *args])
        self.assertTrue(publish(self.pack)['ready'])
        changed = deepcopy(self.pack)
        changed['solutions'][0]['answer'] = 'B'
        with self.assertRaises(ValueError):
            publish(changed)
        self.assertEqual(archive.read_json(archive.lesson_path(self.daily, self.doc)), self.pack)

    def test_concurrent_publication_keeps_first_file_and_verifies_after_stdin(self):
        self.source = shutil.copytree(self.source, self.source.with_name('parallel'))
        self.connect(False)
        doc = self.get(self.api)
        path = archive.lesson_path(self.daily, doc)
        args = ['publish', '--date', DAY, '--data', str(self.root), '--archive', str(self.source), '--issue', '001']
        data = json.dumps(self.pack, ensure_ascii=False).encode('utf-8')
        file = self.source / '文章' / self.file.name
        with patch('learndesk.daily_task.sys.stdin') as stdin:
            def delayed(_limit):
                file.write_text(ARTICLE.replace('几个间隔', '多少个间隔'), encoding='utf-8')
                return data
            stdin.buffer.read.side_effect = delayed
            with self.assertRaisesRegex(ValueError, '题面版本'):
                run(args)
        self.assertFalse(path.exists())
        file.write_text(ARTICLE, encoding='utf-8')
        prior = dict(self.pack, recall='另一进程已经核对的新问题')
        write = archive.write_json

        def publish_first(target, obj, **options):
            write(target, prior)
            return write(target, obj, **options)

        with patch('learndesk.daily_task.sys.stdin') as stdin, patch.object(archive, 'write_json', side_effect=publish_first):
            stdin.buffer = io.BytesIO(data)
            with self.assertRaisesRegex(ValueError, '未覆盖'):
                run(args)
        self.assertEqual(archive.read_json(path), prior)
        self.assertFalse(list(path.parent.glob('*.pending')))

    def test_feedback_pause_during_collection_stops_before_log_write(self):
        self.answer('hint')
        before = self.log.read_bytes()
        settings = archive.connection(self.daily)
        with patch.object(archive, 'connection', side_effect=[settings, dict(settings, feedback=False)]):
            self.assertEqual(self.sync(), {'feedback': 'off'})
        self.assertEqual(self.log.read_bytes(), before)
        self.assertFalse((archive.mailbox(self.daily, self.doc['channel']) / 'received.json').exists())
        self.connect(False)
        self.answer('submit', answer='A')
        with patch.object(archive, 'directory', side_effect=AssertionError('关闭期间不得读取目录或投递')):
            self.assertEqual(self.sync(), {'feedback': 'off'})
        self.connect(True)
        self.assertEqual(self.sync()['archived'], 1)
        self.assertEqual(len(self.files()), 1)
        self.assertNotIn('首答', self.log.read_text(encoding='utf-8'))

    def test_write_failure_recovers_without_repeat_answer(self):
        with patch('learndesk.daily_archive.write_json', side_effect=OSError('test')):
            self.answer('submit', answer='A')
        self.assertEqual(self.doc['delivery'], 'failed')
        self.send('deliver')
        self.send('deliver')
        self.assertEqual(len(self.doc['questions'][0]['events']), 1)
        with patch('learndesk.daily_archive.write_json', side_effect=OSError('test')):
            with self.assertRaises(OSError):
                self.sync()
        self.assertEqual(self.sync()['archived'], 0)
        self.assertEqual(self.log.read_text(encoding='utf-8').count('<!--知习:'), 1)
        self.assertEqual(self.get(self.api)['delivery'], 'received')

    def test_archived_events_rebuild_only_missing_receipts_and_preserve_broken_ones(self):
        self.answer('hint')
        self.assertEqual(self.sync()['archived'], 1)
        receipt = archive.mailbox(self.daily, self.doc['channel']) / 'received.json'
        before, signed = self.log.read_bytes(), receipt.read_bytes()
        receipt.rename(receipt.with_name('earlier.json'))
        self.assertEqual(self.get(self.api)['delivery'], 'pending')
        self.assertEqual(self.sync(), dict(archived=0, needs_review=0, issues=[]))
        self.assertEqual(receipt.read_bytes(), signed)
        self.assertEqual(self.get(self.api)['delivery'], 'received')
        key, = archive.received_ids(receipt.parent)
        for broken in [b'{', b'{"ids":"bad"}', b'{"ids":[null]}', b'{"ids":["abc"]}',
                       json.dumps({'ids': [key, key]}).encode()]:
            with self.subTest(broken=broken):
                receipt.write_bytes(broken)
                self.assertEqual(self.get(self.api)['delivery'], 'conflict')
                self.assertEqual(self.send('deliver')['delivery'], 'conflict')
                self.assertEqual(self.sync(), dict(archived=0, needs_review=1, issues=[], delivery='conflict'))
                self.assertEqual(receipt.read_bytes(), broken)
                self.assertEqual(self.log.read_bytes(), before)
        # 异常期间依然能答题，只保存到本机。修复后补送一次。
        self.assertEqual(self.answer('submit', answer='A')['delivery'], 'conflict')
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.sync()['delivery'], 'conflict')
        self.assertEqual(self.log.read_bytes(), before)
        receipt.write_bytes(signed)
        self.assertEqual(self.send('deliver')['delivery'], 'pending')
        self.assertEqual(self.sync()['archived'], 1)
        self.assertEqual(self.sync()['archived'], 0)
        self.assertEqual(self.log.read_text(encoding='utf-8').count('<!--知习:'), 2)
        self.assertEqual(self.get(self.api)['delivery'], 'received')

    def test_receipt_changed_while_collecting_cannot_be_overwritten(self):
        self.answer('pass')
        receipt = archive.mailbox(self.daily, self.doc['channel']) / 'received.json'
        write = archive.write_file

        def change_receipt(path, text, **kwargs):
            write(path, text, **kwargs)
            if path == self.log:
                receipt.write_bytes(b'{')

        with patch.object(archive, 'write_file', side_effect=change_receipt):
            self.assertEqual(self.sync(), dict(archived=1, needs_review=1, issues=['001'], delivery='conflict'))
        self.assertEqual(receipt.read_bytes(), b'{')
        self.assertEqual(self.sync()['archived'], 0)
        self.assertEqual(self.log.read_text(encoding='utf-8').count('<!--知习:'), 1)

    def test_rebinding_isolates_identical_articles_and_pending_feedback(self):
        original = self.source
        other = shutil.copytree(original, original.with_name('other'))
        self.send('reading', note='原目录笔记', offset=176, read=True, unfolded=True, guess=1)
        self.answer('hint')
        self.assertEqual(self.sync()['archived'], 1)
        self.answer('pass')
        self.source = other
        self.connect()
        self.answer('hint', status=409)
        self.assertFalse(self.get(self.api)['questions'])
        archive.write_json(archive.lesson_path(self.daily, self.get(self.api)), self.pack)
        self.doc = self.get(self.api)
        self.assertEqual((self.doc['note'], self.doc['offset'], self.doc['read']), ('', 0, False))
        self.send('reading', note='另一份笔记', offset=14, read=False, unfolded=False, guess=None)
        self.assertEqual(self.doc['questions'][0]['events'], [])
        self.assertEqual(self.sync()['archived'], 0)
        self.assertFalse(self.get('/api/daily')['items'][0]['started'])
        self.answer('submit', 2, '4')
        self.assertEqual(self.sync()['archived'], 1)
        other_log = (other / archive.LOG).read_text(encoding='utf-8')
        self.assertNotIn('暂时不会', other_log)
        self.assertNotIn('查看第', other_log)
        self.source = original
        self.connect()
        self.doc = self.get(self.api)
        self.assertEqual((self.doc['note'], self.doc['offset'], self.doc['read']), ('原目录笔记', 176, True))
        self.assertEqual(len(self.doc['questions'][0]['events']), 2)
        self.assertFalse(self.doc['questions'][1]['events'])
        self.assertEqual(self.sync()['archived'], 1)
        self.assertEqual(self.sync()['archived'], 0)
        self.assertNotIn('陌生迁移', self.log.read_text(encoding='utf-8'))
        self.source = other
        self.connect()
        self.assertEqual(self.get(self.api)['note'], '另一份笔记')

    def test_different_questions_on_same_date_have_separate_keys(self):
        original = archive.lesson_path(self.daily, self.doc)
        self.source = shutil.copytree(self.source, self.source.with_name('different'))
        (self.source / '文章' / self.file.name).write_text(ARTICLE.replace('几个间隔', '多少个间隔'), encoding='utf-8')
        self.connect()
        doc = self.get(self.api)
        self.assertNotEqual(doc['version'], self.doc['version'])
        draft = dict(self.pack, version=doc['version'])
        with patch('learndesk.daily_task.sys.stdin') as stdin:
            stdin.buffer = io.BytesIO(json.dumps(draft, ensure_ascii=False).encode('utf-8'))
            result = run(['publish', '--data', str(self.root), '--archive', str(self.source), '--date', DAY])
        self.assertTrue(result['ready'])
        self.assertEqual(archive.read_json(original), self.pack)
        self.assertEqual(archive.read_json(archive.lesson_path(self.daily, doc)), draft)

    def test_valid_looking_change_to_answer_cannot_be_acknowledged(self):
        self.answer('submit', answer='A')
        path, = self.files()
        fact = archive.read_json(path)
        archive.write_json(path, dict(fact, answer='B', correct=False))
        result = self.sync()
        self.assertEqual((result['archived'], result['needs_review']), (0, 1))
        self.assertEqual(self.get(self.api)['delivery'], 'conflict')
        self.assertEqual(self.log.read_text(encoding='utf-8'), LOG)
        archive.write_json(path, fact)
        self.assertEqual(self.sync()['archived'], 1)

    def test_extra_issue_same_day_preserves_original_and_syncs_each_submission(self):
        # 模拟已经交付到旧版日期文件的早间文章。
        extra = self.source / '文章' / (DAY + '-桥.md')
        original_pack = archive.lesson_path(self.daily, self.doc)
        legacy = original_pack.with_name(DAY + '.json')
        original_pack.rename(legacy)
        prior = legacy.read_bytes()
        self.send('reading', note='早上的摘录', offset=75, read=True, unfolded=True)
        self.answer('hint')
        self.answer('submit', answer='A')
        extra.write_text(ARTICLE.replace('001', '002').replace('一段台阶', '一座桥')
                         .replace('先数间隔。', f'回看[早上那一篇]({self.file.name})。')
                         .replace('几个间隔', '多少个间隔'), encoding='utf-8')
        row = f'| {DAY}（加更） | 002 | [一座桥](文章/{extra.name}) | 数学 | 5 分钟 |'
        (self.source / archive.INDEX).write_text(INDEX + row + '\n', encoding='utf-8')
        self.assertEqual(self.get('/api/daily')['items'][0]['issue'], '002')
        self.assertEqual(self.client.get(self.api).status_code, 400)
        args = ['--data', str(self.root), '--archive', str(self.source), '--date', DAY]
        with self.assertRaisesRegex(ValueError, '篇号'):
            run(['inspect', *args])
        with self.assertRaises(ValueError):
            run(['inspect', *args, '--issue', '999'])
        self.assertTrue(run(['inspect', *args, '--issue', '001'])['ready'])
        info = run(['inspect', *args, '--issue', '002'])
        self.assertFalse(info['ready'])
        article = self.get(self.api+'?issue=002')
        self.assertEqual(article['note'], '')
        self.assertFalse(article['read'])
        self.assertEqual(article['links'][self.file.name], '001')
        self.assertEqual(self.client.get(self.api+'?issue=999').status_code, 400)
        with patch('learndesk.daily_task.sys.stdin') as stdin:
            stdin.buffer = io.BytesIO(json.dumps(dict(self.pack, issue='002', version=info['version'])).encode())
            self.assertTrue(run(['publish', *args, '--issue', '002'])['ready'])
        self.doc = self.get(self.api+'?issue=002')
        self.send('reading', note='加更的摘录', offset=31, read=False, unfolded=False)
        self.answer('submit', 2, '4')
        first = self.get(self.api+'?issue=001')
        self.assertEqual((first['note'], first['offset'], first['read']), ('早上的摘录', 75, True))
        self.assertEqual(len(first['questions'][0]['events']), 2)
        self.assertFalse(first['questions'][1]['events'])
        self.assertFalse(self.doc['questions'][0]['events'])
        self.assertEqual(legacy.read_bytes(), prior)
        listing = self.get('/api/daily?history=true')
        self.assertEqual([i['issue'] for i in listing['items']], ['002', '001'])
        self.assertEqual((listing['connection']['first'], listing['connection']['second']), ('001', '002'))
        self.assertEqual(self.sync(), {'archived': 3, 'needs_review': 0, 'issues': ['001', '002']})
        self.assertEqual(self.sync()['archived'], 0)
        for number in ('001', '002'):
            self.assertEqual(self.get(self.api+'?issue='+number)['delivery'], 'received')
        self.assertNotIn('摘录', self.log.read_text(encoding='utf-8'))

    def test_unreadable_legacy_lesson_does_not_block_extra_issue(self):
        path = archive.lesson_path(self.daily, self.doc)
        legacy = path.with_name(DAY + '.json')
        path.rename(legacy)
        extra = self.source / '文章' / (DAY + '-晚间.md')
        extra.write_text(ARTICLE.replace('001', '002').replace('一段台阶', '另一次计数'), encoding='utf-8')
        row = f'| {DAY}（加更） | 002 | [另一次计数](文章/{extra.name}) | 数学 | 5 分钟 |'
        (self.source / archive.INDEX).write_text(INDEX + row + '\n', encoding='utf-8')
        legacy.write_bytes(b'{')
        args = ['--data', str(self.root), '--archive', str(self.source), '--date', DAY, '--issue', '002']
        info = run(['inspect', *args])
        self.assertFalse(info['ready'])
        with patch('learndesk.daily_task.sys.stdin') as stdin:
            stdin.buffer = io.BytesIO(json.dumps(dict(self.pack, issue='002', version=info['version'])).encode())
            self.assertTrue(run(['publish', *args])['ready'])
        self.assertEqual(legacy.read_bytes(), b'{')
        self.assertFalse(self.get(self.api+'?issue=001')['questions'])
        self.assertEqual(len(self.get(self.api+'?issue=002')['questions']), 3)

    def test_same_day_never_allows_duplicate_issue_or_filename(self):
        index = self.source / archive.INDEX
        for issue, name in [('001', DAY+'-重复.md'), ('002', self.file.name)]:
            index.write_text(INDEX + f'| {DAY} | {issue} | [重复](文章/{name}) | 数学 | 5 分钟 |\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '重复'):
                archive.directory(self.source)

    def test_damaged_feedback_is_not_overwritten_or_reported_pending(self):
        self.answer('hint')
        path, = self.files()
        fact = archive.read_json(path)
        path.write_text('{', encoding='utf-8')
        self.assertEqual(self.get(self.api)['delivery'], 'conflict')
        self.assertEqual(self.sync()['needs_review'], 1)
        self.assertEqual(self.send('deliver')['delivery'], 'conflict')
        self.assertEqual(path.read_text(encoding='utf-8'), '{')
        archive.write_json(path, dict(fact, hints=0))
        self.assertEqual(self.sync()['needs_review'], 1)
        self.assertEqual(self.sync()['archived'], 0)
        archive.write_json(path, fact)
        self.assertEqual(self.send('deliver')['delivery'], 'pending')
        self.assertEqual(self.sync()['archived'], 1)

    def test_duplicate_sequence_is_not_counted_twice(self):
        self.answer('pass')
        path, = self.files()
        duplicate = dict(archive.read_json(path), number=2)
        duplicate['id'] = archive.fact_id(self.doc, duplicate)
        archive.write_json(path.with_name(duplicate['id']+'.json'), duplicate)
        result = self.sync()
        self.assertEqual((result['archived'], result['needs_review']), (0, 2))
        self.assertEqual(self.log.read_text(encoding='utf-8'), LOG)

    def test_rollback_does_not_make_a_seen_question_an_independent_first_try(self):
        backup = self.client.post('/api/backups', json={}).json()
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        self.answer('hint')
        self.answer('pass')
        self.answer('reveal')
        self.send('reading', note='不能写回较早备份', offset=50, read=True, unfolded=True, guess=1)
        self.assertEqual(self.sync()['archived'], 3)
        for _ in range(2):
            result = self.client.post('/api/restore/commit', json={'generation': self.doc['generation'],
                                      'path': backup['path'], 'fingerprint': preview['fingerprint']})
            self.assertEqual(result.status_code, 200, result.text[:150])
            self.doc = self.get(self.api)
            self.assertEqual(self.doc['note'], '')
            self.assertFalse(self.doc['questions'][0]['events'])
            self.assertFalse(self.doc['questions'][0]['hints'])
        self.answer('submit', answer='A')
        event = self.doc['questions'][0]['events'][-1]
        self.assertTrue(event['previous'])
        self.assertEqual(event['seq'], 4)
        self.answer('submit', 2, '4')
        self.assertFalse(self.doc['questions'][1]['events'][-1].get('previous'))
        self.assertEqual(self.sync()['archived'], 2)
        self.assertEqual(self.sync()['archived'], 0)
        records = self.log.read_text(encoding='utf-8')
        self.assertEqual(records.count('独立性待核对'), 1)
        self.assertEqual(records.count('首答'), 1)

    def test_stale_generation_and_restore(self):
        self.send('reading', note='备份内容', offset=76, read=False, unfolded=True, guess=None)
        self.answer('pass')
        backup = self.client.post('/api/backups', json={}).json()
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        self.answer('hint')
        result = self.client.post('/api/restore/commit', json={'generation': self.generation,
                                  'path': backup['path'], 'fingerprint': preview['fingerprint']})
        self.assertEqual(result.status_code, 200, result.text[:150])
        self.answer('hint', status=400)
        restored = self.get(self.api)
        self.assertNotEqual(restored['generation'], self.generation)
        self.assertEqual(restored['note'], '备份内容')
        self.assertEqual(restored['offset'], 76)
        self.assertEqual(len(restored['questions'][0]['events']), 1)

    def snapshot_variant(self, backup, sql, args=()):
        """只改隔离快照副本，重算文件清单。数据库和 ZIP 完整性均正常时才能检验业务约束。"""
        folder = Path(tempfile.mkdtemp(dir=self.root / 'runtime'))
        path, db_file = folder / 'sample.zip', folder / 'learndesk.sqlite3'
        with zipfile.ZipFile(backup['path']) as source, zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as target:
            manifest = json.loads(source.read('manifest.json'))
            db_file.write_bytes(source.read(db_file.name))
            with closing(sqlite3.connect(db_file)) as db:
                with db:
                    db.execute(sql, args)
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
            data = db_file.read_bytes()
            manifest['files'][db_file.name] = dict(size=len(data), sha256=sha256(data).hexdigest())
            target.writestr('manifest.json', json.dumps(manifest))
            for name in manifest['files']:
                target.writestr(name, data if name == db_file.name else source.read(name))
        return dict(path=str(path), fingerprint=sha256(path.read_bytes()).hexdigest())

    def test_restore_blocks_damaged_daily_snapshots_before_switching(self):
        self.send('reading', note='仅在本机的随手记', offset=421, read=False, unfolded=True)
        self.answer('hint')
        backup = self.client.post('/api/backups', json={}).json()
        original = (self.root / 'current.json').read_bytes()
        with self.app.state.store.read() as db:
            state = json.loads(db.execute('SELECT data FROM daily_readings').fetchone()[0])
        quiz = state['quizzes'][self.doc['version']]
        event, = quiz['events']
        cases = [
            ('json', 2, '{'),
            ('sqlite-json', 2, dict(state, oldValue=float('nan'))),
            ('revision', -1, state),
            ('offset', 2, dict(state, offset=-1)),
            ('clip', 2, dict(state, clips=[{'id': '1'}])),
            ('timestamp', 2, dict(state, readAt='昨天')),
        ]
        for key, value in [('drafts', ['']), ('cursor', 4), ('seqFloor', -1),
                           ('reviews', [dict(last=DAY, due=DAY, result='easy')]),
                           ('events', [dict(event, number=0)]), ('events', [dict(event, correct=True)]),
                           ('events', [dict(event, hints=2)]), ('events', [dict(event, at='bad')]),
                           ('events', [event, event])]:
            changed = dict(quiz, **{key: value})
            cases.append((key, 2, dict(state, quizzes={self.doc['version']: changed})))
        for index, (key, revision, value) in enumerate(cases):
            with self.subTest(field=key, index=index):
                raw = value if isinstance(value, str) else json.dumps(value)
                sample = self.snapshot_variant(backup, 'UPDATE daily_readings SET revision=?,data=?', (revision, raw))
                for action, payload in [('preview', dict(path=sample['path'])),
                                        ('commit', dict(sample, generation=self.generation))]:
                    result = self.client.post('/api/restore/' + action, json=payload)
                    self.assertEqual(result.status_code, 400, result.text[:160])
                    self.assertIn('每日阅读记录损坏', result.json()['detail'])
                    self.assertNotIn(state['note'], result.json()['detail'])
                self.assertEqual((self.root / 'current.json').read_bytes(), original)
                doc = self.get(self.api)
                self.assertEqual((doc['generation'], doc['note'], doc['offset']), (self.generation, state['note'], 421))
        self.answer('hint')
        self.assertEqual(len(self.get(self.api)['questions'][0]['events']), 2)

    def test_restore_legacy_snapshot_with_and_without_daily_table(self):
        self.answer('pass')
        self.answer('reveal')
        self.answer('submit', answer='A')
        events = self.doc['questions'][0]['events']
        old = dict(note='旧版随手记', offset=1777, read=True, unfolded=True,
                   quizzes={self.doc['version']: dict(cursor=2, drafts=['', '2', ''], events=events)})
        backup = self.client.post('/api/backups', json={}).json()
        legacy = self.snapshot_variant(backup, 'UPDATE daily_readings SET data=?', (json.dumps(old),))
        earlier = self.snapshot_variant(backup, 'DROP TABLE daily_readings')
        for snapshot in [legacy, earlier]:
            with self.subTest(with_daily=snapshot is legacy):
                preview = self.client.post('/api/restore/preview', json={'path': snapshot['path']})
                self.assertEqual(preview.status_code, 200, preview.text[:160])
                self.assertEqual(preview.json()['fingerprint'], snapshot['fingerprint'])
                result = self.client.post('/api/restore/commit', json=dict(snapshot, generation=self.doc['generation']))
                self.assertEqual(result.status_code, 200, result.text[:160])
                self.doc = self.get(self.api)
                if snapshot is legacy:
                    self.assertEqual(self.doc['questions'][0]['events'], events)
                    self.assertEqual(self.doc['questions'][1]['draft'], '2')
                    self.assertEqual((self.doc['note'], self.doc['offset'], self.doc['percent']), ('旧版随手记', 1777, 100))
                    self.assertIsNone(self.doc['anchor'])
                    self.assertEqual(self.doc['clips'], [])
                else:
                    self.assertEqual(self.doc['note'], '')
                    self.assertEqual(self.doc['questions'][0]['events'], [])
                    self.answer('submit', answer='A')
                    self.assertTrue(self.doc['questions'][0]['events'][0]['previous'])

    def test_invalid_pack_fails_closed(self):
        for key, value in [('issue', '002'), ('version', 'old'), ('solutions', []), ('pause', '不存在')]:
            data = deepcopy(self.pack)
            data[key] = value
            archive.write_json(archive.lesson_path(self.daily, self.doc), data)
            self.assertFalse(self.get(self.api)['questions'])
            self.answer('hint', status=400)
        self.assertIn('先数间隔', self.get(self.api)['body'])

    def test_real_article_metadata_search_and_local_clip_are_separate(self):
        raw = ARTICLE.replace('difficulty: 3', '''difficulty: 3
discipline: [数学, 行走, 测量]
domain: E
principle: 端点与间隔''').replace('先数间隔。', '''## 换个场景

在**博物馆**里数阶梯。

## 原文与资料

[史料校勘](https://example.org/not-a-visible-search-term)''')
        raw = raw.replace('在这里填写', '仅在原渠道填写的文字')
        self.file.write_text(raw, encoding='utf-8')
        self.doc = self.get(self.api)
        self.assertEqual(self.doc['domain'], 'E')
        self.assertEqual(self.doc['disciplines'], ['数学', '行走', '测量'])
        self.assertEqual(self.doc['lead'], '从一楼走到三楼。')
        self.assertEqual(self.doc['words'], len('从一楼走到三楼要上几层在博物馆里数阶梯'))
        saved = dict(note='私密笔记', read=False, offset=840, unfolded=True, guess=2, favorite=True, percent=47,
                     anchor=dict(section='换个场景', block=5, ratio=.32), reflection='deeper',
                     clips=[dict(id='c1', quote='在博物馆里数阶梯。', thought='自己的疑问', section='换个场景', block=5)])
        self.send('reading', **saved)
        self.answer('draft', 2, '827163')
        for q in ('测量', '端点', '私密笔记', '博物馆', '疑问', '博物馆 端点', '在博物馆里数阶梯'):
            self.assertEqual(len(self.get('/api/daily?history=true&q=' + q)['items']), 1)
        for q in ('827163', '仅在原渠道填写的文字', '这一题的解析', '一级提示', 'not-a-visible-search-term'):
            self.assertFalse(self.get('/api/daily?history=true&q=' + q)['items'])
        home = self.get('/api/daily')
        self.assertEqual(home['resume']['percent'], 47)
        self.assertEqual(home['resume']['clipCount'], 1)
        self.assertNotIn('私密笔记', json.dumps(home, ensure_ascii=False))
        self.assertNotIn('自己的疑问', json.dumps(home, ensure_ascii=False))
        self.send('reading', note='私密笔记', read=False, offset=840, unfolded=True)
        restored = self.get(self.api)
        for key, value in saved.items():
            self.assertEqual(restored[key], value, key)
        self.send('reading', 422, **dict(saved, clips=saved['clips'] * 2))
        self.send('reading', 422, **dict(saved, anchor=dict(saved['anchor'], ratio=1.5)))
        self.send('reading', 409, **dict(saved, revision=0, note='冲突'))
        self.assertEqual(self.get(self.api)['note'], saved['note'])
        self.answer('hint')
        self.assertEqual(self.sync()['archived'], 1)
        for hidden in ('私密笔记', '自己的疑问', '在博物馆里数阶梯。', 'deeper', '827163'):
            self.assertNotIn(hidden, self.log.read_text(encoding='utf-8'))
        self.assertEqual(self.file.read_text(encoding='utf-8'), raw)

    def test_home_review_is_scheduled_by_evidence_and_only_confirmed_by_user(self):
        self.send('review', 400, result='easy')
        self.assertNotIn('due', self.get('/api/daily'))
        self.pack['recall'] = '假如台阶缺失，哪一项信息还不够？'
        archive.write_json(archive.lesson_path(self.daily, self.doc), self.pack)
        self.assertEqual(self.get(self.api)['recall'], self.pack['recall'])
        self.assertNotIn('due', self.get('/api/daily'))
        with patch('learndesk.daily.now', return_value=DAY + 'T17:00:00+00:00'):
            self.send('reading', note='', offset=120, read=False, unfolded=True)
            self.assertEqual(self.doc['review']['due'], '')
            self.send('reading', note='', offset=1600, read=True, unfolded=True, percent=100)
            self.assertEqual(self.doc['review'], dict(last='', due='2026-01-06', result='', count=0))
            self.answer('hint', 2)
            self.assertEqual(self.doc['review']['due'], '2026-01-04')
            self.assertEqual(self.get('/api/daily')['due']['review']['count'], 0)
            self.send('review', result='again')
            self.send('review', result='easy')
            self.assertEqual(self.doc['review'], dict(last='2026-01-03', due='2026-01-10', result='easy', count=1))
            self.send('review', 409, result='again', revision=self.doc['revision']-1)
        with patch('learndesk.daily.now', return_value='2026-01-10T08:00:00+00:00'):
            self.send('review', result='easy')
            self.assertEqual(self.doc['review'], dict(last='2026-01-10', due='2026-01-24', result='easy', count=2))
        # 题解临时失效时保留回忆证据，但不把无法打开的回忆题推荐到首页。
        path = archive.lesson_path(self.daily, self.doc)
        archive.write_json(path, {**self.pack, 'version': 'offline'})
        for route in ('/api/daily', '/api/daily?history=true', '/api/daily?q=台阶'):
            data = self.get(route)
            self.assertNotIn('due', data)
            self.assertFalse(data['items'][0]['recall'])
            self.assertEqual(data['items'][0]['review'], self.doc['review'])
        archive.write_json(path, self.pack)
        today = self.get('/api/daily')['today']
        with patch('learndesk.daily.now', return_value=today + 'T08:00:00+00:00'):
            self.send('review', result='effort')
        self.assertEqual(self.get(self.api)['review']['due'], (date.fromisoformat(today)+timedelta(days=3)).isoformat())
        self.assertNotIn('due', self.get('/api/daily'))
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.sync()['archived'], 1)
        self.assertNotIn('easy', self.log.read_text(encoding='utf-8'))
        self.assertEqual(len(self.get(self.api)['questions'][1]['events']), 1)

    def test_only_later_difficulty_can_shorten_a_personal_review_interval(self):
        self.pack['recall'] = '如果换一座楼，应该先问什么？'
        archive.write_json(archive.lesson_path(self.daily, self.doc), self.pack)
        with patch('learndesk.daily.now', return_value=DAY + 'T15:59:00+00:00'):
            self.send('review', result='easy')
            self.answer('submit', answer='B')
            self.assertEqual(self.doc['review'], dict(last=DAY, due='2026-01-09', result='easy', count=1))
        with patch('learndesk.daily.now', return_value=DAY + 'T16:01:00+00:00'):
            self.answer('draft', 3, 'B')
            self.answer('submit', 2, '4')
            self.assertEqual(self.doc['review']['due'], '2026-01-09')
        for i, (action, number, answer) in enumerate([('hint', 1, ''), ('pass', 3, ''), ('reveal', 3, ''),
                                                      ('submit', 1, 'B')], 4):
            with self.subTest(action=action), patch('learndesk.daily.now', return_value=f'2026-01-{i:02}T03:00:00Z'):
                prior = self.doc['review']
                self.answer(action, number, answer)
                expected = dict(prior, due=f'2026-01-{i+1:02}')
                self.assertEqual(self.get(self.api)['review'], expected)
                self.assertEqual(self.get('/api/daily')['due']['review'], expected)
                self.send('review', result='again')
                self.send('review', result='easy')
                self.assertEqual(self.doc['review'], dict(last=f'2026-01-{i:02}', due=f'2026-01-{i+7:02}',
                                                          result='easy', count=i-2))
        with patch('learndesk.daily.now', return_value='2026-01-20T04:00:00Z'):
            self.answer('hint', 1)
        self.assertEqual(self.doc['review']['due'], '2026-01-14')

    def test_summary_preserves_first_attempt_even_after_hints_or_retries(self):
        self.answer('submit', answer='B')
        self.answer('hint')
        self.answer('hint')
        self.answer('submit', answer='A')
        self.answer('pass', 2)
        self.answer('reveal', 2)
        self.answer('draft', 3, 'B')
        item = self.get('/api/daily?history=true')['items'][0]
        self.assertEqual(item['judgments'], ['提示后答对', '已看解析', '草稿'])
        questions = self.get(self.api)['questions']
        self.assertEqual(item['evidence'], [
            dict(first='wrong', attempts=2, hints=2, revealed=False, correct=True,
                 title=questions[0]['title'], lastAt=questions[0]['events'][-1]['at']),
            dict(first='', attempts=0, hints=0, revealed=True, correct=None,
                 title=questions[1]['title'], lastAt=questions[1]['events'][-1]['at']),
            dict(first='', attempts=0, hints=0, revealed=False, correct=None)])
        self.assertEqual(item['answered'], 1)
        self.answer('submit', 2, '4')
        self.answer('submit', 3, 'B')
        item = self.get('/api/daily?history=true')['items'][0]
        self.assertEqual(item['judgments'], ['提示后答对', '解析后答对', '独立答对'])
        self.assertEqual([e['first'] for e in item['evidence']], ['wrong', 'assisted', 'correct'])
        self.assertEqual(item['answered'], 3)

    def test_finished_questions_do_not_complete_reading_or_vanish_when_grading_is_unavailable(self):
        self.send('reading', note='读到这里', offset=570, percent=42, read=False, unfolded=True)
        self.answer('submit', 1, 'A')
        self.answer('hint', 2)
        self.answer('submit', 2, '4')
        self.answer('submit', 3, 'B')
        home = self.get('/api/daily')['resume']
        self.assertFalse(home['read'])
        self.assertTrue(home['done'])
        self.assertEqual(home['percent'], 42)
        path = archive.lesson_path(self.daily, self.doc)
        archive.write_json(path, {**self.pack, 'version': 'wrong'})
        for url in ('/api/daily', '/api/daily?history=true', '/api/daily?q=台阶'):
            item = self.get(url)['items'][0]
            self.assertTrue(item['available'])
            self.assertFalse(item['ready'])
            self.assertEqual(item['evidence'], home['evidence'])
            self.assertEqual(item['judgments'], ['独立答对', '提示后答对', '独立答对'])
        self.assertFalse(self.get(self.api)['questions'])
        self.answer('submit', 2, '4', status=400)
        archive.write_json(path, self.pack)
        reopened = self.get(self.api)
        self.assertEqual(reopened['note'], '读到这里')
        self.assertEqual(reopened['revision'], self.doc['revision'])
        self.assertEqual([len(q['events']) for q in reopened['questions']], [1, 2, 1])

    def test_history_reload_cross_links_and_pure_navigation(self):
        extra = self.source / '文章' / (DAY + '-长桥.md')
        row = f'| {DAY}（加更） | 002 | [一座长桥](文章/{extra.name}) | 数学 | 15 分钟 |'
        (self.source / archive.INDEX).write_text(INDEX + row + '\n', encoding='utf-8')
        new = ARTICLE.replace('001', '002').replace('一段台阶', '一座长桥')
        nav = f'[上一篇]({self.file.name})'
        extra.write_text(new.replace('先数间隔。', nav), encoding='utf-8')
        home = self.get('/api/daily')
        self.assertEqual(home['items'][0]['issue'], '002')
        self.assertEqual(home['short']['issue'], '001')
        self.assertFalse(self.get(self.api+'?issue=001')['related'])
        self.assertEqual(self.get(self.api+'?issue=002')['links'], {self.file.name: '001'})
        self.assertEqual(self.get(self.api+'?issue=002')['navigation'], {'001': dict(date=DAY, issue='001')})
        extra.write_text(new.replace('先数间隔。', nav + '也要数间隔。\n这次两端是否同时计入？'), encoding='utf-8')
        recent = self.get(self.api+'?issue=002')
        older = self.get(self.api+'?issue=001')
        self.assertFalse(recent['related'][0]['backlink'])
        self.assertTrue(older['related'][0]['backlink'])
        self.assertIn('这次两端', older['related'][0]['text'])
        self.assertEqual(older['related'][0]['text'], recent['related'][0]['text'])
        selected = self.get('/api/daily?history=true&q=长桥')['items']
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]['related'], recent['related'])
        extra.write_text('正在归档', encoding='utf-8')
        self.assertFalse(self.get(self.api+'?issue=001')['related'])
        self.assertEqual(self.get('/api/daily')['items'][0]['issue'], '001')

    def test_clip_versions_survive_article_changes_legacy_edits_and_backup(self):
        old = dict(id='legacy', block=2, section='', quote='先数间隔。', thought='')
        clip = dict(old, id='current', version=self.doc['version'], contentVersion=self.doc['contentVersion'])
        request = dict(note='', offset=0, read=False, unfolded=True)
        self.send('reading', 422, **request, clips=[dict(clip, contentVersion='invalid')])
        self.send('reading', **request, clips=[old, clip])
        self.file.write_text(ARTICLE.replace('先数间隔。', '改为数楼层。'), encoding='utf-8')
        self.doc = self.get(self.api)
        self.assertNotEqual(self.doc['contentVersion'], clip['contentVersion'])
        self.assertEqual(self.doc['clips'], [old, clip])
        # 旧客户端可能未传来源版本。编辑想法不能替换或清空当时的版本。
        self.send('reading', **request, clips=[old, dict(old, id='current', thought='核对原文')])
        expected = [old, dict(clip, thought='核对原文')]
        self.assertEqual(self.get(self.api)['clips'], expected)
        backup = self.client.post('/api/backups', json={}).json()
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']})
        self.assertEqual(preview.status_code, 200)
        restored = self.client.post('/api/restore/commit', json=dict(path=backup['path'], generation=self.generation,
                                                                     fingerprint=preview.json()['fingerprint']))
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(self.get(self.api)['clips'], expected)

    def test_reading_position_survives_late_lesson_and_disconnected_clips(self):
        path = archive.lesson_path(self.daily, self.doc)
        path.write_text('{', encoding='utf-8')
        self.doc = self.get(self.api)
        self.assertFalse(self.doc['questions'])
        self.assertFalse(self.get('/api/daily')['items'][0]['ready'])
        clip = dict(id='重点', quote='先数间隔。', thought='隔离笔记关键词', block=2, section='间隔')
        anchor = dict(section='间隔', block=2, ratio=.125)
        note = '长笔记' * 90
        self.send('reading', note=note, offset=1660, anchor=anchor, clips=[clip], unfolded=False, read=False)
        archive.write_json(path, self.pack)
        restored = self.get(self.api)
        self.assertTrue(restored['unfolded'])
        self.assertEqual((restored['offset'], restored['anchor']), (1660, anchor))
        self.assertIsNone(restored['guess'])
        self.assertEqual(len(restored['questions']), 3)
        item = self.get('/api/daily?history=true')['items'][0]
        self.assertTrue(item['ready'])
        self.assertLess(len(item['note']), len(note))
        self.assertNotIn('clips', item)
        self.file.write_text('正在归档', encoding='utf-8')
        disconnected = self.get('/api/daily?history=true&q=隔离笔记关键词')['items'][0]
        self.assertFalse(disconnected['available'])
        self.assertEqual(disconnected['note'], note)
        self.assertEqual(disconnected['clips'], [clip])
        self.assertFalse(self.files())

    def test_legacy_pixel_offset_and_new_records_survive_backup_restore(self):
        db_path, = (self.root / 'stores').glob('*/learndesk.sqlite3')
        old = dict(note='原有笔记', offset=1777, read=False, guess=None, unfolded=True, quizzes={})
        db = sqlite3.connect(db_path)
        try:
            with db:
                db.execute('INSERT INTO daily_readings VALUES(?,?,?,?,?,?)',
                           (self.doc['channel'], DAY, '001', '一段台阶', 3, json.dumps(old)))
        finally:
            db.close()
        self.doc = self.get(self.api)
        self.assertEqual(self.doc['offset'], 1777)
        self.assertIsNone(self.doc['anchor'])
        self.assertEqual(self.doc['clips'], [])
        self.assertEqual(self.doc['note'], '原有笔记')
        self.assertEqual(self.get('/api/daily')['resume']['issue'], '001')
        self.pack['recall'] = '从二楼到五楼呢？'
        archive.write_json(archive.lesson_path(self.daily, self.doc), self.pack)
        self.send('reading', note=old['note'], offset=1840, read=False, unfolded=True, favorite=True,
                  clips=[dict(id='1', quote='先数间隔。', thought='保留想法', block=2)])
        self.send('review', result='effort')
        backup = self.client.post('/api/backups', json={}).json()
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        self.send('reading', note='后来的改动', offset=0, read=True, unfolded=True, clips=[], favorite=False)
        restored = self.client.post('/api/restore/commit', json={'generation': self.generation, 'path': backup['path'],
                                                                  'fingerprint': preview['fingerprint']})
        self.assertEqual(restored.status_code, 200)
        doc = self.get(self.api)
        self.assertEqual((doc['note'], doc['offset'], doc['favorite']), ('原有笔记', 1840, True))
        self.assertEqual(doc['clips'][0]['thought'], '保留想法')
        self.assertEqual(doc['review']['result'], 'effort')
        self.send('review', 400, result='easy')
        self.assertFalse(self.files())

    def test_completed_history_does_not_force_home_to_parse_every_article(self):
        self.pack['recall'] = '如果换一座楼，应该先问什么？'
        archive.write_json(archive.lesson_path(self.daily, self.doc), self.pack)
        self.connect(False)
        with patch('learndesk.daily.now', return_value=DAY + 'T08:00:00+00:00'):
            self.send('reading', note='隔离样本', offset=840, read=True, unfolded=True)
            for number, answer in enumerate(('A', '4', 'B'), 1):
                self.answer('submit', number, answer)
        self.assertEqual(self.doc['review']['due'], '2026-01-09')
        db_path, = (self.root / 'stores').glob('*/learndesk.sqlite3')
        rows = [INDEX]
        db = sqlite3.connect(db_path)
        try:
            with db:
                for number in range(2, 31):
                    issue = f'{number:03d}'
                    name = f'{DAY}-隔离样本{issue}.md'
                    raw = ARTICLE.replace('001', issue).replace('一段台阶', '隔离样本' + issue)
                    (self.source / '文章' / name).write_text(raw, encoding='utf-8')
                    rows.append(f'| {DAY}（加更） | {issue} | [隔离样本{issue}](文章/{name}) | 数学 | 6 分钟 |')
                    path = archive.lesson_path(self.daily, dict(self.doc, issue=issue))
                    archive.write_json(path, dict(self.pack, issue=issue))
                    db.execute('''INSERT INTO daily_readings
                        SELECT channel,day,?,?,revision,data FROM daily_readings WHERE issue='001' ''',
                               (issue, '隔离样本'+issue))
        finally:
            db.close()
        (self.source / archive.INDEX).write_text('\n'.join(rows), encoding='utf-8')
        with patch.object(archive, 'article', wraps=archive.article) as read:
            home = self.get('/api/daily')
            self.assertEqual(home['items'][0]['issue'], '030')
            self.assertNotIn('resume', home)
            self.assertNotIn('short', home)
            self.assertIn('due', home)
            self.assertLessEqual(read.call_count, 2)
            self.assertEqual(len(self.get('/api/daily?history=true')['items']), 30)
            read.reset_mock()
            self.assertEqual(len(self.get('/api/daily?history=true&q=隔离样本012')['items']), 1)
            self.assertEqual(read.call_count, 0)

    def test_switch_to_another_archive_with_missing_issue_cannot_save_stale_edits(self):
        self.send('reading', note='原目录', offset=123, read=False, unfolded=True)
        original = self.source
        self.source = shutil.copytree(original, original.with_name('separate'))
        (self.source / archive.INDEX).write_text(INDEX.replace('001', '002'), encoding='utf-8')
        (self.source / '文章' / self.file.name).write_text(ARTICLE.replace('001', '002'), encoding='utf-8')
        self.connect(False)
        self.send('reading', 409, note='过期修改', offset=456, read=True, unfolded=True)
        self.answer('draft', 2, '9', 409)
        self.assertEqual(self.get(self.api)['note'], '')
        self.source = original
        self.connect(False)
        self.assertEqual(self.get(self.api)['note'], '原目录')

    def test_only_current_article_embedded_local_images_are_served(self):
        folder = self.source / '文章' / '配图'
        folder.mkdir()
        img = Image.new('RGB', (16, 8), 'white')
        img.save(folder/'示意图.png')
        img.save(folder/'未引用.jpg')
        img.save(folder/'实物.jpeg')
        img.save(folder/'静态.webp')
        img.save(folder/'动画.png', save_all=True, append_images=[Image.new('RGB', (16, 8), 'red')], duration=100)
        (folder/'异常.png').write_text('<svg/>', encoding='utf-8')
        body = ('''![正式图片](配图/%E7%A4%BA%E6%84%8F%E5%9B%BE.png)
![文本](配图/异常.png)
![相片](配图/实物.jpeg)
![示意](配图/静态.webp)
![动画](配图/动画.png)
![缺失](配图/缺失.webp)
![站外](https://example.org/example.png)
![越界](配图/%2E%2E/目录.png)
![脚本](配图/不可用.svg)
<!-- ![注释](配图/未引用.jpg) -->''')
        self.file.write_text(ARTICLE.replace('先数间隔。', body), encoding='utf-8')
        images = self.get(self.api)['images']
        self.assertNotIn('配图/缺失.webp', images)
        self.assertNotIn('配图/未引用.jpg', images)
        self.assertNotIn('配图/不可用.svg', images)
        self.assertNotIn('配图/../目录.png', images)
        self.assertNotIn('配图/异常.png', images)
        self.assertNotIn('配图/动画.png', images)
        self.assertNotIn('https://', str(images))
        self.assertEqual(self.client.get(images['配图/实物.jpeg']).headers['content-type'], 'image/jpeg')
        self.assertEqual(self.client.get(images['配图/静态.webp']).headers['content-type'], 'image/webp')
        valid = images['配图/示意图.png']
        response = self.client.get(valid)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['content-type'], 'image/png')
        self.assertEqual(response.content, (folder/'示意图.png').read_bytes())
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.client.get(valid.split('name=')[0]+'name=配图/异常.png').status_code, 404)
        with patch('learndesk.daily_media.MAX_BYTES', 8):
            self.assertFalse(self.get(self.api)['images'])
            self.assertEqual(self.client.get(valid).status_code, 404)
        for changed in (valid.replace(self.doc['channel'], '0'*64), valid.replace('issue=001', 'issue=003'),
                        valid.split('name=')[0]+'name=配图/未引用.jpg'):
            self.assertEqual(self.client.get(changed).status_code, 404)
        self.file.write_text(ARTICLE, encoding='utf-8')
        self.assertEqual(self.client.get(valid).status_code, 404)
        self.assertEqual(self.get(self.api)['images'], {})
