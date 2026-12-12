"""题库删除预览与事务清理。原始资料和附件由完整备份与共享引用保留。"""

import hashlib
import json
import logging
import re
from uuid import UUID

from .backup_validation import validate_database
from .courses import bank_reference



def _count(db, sql, bank_id):
    return db.execute(sql, (bank_id,)).fetchone()[0]


def _draft_present(value):
    draft = value.get('draft') or {}
    return bool(draft.get('text', '').strip() or draft.get('choices') or
                any(text.strip() for text in draft.get('parts', {}).values()))


def _state_token(db, bank_id, details, jobs):
    """对将被删除或改写的业务行计算稳定指纹，防止确认期间产生的新记录被连带删除。"""
    digest = hashlib.sha256()

    def add(kind, value):
        payload = json.dumps([kind, value], ensure_ascii=False, sort_keys=True,
                             separators=(',', ':')).encode('utf-8')
        digest.update(len(payload).to_bytes(8, 'big'))
        digest.update(payload)

    def rows(kind, sql):
        for row in db.execute(sql, (bank_id,)):
            value = dict(row)
            if 'data' in value:
                value['data'] = json.loads(value['data'])
            add(kind, value)

    rows('bank', 'SELECT id,title,created_at FROM banks WHERE id=?')
    rows('question', 'SELECT id,bank_id,data,position FROM questions WHERE bank_id=? ORDER BY id')
    rows('progress', 'SELECT p.question_id,p.data FROM progress p JOIN questions q '
         'ON q.id=p.question_id WHERE q.bank_id=? ORDER BY p.question_id')
    rows('attempt', 'SELECT a.id,a.question_id,a.submitted_at,a.data FROM attempts a '
         'JOIN questions q ON q.id=a.question_id WHERE q.bank_id=? ORDER BY a.id')
    rows('session', 'SELECT bank_id,data FROM sessions WHERE bank_id=?')
    rows('exam_round', 'SELECT id,bank_id,created_at,data FROM exam_rounds WHERE bank_id=? ORDER BY id')
    rows('exam_item', 'SELECT i.exam_id,i.question_id,i.position,i.data FROM exam_items i JOIN exam_rounds e ON e.id=i.exam_id WHERE e.bank_id=? ORDER BY i.exam_id,i.question_id')
    rows('review_round', 'SELECT id,bank_id,created_at,data FROM review_rounds '
         'WHERE bank_id=? ORDER BY id')
    rows('review_item', 'SELECT i.round_id,i.question_id,i.position,i.data FROM review_items i '
         'JOIN review_rounds r ON r.id=i.round_id WHERE r.bank_id=? ORDER BY i.round_id,i.question_id')
    rows('teacher_round', 'SELECT id,bank_id,created_at,data FROM teacher_rounds WHERE bank_id=? ORDER BY id')
    rows('teacher_item', 'SELECT i.id,i.round_id,i.question_id,i.position,i.data FROM teacher_items i JOIN teacher_rounds r ON r.id=i.round_id WHERE r.bank_id=? ORDER BY i.id')
    rows('teacher_attempt', 'SELECT a.id,a.item_id,a.submitted_at,a.data FROM teacher_attempts a JOIN teacher_items i ON i.id=a.item_id JOIN teacher_rounds r ON r.id=i.round_id WHERE r.bank_id=? ORDER BY a.id')

    impacted_candidates = details['candidate_ids'] | {
        candidate['id'] for candidate in details['candidates']
        if candidate['committed_id'] in details['question_ids'] or
        (isinstance(candidate['committed_id'], str) and
         candidate['committed_id'].startswith('merged:') and
         candidate['committed_id'][7:] in details['candidate_ids'])}
    related_jobs = details['job_ids'] | {
        candidate['job_id'] for candidate in details['candidates']
        if candidate['id'] in impacted_candidates}
    for candidate in sorted(details['candidates'], key=lambda item: item['id']):
        if candidate['id'] in impacted_candidates:
            add('candidate', {key: (json.loads(value) if key == 'data' else value)
                              for key, value in candidate.items()})
    for job_id in sorted(related_jobs):
        add('job', {'id': job_id, **jobs[job_id]})
    selected_row = db.execute('SELECT value FROM meta WHERE key=?', ('selected_bank',)).fetchone()
    add('selected_bank', json.loads(selected_row[0]) if selected_row else None)
    return digest.hexdigest()


