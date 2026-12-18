"""The server calls of "Links and protocol": /v1/frame, /v1/listen, /v1/audio, /v1/speech/{id},
/v1/firmware/{version}, /v1/agent. The log page and the sign-ins live in logpage.py.
The exact messages on the two sockets are written down in server/PROTOCOL.md."""
import asyncio
import json
import os
import struct
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response as RawResponse

from . import db, engine, hub, models, tasks
from .config import settings
from .protocol import Meta, Response, Step

AMBIENT_FLUSH = 100          # frames (2 s of sound) held in memory before they are transcribed and dropped
_audio_sessions = {}         # (device_id, session_id) -> list of frames; memory only


def setup():
    """Create the wearers and devices named in the tokens. Safe to call again."""
    db.init()
    with db.session() as s:
        for t in settings.device_tokens:
            _, dev, uid = t.split(':')
            if s.get(db.User, uid) is None: s.add(db.User(id=uid, name=uid))
            s.flush()
            if s.get(db.Device, dev) is None: s.add(db.Device(id=dev, user_id=uid))
        for t in settings.agent_tokens:
            _, uid, _target = t.split(':')
            if s.get(db.User, uid) is None: s.add(db.User(id=uid, name=uid))
        s.commit()


@asynccontextmanager
async def lifespan(app):
    setup(); hub.bind_loop()
    yield


app = FastAPI(title='Totem server', lifespan=lifespan)


def _bearer(authorization, token=None):
    tok = token or (authorization[7:] if authorization and authorization.lower().startswith('bearer ') else None)
    if not tok: raise HTTPException(401, 'missing bearer token')
    return tok


def device_auth(authorization, device_id=None, token=None):
    tok = _bearer(authorization, token)
    for t in settings.device_tokens:
        k, dev, uid = t.split(':')
        if k == tok and (device_id is None or dev == device_id): return dev, uid
    raise HTTPException(401, 'unknown token')


def touch(s, device, meta):
    device.battery_mv, device.fw_version, device.link, device.last_contact = meta.battery_mv, meta.fw_version, meta.link, db.now()


# ------------------------------------------------------------------ POST /v1/frame
def _frame_job(uid, dev, meta, jpeg):
    with db.session() as s:
        engine.handle_frame(s, s.get(db.User, uid), s.get(db.Device, dev), meta, jpeg)


@app.post('/v1/frame', response_model=Response)
async def frame(meta: str = Form(...), image: UploadFile = File(...), authorization: str = Header(None)):
    try: m = Meta.model_validate_json(meta)
    except ValueError as e: raise HTTPException(422, f'bad meta: {e}')
    dev, uid = device_auth(authorization, m.device_id)
    jpeg = await image.read()
    with db.session() as s:
        user, device = s.get(db.User, uid), s.get(db.Device, dev)
        touch(s, device, m)
        repeat = m.seq == device.last_frame_seq or \
            s.query(db.Frame).filter_by(device_id=dev, seq=m.seq).filter(db.Frame.captured_at > db.now() - db.dt.timedelta(hours=1)).first()
        device.last_frame_seq = m.seq
        s.commit()
        if repeat or user.muted or not jpeg[:2] == b'\xff\xd8':      # a repeat, muted, or not a JPEG: nothing is kept
            if not repeat and not user.muted: raise HTTPException(422, 'image is not a JPEG')
            return engine.response(s, user, device)
    job = asyncio.ensure_future(run_in_threadpool(_frame_job, uid, dev, m, jpeg))
    try:
        await asyncio.wait_for(asyncio.shield(job), settings.frame_deadline_s)
        recheck = None
    except asyncio.TimeoutError:
        recheck = settings.recheck_s          # still deciding: the answer waits for the next contact
    with db.session() as s:
        user = s.get(db.User, uid)
        engine.release_held(s, user); engine.expire_prompts(s, user)
        if hub.has_listener(uid): engine.flush_to_socket(s, user)
        r = engine.response(s, user, s.get(db.Device, dev), recheck)
        s.commit()
        return r


# ------------------------------------------------------------------ POST /v1/audio
def unpack_opus_lp(blob):
    """Stored sound: each Opus frame has a two-byte length in front (big-endian)."""
    out, i = [], 0
    while i + 2 <= len(blob):
        n = struct.unpack('>H', blob[i:i + 2])[0]; i += 2
        out.append(blob[i:i + n]); i += n
    return out


def _sound_job(uid, frames, kind='ambient', prompt_id=None):
    with db.session() as s:
        user = s.get(db.User, uid)
        if user.muted: return
        engine.handle_sound(s, user, frames, kind, prompt_id)
        s.commit()


