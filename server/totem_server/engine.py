"""The decision loop: what happens to each photo, to sound, to a reply, and to a request.
Section "Server software" of the requirements, step by step."""
import datetime as dt
import json
import os
import re

from . import connectors, db, hub, models, tasks
from .config import JOB_TASKS, SENSITIVE_TASKS, settings
from .protocol import Config, DecisionOut, Ota, Response, Say

REQUEST_ONLY = JOB_TASKS | {'send_whatsapp_message'}       # never offered unprompted
SAME_SCENE = 0.8          # (proposed) share of words two notes have in common to count as the same scene
UNDO_WORDS = re.compile(r'\b(undo( that)?|stop doing that)\b', re.I)
STOP_WORDS = re.compile(r'^\W*stop\W*$', re.I)


# ---------------------------------------------------------------- what goes back to the device
def device_config(user, recheck=None):
    return Config(interval_s=settings.interval_s, capture=not user.muted, frame_size=settings.frame_size, recheck_s=recheck)


def ota_for(device):
    v = settings.latest_firmware
    if not v or not device or device.fw_version == v: return None
    p = os.path.join(settings.firmware_dir, v + '.bin')
    if not os.path.exists(p): return None
    import hashlib
    return Ota(version=v, url=f'{settings.public_url}/v1/firmware/{v}', sha256=hashlib.sha256(open(p, 'rb').read()).hexdigest())


def say(s, user, text, unprompted, prompt=None):
    """Make the audio and queue it. It goes out on the listen socket if one is open, else with the
    next /v1/frame response."""
    sp = db.Speech(user_id=user.id, at=db.now(), text=text, wav=models.speak(text, user.id), unprompted=unprompted,
                   expects_reply=prompt is not None, prompt_id=prompt.id if prompt else '')
    s.add(sp); s.flush()
    return sp


def say_shape(sp):
    return Say(speech_id=sp.id, expects_reply=sp.expects_reply, prompt_id=sp.prompt_id or None,
               reply_window_s=settings.reply_window_s if sp.expects_reply else None)


def next_say(s, user):
    sp = s.query(db.Speech).filter_by(user_id=user.id, delivered=False).order_by(db.Speech.at).first()
    if sp is None: return None
    sp.delivered = True
    return say_shape(sp)


def response(s, user, device=None, recheck=None):
    return Response(say=next_say(s, user), config=device_config(user, recheck), ota=ota_for(device))


def flush_to_socket(s, user):
    """Push anything queued to an open listen socket."""
    while hub.has_listener(user.id):
        r = response(s, user)
        if r.say is None: break
        hub.push_listen(user.id, r.model_dump())


# ---------------------------------------------------------------- context
def _words(t):
    return set(re.findall(r'[a-z0-9]{3,}', t.lower()))


def same_scene(a, b):
    wa, wb = _words(a), _words(b)
    return bool(wa) and len(wa & wb) / max(1, len(wa | wb)) >= SAME_SCENE


def gather(s, user, note='', frame_id=None, extra=None):
    since = db.now() - dt.timedelta(minutes=settings.context_minutes)
    notes = s.query(db.Note).filter(db.Note.user_id == user.id, db.Note.at >= since).order_by(db.Note.at).all()
    talk = s.query(db.Utterance).filter(db.Utterance.user_id == user.id, db.Utterance.at >= since).order_by(db.Utterance.at).all()
    terms = sorted({w for w in re.findall(r'\b[A-Z][a-zA-Z]{2,}\b', note)})[:8]      # names and proper nouns in the note
    con = connectors.get(s, user.id)

    def safe(f, *a):
        try: return f(*a)
        except Exception as e: return [{'unavailable': str(e)[:80]}]

    msgs = s.query(db.Message).filter(db.Message.user_id == user.id, db.Message.at >= since).all()
    ctx = {
        'now': db.now().isoformat(timespec='minutes') + 'Z',
        'note': note, 'frame_id': frame_id,
        'recent_notes': [{'at': n.at.isoformat(timespec='minutes'), 'text': n.text} for n in notes[-20:]],
        'transcript': [{'at': u.at.isoformat(timespec='seconds'), 'who': u.speaker, 'text': u.text} for u in talk[-60:]],
        'calendar': safe(con.calendar_events, settings.calendar_hours),
        'email': safe(con.recent_email, terms), 'slack': safe(con.recent_slack, terms),
        'whatsapp': [{'from': m.sender, 'text': m.text} for m in msgs if m.source == 'whatsapp'
                     and any(t.lower() in (m.sender + ' ' + m.text).lower() for t in terms)],
        'habits': [{'id': h.id, 'trigger': h.trigger, 'task_kind': h.task_kind, 'promoted': h.promoted}
                   for h in s.query(db.Habit).filter_by(user_id=user.id, enabled=True)],
        'open_prompt': next(({'id': p.id, 'question': p.question} for p in
                             s.query(db.Prompt).filter_by(user_id=user.id, state='open').order_by(db.Prompt.at.desc())), None),
    }
    ctx.update(extra or {})
    return ctx


