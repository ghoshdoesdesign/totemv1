import os
import shutil
import sys
import tempfile

from cryptography.fernet import Fernet

_tmp = tempfile.mkdtemp(prefix='totem-test-')
os.environ.update({
    'TOTEM_DATABASE_URL': 'sqlite://', 'TOTEM_IMAGE_DIR': os.path.join(_tmp, 'img'),
    'TOTEM_FIRMWARE_DIR': os.path.join(_tmp, 'fw'), 'TOTEM_DEVICE_TOKENS': 'devtok:totem-01:us_test',
    'TOTEM_AGENT_TOKENS': 'laptok:us_test:laptop', 'TOTEM_LOG_PASSWORD': 'open-sesame',
    'TOTEM_SESSION_SECRET': 'test-secret', 'TOTEM_TOKEN_KEY': Fernet.generate_key().decode(),
    'TOTEM_FRAME_DEADLINE_S': '8',
})
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from totem_server import app as appmod, connectors, db, hub  # noqa: E402
from totem_server.config import settings  # noqa: E402

AUTH = {'Authorization': 'Bearer devtok'}
DEFAULTS = {k: getattr(settings, k) for k in ('offer_pause_s', 'max_unprompted_per_hour', 'confidence_floor',
                                              'yes_to_promote', 'latest_firmware', 'keep_photos_debug')}


def photo(note=''):
    """A tiny stand-in JPEG whose comment carries the note the stub provider will "see"."""
    return b'\xff\xd8\xff\xfe' + (b'TOTEM-NOTE:' + note.encode() + b'\x00' if note else b'') + b'\xff\xd9'


class Device:
    def __init__(self, client):
        self.c, self.seq = client, 0

    def frame(self, note='', trigger='timer', seq=None):
        if seq is None: self.seq += 1; seq = self.seq
        meta = {'device_id': 'totem-01', 'seq': seq, 'age_ms': 500, 'trigger': trigger, 'battery_mv': 3900,
                'fw_version': '0.1.0', 'link': 'wifi'}
        r = self.c.post('/v1/frame', data={'meta': __import__('json').dumps(meta)},
                        files={'image': ('f.jpg', photo(note), 'image/jpeg')}, headers=AUTH)
        assert r.status_code == 200, r.text
        return r.json()

    def talk(self, lines, mark='ambient', prompt_id=None, wait=None):
        """Send text "sound" on /v1/listen; return what the server pushed before it confirmed the end."""
        got = []
        with self.c.websocket_connect('/v1/listen', headers=AUTH) as ws:
            got.append(ws.receive_json())                      # the config pushed on connect
            ws.send_json({'type': 'mark', 'mark': mark, 'prompt_id': prompt_id})
            for ln in lines: ws.send_bytes(ln.encode())
            ws.send_json({'type': 'end'})
            while True:
                m = ws.receive_json()
                if m.get('type') == 'ack': break
                got.append(m)
        return got


@pytest.fixture
def client():
    db.init('sqlite://')
    connectors.Fake.reset()
    shutil.rmtree(settings.image_dir, ignore_errors=True)
    hub.listeners.clear(); hub.agents.clear(); appmod._audio_sessions.clear()
    for k, v in DEFAULTS.items(): setattr(settings, k, v)
    with TestClient(appmod.app) as c:
        yield c


@pytest.fixture
def dev(client):
    return Device(client)


def rows(model, **kw):
    with db.session() as s:
        return s.query(model).filter_by(**kw).all()
