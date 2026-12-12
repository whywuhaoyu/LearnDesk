"""教师轮次的独立持久化、恢复日志和选题快照。"""
import json
import random
import re

from . import teacher_models as m
from .store import atomic_json, dumps, now, uid


def create_tables(db):
    statements = '''
        CREATE TABLE IF NOT EXISTS teacher_rounds(id TEXT PRIMARY KEY,bank_id TEXT NOT NULL REFERENCES banks(id),created_at TEXT NOT NULL,data TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ix_teacher_bank ON teacher_rounds(bank_id,created_at);
        CREATE TABLE IF NOT EXISTS teacher_items(id TEXT PRIMARY KEY,round_id TEXT NOT NULL REFERENCES teacher_rounds(id),question_id TEXT NOT NULL REFERENCES questions(id),position INTEGER NOT NULL,data TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ix_teacher_round ON teacher_items(round_id,position);
        CREATE TABLE IF NOT EXISTS teacher_attempts(id TEXT PRIMARY KEY,item_id TEXT NOT NULL REFERENCES teacher_items(id),submitted_at TEXT NOT NULL,data TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ix_teacher_attempt ON teacher_attempts(item_id,submitted_at);
    '''
    for statement in statements.split(';'):
        if statement.strip():
            db.execute(statement)


def pause_recovered(db):
    for key, raw in db.execute('SELECT id,data FROM teacher_rounds').fetchall():
        value = json.loads(raw)
        if value['status'] == 'active':
            value.update(status='paused', phase='paused', message='问答已暂停，点击继续后再开始朗读或收音')
            put_round(db, value)


def get_round(db, round_id):
    row = db.execute('SELECT data FROM teacher_rounds WHERE id=?', (round_id,)).fetchone()
    if not row:
        raise ValueError('背诵教师轮次不存在')
    return json.loads(row[0])


def put_round(db, value):
    value['updated_at'] = now()
    db.execute('UPDATE teacher_rounds SET data=? WHERE id=?', (dumps(value), value['id']))


def get_item(db, item_id):
    row = db.execute('SELECT data FROM teacher_items WHERE id=?', (item_id,)).fetchone()
    if not row:
        raise ValueError('背诵教师作答单元不存在')
    return json.loads(row[0])


def put_item(db, value):
    data = dict(value)
    data.pop('attempts', None)
    db.execute('UPDATE teacher_items SET data=? WHERE id=?', (dumps(data), value['id']))


def attempts(db, item_id):
    return [json.loads(row[0]) for row in db.execute(
        "SELECT data FROM teacher_attempts WHERE item_id=? ORDER BY json_extract(data,'$.revision'),id", (item_id,))]


def put_attempt(db, value):
    db.execute('INSERT INTO teacher_attempts VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data',
               (value['id'], value['item_id'], value['submitted_at'], dumps(value)))


def active_exam(db):
    return any(json.loads(row[0])['status'] == 'active' for row in db.execute('SELECT data FROM exam_rounds'))


def _criteria(reference):
    return [{'index': index, 'text': line.strip()} for index, line in enumerate(reference.splitlines())
            if line.strip() and not line.strip().startswith('【')] or (
                [{'index': 0, 'text': reference.strip()}] if reference.strip() else [])


def _questions(db, config):
    if not db.execute('SELECT 1 FROM banks WHERE id=?', (config.bank_id,)).fetchone():
        raise ValueError('题库不存在')
    rows = [json.loads(row[0]) for row in db.execute('SELECT data FROM questions WHERE bank_id=? ORDER BY position,id', (config.bank_id,))]
    return [q for q in rows if not q.get('archived') and (not config.chapters or q['chapter'] in config.chapters)
            and (config.question_type == 'all' or q['question_type'] == config.question_type)]


def _short_exclusion(question):
    if not question.get('reference', '').strip():
        return '缺少参考答案，无法自动核对'
    if re.search(r'如图|见图|根据图|图示|图表|下表|如下表|计算(?!机)|求出|求解|绘制', question['title']):
        return '可能依赖计算或图表，本轮不参与自动核对'
    return ''


