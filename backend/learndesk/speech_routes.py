"""语音接口沿用应用的本机来源、JSON 与数据恢复保护。"""
from . import speech_models as m


def register_routes(app, store, speech):
    @app.get('/api/speech/status', response_model=m.SpeechStatus)
    def status():
        return speech.status()

    @app.post('/api/speech/enable', response_model=m.SpeechStatus)
    def enable(request: m.SpeechAction):
        return speech.enable()

    @app.post('/api/speech/disable', response_model=m.SpeechStatus)
    def disable(request: m.SpeechAction):
        return speech.disable()

    @app.post('/api/speech/start', response_model=m.SpeechSession)
    def start(request: m.SpeechStart):
        return speech.start(request)

    @app.post('/api/speech/poll', response_model=m.SpeechSession)
    def poll(request: m.SpeechSessionAction):
        return speech.poll(request.session_id)

    @app.post('/api/speech/stop', response_model=m.SpeechSession)
    def stop(request: m.SpeechSessionAction):
        return speech.stop(request.session_id)
