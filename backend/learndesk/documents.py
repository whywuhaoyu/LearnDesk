"""非 PDF 原件的规范化预览。保留块序、表格和可提取图片，不猜测答案。"""
import csv
import io
import json
from pathlib import Path
import re
from .models import Question, Source
from .store import atomic_json

FORMATS = {'.pdf', '.json', '.zip', '.docx', '.xlsx', '.csv', '.txt', '.md', '.markdown'}
TEXT_TYPES = {'.txt', '.md', '.markdown'}


def sheet_images(context, store, file, sheets):
    """只读表格不加载绘图对象，单独按 ZIP 中的行锚点保留图片。"""
    import posixpath
    import zipfile
    from xml.etree import ElementTree as ET
    rel_ns = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
    def relationships(archive, part):
        path = posixpath.join(posixpath.dirname(part), '_rels', posixpath.basename(part) + '.rels')
        if path not in archive.namelist():
            return {}
        return {r.get('Id'): posixpath.normpath(posixpath.join(posixpath.dirname(part), r.get('Target', ''))).lstrip('/')
                for r in ET.fromstring(archive.read(path)) if r.get('TargetMode') != 'External'}
    with zipfile.ZipFile(file) as archive:
        workbook = ET.fromstring(archive.read('xl/workbook.xml'))
        paths = relationships(archive, 'xl/workbook.xml')
        metadata = {item.get('name'): item for item in workbook.find('{*}sheets')}
        for sheet in sheets:
            meta = metadata.get(sheet['name'])
            if meta is None:
                continue
            path = paths.get(meta.get(rel_ns + 'id'))
            if not path or path not in archive.namelist():
                continue
            for drawing in ET.fromstring(archive.read(path)).findall('{*}drawing'):
                drawing_path = relationships(archive, path).get(drawing.get(rel_ns + 'id'))
                if not drawing_path or drawing_path not in archive.namelist():
                    continue
                media = relationships(archive, drawing_path)
                for index, anchor in enumerate(ET.fromstring(archive.read(drawing_path))):
                    context.check()
                    row = anchor.find('{*}from/{*}row')
                    position = int(row.text) + 1 if row is not None and (row.text or '').isdigit() else 0
                    known_row = 1 <= position <= len(sheet['rows'])
                    target_row = sheet['rows'][position-1] if known_row else (sheet['rows'][0] if sheet['rows'] else None)
                    if target_row is None:
                        continue
                    for blip in anchor.findall('.//{*}blip'):
                        source = media.get(blip.get(rel_ns + 'embed'), '')
                        suffix = Path(source).suffix.lower()
                        if not known_row or suffix not in ('.png', '.jpg', '.jpeg', '.gif', '.webp') or source not in archive.namelist():
                            target_row['warning'] += '；含无法可靠定位或预览的图片，请对照 Excel 原件'
                            continue
                        destination = file.parent / f'sheet-{sheets.index(sheet)}-{index}-{len(target_row.get("images", []))}{suffix}'
                        pending = destination.with_name(destination.name + '.pending')
                        pending.write_bytes(archive.read(source))
                        with store.lock:
                            context.check()
                            pending.replace(destination)
                        target_row.setdefault('images', []).append(destination.relative_to(store.directory).as_posix())
                    if anchor.find('.//{*}graphicFrame') is not None:
                        target_row['warning'] += '；含图表，请对照 Excel 原件人工核对'


def read_text(file):
    raw = file.read_bytes()
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        try:
            return raw.decode('gb18030')
        except UnicodeDecodeError as error:
            raise ValueError('无法识别文本编码，请另存为 UTF-8 后重试') from error


def preview_path(store, document_id):
    # 文档 ID 必须来自数据库，不能作为任意路径使用。
    with store.transaction() as db:
        row = db.execute('SELECT path FROM documents WHERE id=?', (document_id,)).fetchone()
        if not row:
            raise ValueError('原始文档不存在')
    file = (store.directory / row[0]).resolve()
    if not file.is_relative_to(store.directory / 'assets'):
        raise ValueError('原件路径无效')
    return file.parent / 'preview.json'


