"""批次导入的请求与响应；来源、候选和正式题目共用 Question 契约。"""
from typing import Annotated, Literal
from pydantic import Field, model_validator
from .models import Contract, Question, Source


class BatchCreate(Contract):
    generation: str
    bank_id: str
    paths: list[str] = Field(min_length=1, max_length=50)
    page_start: int = Field(default=1, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    layout: Literal['auto', 'single', 'double'] = 'auto'
    ocr: bool = False

    @model_validator(mode='after')
    def page_range(self):
        if self.page_end and self.page_end < self.page_start:
            raise ValueError('结束页不能早于开始页')
        return self


class BatchAction(Contract):
    generation: str
    file_id: str | None = None


class OcrPage(Contract):
    generation: str
    page: int = Field(ge=1)


class SheetMapping(Contract):
    sheet: str
    header_row: int = Field(default=1, ge=1)
    title: int = Field(ge=0)
    reference: int | None = Field(default=None, ge=0)
    explanation: int | None = Field(default=None, ge=0)
    chapter: int | None = Field(default=None, ge=0)
    number: int | None = Field(default=None, ge=0)
    question_type: int | None = Field(default=None, ge=0)
    options: list[Annotated[int, Field(ge=0)]] = Field(default_factory=list, max_length=8)


class MappingWrite(Contract):
    generation: str
    sheets: list[SheetMapping] = Field(min_length=1)


class ImportSelection(Contract):
    generation: str
    ids: list[str] = Field(min_length=1, max_length=50000)


class ImportCommit(ImportSelection):
    digest: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_id: str = Field(pattern=r'^[A-Za-z0-9_-]{8,100}$')


class ImportFile(Contract):
    paused: bool = False
    id: str
    name: str
    status: str
    stage: str
    message: str = ''
    document_id: str = ''
    count: int = 0
    reviewed: int = 0
    committed: int = 0
    reviewed_pending: int = Field(0, description='已校对且尚未提交的候选数量，不包含已合并记录')
    merged: int = Field(0, description='已合并到其他候选的数量；旧 committed 计数仍包含本项')
    completed: int = 0
    total: int = 0
    saved_bytes: int = 0
    total_bytes: int = 0


class BatchInfo(Contract):
    id: str
    bank_id: str
    bank_title: str
    current_bank_title: str
    status: str
    created_at: str
    files: list[ImportFile]


class CandidateSummary(Contract):
    id: str
    job_id: str
    title: str
    chapter: str
    reviewed: bool
    committed_id: str | None = None
    warning: str = ''
    source: Source | None = None


class CandidatePage(Contract):
    items: list[CandidateSummary]
    total: int
    page: int
    page_size: int


class CandidateDetail(Contract):
    id: str
    job_id: str
    question: Question
    warning: str = ''
    reviewed: bool
    allow_conflict: bool = False
    committed_id: str | None = None


class PreflightIssue(Contract):
    id: str
    title: str
    message: str


class ImportPreflight(Contract):
    digest: str
    selected: int
    ready: int
    duplicates: int
    issues: list[PreflightIssue]


class BatchCommitResult(Contract):
    request_id: str
    imported: int
    duplicates: int


class SourceBlock(Contract):
    index: int
    kind: str
    text: str
    rows: list[list[str]] = Field(default_factory=list)
    images: list[str] = Field(default_factory=list)
    warning: str = ''


class SourcePreview(Contract):
    name: str
    kind: str
    sheet: str = ''
    total: int
    start: int
    blocks: list[SourceBlock]


class SheetPreview(Contract):
    name: str
    total_rows: int
    rows: list[list[str]]


class MappingPreview(Contract):
    sheets: list[SheetPreview]
    mapping: list[SheetMapping] = Field(default_factory=list)
