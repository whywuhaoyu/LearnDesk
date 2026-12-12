"""显式安装示例。应用启动不依赖示例，也不会覆盖已有课程。"""
from contextlib import ExitStack
from pathlib import Path
from typing import Literal

from pydantic import Field
from .course_models import Write
from .course_packages import asset, read_package
from .courses import _save, _subject


class Install(Write):
    names: list[Literal['evidence', 'java']] = Field(min_length=1, max_length=2)


def register(app, store):
    @app.post('/api/courses/examples')
    def install(request: Install):
        root = Path(__file__).parent / 'examples'
        if not root.is_dir():
            root = Path(__file__).resolve().parents[2] / 'examples' / 'packages'
        with ExitStack() as stack:
            packages = [stack.enter_context(read_package(store, str(root / (n + '.learncourse')), extract=True))
                        for n in dict.fromkeys(request.names)]
            with store.transaction(request.generation) as db:
                result = []
                for course, fingerprint, staged in packages:
                    if db.execute('SELECT id FROM courses WHERE id=?', (course.id,)).fetchone():
                        result.append({'id': course.id, 'changed': False})
                        continue
                    subject = _subject(db, course.subject, course.template)
                    for key, source in staged.items():
                        target = asset(store, key)
                        target.parent.mkdir(exist_ok=True)
                        if not target.exists():
                            source.replace(target)
                    result.append(_save(db, store, course, subject, 0, fingerprint=fingerprint, edited=False))
                return result
