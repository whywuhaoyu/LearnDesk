"""离线语音的运行状态、录音上下文与本机接口契约。"""
from typing import Literal

from pydantic import Field, model_validator

from .models import Contract


class SpeechAction(Contract):
    pass


class SpeechStart(Contract):
    generation: str = Field(min_length=1, max_length=120)
    mode: Literal['practice', 'review', 'exam', 'teacher']
    question_id: str = Field(min_length=1, max_length=120)
    round_id: str = Field(default='', max_length=120)
    exam_id: str = Field(default='', max_length=120)
    part_id: str = Field(default='', max_length=40)
    teacher_round_id: str = Field(default='', max_length=120)
    teacher_item_id: str = Field(default='', max_length=120)
    teacher_turn_id: str = Field(default='', max_length=120)
    teacher_revision: int = Field(default=0, ge=0)

    @model_validator(mode='after')
    def context_matches(self):
        if self.mode == 'practice' and (self.round_id or self.exam_id):
            raise ValueError('普通练习不能带复习轮次或考试标识')
        if self.mode == 'review' and (not self.round_id or self.exam_id):
            raise ValueError('书面复习需要有效轮次，不能带考试标识')
        if self.mode == 'exam' and (not self.exam_id or self.round_id):
            raise ValueError('考试需要有效考试标识，不能带复习轮次')
        teacher_ids = (self.teacher_round_id, self.teacher_item_id, self.teacher_turn_id)
        if self.mode == 'teacher':
            if not all(teacher_ids) or self.round_id or self.exam_id:
                raise ValueError('背诵教师需要有效轮次、作答单元和回答标识')
        elif any(teacher_ids) or self.teacher_revision:
            raise ValueError('只有背诵教师可以携带教师会话标识')
        return self


class SpeechSessionAction(Contract):
    session_id: str = Field(min_length=1, max_length=120)


class SpeechStatus(Contract):
    phase: Literal['disabled', 'loading', 'ready', 'stopping', 'failed']
    ready: bool
    enabled: bool
    model: str
    message: str = ''
    session_id: str | None = None


class SpeechSession(Contract):
    session_id: str
    status: Literal['recording', 'stopping', 'stopped', 'failed']
    text: str = ''
    revision: int = 0
    finalized_text: str = ''
    finalized_revision: int = 0
    message: str = ''
