"""背诵教师专属记录与本机接口契约，不复用普通练习的作答状态。"""
from typing import Literal

from pydantic import Field

from .models import Contract, Question

TEACHER_ID = r'^[A-Za-z0-9_-]{1,120}$'


class TeacherAction(Contract):
    generation: str = Field(min_length=1, max_length=120)


class ConfirmedPart(Contract):
    question_id: str = Field(min_length=1, max_length=120)
    part_id: str = Field(min_length=1, max_length=40)


class TeacherConfig(TeacherAction):
    bank_id: str = Field(min_length=1, max_length=120)
    chapters: list[str] = Field(default_factory=list)
    question_type: Literal['all', 'short_answer', 'case_analysis'] = 'all'
    order: Literal['sequential', 'random'] = 'sequential'
    confirmed_parts: list[ConfirmedPart] = Field(default_factory=list)
    voice: Literal['zf_001', 'zm_009'] = 'zf_001'
    speed: Literal[0.85, 1.0, 1.15] = 1.0


class TeacherDraft(TeacherAction):
    item_id: str = Field(min_length=1, max_length=120)
    answer_epoch: int = Field(ge=0)
    revision: int = Field(ge=1)
    text: str = Field(max_length=60000)


class TeacherSubmission(TeacherDraft):
    submission_id: str = Field(pattern=r'^[A-Za-z0-9_-]{8,100}$')
    replaces_attempt_id: str | None = Field(default=None, max_length=100)


class TeacherCriterion(Contract):
    index: int = Field(ge=0)
    text: str = Field(min_length=1)


class TeacherEvidence(Contract):
    attempt_id: str
    quote: str


class TeacherPoint(Contract):
    index: int = Field(ge=0)
    status: Literal['covered', 'partial', 'missing', 'incorrect', 'uncertain']
    evidence: list[TeacherEvidence] = Field(default_factory=list)
    reason: str = ''


class TeacherError(TeacherEvidence):
    id: str
    reason: str = ''


class TeacherCorrection(TeacherEvidence):
    error_id: str
    previous_attempt_id: str
    previous_quote: str
    reason: str = ''


class TeacherEvaluation(Contract):
    passed: bool = False
    valid: bool = False
    points: list[TeacherPoint] = Field(default_factory=list)
    errors: list[TeacherError] = Field(default_factory=list)
    corrections: list[TeacherCorrection] = Field(default_factory=list)
    uncertain: bool = False
    summary: str = ''
    hint: str = ''
    model: str = ''
    evaluated_at: str = ''
    kind: Literal['teacher'] = 'teacher'


class TeacherAttempt(Contract):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{8,100}$')
    item_id: str = Field(pattern=TEACHER_ID)
    answer_epoch: int = Field(ge=0)
    revision: int = Field(ge=1)
    kind: Literal['answer', 'supplement', 'correction']
    text: str = Field(max_length=60000)
    submitted_at: str
    replaces_attempt_id: str | None = None
    replaced_by: str | None = None
    evaluation: TeacherEvaluation | None = None


class TeacherItem(Contract):
    id: str = Field(pattern=TEACHER_ID)
    round_id: str = Field(pattern=TEACHER_ID)
    question_id: str
    part_id: str = ''
    question_snapshot: Question
    prompt: str
    material: str = ''
    reference: str
    criteria: list[TeacherCriterion] = Field(min_length=1)
    confirmed_text_analysis: bool = False
    draft: str = ''
    revision: int = Field(default=0, ge=0)
    answer_epoch: int = Field(default=0, ge=0)
    status: Literal['pending', 'passed', 'skipped', 'uncertain'] = 'pending'
    passed_at: str | None = None
    attempts: list[TeacherAttempt] = Field(default_factory=list)


class TeacherRound(Contract):
    id: str = Field(pattern=TEACHER_ID)
    bank_id: str
    created_at: str
    updated_at: str
    config: TeacherConfig
    queue: list[str]
    index: int = Field(default=0, ge=0)
    status: Literal['paused', 'active', 'completed', 'finished'] = 'paused'
    phase: Literal['paused', 'speaking', 'listening', 'evaluating', 'feedback', 'completed'] = 'paused'
    voice: Literal['zf_001', 'zm_009'] = 'zf_001'
    speed: Literal[0.85, 1.0, 1.15] = 1.0
    message: str = ''
    material_read: list[str] = Field(default_factory=list)
    finished_at: str | None = None


class TeacherSummary(Contract):
    first_pass: int = 0
    supplemented_pass: int = 0
    skipped: int = 0
    uncertain: int = 0
    pending: int = 0
    passed_questions: int = 0
    total_questions: int = 0


class TeacherDetail(Contract):
    generation: str
    round: TeacherRound
    items: list[TeacherItem]
    current_item_id: str | None
    summary: TeacherSummary


class TeacherRoundList(Contract):
    rounds: list[TeacherRound]
    active_id: str | None = None


class PreviewPart(Contract):
    part_id: str
    title: str
    eligible: bool
    reason: str = ''
    requires_confirmation: bool = True


class PreviewQuestion(Contract):
    question_id: str
    title: str
    chapter: str
    question_type: str
    eligible: bool
    reason: str = ''
    parts: list[PreviewPart] = Field(default_factory=list)


class TeacherPreview(Contract):
    questions: list[PreviewQuestion]
    eligible_units: int
