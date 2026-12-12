"""PDF/标准题库包导入。候选与正式题库隔离，确认后才按批次事务入库。"""
import hashlib
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import threading
import zipfile
import pypdfium2 as pdfium
from .backup import safe_members, sha256_file
from .models import Question, Source
from .store import dumps, now, uid
from .processes import OwnedProcess

PDF_LOCK = threading.RLock()

QUESTION_START = re.compile(r'^\s*(?:【\s*问\s*([0-9０-９]+)\s*】|(?:(?:试题|第)\s*)?(\d{1,8})\s*[-—、.．](?!\d))\s*(.*)')
CHAPTER = re.compile(r'^\s*(第[一二三四五六七八九十百\d]+章[^\n]{0,80})')


def normalized(value):
    return re.sub(r'\s+', '', value).lower()


def question_fingerprint(question, store):
    fields = {key: question[key] for key in ['title', 'question_type', 'options', 'correct', 'reference', 'material', 'explanation']}
    fields['parts'] = question.get('parts', [])
    fields['attachments'] = [sha256_file(store.directory / path) for path in question['attachments']]
    return hashlib.sha256(dumps(fields).encode()).hexdigest()


def extract_page(file, number, layout):
    with PDF_LOCK, pdfium.PdfDocument(file) as document:
        page = document[number - 1]
        text_page = page.get_textpage()
        try:
            if layout == 'double':
                width, height = page.get_size()
                return text_page.get_text_bounded(left=0, right=width / 2, bottom=0, top=height) + '\n' + text_page.get_text_bounded(left=width / 2, right=width, bottom=0, top=height)
            return text_page.get_text_bounded()
        finally:
            text_page.close()
            page.close()


def parse_question(text, bank_id, chapter, number, source, infer_numbered_answer=False):
    text = text.strip()
    match = QUESTION_START.match(text.splitlines()[0]) if text else None
    if match:
        text = match.group(3) + '\n' + '\n'.join(text.splitlines()[1:])
    answer_match = re.search(r'(?:【\s*(?:参考)?答案\s*】\s*[:：]?|(?:参考答案|答案)\s*[:：])', text)
    explanation = ''
    reference = ''
    if answer_match:
        reference = text[answer_match.end():].strip()
        text = text[:answer_match.start()].strip()
        explanation_match = re.search(r'(?:【[^】]*解析】|(?:答案解析|解析)\s*[:：])', reference)
        if explanation_match:
            explanation = reference[explanation_match.end():].strip()
            reference = reference[:explanation_match.start()].strip()
    options = []
    option_matches = list(re.finditer(r'(?:^|[\n\r]|\s)([A-H])[.、．:：]\s*', text))
    if len(option_matches) >= 2:
        for index, item in enumerate(option_matches):
            end = option_matches[index + 1].start() if index + 1 < len(option_matches) else len(text)
            options.append({'id': item.group(1), 'text': text[item.end():end].strip() or '待补充选项'})
        title = text[:option_matches[0].start()].strip()
        letters = re.fullmatch(r'\s*([A-H](?:[\s、,，]*[A-H])*)\s*[。.]?\s*', reference)
        correct = list(dict.fromkeys(re.findall('[A-H]', letters.group(1)))) if letters else []
        question_type = 'multiple_choice' if len(correct) > 1 or '多选' in title else 'single_choice'
        return Question(bank_id=bank_id, chapter=chapter, number=number, title=title or '待校对题干',
                        question_type=question_type, options=options, correct=correct,
                        explanation=explanation, source=source)
    if reference in ['正确', '错误', '对', '错', '√', '×']:
        return Question(bank_id=bank_id, chapter=chapter, number=number, title=text,
                        question_type='true_false', correct=['true' if reference in ['正确', '对', '√'] else 'false'], explanation=explanation, source=source)
    # 旧必背资料中紧随题干的分条内容可提取为参考答案，仍需人工确认。
    if infer_numbered_answer and not reference:
        numbered = re.search(r'(?:^|\n)\s*[（(][1一][)）]', text)
        if numbered:
            reference = text[numbered.start():].strip()
            text = text[:numbered.start()].strip()
    return Question(bank_id=bank_id, chapter=chapter, number=number, title=text or '待校对题干', reference=reference, explanation=explanation, source=source)