def in_meeting(ctx):
    t = ctx['now'][:16]
    return any(isinstance(e, dict) and e.get('start', '')[:16] <= t <= e.get('end', '')[:16] for e in ctx.get('calendar', []))


# ---------------------------------------------------------------- guards
def offer_key(d):
    if not d.task: return 'tell:' + d.speech[:80].lower()
    return d.task.kind + ':' + json.dumps(d.task.params, sort_keys=True)[:90]


def guard(s, user, d, source, ctx):
    """Returns (final outcome, name of the guard that changed it or '')."""
    if d.outcome == 'none': return 'none', ''
    kind = d.task.kind if d.task else ''
    if d.outcome in ('ask', 'do') and kind not in tasks.KINDS: return 'none', 'unknown task'
    habit = s.get(db.Habit, d.habit_id) if d.habit_id else None
    if habit and (habit.user_id != user.id or not habit.enabled): return 'none', 'habit switched off'
    promoted = bool(habit and habit.promoted and habit.task_kind == kind and kind not in JOB_TASKS)
    if source == 'request':
        if d.outcome == 'do' and not (promoted or kind in JOB_TASKS): return 'ask', 'ask first'
        return d.outcome, ''
    # unprompted from here on
    if kind in REQUEST_ONLY: return 'none', 'only on a request'
    if d.outcome == 'do' and not promoted: return 'none', 'do without a promoted habit'
    if d.confidence < settings.confidence_floor: return 'none', 'confidence floor'
    key, today = offer_key(d), db.now().date().isoformat()
    if s.query(db.OfferBlock).filter_by(user_id=user.id, offer_key=key, day=today).first(): return 'none', 'declined today'
    day0 = dt.datetime.combine(db.now().date(), dt.time())
    if s.query(db.Prompt).filter(db.Prompt.user_id == user.id, db.Prompt.offer_key == key, db.Prompt.at >= day0).first():
        return 'none', 'already offered'
    if settings.quiet_in_meetings and in_meeting(ctx) and not d.urgent: return 'none', 'in a meeting'
    hour = db.now() - dt.timedelta(hours=1)
    if s.query(db.Speech).filter(db.Speech.user_id == user.id, db.Speech.unprompted, db.Speech.at >= hour).count() \
            >= settings.max_unprompted_per_hour:
        return 'none', 'hourly limit'
    return d.outcome, ''


