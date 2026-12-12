"""教师模式沿用本机 JSON 接口与来源检查，不调用普通练习提交接口。"""
from . import teacher_models as m


def register_routes(app, teacher):
    @app.post('/api/teacher/preview', response_model=m.TeacherPreview)
    def preview(request: m.TeacherConfig):
        return teacher.preview(request)

    @app.get('/api/teacher/rounds', response_model=m.TeacherRoundList)
    def rounds(bank_id: str = ''):
        return teacher.list(bank_id)

    @app.post('/api/teacher/rounds', response_model=m.TeacherDetail)
    def create(request: m.TeacherConfig):
        return teacher.create(request)

    @app.get('/api/teacher/rounds/{round_id}', response_model=m.TeacherDetail)
    def detail(round_id: str):
        return teacher.detail(round_id)

    @app.post('/api/teacher/rounds/{round_id}/poll', response_model=m.TeacherDetail)
    def poll(round_id: str, request: m.TeacherAction):
        return teacher.poll(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/draft', response_model=m.TeacherDetail)
    def draft(round_id: str, request: m.TeacherDraft):
        return teacher.draft(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/start', response_model=m.TeacherDetail)
    def start(round_id: str, request: m.TeacherAction):
        return teacher.start(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/resume', response_model=m.TeacherDetail)
    def resume(round_id: str, request: m.TeacherAction):
        return teacher.resume(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/pause', response_model=m.TeacherDetail)
    def pause(round_id: str, request: m.TeacherAction):
        return teacher.pause(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/submit', response_model=m.TeacherDetail)
    def submit(round_id: str, request: m.TeacherSubmission):
        return teacher.submit(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/replay', response_model=m.TeacherDetail)
    def replay(round_id: str, request: m.TeacherAction):
        return teacher.replay(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/listen', response_model=m.TeacherDetail)
    def listen(round_id: str, request: m.TeacherAction):
        return teacher.listen(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/skip', response_model=m.TeacherDetail)
    def skip(round_id: str, request: m.TeacherAction):
        return teacher.skip(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/restart', response_model=m.TeacherDetail)
    def restart(round_id: str, request: m.TeacherAction):
        return teacher.restart(round_id, request)

    @app.post('/api/teacher/rounds/{round_id}/finish', response_model=m.TeacherDetail)
    def finish(round_id: str, request: m.TeacherAction):
        return teacher.finish(round_id, request)
