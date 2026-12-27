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

    def test_revisit_keeps_the_original_lesson_and_page_until_explicit_resume(self):
        self.install()
        self.write('/lessons/progress', resource_id='main', seconds=42, tab='notes')
        before = self.write('/lessons/progress', resource_id='slides', page=18, page_only=True)
        second = dict(course_id='logic', lesson_id='two')
        self.post('/lessons/progress', dict(**second, revision=0, tab='guide'))
        self.write('/lessons/progress', resource_id='other', seconds=7, tab='guide', active=False)
        self.write('/lessons/progress', resource_id='slides', page=5, active=False)
        self.write('/lessons/notes', body='回看时想到的条件', resource_id='other', seconds=7,
                   handout_id='slides', page=5, active=False)
        self.write('/lesson-practice', question_id='q', action='draft', answer={'text': '再观察两次'}, active=False)
        result = self.write('/labs', result='保存本次观察', active=False)
        for field in ('positions', 'source', 'handout', 'pages', 'cursor', 'tab'):
            self.assertEqual(result.get(field), before.get(field), field)
        self.assertEqual(result['bookmarks'][before['handout']], 5)
        self.assertEqual(result['notes'][0]['body'], '回看时想到的条件')
        self.assertEqual(result['practice']['q']['answer']['text'], '再观察两次')
        self.assertEqual(self.get('/courses')['active'], second)
        new = self.write('/lessons/progress', resource_id='other', seconds=7, tab='guide', active=True)
        self.assertEqual(new['positions'][new['source']], 7)
        self.assertEqual(self.get('/courses')['active']['lesson_id'], 'one')

    def test_restore_scope_for_shelf_and_display_preferences(self):
        saved = {'learndesk.shelf.markers': {'alpha': ['favorite']},
                 'learndesk.reading.layouts': [{'name': '旧书', 'settings': {'mode': 'single'}}]}
        self.post('/preferences', {'items': saved})
        backup = self.post('/backups', generation=False)
        later = {'learndesk.shelf.markers': {'beta': ['later']}, 'learndesk.reading.display': {'clock': True}}
        self.post('/preferences', {'items': later})
        preview = self.post('/restore/preview', {'path': backup['path']}, generation=False)
        result = self.post('/restore/commit', {'path': backup['path'], 'fingerprint': preview['fingerprint']})
        self.assertNotEqual(self.gen, result['generation'])
        self.post('/preferences', {'items': later}, status=400)
        self.post('/preferences', {'items': later}, status=400, generation=False)
        self.assertEqual(self.get('/preferences'), {'generation': result['generation'], 'items': saved})

    def test_course_builder_rejects_local_only_links_before_creating_a_package(self):
        from scripts.course_pack import build
        output = self.root / 'example.learncourse'
        for fields in ({'resources': [{'kind': 'video', 'ref': 'current'}]},
                       {'bank_ids': ['bank']}, {'question_ids': ['only-here']}):
            item = course()
            item['units'][0]['lessons'][0].update(fields)
            (self.root / 'course.json').write_text(json.dumps(item), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '本机题库、资料或教材'):
                build(self.root, output)
            self.assertFalse(output.exists())

    def test_home_returns_only_the_latest_visible_material_actually_opened(self):
        def last():
            return self.get('/courses')['last_material']

        def read(item, page):
            path = '/workbench/materials/' + item['id'] + '/reading'
            self.post(path, dict(version=self.get(path)['version'], page=page, zoom=1, scroll=72))

        samples = Path(__file__).resolve().parents[1] / 'examples/evidence/materials'
        pdf = self.post('/materials', dict(kind='document', title='阅读资料', path=str(samples / 'handout.pdf')))
        text = self.post('/materials', dict(kind='note', title='我的疑问', body='仅存在于笔记正文'))
        video = self.post('/materials', dict(kind='video', title='短片', path=str(samples / 'evidence.webm')))
        self.assertIsNone(last())
        read(pdf, 7)
        self.assertEqual(last(), dict(id=pdf['id'], title='阅读资料', kind='document', page=7, seconds=None))
        read(text, 1)
        self.assertEqual(last(), dict(id=text['id'], title='我的疑问', kind='note', page=None, seconds=None))
        self.post('/materials/' + video['id'] + '/progress', dict(position=31, duration=120))
        self.assertEqual(last(), dict(id=video['id'], title='短片', kind='video', seconds=31, page=None))
        book = self.root / '课堂读物.txt'
        book.write_text('第一章 观察\n' + '先说说观察到了什么。\n' * 70, encoding='utf-8')
        imported = self.post('/books/import', dict(items=[dict(path=str(book), encoding='utf-8',
            sha256=sha256(book.read_bytes()).hexdigest())]))['items'][0]
        self.assertEqual(imported['status'], 'imported')
        self.assertEqual(last()['id'], video['id'])
        self.post('/books/' + imported['book']['id'] + '/open')
        self.assertEqual(last()['id'], imported['book']['id'])
        self.post('/books/remove', dict(book_ids=[imported['book']['id']]))
        self.assertEqual(last()['id'], video['id'])
        for item in [video, text, pdf]:
            self.assertEqual(last()['id'], item['id'])
            self.post('/materials/' + item['id'] + '/remove')
        self.assertIsNone(last())
        self.assertEqual(self.get('/courses')['records'], [])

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

    def test_draft_and_edited_notes_keep_the_original_resource_after_replacement(self):
        self.install()
        keys = self.get('/lessons/logic/one')['resource_keys']
        anchor = dict(id='note-1', resource_id='main', seconds=42, handout_id='slides', page=19)
        self.write('/lessons/progress', note_draft='先记位置', note_draft_anchor=anchor)
        self.write('/lessons/progress', resource_id='main', seconds=89)
        reopened = self.get('/lessons/logic/one')['record']
        self.assertEqual(reopened['note_draft_anchor']['seconds'], 42)
        self.assertEqual(reopened['note_draft_anchor']['handout_kind'], 'pdf')
        self.assertEqual(reopened['note_draft_anchor']['handout_id_key'], keys['slides'])
        saved = self.write('/lessons/notes', **anchor, body='整理后的文字')
        self.assertNotIn('note_draft_anchor', saved)
        self.assertFalse(saved['note_draft'])
        self.write('/lessons/progress', note_draft='修改原笔记', note_draft_anchor=anchor)
        replacement = course()
        replacement['version'] = 2
        replacement['units'][0]['lessons'][0]['resources'][0]['url'] = 'https://example.org/new'
        self.install(replacement)
        current = self.get('/lessons/logic/one')['resource_keys']
        self.assertNotEqual(current['main'], keys['main'])
        self.assertEqual(self.get('/courses')['records'][0]['resource_keys'], current)
        saved = self.write('/lessons/notes', **{**anchor, 'seconds': 89}, body='修改原笔记')
        self.assertEqual(len(saved['notes']), 1)
        self.assertEqual(saved['notes'][0]['body'], '修改原笔记')
        self.assertEqual(saved['notes'][0]['resource_id_key'], keys['main'])
        self.assertEqual(saved['notes'][0]['seconds'], 42)
        self.assertEqual(saved['notes'][0]['page'], 19)

    def test_unbound_draft_and_stale_or_invalid_anchor(self):
        self.install()
        state = self.write('/lessons/progress', note_draft='旧版草稿')
        self.assertNotIn('note_draft_anchor', state)
        anchor = dict(id='note-2', resource_id='main', seconds=12)
        self.post('/lessons/progress', {**self.lesson, 'revision': 0, 'note_draft': '冲突',
                                       'note_draft_anchor': anchor}, 409)
        self.post('/lessons/progress', {**self.lesson, 'note_draft': '错位',
                                       'note_draft_anchor': dict(anchor, resource_id='slides')}, 400)
        self.assertEqual(self.get('/lessons/logic/one')['record']['note_draft'], '旧版草稿')
        self.write('/lessons/progress', note_draft='新草稿', note_draft_anchor=anchor)
        cleared = self.write('/lessons/progress', note_draft='')
        self.assertNotIn('note_draft_anchor', cleared)

    def test_switching_to_suggested_pages_preserves_the_personal_reading_position(self):
        data = course()
        data['units'][0]['lessons'][0]['resources'].append(
            dict(id='summary', kind='text', title='笔记提纲', text='先验证，后解释'))
        self.install(data)
        keys = self.get('/lessons/logic/one')['resource_keys']
        self.write('/lessons/progress', resource_id='slides', page=19)
        self.write('/lessons/progress', resource_id='slides', page=23, page_only=True)
        self.write('/lessons/progress', resource_id='summary', page=137, page_only=True)
        selected = self.write('/lessons/progress', resource_id='slides', page_only=True)
        self.assertEqual(selected['handout'], keys['slides'])
        self.assertEqual(selected['bookmarks'], {keys['slides']: 19})
        self.assertEqual(selected['pages'], {keys['slides']: 23, keys['summary']: 137})

    def test_classroom_help_and_attempts_are_distinct_from_grading_and_personal_pages(self):
        data = course()
        lesson = data['units'][0]['lessons'][0]
        lesson['hints'] = ['先核实时间', '再核实地点']
        lesson['questions'].append(dict(id='judge', title='单凭迟到能确定原因吗？',
                                        question_type='true_false', correct=['false']))
        self.install(data)
        keys = self.get('/lessons/logic/one')['resource_keys']
        self.write('/lessons/progress', resource_id='main', seconds=13)
        self.write('/lessons/progress', resource_id='slides', page=21)
        args = dict(question_id='judge')
        self.write('/lesson-practice', **args, action='draft', answer={'choices': ['true']})
        self.write('/lesson-practice', **args, action='hint')
        self.write('/lesson-practice', **args, action='hint')
        self.post('/lesson-practice', {**self.lesson, **args, 'action': 'hint'}, 400)
        self.post('/lesson-practice', {**self.lesson, **args, 'action': 'repeat'}, 400)
        state = self.write('/lesson-practice', **args, action='reference')
        draft = state['practice']['judge']
        self.assertEqual(draft['answer']['choices'], ['true'])
        self.assertNotIn('mastery', draft)
        self.assertEqual(self.get('/lesson-practice/history?course_id=logic&lesson_id=one'), [])
        anchor = dict(resource_id='main', seconds=17, handout_id='slides', page=18)
        result = self.write('/lesson-practice', **args, action='submit',
                            position=anchor, answer={'choices': ['false']})
        item = result['practice']['judge']
        self.assertTrue(item['correct'])
        self.assertEqual(item['hint_count'], 2)
        self.assertTrue(item['viewed_reference'])
        self.assertTrue(item['review'])
        self.assertNotEqual(item['mastery'], 'mastered')
        self.assertFalse(item['self_rated'])
        self.assertEqual(item['attempt_number'], 1)
        self.assertEqual(item['seconds'], 17)
        self.assertEqual(item['bookmarks'][keys['slides']], 18)
        self.assertEqual(result['bookmarks'][keys['slides']], 21)
        self.assertEqual(result['pages'][keys['slides']], 21)
        self.assertEqual(result['positions'][keys['main']], 13)
        self.post('/lesson-practice', {**self.lesson, **args, 'action': 'reference'}, 400)
        self.write('/lesson-practice', **args, action='rate', mastery='familiar')
        self.write('/lesson-practice', **args, action='repeat')
        again = self.write('/lesson-practice', **args, action='submit',
                           position=dict(handout_id='slides', page=20), answer={'choices': ['false']})
        second = again['practice']['judge']
        self.assertEqual(second['attempt_number'], 2)
        self.assertFalse(second['source'])
        self.assertEqual(second['bookmarks'][keys['slides']], 20)
        self.assertFalse(second['viewed_reference'])
        self.assertEqual(second['hint_count'], 0)
        history = self.get('/lesson-practice/history?course_id=logic&lesson_id=one')
        self.assertEqual(len(history), 2)
        first = next(x for x in history if x['attempt_number'] == 1)
        self.assertTrue(first['self_rated'])
        self.assertTrue(first['viewed_reference'])
        self.assertEqual(first['mastery'], 'familiar')
        self.assertFalse(again['done'])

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

    def test_oral_notes_survive_before_rating_without_submitting_a_written_answer(self):
        bank = self.post('/banks', {'title': '回忆练习'})
        q = self.post('/questions', {'question': {'bank_id': bank['id'], 'title': '多少条证据？', 'reference': '两条'}})
        scope = dict(bank_id=bank['id'], chapters=[q['chapter']])
        oral = self.post('/reviews', dict(scope, method='oral'))
        url = '/reviews/' + oral['id']
        draft = dict(question_id=q['id'], revision=1, answer={}, note='保留不同解释')
        before = self.get('/banks/' + bank['id'])['progress']
        self.post(url + '/draft', dict(draft, answer={'text': '书面答案'}), 400)
        self.post(url + '/draft', dict(draft, note='字' * 2001), 422)
        self.post(url + '/draft', draft)
        self.post(url + '/draft', dict(draft, note='晚到的旧文本'))
        self.post(url + '/position', {'index': 1})
        self.post(url + '/position', {'index': 0})
        reopened = self.get('/reviews/' + bank['id'])[0]['items'][q['id']]
        self.assertEqual(reopened['note'], draft['note'])
        self.assertIsNone(reopened['mastery'])
        self.assertIsNone(reopened['finished_at'])
        self.assertIsNone(reopened['attempt_id'])
        self.assertEqual(self.get('/banks/' + bank['id'])['progress'], before)
        self.post(url + '/reveal', {'question_id': q['id']})
        rated = self.post(url + '/rating', dict(question_id=q['id'], mastery='familiar', note=draft['note']))
        cleared = self.post(url + '/draft', dict(draft, revision=2, note=''))
        self.assertEqual(cleared['note'], '')
        self.assertEqual(cleared['finished_at'], rated['finished_at'])
        self.assertEqual(cleared['mastery'], 'familiar')
        written = self.post('/reviews', dict(scope, method='written'))
        target = '/reviews/' + written['id'] + '/draft'
        self.post(target, draft, 400)
        previous = self.post(target, dict(question_id=q['id'], revision=1, answer={'text': '原有书面格式'}))
        self.assertEqual(previous['draft']['text'], '原有书面格式')
        conflict = self.post(url + '/draft', dict(draft, revision=3), 409)
        self.assertIn('另开新轮', conflict['detail'])
        rounds = {r['id']: r for r in self.get('/reviews/' + bank['id'])}
        self.assertEqual(rounds[oral['id']]['items'][q['id']], cleared)
        self.assertEqual(rounds[written['id']]['items'][q['id']], previous)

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