def preview(store, config):
    confirmed = {(p.question_id, p.part_id) for p in config.confirmed_parts}
    with store.transaction(config.generation) as db:
        rows = _questions(db, config)
    result, count = [], 0
    for q in rows:
        item = dict(question_id=q['id'], title=q['title'], chapter=q['chapter'], question_type=q['question_type'],
                    eligible=False, reason='', parts=[])
        if q['question_type'] == 'short_answer':
            item['reason'] = _short_exclusion(q)
            item['eligible'] = not item['reason']
            count += int(item['eligible'])
        elif q['question_type'] == 'case_analysis':
            for part in q.get('parts', []):
                has_reference = bool(part.get('reference', '').strip())
                selected = (q['id'], part['id']) in confirmed
                item['parts'].append(dict(part_id=part['id'], title=part['title'],
                                          eligible=has_reference and selected,
                                          requires_confirmation=has_reference,
                                          reason=('缺少参考答案，无法自动核对' if not has_reference else
                                                  '' if selected else '请确认属于文字分析，不依赖计算或图表判定')))
                count += int(has_reference and selected)
            item['eligible'] = any(p['eligible'] for p in item['parts'])
            item['reason'] = '' if item['eligible'] else '尚未确认可考核的文字分析小问'
        else:
            item['reason'] = '本模式仅考核简答题和文字分析类案例小问'
        result.append(item)
    return dict(questions=result, eligible_units=count)


def create_round(store, config):
    with store.lock:
        return _create_round_locked(store, config)


def _create_round_locked(store, config):
    selection = preview(store, config)
    eligible = {q['question_id']: q for q in selection['questions'] if q['eligible']}
    if not eligible:
        raise ValueError('没有可考题目，请调整范围并确认案例小问')
    with store.transaction(config.generation) as db:
        if active_exam(db):
            raise ValueError('当前有进行中的考试，请先完成考试')
        rows = [q for q in _questions(db, config) if q['id'] in eligible]
        if config.order == 'random':
            random.SystemRandom().shuffle(rows)
        round_id, stamp, items = uid(), now(), []
        for q in rows:
            parts = [p for p in q.get('parts', []) if any(s['part_id'] == p['id'] and s['eligible'] for s in eligible[q['id']]['parts'])] if q['question_type'] == 'case_analysis' else [None]
            for part in parts:
                reference = part['reference'] if part else q['reference']
                unit = m.TeacherItem(id=uid(), round_id=round_id, question_id=q['id'],
                                     part_id=part['id'] if part else '', question_snapshot=q,
                                     prompt=part['title'] if part else q['title'],
                                     material=q.get('material', '') if part else '', reference=reference,
                                     criteria=_criteria(reference), confirmed_text_analysis=bool(part)).model_dump()
                unit.pop('attempts')
                items.append(unit)
        value = m.TeacherRound(id=round_id, bank_id=config.bank_id, created_at=stamp, updated_at=stamp,
                               config=config, queue=[i['id'] for i in items], voice=config.voice,
                               speed=config.speed, message='轮次已准备，点击开始背诵').model_dump()
        db.execute('INSERT INTO teacher_rounds VALUES(?,?,?,?)', (round_id, config.bank_id, stamp, dumps(value)))
        for position, unit in enumerate(items):
            db.execute('INSERT INTO teacher_items VALUES(?,?,?,?,?)',
                       (unit['id'], round_id, unit['question_id'], position, dumps(unit)))
    return detail(store, round_id)


def summary(items):
    result = m.TeacherSummary(total_questions=len({i['question_id'] for i in items})).model_dump()
    for item in items:
        if item['status'] == 'passed':
            effective = [a for a in item['attempts'] if a['answer_epoch'] == item['answer_epoch']]
            result['first_pass' if len(effective) == 1 else 'supplemented_pass'] += 1
        else:
            result[item['status']] += 1
    for qid in {i['question_id'] for i in items}:
        result['passed_questions'] += int(all(i['status'] == 'passed' for i in items if i['question_id'] == qid))
    return result


def detail(store, round_id):
    with store.transaction() as db:
        value = get_round(db, round_id)
        units = [get_item(db, key) for key in value['queue']]
        for item in units:
            item['attempts'] = attempts(db, item['id'])
        return dict(generation=store.meta(db, 'generation'), round=value, items=units,
                    current_item_id=value['queue'][value['index']] if value['index'] < len(value['queue']) else None,
                    summary=summary(units))


def list_rounds(store, bank_id=''):
    with store.transaction() as db:
        rows = db.execute('SELECT data FROM teacher_rounds' + (' WHERE bank_id=?' if bank_id else '') + ' ORDER BY created_at DESC',
                          (bank_id,) if bank_id else ())
        values = [json.loads(row[0]) for row in rows]
        return dict(rounds=values, active_id=next((r['id'] for r in values if r['status'] == 'active'), None))