# ---------------------------------------------------------------- acting on a decision
def apply(s, user, d, source, ctx, request_text='', hold=False):
    final, why = guard(s, user, d, source, ctx)
    rec = db.Decision(user_id=user.id, at=db.now(), source=source, outcome=d.outcome, final=final, guard=why,
                      speech=d.speech, task_kind=d.task.kind if d.task else '', task_params=d.task.params if d.task else {},
                      evidence_frame=(d.task.evidence_frame or '') if d.task else '', habit_id=d.habit_id or '',
                      reason=d.reason, confidence=d.confidence, urgent=d.urgent)
    s.add(rec); s.flush()
    unprompted = source != 'request'
    if final == 'tell' and d.speech:
        say(s, user, d.speech, unprompted)
    elif final == 'ask':
        p = db.Prompt(user_id=user.id, at=db.now(), kind='offer', decision_id=rec.id, question=d.speech,
                      offer_key=offer_key(d), state='held' if hold else 'open')
        s.add(p); s.flush()
        if rec.evidence_frame:
            f = s.get(db.Frame, rec.evidence_frame)
            if f: f.needed_by_task = True
        if not hold: say(s, user, d.speech, unprompted, prompt=p)
    elif final == 'do':
        t = run_task(s, user, rec, request_text=request_text, reply='' if source == 'request' else 'promoted')
        if t.kind not in JOB_TASKS:      # a job speaks its own result when it ends
            say(s, user, tasks.summary(t) if t.status == 'done' else f"I couldn't do that: {t.result.get('error', 'it failed')}.", unprompted)
    return rec


def run_task(s, user, decision, request_text='', reply='', extra_params=None):
    params = dict(decision.task_params or {}); params.update(extra_params or {})
    t = db.Task(user_id=user.id, at=db.now(), kind=decision.task_kind, params=params, decision_id=decision.id,
                habit_id=decision.habit_id, evidence_frame=decision.evidence_frame)
    s.add(t); s.flush()
    try:
        t.result = tasks.run(s, user, t, request_text)
        t.status = 'done' if t.kind not in JOB_TASKS else t.result.get('status', 'done')
    except Exception as e:
        t.status, t.result = 'failed', {'error': str(e)[:200]}
    db.audit(s, user.id, f'{t.kind} {t.status}: {json.dumps(params)[:300]}', ref=t.id, habit_id=t.habit_id,
             request=request_text, reply=reply)
    release_photo(s, decision.evidence_frame)
    return t


def release_photo(s, frame_id):
    """A photo is deleted once nothing needs it (or kept for the debug window if that switch is on)."""
    f = s.get(db.Frame, frame_id) if frame_id else None
    if not f: return
    f.needed_by_task = False
    if settings.keep_photos_debug or not f.path: return
    try: os.remove(f.path)
    except FileNotFoundError: pass
    f.path = None


# ---------------------------------------------------------------- photos
def handle_frame(s, user, device, meta, jpeg):
    """Steps 1 to 8 of "What happens to each photo". Speech is queued; the caller sends it."""
    captured = db.now() - dt.timedelta(milliseconds=max(0, meta.age_ms))
    os.makedirs(settings.image_dir, exist_ok=True)
    f = db.Frame(user_id=user.id, device_id=device.id, seq=meta.seq, captured_at=captured, trigger=meta.trigger)
    s.add(f); s.flush()
    f.path = os.path.join(settings.image_dir, f.id + '.jpg')
    with open(f.path, 'wb') as fh: fh.write(jpeg)
    s.commit()
    note = models.describe_frame(jpeg, user.id)
    last = s.query(db.Note).filter_by(user_id=user.id).order_by(db.Note.at.desc()).first()
    if meta.trigger == 'timer' and last and same_scene(last.text, note):
        release_photo(s, f.id); s.commit()
        return None
    s.add(db.Note(user_id=user.id, frame_id=f.id, at=captured, text=note))
    rec = None
    if meta.trigger == 'timer':       # a tap, hold or wake photo belongs to a request and is answered there
        ctx = gather(s, user, note, f.id)
        rec = apply(s, user, models.decide('frame', ctx, user.id), 'frame', ctx)
    if not f.needed_by_task: release_photo(s, f.id)
    s.commit()
    return rec


# ---------------------------------------------------------------- sound
def handle_sound(s, user, frames, kind='ambient', prompt_id=None):
    """Transcribe, store the text, and act on it. The sound itself is never written anywhere:
    `frames` is the only copy and the caller drops it when this returns."""
    segs = models.transcribe_live(frames, user.id)
    for who, text in segs:
        s.add(db.Utterance(user_id=user.id, at=db.now(), speaker=who, kind=kind, text=text))
    s.flush()
    mine = ' '.join(t for who, t in segs if who == 'wearer').strip()
    if kind == 'reply' and mine: handle_reply(s, user, prompt_id, mine)
    elif kind == 'request' and mine: handle_request(s, user, mine)
    elif kind == 'ambient' and mine:
        ctx = gather(s, user, extra={'wearer_said': mine})
        apply(s, user, models.decide('speech', ctx, user.id), 'speech', ctx, hold=True)   # waits for a pause
    s.commit()
    return segs


