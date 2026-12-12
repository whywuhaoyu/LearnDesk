from fastapi import Query
from fastapi.responses import FileResponse
from . import import_models as m, responses as r, documents


def register_routes(app, batches):
    @app.post('/api/import-files/{file_id}/ocr-page', response_model=r.CreatedId)
    def ocr_page(file_id: str, request: m.OcrPage):
        with batches.store.transaction(request.generation) as db:
            row = db.execute("SELECT json_extract(data,'$.document_id'),json_extract(data,'$.bank_id') FROM jobs WHERE id=? AND kind='import'", (file_id,)).fetchone()
            if not row:
                raise ValueError('文件任务不存在')
            info = db.execute('SELECT path,pages FROM documents WHERE id=?', (row[0],)).fetchone()
            if not info or not info[0].lower().endswith('.pdf') or request.page > info[1]:
                raise ValueError('只能对有效 PDF 页执行 OCR')
            bank, document_id = row[1], row[0]
        from .material_models import QuestionImport
        return {'id': batches.create_from_document(QuestionImport(generation=request.generation, bank_id=bank, page_start=request.page, page_end=request.page, ocr=True), document_id)}

    @app.post('/api/import-batches', response_model=r.CreatedId)
    def create(request: m.BatchCreate):
        return {'id': batches.create(request)}

    @app.get('/api/import-batches', response_model=list[m.BatchInfo])
    def listing():
        return batches.list()

    @app.post('/api/import-batches/{batch_id}/pause', response_model=r.Ok)
    def pause(batch_id: str, request: m.BatchAction):
        batches.action(batch_id, request, False)
        return {'ok': True}

    @app.post('/api/import-batches/{batch_id}/resume', response_model=r.Ok)
    def resume(batch_id: str, request: m.BatchAction):
        batches.action(batch_id, request, True)
        return {'ok': True}

    @app.get('/api/import-files/{file_id}/mapping', response_model=m.MappingPreview)
    def mapping(file_id: str):
        return batches.mapping(file_id)

    @app.post('/api/import-files/{file_id}/mapping', response_model=r.Ok)
    def save_mapping(file_id: str, request: m.MappingWrite):
        batches.save_mapping(file_id, request)
        return {'ok': True}

    @app.get('/api/import-batches/{batch_id}/candidates', response_model=m.CandidatePage)
    def candidates(batch_id: str, file_id: str = '', search: str = '', state: str = Query('all', description='all 全部；pending 未校对；reviewed 已校对待入库；committed 已入库（排除合并标记）；merged 已合并'), page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=200)):
        return batches.candidate_page(batch_id, file_id, search, state, page, page_size)

    @app.get('/api/candidates/{candidate_id}', response_model=m.CandidateDetail)
    def detail(candidate_id: str):
        return batches.detail(candidate_id)

    @app.post('/api/import-batches/{batch_id}/preflight', response_model=m.ImportPreflight)
    def preflight(batch_id: str, request: m.ImportSelection):
        return batches.preflight(batch_id, request)

    @app.post('/api/import-batches/{batch_id}/commit', response_model=m.BatchCommitResult)
    def commit(batch_id: str, request: m.ImportCommit):
        return batches.commit(batch_id, request)

    @app.get('/api/documents/{document_id}/preview', response_model=m.SourcePreview)
    def preview(document_id: str, start: int = Query(1, ge=1), limit: int = Query(40, ge=1, le=200), sheet: str = ''):
        return documents.source_preview(batches.store, document_id, start, limit, sheet)

    @app.get('/api/documents/{document_id}/original')
    def original(document_id: str):
        info = batches.imports.document(document_id)
        file = (batches.store.directory / info['path']).resolve()
        if not file.is_relative_to(batches.store.directory / 'assets') or not file.is_file():
            raise ValueError('原件不存在或路径无效')
        return FileResponse(file, filename=info['name'], media_type='application/octet-stream')