def current(db, round_id, item_id=None):
    value = get_round(db, round_id)
    if value['status'] in ('finished', 'completed') or value['index'] >= len(value['queue']):
        raise ValueError('本轮已经结束，请新建轮次')
    key = value['queue'][value['index']]
    if item_id and key != item_id:
        raise ValueError('当前问题已改变，未将内容写入其他题目')
    return value, get_item(db, key)


def save_draft(store, round_id, request, *, internal=False, journal=True, answer_epoch=None):
    with store.lock:
        with store.transaction(request.generation) as db:
            value, item = current(db, round_id, request.item_id)
            if not internal and value['status'] != 'paused':
                raise ValueError('请先暂停教师问答，再修改转写文字')
            if item['answer_epoch'] != request.answer_epoch or (answer_epoch is not None and item['answer_epoch'] != answer_epoch):
                raise ValueError('本题已经重新作答，旧转写未覆盖新答案')
            if request.revision <= item['revision']:
                if request.revision == item['revision'] and request.text != item['draft']:
                    raise ValueError('转写已更新，请保留当前文字并重新载入')
                return item
            if journal:
                atomic_json(store.directory / 'journal' / ('teacher-' + round_id + '-' + item['id'] + '.json'),
                            dict(kind='teacher', round_id=round_id, **request.model_dump()))
            item.update(draft=request.text, revision=request.revision)
            put_item(db, item)
            return item


def recover_journal(store, raw):
    request = m.TeacherDraft.model_validate({k: raw[k] for k in ('generation', 'item_id', 'answer_epoch', 'revision', 'text')})
    if request.generation != store.generation():
        return
    with store.transaction() as db:
        row = db.execute('SELECT 1 FROM teacher_items WHERE id=? AND round_id=?', (request.item_id, raw['round_id'])).fetchone()
        if not row:
            return
        value = get_round(db, raw['round_id'])
        item = get_item(db, request.item_id)
        if value['status'] in ('finished', 'completed') or item['status'] in ('passed', 'skipped') or item['answer_epoch'] != raw['answer_epoch'] or request.revision <= item['revision']:
            return
    save_draft(store, raw['round_id'], request, internal=True, journal=False, answer_epoch=raw['answer_epoch'])


def advance(db, value, item, status):
    """判定与位置由调用方在同一事务内提交，重复回调无法再推进。"""
    if value['queue'][value['index']] != item['id'] or item['status'] in ('passed', 'skipped'):
        raise ValueError('本题已处理，忽略重复结果')
    item.update(status=status, revision=item['revision'] + 1)
    if status == 'passed':
        item['passed_at'] = now()
    put_item(db, item)
    value['index'] += 1
    if value['index'] >= len(value['queue']):
        value.update(status='completed', phase='completed', finished_at=now(), message='本轮背诵已完成')
    put_round(db, value)