@app.post('/v1/audio', response_model=Response)
async def audio(meta: str = Form(...), audio: UploadFile = File(...), authorization: str = Header(None)):
    try: m = Meta.model_validate_json(meta)
    except ValueError as e: raise HTTPException(422, f'bad meta: {e}')
    dev, uid = device_auth(authorization, m.device_id)
    if m.codec not in (None, 'opus-lp'): raise HTTPException(422, 'codec must be opus-lp')
    blob = await audio.read()
    with db.session() as s:
        device = s.get(db.Device, dev)
        touch(s, device, m)
        repeat = m.seq <= device.last_audio_seq and m.seq != 0
        if not repeat: device.last_audio_seq = m.seq
        s.commit()
    if not repeat:
        key = (dev, m.session_id or '')
        _audio_sessions.setdefault(key, []).extend(unpack_opus_lp(blob))
        if m.final is not False:
            frames = _audio_sessions.pop(key, [])
            await run_in_threadpool(_sound_job, uid, frames, 'request' if m.trigger in ('hold', 'wake') else 'ambient')
    with db.session() as s:
        r = engine.response(s, s.get(db.User, uid), s.get(db.Device, dev)); s.commit()
        return r


# ------------------------------------------------------------------ GET /v1/speech, /v1/firmware
@app.get('/v1/speech/{speech_id}')
def speech(speech_id: str, authorization: str = Header(None)):
    _, uid = device_auth(authorization)
    with db.session() as s:
        sp = s.get(db.Speech, speech_id)
        if sp is None or sp.user_id != uid or sp.wav is None: raise HTTPException(404, 'no such speech')
        sp.delivered = True; s.commit()
        return RawResponse(sp.wav, media_type='audio/wav')


@app.get('/v1/firmware/{version}')
def firmware(version: str, authorization: str = Header(None)):
    device_auth(authorization)
    p = os.path.join(settings.firmware_dir, os.path.basename(version) + '.bin')
    if not os.path.exists(p): raise HTTPException(404, 'no such firmware')
    return FileResponse(p, media_type='application/octet-stream')


# ------------------------------------------------------------------ WS /v1/listen
@app.websocket('/v1/listen')
async def listen(ws: WebSocket, token: str = Query(None)):
    try: dev, uid = device_auth(ws.headers.get('authorization'), token=token)
    except HTTPException:
        await ws.close(code=4401); return
    await ws.accept()
    q = asyncio.Queue()
    hub.listeners.setdefault(uid, set()).add(q)
    state = {'mark': 'ambient', 'prompt_id': None, 'frames': []}

    async def flush():
        frames, state['frames'] = state['frames'], []
        if frames: await run_in_threadpool(_sound_job, uid, frames, state['mark'], state['prompt_id'])
        await run_in_threadpool(_tick, uid)

    async def sender():
        while True:
            try: msg = await asyncio.wait_for(q.get(), 2.0)
            except asyncio.TimeoutError:
                await run_in_threadpool(_tick, uid); continue
            await ws.send_text(json.dumps(msg))

    send_task = asyncio.ensure_future(sender())
    try:
        await run_in_threadpool(_tick, uid, True)
        while True:
            msg = await ws.receive()
            if msg['type'] == 'websocket.disconnect': break
            if msg.get('bytes') is not None:
                state['frames'].append(msg['bytes'])
                if state['mark'] == 'ambient' and len(state['frames']) >= AMBIENT_FLUSH: await flush()
                continue
            try: d = json.loads(msg.get('text') or '{}')
            except ValueError: continue
            t = d.get('type')
            if t == 'hello':
                await run_in_threadpool(_hello, dev, d.get('meta') or {})
            elif t == 'mark':               # what the frames that follow are: ambient, request or reply
                await flush()
                state['mark'], state['prompt_id'] = d.get('mark', 'ambient'), d.get('prompt_id')
            elif t == 'end':                # the request or reply is complete
                await flush()
                state['mark'], state['prompt_id'] = 'ambient', None
                q.put_nowait({'type': 'ack', 'of': 'end'})   # the sound is taken; the sender may drop its copy
            elif t == 'event':
                ev = d.get('event')
                if ev in ('wake', 'hold_start'):
                    await flush(); state['mark'], state['prompt_id'] = 'request', None
                elif ev == 'hold_end':
                    await flush(); state['mark'] = 'ambient'
                elif ev == 'app_mute':      # the Mute switch in the phone app
                    await run_in_threadpool(_set_mute, uid, bool(d.get('on')))
                elif ev == 'battery':
                    await run_in_threadpool(_hello, dev, {'battery_mv': d.get('battery_mv', 0)})
    except WebSocketDisconnect:
        pass
    finally:
        send_task.cancel()
        hub.listeners.get(uid, set()).discard(q)
        state['frames'].clear()             # sound not yet transcribed is dropped, never stored


