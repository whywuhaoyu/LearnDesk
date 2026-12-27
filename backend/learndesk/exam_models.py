"""随机考试的独立请求、持久化记录和响应契约。"""
from typing import Literal
from pydantic import Field, model_validator
from .models import Contract, Answer, Question, QuestionType, Mastery, Evaluation


class ExamTiming(Contract):
    typing_speed: float = Field(default=40, gt=0, le=10000, allow_inf_nan=False)
    essay_characters: int = Field(default=2000, ge=1, le=60000)
    multiplier: float = Field(default=1, gt=0, le=100, allow_inf_nan=False)


class ExamConfig(Contract):
    bank_id: str
    chapter_mode: Literal['manual', 'random'] = 'manual'
    chapters: list[str] = Field(default_factory=list)
    chapter_count: int = Field(default=1, ge=1)
    question_types: list[QuestionType] = Field(min_length=1)
    count: int = Field(default=10, ge=1)
    distribution: Literal['balanced', 'random'] = 'balanced'
    timing: ExamTiming = Field(default_factory=ExamTiming)

    @model_validator(mode='after')
    def distinct(self):
        if len(set(self.chapters)) != len(self.chapters) or len(set(self.question_types)) != len(self.question_types):
            raise ValueError('章节或题型不能重复')
        return self


class ExamAction(Contract):
    generation: str = Field(min_length=1)


class ActiveExam(Contract):
    id: str
    bank_id: str


class ExamStatus(ExamAction):
    exam: ActiveExam | None


class ExamCreate(ExamAction):
    request_id: str = Field(min_length=8, max_length=100)
    config: ExamConfig


class ExamRepeat(ExamAction):
    request_id: str = Field(min_length=8, max_length=100)


class ExamDraft(ExamAction):
    question_id: str
    revision: int = Field(ge=1)
    expected_revision: int | None = Field(default=None, ge=0)
    timing_only: bool = False
    answer: Answer
    flagged: bool = False
    active_ms: int = Field(default=0, ge=0)


class ExamPosition(ExamAction):
    index: int = Field(ge=0)


class ExamRating(ExamAction):
    question_id: str
    mastery: Mastery


class ExamQuestionAction(ExamAction):
    question_id: str


class ExamEvaluationResult(Contract):
    job_id: str | None
    message: str = ''


class ExamSelection(ExamAction):
    question_ids: list[str] = Field(min_length=1)


class ExamSync(ExamSelection):
    state_token: str


class ExamReview(ExamSelection):
    expected_active_review_id: str | None = None
    end_existing: bool = False


class ExamItem(Contract):
    question_id: str
    question_snapshot: Question | None = None
    answer: Answer = Field(default_factory=Answer)
    revision: int = 0
    suggested_seconds: int
    active_ms: int = 0
    flagged: bool = False
    mastery: Mastery | None = None
    evaluation: Evaluation | None = None
    correct: bool | None = None
    evaluation_job_id: str | None = None
    evaluation_notice: str = ''
    synced_mastery: Mastery | None = None
    synced_at: str | None = None
    recovery_available: bool = False


class ExamRound(Contract):
    id: str
    bank_id: str
    paper_id: str
    request_id: str
    config: ExamConfig
    status: Literal['prepared', 'active', 'submitted', 'abandoned']
    created_at: str
    started_at: str | None = None
    deadline: str | None = None
    finished_at: str | None = None
    finish_reason: str = ''
    selected_chapters: list[str]
    covered_chapters: list[str]
    type_counts: dict[str, int]
    chapter_counts: dict[str, int]
    queue: list[str]
    index: int = 0
    total_seconds: int
    server_time: str = ''
    items: dict[str, ExamItem] = Field(default_factory=dict)


class ExamCatalog(Contract):
    rounds: list[ExamRound]
    active_id: str | None = None
    active_bank_id: str | None = None
    config: ExamConfig | None = None


class ExamStats(Contract):
    count: int = 0
    answered: int = 0
    objective_count: int = 0
    correct_count: int = 0
    objective_accuracy: float | None = None
    unknown: int = 0
    learning: int = 0
    familiar: int = 0
    mastered: int = 0
    pending: int = 0
    overtime: int = 0
    active_seconds: float = 0
    characters: int = 0
    output_speed: float | None = None


class ExamReport(Contract):
    exam: ExamRound
    total: ExamStats
    by_chapter: dict[str, ExamStats]
    by_type: dict[str, ExamStats]
    elapsed_seconds: float
    away_seconds: float
    unanswered_parts: int
    previous_same_paper: ExamStats | None = None


class ExamSyncEntry(Contract):
    question_id: str
    title: str
    current: Mastery | None
    proposed: Mastery | None
    eligible: bool
    reason: str


class ExamSyncPreview(Contract):
    state_token: str
    entries: list[ExamSyncEntry]


class ExamSyncResult(Contract):
    synced: int


class ExamReviewPreview(Contract):
    active_review_id: str | None
    eligible_ids: list[str]
    skipped: int


class ExamReviewResult(Contract):
    round_id: str


class ExamRecovery(Contract):
    available: bool
    answer: Answer | None = None
    revision: int | None = None