def _snapshot(db, bank_id, running_ids):
    row = db.execute('SELECT title FROM banks WHERE id=?', (bank_id,)).fetchone()
    if not row:
        raise ValueError('题库不存在，请刷新后重试')

    question_ids = {item[0] for item in db.execute('SELECT id FROM questions WHERE bank_id=?', (bank_id,))}
    attempt_ids = {item[0] for item in db.execute(
        'SELECT a.id FROM attempts a JOIN questions q ON q.id=a.question_id WHERE q.bank_id=?', (bank_id,))}
    round_ids = {item[0] for item in db.execute('SELECT id FROM review_rounds WHERE bank_id=?', (bank_id,))}
    review_pairs = {(item[0], item[1]) for item in db.execute(
        'SELECT i.round_id,i.question_id FROM review_items i '
        'JOIN review_rounds r ON r.id=i.round_id WHERE r.bank_id=?', (bank_id,))}
    teacher_pairs = {(item[0], item[1]) for item in db.execute(
        'SELECT i.round_id,i.id FROM teacher_items i JOIN teacher_rounds r ON r.id=i.round_id WHERE r.bank_id=?', (bank_id,))}
    teacher_active = any(json.loads(row[0])['status'] == 'active' for row in db.execute(
        'SELECT data FROM teacher_rounds WHERE bank_id=?', (bank_id,)))

    jobs = {}
    for job in db.execute('SELECT id,kind,status,data,created_at FROM jobs'):
        jobs[job['id']] = {'kind': job['kind'], 'status': job['status'],
                           'data': json.loads(job['data']), 'created_at': job['created_at']}
    associated = {key for key, job in jobs.items()
                  if job['data'].get('bank_id') == bank_id or
                  (job['kind'] == 'evaluation' and job['data'].get('attempt_id') in attempt_ids)}
    # 页面整理任务只记录 parent_job；沿父任务逐层找到其所属题库。
    while True:
        children = {key for key, job in jobs.items() if job['data'].get('parent_job') in associated}
        expanded = associated | children
        if expanded == associated:
            break
        associated = expanded

    candidate_ids = set()
    cross_bank_candidates = set()
    candidates = []
    for candidate in db.execute('SELECT id,job_id,data,reviewed,committed_id FROM candidates'):
        value = json.loads(candidate['data'])
        question_bank = value.get('question', {}).get('bank_id')
        candidates.append(dict(candidate))
        if candidate['job_id'] in associated:
            if question_bank != bank_id:
                cross_bank_candidates.add(candidate['id'])
            candidate_ids.add(candidate['id'])
        elif question_bank == bank_id:
            candidate_ids.add(candidate['id'])

    active = {key for key in associated if jobs[key]['status'] in ('queued', 'running') or key in running_ids}
    # 候选题可能被人工改到了另一题库；它所在的任务仍在运行时也不能清理该候选。
    active.update(candidate['job_id'] for candidate in candidates
                  if candidate['id'] in candidate_ids and
                  (jobs[candidate['job_id']]['status'] in ('queued', 'running') or
                   candidate['job_id'] in running_ids))

    drafts = sum(_draft_present(json.loads(item[0])) for item in db.execute(
        'SELECT p.data FROM progress p JOIN questions q ON q.id=p.question_id WHERE q.bank_id=?', (bank_id,)))
    drafts += sum(_draft_present(json.loads(item[0])) for item in db.execute(
        'SELECT i.data FROM review_items i JOIN review_rounds r ON r.id=i.round_id WHERE r.bank_id=?', (bank_id,)))
    drafts += sum(bool(json.loads(item[0]).get('draft', '').strip()) for item in db.execute(
        'SELECT i.data FROM teacher_items i JOIN teacher_rounds r ON r.id=i.round_id WHERE r.bank_id=?', (bank_id,)))
    counts = {
        'teacher_rounds': _count(db, 'SELECT COUNT(*) FROM teacher_rounds WHERE bank_id=?', bank_id),
        'teacher_items': len(teacher_pairs),
        'teacher_attempts': _count(db, 'SELECT COUNT(*) FROM teacher_attempts a JOIN teacher_items i ON i.id=a.item_id JOIN teacher_rounds r ON r.id=i.round_id WHERE r.bank_id=?', bank_id),
        'exam_rounds': _count(db, 'SELECT COUNT(*) FROM exam_rounds WHERE bank_id=?', bank_id),
        'exam_items': _count(db, 'SELECT COUNT(*) FROM exam_items i JOIN exam_rounds e ON e.id=i.exam_id WHERE e.bank_id=?', bank_id),
        'questions': len(question_ids),
        'attempts': len(attempt_ids),
        'progress': _count(db, 'SELECT COUNT(*) FROM progress p JOIN questions q ON q.id=p.question_id WHERE q.bank_id=?', bank_id),
        'drafts': drafts,
        'sessions': _count(db, 'SELECT COUNT(*) FROM sessions WHERE bank_id=?', bank_id),
        'review_rounds': len(round_ids),
        'review_items': len(review_pairs),
        'import_candidates': len(candidate_ids),
        'import_jobs': sum(jobs[key]['kind'] == 'import' for key in associated),
        'evaluation_jobs': sum(jobs[key]['kind'] in ('evaluation', 'teacher_evaluation') for key in associated),
        'jobs': len(associated),
        'running_jobs': len(active),
    }
    reason = ('教师问答仍在进行，请先暂停并保存本轮回答' if teacher_active else
              '题库关联的导入或评阅任务仍在运行，请等待完成或手动取消' if active else
              '导入任务含其他题库的候选题，请先核对并处理该任务' if cross_bank_candidates else '')
    bound = bank_reference(db, bank_id, question_ids)
    if bound:
        reason = f'《{bound[0]}》的“{bound[1]}”仍在使用本题库或其中的题目，请先在课程编辑中解除绑定'
    result = {'bank_id': bank_id, 'title': row['title'], 'can_delete': not reason,
              'reason': reason, **counts}
    details = {'question_ids': question_ids, 'review_pairs': review_pairs, 'teacher_pairs': teacher_pairs,
               'candidate_ids': candidate_ids, 'job_ids': associated,
               'candidates': candidates}
    result['state_token'] = _state_token(db, bank_id, details, jobs)
    return result, details