def release_held(s, user):
    """An offer that came from speech is spoken only after offer_pause_s of quiet."""
    held = s.query(db.Prompt).filter_by(user_id=user.id, state='held').order_by(db.Prompt.at).all()
    if not held: return 0
    last = s.query(db.Utterance).filter_by(user_id=user.id).order_by(db.Utterance.at.desc()).first()
    if last and (db.now() - last.at).total_seconds() < settings.offer_pause_s: return 0
    for p in held:
        p.state = 'open'; p.at = db.now()
        say(s, user, p.question, True, prompt=p)
    s.commit()
    return len(held)


def handle_request(s, user, text):
    if STOP_WORDS.search(text): return stop_jobs(s, user)
    if UNDO_WORDS.search(text): return undo_last(s, user)
    since = db.now() - dt.timedelta(seconds=30)
    n = s.query(db.Note).filter(db.Note.user_id == user.id, db.Note.at >= since).order_by(db.Note.at.desc()).first()
    ctx = gather(s, user, n.text if n else '', n.frame_id if n else None, extra={'request_text': text})
    m = re.search(r'\balways do (this|that)\b', text, re.I)
    if m: return learn_habit(s, user)
    return apply(s, user, models.decide('request', ctx, user.id), 'request', ctx, request_text=text)


def handle_reply(s, user, prompt_id, text):
    p = s.get(db.Prompt, prompt_id) if prompt_id else None
    if p is None or p.user_id != user.id or p.state != 'open':
        p = s.query(db.Prompt).filter_by(user_id=user.id, state='open').order_by(db.Prompt.at.desc()).first()
    if p is None: return handle_request(s, user, text)
    d = models.decide('reply', {'reply_text': text, 'open_prompt': {'id': p.id, 'question': p.question}}, user.id)
    r = d.reply or 'unclear'
    if r == 'unclear':
        if p.repeats == 0:
            p.repeats = 1
            say(s, user, p.question, False, prompt=p)       # one repeat, then the offer is dropped
        else:
            close_prompt(s, p, 'dropped')
        return
    p.state = r
    if p.kind == 'promote':
        h = s.get(db.Habit, p.ref)
        if h and r in ('yes', 'change'): h.promoted = True; say(s, user, 'Okay.', False)
        db.audit(s, user.id, 'habit promoted' if r != 'no' else 'promotion declined', ref=p.ref, habit_id=p.ref, reply=r)
        return
    if p.kind == 'job_step':
        ok = r in ('yes', 'change')
        job = s.get(db.Job, p.ref)
        if job:
            job.status = 'running' if ok else 'stopped'
            hub.push_agent(user.id, job.target, {'type': 'confirm', 'job_id': job.id, 'ok': ok})
            db.audit(s, user.id, f'job step: {p.question}', ref=job.id, reply=r)
        return
    rec = s.get(db.Decision, p.decision_id)
    habit = s.get(db.Habit, rec.habit_id) if rec and rec.habit_id else None
    if r == 'no':
        s.add(db.OfferBlock(user_id=user.id, offer_key=p.offer_key, day=db.now().date().isoformat()))
        if habit: habit.no_total += 1; habit.yes_streak = 0
        db.audit(s, user.id, f'offer declined: {p.question}', ref=p.id, habit_id=rec.habit_id if rec else '', reply='no')
        if rec: release_photo(s, rec.evidence_frame)
        return
    extra = dict(d.task.params) if (r == 'change' and d.task) else ({'change': d.reason} if r == 'change' else {})
    t = run_task(s, user, rec, reply=r, extra_params=extra)
    if t.status == 'failed':
        return say(s, user, f"I couldn't do that: {t.result.get('error', 'it failed')}.", False)
    if t.kind not in JOB_TASKS: say(s, user, 'Done.', False)
    if habit:
        habit.yes_total += 1; habit.yes_streak += 1
        need = settings.yes_to_promote_sensitive if habit.task_kind in SENSITIVE_TASKS else settings.yes_to_promote
        if not habit.promoted and not habit.asked_to_promote and habit.yes_streak >= need and habit.task_kind not in JOB_TASKS:
            habit.asked_to_promote = True
            q = db.Prompt(user_id=user.id, at=db.now(), kind='promote', ref=habit.id, question='Should I just do this from now on?')
            s.add(q); s.flush()
            say(s, user, q.question, False, prompt=q)


