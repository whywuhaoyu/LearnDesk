"""本机语音朗读的运行状态；实际播报由教师会话控制。"""
from typing import Literal

from .models import Contract


class TtsAction(Contract):
    pass


class TtsStatus(Contract):
    phase: Literal['disabled', 'loading', 'ready', 'stopping', 'failed']
    ready: bool
    enabled: bool
    model: str
    message: str = ''
    playback_id: str | None = None


class TtsPlayback(Contract):
    playback_id: str
    status: Literal['synthesizing', 'playing', 'stopping', 'done', 'stopped', 'failed']
    error: str = ''
    message: str = ''
