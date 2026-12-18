"""The log page (one signed-in web page) and the Google and Slack sign-ins."""
import datetime as dt
import hashlib
import hmac
import os
import secrets
import time
import urllib.parse

from fastapi import APIRouter, Cookie, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from . import connectors, db, engine, tasks
from .config import settings

router = APIRouter()
templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), 'templates'))
COOKIE = 'totem_session'


def _sign(value):
    if not settings.session_secret: raise HTTPException(503, 'TOTEM_SESSION_SECRET is not set')
    return value + '.' + hmac.new(settings.session_secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def _check(signed):
    if not signed or '.' not in signed: return None
    value, _, mac = signed.rpartition('.')
    if not hmac.compare_digest(_sign(value), signed): return None
    uid, _, exp = value.partition('|')
    return uid if float(exp or 0) > time.time() else None


def wearer(cookie):
    uid = _check(cookie)
    if not uid: raise HTTPException(303, headers={'Location': '/login'})
    return uid


def _first_user():
    return settings.device_tokens[0].split(':')[2] if settings.device_tokens else None


@router.get('/login', response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse(request, 'login.html', {})


@router.post('/login')
def login(password: str = Form(...)):
    if not settings.log_password or not hmac.compare_digest(password, settings.log_password):
        raise HTTPException(401, 'wrong password')
    r = RedirectResponse('/log', 303)
    r.set_cookie(COOKIE, _sign(f'{_first_user()}|{time.time() + 12 * 3600}'), httponly=True, samesite='strict',
                 secure=settings.public_url.startswith('https'))
    return r


def timeline(s, uid, day=None, limit=300):
    rows = []

    def add(q, col, kind, text, extra=None):
        if day: q = q.filter(col >= day, col < day + dt.timedelta(days=1))
        for r in q.order_by(col.desc()).limit(limit):
            rows.append({'at': getattr(r, col.key), 'kind': kind, 'id': r.id, 'text': text(r), **(extra(r) if extra else {})})

    f = lambda m: s.query(m).filter(m.user_id == uid)
    add(f(db.Note), db.Note.at, 'note', lambda r: r.text)
    add(f(db.Utterance), db.Utterance.at, 'heard', lambda r: ('You: ' if r.speaker == 'wearer' else 'Someone: ') + r.text)
    add(f(db.Decision), db.Decision.at, 'decision',
        lambda r: f'{r.final}' + (f' (was {r.outcome}; {r.guard})' if r.guard else '') + (f' - {r.reason}' if r.reason else ''))
    add(f(db.Speech), db.Speech.at, 'said', lambda r: r.text)
    add(f(db.Task), db.Task.at, 'task', lambda r: f'{r.kind}: {r.status}', lambda r: {'undo': tasks.can_undo(r)})
    add(f(db.Job), db.Job.at, 'job', lambda r: f'{r.target}: {r.goal} [{r.status}] {r.result}')
    rows.sort(key=lambda r: r['at'], reverse=True)
    return rows[:limit]


MODELS = {'note': db.Note, 'heard': db.Utterance, 'decision': db.Decision, 'said': db.Speech, 'task': db.Task, 'job': db.Job}
EVERYTHING = (db.Note, db.Utterance, db.Decision, db.Speech, db.Task, db.Job, db.JobStep, db.Prompt, db.OfferBlock,
              db.Message, db.Frame, db.Audit)


def _drop_files(s, uid, day=None):
    q = s.query(db.Frame).filter(db.Frame.user_id == uid)
    if day: q = q.filter(db.Frame.captured_at >= day, db.Frame.captured_at < day + dt.timedelta(days=1))
    for f in q:
        if f.path and os.path.exists(f.path): os.remove(f.path)
    q2 = s.query(db.JobStep).filter(db.JobStep.user_id == uid)
    if day: q2 = q2.filter(db.JobStep.at >= day, db.JobStep.at < day + dt.timedelta(days=1))
    for j in q2:
        if j.screenshot and os.path.exists(j.screenshot): os.remove(j.screenshot)


@router.get('/log', response_class=HTMLResponse)
def log(request: Request, day: str = '', totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    d = dt.datetime.fromisoformat(day) if day else None
    with db.session() as s:
        user = s.get(db.User, uid)
        return templates.TemplateResponse(request, 'log.html', {
            'user': user, 'day': day, 'rows': timeline(s, uid, d),
            'devices': s.query(db.Device).filter_by(user_id=uid).all(),
            'habits': s.query(db.Habit).filter_by(user_id=uid).all(),
            'accounts': {a.provider: a for a in s.query(db.Account).filter_by(user_id=uid)},
            'apps': ', '.join(user.allowed_apps or [])})


@router.post('/log/mute')
def mute(on: str = Form(...), totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    with db.session() as s:
        user = s.get(db.User, uid)
        user.muted = on == '1'
        db.audit(s, uid, 'muted from the log page' if user.muted else 'unmuted from the log page')
        from . import hub
        hub.push_listen(uid, engine.response(s, user).model_dump())     # tell the device now if it is connected
        s.commit()
    return RedirectResponse('/log', 303)


@router.post('/log/undo')
def undo(task_id: str = Form(...), totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    with db.session() as s:
        t = s.get(db.Task, task_id)
        if t is None or t.user_id != uid: raise HTTPException(404)
        engine.undo_task(s, s.get(db.User, uid), t, spoken=False); s.commit()
    return RedirectResponse('/log', 303)


@router.post('/log/delete')
def delete(scope: str = Form(...), kind: str = Form(''), id: str = Form(''), day: str = Form(''),
           totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    with db.session() as s:
        if scope == 'entry':
            m = MODELS.get(kind)
            r = s.get(m, id) if m else None
            if r is None or r.user_id != uid: raise HTTPException(404)
            if kind == 'note':
                fr = s.get(db.Frame, r.frame_id)
                if fr: engine.release_photo(s, fr.id); s.delete(fr)
            s.delete(r)
        elif scope == 'day':
            d = dt.datetime.fromisoformat(day)
            _drop_files(s, uid, d)
            for m in EVERYTHING:
                col = m.captured_at if m is db.Frame else getattr(m, 'at', None)
                if col is None: continue
                s.query(m).filter(m.user_id == uid, col >= d, col < d + dt.timedelta(days=1)).delete()
        elif scope == 'everything':
            _drop_files(s, uid)
            for m in EVERYTHING: s.query(m).filter(m.user_id == uid).delete()
            s.query(db.Habit).filter_by(user_id=uid).delete()
        else: raise HTTPException(422)
        s.commit()
    return RedirectResponse('/log', 303)


@router.post('/log/habit')
def habit(habit_id: str = Form(''), enabled: str = Form('1'), trigger: str = Form(''), task_kind: str = Form(''),
          totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    with db.session() as s:
        if habit_id:
            h = s.get(db.Habit, habit_id)
            if h is None or h.user_id != uid: raise HTTPException(404)
            h.enabled = enabled == '1'
            if not h.enabled: h.promoted = False
        elif trigger and task_kind in tasks.KINDS:
            s.add(db.Habit(user_id=uid, trigger=trigger[:300], task_kind=task_kind, source='setup'))
        s.commit()
    return RedirectResponse('/log', 303)


@router.post('/log/apps')
def apps(apps: str = Form(''), totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    with db.session() as s:
        s.get(db.User, uid).allowed_apps = [a.strip() for a in apps.split(',') if a.strip()][:40]; s.commit()
    return RedirectResponse('/log', 303)


# ------------------------------------------------------------------ sign-ins
def _state(uid):
    return _sign(f'{uid}|{time.time() + 600}|{secrets.token_hex(8)}'.replace('|', '|', 1))


def _state_user(state):
    value, _, _mac = (state or '').rpartition('.')
    if not state or not hmac.compare_digest(_sign(value), state): raise HTTPException(400, 'bad state')
    uid, exp, _ = value.split('|')
    if float(exp) < time.time(): raise HTTPException(400, 'sign-in took too long; start again')
    return uid


@router.get('/connect/google')
def connect_google(totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    q = urllib.parse.urlencode({'client_id': settings.google_client_id, 'response_type': 'code', 'access_type': 'offline',
                                'prompt': 'consent', 'scope': ' '.join(connectors.GOOGLE_SCOPES), 'state': _state(uid),
                                'redirect_uri': settings.public_url + '/connect/google/callback'})
    return RedirectResponse('https://accounts.google.com/o/oauth2/v2/auth?' + q)


@router.get('/connect/google/callback')
def google_callback(code: str, state: str):
    import httpx
    uid = _state_user(state)
    r = httpx.post('https://oauth2.googleapis.com/token', data={
        'code': code, 'client_id': settings.google_client_id, 'client_secret': settings.google_client_secret,
        'redirect_uri': settings.public_url + '/connect/google/callback', 'grant_type': 'authorization_code'}, timeout=15)
    d = r.json()
    if 'refresh_token' not in d: raise HTTPException(502, 'Google did not return a refresh token')
    with db.session() as s:
        connectors.store_tokens(s, uid, 'google', {'refresh_token': d['refresh_token']}, d.get('scope', ''))
        db.audit(s, uid, 'Google connected'); s.commit()
    return RedirectResponse('/log', 303)


@router.get('/connect/slack')
def connect_slack(totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    q = urllib.parse.urlencode({'client_id': settings.slack_client_id, 'user_scope': ','.join(connectors.SLACK_USER_SCOPES),
                                'state': _state(uid), 'redirect_uri': settings.public_url + '/connect/slack/callback'})
    return RedirectResponse('https://slack.com/oauth/v2/authorize?' + q)


@router.get('/connect/slack/callback')
def slack_callback(code: str, state: str):
    import httpx
    uid = _state_user(state)
    d = httpx.post('https://slack.com/api/oauth.v2.access', data={
        'code': code, 'client_id': settings.slack_client_id, 'client_secret': settings.slack_client_secret,
        'redirect_uri': settings.public_url + '/connect/slack/callback'}, timeout=15).json()
    tok = (d.get('authed_user') or {}).get('access_token')
    if not d.get('ok') or not tok: raise HTTPException(502, f"Slack sign-in failed: {d.get('error')}")
    with db.session() as s:
        connectors.store_tokens(s, uid, 'slack', {'access_token': tok}, d['authed_user'].get('scope', ''),
                                (d.get('team') or {}).get('name', ''))
        db.audit(s, uid, 'Slack connected'); s.commit()
    return RedirectResponse('/log', 303)


@router.post('/connect/remove')
def disconnect(provider: str = Form(...), totem_session: str = Cookie(None)):
    uid = wearer(totem_session)
    with db.session() as s:
        s.query(db.Account).filter_by(user_id=uid, provider=provider).delete()
        db.audit(s, uid, f'{provider} disconnected'); s.commit()
    return RedirectResponse('/log', 303)