def preview(store, jobs, bank_id):
    """只读预览；删除接口会重新核对，不能信任先前的计数。"""
    with jobs.lock:
        with store.transaction() as db:
            result, _ = _snapshot(db, bank_id, set(jobs.running))
            result['generation'] = store.meta(db, 'generation')
            return result


def _clear_journals(store, question_ids, review_pairs, teacher_pairs):
    journal = store.directory / 'journal'
    warnings = []
    paths = [(journal / (qid.replace(':', '_') + '.json'), qid, None)
             for qid in question_ids if re.fullmatch(r'[A-Za-z0-9:_-]{1,120}', qid)]
    paths.extend((journal / ('review-' + rid + '-' + qid.replace(':', '_') + '.json'), qid, rid)
                 for rid, qid in review_pairs
                 if re.fullmatch(r'[A-Za-z0-9:_-]{1,120}', qid) and _valid_round_id(rid))
    for path, question_id, round_id in paths:
        try:
            if not path.is_file():
                continue
            value = json.loads(path.read_text(encoding='utf-8'))
            if value.get('question_id') != question_id or value.get('round_id') != round_id:
                continue  # 文件名碰撞或其他题库的恢复日志，不能删除。
            path.unlink()
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            warnings.append(path.name)
            logging.warning('题库删除后恢复日志未能清理：%s', path)
    for round_id, item_id in teacher_pairs:
        if not _valid_round_id(round_id) or not _valid_round_id(item_id):
            continue
        for prefix in ('teacher-', 'native-teacher-'):
            path = journal / (prefix + round_id + '-' + item_id + '.json')
            try:
                if not path.is_file():
                    continue
                value = json.loads(path.read_text(encoding='utf-8'))
                if value.get('round_id') == round_id and value.get('item_id') == item_id and (value.get('kind') == 'teacher' or value.get('mode') == 'teacher'):
                    path.unlink()
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                warnings.append(path.name)
                logging.warning('教师草稿恢复日志未能清理：%s', path)
    return warnings


def _valid_round_id(value):
    try:
        return str(UUID(value)) == value
    except (ValueError, AttributeError):
        return False


