"""课程包只提供教学内容。导入期间不请求网址，也不运行随包文件。"""
from contextlib import contextmanager, nullcontext
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

from .backup import safe_members, sha256_file
from .course_models import Course
from .store import uid

EXTENSIONS = {'.mp4': 'video', '.m4v': 'video', '.webm': 'video',
              '.pdf': 'pdf', '.txt': 'article', '.md': 'article'}
STORED_FILE = re.compile(r'^[a-f0-9]{64}\.(mp4|m4v|webm|pdf|txt|md)$')


def asset(store, key):
    if not STORED_FILE.fullmatch(key):
        raise ValueError('课程附件标识无效')
    target = store.directory / 'assets' / 'courses' / key
    if not target.resolve().is_relative_to(store.directory.resolve()) or target.is_symlink():
        raise ValueError('附件路径无效')
    return target


def stage_local(store, request):
    source = Path(request.path)
    ext = source.suffix.lower()
    if not source.is_absolute() or not source.is_file() or ext not in EXTENSIONS:
        raise ValueError('请选择本地 PDF、文本或可播放的视频')
    if store.generation() != request.generation:
        raise ValueError('数据已切换，请重新选择文件')
    with tempfile.TemporaryDirectory(dir=store.root / 'runtime') as temp:
        copied = Path(temp) / 'source'
        shutil.copyfile(source, copied)
        key = sha256_file(copied) + ext
        with store.lock:
            if store.generation() != request.generation:
                raise ValueError('数据已切换，请重新选择文件')
            target = asset(store, key)
            target.parent.mkdir(exist_ok=True)
            if not target.exists() or sha256_file(target) != key.split('.')[0]:
                copied.replace(target)
    return {'file': key, 'id': uid(), 'kind': EXTENSIONS[ext], 'title': source.name}


def _check_path(name):
    ext = Path(name).suffix.lower()
    if name.startswith('materials/') and ext in EXTENSIONS:
        return
    if name.startswith('licenses/') and ext in ('.txt', '.md'):
        return
    if name.startswith(('lessons/', 'questions/', 'labs/')) and ext in ('.json', '.txt', '.md'):
        return
    if name != 'course.json':
        raise ValueError('课程包中存在不支持的文件')


@contextmanager
def read_package(store, path, extract=False):
    source = Path(path)
    if not source.is_file() or source.suffix.lower() not in ('.zip', '.learncourse'):
        raise ValueError('请选择 .learncourse 课程包')
    with tempfile.TemporaryDirectory(dir=store.root / 'runtime') as folder:
        try:
            with source.open('rb') as stream, zipfile.ZipFile(stream) as archive:
                names = safe_members(archive)
                if len(names) > 10000 or 'manifest.json' not in names or 'course.json' not in names:
                    raise ValueError('课程包缺少清单或课程文件，或文件过多')
                if (sum(f.file_size for f in archive.infolist()) > 8 * 1024**3
                        or archive.getinfo('manifest.json').file_size > 2 * 1024**2
                        or archive.getinfo('course.json').file_size > 32 * 1024**2):
                    raise ValueError('课程包超过大小限制')
                raw = archive.read('manifest.json')
                manifest = json.loads(raw)
                if not isinstance(manifest, dict) or manifest.get('format') != 'learndesk-course' or manifest.get('version') != 1:
                    raise ValueError('课程包格式或版本不支持')
                files = manifest.get('files')
                if not isinstance(files, dict) or set(files) != names - {'manifest.json'}:
                    raise ValueError('清单与实际文件不一致')
                course = Course.model_validate_json(archive.read('course.json'))
                wanted = set()
                for unit in course.units:
                    for lesson in unit.lessons:
                        if lesson.bank_ids or lesson.question_ids or any(r.ref for r in lesson.resources):
                            raise ValueError('课程包不能直接指定本机题库、资料或教材')
                        for r in lesson.resources:
                            if not r.file:
                                continue
                            name = r.file
                            ext = Path(name).suffix.lower()
                            if name not in files or not name.startswith('materials/') or EXTENSIONS.get(ext) != r.kind:
                                raise ValueError('课程资源缺失或类型不一致，请补齐后重新导入')
                            wanted.add(name)
                            r.file = str(files[name]) + ext
                staged = {}
                for name, expected in files.items():
                    _check_path(name)
                    if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
                        raise ValueError('课程包摘要无效')
                    if name.startswith('materials/') and name not in wanted:
                        raise ValueError('请先移除未使用的课程附件')
                    digest = sha256()
                    key = expected + Path(name).suffix.lower()
                    destination = Path(folder) / key if extract and name in wanted else None
                    with archive.open(name) as member:
                        with (destination.open('wb') if destination else nullcontext()) as out:
                            for data in iter(lambda: member.read(1024 * 1024), b''):
                                digest.update(data)
                                if out:
                                    out.write(data)
                    if digest.hexdigest() != expected:
                        raise ValueError('课程文件校验失败，请重新获取原包')
                    if destination:
                        staged[key] = destination
                fingerprint = sha256(raw).hexdigest()
        except (zipfile.BadZipFile, RuntimeError, KeyError, UnicodeDecodeError) as exc:
            raise ValueError('无法读取课程包，请检查文件完整性及加密状态') from exc
        yield course, fingerprint, staged
