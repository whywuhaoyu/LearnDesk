"""分类、目录和独立正文；目录操作不改变原件及题目来源。"""
import hashlib
import json
import mimetypes
import os
from pathlib import Path
from fastapi import HTTPException
from . import documents
from .store import atomic_json, now, uid


VIDEO_FORMATS = {'.mp4', '.webm', '.m4v', '.mov', '.avi', '.mkv', '.wmv', '.ogv'}


def title(value):
    value = value.strip()
    if not value:
        raise ValueError('请输入名称')
    return value


def insert_material(db, key, stamp, kind, name, category_id=None, document_id=None,
                    external=None, fmt='markdown', body=''):
    """复用调用方事务，让对照笔记与对应的个人问题证据一起保存或回滚。"""
    db.execute('''INSERT INTO materials(id,kind,title,category_id,document_id,external_path,format,removed,
                  created_at,updated_at) VALUES(?,?,?,?,?,?,?,0,?,?)''',
               (key, kind, name, category_id, document_id, external, fmt, stamp, stamp))
    if kind == 'note':
        db.execute('INSERT INTO material_notes(material_id,body,revision,format) VALUES(?,?,0,?)', (key, body, fmt))


class Materials:
    def __init__(self, store, batches):
        self.store, self.batches = store, batches

    @staticmethod
    def require_category(db, category_id, domain='learning'):
        if category_id is not None and not db.execute('SELECT 1 FROM categories WHERE id=? AND domain=?', (category_id, domain)).fetchone():
            raise ValueError('分类不存在，请刷新后重试')

    @staticmethod
    def paths(db, domain='learning'):
        categories = {row['id']: dict(row) for row in db.execute(
            'SELECT id,parent_id,name,position,created_at,updated_at FROM categories WHERE domain=?', (domain,))}
        result = {}
        for key in categories:
            path, seen, current = [], set(), key
            while current:
                if current in seen or current not in categories:
                    raise ValueError('分类层级无效，请检查数据')
                seen.add(current)
                row = categories[current]
                path.append(row['name'])
                current = row['parent_id']
            result[key] = list(reversed(path))
        return categories, result

    @staticmethod
    def descendants(categories, key):
        selected = {key}
        while True:
            expanded = selected | {item['id'] for item in categories.values() if item['parent_id'] in selected}
            if expanded == selected:
                return selected
            selected = expanded

    def categories(self, db=None, *, domain='learning'):
        if db is None:
            with self.store.transaction() as connection:
                return self.categories(connection, domain=domain)
        categories, _ = self.paths(db, domain)
        counts = {}
        query = ("SELECT category_id FROM books WHERE json_extract(data,'$.removed_at') IS NULL" if domain == 'books' else
                 'SELECT category_id FROM banks UNION ALL SELECT category_id FROM materials WHERE removed=0')
        for row in db.execute(query):
            current = row[0]
            while current:
                counts[current] = counts.get(current, 0) + 1
                current = categories[current]['parent_id']
        return [dict(row, count=counts.get(row['id'], 0)) for row in sorted(categories.values(), key=lambda row: (row['position'], row['created_at'], row['id']))]

    def category_save(self, request, category_id=None, *, domain='learning'):
        name = title(request.name)
        with self.store.transaction(request.generation) as db:
            self.require_category(db, request.parent_id, domain)
            categories, _ = self.paths(db, domain)
            if category_id:
                if category_id not in categories:
                    raise ValueError('分类不存在')
                if request.parent_id in self.descendants(categories, category_id):
                    raise ValueError('分类不能移动到自身或后代分类')
            if any(row['id'] != category_id and row['parent_id'] == request.parent_id and row['name'].casefold() == name.casefold() for row in categories.values()):
                raise ValueError('同一父分类下已存在同名分类')
            stamp = now()
            if category_id:
                db.execute('UPDATE categories SET parent_id=?,name=?,position=?,updated_at=? WHERE id=? AND domain=?', (request.parent_id, name, request.position, stamp, category_id, domain))
            else:
                category_id = uid()
                position = db.execute('SELECT COALESCE(MAX(position),-1)+1 FROM categories WHERE parent_id IS ? AND domain=?', (request.parent_id, domain)).fetchone()[0]
                db.execute('INSERT INTO categories(id,parent_id,name,position,created_at,updated_at,domain) VALUES(?,?,?,?,?,?,?)', (category_id, request.parent_id, name, position, stamp, stamp, domain))
            return next(row for row in self.categories(db, domain=domain) if row['id'] == category_id)

    def category_delete(self, category_id, generation):
        with self.store.transaction(generation) as db:
            self.require_category(db, category_id)
            if (db.execute('SELECT 1 FROM categories WHERE parent_id=?', (category_id,)).fetchone()
                    or db.execute('SELECT 1 FROM banks WHERE category_id=?', (category_id,)).fetchone()
                    or db.execute('SELECT 1 FROM materials WHERE category_id=?', (category_id,)).fetchone()):
                raise ValueError('分类中还有子分类或资料，请先移出后再删除；已移除资料也需移出')
            db.execute('DELETE FROM categories WHERE id=?', (category_id,))

    def template(self, request):
        templates = {
            'general': [('学科基础', '课程讲义'), ('学科基础', '真题与练习'), ('学科基础', '错题与复盘')],
            'exam': [('考试备考', '考纲与教材'), ('考试备考', '专项练习'), ('考试备考', '模拟试卷'), ('考试备考', '错题复盘')],
            'language': [('外语学习', '词汇与语法'), ('外语学习', '阅读精读'), ('外语学习', '听说训练'), ('外语学习', '写作范文')],
            'tech': [('编程与技术', '语言基础'), ('编程与技术', '算法与架构'), ('编程与技术', '项目文档'), ('编程与技术', '复盘笔记')],
            'research': [('学术研究', '论文文献'), ('学术研究', '读书笔记'), ('学术研究', '专题整理')],
            'ruankao': [('备考科目', '专业进阶', '综合练习')],
        }
        branches = templates.get(request.template, templates['general'])
        with self.store.transaction(request.generation) as db:
            last_id = ''
            for chain in branches:
                parent = None
                for name in chain:
                    existing = db.execute("SELECT id FROM categories WHERE parent_id IS ? AND name=? AND domain='learning'", (parent, name)).fetchone()
                    if existing:
                        parent = existing[0]
                    else:
                        key, stamp = uid(), now()
                        position = db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM categories WHERE parent_id IS ? AND domain='learning'", (parent,)).fetchone()[0]
                        db.execute('INSERT INTO categories(id,parent_id,name,position,created_at,updated_at) VALUES(?,?,?,?,?,?)', (key, parent, name, position, stamp, stamp))
                        parent = key
                last_id = parent
            return {'categories': self.categories(db), 'category_id': last_id}

    def bank_update(self, bank_id, request):
        with self.store.transaction(request.generation) as db:
            self.require_category(db, request.category_id)
            if not db.execute('SELECT 1 FROM banks WHERE id=?', (bank_id,)).fetchone():
                raise ValueError('题库不存在')
            db.execute('UPDATE banks SET title=?,category_id=? WHERE id=?', (title(request.title), request.category_id, bank_id))
            return dict(db.execute('SELECT b.*,COUNT(q.id) AS count FROM banks b LEFT JOIN questions q ON q.bank_id=b.id WHERE b.id=? GROUP BY b.id', (bank_id,)).fetchone())

    @staticmethod
    def item(row, paths):
        value = dict(row)
        value['removed'] = bool(value['removed'])
        value['category_path'] = paths.get(value['category_id'], [])
        return value

    def listing(self, category_id='all', kind='all', q='', removed=False, page=1, page_size=20):
        with self.store.read() as db:
            categories, paths = self.paths(db)
            selected = None
            if category_id not in ('all', 'unclassified'):
                self.require_category(db, category_id)
                selected = self.descendants(categories, category_id)
            # 平时只读目录；用户明确搜索时同时匹配已保存的笔记正文，不打开媒体文件。
            rows = [self.item(row, paths) for row in db.execute('SELECT * FROM materials WHERE removed=?', (int(removed),))]
            if not removed and kind in ('all', 'bank'):
                rows.extend({'id': row['id'], 'kind': 'bank', 'title': row['title'], 'category_id': row['category_id'],
                             'category_path': paths.get(row['category_id'], []), 'created_at': row['created_at'], 'updated_at': row['created_at'],
                             'format': '', 'removed': False, 'count': row['count']} for row in db.execute('SELECT b.*,COUNT(q.id) AS count FROM banks b LEFT JOIN questions q ON q.bank_id=b.id GROUP BY b.id'))
            query = q.strip().casefold()
            note_matches = {row[0] for row in db.execute('SELECT material_id,body FROM material_notes')
                            if query in row[1].casefold()} if query else set()
            rows = [row for row in rows if (kind == 'all' or row['kind'] == kind)
                    and (category_id != 'unclassified' or row['category_id'] is None)
                    and (selected is None or row['category_id'] in selected)
                    and (not query or query in row['title'].casefold() or query in '/'.join(row['category_path']).casefold()
                         or row['id'] in note_matches)]
            rows.sort(key=lambda row: (row['created_at'], row['id']), reverse=True)
            return {'items': rows[(page-1)*page_size:page*page_size], 'total': len(rows), 'page': page, 'page_size': page_size}

    def detail(self, material_id, db=None):
        if db is None:
            with self.store.transaction() as connection:
                return self.detail(material_id, connection)
        row = db.execute('SELECT * FROM materials WHERE id=?', (material_id,)).fetchone()
        if not row:
            raise ValueError('资料不存在')
        return self.item(row, self.paths(db)[1])

    def sources(self):
        with self.store.transaction() as db:
            return [{'id': row['id'], 'name': row['name'], 'pages': row['pages'], 'kind': 'pdf' if Path(row['path']).suffix.lower() == '.pdf' else 'text'}
                    for row in db.execute('SELECT id,name,path,pages FROM documents') if Path(row['path']).suffix.lower() in ({'.pdf'} | documents.TEXT_TYPES)]

    def managed_document(self, db, document_id):
        row = db.execute('SELECT * FROM documents WHERE id=?', (document_id,)).fetchone()
        if not row:
            raise ValueError('原文档不存在')
        file = (self.store.directory / row['path']).resolve()
        if not file.is_relative_to(self.store.directory / 'assets') or not file.is_file():
            raise ValueError('受管原件不存在或路径无效')
        return row, file

    def copy_document(self, db, file):
        key = uid()
        folder = self.store.directory / 'assets' / key
        folder.mkdir()
        target = folder / ('source' + file.suffix.lower())
        pending = target.with_name(target.name + '.pending')
        digest = hashlib.sha256()
        with file.open('rb') as source, pending.open('wb') as output:
            while block := source.read(1024 * 1024):
                output.write(block)
                digest.update(block)
            output.flush()
            os.fsync(output.fileno())
        pending.replace(target)
        pages = 0
        if file.suffix.lower() == '.pdf':
            from .imports import PDF_LOCK, pdfium
            with PDF_LOCK, pdfium.PdfDocument(target) as pdf:
                pages = len(pdf)
        db.execute('INSERT INTO documents(id,name,path,pages,sha256) VALUES(?,?,?,?,?)', (key, file.name, target.relative_to(self.store.directory).as_posix(), pages, digest.hexdigest()))
        return key, target

    @staticmethod
    def video_file(path):
        file = Path(path).resolve()
        if not file.is_file() or file.suffix.lower() not in VIDEO_FORMATS:
            raise ValueError('视频不存在或扩展名不受支持')
        return file

    def create(self, request):
        name = title(request.title)
        with self.store.transaction(request.generation) as db:
            self.require_category(db, request.category_id)
            key, stamp = uid(), now()
            document_id, external, fmt, body = None, None, request.format or 'markdown', request.body
            if request.kind == 'video':
                file = self.video_file(request.path)
                external, fmt = str(file), file.suffix.lower()[1:]
            elif request.path or request.document_id:
                if request.document_id:
                    _, file = self.managed_document(db, request.document_id)
                    document_id = request.document_id
                else:
                    file = Path(request.path).resolve()
                    if not file.is_file():
                        raise ValueError('导入文件不存在')
                allowed = {'.pdf'} if request.kind == 'document' else documents.TEXT_TYPES
                if file.suffix.lower() not in allowed:
                    raise ValueError('文档只支持 PDF；笔记只支持 TXT 或 Markdown')
                if request.kind == 'note':
                    body = documents.read_text(file)
                    if len(body) > 10_000_000:
                        raise ValueError('笔记超过 1000 万字符，请分开导入')
                    fmt = 'text' if file.suffix.lower() == '.txt' else 'markdown'
                else:
                    fmt = 'pdf'
                if document_id is None:
                    document_id, file = self.copy_document(db, file)
                if request.kind == 'note' and not (file.parent / 'preview.json').is_file():
                    preview = {'kind': 'text', 'name': file.name, 'sheets': [], 'blocks': [
                        {'index': index, 'kind': 'line', 'text': line, 'rows': [], 'images': [], 'warning': ''}
                        for index, line in enumerate(body.splitlines(), 1)]}
                    atomic_json(file.parent / 'preview.json', documents.validate_preview(preview))
            insert_material(db, key, stamp, request.kind, name, request.category_id, document_id, external, fmt, body)
            return self.detail(key, db)

    def update(self, material_id, request):
        with self.store.transaction(request.generation) as db:
            self.detail(material_id, db)
            self.require_category(db, request.category_id)
            db.execute('UPDATE materials SET title=?,category_id=?,updated_at=? WHERE id=?', (title(request.title), request.category_id, now(), material_id))
            return self.detail(material_id, db)

    def move(self, request):
        with self.store.transaction(request.generation) as db:
            self.require_category(db, request.category_id)
            for item in request.items:
                table = 'banks' if item.kind == 'bank' else 'materials'
                row = db.execute(f'SELECT * FROM {table} WHERE id=?', (item.id,)).fetchone()
                if not row or (item.kind != 'bank' and row['kind'] != item.kind):
                    raise ValueError('所选条目不存在或类型已变化，本批未移动')
                if table == 'banks':
                    db.execute('UPDATE banks SET category_id=? WHERE id=?', (request.category_id, item.id))
                else:
                    db.execute('UPDATE materials SET category_id=?,updated_at=? WHERE id=?', (request.category_id, now(), item.id))

    def visibility(self, material_id, generation, removed):
        with self.store.transaction(generation) as db:
            self.detail(material_id, db)
            db.execute('UPDATE materials SET removed=?,updated_at=? WHERE id=?', (int(removed), now(), material_id))

    def relink(self, material_id, request):
        with self.store.transaction(request.generation) as db:
            if self.detail(material_id, db)['kind'] != 'video':
                raise ValueError('只有视频可以重新定位')
            file = self.video_file(request.path)
            db.execute('UPDATE materials SET external_path=?,format=?,updated_at=? WHERE id=?', (str(file), file.suffix.lower()[1:], now(), material_id))
            return self.detail(material_id, db)

    def note(self, material_id, request=None):
        with self.store.transaction(request.generation if request else None) as db:
            row = db.execute('SELECT body,revision,format FROM material_notes WHERE material_id=?', (material_id,)).fetchone()
            if not row:
                raise ValueError('笔记不存在')
            if request:
                if request.expected_revision != row['revision']:
                    raise HTTPException(409, '笔记已被其他操作保存，请保留当前正文后刷新核对')
                if request.body != row['body']:
                    db.execute('UPDATE material_notes SET body=?,revision=revision+1 WHERE material_id=?', (request.body, material_id))
                    db.execute('UPDATE materials SET updated_at=? WHERE id=?', (now(), material_id))
                    row = db.execute('SELECT body,revision,format FROM material_notes WHERE material_id=?', (material_id,)).fetchone()
            return dict(row)

    def progress(self, material_id, request=None):
        with self.store.transaction(request.generation if request else None) as db:
            if self.detail(material_id, db)['kind'] != 'video':
                raise ValueError('只有视频使用播放进度')
            if request:
                position = min(request.position, request.duration) if request.duration > 0 else request.position
                db.execute('INSERT INTO video_progress(material_id,position,duration,updated_at) VALUES(?,?,?,?) ON CONFLICT(material_id) DO UPDATE SET position=excluded.position,duration=excluded.duration,updated_at=excluded.updated_at', (material_id, position, request.duration, now()))
            row = db.execute('SELECT position,duration,updated_at FROM video_progress WHERE material_id=?', (material_id,)).fetchone()
            return dict(row) if row else {'position': 0, 'duration': 0, 'updated_at': ''}

    @staticmethod
    def _video_media(item):
        if item['kind'] != 'video':
            raise ValueError('这份资料不是视频')
        file = Path(item['external_path'])
        if not file.is_file() or file.suffix.lower() not in VIDEO_FORMATS:
            raise HTTPException(404, '视频原文件已失联，请重新定位')
        return file, mimetypes.guess_type(str(file))[0] or 'application/octet-stream'

    def media(self, material_id):
        return self._video_media(self.detail(material_id))

    def course_media(self, db, resource, *, verify_pdf=False):
        """按资料馆登记读取原件。视频不复制，大文件分段加载时只复核文件身份。"""
        item = db.execute('SELECT * FROM materials WHERE id=?', (resource.ref,)).fetchone()
        if not item or item['removed']:
            raise ValueError('资料已移除或不存在，请先在资料馆恢复。')
        if resource.kind == 'video' and item['kind'] == 'video':
            file, mime = self._video_media(item)
        elif resource.kind == 'pdf' and item['kind'] == 'document' and item['format'] == 'pdf':
            document, file = self.managed_document(db, item['document_id'])
            if file.suffix.lower() != '.pdf':
                raise ValueError('登记的讲义不是 PDF，请重新关联。')
            mime = 'application/pdf'
        else:
            raise ValueError('资料类型与课程不符，请重新关联。')
        stat = file.stat()
        stamp = hashlib.sha256(f'{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()
        version = stamp if resource.kind == 'video' else document['sha256']
        if resource.ref_version and resource.ref_version != version:
            raise ValueError('资料原件已更换，请核对后在课程编排中重新关联。')
        if resource.kind == 'pdf' and verify_pdf:
            from .backup import sha256_file
            if sha256_file(file) != version:
                raise ValueError('讲义与登记内容不符，请恢复原件或重新关联。')
        return file, mime, version, stamp

    def question_import(self, material_id, request):
        # 与正文写入使用同一 Store 锁；冻结的是数据库中确定的修订。
        with self.batches.jobs.lock, self.store.lock:
            with self.store.transaction(request.generation) as db:
                if not db.execute('SELECT 1 FROM banks WHERE id=?', (request.bank_id,)).fetchone():
                    raise ValueError('目标题库不存在')
                item = self.detail(material_id, db)
                if item['removed'] or item['kind'] == 'video':
                    raise ValueError('请先恢复资料；视频不能直接生成题目')
                document_id = item['document_id']
                if item['kind'] == 'note':
                    note = db.execute('SELECT * FROM material_notes WHERE material_id=?', (material_id,)).fetchone()
                    if not note['body'].strip():
                        raise ValueError('笔记正文为空，请先保存内容')
                    snapshot = db.execute('SELECT document_id FROM note_snapshots WHERE material_id=? AND revision=?', (material_id, note['revision'])).fetchone()
                    if snapshot:
                        document_id = snapshot[0]
                    else:
                        document_id = uid()
                        folder = self.store.directory / 'assets' / document_id
                        folder.mkdir()
                        file = folder / ('source.md' if note['format'] == 'markdown' else 'source.txt')
                        content = note['body'].encode('utf-8')
                        with file.open('wb') as output:
                            output.write(content)
                            output.flush()
                            os.fsync(output.fileno())
                        preview = {'kind': 'text', 'name': item['title'], 'sheets': [], 'blocks': [
                            {'index': index, 'kind': 'line', 'text': line, 'rows': [], 'images': [], 'warning': ''}
                            for index, line in enumerate(note['body'].splitlines(), 1)]}
                        atomic_json(folder / 'preview.json', documents.validate_preview(preview))
                        db.execute('INSERT INTO documents(id,name,path,pages,sha256) VALUES(?,?,?,?,?)', (document_id, item['title'] + file.suffix, file.relative_to(self.store.directory).as_posix(), 0, hashlib.sha256(content).hexdigest()))
                        db.execute('INSERT INTO note_snapshots(material_id,revision,document_id) VALUES(?,?,?)', (material_id, note['revision'], document_id))
            return self.batches.create_from_document(request, document_id)
