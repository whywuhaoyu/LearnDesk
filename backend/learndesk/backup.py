"""数据库一致快照与附件成套备份。恢复失败保留旧代次目录。"""
import hashlib
from contextlib import closing, contextmanager
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import re
import zipfile
import tempfile
from . import exams
from .backup_validation import validate_database, validate_daily_readings
from .inquiry_store import create_tables as create_inquiry_tables, validate_backup as validate_inquiries
from .books_validation import validate_book_archive
from .store import SCHEMA_VERSION, atomic_json, dumps, now, uid


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _check_snapshot_schema(db):
    # 备份只承载数据；自定义触发器可在恢复期间悄悄改回已经校验过的漫画位置。
    db.execute('PRAGMA trusted_schema=OFF')
    if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone():
        raise ValueError('备份数据库含不受支持的触发器或视图')
    if any(row[2] in ('virtual', 'shadow') for row in db.execute('PRAGMA table_list')):
        raise ValueError('备份数据库含不受支持的虚拟表')


def _record_issues(db, *, preserve):
    issues = []
    for title, validate in (('每日阅读', validate_daily_readings), ('个人问题与留话', validate_inquiries)):
        try:
            validate(db)
        except ValueError:
            if not preserve:
                raise
            issues.append({'status': 'damaged', 'title': title})
    return issues


