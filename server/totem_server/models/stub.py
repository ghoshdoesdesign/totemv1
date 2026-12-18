"""A provider with no model behind it: fixed rules, so the server, the simulator and the tests run
with no keys and give the same answer every time. It is not a stand-in for quality.

Test photos carry their own description after the marker TOTEM-NOTE: (a JPEG comment).
Test sound frames are UTF-8 text, "W: ..." for the wearer and "O: ..." for anyone else."""
import io
import math
import re
import struct
import wave

from ..config import settings
from ..protocol import DecisionOut, JobSpec, TaskSpec

MARK = b'TOTEM-NOTE:'


def describe_frame(jpeg, usage):
    i = jpeg.find(MARK)
    if i < 0: return 'A plain scene with nothing that stands out.'
    end = jpeg.find(b'\x00', i)
    return jpeg[i + len(MARK): end if end > 0 else i + 600].decode('utf-8', 'replace').strip()


def _has(text, *words):
    t = text.lower()
    return any(w in t for w in words)


def decide(mode, ctx, usage):
    if mode == 'reply':
        t = ctx.get('reply_text', '').lower().strip(' .!')
        if re.search(r'\b(yes|yeah|yep|sure|do it|go ahead|please do)\b', t):
            m = re.search(r'\bbut\b(.*)', t)
            if m: return DecisionOut(reply='change', reason=m.group(1).strip(), confidence=0.9)
            return DecisionOut(reply='yes', confidence=0.95)
        if re.search(r"\b(no|nope|don't|do not|not now|stop)\b", t): return DecisionOut(reply='no', confidence=0.95)
        return DecisionOut(reply='unclear', confidence=0.3)
    habits = ctx.get('habits', [])

    def habit(kind):
        return next((h['id'] for h in habits if h['task_kind'] == kind), None)

    def offer(kind, speech, params, reason, conf=0.9):
        h = habit(kind)
        promoted = any(x['id'] == h and x['promoted'] for x in habits)
        return DecisionOut(outcome='do' if promoted else 'ask', speech=speech,
                           task=TaskSpec(kind=kind, params=params, evidence_frame=ctx.get('frame_id')),
                           habit_id=h, reason=reason, confidence=conf)

    if mode == 'frame':
        note = ctx.get('note', '')
        if _has(note, 'bill', 'receipt') and _has(note, 'paid', 'paying', 'card', 'total'):
            return offer('expense_receipt', 'Should I expense this bill?', {}, 'A bill is being paid.')
        if _has(note, 'business card', 'name badge'):
            m = re.search(r'card (?:of|for) ([A-Z][\w.]+(?: [A-Z][\w.]+)*)', note)
            return offer('save_contact', 'Should I save this contact?', {'name': m.group(1) if m else ''}, 'A business card.')
        if _has(note, 'poster', 'invitation', 'whiteboard') and re.search(r'\d{4}-\d{2}-\d{2}', note):
            d = re.search(r'\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2})?', note).group(0)
            return offer('add_calendar_event', 'Should I add this to your calendar?', {'title': 'Event', 'start': d}, 'A date on a poster.')
        return DecisionOut(outcome='none', reason='Nothing to act on.', confidence=0.9)
    if mode == 'speech':
        said = ctx.get('wearer_said', '')
        m = re.search(r"i'?ll send (?:you|him|her|them) (.+?)(?: tomorrow| later| tonight|[.!]|$)", said, re.I)
        if m:
            return offer('send_email', f'Should I send {m.group(1).strip()} now?', {'subject': m.group(1).strip(), 'body': ''},
                         'The wearer promised to send something.', 0.8)
        return DecisionOut(outcome='none', confidence=0.9)
    # request
    q = ctx.get('request_text', '')
    if _has(q, 'next meeting'):
        ev = ctx.get('calendar', [])
        return DecisionOut(outcome='tell', confidence=0.95,
                           speech=f"Your next meeting is {ev[0]['title']} at {ev[0]['start'][11:16]}." if ev else 'I see no meetings coming up.')
    if _has(q, 'laptop', 'export', 'on my mac', 'open the'):
        return DecisionOut(outcome='do', speech='On it.', task=TaskSpec(kind='laptop_task', params={'request': q}), confidence=0.9)
    if _has(q, 'what is this', "what's this", 'what am i looking at'):
        return DecisionOut(outcome='tell', speech=ctx.get('note') or "I don't know.", confidence=0.8)
    if _has(q, 'slack'):
        m = re.search(r'(?:tell|message) (\S+) (?:on slack )?(?:that )?(.+)', q, re.I)
        return DecisionOut(outcome='ask', speech='Should I post that on Slack?', confidence=0.85,
                           task=TaskSpec(kind='send_slack_message', params={'channel': m.group(1) if m else '', 'text': m.group(2) if m else q}))
    return DecisionOut(outcome='tell', speech="I don't know.", confidence=0.5)


def transcribe_live(frames, usage):
    out = []
    for f in frames:
        t = f.decode('utf-8', 'replace').strip()
        if not t: continue
        who, _, text = t.partition(':')
        out.append(('wearer' if who.strip().upper() == 'W' else 'other', text.strip() if _ else t))
    usage['audio_seconds'] = 0.02 * len(frames)
    return out


def speak(text, usage):
    """A soft tone as long as the words would take, capped at the speech limit."""
    secs = min(settings.speech_max_s, max(0.4, len(text.split()) * 0.35))
    n = int(16000 * secs)
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b''.join(struct.pack('<h', int(2000 * math.sin(2 * math.pi * 440 * i / 16000))) for i in range(n)))
    return buf.getvalue()


def plan_job(request, allowed_apps, target, usage):
    return JobSpec(target=target, goal=request.strip(), allowed_apps=list(allowed_apps), time_limit_s=settings.job_time_limit_s)


def computer_step(job, screenshot, history, usage):
    return {'action': 'none', 'kind': 'done', 'done': True, 'result': 'Done.'}
