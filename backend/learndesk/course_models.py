"""课程文件与本机接口共享的内容约束。课件和学员记录分别存储。"""
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, StringConstraints, model_validator

from .models import Answer, Contract, Question

Key = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9_-]{1,96}$')]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Template = Literal['video', 'practice', 'reading', 'exam', 'custom']


class Write(Contract):
    generation: str


class SubjectWrite(Write):
    id: Key | None = None
    title: Name
    template: Template = 'custom'
    archived: bool = False
    position: int | None = Field(default=None, ge=0)


class Resource(Contract):
    id: Key
    title: Name
    kind: Literal['video', 'pdf', 'article', 'book', 'material', 'text']
    url: str = Field(default='', max_length=4096)
    file: str = Field(default='', max_length=512)
    ref: str = Field(default='', max_length=128)
    ref_version: str = Field(default='', pattern=r'^(?:[a-f0-9]{64})?$', exclude_if=lambda v: not v)
    text: str = Field(default='', max_length=1000000)
    page: int = Field(default=1, ge=1, le=100000)
    author: str = ''
    access: str = ''
    primary: bool = False

    @model_validator(mode='after')
    def check_target(self):
        if sum(bool(s) for s in (self.url, self.file, self.ref, self.text)) != 1:
            raise ValueError('每项资料应指定一个来源')
        if self.url:
            parsed = urlsplit(self.url)
            if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError('请输入公开的网页地址')
        if self.ref and self.kind not in ('material', 'book', 'video', 'pdf'):
            raise ValueError('此类型不能关联资料馆条目')
        if self.ref_version and not (self.ref and self.kind in ('video', 'pdf')):
            raise ValueError('只有关联的视频或 PDF 可以指定资料版本')
        if self.text and self.kind != 'text':
            raise ValueError('正文资料类型不匹配')
        return self


class Diagram(Contract):
    left: Name
    right: Name
    label: Name


class Lesson(Contract):
    id: Key
    title: Name
    minutes: int = Field(default=20, ge=1, le=1440)
    goal: str = ''
    prerequisite: str = ''
    guide: str = ''
    example: str = ''
    action: str = ''
    hints: list[str] = []
    mistake: str = ''
    check: str = ''
    code: str = ''
    lab: bool = False
    expected: str = Field(default='', max_length=500)
    diagram: Diagram | None = None
    resources: list[Resource] = []
    questions: list[Question] = []
    bank_ids: list[Key] = []
    question_ids: list[str] = []

    @model_validator(mode='after')
    def validate_ids(self):
        for rows in (self.resources, self.questions):
            if len({r.id for r in rows}) != len(rows) or any(not r.id or '/' in r.id for r in rows):
                raise ValueError('同一小节中的资料或题目标识重复或为空')
        for q in self.questions:
            q.require_answer()
            if q.source or q.attachments:
                raise ValueError('内置题目请使用文本和选项，外部附件请关联本机题库')
        if sum(r.primary for r in self.resources) > 1:
            raise ValueError('只能指定一个主课来源')
        return self


class Unit(Contract):
    id: Key
    title: Name
    stage: str = ''
    lessons: list[Lesson] = []


class Course(Contract):
    id: Key
    title: Name
    subject: Name
    version: int = Field(default=1, ge=1)
    template: Template = 'video'
    author: str = ''
    units: list[Unit] = Field(min_length=1)

    @model_validator(mode='after')
    def ensure_identifiers(self):
        lessons = [lesson.id for unit in self.units for lesson in unit.lessons]
        if len({u.id for u in self.units}) != len(self.units) or len(lessons) != len(set(lessons)):
            raise ValueError('单元或小节标识重复，无法安全对应学习记录')
        return self

    def lesson(self, key):
        for unit in self.units:
            for lesson in unit.lessons:
                if lesson.id == key:
                    return lesson
        raise ValueError('小节已移出当前课程，学习记录仍然保留')


class CourseWrite(Write):
    subject_id: Key
    course: Course
    expected_revision: int = Field(ge=0)
    archived: bool = False


class FileSelect(Write):
    path: str = Field(max_length=2048, min_length=1)


class CoursePackageCommit(FileSelect):
    fingerprint: str
    subject_id: Key | None = None
    expected_revision: int = Field(ge=0)
    replace_edited: bool = False


class LessonWrite(Write):
    active: bool = True
    course_revision: int | None = Field(default=None, ge=1)
    course_id: Key
    lesson_id: Key
    revision: int = Field(ge=0)


class StudyPosition(Contract):
    resource_id: str = ''
    seconds: float = Field(default=0, ge=0, le=864000, allow_inf_nan=False)
    handout_id: str = ''
    page: int = Field(default=1, ge=1, le=100000)


class DraftAnchor(StudyPosition):
    id: Key


class ProgressWrite(LessonWrite):
    done: bool | None = None
    page_only: bool = False
    note_draft: str | None = Field(default=None, max_length=200000)
    note_draft_anchor: DraftAnchor | None = None
    cursor: str = Field(default='', max_length=256)
    resource_id: str = ''
    seconds: float | None = Field(default=None, ge=0, le=864000, allow_inf_nan=False)
    page: int | None = Field(default=None, ge=1, le=100000)
    tab: Literal['guide', 'notes', 'quiz', 'lab', 'outline', ''] = ''
    starred: bool | None = None


class NoteWrite(LessonWrite, StudyPosition):
    id: Key | None = None
    body: str = Field(min_length=1, max_length=200000)


class PracticeWrite(LessonWrite):
    question_id: str = Field(min_length=1, max_length=256)
    answer: Answer = Answer()
    action: Literal['draft', 'submit', 'rate', 'repeat', 'review', 'hint', 'reference']
    position: StudyPosition | None = None
    mastery: Literal['learning', 'familiar', 'mastered'] | None = None
    review: bool = False


class LabWrite(LessonWrite):
    result: str = Field(max_length=200000)
    reflection: str = Field(default='', max_length=200000)
    completed: bool = False


class TutorRequest(Write):
    course_id: Key
    lesson_id: Key
    excerpt: str = Field(max_length=4000)
    question: str = Field(min_length=1, max_length=2000)
    confirmed: bool = False
