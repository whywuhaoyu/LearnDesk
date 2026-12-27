"""SQLite 与数据代次。每次操作短连接，恢复时不留下旧数据库连接。"""
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import threading
from datetime import datetime, timezone
from uuid import uuid4, UUID

from fastapi import HTTPException
from .models import Answer, Question

SCHEMA_VERSION = 10


class DraftConflict(HTTPException):
    def __init__(self):
        super().__init__(409, '作答版本冲突，请核对本页与已存作答。')


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid4())


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.pending')
    with temporary.open('w', encoding='utf-8', newline='\n') as handle:
        handle.write(dumps(value))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def empty_progress():
    return {'draft': {'text': '', 'choices': []}, 'revision': 0, 'committed_revision': 0,
            'editing': True, 'peeked': False, 'reveal': False, 'mastery': None,
            'mastery_source': None, 'last_id': None, 'legacy_count': 0}


def adopt_import_jobs(db):
    """旧任务只补批次归属，不重建候选或主动开始解析；恢复旧备份也使用同一路径。"""
    for key, status, raw, created in list(db.execute("SELECT id,status,data,created_at FROM jobs WHERE kind='import' AND json_extract(data,'$.parent_job') IS NULL")):
        data = json.loads(raw)
        bank = db.execute('SELECT title FROM banks WHERE id=?', (data.get('bank_id'),)).fetchone()
        if not bank:
            continue
        parent = 'batch:' + key
        data['parent_job'] = parent
        data['stage'] = 'review' if status == 'done' else 'snapshot'
        document = db.execute('SELECT path,sha256 FROM documents WHERE id=?', (data.get('document_id', ''),)).fetchone()
        if data.get('package_path'):
            data.update(snapshot_path=data['package_path'], snapshot_sha256=data['package_sha256'])
        elif document:
            data.update(snapshot_path=document[0], snapshot_sha256=document[1])
        if data.get('snapshot_path') and data['stage'] != 'review':
            data['stage'] = 'waiting'
        db.execute('INSERT OR IGNORE INTO jobs VALUES(?,?,?,?,?)', (parent, 'import_batch', 'done' if data['stage'] == 'review' else 'paused', dumps({'bank_id': data['bank_id'], 'bank_title': bank[0], 'name': data['name']}), created))
        db.execute('UPDATE jobs SET data=? WHERE id=?', (dumps(data), key))


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.maintenance = False
        pointer = self.root / 'current.json'
        if pointer.exists():
            selected = json.loads(pointer.read_text(encoding='utf-8'))['store']
            if str(UUID(selected)) != selected:
                raise ValueError('数据目录标识无效，未覆盖原有数据')
            if not (self.root / 'stores' / selected / 'learndesk.sqlite3').is_file():
                raise ValueError('已有数据指针对应的数据库缺失。未建立空库，请恢复原数据目录或完整备份。')
        else:
            selected = uid()
            atomic_json(pointer, {'store': selected})
        self.directory = self.root / 'stores' / selected
        self.directory.mkdir(parents=True, exist_ok=True)
        for name in ['assets', 'journal', 'imports']:
            (self.directory / name).mkdir(exist_ok=True)
        for name in ['backups', 'logs', 'runtime']:
            (self.root / name).mkdir(exist_ok=True)
        self._initialize()
        atomic_json(pointer, {'store': selected, 'generation': self.generation()})
        self.recover_journal()

    @property
    def database(self):
        return self.directory / 'learndesk.sqlite3'

    @contextlib.contextmanager
    def read(self):
        if self.maintenance:
            raise ValueError('正在恢复数据，请稍后再试')
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA busy_timeout=15000')
        connection.execute('PRAGMA foreign_keys=ON')
        try:
            yield connection
        finally:
            connection.close()

    @contextlib.contextmanager
    def transaction(self, generation=None):
        with self.lock:
            if self.maintenance:
                raise ValueError('正在恢复数据，请稍后再试')
            connection = sqlite3.connect(self.database, timeout=15)
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA busy_timeout=15000')
            connection.execute('PRAGMA foreign_keys=ON')
            try:
                if generation and self.meta(connection, 'generation') != generation:
                    raise ValueError('数据已恢复或重新载入，请刷新当前页面后再操作')
                connection.execute('BEGIN IMMEDIATE')
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def _initialize(self):
        with self.lock:
            with contextlib.closing(sqlite3.connect(self.database, timeout=15)) as wal_db:
                wal_db.execute('PRAGMA busy_timeout=15000')
                wal_db.execute('PRAGMA journal_mode=WAL')
                wal_db.execute('PRAGMA synchronous=NORMAL')
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
                version = self.meta(db, 'schema_version')
                if version != SCHEMA_VERSION:
                    raise ValueError('数据库版本不兼容，未修改原数据')
            statements = '''
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS banks(id TEXT PRIMARY KEY,title TEXT NOT NULL,created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS questions(id TEXT PRIMARY KEY,bank_id TEXT NOT NULL REFERENCES banks(id),data TEXT NOT NULL,position INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS progress(question_id TEXT PRIMARY KEY REFERENCES questions(id),data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY,question_id TEXT NOT NULL REFERENCES questions(id),submitted_at TEXT NOT NULL,data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS ix_attempt_question ON attempts(question_id,submitted_at);
                CREATE TABLE IF NOT EXISTS sessions(bank_id TEXT PRIMARY KEY REFERENCES banks(id),data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS migrations(fingerprint TEXT PRIMARY KEY,created_at TEXT NOT NULL,report TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,kind TEXT NOT NULL,status TEXT NOT NULL,data TEXT NOT NULL,created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY,job_id TEXT NOT NULL REFERENCES jobs(id),data TEXT NOT NULL,reviewed INTEGER NOT NULL DEFAULT 0,committed_id TEXT);
                CREATE INDEX IF NOT EXISTS ix_candidates_job_state ON candidates(job_id,reviewed,committed_id);
                CREATE INDEX IF NOT EXISTS ix_jobs_parent ON jobs(json_extract(data,'$.parent_job'),kind);
                CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,name TEXT NOT NULL,path TEXT NOT NULL,pages INTEGER NOT NULL DEFAULT 0,sha256 TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS review_rounds(id TEXT PRIMARY KEY,bank_id TEXT NOT NULL REFERENCES banks(id),created_at TEXT NOT NULL,data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS ix_review_bank ON review_rounds(bank_id,created_at);
                CREATE TABLE IF NOT EXISTS review_items(round_id TEXT NOT NULL REFERENCES review_rounds(id),question_id TEXT NOT NULL REFERENCES questions(id),position INTEGER NOT NULL,data TEXT NOT NULL,PRIMARY KEY(round_id,question_id));
                CREATE TABLE IF NOT EXISTS user_preferences(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL);
            '''
            for statement in statements.split(';'):
                if statement.strip():
                    db.execute(statement)
            version = self.meta(db, 'schema_version')
            if version and version != SCHEMA_VERSION:
                raise ValueError('数据库版本不兼容，未修改原数据')
            from .exams import create_tables
            create_tables(db)
            from .teacher_store import create_tables as create_teacher_tables, pause_recovered
            create_teacher_tables(db)
            pause_recovered(db)
            from .material_schema import create_tables as create_material_tables
            create_material_tables(db)
            from .workbench_schema import create_tables as create_workbench_tables, interrupt_pending
            create_workbench_tables(db)
            from .books_schema import create_tables as create_book_tables, interrupt_pending as interrupt_book_questions
            create_book_tables(db)
            from .courses import create_tables as create_course_tables
            create_course_tables(db)
            from .daily import create_tables as create_daily_tables
            create_daily_tables(db)
            from .inquiry_store import create_tables as create_inquiry_tables
            create_inquiry_tables(db)
            interrupt_book_questions(db)
            interrupt_pending(db)
            product = self.meta(db, 'product')
            if product is not None and product != 'LearnDesk':
                raise ValueError('此数据目录属于其他应用')
            self.set_meta(db, 'product', 'LearnDesk')
            if not self.meta(db, 'generation'):
                self.set_meta(db, 'generation', uid())
            if not self.meta(db, 'ai'):
                self.set_meta(db, 'ai', {'enabled': False, 'auto_apply': False, 'model': 'qwen3:4b'})
            db.execute("UPDATE jobs SET status='paused' WHERE status IN ('running','queued')")
            adopt_import_jobs(db)
            self.set_meta(db, 'schema_version', SCHEMA_VERSION)

    @staticmethod
    def meta(db, key):
        row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        value = json.loads(row[0]) if row else None
        if key == 'ai' and isinstance(value, dict):
            value['auto_apply'] = False
        return value

    @staticmethod
    def set_meta(db, key, value):
        if key == 'ai' and isinstance(value, dict):
            value = dict(value, auto_apply=False)
        db.execute('INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, dumps(value)))

    def generation(self):
        with self.transaction() as db:
            return self.meta(db, 'generation')

    @staticmethod
    def question(db, question_id):
        row = db.execute('SELECT data FROM questions WHERE id=?', (question_id,)).fetchone()
        if not row:
            raise ValueError('题目不存在')
        return json.loads(row[0])

    @staticmethod
    def progress(db, question_id):
        row = db.execute('SELECT data FROM progress WHERE question_id=?', (question_id,)).fetchone()
        return json.loads(row[0]) if row else empty_progress()

    @staticmethod
    def put_progress(db, question_id, data):
        db.execute('INSERT INTO progress VALUES(?,?) ON CONFLICT(question_id) DO UPDATE SET data=excluded.data', (question_id, dumps(data)))

    def save_draft(self, draft):
        with self.transaction(draft.generation) as db:
            self.question(db, draft.question_id)
            progress = self.progress(db, draft.question_id)
            revision = max(progress['revision'], progress['committed_revision'])
            if draft.revision <= revision or draft.expected_revision not in (None, revision):
                if (progress['editing'] and revision > progress['committed_revision'] and
                        draft.answer == Answer.model_validate(progress['draft']) and draft.peeked == progress['peeked']):
                    return progress
                raise DraftConflict()
            # 先校验数据库版本及尚未入库的恢复日志，再在同一写事务内落盘。
            file = self.directory / 'journal' / (draft.question_id.replace(':', '_') + '.json')
            if file.exists():
                previous = json.loads(file.read_text(encoding='utf-8'))
                if previous.get('generation') == draft.generation:
                    if previous.get('question_id') != draft.question_id:
                        raise ValueError('练习恢复日志标识冲突，原日志已保留')
                    if previous['revision'] > draft.revision or (previous['revision'] == draft.revision and
                            (Answer.model_validate(previous['answer']) != draft.answer or previous.get('peeked', False) != draft.peeked)):
                        raise DraftConflict()
            atomic_json(file, draft.model_dump())
            progress.update(draft=draft.answer.model_dump(), revision=draft.revision,
                            editing=True, peeked=draft.peeked)
            self.put_progress(db, draft.question_id, progress)
            return progress

    def recover_journal(self):
        from .models import Draft, ReviewDraft
        for file in (self.directory / 'journal').glob('*.json'):
            try:
                raw = json.loads(file.read_text(encoding='utf-8'))
                if raw.get('kind') == 'teacher' or raw.get('mode') == 'teacher':
                    from .teacher_store import recover_journal
                    recover_journal(self, raw)
                elif raw.get('kind') == 'exam':
                    from .exam_models import ExamDraft
                    from .exams import save_draft
                    draft = ExamDraft.model_validate({k: v for k, v in raw.items() if k not in ('kind', 'exam_id', 'saved_at')})
                    if draft.generation == self.generation():
                        with self.transaction() as db:
                            item = db.execute('SELECT data FROM exam_items WHERE exam_id=? AND question_id=?', (raw['exam_id'], draft.question_id)).fetchone()
                        if item:
                            revision = json.loads(item[0])['revision']
                            if draft.revision > revision or (draft.revision == revision and file.name.startswith('native-')):
                                save_draft(self, raw['exam_id'], draft)
                elif raw.get('kind') == 'review':
                    from .review import save_draft
                    draft = ReviewDraft.model_validate({key: value for key, value in raw.items() if key not in ('kind', 'round_id')})
                    if draft.generation == self.generation():
                        with self.transaction() as db:
                            round_row = db.execute('SELECT data FROM review_rounds WHERE id=?', (raw['round_id'],)).fetchone()
                            item_row = db.execute('SELECT data FROM review_items WHERE round_id=? AND question_id=?', (raw['round_id'], draft.question_id)).fetchone()
                            restore = bool(round_row and item_row and json.loads(round_row[0])['status'] == 'active'
                                           and draft.revision > json.loads(item_row[0])['revision'])
                        if restore:
                            save_draft(self, raw['round_id'], draft)
                else:
                    draft = Draft.model_validate(raw)
                    if draft.generation == self.generation():
                        with self.read() as db:
                            progress = self.progress(db, draft.question_id)
                        revision = max(progress['revision'], progress['committed_revision'])
                        if draft.revision > revision or (file.name.startswith('native-') and
                                draft.revision == revision > progress['committed_revision']):
                            self.save_draft(draft)
            except DraftConflict:
                with self.transaction() as db:
                    self.set_meta(db, 'recovery_notice', f'恢复草稿与已存作答冲突，未覆盖作答。已保留恢复文件 {file.name}。')
            except Exception:
                # 校验异常可能含草稿原文，只显示定位恢复文件所需的提示。
                with self.transaction() as db:
                    self.set_meta(db, 'recovery_notice', f'部分草稿恢复日志无法读取，原文件已保留。请核对 {file.name}。')

    def bank_data(self, bank_id):
        if not bank_id:
            return {'questions': [], 'progress': {}, 'session': None}
        with self.read() as db:
            questions = [json.loads(r[0]) for r in db.execute('SELECT data FROM questions WHERE bank_id=? ORDER BY position,id', (bank_id,))]
            progress = {r['question_id']: json.loads(r['data']) for r in db.execute('SELECT p.* FROM progress p JOIN questions q ON q.id=p.question_id WHERE q.bank_id=?', (bank_id,))}
            counts = dict(db.execute('SELECT a.question_id,COUNT(*) FROM attempts a JOIN questions q ON q.id=a.question_id WHERE q.bank_id=? GROUP BY a.question_id', (bank_id,)).fetchall())
            for key, record in progress.items():
                record['attempts'] = counts.get(key, 0) + record.get('legacy_count', 0)
            row = db.execute('SELECT data FROM sessions WHERE bank_id=?', (bank_id,)).fetchone()
            return {'questions': questions, 'progress': progress, 'session': json.loads(row[0]) if row else None}
