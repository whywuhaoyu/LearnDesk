"""恢复前验证阅读工作台的关系、来源与已保存问答；不连接外部服务。"""
import json
import hashlib
from . import workbench_models as m
from .knowledge import LOCAL_KNOWLEDGE_ID


def validate_workbench(db):
    def require(value, message):
        if not value:
            raise ValueError('备份业务校验失败：' + message)

    materials = {row[0]: row[1] for row in db.execute('SELECT id,kind FROM materials')}
    has_books = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='books'").fetchone()
    local_book_ids = {row[0] for row in db.execute('SELECT id FROM books')} if has_books else set()

    def knowledge_source(source, question):
        require(source.kind == 'knowledge' and source.knowledge_base_id == question.knowledge_base_id,
                '知识库问答引用范围不一致')
        if question.knowledge_base_id == LOCAL_KNOWLEDGE_ID:
            require(len(question.knowledge_version) == 64 and len(source.version) == 64 and bool(source.quote.strip())
                    and source.page is not None and source.page >= 1
                    and ((bool(source.material_id) and not source.book_id and source.material_id in materials)
                         or (bool(source.book_id) and not source.material_id and source.book_id in local_book_ids)),
                    '本机知识库引用身份或版本无效')
        else:
            require(not question.knowledge_version and not source.book_id and bool(source.material_id) and source.page is None
                    and source.version == hashlib.sha256(source.quote.encode('utf-8')).hexdigest(),
                    '旧知识库问答引用范围不一致')
    for key, version, page, zoom, scroll, stamp in db.execute('SELECT * FROM workbench_reading'):
        require(key in materials and materials[key] in ('note', 'document'), '阅读资料不存在')
        require(isinstance(version, str) and len(version) == 64, '阅读资料版本无效')
        m.ReadingState.model_validate({'page': page, 'zoom': zoom, 'scroll': scroll, 'updated_at': stamp}, strict=True)
    annotations = {}
    for row in db.execute('SELECT id,material_id,version,page,quote,body,created_at FROM workbench_annotations'):
        annotation = m.Annotation.model_validate(dict(zip(('id', 'material_id', 'version', 'page', 'quote', 'body', 'created_at'), row)), strict=True)
        require(annotation.material_id in materials and len(annotation.version) == 64 and annotation.page >= 1,
                '摘录来源无效')
        annotations[annotation.id] = annotation
    questions = {}
    for key, material_id, raw in db.execute('SELECT id,material_id,data FROM workbench_questions'):
        question = m.Question.model_validate(json.loads(raw), strict=True)
        require(key == question.id and material_id == question.material_id and material_id in materials, '问答所属资料无效')
        require(len(question.version) == 64, '问答资料版本无效')
        require(bool(question.knowledge_base_id) == (question.scope == 'knowledge'), '问答知识库范围无效')
        if question.scope == 'knowledge':
            require(not question.selection and question.page is None and question.offset is None, '知识库问答混入本地选文')
            require((question.knowledge_base_id == LOCAL_KNOWLEDGE_ID and len(question.knowledge_version) == 64)
                    or (question.knowledge_base_id != LOCAL_KNOWLEDGE_ID and not question.knowledge_version), '知识库集合版本无效')
        else:
            require(not question.knowledge_version, '普通问答混入知识库集合版本')
        for source in question.sources:
            if question.scope == 'knowledge':
                knowledge_source(source, question)
            else:
                require(source.kind == 'document' and not source.knowledge_base_id
                        and source.material_id == material_id and source.version == question.version
                        and (source.page is None or source.page >= 1), '问答引用范围不一致')
        questions[key] = question
    has_books = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='books'").fetchone()
    books = {row[0]: row[1] for row in db.execute('SELECT id,sha256 FROM books')} if has_books else {}
    has_book_questions = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='book_workbench_questions'").fetchone()
    if has_book_questions:
        for key, book_id, raw in db.execute('SELECT id,book_id,data FROM book_workbench_questions'):
            question = m.Question.model_validate(json.loads(raw), strict=True)
            require(key not in questions and key == question.id and book_id == question.material_id and book_id in books,
                    '书籍问答所属书籍无效')
            require(len(question.version) == 64 and bool(question.knowledge_base_id) == (question.scope == 'knowledge'),
                    '书籍问答版本或范围无效')
            if question.scope == 'knowledge':
                require(question.knowledge_base_id == LOCAL_KNOWLEDGE_ID and len(question.knowledge_version) == 64
                        and question.page is None and question.offset is None and not question.selection,
                        '书籍跨资料问答范围无效')
            else:
                require(not question.knowledge_version, '书籍普通问答混入知识库集合版本')
            for source in question.sources:
                if question.scope == 'knowledge':
                    knowledge_source(source, question)
                else:
                    require(source.kind == 'document' and not source.knowledge_base_id
                            and source.material_id == book_id and source.version == question.version
                            and (source.page is None or source.page >= 1), '书籍问答引用范围不一致')
            questions[key] = question
    for question in questions.values():
        if not question.parent_question_id:
            require(question.conversation_id == question.id, '独立问答的话题标识无效')
            continue
        parent = questions.get(question.parent_question_id)
        require(parent is not None and parent.status == 'completed' and bool(parent.text.strip()), '连续问答的上一轮未完成')
        require(all(getattr(parent, field) == getattr(question, field) for field in
                    ('material_id', 'version', 'scope', 'page', 'offset', 'selection', 'knowledge_base_id', 'knowledge_version', 'conversation_id', 'assistant_mode', 'preferences')),
                '连续问答的资料或范围不一致')
    for question in questions.values():
        if question.scope == 'progress':
            require(question.material_id in books and question.page is not None and question.offset is not None,
                    '截至阅读位置的分析缺少正文边界')
        for item in question.coverage:
            require(item.end_offset is None or item.offset is not None and item.end_offset >= item.offset,
                    '问答实际覆盖范围无效')
        if question.resumed_from:
            previous = questions.get(question.resumed_from)
            require(previous is not None and previous.status in ('cancelled', 'failed', 'interrupted'), '续做来源无效')
            require(all(getattr(previous, field) == getattr(question, field) for field in
                        ('material_id', 'version', 'scope', 'page', 'offset', 'selection', 'assistant_mode', 'task_kind',
                         'preferences', 'model_instance', 'model_name', 'provider', 'pipeline_revision', 'knowledge_base_id', 'knowledge_version')), '续做任务的来源或模型不一致')
        if question.reviewed_versions:
            revisions = [item.revision for item in question.reviewed_versions]
            require(revisions == sorted(set(revisions)) and question.reviewed_revision == revisions[-1]
                    and question.reviewed_text == question.reviewed_versions[-1].text,
                    '人工候选修订记录不一致')
        require(not question.continued_from, '不支持从其他作品继续生成')
    checked = set()
    for key in questions:
        path = set()
        while key and key not in checked:
            require(key not in path, '连续问答的引用形成循环')
            path.add(key)
            key = questions[key].parent_question_id
        checked.update(path)
    documents = {row[0] for row in db.execute('SELECT id FROM documents')}
    for note_id, material_id, raw in db.execute('SELECT note_id,material_id,source FROM workbench_note_links'):
        source = json.loads(raw)
        require(note_id in materials and isinstance(source, dict), '关联笔记或来源无效')
        require(material_id is None or material_id in materials, '关联来源资料不存在')
        if source.get('system') == 'LearnDesk':
            book_id = source.get('book_id')
            if book_id:
                require(material_id is None and book_id in books, '书籍笔记来源不一致')
            else:
                require(material_id is not None and source.get('material_id') == material_id, '本地笔记来源不一致')
            require(materials[note_id] == 'note', '整理结果不是笔记')
            require(not source.get('document_id') or source['document_id'] in documents, '笔记来源快照缺失')
            require(not source.get('question_id') or source['question_id'] in questions, '笔记问答来源缺失')
            if source.get('question_id'):
                question = questions[source['question_id']]
                require(question.material_id == (book_id or material_id) and question.version == source.get('version'), '笔记问答来源不一致')
            if source.get('annotation_id'):
                if book_id:
                    mark = db.execute("SELECT 1 FROM book_marks WHERE id=? AND book_id=? AND kind='annotation'",
                                      (source['annotation_id'], book_id)).fetchone()
                    require((mark or bool(source.get('quote'))) and len(source.get('version', '')) == 64,
                            '书籍笔记摘录来源不一致')
                else:
                    annotation = annotations.get(source['annotation_id'])
                    require(annotation and annotation.material_id == material_id and annotation.version == source.get('version'), '笔记摘录来源不一致')
        elif source.get('system') == 'DeepTutor':
            require(bool(source.get('id')) and material_id is None, '外部来源身份无效')
        else:
            require(False, '来源系统无效')
        origin_question = questions.get(source.get('question_id'))
        link = m.SourceLink.model_validate({
            'system': source['system'], 'material_id': material_id, 'book_id': source.get('book_id'),
            'scope': origin_question.scope if origin_question else '',
            'title': source.get('title') or '来源资料', 'version': source.get('version') or '',
            'page': source.get('page'), 'quote': source.get('quote') or '',
            'question_id': source.get('question_id'), 'sources': source.get('sources') or [],
        }, strict=True)
        # 笔记保留保存当时的引用，不能要求它与之后完成的回答快照完全相等。
        for citation in link.sources:
            require(link.system == 'LearnDesk' and origin_question is not None, '笔记引用缺少问答来源')
            if origin_question.scope == 'knowledge':
                knowledge_source(citation, origin_question)
            else:
                require(citation.kind == 'document' and not citation.knowledge_base_id
                        and citation.material_id == (source.get('book_id') or material_id) and citation.version == link.version
                        and (citation.page is None or citation.page >= 1), '笔记引用范围不一致')
    for key, fingerprint, raw in db.execute('SELECT * FROM workbench_requests'):
        require(bool(key) and isinstance(fingerprint, str) and len(fingerprint) == 64, '工作台操作标识无效')
        result = json.loads(raw)
        require(isinstance(result, dict), '工作台操作结果无效')
        if 'material' in result:
            require(isinstance(result['material'], dict) and result['material'].get('id') in materials, '整理结果资料不存在')
        elif 'quote' in result:
            require(result.get('id') in annotations, '摘录操作结果不存在')
        elif 'kind' in result:
            require(result.get('id') in materials, '另存操作结果资料不存在')
        else:
            require(result.get('id') in questions, '问答操作结果不存在')
    for material_id, version, instance_id, remote_id in db.execute('SELECT * FROM workbench_materials'):
        require(material_id in materials and len(version) == 64 and bool(instance_id) and bool(remote_id), '外部资料映射无效')