class Imports:
    def __init__(self, store, jobs, backups, ai):
        self.store, self.jobs, self.backups, self.ai = store, jobs, backups, ai

    def create(self, request):
        file = Path(request.path).resolve()
        if not file.is_file() or file.suffix.lower() not in ['.pdf', '.json', '.zip']:
            raise ValueError('请选择 PDF、题库 JSON 或题库 ZIP')
        with self.store.transaction() as db:
            if not db.execute('SELECT 1 FROM banks WHERE id=?', (request.bank_id,)).fetchone():
                raise ValueError('请选择目标题库')
        data = request.model_dump()
        data.update(name=file.name, completed_pages=0, message='等待解析', pending='', chapter='未分章', page_cursor=request.page_start)
        return self.jobs.create('import', data, self.run)

    def copy_document(self, context, file):
        destination = self.store.directory / 'assets' / (context.id + '.pdf')
        digest = hashlib.sha256()
        if file.stat().st_size * 2 > shutil.disk_usage(self.store.root).free:
            raise ValueError('数据盘空间不足以保存这份资料')
        pending = destination.with_suffix('.pending')
        with file.open('rb') as source, pending.open('wb') as target:
            while block := source.read(1024 * 1024):
                context.check()
                target.write(block)
                digest.update(block)
        with self.store.lock:
            context.check()
            pending.replace(destination)
        with PDF_LOCK, pdfium.PdfDocument(destination) as doc:
            pages = len(doc)
        with self.store.transaction(context.generation) as db:
            db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)', (context.id, file.name, destination.relative_to(self.store.directory).as_posix(), pages, digest.hexdigest()))
        context.update(document_id=context.id, total_pages=pages)
        return context.id, destination, pages

    def run(self, context, data):
        file = Path(data['path'])
        if file.suffix.lower() != '.pdf':
            return self.run_package(context, data)
        if data.get('document_id'):
            with self.store.transaction(context.generation) as db:
                document = dict(db.execute('SELECT * FROM documents WHERE id=?', (data['document_id'],)).fetchone())
            doc_id, local_file, total = document['id'], self.store.directory / document['path'], document['pages']
        else:
            doc_id, local_file, total = self.copy_document(context, file)
        end = min(data.get('page_end') or total, total)
        cursor = data.get('page_cursor', data['page_start'])
        if data['page_start'] > end:
            raise ValueError('起始页超过 PDF 范围')
        context.update(page_end=end, total_selected=end - data['page_start'] + 1, message='正在识别；未校对题目不会自动入库')
        pending = data.get('pending', '')
        pending_page = data.get('pending_page', cursor)
        number = data.get('pending_number', '')
        chapter = data.get('chapter', '未分章')
        pending_chapter = data.get('pending_chapter', chapter)
        job_folder = self.store.directory / 'imports' / context.id
        job_folder.mkdir(parents=True, exist_ok=True)
        ocr_pages = {}
        empty_pages = data.get('empty_pages', 0)
        with contextlib.nullcontext():
            for page_number in range(cursor, end + 1):
                context.check()
                context.update(message=f"正在{'CPU 识别' if data['ocr'] else '提取文字'}：第 {page_number} / {end} 页")
                if data['ocr']:
                    if page_number not in ocr_pages:
                        ocr_pages = self.ocr(context, local_file, page_number, min(page_number + 4, end), job_folder)
                    text = ocr_pages.get(page_number, '')
                else:
                    text = extract_page(local_file, page_number, data.get('layout'))
                if not text.strip():
                    empty_pages += 1
                with self.store.lock:
                    context.check()
                    (job_folder / f'page-{page_number}.txt').write_text(text, encoding='utf-8')
                additions = []
                for line in text.splitlines():
                    if re.search(r'公众号|taobao\.|内部辅导资料|侵权必究', line, re.I):
                        continue
                    heading = CHAPTER.match(line)
                    if heading:
                        chapter = heading.group(1).strip()
                        continue
                    match = QUESTION_START.match(line)
                    if match:
                        if pending.strip():
                            additions.append((pending, pending_page, page_number, number, pending_chapter))
                        pending, pending_page, number = line, page_number, match.group(1) or match.group(2)
                        pending_chapter = chapter
                    elif pending:
                        pending += '\n' + line
                    elif line.strip():
                        # 未识别题号也保留为待校对内容，避免整页材料静默消失。
                        pending, pending_page, number, pending_chapter = line, page_number, '', chapter
                if page_number == end and pending.strip():
                    additions.append((pending, pending_page, page_number, number, pending_chapter))
                    pending = ''
                # 候选与解析游标同一事务，异常退出后重试不会重复生成。
                with self.store.transaction(context.generation) as db:
                    for raw, start, finish, question_number, section in additions:
                        source = Source(document_id=doc_id, page_start=start, page_end=finish)
                        warning = '原文可能包含双栏顺序、OCR错字或跨页内容，请对照原页核对'
                        try:
                            question = parse_question(raw[:50000], data['bank_id'], section, question_number, source)
                        except ValueError:
                            question = Question(bank_id=data['bank_id'], chapter=section[:200], number=question_number, title=raw[:50000], source=source)
                            warning += '；题目结构无法确认，需人工整理'
                        if len(raw) > 50000:
                            warning += '；原文过长，候选只展示前段，请对照原页分段整理'
                        key = hashlib.sha256((context.id + str(start) + raw).encode()).hexdigest()
                        self.insert_candidate(db, context.id, question, key, warning)
                    current = json.loads(db.execute('SELECT data FROM jobs WHERE id=?', (context.id,)).fetchone()[0])
                    current.update(page_cursor=page_number + 1, completed_pages=page_number - data['page_start'] + 1,
                                   pending=pending, pending_page=pending_page, pending_number=number, chapter=chapter, pending_chapter=pending_chapter, empty_pages=empty_pages)
                    db.execute('UPDATE jobs SET data=? WHERE id=?', (dumps(current), context.id))
        message = '解析完成，请校对候选；未识别的题可手工新增或用本地 AI 整理原页'
        if empty_pages:
            message += f'；{empty_pages} 页没有可提取文字，请对照原页，必要时使用 OCR 解析副本'
        context.update(message=message)

    def ocr(self, context, pdf, start, end, job_folder):
        # OCR 为可选的独立环境，不从其他应用的安装目录加载运行时。
        python = Path(os.environ.get('LEARNDESK_MINERU_PYTHON', str(self.store.root / 'tools' / 'mineru' / 'Scripts' / 'python.exe')))
        config = Path(os.environ.get('LEARNDESK_MINERU_CONFIG', str(self.store.root / 'tools' / 'mineru' / 'mineru.json')))
        if not python.is_file() or not config.is_file():
            raise ValueError('未找到 LearnDesk 独立的本地 MinerU 环境；未下载模型，可先使用文字提取或手工整理')
        output = self.store.root / 'runtime' / context.id / f'ocr-{start}-{end}-{uid()[:6]}'
        output.mkdir(parents=True)
        environment = os.environ.copy()
        environment.update(MINERU_MODEL_SOURCE='local', MINERU_TOOLS_CONFIG_JSON=str(config), MINERU_DEVICE_MODE='cpu',
                           OMP_NUM_THREADS='4', MKL_NUM_THREADS='4', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
        log = output / 'ocr.log'
        with log.open('a', encoding='utf-8') as handle:
            process = OwnedProcess([str(python), '-m', 'mineru.cli.client', '-p', str(pdf), '-o', str(output),
                                        '-b', 'pipeline', '-m', 'ocr', '-s', str(start - 1), '-e', str(end - 1)],
                                       env=environment, stdout=handle, stderr=subprocess.STDOUT)
            def stop_owned():
                if process.poll() is None:
                    process.terminate()
            context.cancel_hook = stop_owned
            try:
                while process.poll() is None:
                    if context.cancel.is_set():
                        stop_owned()
                        process.wait(timeout=10)
                        context.check()
                    time.sleep(.2)
            finally:
                context.cancel_hook = None
                process.close()
            if process.returncode:
                raise ValueError('CPU 识别失败，可能缺少本地模型或依赖。未启动下载；文字和候选保留。日志：' + str(log))
        content_files = list(output.rglob('*_content_list.json'))
        if not content_files:
            raise ValueError('识别器没有返回页码化内容，请查看任务日志')
        result = {}
        content = json.loads(content_files[0].read_text(encoding='utf-8'))
        for item in content:
            page = int(item.get('page_idx', 0)) + start
            text = item.get('text', '') or item.get('table_body', '')
            result[page] = result.get(page, '') + '\n' + text
        return result

    @staticmethod
    def insert_candidate(db, job_id, question, key=None, warning=''):
        candidate_id = key or uid()
        data = {'question': question.model_dump(), 'warning': warning, 'allow_conflict': False}
        db.execute('INSERT INTO candidates(id,job_id,data) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING', (candidate_id, job_id, dumps(data)))
        return candidate_id

    def run_package(self, context, data):
        # 保存原包快照，暂停后继续使用同一份输入，恢复备份后也不依赖原路径。
        if data.get('package_path'):
            file = self.store.directory / data['package_path']
            if sha256_file(file) != data['package_sha256']:
                raise ValueError('已保存的题库包校验失败，未继续导入')
        else:
            original = Path(data['path'])
            file = self.store.directory / 'imports' / context.id / ('source' + original.suffix.lower())
            file.parent.mkdir(parents=True, exist_ok=True)
            if original.stat().st_size * 2 > shutil.disk_usage(self.store.root).free:
                raise ValueError('数据盘空间不足以保存题库包')
            pending = file.with_suffix('.pending')
            digest = hashlib.sha256()
            with original.open('rb') as source, pending.open('wb') as target:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    context.check()
                    digest.update(block)
                    target.write(block)
            with self.store.lock:
                context.check()
                pending.replace(file)
                context.update(package_path=file.relative_to(self.store.directory).as_posix(), package_sha256=digest.hexdigest())
        if file.suffix.lower() == '.json':
            if file.stat().st_size > 100 * 1024 * 1024:
                raise ValueError('题库 JSON 过大，请分批导入')
            content = json.loads(file.read_text(encoding='utf-8-sig'))
        else:
            with zipfile.ZipFile(file) as archive:
                from .question_packages import unpack
                content = unpack(self, context, archive)
        if content.get('format') not in ('learndesk-question-bank', 'studydesk-question-bank') or content.get('version') not in (1, 2) or not isinstance(content.get('questions'), list):
            raise ValueError('不是受支持的 LearnDesk 题库文件')
        if not isinstance(content.get('bank'), dict) or not isinstance(content['bank'].get('title'), str) or not isinstance(content.get('chapters'), list):
            raise ValueError('题库包缺少题库信息或章节清单')
        if not content['chapters'] or any(not isinstance(c, str) or not c.strip() for c in content['chapters']):
            raise ValueError('章节清单必须是非空章节名称数组')
        prepared = []
        source_ids = set()
        for index, value in enumerate(content['questions']):
            context.check()
            value = dict(value)
            value.update(bank_id=data['bank_id'], id='')
            question = Question.model_validate(value)
            if file.suffix.lower() == '.json' and (question.attachments or (question.source and question.source.document_id)):
                raise ValueError('纯文字 JSON 不能引用本机附件；请使用带附件清单的 ZIP')
            if question.chapter not in content['chapters']:
                raise ValueError('题目章节不在包内章节清单中：' + question.chapter)
            if not question.source_id or question.source_id in source_ids:
                raise ValueError('每道题都需提供不重复的稳定来源编号 source_id')
            source_ids.add(question.source_id)
            for attachment in question.attachments:
                self.asset(attachment)
            self.validate_source(question.source)
            prepared.append((hashlib.sha256((context.id + str(index)).encode()).hexdigest(), question))
        with self.store.transaction(context.generation) as db:
            for key, question in prepared:
                self.insert_candidate(db, context.id, question, key, '请核对来源、答案与章节后标记已校对')
        context.update(message=f'已读取 {len(prepared)} 道候选题，请校对后入库', completed_pages=len(prepared))

    def candidates(self, job_id):
        with self.store.transaction() as db:
            return [dict(row, data=json.loads(row['data'])) for row in db.execute('SELECT * FROM candidates WHERE job_id=? ORDER BY rowid', (job_id,))]

    def update_candidate(self, candidate_id, request):
        for attachment in request.question.attachments:
            self.asset(attachment)
        if request.reviewed:
            request.question.require_answer()
        with self.store.transaction(request.generation) as db:
            row = db.execute('SELECT c.data,c.committed_id,j.data job_data FROM candidates c JOIN jobs j ON j.id=c.job_id WHERE c.id=?', (candidate_id,)).fetchone()
            if not row or row['committed_id']:
                raise ValueError('候选不存在或已入库，请在题库管理中编辑')
            data = json.loads(row['data'])
            request.question.bank_id = json.loads(row['job_data'])['bank_id']
            self.validate_source(request.question.source, db)
            data.update(question=request.question.model_dump(), allow_conflict=request.allow_conflict)
            db.execute('UPDATE candidates SET data=?,reviewed=? WHERE id=?', (dumps(data), int(request.reviewed), candidate_id))

    def add_candidate(self, job_id, request):
        with self.store.transaction(request.generation) as db:
            job = db.execute("SELECT data FROM jobs WHERE id=? AND kind='import'", (job_id,)).fetchone()
            if not job:
                raise ValueError('导入任务不存在')
            request.question.bank_id = json.loads(job[0])['bank_id']
            self.validate_source(request.question.source, db)
            return self.insert_candidate(db, job_id, request.question)

    def combine(self, job_id, request):
        if len(request.ids) < 2:
            raise ValueError('至少选择两道候选题')
        with self.store.transaction(request.generation) as db:
            selected = []
            for candidate_id in request.ids:
                row = db.execute('SELECT * FROM candidates WHERE id=? AND job_id=?', (candidate_id, job_id)).fetchone()
                if not row or row['committed_id']:
                    raise ValueError('只能合并尚未入库的候选')
                selected.append((candidate_id, json.loads(row['data'])))
            first = selected[0][1]['question']
            related = [value['question'].get('source') for _, value in selected]
            book_fields = ('book_id', 'book_version', 'book_location', 'book_location_unit', 'book_offset')
            if any(item and item.get('book_id') for item in related):
                first_location = tuple((related[0] or {}).get(field) for field in book_fields)
                if any(tuple((item or {}).get(field) for field in book_fields) != first_location for item in related):
                    raise ValueError('不同原书版本或位置的候选不能合并，请分别校对')
            first['title'] = '\n\n'.join(value['question']['title'] for _, value in selected)
            first['reference'] = '\n'.join(value['question']['reference'] for _, value in selected if value['question']['reference'])
            if first.get('source'):
                source = first['source']
                prefix = {'pdf': 'page', 'docx': 'block', 'sheet': 'row', 'text': 'line'}[source.get('kind', 'pdf')]
                if any(not item or item['document_id'] != source['document_id'] or item.get('kind', 'pdf') != source.get('kind', 'pdf') or item.get('sheet', '') != source.get('sheet', '') for item in related):
                    raise ValueError('不同原件或工作表的候选不能合并，请分别校对')
                source[prefix + '_start'] = min(item.get(prefix + '_start') or 1 for item in related)
                source[prefix + '_end'] = max(item.get(prefix + '_end') or 1 for item in related)
            key = self.insert_candidate(db, job_id, Question.model_validate(first), warning='合并后的候选需重新校对；原候选已标为合并保留')
            for candidate_id, _ in selected:
                db.execute('UPDATE candidates SET committed_id=? WHERE id=?', ('merged:' + key, candidate_id))
            return key

    def commit(self, job_id, request):
        with self.store.transaction(request.generation) as db:
            job = db.execute('SELECT data FROM jobs WHERE id=?', (job_id,)).fetchone()
            if job and json.loads(job[0]).get('parent_job'):
                raise ValueError('批次候选请通过统一预检和提交入口入库')
        if not request.ids:
            raise ValueError('请选择已经校对的候选题')
        self.backups.create('题目入库前')
        with self.store.transaction(request.generation) as db:
            existing = [json.loads(row[0]) for row in db.execute('SELECT data FROM questions')]
            fingerprints = {(q['bank_id'], question_fingerprint(q, self.store)): q['id'] for q in existing}
            titles = {(q['bank_id'], normalized(q['title'])) for q in existing}
            sources = {(q['bank_id'], q['source_id']) for q in existing if q['source_id']}
            prepared, duplicates = [], []
            for candidate_id in request.ids:
                row = db.execute('SELECT * FROM candidates WHERE id=? AND job_id=?', (candidate_id, job_id)).fetchone()
                if not row or not row['reviewed'] or row['committed_id']:
                    raise ValueError('所选候选中有未校对或已入库内容，请重新选择')
                data = json.loads(row['data'])
                question = Question.model_validate(data['question'])
                if not job or question.bank_id != json.loads(job[0])['bank_id']:
                    raise ValueError('候选目标题库与文件任务不一致')
                self.validate_source(question.source, db)
                question.require_answer()
                fingerprint = (question.bank_id, question_fingerprint(question.model_dump(), self.store))
                if fingerprint in fingerprints:
                    duplicates.append((candidate_id, fingerprints[fingerprint]))
                    continue
                if (question.bank_id, normalized(question.title)) in titles and not data.get('allow_conflict'):
                    raise ValueError('存在相同题干但答案或题型不同的题，请核对并勾选“确认作为另一道题保留”；本批未写入')
                if question.source_id and (question.bank_id, question.source_id) in sources:
                    raise ValueError('稳定来源编号已被另一道题使用，请在校对页修改来源编号；本批未写入')
                question.id, question.version = uid(), 1
                question.source_id = question.source_id or candidate_id
                fingerprints[fingerprint] = question.id
                titles.add((question.bank_id, normalized(question.title)))
                sources.add((question.bank_id, question.source_id))
                prepared.append((candidate_id, question))
            position = db.execute('SELECT COALESCE(MAX(position),0)+1 FROM questions').fetchone()[0]
            for offset, (candidate_id, question) in enumerate(prepared):
                db.execute('INSERT INTO questions VALUES(?,?,?,?)', (question.id, question.bank_id, dumps(question.model_dump()), position + offset))
                db.execute('UPDATE candidates SET committed_id=? WHERE id=?', (question.id, candidate_id))
            for candidate_id, question_id in duplicates:
                db.execute('UPDATE candidates SET committed_id=? WHERE id=?', (question_id, candidate_id))
            return {'imported': len(prepared), 'duplicates': len(duplicates)}

    def document(self, document_id):
        with self.store.transaction() as db:
            row = db.execute('SELECT * FROM documents WHERE id=?', (document_id,)).fetchone()
            if not row:
                raise ValueError('原始文档不存在')
            return dict(row)

    def validate_source(self, source, db=None, cache=None):
        if not source or not (source.document_id or source.book_id):
            return
        if db is None:
            with self.store.transaction() as connection:
                return self.validate_source(source, connection, cache)
        if cache is None:
            cache = {}
        if source.book_id:
            book = db.execute('SELECT b.*,d.path,d.pages FROM books b JOIN documents d ON d.id=b.document_id WHERE b.id=?',
                              (source.book_id,)).fetchone()
            if not book or book['sha256'] != source.book_version:
                raise ValueError('题目的原书不存在或版本已变化，请重新核对来源')
            book_file = (self.store.directory / book['path']).resolve()
            if not book_file.is_relative_to((self.store.directory / 'assets').resolve()) or not book_file.is_file():
                raise ValueError('题目的原书文件不存在')
            try:
                stat = book_file.stat()
                identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
                digest_key = ('book-sha256', source.book_id, source.book_version, identity(stat))
                if digest_key not in cache:
                    digest = hashlib.sha256()
                    with book_file.open('rb') as stream:
                        before = os.fstat(stream.fileno())
                        for block in iter(lambda: stream.read(1024 * 1024), b''):
                            digest.update(block)
                        after = os.fstat(stream.fileno())
                    if identity(before) != identity(after) or identity(after) != identity(book_file.stat()) or digest.hexdigest() != source.book_version:
                        raise ValueError('题目的原书文件已变化，请重新核对来源')
                    cache[digest_key] = True
            except OSError as error:
                raise ValueError('题目的原书文件不可用，请重新核对来源') from error
            expected_unit = 'page' if book['format'] == 'pdf' else 'chapter'
            count = book['pages'] if book['format'] == 'pdf' else json.loads(book['data']).get('chapter_count', 0)
            if source.book_location_unit != expected_unit or (count and source.book_location > count):
                raise ValueError('题目的原书位置无效，请重新核对来源')
            if expected_unit == 'chapter' and source.book_offset is not None:
                key = ('book', source.book_id, source.book_location)
                if key not in cache:
                    from .books import epub_chapter, epub_parts, text_chapters, text_contents
                    if book['format'] == 'txt':
                        body, _ = text_contents(book_file, book['encoding'])
                        chapters = text_chapters(body)
                        if source.book_location > len(chapters):
                            raise ValueError('题目的原书章节不存在')
                        text = chapters[source.book_location - 1][1]
                    else:
                        chapters = epub_parts(book_file)['chapters']
                        if source.book_location > len(chapters):
                            raise ValueError('题目的原书章节不存在')
                        text = ''.join(epub_chapter(book_file, source.book_id,
                                                   chapters[source.book_location - 1]).plain)
                    # 章节解析会再次打开原书；解析后重新核对内容和文件身份。
                    try:
                        digest = hashlib.sha256()
                        with book_file.open('rb') as stream:
                            before = os.fstat(stream.fileno())
                            for block in iter(lambda: stream.read(1024 * 1024), b''):
                                digest.update(block)
                            after = os.fstat(stream.fileno())
                        if (identity(stat) != identity(before) or identity(before) != identity(after)
                                or identity(after) != identity(book_file.stat()) or digest.hexdigest() != source.book_version):
                            raise ValueError('读取期间原书文件已变化，请重新核对来源')
                    except OSError as error:
                        raise ValueError('题目的原书文件不可用，请重新核对来源') from error
                    cache[key] = len(text.encode('utf-16-le')) // 2
                if source.book_offset > cache[key]:
                    raise ValueError('题目的原书字符位置无效，请重新核对来源')
        if not source.document_id:
            return
        cached = cache.get(source.document_id)
        if cached:
            row, file, preview = cached
        else:
            row = db.execute('SELECT * FROM documents WHERE id=?', (source.document_id,)).fetchone()
            if not row:
                raise ValueError('题目来源文档不存在')
            file = (self.store.directory / row['path']).resolve()
            if not file.is_relative_to(self.store.directory / 'assets') or not file.is_file():
                raise ValueError('原件不存在或路径无效')
            preview = None
            if file.suffix.lower() != '.pdf':
                preview_file = file.parent / 'preview.json'
                if not preview_file.is_file():
                    raise ValueError('原文预览不存在')
                from .documents import validate_preview
                preview = validate_preview(json.loads(preview_file.read_text(encoding='utf-8')))
                for item in preview['blocks'] + [row for sheet in preview['sheets'] for row in sheet['rows']]:
                    for image in item.get('images', []):
                        self.asset(image)
            cache[source.document_id] = (row, file, preview)
        if source.kind == 'pdf':
            if file.suffix.lower() != '.pdf' or source.page_end > row['pages']:
                raise ValueError('来源页码超出 PDF 范围')
            return
        if not preview or preview['kind'] != source.kind:
            raise ValueError('来源类型与原件不一致')
        if source.kind == 'sheet':
            rows = next((s['rows'] for s in preview['sheets'] if s['name'] == source.sheet), None)
            if rows is None or source.row_end > len(rows):
                raise ValueError('来源工作表或行号无效')
        elif (source.block_end if source.kind == 'docx' else source.line_end) > len(preview['blocks']):
            raise ValueError('来源位置超出原文范围')

    def render_page(self, document_id, page_number):
        info = self.document(document_id)
        if not 1 <= page_number <= info['pages']:
            raise ValueError('页码超出文档范围')
        with PDF_LOCK, pdfium.PdfDocument(self.store.directory / info['path']) as doc:
            page = doc[page_number - 1]
            bitmap = page.render(scale=1.5)
            result = io.BytesIO()
            bitmap.to_pil().save(result, format='PNG')
            bitmap.close()
            page.close()
        return result.getvalue()

    def asset(self, relative):
        file = (self.store.directory / relative).resolve()
        if not file.is_relative_to(self.store.directory / 'assets') or not file.is_file():
            raise ValueError('附件不存在或路径无效')
        if file.suffix.lower() not in ['.pdf', '.png', '.jpg', '.jpeg', '.webp', '.gif']:
            raise ValueError('附件只支持 PDF 和常见图片，不接收可执行页面')
        return file

    def attach_page(self, document_id, page_number):
        content = self.render_page(document_id, page_number)
        relative = f'assets/{document_id}-page-{page_number}.png'
        with self.store.lock:
            (self.store.directory / relative).write_bytes(content)
        return relative

    def structure_page(self, job_id, page_number):
        self.ai.require_ready()
        with self.store.transaction() as db:
            row = db.execute('SELECT data FROM jobs WHERE id=?', (job_id,)).fetchone()
            if not row:
                raise ValueError('任务不存在')
            data = json.loads(row[0])
        text_file = self.store.directory / 'imports' / job_id / f'page-{page_number}.txt'
        if not text_file.exists():
            raise ValueError('本页尚未完成文字识别')
        text = text_file.read_text(encoding='utf-8')
        def run(context, job_data):
            run_id = job_data['ai_run_id']
            result = self.ai.structure(context, text, run_id)
            prepared = []
            for item in result:
                item = {key: value for key, value in item.items() if key in Question.model_fields}
                item.update(bank_id=data['bank_id'], source={'document_id': data['document_id'], 'page_start': page_number, 'page_end': page_number})
                question = Question.model_validate(item)
                if question.reference and normalized(question.reference) not in normalized(text):
                    question.reference = ''
                prepared.append(question)
            context.check()
            with self.ai.result_transaction(context, run_id) as db:
                for question in prepared:
                    self.insert_candidate(db, job_id, question, warning='AI整理候选，必须核对题干和答案原文，尚未进入正式题库')
            context.update(message=f'已生成 {len(prepared)} 道待校对候选')
        return self.ai.create_job('structure', {'parent_job': job_id, 'page': page_number}, run)