def safe_members(archive):
    names = set()
    canonical, folders = set(), set()
    for item in archive.infolist():
        path = PurePosixPath(item.filename)
        if item.is_dir():
            continue
        if path.is_absolute() or '..' in path.parts or '\\' in item.filename or ':' in item.filename or item.filename in names or (item.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError('备份包含不安全或重复的附件路径')
        parts = item.filename.split('/')
        if any(not p or p in ['.', '..'] or p.endswith(('.', ' ')) or re.search(r'[<>"|?*\x00-\x1f]', p) or re.fullmatch(r'(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?', p, re.I) for p in parts):
            raise ValueError('文件包含不安全的 Windows 路径')
        normalized = '/'.join(parts).casefold()
        # 离线导出可包含数万页，通过祖先目录索引检查冲突，避免逐项两两比较。
        parents = [p.as_posix().casefold() for p in path.parents if p != PurePosixPath('.')]
        if normalized in canonical or normalized in folders or any(p in canonical for p in parents):
            raise ValueError('备份路径在 Windows 上发生冲突')
        folders.update(parents)
        canonical.add(normalized)
        names.add(item.filename)
    return names


class Backups:
    def __init__(self, store, jobs):
        self.store, self.jobs = store, jobs

    def create(self, label='手动备份', progress=None):
        return self._save(label, progress, preservation=False)

    def _save(self, label, progress, *, preservation):
        directory = self.store.root / 'backups'
        directory.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='local-backup-', dir=self.store.root / 'runtime') as temporary:
            path = self._create(label, progress, Path(temporary), preservation=preservation)
            info = self._inspect_file(path, allow_preservation=preservation)
            prefix = 'LearnDesk-preservation-' if info.get('preservation') else 'LearnDesk-'
            filename = prefix + info['created_at'].replace(':', '').replace('-', '').replace('.', '') + '-' + uid() + '.zip'
            destination = directory / filename
            if destination.exists():
                raise ValueError('本地备份文件已存在，未覆盖原备份')
            # 同一数据根内完成校验后再移动；Windows rename 不覆盖同名文件。
            path.rename(destination)
            return {'name': destination.name, 'path': str(destination), 'bytes': destination.stat().st_size,
                    'sha256': info['fingerprint'], 'created_at': info['created_at'],
                    **({'preservation': info['preservation']} if info.get('preservation') else {})}

    def _create(self, label, progress, staging, *, preservation=False):
        # 作答日志会被同名替换，须与数据库一起取快照。大附件的复制、哈希与压缩仍在锁外进行。
        with self.store.lock:
            snapshot = staging / 'learndesk.sqlite3'
            with closing(sqlite3.connect(self.store.database.as_uri() + '?mode=ro', uri=True)) as original, closing(sqlite3.connect(snapshot)) as target:
                original.backup(target)
            files = {'learndesk.sqlite3': snapshot}
            for folder in ['assets', 'imports', 'journal']:
                for file in (self.store.directory / folder).rglob('*'):
                    if file.is_file() and not file.is_symlink() and not file.name.endswith('.pending'):
                        key = file.relative_to(self.store.directory).as_posix()
                        if folder == 'journal':
                            saved = staging / key
                            saved.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(file, saved)
                            files[key] = saved
                        else:
                            files[key] = file
        total_bytes = sum(file.stat().st_size for file in files.values() if file.is_file())
        completed_bytes = 0
        if progress:
            progress(phase='backup', message='正在备份数据库和原始资料',
                     completed_bytes=0, total_bytes=total_bytes)
        with closing(sqlite3.connect(snapshot)) as snapshot_db:
            snapshot_version = self.store.meta(snapshot_db, 'schema_version')
        manifest = {'format': 'learndesk-backup', 'version': 2, 'schema_version': snapshot_version,
                    'created_at': now(), 'label': label, 'files': {}}
        path = staging / 'backup.zip'
        with zipfile.ZipFile(path.with_suffix('.pending'), 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            for key, file in files.items():
                if not file.is_file():
                    continue
                digest, size = hashlib.sha256(), 0
                with file.open('rb') as source, archive.open(key, 'w', force_zip64=True) as target:
                    for block in iter(lambda: source.read(1024 * 1024), b''):
                        target.write(block)
                        digest.update(block)
                        size += len(block)
                        completed_bytes += len(block)
                        if progress:
                            progress(completed_bytes=completed_bytes)
                manifest['files'][key] = {'sha256': digest.hexdigest(), 'size': size}
            with closing(sqlite3.connect(snapshot.as_uri() + '?mode=ro', uri=True)) as snapshot_db:
                issues = validate_book_archive(snapshot_db, manifest['files'], allow_damaged=preservation)
                if preservation:
                    issues.extend(_record_issues(snapshot_db, preserve=True))
            if issues:
                manifest['preservation'] = {'restorable': False, 'issues': issues}
            archive.writestr('manifest.json', dumps(manifest))
        path.with_suffix('.pending').replace(path)
        return path

    @contextmanager
    def local_archive(self, path):
        yield Path(path)

    def inspect(self, path):
        with self.local_archive(path) as local:
            return self._inspect_file(local)

    def _inspect_file(self, path, *, allow_preservation=False):
        file = Path(path)
        if not file.is_file() or file.suffix.lower() != '.zip':
            raise ValueError('请选择知习的完整备份 ZIP')
        fingerprint = sha256_file(file)
        with zipfile.ZipFile(file) as archive:
            names = safe_members(archive)
            if 'manifest.json' not in names or archive.getinfo('manifest.json').file_size > 64 * 1024 * 1024:
                raise ValueError('备份缺少有效清单')
            manifest = json.loads(archive.read('manifest.json'))
            if manifest.get('format') != 'learndesk-backup' or manifest.get('version') not in (1, 2) or manifest.get('schema_version') != SCHEMA_VERSION:
                raise ValueError('备份格式或数据库版本不兼容')
            if 'preservation' in manifest and not allow_preservation:
                raise ValueError('此归档仅用于保全损坏数据，不能直接恢复')
            files = manifest.get('files')
            if not isinstance(files, dict) or set(files) != names - {'manifest.json'} or 'learndesk.sqlite3' not in files:
                raise ValueError('备份清单与文件不一致')
            total = 0
            for name, entry in files.items():
                allowed = ('assets/', 'imports/', 'journal/') if manifest['version'] == 2 else ('assets/', 'imports/')
                if name != 'learndesk.sqlite3' and not name.startswith(allowed):
                    raise ValueError('备份包含非数据文件')
                if not isinstance(entry, dict) or entry.get('size') != archive.getinfo(name).file_size:
                    raise ValueError('备份文件大小不一致')
                total += entry['size']
            if total > shutil.disk_usage(self.store.root).free * .8:
                raise ValueError('数据盘剩余空间不足以恢复并保留原数据')
            for name, entry in files.items():
                digest = hashlib.sha256()
                with archive.open(name) as handle:
                    for block in iter(lambda: handle.read(1024 * 1024), b''):
                        digest.update(block)
                if digest.hexdigest() != entry['sha256']:
                    raise ValueError('备份校验失败：' + name)
            # 清单只证明文件与清单一致，还要核对归档中的数据库书籍记录。
            with tempfile.TemporaryDirectory(prefix='book-backup-check-', dir=self.store.root / 'runtime') as temporary:
                snapshot = Path(temporary) / 'learndesk.sqlite3'
                with archive.open('learndesk.sqlite3') as source, snapshot.open('wb') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                with closing(sqlite3.connect(snapshot.as_uri() + '?mode=ro', uri=True)) as snapshot_db:
                    _check_snapshot_schema(snapshot_db)
                    issues = validate_book_archive(snapshot_db, files, allow_damaged=allow_preservation)
                    issues.extend(_record_issues(snapshot_db, preserve=allow_preservation))
            marker = manifest.get('preservation')
            if marker is not None:
                if not allow_preservation:
                    raise ValueError('此归档仅用于保全损坏数据，不能直接恢复')
                if not issues or marker != {'restorable': False, 'issues': issues}:
                    raise ValueError('保全归档的损坏标记与实际内容不一致')
            elif issues:
                raise ValueError('保全归档缺少损坏标记')
        return {'fingerprint': fingerprint, 'created_at': manifest['created_at'], 'files': len(files), 'bytes': total,
                **({'preservation': marker} if marker is not None else {})}

    def restore(self, request):
        with self.jobs.lock:
            if self.jobs.suspended:
                raise ValueError('已有恢复或退出操作正在执行')
            self.jobs.suspended = True
        try:
            return self._restore(request)
        finally:
            with self.jobs.lock:
                self.jobs.suspended = False

    def check_restore_target(self, generation):
        # 开考不会更改库代次。按后台截止时间核对，已到期的试卷先正常封卷。
        status = exams.active_status(self.store)
        if status['generation'] != generation:
            raise ValueError('数据已改变，请重新载入')
        if status['exam']:
            raise ValueError('考试仍在计时，请交卷后再恢复备份。')

    def _restore(self, request):
        with self.local_archive(request.path) as local:
            return self._restore_file(request, local)

    def _restore_file(self, request, local, *, empty_target=False):
        info = self._inspect_file(local)
        if info['fingerprint'] != request.fingerprint:
            raise ValueError('备份在预览后发生变化，请重新核对')
        self.check_restore_target(request.generation)
        self.jobs.cancel_all()
        # empty_target 仅供独立命令行恢复到刚创建、尚无用户数据的目录。
        with self.store.lock:
            # 预览或取消后台任务时，另一请求可能已通过入口检查并开始考试。
            # 复核与切库持有同一把 Store 锁，避免在两者之间插入新的开考事务。
            self.check_restore_target(request.generation)
            rollback = None if empty_target else self._save('恢复前数据保全', None, preservation=True)
            self.store.maintenance = True
            old_directory = self.store.directory
            new_directory = self.store.root / 'stores' / uid()
            try:
                new_directory.mkdir()
                with zipfile.ZipFile(local) as archive:
                    names = safe_members(archive)
                    manifest = json.loads(archive.read('manifest.json'))
                    for name in names - {'manifest.json'}:
                        destination = new_directory.joinpath(*PurePosixPath(name).parts)
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(name) as source, destination.open('wb') as target:
                            shutil.copyfileobj(source, target, 1024 * 1024)
                        if sha256_file(destination) != manifest['files'][name]['sha256']:
                            raise ValueError('恢复时发现文件发生变化，原数据保留')
                if sha256_file(local) != request.fingerprint:
                    raise ValueError('恢复期间备份文件发生变化，原数据保留')
                database = new_directory / 'learndesk.sqlite3'
                with closing(sqlite3.connect(database)) as db:
                    _check_snapshot_schema(db)
                    if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                        raise ValueError('恢复数据库完整性校验失败')
                    version = self.store.meta(db, 'schema_version')
                    if version != SCHEMA_VERSION or version != manifest['schema_version']:
                        raise ValueError('恢复数据库内部版本不兼容')
                    from .teacher_store import create_tables as create_teacher_tables, pause_recovered
                    from .material_schema import create_tables as create_material_tables
                    create_material_tables(db)
                    from .daily import create_tables as create_daily_tables, restore_privacy
                    create_daily_tables(db)
                    create_inquiry_tables(db)
                    if empty_target:
                        restore_privacy(self.store, db)
                    else:
                        with closing(sqlite3.connect(self.store.database.as_uri() + '?mode=ro', uri=True)) as prior:
                            restore_privacy(self.store, db, prior)
                    from .workbench_schema import create_tables as create_workbench_tables, interrupt_pending
                    create_workbench_tables(db)
                    interrupt_pending(db)
                    from .books_schema import create_tables as create_book_tables, interrupt_pending as interrupt_book_questions
                    create_book_tables(db)
                    interrupt_book_questions(db)
                    # 外部任务不是备份资产；恢复后的库不续接旧代次的推理结果。
                    db.execute('UPDATE workbench_questions SET remote_id=NULL,instance_id=NULL')
                    db.execute('CREATE INDEX IF NOT EXISTS ix_candidates_job_state ON candidates(job_id,reviewed,committed_id)')
                    db.execute("CREATE INDEX IF NOT EXISTS ix_jobs_parent ON jobs(json_extract(data,'$.parent_job'),kind)")
                    validate_database(db, new_directory)
                    pause_recovered(db)
                    previous_generation = self.store.meta(db, 'generation')
                    generation = uid()
                    self.store.set_meta(db, 'generation', generation)
                    self.store.set_meta(db, 'reading_assistant_consent', '')
                    db.execute("UPDATE jobs SET status='paused' WHERE status IN ('running','queued')")
                    from .store import adopt_import_jobs
                    adopt_import_jobs(db)
                    self.store.set_meta(db, 'schema_version', SCHEMA_VERSION)
                    db.commit()
                for folder in ['assets', 'imports', 'journal']:
                    (new_directory / folder).mkdir(exist_ok=True)
                # 连同异常退出和考试截止后的恢复文字保存；仅当前代次日志映射到新代次。
                for file in (new_directory / 'journal').glob('*.json'):
                    try:
                        raw = json.loads(file.read_text(encoding='utf-8'))
                        if isinstance(raw, dict) and raw.get('generation') == previous_generation:
                            raw['generation'] = generation
                            atomic_json(file, raw)
                    except (ValueError, UnicodeError):
                        pass  # 异常日志原样保留，由既有恢复流程显示待核对提示。
                recovered = type(self.store).__new__(type(self.store))
                recovered.root, recovered.directory = self.store.root, new_directory
                recovered.lock, recovered.maintenance = self.store.lock, False
                recovered.recover_journal()
                with closing(sqlite3.connect(database)) as db:
                    validate_database(db, new_directory)
                    validate_daily_readings(db)
                    validate_inquiries(db)
                    feedback_blocked = self.store.meta(db, 'daily_feedback_blocked')
                # 独立交接入口不启动数据库。切换到其他学习库时，文件开关也必须同步暂停。
                # 既有交接文件和签收记录原样保留。所有归档校验通过后才更新开关。
                from . import daily_archive
                folder = self.store.root / 'daily'
                previous = None
                if feedback_blocked and (folder / 'source.json').exists():
                    previous = daily_archive.connection(folder)
                    if previous['feedback']:
                        daily_archive.write_json(folder / 'source.json', {**previous, 'feedback': False})
                try:
                    atomic_json(self.store.root / 'current.json', {'store': new_directory.name, 'generation': generation})
                except Exception:
                    if previous and previous['feedback']:
                        daily_archive.write_json(folder / 'source.json', previous)
                    raise
                self.store.directory = new_directory
            except Exception:
                self.store.directory = old_directory
                raise
            finally:
                self.store.maintenance = False
            message = '已恢复学习记录和托管文件，恢复前的数据也已保留。外部视频只保存地址和播放进度，文件移动后请重新选择。'
            if rollback and rollback.get('preservation'):
                issues = rollback['preservation']['issues']
                damaged = [item['title'] for item in issues if item['status'] == 'damaged']
                books = len(issues) - len(damaged)
                if books:
                    missing = sum(item['status'] == 'missing' for item in issues)
                    message += f' 恢复前有 {books} 本书的原件异常，其中 {missing} 本缺失。'
                if damaged:
                    message += ' 恢复前的' + '、'.join(damaged) + '记录异常，已保留原始数据。'
                message += '请检查保全记录，这份保全归档无法直接恢复。'
            if feedback_blocked:
                message += ' 本机学习反馈已暂停，确认资料库后可自行重新开启。'
            return {'generation': generation, 'rollback': rollback, 'message': message}

    def list(self):
        result = []
        for file in sorted((self.store.root / 'backups').glob('*.zip'), reverse=True):
            if not file.is_file():
                continue
            item = {'name': '本机备份 · ' + file.name, 'path': str(file), 'bytes': file.stat().st_size}
            marked = file.name.startswith('LearnDesk-preservation-')
            try:
                with zipfile.ZipFile(file) as archive:
                    info = archive.getinfo('manifest.json')
                    if info.file_size > 10 * 1024 * 1024:
                        raise ValueError('归档清单过大')
                    manifest = json.loads(archive.read(info))
                    if not isinstance(manifest, dict):
                        raise ValueError('归档清单无效')
                    if manifest.get('format') != 'learndesk-backup':
                        raise ValueError('这份归档不属于当前应用')
                    if isinstance(manifest.get('created_at'), str):
                        item['created_at'] = manifest['created_at']
                    if isinstance(manifest.get('label'), str):
                        item['label'] = manifest['label']
                    marked = marked or 'preservation' in manifest
                    marker = manifest.get('preservation')
                    if marked:
                        issues = marker.get('issues') if isinstance(marker, dict) else None
                        if not isinstance(issues, list) or any(not isinstance(issue, dict) or issue.get('status') not in ('missing', 'changed', 'damaged') for issue in issues):
                            raise ValueError('保全记录无效')
                        item['preservation'] = {'restorable': False, 'issues': [
                            {'title': str(issue.get('title') or ''), 'path': issue.get('path') if isinstance(issue.get('path'), str) else None, 'status': issue['status']}
                            for issue in issues]}
            except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError):
                if marked:
                    item['preservation'] = {'restorable': False, 'issues': None}
            result.append(item)
        return result
