"""恢复切换前校验 JSON 业务记录及所有已引用的本地附件。"""
import json
from pathlib import PurePosixPath
from .models import Answer, AiSettings, Evaluation, Question, Session, MASTERY_LEVELS


def require(condition, message):
    if not condition:
        raise ValueError('备份业务校验失败：' + message)


def validate_database(db, directory):
    banks = {r[0] for r in db.execute('SELECT id FROM banks')}
    questions, attempts, documents, previews = {}, {}, {}, {}

    require(db.execute("SELECT value FROM meta WHERE key='product'").fetchone()[0] == json.dumps('LearnDesk'), '备份属于其他应用')

    def attachment(path):
        require(isinstance(path, str) and path.startswith('assets/'), '附件必须位于 assets 目录')
        parts = path.split('/')
        require('\\' not in path and ':' not in path and all(p and p not in ['.', '..'] for p in parts), '附件路径无效')
        target = directory.joinpath(*PurePosixPath(path).parts).resolve()
        require(target.is_relative_to((directory / 'assets').resolve()) and target.is_file(), '缺少附件 ' + path)

    for key, path, pages in db.execute('SELECT id,path,pages FROM documents'):
        attachment(path)
        require(type(pages) is int and pages >= 0 and (pages > 0 if path.lower().endswith('.pdf') else pages == 0), '文档页数无效')
        documents[key] = (pages, directory / path)

    def question(value, complete=True):
        q = Question.model_validate(value, strict=True)
        require(q.bank_id in banks, '题目所属题库不存在')
        if complete:
            q.require_answer()
        for path in q.attachments:
            attachment(path)
        if q.source and q.source.book_id:
            has_books = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='books'").fetchone()
            require(bool(has_books), '题目关联的书籍不存在')
            book = db.execute('SELECT b.sha256,b.format,b.data,d.pages FROM books b '
                              'JOIN documents d ON d.id=b.document_id WHERE b.id=?', (q.source.book_id,)).fetchone()
            require(bool(book) and book[0] == q.source.book_version, '题目原书版本不存在')
            expected_unit = 'page' if book[1] == 'pdf' else 'chapter'
            count = book[3] if book[1] == 'pdf' else json.loads(book[2]).get('chapter_count', 0)
            require(q.source.book_location_unit == expected_unit and
                    (not count or q.source.book_location <= count), '题目原书位置无效')
        if q.source and q.source.document_id:
            require(q.source.document_id in documents, '题目来源文档不存在')
            pages, file = documents[q.source.document_id]
            source = q.source
            if source.kind == 'pdf':
                require(file.suffix.lower() == '.pdf' and source.page_end <= pages, '题目来源页码无效')
            else:
                preview_file = file.parent / 'preview.json'
                require(preview_file.is_file(), '缺少原文预览')
                from .documents import validate_preview
                if source.document_id not in previews:
                    preview = validate_preview(json.loads(preview_file.read_text(encoding='utf-8')))
                    for item in preview['blocks'] + [row for sheet in preview['sheets'] for row in sheet['rows']]:
                        for image in item.get('images', []):
                            attachment(image)
                    previews[source.document_id] = preview
                preview = previews[source.document_id]
                require(preview['kind'] == source.kind, '来源类型与原件不一致')
                if source.kind == 'sheet':
                    rows = next((item['rows'] for item in preview['sheets'] if item['name'] == source.sheet), None)
                    require(rows is not None and source.row_end <= len(rows), '来源工作表或行号无效')
                else:
                    require((source.block_end if source.kind == 'docx' else source.line_end) <= len(preview['blocks']), '来源位置无效')
        return q

    for key, bank, raw in db.execute('SELECT id,bank_id,data FROM questions'):
        q = question(json.loads(raw))
        require(q.id == key and q.bank_id == bank, '题目身份不一致')
        questions[key] = q

    def rating(record):
        require(record.get('mastery') is None or record['mastery'] in MASTERY_LEVELS, '掌握标记无效')
        require(record.get('mastery_source') is None or isinstance(record['mastery_source'], str), '掌握来源无效')

    for key, qid, timestamp, raw in db.execute('SELECT id,question_id,submitted_at,data FROM attempts'):
        value = json.loads(raw)
        require(isinstance(value, dict) and qid in questions and value.get('id') == key and value.get('question_id') == qid and value.get('submitted_at') == timestamp, '作答身份不一致')
        snapshot = question(value['question_snapshot'])
        require(snapshot.id == qid and snapshot.bank_id == questions[qid].bank_id and snapshot.version <= questions[qid].version, '历史快照与题目不一致')
        Answer.model_validate(value['answer'], strict=True)
        require(type(value.get('peeked')) is bool and type(value.get('revision')) is int and value['revision'] >= 1, '作答状态无效')
        rating(value)
        require(value.get('evaluation') is None or isinstance(value['evaluation'], dict), '评阅结果无效')
        if value.get('evaluation') is not None:
            Evaluation.model_validate(value['evaluation'], strict=True)
        for field in ['missed_points', 'previous_missed_points']:
            points = value.get(field)
            require(isinstance(points, list) and all(type(p) is int and p >= 0 for p in points) and len(points) == len(set(points)), '漏项记录无效')
        attempts[key] = value
    from datetime import datetime
    from .exam_models import ExamRound, ExamItem, ExamConfig
    exam_rounds = {}
    for key, bank, created, raw in db.execute('SELECT id,bank_id,created_at,data FROM exam_rounds'):
        value = ExamRound.model_validate(json.loads(raw), strict=True)
        require(value.id == key and value.bank_id == bank and bank in banks and value.config.bank_id == bank and value.created_at == created, '考试身份不一致')
        require(len(value.queue) == value.config.count and len(set(value.queue)) == len(value.queue) and set(value.queue) <= set(questions), '考试队列无效')
        require(0 <= value.index < len(value.queue) and value.total_seconds > 0, '考试位置或时限无效')
        if value.status in ('active', 'submitted'):
            require(bool(value.started_at and value.deadline), '考试计时缺失')
            require((datetime.fromisoformat(value.deadline) - datetime.fromisoformat(value.started_at)).total_seconds() == value.total_seconds, '考试截止时间与时限不一致')
        if value.status == 'submitted':
            require(bool(value.finished_at) and value.started_at <= value.finished_at <= value.deadline, '考试交卷时间无效')
        exam_rounds[key] = value
    require(sum(v.status == 'active' for v in exam_rounds.values()) <= 1, '存在多场进行中的考试')
    exam_seen, exam_budgets = {}, {}
    for eid, qid, position, raw in db.execute('SELECT exam_id,question_id,position,data FROM exam_items'):
        item = ExamItem.model_validate(json.loads(raw), strict=True)
        require(eid in exam_rounds and qid in questions and item.question_id == qid, '考试作答关联不存在')
        value = exam_rounds[eid]
        snapshot = question(item.question_snapshot.model_dump())
        require(snapshot.id == qid and snapshot.bank_id == value.bank_id and snapshot.version <= questions[qid].version, '考试题目快照无效')
        require(0 <= position < len(value.queue) and value.queue[position] == qid, '考试题目顺序无效')
        require(item.active_ms >= 0 and item.revision >= 0 and item.suggested_seconds > 0, '考试用时或修订无效')
        exam_seen.setdefault(eid, set()).add(qid)
        exam_budgets[eid] = exam_budgets.get(eid, 0) + item.suggested_seconds
    for eid, value in exam_rounds.items():
        require(exam_seen.get(eid) == set(value.queue) and exam_budgets.get(eid) == value.total_seconds, '考试题目或配时不完整')
    for key, raw in db.execute("SELECT key,value FROM meta WHERE key LIKE 'exam_config:%'"):
        config = ExamConfig.model_validate(json.loads(raw), strict=True)
        require(config.bank_id in banks and key == 'exam_config:' + config.bank_id, '考试设置所属题库不存在')

    for qid, raw in db.execute('SELECT question_id,data FROM progress'):
        value = json.loads(raw)
        require(isinstance(value, dict) and qid in questions, '进度题目不存在')
        Answer.model_validate(value['draft'], strict=True)
        require(all(type(value.get(k)) is int and value[k] >= 0 for k in ['revision', 'committed_revision', 'legacy_count']), '草稿修订或累计次数无效')
        require(value['revision'] >= value['committed_revision'], '草稿修订号倒退')
        require(all(type(value.get(k)) is bool for k in ['editing', 'peeked', 'reveal']), '草稿状态无效')
        rating(value)
        last = value.get('last_id')
        require(last is None or (last in attempts and attempts[last]['question_id'] == qid), '最近作答不存在或不属于本题')

    for bank, raw in db.execute('SELECT bank_id,data FROM sessions'):
        value = Session.model_validate_json(raw, strict=True)
        require(bank in banks and value.bank_id == bank, '练习题库不存在')
        require(len(set(value.queue)) == len(value.queue) and all(qid in questions and questions[qid].bank_id == bank for qid in value.queue), '练习队列包含重复或未知题目')
        require(value.index < max(1, len(value.queue)), '练习位置超出队列')
        require(set(value.prepared_ids + value.round_submitted) <= set(value.queue), '复练状态不属于当前队列')

    rounds = {}
    active_banks = set()
    for key, bank, created_at, raw in db.execute('SELECT id,bank_id,created_at,data FROM review_rounds'):
        value = json.loads(raw)
        require(key == value.get('id') and bank == value.get('bank_id') and bank in banks and created_at == value.get('created_at'), '复习轮次身份无效')
        require(value.get('status') in ('active', 'completed', 'abandoned') and value.get('method') in ('written', 'oral') and value.get('scope') in ('all', 'answered', 'weak') and value.get('order') in ('sequential', 'random'), '复习轮次状态无效')
        queue = value.get('queue')
        require(isinstance(queue, list) and len(queue) == len(set(queue)) and all(q in questions and questions[q].bank_id == bank for q in queue), '复习队列题目无效')
        require(type(value.get('index')) is int and 0 <= value['index'] <= len(queue), '复习位置无效')
        require(isinstance(value.get('chapters'), list) and all(isinstance(ch, str) for ch in value['chapters']), '复习章节无效')
        if value['status'] == 'active':
            require(bank not in active_banks, '同一题库存在多轮进行中的复习')
            active_banks.add(bank)
        rounds[key] = value

    item_keys = set()
    for round_id, qid, position, raw in db.execute('SELECT round_id,question_id,position,data FROM review_items'):
        require(round_id in rounds and qid in rounds[round_id]['queue'] and position == rounds[round_id]['queue'].index(qid), '复习题目身份或顺序无效')
        value = json.loads(raw)
        Answer.model_validate(value['draft'], strict=True)
        require(type(value.get('revision')) is int and value['revision'] >= 0 and type(value.get('peeked')) is bool and type(value.get('revealed')) is bool, '复习草稿状态无效')
        rating(value)
        require(isinstance(value.get('note'), str) and len(value['note']) <= 2000, '理解笔记无效')
        for field in ('attempt_id', 'prior_attempt_id'):
            aid = value.get(field)
            require(aid is None or (aid in attempts and attempts[aid]['question_id'] == qid), '复习作答关联无效')
        if value.get('attempt_id'):
            require(attempts[value['attempt_id']].get('review_round_id') == round_id, '复习作答不属于本轮')
        item_keys.add((round_id, qid))
    for key, value in rounds.items():
        require({(key, qid) for qid in value['queue']} <= item_keys, '复习轮次缺少题目状态')

    jobs = set()
    for key, status, raw in db.execute('SELECT id,status,data FROM jobs'):
        value = json.loads(raw)
        require(isinstance(value, dict) and status in ['queued', 'running', 'paused', 'failed', 'done'], '任务状态无效')
        jobs.add(key)
    candidate_jobs = dict(db.execute('SELECT id,job_id FROM candidates'))
    for job, raw, reviewed, committed in db.execute('SELECT job_id,data,reviewed,committed_id FROM candidates'):
        value = json.loads(raw)
        require(job in jobs and isinstance(value, dict) and reviewed in [0, 1], '候选状态无效')
        question(value['question'], complete=bool(reviewed))
        merged = isinstance(committed, str) and committed.startswith('merged:') and candidate_jobs.get(committed[7:]) == job
        require(committed is None or committed in questions or merged, '候选入库题目或合并目标不存在')
    for key, raw in db.execute('SELECT key,value FROM meta'):
        value = json.loads(raw)
        if key == 'ai':
            AiSettings.model_validate(value, strict=True)
        elif key == 'selected_bank':
            require(value in banks, '上次选择的题库不存在')
    from .teacher_store import validate_records
    validate_records(db, banks, questions, question, require)
    from .material_validation import validate_materials
    validate_materials(db, directory)
    from .workbench_validation import validate_workbench
    validate_workbench(db)
    from .books_validation import validate_books
    validate_books(db, directory, require)

    from .courses import validate_courses
    validate_courses(db, directory)
