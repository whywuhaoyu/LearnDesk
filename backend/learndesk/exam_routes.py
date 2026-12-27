"""随机考试本机接口；请求不接收可由试卷推导的题目、答案或截止时间。"""
from . import exams as service, exam_models as m


def register(app, store, ai, before_start=None):
    @app.get('/api/exams', response_model=m.ExamCatalog)
    def catalog(bank_id: str):
        return service.catalog(store, bank_id)

    @app.post('/api/exams', response_model=m.ExamRound)
    def prepare(request: m.ExamCreate):
        return service.prepare(store, request)

    @app.get('/api/exams/active', response_model=m.ExamStatus)
    def active():
        return service.active_status(store)

    @app.get('/api/exams/{exam_id}', response_model=m.ExamRound)
    def get(exam_id: str):
        return service.get(store, exam_id)

    @app.post('/api/exams/{exam_id}/start', response_model=m.ExamRound)
    def start(exam_id: str, request: m.ExamAction):
        if before_start:
            before_start()
        return service.start(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/draft', response_model=m.ExamRound)
    def draft(exam_id: str, request: m.ExamDraft):
        return service.save_draft(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/position', response_model=m.ExamRound)
    def position(exam_id: str, request: m.ExamPosition):
        return service.position(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/submit', response_model=m.ExamRound)
    def submit(exam_id: str, request: m.ExamAction):
        return service.submit(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/end', response_model=m.ExamRound)
    def end(exam_id: str, request: m.ExamAction):
        return service.submit(store, exam_id, request, abandon=True)

    @app.get('/api/exams/{exam_id}/report', response_model=m.ExamReport)
    def report(exam_id: str):
        return service.report(store, exam_id)

    @app.post('/api/exams/{exam_id}/rating', response_model=m.ExamRound)
    def rate(exam_id: str, request: m.ExamRating):
        return service.rate(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/sync-preview', response_model=m.ExamSyncPreview)
    def sync_preview(exam_id: str, request: m.ExamSelection):
        return service.sync_preview(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/sync', response_model=m.ExamSyncResult)
    def sync(exam_id: str, request: m.ExamSync):
        return service.sync(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/review-preview', response_model=m.ExamReviewPreview)
    def review_preview(exam_id: str, request: m.ExamSelection):
        return service.review_preview(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/review', response_model=m.ExamReviewResult)
    def review(exam_id: str, request: m.ExamReview):
        return service.make_review(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/repeat', response_model=m.ExamRound)
    def repeat(exam_id: str, request: m.ExamRepeat):
        return service.repeat(store, exam_id, request)

    @app.post('/api/exams/{exam_id}/evaluate', response_model=m.ExamEvaluationResult)
    def evaluate(exam_id: str, request: m.ExamQuestionAction):
        with store.transaction(request.generation) as db:
            service.ai_attempt(db, exam_id, request.question_id)
        return service.evaluate(store, ai, exam_id, request.question_id, request.generation)

    @app.get('/api/exams/{exam_id}/recovery/{question_id}', response_model=m.ExamRecovery)
    def recovery(exam_id: str, question_id: str):
        return service.recovery(store, exam_id, question_id)