def _tick(uid, always=False):
    with db.session() as s:
        user = s.get(db.User, uid)
        engine.release_held(s, user); engine.expire_prompts(s, user)
        if always: hub.push_listen(uid, engine.response(s, user).model_dump())
        engine.flush_to_socket(s, user)
        s.commit()


def _hello(dev, meta):
    with db.session() as s:
        d = s.get(db.Device, dev)
        for k in ('battery_mv', 'fw_version', 'link'):
            if meta.get(k): setattr(d, k, meta[k])
        d.last_contact = db.now(); s.commit()


def _set_mute(uid, on):
    with db.session() as s:
        s.get(db.User, uid).muted = on
        db.audit(s, uid, 'muted from the app' if on else 'unmuted from the app'); s.commit()
    _tick(uid, True)


# ------------------------------------------------------------------ WS /v1/agent
def agent_auth(authorization, token=None):
    tok = _bearer(authorization, token)
    for t in settings.agent_tokens:
        k, uid, target = t.split(':')
        if k == tok: return uid, target
    raise HTTPException(401, 'unknown token')


def _agent_message(uid, d, shot):
    """Handle one message from the laptop or phone app. Returns a reply for the app or None."""
    with db.session() as s:
        user = s.get(db.User, uid)
        t = d.get('type')
        out = None
        if t == 'step':
            out = tasks.job_step(s, user, Step.model_validate({k: v for k, v in d.items() if k != 'type'}))
        elif t == 'observe':                # a screenshot came with it: ask the model for the next action
            job = s.get(db.Job, d.get('job_id', ''))
            if job is None or job.user_id != uid or job.status != 'running':
                out = {'type': 'stop', 'job_id': d.get('job_id')}
            else:
                path = ''
                if shot:
                    os.makedirs(os.path.join(settings.image_dir, 'screens'), exist_ok=True)
                    path = os.path.join(settings.image_dir, 'screens', db.new_id('sc') + '.png')
                    with open(path, 'wb') as f: f.write(shot)
                action = models.computer_step(
                    {'goal': job.goal, 'allowed_apps': job.allowed_apps}, shot, d.get('history', []), uid)
                verdict, text = tasks.guard_action(job, action)
                if action.get('done'):
                    out = tasks.job_step(s, user, Step(job_id=job.id, action='finished', status='done', result=action.get('result', '')), path) \
                        or {'type': 'stop', 'job_id': job.id}
                elif verdict == 'refuse':
                    tasks.job_step(s, user, Step(job_id=job.id, action=str(action.get('action', '')), status='failed', result=text), path)
                    out = {'type': 'stop', 'job_id': job.id}
                elif verdict == 'confirm':
                    tasks.job_step(s, user, Step(job_id=job.id, action=text, status='needs_confirmation'), path)
                    out = {'type': 'hold', 'job_id': job.id, 'pending': action}
                else:
                    s.add(db.JobStep(job_id=job.id, user_id=uid, at=db.now(), action=str(action.get('action', '')), screenshot=path, status='running'))
                    out = {'type': 'action', 'job_id': job.id, **action}
        elif t == 'messages':               # e.g. WhatsApp notifications handed over by the Android app
            for m in d.get('items', [])[:50]:
                s.add(db.Message(user_id=uid, at=db.now(), source=str(d.get('source', ''))[:10],
                                 sender=str(m.get('sender', ''))[:120], text=str(m.get('text', ''))[:2000]))
        engine.flush_to_socket(s, user)
        s.commit()
        return out


@app.websocket('/v1/agent')
async def agent(ws: WebSocket, token: str = Query(None)):
    try: uid, target = agent_auth(ws.headers.get('authorization'), token)
    except HTTPException:
        await ws.close(code=4401); return
    await ws.accept()
    q = asyncio.Queue()
    hub.agents[(uid, target)] = q

    async def sender():
        while True: await ws.send_text(json.dumps(await q.get()))

    send_task = asyncio.ensure_future(sender())
    pending = None
    try:
        while True:
            msg = await ws.receive()
            if msg['type'] == 'websocket.disconnect': break
            if msg.get('bytes') is not None:
                if pending:
                    out = await run_in_threadpool(_agent_message, uid, pending, msg['bytes']); pending = None
                    if out: await ws.send_text(json.dumps(out))
                continue
            try: d = json.loads(msg.get('text') or '{}')
            except ValueError: continue
            if d.get('type') == 'observe' and d.get('has_screenshot', True):
                pending = d; continue       # the screenshot follows as one binary message
            out = await run_in_threadpool(_agent_message, uid, d, None)
            if out: await ws.send_text(json.dumps(out))
    except WebSocketDisconnect:
        pass
    finally:
        send_task.cancel()
        if hub.agents.get((uid, target)) is q: del hub.agents[(uid, target)]


from . import logpage  # noqa: E402  (adds the log page and sign-in routes)
app.include_router(logpage.router)
