"""在独立空库中验证跨窗口保存、回执重放、考试时限和旧版草稿。"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from fastapi.testclient import TestClient

from learndesk import exams
from learndesk.app import create_app
from learndesk.backup import Backups
from learndesk.store import Store, atomic_json, now, uid


class AnswerConflictTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        app = create_app(self.root)
        self.store = app.state.store
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.generation = self.store.generation()
        self.bank = self.post('/banks', {'title': '练习与考试'})['id']
        self.questions = [self.post('/questions', {'question': {
            'bank_id': self.bank, 'chapter': '辨析', 'title': f'题目{i}', 'reference': '交卷后才能查看',
        }})['id'] for i in range(3)]
        self.qid = self.questions[0]

    def get(self, path):
        response = self.client.get('/api' + path)
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.json()

    def post(self, path, data, status=200):
        response = self.client.post('/api' + path, json={'generation': self.generation, **data})
        self.assertEqual(response.status_code, status, response.text[:300])
        return response.json()

    def draft(self, text, base=0, **extra):
        return {'question_id': self.qid, 'answer': {'text': text}, 'expected_revision': base,
                'revision': base + 1, **extra}

    def start(self):
        paper = self.post('/exams', {'request_id': uid(), 'config': {
            'bank_id': self.bank, 'chapters': ['辨析'], 'question_types': ['short_answer'], 'count': 3,
        }})
        self.exam_id = paper['id']
        self.exam = '/exams/' + self.exam_id
        self.assertEqual(self.get('/exams/active'), {'generation': self.generation, 'exam': None})
        self.post(self.exam + '/start', {})

    def preview_backup(self):
        path = self.post('/backups', {})['path']
        preview = self.client.post('/api/restore/preview', json={'path': path})
        self.assertEqual(preview.status_code, 200)
        return {'path': path, 'fingerprint': preview.json()['fingerprint']}

    def test_restore_after_preview_preserves_a_new_examination(self):
        request = self.preview_backup()
        self.start()
        self.post(self.exam + '/draft', self.draft('刚刚填写的内容'))
        started = self.get(self.exam)
        with patch.object(self.client.app.state.jobs, 'cancel_all') as cancel:
            blocked = self.post('/restore/commit', request, 400)
            self.assertIn('考试仍在计时', blocked['detail'])
            cancel.assert_not_called()
        self.assertEqual(self.store.generation(), self.generation)
        self.assertEqual(len(self.get('/backups')), 1)
        after = self.get(self.exam)
        self.assertEqual(after['deadline'], started['deadline'])
        self.assertEqual(after['items'], started['items'])
        self.assertEqual(after['status'], 'active')
        self.post(self.exam + '/submit', {})
        self.post('/restore/commit', request)
        self.assertNotEqual(self.store.generation(), self.generation)

    def test_backup_journal_and_database_share_the_same_snapshot(self):
        self.post('/drafts', self.draft('快照时的作答'))
        writes = []

        def after_snapshot(**_):
            if not writes:
                writes.append(self.post('/drafts', self.draft('压缩时的新作答', 1)))

        result = Backups(self.store, self.client.app.state.jobs).create(progress=after_snapshot)
        self.assertEqual(writes[0]['revision'], 2)
        with zipfile.ZipFile(result['path']) as bundle:
            saved = json.loads(bundle.read('journal/' + self.qid + '.json'))
        self.assertEqual((saved['revision'], saved['answer']['text']), (1, '快照时的作答'))
        preview = self.client.post('/api/restore/preview', json={'path': result['path']}).json()
        self.post('/restore/commit', {'path': result['path'], 'fingerprint': preview['fingerprint']})
        progress = self.get('/banks/' + self.bank)['progress'][self.qid]
        self.assertEqual((progress['revision'], progress['draft']['text']), (1, '快照时的作答'))

    def test_inflight_exam_start_during_restore_and_timeout(self):
        from learndesk.exam_models import ExamAction

        request = self.preview_backup()
        paper = self.post('/exams', {'request_id': uid(), 'config': {
            'bank_id': self.bank, 'chapters': ['辨析'], 'question_types': ['short_answer'], 'count': 1}})
        # 模拟此前已进入服务、等到取消后台任务时才拿到写锁的开考请求。
        def start_after_check():
            exams.start(self.store, paper['id'], ExamAction(generation=self.generation))

        with patch.object(self.client.app.state.jobs, 'cancel_all', side_effect=start_after_check):
            self.assertIn('考试仍在计时', self.post('/restore/commit', request, 400)['detail'])
        self.assertEqual(self.store.generation(), self.generation)
        self.assertEqual(self.get('/exams/active')['exam']['id'], paper['id'])
        with self.store.transaction(self.generation) as db:
            active = exams._round(db, paper['id'])
            active['deadline'] = now()
            exams._put_round(db, active)
        self.post('/restore/commit', request)
        self.assertNotEqual(self.store.generation(), self.generation)

    def test_conflicting_drafts_and_concurrent_writers(self):
        self.start()
        for is_exam in (False, True):
            path = self.exam + '/draft' if is_exam else '/drafts'
            field = 'answer' if is_exam else 'draft'
            prefix = 'exam-' + self.exam_id + '-' if is_exam else ''
            journal = self.store.directory / 'journal' / (prefix + self.qid + '.json')

            def saved(qid):
                if is_exam:
                    return self.get(self.exam)['items'][qid]
                return self.get('/banks/' + self.bank)['progress'][qid]

            with self.subTest(path=path):
                first = self.draft('甲')
                self.post(path, first)
                original = journal.read_bytes()
                changed = {'flagged': True} if is_exam else {'peeked': True}
                for other in (self.draft('乙'), self.draft('乙', revision=15), {**first, **changed}):
                    self.post(path, other, 409)
                self.post(path, first)
                self.post(path, {**first, 'revision': 12})
                self.assertEqual(journal.read_bytes(), original)
                self.assertEqual(saved(self.qid)['revision'], 1)
                self.assertEqual(saved(self.qid)[field]['text'], '甲')
                self.post(path, self.draft('乙已核对', 1))
                self.post(path, {**first, 'generation': uid()}, 400)
                self.assertEqual(saved(self.qid)[field]['text'], '乙已核对')
                legacy = {'question_id': self.questions[1], 'revision': 4, 'answer': {'text': '旧版'}}
                self.post(path, legacy)
                self.post(path, {**legacy, 'revision': 3, 'answer': {'text': '过时'}}, 409)

                def race(text):
                    body = self.draft(text, question_id=self.questions[2], generation=self.generation)
                    result = self.client.post('/api' + path, json=body)
                    return result.status_code, text

                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = sorted(pool.map(race, ['并发甲', '并发乙']))
                self.assertEqual([code for code, _ in results], [200, 409])
                self.assertEqual(saved(self.questions[2])[field]['text'], results[0][1])

    def test_exam_status_heartbeat_and_deadline(self):
        self.start()
        self.assertEqual(self.get('/exams/active'), {
            'generation': self.generation, 'exam': {'id': self.exam_id, 'bank_id': self.bank},
        })
        path = self.exam + '/draft'
        result = self.post(path, self.draft('确认的答案'))
        self.assertEqual(result['items'][self.qid]['question_snapshot']['reference'], '')
        self.post(self.exam + '/position', {'index': 2})
        result = self.post(path, self.draft('旧窗口的答案', timing_only=True, flagged=True, active_ms=200))
        item = result['items'][self.qid]
        self.assertEqual(result['index'], 2)
        self.assertEqual((item['answer']['text'], item['revision'], item['flagged']), ('确认的答案', 1, False))
        self.assertGreater(item['active_ms'], 0)
        with self.store.transaction(self.generation) as db:
            paper = exams._round(db, self.exam_id)
            paper['deadline'] = now()
            exams._put_round(db, paper)
        self.assertEqual(self.get('/exams/active'), {'generation': self.generation, 'exam': None})
        sealed = self.get(self.exam)
        self.assertEqual((sealed['finish_reason'], sealed['finished_at']), ('timeout', sealed['deadline']))
        self.post(path, self.draft('迟到的草稿', 1))
        self.assertEqual(self.get(self.exam)['items'][self.qid]['answer']['text'], '确认的答案')
        self.assertEqual(self.get(self.exam + '/recovery/' + self.qid)['answer']['text'], '迟到的草稿')

    def test_review_versions_protect_answers_and_oral_notes(self):
        for method in ('written', 'oral'):
            review = self.post('/reviews', dict(bank_id=self.bank, method=method, chapters=['辨析']))
            url = '/reviews/' + review['id']
            oral = method == 'oral'
            def content(value):
                return dict(answer={}, note=value) if oral else dict(answer={'text': value})
            first = dict(question_id=self.qid, revision=1, expected_revision=0, **content('先核对条件'))
            saved = self.post(url + '/draft', first)
            self.assertEqual(self.post(url + '/draft', first), saved)
            self.post(url + '/draft', {**first, **content('另一个窗口')}, 409)
            self.post(url + '/draft', {**first, 'revision': 12, **content('更晚的输入')}, 409)
            if oral:
                self.post(url + '/reveal', dict(question_id=self.qid))
                self.post(url + '/rating', dict(question_id=self.qid, expected_revision=0, note='旧', mastery='familiar'), 409)
            else:
                self.post(url + '/submit', dict(question_id=self.qid, revision=1,
                          submission_id=uid(), answer={'text': '提交与所存草稿不同'}), 409)
            fresh = self.get('/reviews/' + self.bank)[0]['items'][self.qid]
            self.assertEqual(fresh['note'] if oral else fresh['draft']['text'], '先核对条件')
            self.post(url + '/draft', {**first, 'revision': 2, 'expected_revision': 1, **content('已核对')})

    def test_another_round_closes_old_drafts_without_writing_into_new_round(self):
        config = dict(bank_id=self.bank, method='oral', chapters=['辨析'])
        first = self.post('/reviews', config)
        url = '/reviews/' + first['id']
        item = dict(question_id=self.qid, revision=1, expected_revision=0, answer={}, note='旧轮次原稿')
        self.post(url + '/draft', item)
        current = self.post('/reviews', config)
        self.post(url + '/draft', {**item, 'revision': 2, 'expected_revision': 1, 'note': '尚未保存的输入'}, 409)
        rounds = {row['id']: row for row in self.get('/reviews/' + self.bank)}
        self.assertEqual(rounds[first['id']]['status'], 'abandoned')
        self.assertEqual(rounds[first['id']]['items'][self.qid]['note'], '旧轮次原稿')
        self.assertEqual(rounds[current['id']]['items'][self.qid]['note'], '')

    def test_damaged_journal_does_not_copy_private_answers_to_home(self):
        path = self.store.directory / 'journal' / 'damaged.json'
        raw = self.draft('未公开的个人答案', generation=self.generation)
        raw['answer']['text'] = ['未公开的个人答案']
        atomic_json(path, raw)
        before = path.read_bytes()
        Store(self.root)
        notice = self.get('/bootstrap')['notice']
        self.assertIn('保留', notice)
        self.assertNotIn('未公开的个人答案', notice)
        self.assertEqual(path.read_bytes(), before)

    def test_practice_submit_repeat_and_recovery(self):
        self.post('/drafts', self.draft('原稿'))
        submission = self.draft('原稿', 1, revision=1, submission_id=uid())
        self.post('/attempts', {**submission, 'answer': {'text': '不同答案'}}, 409)
        self.post('/attempts', {**submission, 'expected_revision': 0}, 409)
        self.post('/attempts', submission)
        self.post('/attempts', submission)
        self.assertEqual(len(self.get('/attempts?question_id=' + self.qid)), 1)
        self.post('/drafts', self.draft('原稿'), 409)
        self.post('/repeat', {'ids': [self.qid]})
        self.post('/drafts', self.draft('重练前的输入', 1, revision=9), 409)
        other = self.questions[1]
        atomic_json(self.store.directory / 'journal' / (other + '.json'),
                    self.draft('待恢复', question_id=other, generation=self.generation))
        for _ in range(2):
            reopened = Store(self.root)
            records = reopened.bank_data(self.bank)['progress']
            self.assertEqual(records[self.qid]['draft']['text'], '')
            self.assertEqual((records[other]['draft']['text'], records[other]['revision']), ('待恢复', 1))
            with reopened.read() as db:
                self.assertFalse(reopened.meta(db, 'recovery_notice'))
        native = self.store.directory / 'journal' / ('native-' + other + '.json')
        atomic_json(native, self.draft('未收到回执的另一份作答', question_id=other, generation=self.generation))
        before = native.read_bytes()
        reopened = Store(self.root)
        self.assertEqual(reopened.bank_data(self.bank)['progress'][other]['draft']['text'], '待恢复')
        self.assertEqual(native.read_bytes(), before)
        with reopened.read() as db:
            self.assertIn('未覆盖作答', reopened.meta(db, 'recovery_notice'))
