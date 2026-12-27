"""只基于本机实际记录解释作答和安排回忆。自评与客观题分开，写作任务不读取本模块。"""
from datetime import date, datetime, timedelta
import json

from .daily_archive import BEIJING


def empty():
    return dict(note='', offset=0, read=False, unfolded=False, guess=None, quizzes={},
                favorite=False, percent=0, anchor=None, reflection='', clips=[], updatedAt='')


def decode(raw):
    state = json.loads(raw)
    if state['read']:
        state.setdefault('percent', 100)
    for clip in state.get('clips', []):
        clip.setdefault('thought', '')
        clip.setdefault('section', '')
    return {**empty(), **state}


def quiz_for(state, version):
    return state['quizzes'].setdefault(version, {
        'cursor': 1, 'drafts': ['', '', ''], 'events': []
    })


def _day(stamp):
    return datetime.fromisoformat(stamp).astimezone(BEIJING).date().isoformat()


def _after(day, interval):
    return (date.fromisoformat(day) + timedelta(days=interval)).isoformat()


def assess(quiz):
    """同时保留第一次实答和末次实答。提示、跳过、草稿本身没有对错。"""
    judgments, evidence = [], []
    for number, draft in enumerate(quiz['drafts'], 1):
        events = [e for e in quiz['events'] if e['number'] == number]
        attempts = [e for e in events if e['action'] == 'submit']
        last = events[-1] if events else {}
        first = ''
        if attempts:
            initial = attempts[0]
            if initial.get('previous'):
                first = 'previous'
            elif initial is not events[0] or initial['hints'] or initial['revealed']:
                first = 'assisted'
            else:
                first = 'correct' if initial['correct'] else 'wrong'
        evidence.append(dict(first=first, attempts=len(attempts), hints=last.get('hints', 0),
                             revealed=last.get('revealed', False),
                             correct=attempts[-1]['correct'] if attempts else None))
        if last.get('at'):
            evidence[-1]['lastAt'] = last['at']
        if last.get('action') == 'pass':
            evidence[-1]['skipped'] = True
        if last.get('correct'):
            verdict = ('解析后答对' if last['revealed'] else '提示后答对' if last['hints']
                       else '恢复后答对' if last.get('previous') else '独立答对'
                       if first == 'correct' else '重试答对')
        elif draft:
            verdict = '草稿'
        else:
            verdict = {'hint': '已看提示', 'pass': '暂时不会', 'reveal': '已看解析',
                       'submit': '解析后仍错' if last.get('revealed') else '再想想'}.get(last.get('action'), '未作答')
        judgments.append(verdict)
    return dict(judgments=judgments, evidence=evidence)


def _help_after(quiz, day):
    """同日以用户自评为准。只看此后真实发生的答错、提示、跳过或查看解析。"""
    return min((stamp for e in quiz['events'] if not e['correct'] and (stamp := _day(e['at'])) > day), default='')


def review_plan(state, quiz):
    """日期只是建议。首次按真实阅读/作答安排，之后以用户当天最后一次自评为准。"""
    reviews = quiz.get('reviews', [])
    if reviews:
        last = reviews[-1]
        plan = dict(last=last['last'], result=last['result'], due=last['due'], count=len(reviews))
        help_day = _help_after(quiz, plan['last'])
        if help_day:
            plan['due'] = min(plan['due'], _after(help_day, 1))
        return plan
    events = quiz['events']
    latest = _day(events[-1]['at']) if events else ''
    # 旧记录没有阅读时间时，不用文章发布日期冒充学习日期。
    if state['read'] and state.get('readAt'):
        latest = max(latest, _day(state['readAt']))
    due = ''
    if latest:
        struggling = any(not e['correct'] or e.get('previous') for e in events)
        if struggling or state.get('reflection') in ('unsure', 'deeper'):
            delay = 1
        elif len(events) == 3:
            delay = 7
        else:
            delay = 3
        due = _after(latest, delay)
    return dict(due=due, last='', result='', count=0)


def record_review(quiz, result, stamp):
    today = _day(stamp)
    reviews = quiz.setdefault('reviews', [])
    if reviews and reviews[-1]['last'] == today:
        reviews.pop()
    delay = {'again': 1, 'effort': 3, 'easy': 7}[result]
    if result == 'easy' and reviews and reviews[-1]['result'] == 'easy' and not _help_after(quiz, reviews[-1]['last']):
        previous = reviews[-1]
        interval = date.fromisoformat(previous['due']) - date.fromisoformat(previous['last'])
        delay = min(60, interval.days * 2)
    reviews.append(dict(last=today, result=result, due=_after(today, delay)))
