"""Test-set runner. Sends every labelled photo and conversation through the real server calls
and compares the decision with the label.

    python3 testsets/run.py testsets/sample          # the small made-up set, for the stub provider
    python3 testsets/run.py /path/to/real/sets       # the owner's sets, with real providers in TOTEM_PROVIDER_*

A set is a folder with photos/labels.json and conversations/labels.json (format in testsets/README.md).
Each item runs against a fresh empty database, so one item cannot silence the next.
Connectors are always the fake ones here: nothing is sent to Google or Slack.
Exit code 0 when both sets meet the pass marks, 1 otherwise."""
import json
import os
import struct
import sys
import tempfile

PASS_PLAIN, PASS_TASK = 0.95, 0.80          # from "Numbers to meet" in the requirements
MIN_PHOTOS, MIN_TALKS = 50, 20

_tmp = tempfile.mkdtemp(prefix='totem-sets-')
os.environ.update({'TOTEM_DATABASE_URL': 'sqlite://', 'TOTEM_IMAGE_DIR': os.path.join(_tmp, 'img'),
                   'TOTEM_DEVICE_TOKENS': 'settok:set-device:us_set', 'TOTEM_AGENT_TOKENS': '',
                   'TOTEM_CONNECTORS': 'fake', 'TOTEM_OFFER_PAUSE_S': '0'})
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from fastapi.testclient import TestClient  # noqa: E402

from totem_server import app as appmod, connectors, db  # noqa: E402
from totem_server.app import unpack_opus_lp  # noqa: E402
from totem_server.config import settings  # noqa: E402

AUTH = {'Authorization': 'Bearer settok'}


def _fresh():
    db.init('sqlite://'); connectors.Fake.reset()
    return TestClient(appmod.app)


def _strongest(source):
    """The decision that reached furthest: an offer or line beats silence."""
    with db.session() as s:
        ds = s.query(db.Decision).filter_by(source=source).all()
        ds.sort(key=lambda d: ('none', 'tell', 'ask', 'do').index(d.final) if d.final in ('none', 'tell', 'ask', 'do') else 0)
        d = ds[-1] if ds else None
        return {'outcome': d.final if d else 'none', 'task': (d.task_kind if d and d.final != 'none' else ''),
                'guard': d.guard if d else ''}


def run_photo(path):
    with _fresh() as c:
        meta = {'device_id': 'set-device', 'seq': 1, 'age_ms': 0, 'trigger': 'timer', 'link': 'wifi'}
        r = c.post('/v1/frame', data={'meta': json.dumps(meta)}, headers=AUTH,
                   files={'image': (os.path.basename(path), open(path, 'rb').read(), 'image/jpeg')})
        r.raise_for_status()
    return _strongest('frame')


def _frames(path):
    blob = open(path, 'rb').read()
    if path.endswith('.txt'):                # stub provider: one "W: ..." or "O: ..." line per frame
        return [ln.encode() for ln in blob.decode().splitlines() if ln.strip()]
    return unpack_opus_lp(blob)              # real sound: Opus frames, two-byte big-endian length each


def run_talk(path):
    with _fresh() as c, c.websocket_connect('/v1/listen', headers=AUTH) as ws:
        ws.receive_json()
        ws.send_json({'type': 'mark', 'mark': 'ambient'})
        for f in _frames(path): ws.send_bytes(f)
        ws.send_json({'type': 'end'})
        while ws.receive_json().get('type') != 'ack': pass
    return _strongest('speech')


def run_set(folder, fn, minimum, name):
    labels = os.path.join(folder, 'labels.json')
    if not os.path.exists(labels):
        print(f'{name}: no {labels}'); return False
    items = json.load(open(labels))
    plain = [0, 0]; task = [0, 0]; wrong = []
    for it in items:
        want = {'outcome': it['expect'].get('outcome', 'none'), 'task': it['expect'].get('task', '')}
        try: got = fn(os.path.join(folder, it['file']))
        except Exception as e:  # a provider error counts as a miss, and is shown
            got = {'outcome': 'error', 'task': '', 'guard': repr(e)[:80]}
        ok = got['outcome'] == want['outcome'] and got['task'] == want['task']
        box = plain if want['outcome'] == 'none' else task
        box[0] += ok; box[1] += 1
        if not ok: wrong.append((it['file'], want, got))
    rate = lambda b: b[0] / b[1] if b[1] else 1.0
    passed = rate(plain) >= PASS_PLAIN and rate(task) >= PASS_TASK and len(items) >= minimum
    print(f'{name}: {len(items)} items (need {minimum})')
    print(f'  stay silent : {plain[0]}/{plain[1]} = {rate(plain):.0%} (need {PASS_PLAIN:.0%})')
    print(f'  right offer : {task[0]}/{task[1]} = {rate(task):.0%} (need {PASS_TASK:.0%})')
    for f, want, got in wrong: print(f'  MISS {f}: wanted {want}, got {got}')
    print(f'  {"PASS" if passed else "FAIL"}' + ('' if len(items) >= minimum else ' (too few items)'))
    return passed


if __name__ == '__main__':
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sample')
    print('providers:', {f: getattr(settings, 'provider_' + f) for f in ('describe_frame', 'decide', 'transcribe_live')})
    a = run_set(os.path.join(root, 'photos'), run_photo, MIN_PHOTOS, 'photos')
    b = run_set(os.path.join(root, 'conversations'), run_talk, MIN_TALKS, 'conversations')
    sys.exit(0 if a and b else 1)
