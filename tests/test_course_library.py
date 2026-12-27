"""资料馆建课，使用随仓库提供的短片和多页讲义。"""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from fastapi.testclient import TestClient

from learndesk.app import create_app


SAMPLES = Path(__file__).resolve().parents[1] / 'examples/evidence/materials'


class CourseLibraryTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = create_app(root / 'data')
        self.client = self.enterContext(TestClient(self.app))
        self.generation = self.get('/bootstrap')['generation']
        self.subject = self.post('/subjects', title='观察记录')['id']
        self.video = self.post('/materials', kind='video', title='01 事实 视频',
                               path=str(SAMPLES / 'evidence.webm'))['id']
        pdf = self.post('/materials', kind='document', title='01 事实 讲义',
                        path=str(SAMPLES / 'handout.pdf'))
        self.pdf, self.document = pdf['id'], pdf['document_id']
        self.refs = [dict(id='film', kind='video', title='短片', ref=self.video, primary=True),
                     dict(id='slides', kind='pdf', title='讲义', ref=self.pdf, page=3)]
        self.course = dict(id='facts', subject='观察记录', title='事实与推断', units=[
            dict(id='base', title='单元', lessons=[
                dict(id='one', title='事实', resources=self.refs), dict(id='other', title='其他')])])
        self.root = root

    def get(self, path):
        response = self.client.get('/api' + path)
        self.assertEqual(response.status_code, 200, response.text[:200])
        return response.json()

    def post(self, url, status=200, **data):
        response = self.client.post('/api' + url, json=dict(generation=self.generation, **data))
        self.assertEqual(response.status_code, status, response.text[:300])
        return response.json()

    def save(self, status=200, revision=0):
        return self.post('/courses', status, course=self.course, subject_id=self.subject,
                         expected_revision=revision)

    def detail(self):
        return self.get('/lessons/facts/one')

    def test_files_stay_with_the_library_and_positions_stay_with_the_lesson(self):
        self.save()
        detail = self.detail()
        video, pdf = detail['lesson']['resources']
        self.assertEqual((video['ref'], pdf['ref']), (self.video, self.pdf))
        self.assertEqual((video['kind'], pdf['kind'], pdf['page']), ('video', 'pdf', 3))
        self.assertTrue(video['primary'])
        for source, name, mime in [(video, 'evidence.webm', 'video/webm'), (pdf, 'handout.pdf', 'application/pdf')]:
            self.assertFalse(source['file'] or source['url'])
            self.assertNotIn(str(SAMPLES), source['media_url'])
            part = self.client.get(source['media_url'], headers={'Range': 'bytes=4-33'})
            self.assertEqual(part.status_code, 206)
            self.assertEqual(part.headers['content-type'], mime)
            self.assertEqual(part.content, (SAMPLES / name).read_bytes()[4:34])
        self.assertFalse((self.app.state.store.directory / 'assets' / 'courses').exists())
        self.assertNotIn('media_url', json.dumps(self.get('/courses')['courses']))
        lesson = dict(course_id='facts', lesson_id='one')
        self.post('/lessons/progress', **lesson, revision=0, resource_id='film', seconds=18)
        self.post('/lessons/progress', **lesson, revision=1, resource_id='slides', page=7)
        saved = self.post('/lessons/notes', **lesson, revision=2, resource_id='film', seconds=18,
                          handout_id='slides', page=7, body='核对原始观察')
        keys = self.detail()['resource_keys']
        self.assertEqual(saved['positions'], {keys['film']: 18})
        self.assertEqual(saved['bookmarks'], {keys['slides']: 7})
        self.assertEqual(saved['notes'][0]['handout_kind'], 'pdf')
        self.assertEqual(saved['notes'][0]['resource_id_key'], keys['film'])
        self.assertEqual(self.get('/courses')['records'][0]['resource_keys'], keys)
        self.assertEqual(self.get('/materials/' + self.video + '/progress')['position'], 0)
        self.assertIsNone(self.get('/courses')['last_material'])

    def test_reject_wrong_material_kind_removed_item_document_id_and_foreign_lesson(self):
        for kind, key in [('video', self.pdf), ('pdf', self.video), ('pdf', self.document),
                          ('book', self.video), ('material', 'missing')]:
            with self.subTest(kind=kind, key=key):
                self.refs[0].update(kind=kind, ref=key)
                self.save(400)
        self.refs[0].update(kind='video', ref=self.video)
        self.post('/materials/' + self.video + '/remove')
        self.save(400)
        self.post('/materials/' + self.video + '/restore')
        self.save()
        url = self.detail()['lesson']['resources'][0]['media_url']
        self.assertFalse(self.client.get(url.replace('/one/', '/other/')).is_success)
        self.assertFalse(self.client.get(url.replace('/film?', '/slides?')).is_success)
        self.assertFalse(self.client.get(url.split('?')[0]).is_success)

    def test_removed_and_replaced_sources_do_not_hide_notes_or_play_new_content(self):
        self.save()
        detail = self.detail()
        video, pdf = detail['lesson']['resources']
        self.post('/lessons/notes', course_id='facts', lesson_id='one', revision=0,
                  resource_id='film', seconds=11, handout_id='slides', page=4, body='原片记录')
        self.post('/materials/' + self.video + '/remove')
        self.assertIn('移除', self.detail()['lesson']['resources'][0]['media_error'])
        self.assertFalse(self.client.get(video['media_url']).is_success)
        self.post('/materials/' + self.video + '/restore')
        self.assertEqual(self.detail()['resource_keys'], detail['resource_keys'])
        replacement = self.root / 'new.webm'
        replacement.write_bytes((SAMPLES / 'evidence.webm').read_bytes()[:500])
        self.post('/materials/' + self.video + '/relink', path=str(replacement))
        store = self.app.state.store
        with store.read() as db:
            _, managed = self.app.state.materials.managed_document(db, self.document)
        managed.write_bytes(b'%PDF-changed')
        current = self.detail()
        for source, prior in zip(current['lesson']['resources'], (video, pdf)):
            self.assertTrue(source.get('media_error'))
            self.assertNotIn('media_url', source)
            self.assertFalse(self.client.get(prior['media_url']).is_success)
        note = current['record']['notes'][0]
        self.assertEqual((note['body'], note['seconds'], note['page']), ('原片记录', 11, 4))
        self.assertEqual(note['resource_id_key'], detail['resource_keys']['film'])

    def test_unchanged_links_can_be_saved_while_offline_but_cannot_be_added_again(self):
        self.save()
        prior = self.detail()
        saved = self.get('/courses')['courses'][0]
        self.course = {k: v for k, v in saved.items() if k not in ('archived', 'revision', 'subject_id')}
        resources = self.course['units'][0]['lessons'][0]['resources']
        self.post('/materials/' + self.video + '/remove')
        self.course['title'] = '改名后仍能继续'
        self.save(revision=1)
        resources.append(dict(resources[0], id='copy', primary=False))
        self.save(400, revision=2)
        self.post('/materials/' + self.video + '/restore')
        self.assertEqual(self.detail()['resource_keys'], prior['resource_keys'])
        self.assertTrue(self.detail()['lesson']['resources'][0]['media_url'])

    def test_restore_retains_positions_but_rejects_media_addresses_from_the_old_store(self):
        self.save()
        prior = self.detail()
        self.post('/lessons/progress', course_id='facts', lesson_id='one', revision=0,
                  resource_id='slides', page=8)
        backup = self.client.post('/api/backups', json={}).json()
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        restored = self.post('/restore/commit', path=backup['path'], fingerprint=preview['fingerprint'])
        self.assertNotEqual(restored['generation'], self.generation)
        current = self.detail()
        self.assertEqual(current['resource_keys'], prior['resource_keys'])
        self.assertEqual(current['record']['bookmarks'][current['resource_keys']['slides']], 8)
        for old, new in zip(prior['lesson']['resources'], current['lesson']['resources']):
            self.assertEqual(self.client.get(old['media_url']).status_code, 409)
            self.assertEqual(self.client.get(new['media_url'], headers={'Range': 'bytes=0-9'}).status_code, 206)

    def test_older_generic_links_open_in_place_and_packages_cannot_bind_local_ids(self):
        self.save()
        with self.app.state.store.transaction() as db:
            for row in self.refs:
                row['kind'] = 'material'
            db.execute('UPDATE courses SET body=? WHERE id=?', (json.dumps(self.course), 'facts'))
        detail = self.detail()
        self.assertEqual([r['kind'] for r in detail['lesson']['resources']], ['video', 'pdf'])
        self.assertTrue(all(r.get('media_url') for r in detail['lesson']['resources']))
        raw = json.dumps(self.course).encode()
        with self.app.state.store.read() as db:
            self.assertEqual(json.loads(db.execute('SELECT body FROM courses').fetchone()[0]), self.course)
        self.post('/lessons/progress', course_id='facts', lesson_id='one', revision=0,
                  resource_id='film', seconds=13)
        saved = self.get('/courses')['courses'][0]
        self.course = {k: v for k, v in saved.items() if k not in ('archived', 'revision', 'subject_id')}
        self.course['title'] = '整理早期课程'
        self.save(revision=1)
        current = self.detail()
        self.assertEqual(current['resource_keys'], detail['resource_keys'])
        self.assertEqual(current['record']['positions'][current['resource_keys']['film']], 13)
        package = self.root / 'local.learncourse'
        with ZipFile(package, 'w') as z:
            z.writestr('course.json', raw)
            z.writestr('manifest.json', json.dumps(dict(format='learndesk-course', version=1,
                                                       files={'course.json': sha256(raw).hexdigest()})))
        self.post('/course-packages/preview', 400, path=str(package))