def delete(store, jobs, backups, bank_id, generation, confirmation_title, expected_state_token, progress=None):
    """先完整备份，再在一次事务中删除目标题库；失败不触碰原记录。"""
    with jobs.lock:
        if jobs.suspended:
            raise ValueError('已有恢复、删除或退出操作正在执行')
        jobs.suspended = True
    try:
        with store.transaction(generation) as db:
            before, _ = _snapshot(db, bank_id, set(jobs.running))
            if not before['can_delete']:
                raise ValueError(before['reason'])
            if confirmation_title != before['title']:
                raise ValueError('题库名称不一致，未删除任何数据')
            if before['state_token'] != expected_state_token:
                raise ValueError('题库内容在预览后发生变化，请重新预览并确认')

        if progress:
            progress(phase='backup', message='正在准备完整备份')
        backup = backups.create('删除题库前：' + before['title'], progress=progress)
        if progress:
            progress(phase='committing', message='备份已完成，正在清理题库关联记录')

        with store.lock:
            with store.transaction(generation) as db:
                current, details = _snapshot(db, bank_id, set(jobs.running))
                if not current['can_delete'] or current['title'] != confirmation_title:
                    raise ValueError(current['reason'] or '题库内容已变化，请重新预览')
                if current['state_token'] != expected_state_token:
                    raise ValueError('题库内容在预览后发生变化，请重新预览并确认')
                question_ids = details['question_ids']
                review_pairs = details['review_pairs']
                teacher_pairs = details['teacher_pairs']
                candidate_ids = details['candidate_ids']
                job_ids = details['job_ids']

                for candidate in details['candidates']:
                    candidate_id, committed_id = candidate['id'], candidate['committed_id']
                    if candidate_id in candidate_ids:
                        db.execute('DELETE FROM candidates WHERE id=?', (candidate_id,))
                    elif committed_id in question_ids or (
                            isinstance(committed_id, str) and committed_id.startswith('merged:')
                            and committed_id[7:] in candidate_ids):
                        db.execute('UPDATE candidates SET committed_id=NULL WHERE id=?', (candidate_id,))
                for job_id in job_ids:
                    db.execute('DELETE FROM jobs WHERE id=?', (job_id,))

                exam_ids = [r[0] for r in db.execute('SELECT id FROM exam_rounds WHERE bank_id=?', (bank_id,))]
                db.execute('DELETE FROM exam_items WHERE exam_id IN (SELECT id FROM exam_rounds WHERE bank_id=?)', (bank_id,))
                db.execute('DELETE FROM exam_rounds WHERE bank_id=?', (bank_id,))
                db.execute('DELETE FROM meta WHERE key=?', ('exam_config:' + bank_id,))
                for exam_id in exam_ids:
                    db.execute('DELETE FROM meta WHERE key LIKE ?', ('exam_sync:' + exam_id + ':%',))
                db.execute('DELETE FROM review_items WHERE round_id IN (SELECT id FROM review_rounds WHERE bank_id=?)', (bank_id,))
                db.execute('DELETE FROM review_rounds WHERE bank_id=?', (bank_id,))
                db.execute('DELETE FROM teacher_attempts WHERE item_id IN (SELECT i.id FROM teacher_items i JOIN teacher_rounds r ON r.id=i.round_id WHERE r.bank_id=?)', (bank_id,))
                db.execute('DELETE FROM teacher_items WHERE round_id IN (SELECT id FROM teacher_rounds WHERE bank_id=?)', (bank_id,))
                db.execute('DELETE FROM teacher_rounds WHERE bank_id=?', (bank_id,))
                db.execute('DELETE FROM sessions WHERE bank_id=?', (bank_id,))
                db.execute('DELETE FROM attempts WHERE question_id IN (SELECT id FROM questions WHERE bank_id=?)', (bank_id,))
                db.execute('DELETE FROM progress WHERE question_id IN (SELECT id FROM questions WHERE bank_id=?)', (bank_id,))
                db.execute('DELETE FROM questions WHERE bank_id=?', (bank_id,))
                db.execute('DELETE FROM banks WHERE id=?', (bank_id,))
                selected = store.meta(db, 'selected_bank')
                if selected == bank_id or selected is None:
                    fallback = db.execute('SELECT id FROM banks ORDER BY created_at LIMIT 1').fetchone()
                    selected = fallback['id'] if fallback else ''
                    if selected:
                        store.set_meta(db, 'selected_bank', selected)
                    else:
                        db.execute("DELETE FROM meta WHERE key='selected_bank'")
                if db.execute('PRAGMA foreign_key_check').fetchone():
                    raise ValueError('删除后数据库关联校验失败，已撤销本次删除')
                validate_database(db, store.directory)

            # 数据库提交后才清理精确匹配的旧草稿日志；失败仅报告，不回滚已确认的删除。
            warnings = _clear_journals(store, question_ids, review_pairs, teacher_pairs)
            return {'deleted_bank_id': bank_id, 'title': current['title'],
                    'selected_bank': selected, 'generation': generation, 'backup': backup,
                    'journal_warning': ('部分草稿恢复日志未能清理，文件已保留供人工核对：' +
                                        '、'.join(warnings[:5])) if warnings else '',
                    **{key: current[key] for key in (
                        'questions', 'attempts', 'progress', 'drafts', 'sessions',
                        'review_rounds', 'review_items', 'teacher_rounds', 'teacher_items', 'teacher_attempts', 'import_candidates',
                        'import_jobs', 'evaluation_jobs', 'jobs')}}
    finally:
        with jobs.lock:
            jobs.suspended = False