def load_preview(store, document_id):
    file = preview_path(store, document_id)
    if not file.is_file():
        raise ValueError('原文预览尚未生成，请继续解析任务')
    return validate_preview(json.loads(file.read_text(encoding='utf-8')))


def validate_preview(value):
    """导入、查看与恢复使用同一结构要求，避免可入库却打不开的来源。"""
    def require(condition):
        if not condition:
            raise ValueError('原文预览结构不完整，请检查名称、块序或工作表行数据')
    require(isinstance(value, dict))
    require(value.get('kind') in ('text', 'docx', 'sheet') and isinstance(value.get('name'), str) and bool(value['name']))
    require(isinstance(value.get('blocks'), list) and isinstance(value.get('sheets'), list))
    for index, block in enumerate(value['blocks'], 1):
        require(isinstance(block, dict) and set(block) == {'index','kind','text','rows','images','warning'})
        require(isinstance(block, dict) and type(block.get('index')) is int and block['index'] == index)
        require(block.get('kind') in ('line', 'paragraph', 'table') and isinstance(block.get('text'), str))
        require(isinstance(block.get('rows'), list) and all(isinstance(row, list) and all(isinstance(cell, str) for cell in row) for row in block['rows']))
        require(isinstance(block.get('images'), list) and all(isinstance(image, str) for image in block['images']))
        require(isinstance(block.get('warning'), str))
    sheet_names = set()
    for sheet in value['sheets']:
        require(isinstance(sheet, dict) and isinstance(sheet.get('name'), str) and bool(sheet['name']) and sheet['name'] not in sheet_names)
        sheet_names.add(sheet['name'])
        require(isinstance(sheet.get('rows'), list))
        for index, row in enumerate(sheet['rows'], 1):
            require(isinstance(row, dict) and type(row.get('index')) is int and row['index'] == index)
            require(isinstance(row.get('values'), list) and all(isinstance(cell, str) for cell in row['values']))
            require(isinstance(row.get('warning'), str))
            require(isinstance(row.get('images', []), list) and all(isinstance(image, str) for image in row.get('images', [])))
    require(not value['blocks'] if value['kind'] == 'sheet' else not value['sheets'])
    return value


def normalize(context, store, file):
    """完成后一次写入预览；中途暂停不留下看似完整的预览。"""
    suffix = file.suffix.lower()
    result = {'kind': 'text', 'name': file.name, 'blocks': [], 'sheets': []}
    blocks = result['blocks']
    if suffix == '.docx':
        from docx import Document
        from docx.table import Table
        document = Document(file)
        result['kind'] = 'docx'
        for index, item in enumerate(document.iter_inner_content(), 1):
            context.check()
            images = []
            for element in item._element.iter():
                if element.tag.endswith('}blip'):
                    rid = element.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
                    part = document.part.related_parts.get(rid)
                    if part:
                        ext = Path(str(part.partname)).suffix.lower()
                        if ext in ('.png', '.jpg', '.jpeg', '.gif', '.webp'):
                            target = file.parent / f'image-{index}-{len(images)}{ext}'
                            pending = target.with_name(target.name + '.pending')
                            pending.write_bytes(part.blob)
                            with store.lock:
                                context.check()
                                pending.replace(target)
                            images.append(target.relative_to(store.directory).as_posix())
            rows = [[cell.text for cell in row.cells] for row in item.rows] if isinstance(item, Table) else []
            text = '\n'.join(' | '.join(row) for row in rows) if rows else getattr(item, 'text', '')
            complex_content = any(element.tag.rsplit('}', 1)[-1] in ('oMath', 'oMathPara', 'object', 'altChunk') for element in item._element.iter())
            warning = '含公式或嵌入对象，请对照原件人工核对' if complex_content else ''
            blocks.append({'index': index, 'kind': 'table' if rows else 'paragraph', 'text': text, 'rows': rows, 'images': images, 'warning': warning})
            if index % 50 == 0:
                context.update(message=f'正在读取 Word：第 {index} 块', completed_pages=index)
    elif suffix in ('.xlsx', '.csv'):
        result['kind'] = 'sheet'
        if suffix == '.csv':
            text = read_text(file)
            try:
                dialect = csv.Sniffer().sniff(text[:8192], delimiters=',;\t')
            except csv.Error:
                dialect = csv.excel
            rows = []
            for index, values in enumerate(csv.reader(io.StringIO(text), dialect), 1):
                context.check()
                rows.append({'index': index, 'values': values, 'warning': ''})
            result['sheets'].append({'name': 'CSV', 'rows': rows})
        else:
            from openpyxl import load_workbook
            values_book = load_workbook(file, read_only=True, data_only=True)
            formulas_book = None
            try:
                formulas_book = load_workbook(file, read_only=True, data_only=False)
                for sheet in values_book:
                    rows = []
                    for index, (values, originals) in enumerate(zip(sheet.iter_rows(values_only=True), formulas_book[sheet.title].iter_rows(values_only=True)), 1):
                        context.check()
                        warning = ''
                        cells = []
                        for value, formula in zip(values, originals):
                            if value is None and isinstance(formula, str) and formula.startswith('='):
                                cells.append(formula)
                                warning = '公式没有缓存计算结果，请在表格软件中计算并保存，或人工校对'
                            else:
                                cells.append('' if value is None else str(value))
                        rows.append({'index': index, 'values': cells, 'warning': warning})
                        if index % 200 == 0:
                            context.update(message=f'正在读取 {sheet.title}：第 {index} 行', completed_pages=index)
                    result['sheets'].append({'name': sheet.title, 'rows': rows})
            finally:
                values_book.close()
                if formulas_book:
                    formulas_book.close()
            sheet_images(context, store, file, result['sheets'])
    elif suffix in TEXT_TYPES:
        blocks.extend({'index': i, 'kind': 'line', 'text': text, 'rows': [], 'images': [], 'warning': ''}
                      for i, text in enumerate(read_text(file).splitlines(), 1))
    else:
        raise ValueError('这个格式不支持文字预览')
    context.check()
    with store.lock:
        context.check()
        atomic_json(file.parent / 'preview.json', validate_preview(result))
    return result


