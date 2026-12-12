"""标准题库 ZIP 的附件与来源。v1 只含 PDF，v2 显式声明原件和规范化预览。"""
import hashlib
import json
from pathlib import Path
import re
import shutil
from .backup import safe_members, sha256_file
from .store import atomic_json

IMAGES = {'.png', '.jpg', '.jpeg', '.webp', '.gif'}
ORIGINALS = {'.pdf', '.docx', '.xlsx', '.csv', '.txt', '.md', '.markdown'}


def unpack(imports, context, archive):
    names = safe_members(archive)
    if 'question-bank.json' not in names or archive.getinfo('question-bank.json').file_size > 100 * 1024 * 1024:
        raise ValueError('这不是标准题库包：缺少 question-bank.json')
    content = json.loads(archive.read('question-bank.json'))
    if content.get('format') != 'learndesk-question-bank' or content.get('version') not in (1, 2):
        raise ValueError('不是受支持的 LearnDesk 题库包')
    assets = content.get('assets', [])
    if not isinstance(assets, list) or any(not isinstance(e, dict) or not isinstance(e.get('path'), str) or not re.fullmatch(r'[a-fA-F0-9]{64}', e.get('sha256', '')) for e in assets):
        raise ValueError('附件清单需包含文件路径和 SHA256')
    if len({e['path'].casefold() for e in assets}) != len(assets):
        raise ValueError('附件清单中有重复路径')
    if any(e['path'] not in names or not e['path'].startswith('assets/') for e in assets):
        raise ValueError('附件清单与包内文件不一致')
    allowed = IMAGES | {'.pdf'} if content['version'] == 1 else IMAGES | ORIGINALS | {'.json'}
    if any(Path(e['path']).suffix.lower() not in allowed for e in assets):
        raise ValueError('题库包包含不支持的附件格式')
    if sum(archive.getinfo(e['path']).file_size for e in assets) > shutil.disk_usage(imports.store.root).free * .8:
        raise ValueError('数据盘空间不足以保存题库附件')
    asset_map = {}
    for entry in assets:
        context.check()
        relative = 'assets/' + context.id + '/' + entry['path'][7:]
        target = imports.store.directory / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        pending = target.with_name(target.name + '.pending')
        with archive.open(entry['path']) as source, pending.open('wb') as output:
            while block := source.read(1024 * 1024):
                context.check()
                output.write(block)
        if sha256_file(pending) != entry['sha256'].lower():
            raise ValueError('附件哈希不一致，未生成候选')
        # 预览必须先转换为本库图片路径，不能短暂覆盖成包内路径。
        if target.name != 'preview.json':
            with imports.store.lock:
                context.check()
                pending.replace(target)
        asset_map[entry['path']] = relative
    origins = content.get('sources', []) if content['version'] == 2 else [{'path': e['path'], 'kind': 'pdf'} for e in assets if e['path'].lower().endswith('.pdf')]
    if not isinstance(origins, list):
        raise ValueError('来源清单必须是数组')
    document_map, used_folders = {}, set()
    for origin in origins:
        if not isinstance(origin, dict) or origin.get('path') not in asset_map:
            raise ValueError('来源原件必须引用附件清单')
        path, kind = origin['path'], origin.get('kind', 'pdf')
        original = imports.store.directory / asset_map[path]
        expected = {'.pdf': 'pdf', '.docx': 'docx', '.xlsx': 'sheet', '.csv': 'sheet', '.txt': 'text', '.md': 'text', '.markdown': 'text'}.get(original.suffix.lower())
        if kind != expected or path in document_map:
            raise ValueError('来源类型不正确或来源重复')
        pages = 0
        if kind == 'pdf':
            from .imports import PDF_LOCK, pdfium
            with PDF_LOCK, pdfium.PdfDocument(original) as pdf:
                pages = len(pdf)
        else:
            preview_path = origin.get('preview')
            if preview_path not in asset_map or Path(preview_path).name != 'preview.json' or Path(preview_path).parent != Path(path).parent or original.parent in used_folders:
                raise ValueError('每份非 PDF 原件须有独立目录及同目录 preview.json')
            used_folders.add(original.parent)
            preview_file = imports.store.directory / asset_map[preview_path]
            from .documents import validate_preview
            preview = validate_preview(json.loads(preview_file.with_name('preview.json.pending').read_text(encoding='utf-8')))
            if preview['kind'] != kind:
                raise ValueError('来源预览格式与原件不一致')
            for block in preview['blocks'] + [row for sheet in preview['sheets'] for row in sheet['rows']]:
                images = block.get('images', [])
                if not isinstance(images, list) or any(image not in asset_map or Path(image).suffix.lower() not in IMAGES for image in images):
                    raise ValueError('来源图片必须引用本包附件')
                block['images'] = [asset_map[image] for image in images]
            # 保存后的预览路径是本库路径；原始题库包快照仍完整保留。
            with imports.store.lock:
                context.check()
                atomic_json(preview_file, preview)
        doc_id = hashlib.sha256((context.id + path).encode()).hexdigest()
        with imports.store.transaction(context.generation) as db:
            db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)', (doc_id, origin.get('name') or original.name, asset_map[path], pages, sha256_file(original)))
        document_map[path] = doc_id
    for question in content.get('questions', []):
        references = question.get('attachments', [])
        if not isinstance(references, list) or any(value not in asset_map or Path(value).suffix.lower() not in IMAGES | {'.pdf'} for value in references):
            raise ValueError('题目附件必须引用本包 PDF 或图片')
        question['attachments'] = [asset_map[value] for value in references]
        source = question.get('source')
        if source and source.get('document_id'):
            if source['document_id'] not in document_map:
                raise ValueError('题目来源必须引用来源清单中的原件')
            source['document_id'] = document_map[source['document_id']]
    if document_map:
        context.update(document_id=next(iter(document_map.values())))
    return content