def close_prompt(s, p, state):
    p.state = state
    rec = s.get(db.Decision, p.decision_id) if p.decision_id else None
    if rec: release_photo(s, rec.evidence_frame)


def expire_prompts(s, user):
    """An unanswered question is dropped after the reply window (twice, to allow for the one repeat)."""
    limit = db.now() - dt.timedelta(seconds=settings.reply_window_s * 2 + settings.speech_max_s * 2 + 30)
    n = 0
    for p in s.query(db.Prompt).filter(db.Prompt.user_id == user.id, db.Prompt.state == 'open', db.Prompt.at < limit):
        if p.kind == 'job_step': continue
        close_prompt(s, p, 'dropped'); n += 1
    return n


# ---------------------------------------------------------------- undo, habits, jobs
def undo_task(s, user, t, spoken=True):
    if t.status != 'done': return False
    if not tasks.undo(s, user, t):
        if spoken: say(s, user, "That one can't be undone.", False)
        return False
    t.status = 'undone'
    h = s.get(db.Habit, t.habit_id) if t.habit_id else None
    if h: h.promoted = False; h.asked_to_promote = False; h.yes_streak = 0; h.undo_total += 1   # back to asking first
    db.audit(s, user.id, f'{t.kind} undone', ref=t.id, habit_id=t.habit_id, reply='undo')
    if spoken: say(s, user, 'Undone.', False)
    return True


def undo_last(s, user):
    t = s.query(db.Task).filter_by(user_id=user.id, status='done').order_by(db.Task.at.desc()).first()
    if t is None: return say(s, user, 'There is nothing to undo.', False)
    if not tasks.can_undo(t):        # "stop doing that" still returns the habit to asking first
        h = s.get(db.Habit, t.habit_id) if t.habit_id else None
        if h: h.promoted = False; h.asked_to_promote = False; h.yes_streak = 0; h.undo_total += 1
        return say(s, user, "That one can't be undone. I'll ask first from now on." if h else "That one can't be undone.", False)
    return undo_task(s, user, t)


def learn_habit(s, user):
    t = s.query(db.Task).filter_by(user_id=user.id, status='done').order_by(db.Task.at.desc()).first()
    if t is None or t.kind in JOB_TASKS: return say(s, user, "I don't know what to repeat.", False)
    rec = s.get(db.Decision, t.decision_id)
    h = s.get(db.Habit, t.habit_id) if t.habit_id else None
    if h is None:
        h = db.Habit(user_id=user.id, trigger=(rec.reason if rec else t.kind), task_kind=t.kind, source='said')
        s.add(h); s.flush(); t.habit_id = h.id
    need = settings.yes_to_promote_sensitive if h.task_kind in SENSITIVE_TASKS else settings.yes_to_promote
    if h.yes_total >= need: h.promoted = True; return say(s, user, "Okay. I'll do that from now on and tell you after.", False)
    return say(s, user, f"Noted. I'll keep asking until you've said yes {need} times.", False)


def stop_jobs(s, user):
    n = 0
    for j in s.query(db.Job).filter(db.Job.user_id == user.id, db.Job.status.in_(('queued', 'running', 'waiting'))):
        j.status = 'stopped'; n += 1
        hub.push_agent(user.id, j.target, {'type': 'stop', 'job_id': j.id})
        db.audit(s, user.id, 'job stopped by the wearer', ref=j.id, reply='stop')
    say(s, user, 'Stopped.' if n else 'Nothing is running.', False)
