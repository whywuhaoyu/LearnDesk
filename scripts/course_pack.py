"""从一份课程目录生成 .learncourse。只包含清单引用的资源与许可。"""
import argparse
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def build(root, output):
    root = Path(root).resolve()
    course = json.loads((root / 'course.json').read_text(encoding='utf-8'))
    names = {'course.json'}
    for unit in course['units']:
        for lesson in unit['lessons']:
            if lesson.get('bank_ids') or lesson.get('question_ids') or any(r.get('ref') for r in lesson.get('resources', [])):
                raise ValueError('课程包不能直接指定本机题库、资料或教材')
            for resource in lesson.get('resources', []):
                name = resource.get('file')
                if name:
                    if not name.startswith('materials/') or '\\' in name or ':' in name or '..' in PurePosixPath(name).parts:
                        raise ValueError('文件引用必须在 materials 目录内')
                    names.add(name)
    names.update(p.relative_to(root).as_posix() for p in (root / 'licenses').glob('*') if p.suffix in ('.txt', '.md'))
    hashes = {}
    for name in sorted(names):
        p = root / name
        if not p.resolve().is_relative_to(root) or not p.is_file() or p.is_symlink():
            raise ValueError('缺少可用的包内文件 ' + name)
        with p.open('rb') as f:
            hashes[name] = file_digest(f, 'sha256').hexdigest()
    manifest = {'format': 'learndesk-course', 'version': 1, 'files': hashes}
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, 'w') as z:
        z.writestr(ZipInfo('manifest.json'), json.dumps(manifest, ensure_ascii=False))
        for name in hashes:
            item = ZipInfo(name)
            item.compress_type = ZIP_DEFLATED
            with (root / name).open('rb') as src, z.open(item, 'w', force_zip64=True) as dst:
                copyfileobj(src, dst, 1024 * 1024)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, nargs='?')
    parser.add_argument('output', type=Path, nargs='?')
    parser.add_argument('--examples', action='store_true')
    args = parser.parse_args()
    if args.examples:
        examples = Path(__file__).resolve().parents[1] / 'examples'
        for item in ('evidence', 'java'):
            build(examples / item, examples / 'packages' / (item + '.learncourse'))
    elif args.directory and args.output and args.output.suffix == '.learncourse':
        if args.output.exists():
            parser.error('输出文件已存在，请指定新文件名')
        build(args.directory, args.output)
    else:
        parser.error('请指定课程目录和输出文件，或使用 --examples')
