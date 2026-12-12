"""课件变化、不同学习模式和本地存储的集成验证。"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from fastapi.testclient import TestClient
from learndesk.app import create_app
from scripts.studio_records import converted, write_package


def course():
    return {
        'id': 'logic', 'subject': '推理', 'title': '证据与结论',
        'units': [{'id': 'unit', 'title': '事实', 'lessons': [
            {'id': 'one', 'title': '看见了什么', 'lab': True,
             'resources': [
                 {'kind': 'video', 'id': source, 'title': source, 'url': 'https://example.org/' + source}
                 for source in ('main', 'other')
             ] + [{'kind': 'pdf', 'id': 'slides', 'title': '讲义', 'page': 18, 'file': 'materials/deck.pdf'}],
             'questions': [{'id': 'q', 'title': '迟到的原因是什么？', 'reference': '证据不足'}]},
            {'id': 'two', 'title': '如何验证'},
        ]}],
    }


class ClassroomTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = create_app(self.root / 'data')
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.gen = self.get('/bootstrap')['generation']
        self.lesson = dict(course_id='logic', lesson_id='one', revision=0)

    def get(self, url):
        r = self.client.get('/api' + url)
        self.assertEqual(r.status_code, 200, r.text[:300])
        return r.json()

    def post(self, url, data=None, status=200, generation=True):
        body = dict(generation=self.gen) if generation else {}
        r = self.client.post('/api' + url, json={**body, **(data or {})})
        self.assertEqual(r.status_code, status, r.text[:500])
        return r.json()

    def write(self, url, **data):
        r = self.post(url, {**self.lesson, **data})
        self.lesson['revision'] = r['revision']
        return r

    def archive(self, item=None, extra=None, corrupt=False):
        package = self.root / 'bundle.learncourse'
        files = {'course.json': json.dumps(item or course()).encode(), 'materials/deck.pdf': b'%PDF-sample'}
        if b'materials/deck.pdf' not in files['course.json']:
            files.pop('materials/deck.pdf')
        files.update(extra or {})
        with ZipFile(package, 'w') as z:
            for name, data in files.items():
                z.writestr(name, data)
            digests = {name: sha256(data).hexdigest() for name, data in files.items()}
            if corrupt:
                digests['course.json'] = '0' * 64
            z.writestr('manifest.json', json.dumps({'format': 'learndesk-course', 'version': 1, 'files': digests}))
        return {'path': str(package)}

    def install(self, data=None):
        path = self.archive(data)
        preview = self.post('/course-packages/preview', path)
        result = self.post('/course-packages/commit', {**path, 'fingerprint': preview['fingerprint'],
                                                       'expected_revision': preview['revision']})
        return preview, result

    def test_backup_list_uses_the_original_timestamp(self):
        saved = self.client.post('/api/backups', json={}).json()
        items = self.client.get('/api/backups').json()
        entry = next(item for item in items if item['path'] == saved['path'])
        self.assertEqual(entry['created_at'], saved['created_at'])
        self.assertEqual(entry['label'], '手动备份')
        self.assertEqual(entry['bytes'], saved['bytes'])

    def test_restore_does_not_reuse_assistant_consent(self):
        store = self.app.state.store
        engine = self.app.state.workbench.bridge
        engine.enabled = True
        with store.transaction() as db:
            store.set_meta(db, 'reading_assistant_consent', 'historical-consent')
        backup = self.client.post('/api/backups', json={}).json()
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        result = self.client.post('/api/restore/commit', json={'generation': store.generation(),
                                  'path': backup['path'], 'fingerprint': preview['fingerprint']})
        self.assertTrue(result.is_success, result.text[:120])
        self.assertFalse(engine.enabled)
        with store.read() as db:
            self.assertFalse(store.meta(db, 'reading_assistant_consent'))

    def test_empty_install_repeat_progress_and_revision(self):
        self.assertFalse(self.get('/bootstrap')['banks'])
        self.assertFalse(self.get('/courses')['courses'])
        preview, result = self.install()
        self.assertTrue(result['changed'])
        self.assertEqual(preview['added'], ['one', 'two'])
        self.assertFalse(self.install()[1]['changed'])
        data = self.get('/lessons/logic/one')
        keys = data['resource_keys']
        self.write('/lessons/progress', resource_id='main', seconds=756)
        self.write('/lessons/progress', resource_id='other', seconds=92)
        self.write('/lessons/progress', resource_id='slides', page=21)
        self.write('/lessons/notes', resource_id='main', seconds=756, handout_id='slides',
                   page=21, body='补一条可核对的观察')
        self.write('/lesson-practice', question_id='q', answer={'text': '无法确定'}, action='draft')
        self.post('/lessons/progress', {**self.lesson, 'revision': 0, 'done': True}, 409)
        self.write('/labs', result='对照了两条记录', completed=True)
        original = course()
        original['version'] = 2
        original['units'][0]['lessons'].reverse()
        original['units'][0]['lessons'][1]['title'] = '事实核对'
        changed, _ = self.install(original)
        self.assertEqual(changed['changed'], ['one'])
        self.assertEqual(changed['moved'], ['one', 'two'])
        self.assertEqual(changed['items'][0]['status'], 'moved')
        data = self.get('/lessons/logic/one')
        state = data['record']
        self.assertEqual(state['positions'], {keys['main']: 756, keys['other']: 92})
        self.assertEqual(data['lesson']['resources'][2]['page'], 18)
        self.assertEqual(state['bookmarks'][keys['slides']], 21)
        self.assertEqual(state['notes'][0]['resource_id_key'], keys['main'])
        self.assertEqual(state['practice']['q']['answer']['text'], '无法确定')
        self.assertTrue(state['lab']['completed'])
        self.assertFalse(state['done'])
        item = self.write('/lesson-practice', question_id='q', answer={'text': '无法确定'}, action='submit')
        self.assertIsNone(item['practice']['q']['mastery'])
        self.assertTrue(item['practice']['q']['review'])
        self.write('/lesson-practice', question_id='q', action='rate', mastery='mastered')
        self.write('/lesson-practice', question_id='q', action='repeat')
        self.assertEqual(self.get('/lesson-practice/history?course_id=logic&lesson_id=one')[0]['mastery'], 'mastered')
        original['version'] = 3
        original['units'][0]['lessons'].pop()
        self.assertEqual(self.install(original)[0]['removed'], ['one'])
        self.assertEqual(self.get('/courses')['records'][0]['notes'][0]['page'], 21)
        self.assertEqual(len(self.get('/courses')['courses']), 1)

    def test_invalid_course_data_is_not_applied(self):
        for extra in ('../escape.txt', 'materials/unsafe.exe', 'lessons/CON.txt', 'course.JSON'):
            self.post('/course-packages/preview', self.archive(extra={extra: b'data'}), 400)
        self.post('/course-packages/preview', self.archive(corrupt=True), 400)
        bad = course()
        bad['units'][0]['lessons'][0]['bank_ids'] = ['local']
        self.post('/course-packages/preview', self.archive(bad), 400)
        self.assertEqual(self.get('/courses')['courses'], [])
        self.assertFalse((self.root / 'escape.txt').exists())

    def test_update_on_modified_course_and_stale_preview(self):
        self.install()
        data = course()
        data['units'][0]['lessons'][0]['resources'] = []
        self.post('/courses', {'course': data, 'subject_id': self.get('/subjects')[0]['id'], 'expected_revision': 1})
        update = course()
        update['version'] = 2
        path = self.archive(update)
        preview = self.post('/course-packages/preview', path)
        self.assertTrue(preview['conflict'])
        payload = {**path, 'expected_revision': 2, 'fingerprint': preview['fingerprint']}
        self.post('/course-packages/commit', payload, 409)
        update['title'] = '内容变更'
        self.archive(update)
        self.post('/course-packages/commit', dict(payload, replace_edited=True), 409)
        self.assertEqual(self.get('/courses')['courses'][0]['revision'], 2)

    def test_bank_deletion_rechecks_active_and_archived_lessons(self):
        bank = self.post('/banks', {'title': '练习集'})
        q = self.post('/questions', {'question': {'bank_id': bank['id'], 'title': '观察到了什么？', 'reference': '灯灭了'}})
        url = '/banks/' + bank['id'] + '/delete'
        initial = self.get(url + '-preview')
        self.assertTrue(initial['can_delete'])
        sub = self.post('/subjects', {'title': '推理'})
        c = course()
        lesson = c['units'][0]['lessons'][0]
        for revision, binding in enumerate(({'bank_ids': [bank['id']]}, {'question_ids': [q['id']]}, {})):
            lesson.update(resources=[], bank_ids=[], question_ids=[])
            lesson.update(binding)
            self.post('/courses', {'course': c, 'subject_id': sub['id'], 'expected_revision': revision,
                                   'archived': revision == 1})
            check = self.get(url + '-preview')
            self.assertEqual(check['can_delete'], not binding)
            if binding:
                self.assertIn('解除绑定', check['reason'])
                self.post(url, {'confirmation_title': bank['title'], 'state_token': initial['state_token']}, status=400)
        self.post(url, {'confirmation_title': bank['title'], 'state_token': check['state_token']})
        self.assertEqual(self.get('/bootstrap')['banks'], [])
        backup = self.post('/backups', generation=False)
        preview = self.post('/restore/preview', {'path': backup['path']}, generation=False)
        self.post('/restore/commit', {'path': backup['path'], 'fingerprint': preview['fingerprint']})
        self.assertFalse(self.get('/bootstrap')['banks'])
        self.gen = self.get('/bootstrap')['generation']
        self.assertTrue(self.post('/banks', {'title': '另一门课'})['id'])

    def test_old_studio_logs_keep_notes_and_bind_by_original_question(self):
        current = course()
        questions = current['units'][0]['lessons'][0]['questions']
        questions.append(dict(id='transfer-one', title='什么信息还需核对？', reference='核对地点和时间'))
        original = [dict(id='previous', unit=1, legacySession=1),
                    dict(id='one', unit=1, legacySession=2, transfer=questions[1]['title'], resource='source'),
                    dict(id='two', unit=1, legacySession=3)]
        state = dict(lastLesson='one', saved=['source'], wrong=['1:0'], shortDone=['one'],
                     tasks={'1': [2]}, notes={'1': '原来的记录'}, lessonWrong=['two'],
                     lessonDrafts={'one': '大概是天气', 'two': '我还没有想好'})
        self.install(current)
        for index, draft in enumerate(('大概是天气', '还要核对时间')):
            state['lessonDrafts']['one'] = draft
            path = self.root / f'archive-{index}.deskpack'
            write_package(path, converted(current, original, state))
            payload = dict(path=str(path))
            pending = self.post('/migration/preview', payload)
            payload['fingerprint'] = pending['fingerprint']
            self.assertFalse(self.post('/migration/commit', payload)['existing'])
            self.assertTrue(self.post('/migration/commit', payload)['existing'])
        first, second = (self.get('/lessons/logic/' + key)['record'] for key in ('one', 'two'))
        self.assertTrue(first['done'])
        self.assertNotIn('q', first['practice'])
        self.assertEqual(first['practice']['transfer-one']['answer']['text'], '大概是天气')
        bodies = '\n'.join(n['body'] for n in first['notes'])
        for text in ('原来的记录', '1:0', 'source', '还要核对时间', '任务索引'):
            self.assertIn(text, bodies)
        self.assertEqual({}, second['practice'])
        self.assertIn('复习标记', str(second['notes']))
        self.assertIn('还没有想好', str(second['notes']))
        for missing in (dict(lastLesson='absent'), dict(notes={'3': '未匹配'}), dict(saved=['other'])):
            with self.assertRaises(ValueError):
                converted(current, original, {**state, **missing})

    def test_local_bank_draft_is_independent(self):
        bank = self.post('/banks', {'title': '表达练习'})
        q = self.post('/questions', {'question': {'bank_id': bank['id'], 'title': '多少条证据？', 'reference': '两条'}})
        progress = self.get('/banks/' + bank['id'])['progress']
        self.post('/drafts', {'question_id': q['id'], 'revision': 1, 'answer': {'text': '课堂之外'}})
        before = self.get('/banks/' + bank['id'])
        sub = self.post('/subjects', {'title': '研究方法'})
        c = deepcopy(course())
        lesson = c['units'][0]['lessons'][0]
        lesson.update(resources=[], bank_ids=[bank['id']])
        self.post('/courses', {'course': c, 'subject_id': sub['id'], 'expected_revision': 0})
        key = 'bank:' + q['id']
        self.write('/lesson-practice', action='submit', question_id=key, answer={'text': '课堂之内'})
        after = self.get('/banks/' + bank['id'])
        self.assertNotEqual(progress, after['progress'])
        self.assertEqual(after['progress'], before['progress'])
        self.assertEqual(after['session'], before['session'])

    def test_attachment_backup_and_stale_window(self):
        self.install()
        self.write('/lessons/notes', body='新笔记')
        backup = self.post('/backups', generation=False)
        preview = self.post('/restore/preview', {'path': backup['path']}, generation=False)
        self.post('/restore/commit', {'fingerprint': preview['fingerprint'], 'path': backup['path']})
        self.assertNotEqual(self.gen, self.get('/bootstrap')['generation'])
        self.assertEqual(self.get('/lessons/logic/one')['record']['notes'][0]['body'], '新笔记')
        self.assertIn(self.client.post('/api/lessons/notes', json={**self.lesson, 'body': '过期窗口',
                                                                   'generation': self.gen}).status_code, (400, 409))


if __name__ == '__main__':
    unittest.main()