def validate_records(db, banks, questions, validate_question, require):
    """恢复前逐条核对教师快照、队列、修订、引用和错误纠正链。"""
    rounds, units, records = {}, {}, {}
    for key, bank, created_at, raw in db.execute('SELECT id,bank_id,created_at,data FROM teacher_rounds'):
        value = m.TeacherRound.model_validate_json(raw, strict=True)
        require(value.id == key and value.bank_id == bank and bank in banks and value.created_at == created_at and value.config.bank_id == bank, '教师轮次身份无效')
        require(bool(value.queue) and len(value.queue) == len(set(value.queue)) and value.index <= len(value.queue), '教师队列或位置无效')
        require((value.index == len(value.queue)) == (value.status == 'completed'), '教师完成状态与位置不一致')
        rounds[key] = value
    require(sum(r.status == 'active' for r in rounds.values()) <= 1, '存在多个进行中的教师轮次')
    for key, rid, qid, position, raw in db.execute('SELECT id,round_id,question_id,position,data FROM teacher_items'):
        item = m.TeacherItem.model_validate_json(raw, strict=True)
        require(rid in rounds and item.id == key and item.round_id == rid and item.question_id == qid and qid in questions, '教师问题关联不存在')
        value = rounds[rid]
        require(0 <= position < len(value.queue) and value.queue[position] == key, '教师问题顺序无效')
        snapshot = validate_question(item.question_snapshot.model_dump(), complete=False)
        require(snapshot.id == qid and snapshot.bank_id == value.bank_id and snapshot.version <= questions[qid].version, '教师问题快照无效')
        if item.part_id:
            part = next((p for p in snapshot.parts if p.id == item.part_id), None)
            require(snapshot.question_type == 'case_analysis' and part is not None and item.confirmed_text_analysis, '教师案例小问缺少文字分析确认')
            require(any(p.question_id == qid and p.part_id == item.part_id for p in value.config.confirmed_parts), '教师案例确认快照缺失')
            require(item.prompt == part.title and item.reference == part.reference and item.material == snapshot.material, '教师案例材料或小问快照不一致')
        else:
            require(snapshot.question_type == 'short_answer' and item.prompt == snapshot.title and item.reference == snapshot.reference, '教师简答快照无效')
        require([p.model_dump() for p in item.criteria] == _criteria(item.reference), '教师固定核对清单被改变')
        require(not item.attempts, '教师问题不能内嵌独立作答记录')
        if position < value.index:
            require(item.status in ('passed', 'skipped'), '教师已推进题目缺少处理结果')
        units[key] = item
    require(set(units) == {key for value in rounds.values() for key in value.queue}, '教师轮次缺少作答单元')
    for key, item_id, submitted_at, raw in db.execute('SELECT id,item_id,submitted_at,data FROM teacher_attempts'):
        record = m.TeacherAttempt.model_validate_json(raw, strict=True)
        require(item_id in units and record.id == key and record.item_id == item_id and record.submitted_at == submitted_at, '教师回答身份不一致')
        require(record.answer_epoch <= units[item_id].answer_epoch and record.revision <= units[item_id].revision, '教师回答修订越界')
        records[key] = record
    for record in records.values():
        for field, reverse in (('replaces_attempt_id', 'replaced_by'), ('replaced_by', 'replaces_attempt_id')):
            other_id = getattr(record, field)
            if other_id:
                other = records.get(other_id)
                require(other is not None and other.id != record.id and other.item_id == record.item_id and other.answer_epoch == record.answer_epoch and getattr(other, reverse) == record.id, '教师转写修正引用无效')
                require((other.revision < record.revision) if field == 'replaces_attempt_id' else (other.revision > record.revision), '教师转写替换链次序无效')
        if record.evaluation:
            evaluation = record.evaluation
            require(not evaluation.passed or (evaluation.valid and not evaluation.uncertain and not evaluation.errors and all(p.status == 'covered' for p in evaluation.points)), '教师通过判定无效')
            require(not evaluation.valid or {p.index for p in evaluation.points} == {p.index for p in units[record.item_id].criteria}, '教师核对清单不完整')
            require(len(evaluation.points) == len({p.index for p in evaluation.points}), '教师核对清单含重复编号')
            require(not evaluation.valid or all(p.evidence for p in evaluation.points if p.status in ('covered', 'partial', 'incorrect')), '教师有效评判缺少原文证据')
            for point in evaluation.points:
                for quote in point.evidence:
                    source = records.get(quote.attempt_id)
                    if source and source.replaced_by:
                        replacement = records.get(source.replaced_by)
                        require(replacement is not None and replacement.revision > record.revision, '教师评判引用了当时已被替换的回答')
            evidence = [e for p in evaluation.points for e in p.evidence] + evaluation.errors + evaluation.corrections
            for quote in evidence:
                other = records.get(quote.attempt_id)
                require(other is not None and other.item_id == record.item_id and other.answer_epoch == record.answer_epoch and other.revision <= record.revision and quote.quote.strip() and re.sub(r'\s+', '', quote.quote) in re.sub(r'\s+', '', other.text), '教师评判引用缺少回答原文')
            for correction in evaluation.corrections:
                earlier = records.get(correction.previous_attempt_id)
                require(earlier is not None and earlier.item_id == record.item_id and earlier.answer_epoch == record.answer_epoch and earlier.revision < records[correction.attempt_id].revision and bool(correction.previous_quote.strip()) and re.sub(r'\s+', '', correction.previous_quote) in re.sub(r'\s+', '', earlier.text), '教师纠正缺少先前回答原文')
                require(any(old.item_id == record.item_id and old.answer_epoch == record.answer_epoch and old.revision < record.revision and old.evaluation and any(error.id == correction.error_id and error.attempt_id == correction.previous_attempt_id and re.sub(r'\s+', '', error.quote) in re.sub(r'\s+', '', correction.previous_quote) for error in old.evaluation.errors) for old in records.values()), '教师纠正引用的旧错误不存在')
    for item in units.values():
        if item.status == 'passed':
            require(any(a.item_id == item.id and a.answer_epoch == item.answer_epoch and a.evaluation and a.evaluation.passed for a in records.values()), '教师通过记录缺少有效评判')