def text_candidates(preview, bank_id, document_id):
    """仅按明确题号分块。答案只接受显式答案标记，分项不会被当作答案。"""
    from .imports import CHAPTER, QUESTION_START, parse_question
    pending, start, number, chapter = [], 1, '', '未分章'
    section = chapter
    def make(items, first, no, name):
        raw = '\n'.join(item['text'] for item in items).strip()
        if not raw and not any(item.get('images') for item in items):
            return None
        prefix = 'block' if preview['kind'] == 'docx' else 'line'
        source = Source(document_id=document_id, kind=preview['kind'], **{prefix + '_start': first, prefix + '_end': items[-1]['index']})
        # 超长原文完整保存在预览中；候选明确标注，不截断后假装完整。
        warnings = ['请对照原文核对题目边界和答案']
        if len(raw) > 50000:
            warnings.append('本段超过候选长度，请在原文中分段整理')
        try:
            question = parse_question(raw[:50000] or '含图片的内容，请补充题干', bank_id, name, no, source, infer_numbered_answer=False)
        except ValueError:
            question = Question(bank_id=bank_id, chapter=name[:200], number=no, title=raw[:50000] or '含图片的内容，请补充题干', source=source)
            warnings.append('题目结构或答案编号无法确认，原文已保留，请人工整理')
        question.attachments = list(dict.fromkeys(path for item in items for path in item.get('images', [])))
        warnings.extend(item['warning'] for item in items if item.get('warning'))
        if not question.reference and not question.correct:
            warnings.append('未找到明确答案，需人工补充')
        if any(item['kind'] == 'table' for item in items):
            warnings.append('包含表格，请核对表格与题干、答案的关系')
        return question, '；'.join(dict.fromkeys(warnings))
    for block in preview['blocks']:
        heading = CHAPTER.match(block['text'])
        if heading:
            if pending:
                value = make(pending, start, number, section)
                if value:
                    yield value
                pending = []
            chapter = heading.group(1).strip()
            if block['text'].strip() == chapter and not block.get('images'):
                continue
        match = QUESTION_START.match(block['text'])
        if match and pending:
            value = make(pending, start, number, section)
            if value:
                yield value
            pending = []
        if not pending:
            start, section = block['index'], chapter
            number = (match.group(1) or match.group(2)) if match else ''
        pending.append(block)
    if pending:
        value = make(pending, start, number, section)
        if value:
            yield value


