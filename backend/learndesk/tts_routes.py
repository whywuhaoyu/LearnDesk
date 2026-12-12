"""朗读模型接口沿用本机来源、JSON 和恢复期限制。"""
from . import tts_models as m


def register_routes(app, tts):
    @app.get('/api/tts/status', response_model=m.TtsStatus)
    def status():
        return tts.status()

    @app.post('/api/tts/enable', response_model=m.TtsStatus)
    def enable(request: m.TtsAction):
        return tts.enable()

    @app.post('/api/tts/disable', response_model=m.TtsStatus)
    def disable(request: m.TtsAction):
        return tts.disable()
