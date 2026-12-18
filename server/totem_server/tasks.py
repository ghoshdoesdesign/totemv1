"""The tasks of v1, each with its undo where the service allows one, and phone and laptop jobs."""
import os

from . import connectors, db, hub, models
from .config import settings
from .protocol import JobSpec

KINDS = ('expense_receipt', 'add_calendar_event', 'save_contact', 'send_email', 'send_slack_message',
         'send_whatsapp_message', 'set_reminder', 'laptop_task', 'phone_task')
UNDOABLE = {'add_calendar_event', 'save_contact', 'send_slack_message', 'set_reminder'}
# kinds of step a job may never take (rules 11 and 12) and kinds that need a yes first
FORBIDDEN_STEPS = {'pay', 'buy', 'purchase', 'password', 'one_time_code', 'otp'}
SAID = {'expense_receipt': 'I sent the bill to Expensify.', 'add_calendar_event': 'I added it to your calendar.',
        'save_contact': 'I saved the contact.', 'send_email': 'I sent the email.',
        'send_slack_message': 'I posted it on Slack.', 'send_whatsapp_message': 'I sent the message.',
        'set_reminder': 'I set the reminder.'}


def summary(t):
    return SAID.get(t.kind, 'Done.')


def can_undo(t):
    return t.kind in UNDOABLE and t.status == 'done'


def need(p, *names):
    missing = [n for n in names if not p.get(n)]
    if missing: raise ValueError('missing ' + ', '.join(missing))


def run(s, user, t, request_text=''):
    p, con = t.params, connectors.get(s, user.id)
    if t.kind == 'expense_receipt':
        f = s.get(db.Frame, t.evidence_frame) if t.evidence_frame else None
        if not f or not f.path or not os.path.exists(f.path): raise ValueError('the photo of the bill is gone')
        note = p.get('change') or p.get('note') or ''
        return con.send_email(settings.expense_address, 'Receipt', note or 'Receipt attached.',
                              attachment=('receipt.jpg', open(f.path, 'rb').read()))
    if t.kind == 'add_calendar_event':
        need(p, 'title', 'start')
        return con.create_event(p['title'], p['start'], p.get('end'), p.get('location', ''))
    if t.kind == 'set_reminder':
        need(p, 'title', 'at')
        return con.create_event(p['title'], p['at'], reminder=True)
    if t.kind == 'save_contact':
        need(p, 'name')
        return con.create_contact({k: p[k] for k in ('name', 'email', 'phone', 'company') if p.get(k)})
    if t.kind == 'send_email':
        need(p, 'to', 'subject')
        return con.send_email(p['to'], p['subject'], p.get('body', ''))
    if t.kind == 'send_slack_message':
        need(p, 'channel', 'text')
        return con.slack_post(p['channel'], p['text'])
    if t.kind == 'send_whatsapp_message':
        # no approved way in from outside: it goes by the route the wearer's own phone or Mac allows
        need(p, 'to', 'text')
        target = 'phone' if hub.agent_online(user.id, 'phone') else 'laptop'
        return start_job(s, user, f"In WhatsApp, send this message to {p['to']}, exactly as written: {p['text']}",
                         target, request_text, apps=['WhatsApp'])
    if t.kind in ('laptop_task', 'phone_task'):
        target = 'laptop' if t.kind == 'laptop_task' else ('phone' if hub.agent_online(user.id, 'phone') else 'laptop')
        return start_job(s, user, p.get('request') or request_text, target, request_text)
    raise ValueError('unknown task ' + t.kind)


def undo(s, user, t):
    if not can_undo(t): return False
    con = connectors.get(s, user.id)
    if t.kind in ('add_calendar_event', 'set_reminder'): con.delete_event(t.result['id'])
    elif t.kind == 'save_contact': con.delete_contact(t.result['id'])
    elif t.kind == 'send_slack_message': con.slack_delete(t.result['channel'], t.result['ts'])
    return True


# ---------------------------------------------------------------- jobs
def start_job(s, user, request, target, request_text='', apps=None):
    allowed = list(user.allowed_apps or [])
    if apps: allowed = [a for a in apps if a in allowed]
    spec = models.plan_job(request, allowed, target, user.id) if not apps else \
        JobSpec(target=target, goal=request, allowed_apps=allowed, time_limit_s=settings.job_time_limit_s)
    job = db.Job(user_id=user.id, at=db.now(), target=target, goal=spec.goal, allowed_apps=spec.allowed_apps,
                 time_limit_s=spec.time_limit_s, confirm_before=spec.confirm_before, request=request_text)
    s.add(job); s.flush()
    from . import engine
    if not spec.allowed_apps:
        job.status, job.result = 'failed', 'No app on your list can do that.'
        engine.say(s, user, job.result, False)
    elif not hub.push_agent(user.id, target, {'type': 'job', **spec.model_dump(), 'job_id': job.id}):
        job.status, job.result = 'failed', 'target offline'
        engine.say(s, user, f'Your {target} is offline. Ask me again when it is on.', False)
    else:
        job.status = 'running'
    db.audit(s, user.id, f'job {job.status}: {job.goal[:200]}', ref=job.id, request=request_text)
    return {'job_id': job.id, 'status': 'done' if job.status == 'running' else 'failed'}


def job_step(s, user, step, screenshot_path=''):
    """One step reported by the app on /v1/agent. Returns a message for the app, or None."""
    from . import engine
    job = s.get(db.Job, step.job_id)
    if job is None or job.user_id != user.id: return {'type': 'stop', 'job_id': step.job_id}
    s.add(db.JobStep(job_id=job.id, user_id=user.id, at=db.now(), action=step.action, screenshot=screenshot_path, status=step.status))
    if job.status == 'stopped': return {'type': 'stop', 'job_id': job.id}
    if (db.now() - job.at).total_seconds() > job.time_limit_s:
        job.status, job.result = 'stopped', 'time limit'
        engine.say(s, user, 'I stopped the job: it ran out of time.', False)
        return {'type': 'stop', 'job_id': job.id}
    if step.status == 'needs_confirmation':
        job.status = 'waiting'
        q = db.Prompt(user_id=user.id, at=db.now(), kind='job_step', ref=job.id, question=f'{step.action} Go ahead?')
        s.add(q); s.flush()
        engine.say(s, user, q.question, False, prompt=q)
    elif step.status in ('done', 'failed', 'stopped'):
        job.status, job.result = step.status, step.result
        engine.say(s, user, step.result or ('Done.' if step.status == 'done' else "The job didn't finish."), False)
        db.audit(s, user.id, f'job {step.status}: {step.result[:200]}', ref=job.id)
    return None


def guard_action(job, action):
    """Apply the acting rules to an action the computer-use model proposes, before the app sees it.
    Returns (verdict, text): 'refuse' ends the job, 'confirm' needs a yes first, 'ok' goes ahead."""
    kind = str(action.get('kind', '')).lower()
    if kind in FORBIDDEN_STEPS:
        return 'refuse', 'That needs a payment, a password or a code. I stopped; please do that part yourself.'
    if action.get('app') and action['app'] not in (job.allowed_apps or []):
        return 'refuse', f"That needs {action['app']}, which is not on your list."
    if kind in set(job.confirm_before or []) | {'send', 'delete', 'share', 'settings'}:
        return 'confirm', action.get('action', kind)
    return 'ok', ''
