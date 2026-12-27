"""LearnDesk 本机接口。前端和接口同源，拒绝跨站写入。"""
from contextlib import asynccontextmanager
import json
import logging
import mimetypes
import os
from pathlib import Path
import threading
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from . import models as m, responses as r, practice, review, bank_delete, exams, exam_routes
from .paths import default_data_dir
from .store import Store, dumps, now, uid
from .jobs import Jobs
from .ai import LocalAi
from .speech import LocalSpeech
from .speech_routes import register_routes as register_speech_routes
from .tts import LocalTts
from .tts_routes import register_routes as register_tts_routes
from .teacher import Teacher
from .teacher_routes import register_routes as register_teacher_routes
from .backup import Backups
from .migration import register as register_migration
from .imports import Imports
from .import_batches import ImportBatches
from .import_routes import register_routes as register_import_routes
from .materials import Materials
from .material_routes import register_routes as register_material_routes
from .workbench import Workbench
from .workbench_routes import register_routes as register_workbench_routes
from .books import Books
from .books_routes import register_routes as register_book_routes


def create_app(root=None, frontend=None):
    store = Store(root or default_data_dir())
    jobs = Jobs(store)
    ai = LocalAi(store, jobs)
    speech = LocalSpeech(store)
    tts = LocalTts(store)
    teacher = Teacher(store, jobs, ai, speech, tts)
    speech.teacher_context_validator = teacher.validate_speech_context
    speech.on_before_disable = lambda: teacher.pause_all('语音识别已停用，教师问答暂停')
    tts.on_before_disable = lambda: teacher.pause_all('语音朗读已停用，教师问答暂停')
    backups = Backups(store, jobs)
    imports = Imports(store, jobs, backups, ai)
    batches = ImportBatches(imports)
    materials = Materials(store, batches)
    books = Books(store, materials, jobs)
    workbench = Workbench(store, materials, ai=ai, books=books)
    shutdown = threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        batches.start()
        monitor_stop = threading.Event()
        def monitor():
            while not monitor_stop.wait(1):
                try:
                    if not app.state.recovering:
                        exams.queue_evaluations(store, ai)
                except Exception:
                    logging.exception('考试到时处理或评阅调度失败，已保存记录保留')
        monitor_thread = threading.Thread(target=monitor, daemon=True, name='exam-deadline')
        monitor_thread.start()
        yield
        monitor_stop.set()
        monitor_thread.join(timeout=3)
        teacher.shutdown()
        tts.shutdown()
        speech.shutdown()
        ai.stop()
        jobs.cancel_all()
        workbench.shutdown()

    app = FastAPI(title='LearnDesk 本机接口', version='0.2.0', lifespan=lifespan)
    app.state.backups = backups
    app.state.store, app.state.shutdown = store, shutdown
    app.state.jobs, app.state.ai = jobs, ai
    app.state.imports, app.state.batches = imports, batches
    app.state.materials = materials
    app.state.books = books
    app.state.workbench = workbench
    app.state.speech = speech
    app.state.tts, app.state.teacher = tts, teacher
    app.state.recovering = False
    register_speech_routes(app, store, speech)
    register_tts_routes(app, tts)
    register_teacher_routes(app, teacher)
    register_import_routes(app, batches)
    register_material_routes(app, materials)
    register_workbench_routes(app, workbench)
    register_book_routes(app, books)
    register_migration(app, store)
    deletion_status = {}
    deletion_lock = threading.Lock()

    @app.middleware('http')
    async def local_only(request: Request, call_next):
        host = request.headers.get('host', '').split(':')[0]
        if host not in ['127.0.0.1', 'localhost', 'testserver']:
            return JSONResponse({'detail': '仅允许本机访问'}, status_code=403)
        origin = request.headers.get('origin')
        if origin and origin not in [f'http://{request.headers.get("host")}']:
            return JSONResponse({'detail': '拒绝其他页面的跨站请求'}, status_code=403)
        if request.method not in ['GET', 'HEAD']:
            if not request.headers.get('content-type', '').startswith('application/json'):
                return JSONResponse({'detail': '请使用 JSON 请求'}, status_code=415)
            if app.state.recovering:
                return JSONResponse({'detail': '正在恢复数据，请稍后再试'}, status_code=409)
        response = await call_next(request)
        if request.url.path in ('/', '/index.html'):
            response.headers['Cache-Control'] = 'no-cache'
        return response

    @app.exception_handler(ValueError)
    async def invalid(_, error):
        return JSONResponse({'detail': str(error)}, status_code=400)

    @app.exception_handler(Exception)
    async def unexpected(_, error):
        logging.exception('接口操作失败', exc_info=error)
        return JSONResponse({'detail': '操作未完成，已有数据保留。' + str(error)}, status_code=500)

    @app.get('/api/health', response_model=r.Health)
    def health():
        return {'app': 'LearnDesk', 'version': app.version, 'pid': os.getpid()}

    @app.get('/api/bootstrap', response_model=r.Bootstrap)
    def bootstrap():
        with store.read() as db:
            banks = [dict(r) for r in db.execute('SELECT b.*,COUNT(q.id) AS count FROM banks b LEFT JOIN questions q ON q.bank_id=b.id GROUP BY b.id ORDER BY b.created_at')]
            bank_ids = {b['id'] for b in banks}
            selected = store.meta(db, 'selected_bank')
            if not selected or selected not in bank_ids:
                selected = banks[0]['id'] if banks else ''
            return {'generation': store.meta(db, 'generation'), 'banks': banks,
                    'selected_bank': selected,
                    'data_root': str(store.root), 'notice': store.meta(db, 'recovery_notice'),
                    'ai': store.meta(db, 'ai')}

    @app.get('/api/preferences')
    def preferences_get():
        with store.read() as db:
            rows = db.execute('SELECT key,value FROM user_preferences').fetchall()
            return {'generation': store.meta(db, 'generation'), 'items': {row['key']: json.loads(row['value']) for row in rows}}

    @app.post('/api/preferences')
    def preferences_set(payload: dict):
        items = payload.get('items') if isinstance(payload, dict) else None
        if not isinstance(items, dict):
            raise ValueError('偏好设置格式无效')
        generation = payload.get('generation')
        # 书架与阅读排版含本库数据。旧客户端延迟到达的无代次写入不能进入恢复后的库。
        if not generation and any(key.startswith(('learndesk.shelf.', 'learndesk.reading.', 'learndesk.daily.')) for key in items):
            raise ValueError('保存阅读偏好前请重新载入当前学习库')
        stamp = now()
        with store.transaction(generation) as db:
            for key, value in items.items():
                if not isinstance(key, str) or not key or len(key) > 120:
                    raise ValueError('偏好键名无效')
                if value is None:
                    db.execute('DELETE FROM user_preferences WHERE key=?', (key,))
                else:
                    encoded = dumps(value)
                    if len(encoded) > 512 * 1024:
                        raise ValueError('单项偏好内容过大')
                    db.execute(
                        'INSERT INTO user_preferences(key,value,updated_at) VALUES(?,?,?) '
                        'ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at',
                        (key, encoded, stamp),
                    )
        return {'ok': True}

    @app.post('/api/banks', response_model=r.Bank)
    def bank_create(request: m.BankWrite):
        title = request.title.strip()
        if not title:
            raise ValueError('请输入题库名称')
        with store.transaction(request.generation) as db:
            materials.require_category(db, request.category_id)
            key = uid()
            db.execute('INSERT INTO banks(id,title,created_at,category_id) VALUES(?,?,?,?)', (key, title, now(), request.category_id))
        return {'id': key, 'title': title, 'category_id': request.category_id}

    @app.get('/api/banks/{bank_id}', response_model=r.BankData)
    def bank_data(bank_id: str):
        return store.bank_data(bank_id)

    @app.get('/api/banks/{bank_id}/delete-preview', response_model=r.BankDeletePreview)
    def bank_delete_preview(bank_id: str):
        return bank_delete.preview(store, jobs, bank_id)

    @app.post('/api/banks/{bank_id}/delete', response_model=r.BankDeleteResult)
    def bank_delete_commit(bank_id: str, request: m.BankDelete):
        # 进度独立于数据库锁；完整备份期间仍可读取，避免界面只显示无期限等待。
        with deletion_lock:
            if any(value['phase'] in ('checking', 'backup', 'committing') for value in deletion_status.values()):
                raise ValueError('已有题库正在备份删除，请等待完成')
            deletion_status[bank_id] = {'phase': 'checking', 'message': '正在核对题库记录',
                                        'completed_bytes': 0, 'total_bytes': 0}
        def report(**fields):
            with deletion_lock:
                deletion_status[bank_id].update(fields)
        try:
            teacher.pause_all('正在删除题库，教师问答已暂停')
            result = bank_delete.delete(store, jobs, backups, bank_id, request.generation,
                                        request.confirmation_title, request.state_token, progress=report)
            report(phase='done', message='题库已删除，完整备份已保留')
            return result
        except Exception:
            report(phase='failed', message='删除未完成，已有数据和备份已保留')
            raise

    @app.get('/api/banks/{bank_id}/delete-status', response_model=r.BankDeleteStatus)
    def bank_delete_status(bank_id: str):
        with deletion_lock:
            return dict(deletion_status.get(bank_id, {'phase': 'idle'}))

    @app.post('/api/questions', response_model=m.Question)
    def question_save(request: m.QuestionWrite):
        for attachment in request.question.attachments:
            imports.asset(attachment)
        imports.validate_source(request.question.source)
        return practice.save_question(store, request)

    @app.post('/api/drafts', response_model=r.Progress)
    def draft_save(request: m.Draft):
        return store.save_draft(request)

    @app.post('/api/sessions', response_model=m.Session)
    def session_save(request: m.SessionWrite):
        return practice.save_session(store, request)

    @app.get('/api/reviews/{bank_id}', response_model=list[r.ReviewRound])
    def reviews(bank_id: str):
        return review.list_rounds(store, bank_id)

    @app.post('/api/reviews', response_model=r.ReviewRound)
    def review_create(request: m.ReviewCreate):
        return review.create(store, request)

    @app.post('/api/reviews/{round_id}/position', response_model=r.ReviewRound)
    def review_position(round_id: str, request: m.ReviewPosition):
        return review.position(store, round_id, request)

    @app.post('/api/reviews/{round_id}/shuffle', response_model=r.ReviewRound)
    def review_shuffle(round_id: str, request: m.ReviewShuffle):
        return review.shuffle(store, round_id, request)

    @app.post('/api/reviews/{round_id}/draft', response_model=r.ReviewItem)
    def review_draft(round_id: str, request: m.ReviewDraft):
        return review.save_draft(store, round_id, request)

    @app.post('/api/reviews/{round_id}/reveal', response_model=r.ReviewItem)
    def review_reveal(round_id: str, request: m.ReviewPeek):
        return review.reveal(store, round_id, request)

    @app.post('/api/reviews/{round_id}/submit', response_model=r.Attempt)
    def review_submit(round_id: str, request: m.ReviewSubmission):
        result = review.submit(store, round_id, request)
        if result['question_snapshot']['question_type'] in m.SUBJECTIVE_TYPES and ai.automatic_since() and not result.get('evaluation'):
            try:
                ai.evaluate(result['id'], auto=True)
            except Exception as error:
                result = dict(result, review_notice='答案已保存，评阅未启动：' + str(error))
        return result

    @app.post('/api/reviews/{round_id}/rating', response_model=r.ReviewItem)
    def review_rating(round_id: str, request: m.ReviewRating):
        return review.rate(store, round_id, request)

    @app.post('/api/reviews/{round_id}/repeat', response_model=r.ReviewItem)
    def review_repeat(round_id: str, request: m.ReviewPeek):
        return review.repeat_item(store, round_id, request)

    @app.post('/api/attempts', response_model=r.Attempt)
    def submit(request: m.Submission):
        result = practice.submit(store, request)
        if result['question_snapshot']['question_type'] in m.SUBJECTIVE_TYPES and ai.automatic_since() and not result.get('evaluation'):
            try:
                ai.evaluate(result['id'], auto=True)
            except Exception as error:
                result = dict(result, review_notice='答案已保存，评阅未启动：' + str(error))
        return result

    @app.get('/api/attempts', response_model=list[r.Attempt])
    def attempts(question_id: str | None = None, bank_id: str | None = None):
        return practice.attempt_list(store, question_id, bank_id)

    @app.post('/api/attempts/{attempt_id}/rating', response_model=r.Attempt)
    def rating(attempt_id: str, request: m.Rating):
        return practice.rate(store, attempt_id, request)

    @app.post('/api/attempts/{attempt_id}/missed', response_model=r.Attempt)
    def missed(attempt_id: str, request: m.Missed):
        return practice.mark_missed(store, attempt_id, request)

    @app.post('/api/repeat', response_model=r.Ok)
    def repeat(request: m.IdsAction):
        practice.repeat(store, request)
        return {'ok': True}

    @app.post('/api/clear', response_model=r.Ok)
    def clear(request: m.IdsAction):
        backups.create('清除作答前')
        practice.clear_records(store, request)
        return {'ok': True}

    @app.get('/api/ai/status', response_model=r.AiStatus)
    def ai_status():
        return ai.status()

    @app.post('/api/ai/enable', response_model=r.AiStatus)
    def ai_enable():
        return ai.start_owned_async()

    @app.post('/api/ai/disable', response_model=r.AiStatus)
    def ai_disable():
        teacher.pause_all('AI 评阅已停用，教师问答暂停')
        return ai.disable()

    @app.post('/api/ai/settings', response_model=m.AiSettings)
    def ai_settings(request: m.AiSettings):
        ai.update_settings(request.model_dump())
        return request

    @app.post('/api/attempts/{attempt_id}/evaluate', response_model=r.CreatedJob)
    def evaluate(attempt_id: str):
        return {'job_id': ai.evaluate(attempt_id)}

    @app.get('/api/jobs', response_model=list[r.Job])
    def job_list():
        return jobs.list()

    @app.post('/api/jobs/{job_id}/pause', response_model=r.Ok)
    def pause(job_id: str):
        jobs.cancel(job_id)
        return {'ok': True}

    @app.post('/api/jobs/{job_id}/resume', response_model=r.Ok)
    def resume(job_id: str):
        job = next((j for j in jobs.list() if j['id'] == job_id), None)
        if not job or job['status'] not in ['paused', 'failed']:
            raise ValueError('只能继续暂停或失败的任务')
        if job['kind'] not in ['import', 'evaluation']:
            raise ValueError('请在原功能页面重新发起任务')
        if job['kind'] == 'import':
            if job['data'].get('parent_job'):
                raise ValueError('请在导入中心继续这份文件所在批次')
            jobs.resume(job_id, imports.run)
        else:
            ai.resume_evaluation(job_id)
        return {'ok': True}

    @app.post('/api/imports', response_model=r.CreatedJob)
    def import_create(request: m.ImportCreate):
        return {'job_id': imports.create(request)}

    @app.get('/api/imports/{job_id}/candidates', response_model=list[r.Candidate])
    def candidate_list(job_id: str):
        return imports.candidates(job_id)

    @app.post('/api/imports/{job_id}/candidates', response_model=r.CreatedId)
    def candidate_add(job_id: str, request: m.CandidateWrite):
        return {'id': imports.add_candidate(job_id, request)}

    @app.post('/api/candidates/{candidate_id}', response_model=r.Ok)
    def candidate_save(candidate_id: str, request: m.CandidateWrite):
        imports.update_candidate(candidate_id, request)
        return {'ok': True}

    @app.post('/api/imports/{job_id}/combine', response_model=r.CreatedId)
    def combine(job_id: str, request: m.CandidateSelection):
        return {'id': imports.combine(job_id, request)}

    @app.post('/api/imports/{job_id}/commit', response_model=r.ImportResult)
    def import_commit(job_id: str, request: m.CandidateSelection):
        return imports.commit(job_id, request)

    @app.get('/api/documents/{document_id}', response_model=r.Document)
    def document(document_id: str):
        return imports.document(document_id)

    @app.get('/api/documents/{document_id}/pages/{page}')
    def page_preview(document_id: str, page: int):
        return Response(imports.render_page(document_id, page), media_type='image/png')

    @app.post('/api/documents/{document_id}/pages/{page}/attach', response_model=r.Asset)
    def page_attach(document_id: str, page: int):
        return {'path': imports.attach_page(document_id, page)}

    @app.get('/api/imports/{job_id}/pages/{page}/text', response_model=r.Text)
    def page_text(job_id: str, page: int):
        if not any(j['id'] == job_id for j in jobs.list()) or page < 1:
            raise ValueError('页面不存在')
        path = store.directory / 'imports' / job_id / f'page-{page}.txt'
        return {'text': path.read_text(encoding='utf-8') if path.exists() else '本页尚未解析'}

    @app.post('/api/imports/{job_id}/pages/{page}/structure', response_model=r.CreatedJob)
    def page_structure(job_id: str, page: int):
        return {'job_id': imports.structure_page(job_id, page)}

    @app.get('/api/assets/{path:path}')
    def asset(path: str):
        return FileResponse(imports.asset('assets/' + path))

    @app.get('/api/backups', response_model=list[r.Backup])
    def backup_list():
        return backups.list()

    @app.post('/api/backups', response_model=r.Backup)
    def backup_create():
        return backups.create()

    @app.post('/api/restore/preview', response_model=r.RestorePreview)
    def restore_preview(request: m.FileAction):
        return backups.inspect(request.path)

    @app.post('/api/restore/commit', response_model=r.RestoreResult)
    def restore_commit(request: m.RestoreCommit):
        backups.check_restore_target(request.generation)
        app.state.recovering = True
        try:
            teacher.pause_all('正在恢复数据，教师问答已暂停')
            workbench.interrupt()
            workbench.bridge.disconnect()
            return backups.restore(request)
        finally:
            app.state.recovering = False

    @app.post('/api/shutdown', response_model=r.Ok)
    def stop():
        app.state.recovering = True
        with jobs.lock:
            jobs.suspended = True
        try:
            teacher.shutdown()
            tts.shutdown()
            speech.shutdown()
            ai.stop()
            jobs.cancel_all()
            workbench.shutdown()
        except Exception:
            app.state.recovering = False
            with jobs.lock:
                jobs.suspended = False
            raise
        shutdown.set()
        return {'ok': True}

    exam_routes.register(app, store, ai, before_start=lambda: teacher.pause_all('考试开始，教师问答已暂停'))
    from . import courses, daily, inquiry, lessons
    from . import examples
    examples.register(app, store)
    courses.register(app, store)
    lessons.register(app, store)
    daily.register(app, store)
    inquiry.register(app, store)
    front = Path(frontend) if frontend else Path(__file__).parent / 'web'
    if front.is_dir():
        # WebView2 按模块加载 PDF.js，不能沿用系统对 .mjs 的下载类型。
        mimetypes.add_type('text/javascript', '.mjs')
        app.mount('/', StaticFiles(directory=front, html=True), name='web')
    return app
