"""学习资料路由；媒体路径只取已登记的视频条目。"""
from typing import Literal
from fastapi import Query
from fastapi.responses import FileResponse
from . import material_models as m, responses as r


def register_routes(app, materials):
    @app.get('/api/categories', response_model=list[m.Category])
    def categories():
        return materials.categories()

    @app.post('/api/categories', response_model=m.Category)
    def category_create(request: m.CategoryCreate):
        return materials.category_save(request)

    @app.post('/api/categories/template', response_model=m.TemplateResult)
    def category_template(request: m.CategoryTemplate):
        return materials.template(request)

    @app.post('/api/categories/{category_id}/update', response_model=m.Category)
    def category_update(category_id: str, request: m.CategoryUpdate):
        return materials.category_save(request, category_id)

    @app.post('/api/categories/{category_id}/delete', response_model=r.Ok)
    def category_delete(category_id: str, request: m.Write):
        materials.category_delete(category_id, request.generation)
        return {'ok': True}

    @app.post('/api/banks/{bank_id}/update', response_model=r.Bank)
    def bank_update(bank_id: str, request: m.MaterialUpdate):
        return materials.bank_update(bank_id, request)

    @app.get('/api/materials', response_model=m.MaterialPage)
    def listing(category_id: str = 'all', kind: Literal['all', 'bank', 'document', 'note', 'video'] = 'all',
                q: str = '', removed: bool = False, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        return materials.listing(category_id, kind, q, removed, page, page_size)

    @app.get('/api/materials/sources', response_model=list[m.MaterialSource])
    def sources():
        return materials.sources()

    @app.post('/api/materials', response_model=m.MaterialItem)
    def create(request: m.MaterialCreate):
        return materials.create(request)

    @app.post('/api/materials/move', response_model=r.Ok)
    def move(request: m.MaterialsMove):
        materials.move(request)
        return {'ok': True}

    @app.get('/api/materials/{material_id}', response_model=m.MaterialItem)
    def detail(material_id: str):
        return materials.detail(material_id)

    @app.post('/api/materials/{material_id}/update', response_model=m.MaterialItem)
    def update(material_id: str, request: m.MaterialUpdate):
        return materials.update(material_id, request)

    @app.post('/api/materials/{material_id}/remove', response_model=r.Ok)
    def remove(material_id: str, request: m.Write):
        materials.visibility(material_id, request.generation, True)
        return {'ok': True}

    @app.post('/api/materials/{material_id}/restore', response_model=r.Ok)
    def restore(material_id: str, request: m.Write):
        materials.visibility(material_id, request.generation, False)
        return {'ok': True}

    @app.post('/api/materials/{material_id}/relink', response_model=m.MaterialItem)
    def relink(material_id: str, request: m.VideoRelink):
        return materials.relink(material_id, request)

    @app.get('/api/materials/{material_id}/note', response_model=m.Note)
    def note(material_id: str):
        return materials.note(material_id)

    @app.post('/api/materials/{material_id}/note', response_model=m.Note)
    def note_save(material_id: str, request: m.NoteWrite):
        return materials.note(material_id, request)

    @app.get('/api/materials/{material_id}/progress', response_model=m.VideoProgress)
    def progress(material_id: str):
        return materials.progress(material_id)

    @app.post('/api/materials/{material_id}/progress', response_model=m.VideoProgress)
    def progress_save(material_id: str, request: m.ProgressWrite):
        return materials.progress(material_id, request)

    @app.get('/api/materials/{material_id}/media')
    def media(material_id: str):
        file, content_type = materials.media(material_id)
        return FileResponse(file, filename=file.name, media_type=content_type,
                            content_disposition_type='inline', headers={'Cache-Control': 'no-store'})

    @app.post('/api/materials/{material_id}/question-import', response_model=r.CreatedId)
    def question_import(material_id: str, request: m.QuestionImport):
        return {'id': materials.question_import(material_id, request)}
