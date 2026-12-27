"""个人疑问的本机契约。个人解释、验证与正式作答分别建模。"""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Key = Annotated[str, Field(min_length=1, max_length=256)]
Title = Annotated[str, Field(max_length=1000)]
Short = Annotated[str, Field(max_length=2000)]
Text = Annotated[str, Field(max_length=20000)]
Reason = Annotated[str, Field(max_length=10000)]
Revision = Annotated[int, Field(ge=0)]
Status = Literal['new', 'exploring', 'explained', 'verified']
Reaction = Literal['new', 'seen', 'later', 'dismissed', 'muted']


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class Source(Contract):
    kind: Key
    title: Title
    courseId: Key | None = None
    lessonId: Key | None = None
    courseTitle: Title | None = None
    lessonTitle: Title | None = None
    videoId: str = Field(default='', max_length=512)
    videoKey: str = Field(default='', max_length=512)
    handoutId: str = Field(default='', max_length=512)
    handoutKey: str = Field(default='', max_length=512)
    resourceId: str = Field(default='', max_length=512)
    materialId: Key | None = None
    bookId: Key | None = None
    noteId: Key | None = None
    labId: Key | None = None
    bankId: Key | None = None
    questionId: Key | None = None
    practiceId: Key | None = None
    clipId: Key | None = None
    fileId: Key | None = None
    inquiryId: Key | None = None
    author: Title | None = None
    url: Short | None = None
    date: str = Field(default='', max_length=10)
    issue: str = Field(default='', max_length=6)
    channel: str = Field(default='', max_length=64)
    version: str = Field(default='', max_length=256)
    contentVersion: str = Field(default='', max_length=64)
    section: Short = ''
    quote: Text = ''
    mark: Short | None = None
    domain: Title | None = None
    fields: Title | None = None
    question: Revision | None = None
    position: Revision | None = None
    block: Revision | None = None
    page: Revision | None = None
    seconds: float | None = Field(default=None, ge=0)
    offset: float | None = Field(default=None, ge=0)

    @model_validator(mode='after')
    def location(self):
        import re
        if not self.title.strip() or not self.kind.strip():
            raise ValueError('请补充资料名称和来源。')
        if self.kind == 'daily':
            # 历史摘录可能未记录题面版本。写入时还需按本库的摘录标识与原句核对。
            legacy_clip = self.clipId and self.quote and self.question is None and not self.version
            if (not re.fullmatch(r'\d{3,6}', self.issue) or not re.fullmatch('[0-9a-f]{64}', self.channel)
                    or not legacy_clip and not re.fullmatch('[0-9a-f]{64}', self.version)
                    or self.contentVersion and not re.fullmatch('[0-9a-f]{64}', self.contentVersion)
                    or date.fromisoformat(self.date).isoformat() != self.date):
                raise ValueError('请核对文章的归档、日期、篇号和版本。')
        return self


class Origin(Contract):
    generation: Key
    source: Source


class Mutation(Contract):
    generation: Key
    requestId: Key


class Fields(Contract):
    title: Title = ''
    initial: Text = ''
    draft: Text = ''
    draftReason: Reason = ''
    draftUncertain: Reason = ''
    draftEvidenceIds: list[Key] = []
    next: Short = ''
    nextDone: bool = False
    status: Status = 'new'
    pinned: bool = False
    paused: bool = False
    archived: bool = False
    trail: list[Source] = []


class Command(Mutation, Fields):
    action: Literal['create', 'edit', 'addEvidence', 'editEvidence', 'removeEvidence', 'restoreEvidence',
                    'explain', 'check', 'recall', 'link', 'unlink', 'merge', 'unmerge', 'saveNote']
    id: Key | None = None
    revision: Revision | None = None
    source: Source | None = None
    parentId: Key | None = None
    relatedId: Key | None = None
    otherId: Key | None = None
    otherRevision: Revision | None = None
    evidenceId: Key | None = None
    relation: Title = '暂时无法判断'
    nature: Title = '未知'
    note: Text = ''
    upstream: Short = ''
    text: Text = ''
    reason: Reason = ''
    uncertain: Reason = ''
    evidenceIds: list[Key] = []
    basis: Text = ''
    verified: bool = False


class Preferences(Contract):
    revision: Revision = 0
    enabled: bool = True
    home: bool = True
    daily: bool = True
    history: bool = True
    solved: bool = False
    hideInFocus: bool = True
    encounters: bool = True


class PreferenceWrite(Preferences):
    generation: Key
    revision: Revision


class ClueWrite(Contract):
    generation: Key
    inquiryId: Key
    id: Key
    state: Reaction


class ReminderWrite(Mutation):
    source: Source
    revision: Revision
    next: Short
    nextDone: bool = False


class Record(Contract):
    id: Key
    createdAt: str

    @field_validator('createdAt', 'updatedAt', check_fields=False)
    @classmethod
    def timestamp(cls, stamp):
        if not datetime.fromisoformat(stamp).tzinfo:
            raise ValueError('记录时间缺少时区。')
        return stamp


class Evidence(Record):
    source: Source
    relation: Title
    nature: Title
    note: Text
    upstream: Short
    removed: bool = False


class Version(Record):
    kind: Literal['explain', 'recall']
    text: Text
    reason: Reason
    uncertain: Reason
    evidenceIds: list[Key]


class Check(Record):
    text: Text
    basis: Text
    verified: bool
    evidenceIds: list[Key]


class Reminder(Record):
    source: Source
    next: Short
    nextDone: bool
    revision: int = Field(ge=1)
    updatedAt: str


class Inquiry(Record, Fields):
    source: Source | None = None
    revision: int = Field(ge=1)
    updatedAt: str
    evidence: list[Evidence] = []
    versions: list[Version] = []
    checks: list[Check] = []

    @model_validator(mode='after')
    def consistency(self):
        if not self.title.strip():
            raise ValueError('请填写问题。')
        records = [*self.versions, *self.checks, *self.evidence]
        if len(records) != len({r.id for r in records}):
            raise ValueError('问题历史记录重复。')
        ids = {e.id for e in self.evidence}
        for links in [self.draftEvidenceIds, *(r.evidenceIds for r in [*self.versions, *self.checks])]:
            if len(links) != len(set(links)) or not set(links) <= ids:
                raise ValueError('引用的证据不属于当前问题，请重新核对。')
        if any(not r.text.strip() for r in self.versions) or any(
                not r.text.strip() or not r.basis.strip() for r in self.checks):
            raise ValueError('请补全自己的说明和验证依据。')
        if self.status == 'verified' and (not self.checks or not self.checks[-1].verified):
            raise ValueError('确认验证时请写下验证内容和依据。')
        if self.status == 'explained' and not any(v.kind == 'explain' for v in self.versions):
            raise ValueError('请先保存一版自己的解释。')
        return self