def sheet_candidates(preview, mappings, bank_id, document_id):
    sheets = {sheet['name']: sheet['rows'] for sheet in preview['sheets']}
    for mapping in mappings:
        if mapping['sheet'] not in sheets:
            raise ValueError('映射的工作表不存在')
        for row in sheets[mapping['sheet']]:
            if row['index'] <= mapping['header_row'] or (not any(row['values']) and not row.get('images')):
                continue
            def cell(key):
                index = mapping.get(key)
                return row['values'][index].strip() if isinstance(index, int) and index < len(row['values']) else ''
            title = cell('title')
            warning = row.get('warning', '')
            if not title:
                title = '待补充题干 · ' + ' | '.join(row['values'])[:1000]
                warning += '；题干列为空，已保留本行，需核对字段映射'
            source = Source(document_id=document_id, kind='sheet', sheet=mapping['sheet'], row_start=row['index'], row_end=row['index'])
            options = []
            for i, column in enumerate(mapping.get('options', [])):
                if column < len(row['values']) and row['values'][column].strip():
                    options.append({'id': chr(65+i), 'text': row['values'][column]})
            if len(title) > 50000:
                warning += '；本行过长，请对照原文分段整理'
            type_map = {'简答': 'short_answer', '单选': 'single_choice', '多选': 'multiple_choice', '判断': 'true_false', '论文': 'essay', '案例': 'case_analysis'}
            kind = cell('question_type')
            answer = cell('reference')
            letters = re.fullmatch(r'\s*([A-H](?:[\s、,，]*[A-H])*)\s*[。.]?\s*', answer)
            correct = list(dict.fromkeys(re.findall('[A-H]', letters.group(1)))) if letters and options else []
            resolved = ('multiple_choice' if len(correct)>1 else 'single_choice') if options else 'short_answer'
            if kind:
                chosen = type_map.get(kind, kind)
                if chosen in ('short_answer', 'single_choice', 'multiple_choice', 'true_false', 'essay', 'case_analysis'):
                    resolved = chosen
                else:
                    warning += '；题型无法识别，请人工选择'
            if resolved == 'true_false':
                values = {'正确':'true','对':'true','true':'true','√':'true','错误':'false','错':'false','false':'false','×':'false'}
                correct = [values[answer]] if answer in values else []
            if resolved in ('short_answer','essay','case_analysis'):
                correct = []
            raw_question = {'bank_id':bank_id,'chapter':(cell('chapter') or '未分章')[:200],'number':cell('number'),'title':title[:50000],
                            'source':source,'question_type':resolved,'options':options,'correct':correct,'reference':answer,'explanation':cell('explanation'),'attachments':row.get('images', [])}
            try:
                question = Question.model_validate(raw_question)
            except ValueError:
                # 保留原答案文字，撤下互相矛盾的结构化答案，候选仍可打开和恢复。
                warning += '；题型与答案或选项不一致，请重新选择标准答案'
                raw_question['correct'] = []
                question = Question.model_validate(raw_question)
            yield question, (warning.strip('；') + '；请核对字段映射与原始行内容').strip('；')


def source_preview(store, document_id, start=1, limit=40, sheet=''):
    preview = load_preview(store, document_id)
    if preview['kind'] == 'sheet':
        selected = next((item for item in preview['sheets'] if item['name'] == sheet), None)
        if selected is None:
            selected = preview['sheets'][0] if preview['sheets'] and not sheet else None
        if selected is None:
            raise ValueError('工作表不存在')
        sheet = selected['name']
        rows = selected['rows']
        blocks = [{'index': row['index'], 'kind': 'row', 'text': ' | '.join(row['values']), 'rows': [row['values']], 'images':row.get('images', []),'warning': row['warning']} for row in rows[start-1:start-1+limit]]
        total = len(rows)
    else:
        total = len(preview['blocks'])
        blocks = preview['blocks'][start-1:start-1+limit]
    return {'name': preview['name'], 'kind': preview['kind'], 'sheet': sheet, 'total': total, 'start': start, 'blocks': blocks}
