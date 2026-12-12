"""批次调度只投递一份文件。正式题目只由经过预检的原子提交写入。"""
import hashlib
import json
from pathlib import Path
import shutil
import threading
from . import documents
from .import_models import SheetMapping
from .imports import normalized, question_fingerprint
from .models import Question
from .store import dumps, now, uid


class ImportBatches:
    def __init__(self, imports):
        self.imports = imports
        self.store, self.jobs = imports.store, imports.jobs
        self.stop_event = threading.Event()
        self.thread = None
        self.commit_lock = threading.Lock()
        self.jobs.before_cancel_all = self.stop

    def start(self):
        with self.jobs.lock:
            if self.thread and self.thread.is_alive():
                return
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.dispatch, daemon=True, name='import-batch-dispatch')
            self.thread.start()

    def stop(self):
        # 与投递使用同一把锁，退出返回后不会再出现迟到的子任务。
        with self.jobs.lock:
            self.stop_event.set()
            thread = self.thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=5)
            if thread.is_alive():
                raise ValueError('导入队列尚未停止，请稍后重试')

    def create(self, request):
        files = [Path(path).resolve() for path in request.paths]
        if len({str(file).casefold() for file in files}) != len(files):
            raise ValueError('本批选择了重复文件，请移除重复项')
        for file in files:
            if file.suffix.lower() in ('.doc', '.xls'):
                raise ValueError('请先将 DOC / XLS 另存为 DOCX / XLSX：' + file.name)
            if not file.is_file() or file.suffix.lower() not in documents.FORMATS:
                raise ValueError('文件不存在或格式不受支持：' + file.name)
        if sum(file.stat().st_size for file in files) * 2 > shutil.disk_usage(self.store.root).free:
            raise ValueError('数据盘空间不足以保存本批原件及解析结果')
        batch_id = uid()
        with self.jobs.lock, self.store.transaction(request.generation) as db:
            if self.jobs.suspended:
                raise ValueError('后台任务正在停止，请稍后添加资料')
            bank = db.execute('SELECT title FROM banks WHERE id=?', (request.bank_id,)).fetchone()
            if not bank:
                raise ValueError('目标题库不存在')
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (batch_id, 'import_batch', 'running', dumps({'bank_id': request.bank_id, 'bank_title': bank[0], 'name': f'{len(files)} 份资料', 'message': '正在保存源文件'}), now()))
            for file in files:
                payload = request.model_dump(exclude={'paths', 'generation'})
                payload.update(parent_job=batch_id, path=str(file), name=file.name, stage='snapshot', completed_pages=0, saved_bytes=0, total_bytes=file.stat().st_size,
                               message='等待保存源文件', pending='', chapter='未分章', page_cursor=request.page_start)
                db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (uid(), 'import', 'paused', dumps(payload), now()))
        self.start()
        return batch_id

    def create_from_document(self, request, document_id):
        """复用已经受管的原件，任务 ID 与来源 ID 各自固定。"""
        batch_id, file_id = uid(), uid()
        with self.jobs.lock, self.store.transaction(request.generation) as db:
            if self.jobs.suspended:
                raise ValueError('后台任务正在停止，请稍后添加资料')
            bank = db.execute('SELECT title FROM banks WHERE id=?', (request.bank_id,)).fetchone()
            document = db.execute('SELECT * FROM documents WHERE id=?', (document_id,)).fetchone()
            if not bank or not document:
                raise ValueError('目标题库或来源文档不存在')
            file = (self.store.directory / document['path']).resolve()
            if not file.is_relative_to(self.store.directory / 'assets') or not file.is_file():
                raise ValueError('受管原件不存在或路径无效')
            payload = request.model_dump(exclude={'generation'})
            payload.update(parent_job=batch_id, document_id=document_id, name=document['name'], path=str(file),
                           snapshot_path=document['path'], snapshot_sha256=document['sha256'],
                           stage='waiting', completed_pages=0, saved_bytes=file.stat().st_size, total_bytes=file.stat().st_size,
                           total_pages=document['pages'], message='原件已固定，等待解析', pending='', chapter='未分章', page_cursor=request.page_start)
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (batch_id, 'import_batch', 'running', dumps({'bank_id': request.bank_id, 'bank_title': bank[0], 'name': document['name'], 'message': '已复用原件'}), now()))
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (file_id, 'import', 'paused', dumps(payload), now()))
        self.start()
        return batch_id

    def dispatch(self):
        while not self.stop_event.wait(.15):
            try:
                with self.jobs.lock:
                    if self.stop_event.is_set() or self.jobs.suspended:
                        continue
                    if any(context.kind == 'import' for _, context in self.jobs.running.values()):
                        continue
                    with self.store.transaction() as db:
                        parents = [row['id'] for row in db.execute("SELECT id FROM jobs WHERE kind='import_batch' AND status='running' ORDER BY created_at")]
                        chosen = None
                        for batch_id in parents:
                            children = list(db.execute("SELECT * FROM jobs WHERE kind='import' AND json_extract(data,'$.parent_job')=? ORDER BY rowid", (batch_id,)))
                            eligible = [row for row in children if row['status'] != 'failed' and not json.loads(row['data']).get('file_paused') and json.loads(row['data']).get('stage') in ('snapshot', 'waiting')]
                            eligible.sort(key=lambda row: json.loads(row['data'])['stage'] != 'snapshot')
                            if eligible:
                                chosen = eligible[0]['id']
                                break
                            if children and all(row['status'] not in ('running', 'queued') for row in children):
                                db.execute("UPDATE jobs SET status='done' WHERE id=?", (batch_id,))
                    if chosen:
                        self.jobs.resume(chosen, self.run_file)
            except Exception:
                import logging
                logging.exception('批次投递失败，文件与候选已保留')
                self.stop_event.wait(1)

    def snapshot(self, context, data):
        file = Path(data['path'])
        suffix = file.suffix.lower()
        folder = self.store.directory / ('imports' if suffix in ('.json', '.zip') else 'assets') / context.id
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ('source' + suffix)
        pending = folder / ('source' + suffix + '.pending')
        digest, saved = hashlib.sha256(), 0
        context.update(message='正在保存源文件', saved_bytes=0)
        with file.open('rb') as source, pending.open('wb') as output:
            while block := source.read(1024 * 1024):
                context.check()
                output.write(block)
                digest.update(block)
                saved += len(block)
                context.update(saved_bytes=saved)
            output.flush()
            import os
            os.fsync(output.fileno())
        context.check()
        pending.replace(target)
        changes = {'snapshot_path': target.relative_to(self.store.directory).as_posix(), 'snapshot_sha256': digest.hexdigest(), 'stage': 'waiting', 'message': '原件已保存，等待解析'}
        if suffix not in ('.json', '.zip'):
            pages = 0
            if suffix == '.pdf':
                from .imports import PDF_LOCK, pdfium
                with PDF_LOCK, pdfium.PdfDocument(target) as pdf:
                    pages = len(pdf)
            with self.store.transaction(context.generation) as db:
                db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)', (context.id, data['name'], target.relative_to(self.store.directory).as_posix(), pages, digest.hexdigest()))
            changes.update(document_id=context.id, total_pages=pages)
        else:
            changes.update(package_path=target.relative_to(self.store.directory).as_posix(), package_sha256=digest.hexdigest())
        context.update(**changes)

    def run_file(self, context, data):
        if data['stage'] == 'snapshot':
            return self.snapshot(context, data)
        file = self.store.directory / data['snapshot_path']
        from .backup import sha256_file
        if not file.is_file() or sha256_file(file) != data['snapshot_sha256']:
            raise ValueError('原件快照缺失或已变化，未继续解析')
        context.update(message='正在解析原件快照')
        if file.suffix.lower() in ('.pdf', '.json', '.zip'):
            self.imports.run(context, dict(data, path=str(file)))
            context.update(stage='review')
            return
        else:
            preview_file = file.parent / 'preview.json'
            document_id = data['document_id']
            preview = documents.load_preview(self.store, document_id) if preview_file.is_file() else documents.normalize(context, self.store, file)
            if preview['kind'] == 'sheet' and not data.get('mapping'):
                context.update(stage='mapping', message='原文已保存，请确认工作表与字段映射')
                return
            iterator = documents.sheet_candidates(preview, data['mapping'], data['bank_id'], document_id) if preview['kind'] == 'sheet' else documents.text_candidates(preview, data['bank_id'], document_id)
            count = 0
            pending = []
            for count, (question, warning) in enumerate(iterator, 1):
                context.check()
                key = hashlib.sha256((context.id + ':' + str(count)).encode()).hexdigest()
                pending.append((question, key, warning))
                if count % 100 == 0:
                    with self.store.transaction(context.generation) as db:
                        context.check()
                        for item, candidate_id, note in pending:
                            self.imports.insert_candidate(db, context.id, item, candidate_id, note)
                    pending.clear()
                    context.update(completed_pages=count, message=f'已提取 {count} 道待校对候选')
            if pending:
                with self.store.transaction(context.generation) as db:
                    context.check()
                    for item, candidate_id, note in pending:
                        self.imports.insert_candidate(db, context.id, item, candidate_id, note)
            context.update(completed_pages=count)
        context.update(stage='review', message='解析完成，请校对后入库')

    def list(self):
        with self.store.transaction() as db:
            parents = list(db.execute("SELECT * FROM jobs WHERE kind='import_batch' ORDER BY created_at DESC"))
            result = []
            for row in parents:
                data = json.loads(row['data'])
                files = []
                for child in db.execute("SELECT * FROM jobs WHERE kind='import' AND json_extract(data,'$.parent_job')=? ORDER BY rowid", (row['id'],)):
                    item = json.loads(child['data'])
                    counts = db.execute("""SELECT COUNT(*),COALESCE(SUM(reviewed),0),COUNT(committed_id),
                                          COUNT(CASE WHEN reviewed=1 AND committed_id IS NULL THEN 1 END),
                                          COUNT(CASE WHEN substr(committed_id,1,7)='merged:' THEN 1 END)
                                          FROM candidates WHERE job_id=?""", (child['id'],)).fetchone()
                    files.append({'id': child['id'], 'name': item['name'], 'status': child['status'], 'stage': item.get('stage', 'review'), 'message': item.get('message', ''),
                                  'paused': bool(item.get('file_paused')),
                                  'document_id': item.get('document_id', ''), 'count': counts[0], 'reviewed': counts[1], 'committed': counts[2],
                                  'reviewed_pending': counts[3], 'merged': counts[4],
                                  'completed': item.get('completed_pages', 0), 'total': item.get('total_selected', item.get('total_pages', 0)),
                                  'saved_bytes': item.get('saved_bytes', 0), 'total_bytes': item.get('total_bytes', 0)})
                bank = db.execute('SELECT title FROM banks WHERE id=?', (data['bank_id'],)).fetchone()
                result.append({'id': row['id'], 'bank_id': data['bank_id'], 'bank_title': data['bank_title'], 'current_bank_title': bank[0] if bank else data['bank_title'], 'status': row['status'], 'created_at': row['created_at'], 'files': files})
            return result

    def action(self, batch_id, request, resume):
        with self.jobs.lock, self.store.transaction(request.generation) as db:
            if not db.execute("SELECT 1 FROM jobs WHERE id=? AND kind='import_batch'", (batch_id,)).fetchone():
                raise ValueError('批次不存在')
            children = list(db.execute("SELECT * FROM jobs WHERE kind='import' AND json_extract(data,'$.parent_job')=?", (batch_id,)))
            if request.file_id and not any(row['id'] == request.file_id for row in children):
                raise ValueError('文件不属于本批次')
            for row in children:
                if request.file_id and row['id'] != request.file_id:
                    continue
                data = json.loads(row['data'])
                if resume:
                    data['file_paused'] = False
                    # 已解析、待映射和已校对文件不重新生成候选。
                    status = 'paused' if row['id'] not in self.jobs.running and data.get('stage') in ('snapshot', 'waiting') else row['status']
                    db.execute('UPDATE jobs SET status=?,data=? WHERE id=?', (status, dumps(data), row['id']))
                else:
                    if request.file_id:
                        data['file_paused'] = True
                        db.execute('UPDATE jobs SET data=? WHERE id=?', (dumps(data), row['id']))
                    self.jobs.cancel(row['id'])
            if resume or not request.file_id:
                db.execute('UPDATE jobs SET status=? WHERE id=?', ('running' if resume else 'paused', batch_id))
        if resume:
            self.start()

    def mapping(self, file_id):
        with self.store.transaction() as db:
            row = db.execute("SELECT data FROM jobs WHERE id=? AND kind='import'", (file_id,)).fetchone()
            if not row:
                raise ValueError('文件任务不存在')
            data = json.loads(row[0])
        preview = documents.load_preview(self.store, data.get('document_id', ''))
        if preview['kind'] != 'sheet':
            raise ValueError('只有 Excel / CSV 需要字段映射')
        return {'sheets': [{'name': sheet['name'], 'total_rows': len(sheet['rows']), 'rows': [row['values'] for row in sheet['rows'][:12]]} for sheet in preview['sheets']], 'mapping': data.get('mapping', [])}

    def save_mapping(self, file_id, request):
        with self.store.transaction(request.generation) as db:
            row = db.execute("SELECT data FROM jobs WHERE id=? AND kind='import'", (file_id,)).fetchone()
            if not row:
                raise ValueError('文件任务不存在')
            document_id = json.loads(row[0]).get('document_id', '')
        preview = documents.load_preview(self.store, document_id)
        with self.jobs.lock, self.store.transaction(request.generation) as db:
            row = db.execute('SELECT data FROM jobs WHERE id=?', (file_id,)).fetchone()
            if not row:
                raise ValueError('文件任务不存在')
            data = json.loads(row[0])
            if data.get('stage') != 'mapping' or file_id in self.jobs.running:
                raise ValueError('只能为等待映射的文件确认字段')
            names = {sheet['name']: sheet['rows'] for sheet in preview['sheets']}
            if len({sheet.sheet for sheet in request.sheets}) != len(request.sheets):
                raise ValueError('工作表映射不能重复')
            for mapping in request.sheets:
                rows = names.get(mapping.sheet)
                if not rows or mapping.header_row >= len(rows):
                    raise ValueError('表头位置无效，或表头后没有数据')
                width = max(len(row['values']) for row in rows)
                columns = [value for key, value in mapping.model_dump().items() if key not in ('sheet', 'header_row', 'options') and value is not None] + mapping.options
                if any(column >= width for column in columns):
                    raise ValueError('映射列超过工作表范围')
                if len(mapping.options) != len(set(mapping.options)):
                    raise ValueError('选项列不能重复')
                mapping.options.sort()
            data.update(mapping=[sheet.model_dump() for sheet in request.sheets], stage='waiting', message='字段映射已保存，等待解析')
            db.execute("UPDATE jobs SET status='paused',data=? WHERE id=?", (dumps(data), file_id))
            db.execute("UPDATE jobs SET status='running' WHERE id=? AND status='done'", (data['parent_job'],))
        self.start()

    def candidate_page(self, batch_id, file_id, search, state, page, page_size):
        if not 1 <= page_size <= 200 or page < 1 or state not in ('all', 'pending', 'reviewed', 'committed', 'merged'):
            raise ValueError('分页或筛选参数无效')
        where = ["json_extract(j.data,'$.parent_job')=?"]
        args = [batch_id]
        if file_id:
            where.append('c.job_id=?'); args.append(file_id)
        if search:
            where.append("(instr(lower(json_extract(c.data,'$.question.title')),lower(?))>0 OR instr(lower(json_extract(j.data,'$.name')),lower(?))>0)"); args.extend([search, search])
        if state == 'pending':
            where.append('c.reviewed=0 AND c.committed_id IS NULL')
        elif state == 'reviewed':
            where.append('c.reviewed=1 AND c.committed_id IS NULL')
        elif state == 'committed':
            where.append("c.committed_id IS NOT NULL AND substr(c.committed_id,1,7)<>'merged:'")
        elif state == 'merged':
            where.append("substr(c.committed_id,1,7)='merged:'")
        condition = ' AND '.join(where)
        with self.store.transaction() as db:
            total = db.execute('SELECT COUNT(*) FROM candidates c JOIN jobs j ON j.id=c.job_id WHERE ' + condition, args).fetchone()[0]
            rows = db.execute("SELECT c.id,c.job_id,c.reviewed,c.committed_id,json_extract(c.data,'$.question.title') title,json_extract(c.data,'$.question.chapter') chapter,json_extract(c.data,'$.question.source') source,json_extract(c.data,'$.warning') warning FROM candidates c JOIN jobs j ON j.id=c.job_id WHERE " + condition + ' ORDER BY c.rowid LIMIT ? OFFSET ?', [*args, page_size, (page-1)*page_size])
            items = [dict(row, source=json.loads(row['source']) if row['source'] else None, warning=row['warning'] or '') for row in rows]
        return {'items': items, 'total': total, 'page': page, 'page_size': page_size}

    def detail(self, candidate_id):
        with self.store.transaction() as db:
            row = db.execute('SELECT * FROM candidates WHERE id=?', (candidate_id,)).fetchone()
            if not row:
                raise ValueError('候选不存在')
            data = json.loads(row['data'])
            return {'id': row['id'], 'job_id': row['job_id'], 'question': data['question'], 'warning': data.get('warning', ''), 'reviewed': bool(row['reviewed']), 'committed_id': row['committed_id'], 'allow_conflict': data.get('allow_conflict', False)}

    def inspect_selection(self, db, batch_id, ids):
        parent = db.execute("SELECT data FROM jobs WHERE id=? AND kind='import_batch'", (batch_id,)).fetchone()
        if not parent or not ids or len(ids) != len(set(ids)):
            raise ValueError('批次或候选选择无效')
        bank_id = json.loads(parent[0])['bank_id']
        existing = [json.loads(row[0]) for row in db.execute('SELECT data FROM questions WHERE bank_id=?', (bank_id,))]
        fingerprints = {question_fingerprint(q, self.store): q['id'] for q in existing}
        titles = {normalized(q['title']) for q in existing}
        sources = {q['source_id'] for q in existing if q['source_id']}
        prepared, duplicates, issues, snapshot = [], [], [], []
        source_cache = {}
        for candidate_id in sorted(ids):
            row = db.execute("SELECT c.*,json_extract(j.data,'$.parent_job') parent FROM candidates c JOIN jobs j ON j.id=c.job_id WHERE c.id=?", (candidate_id,)).fetchone()
            if not row or row['parent'] != batch_id:
                raise ValueError('候选不属于本批次，请重新选择')
            data = json.loads(row['data'])
            snapshot.append([row['id'], data, row['reviewed'], row['committed_id']])
            question = Question.model_validate(data['question'])
            try:
                if question.bank_id != bank_id:
                    raise ValueError('候选目标题库与批次不一致')
                if row['committed_id']:
                    raise ValueError('该候选已经入库或已合并')
                if not row['reviewed']:
                    raise ValueError('尚未标记已校对')
                question.require_answer()
                for attachment in question.attachments:
                    self.imports.asset(attachment)
                self.imports.validate_source(question.source, db, source_cache)
                fingerprint = question_fingerprint(question.model_dump(), self.store)
                if fingerprint in fingerprints:
                    duplicates.append((candidate_id, fingerprints[fingerprint]))
                    continue
                if normalized(question.title) in titles and not data.get('allow_conflict'):
                    raise ValueError('同题干内容有差异，请校对并确认另存为一道题')
                if question.source_id and question.source_id in sources:
                    raise ValueError('来源编号已被其他题目使用')
                question.id, question.version = uid(), 1
                question.source_id = question.source_id or candidate_id
                fingerprints[fingerprint] = question.id
                titles.add(normalized(question.title)); sources.add(question.source_id)
                prepared.append((candidate_id, question))
            except ValueError as error:
                issues.append({'id': candidate_id, 'title': question.title, 'message': str(error)})
        digest = hashlib.sha256(dumps([batch_id, bank_id, snapshot]).encode()).hexdigest()
        return {'digest': digest, 'selected': len(ids), 'ready': len(prepared), 'duplicates': len(duplicates), 'issues': issues}, prepared, duplicates

    def preflight(self, batch_id, request):
        with self.store.transaction(request.generation) as db:
            return self.inspect_selection(db, batch_id, request.ids)[0]

    def commit(self, batch_id, request):
        commit_id = 'import-commit-' + request.request_id
        signature = hashlib.sha256(dumps([batch_id, sorted(request.ids), request.digest]).encode()).hexdigest()
        # 一个提交跨越备份与事务；并发同请求只产生一次正常备份。
        with self.commit_lock:
            with self.store.transaction(request.generation) as db:
                prior = db.execute('SELECT data FROM jobs WHERE id=?', (commit_id,)).fetchone()
                if prior:
                    saved = json.loads(prior[0])
                    if saved['signature'] != signature:
                        raise ValueError('提交编号已用于另一份内容，请重新预检')
                    return saved['result']
                check, _, _ = self.inspect_selection(db, batch_id, request.ids)
                if check['digest'] != request.digest or check['issues']:
                    raise ValueError('候选内容已变化或仍有问题，请重新预检')
            self.imports.backups.create('批量题目入库前')
            with self.store.transaction(request.generation) as db:
                check, prepared, duplicates = self.inspect_selection(db, batch_id, request.ids)
                if check['digest'] != request.digest or check['issues']:
                    raise ValueError('备份期间候选或题库发生变化，请重新预检；本次未写入题目')
                position = db.execute('SELECT COALESCE(MAX(position),0)+1 FROM questions').fetchone()[0]
                for offset, (candidate_id, question) in enumerate(prepared):
                    db.execute('INSERT INTO questions VALUES(?,?,?,?)', (question.id, question.bank_id, dumps(question.model_dump()), position+offset))
                    db.execute('UPDATE candidates SET committed_id=? WHERE id=?', (question.id, candidate_id))
                for candidate_id, question_id in duplicates:
                    db.execute('UPDATE candidates SET committed_id=? WHERE id=?', (question_id, candidate_id))
                result = {'request_id': request.request_id, 'imported': len(prepared), 'duplicates': len(duplicates)}
                db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (commit_id, 'import_commit', 'done', dumps({'parent_job': batch_id, 'signature': signature, 'result': result}), now()))
                return result
