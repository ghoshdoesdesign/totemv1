"""The background worker: the housekeeping that must happen whether or not a device is talking.

    python -m totem_server.worker

Every pass it: speaks offers that were waiting for a pause, drops unanswered questions, deletes
photos nothing needs any more, deletes screenshots past their keep time, and drops played audio."""
import datetime as dt
import os
import time

from . import db, engine
from .config import settings


def sweep():
    out = {'photos': 0, 'screens': 0, 'speech': 0, 'prompts': 0, 'released': 0}
    with db.session() as s:
        for user in s.query(db.User).all():
            out['released'] += engine.release_held(s, user)
            out['prompts'] += engine.expire_prompts(s, user)
        keep = dt.timedelta(days=settings.keep_photos_days) if settings.keep_photos_debug else dt.timedelta(minutes=2)
        for f in s.query(db.Frame).filter(db.Frame.path.isnot(None), db.Frame.needed_by_task.is_(False),
                                          db.Frame.captured_at < db.now() - keep):
            if os.path.exists(f.path): os.remove(f.path)
            f.path = None; out['photos'] += 1
        old = db.now() - dt.timedelta(days=settings.keep_screenshots_days)
        for j in s.query(db.JobStep).filter(db.JobStep.screenshot != '', db.JobStep.at < old):
            if os.path.exists(j.screenshot): os.remove(j.screenshot)
            j.screenshot = ''; out['screens'] += 1
        for sp in s.query(db.Speech).filter(db.Speech.wav.isnot(None), db.Speech.at < db.now() - dt.timedelta(minutes=10)):
            sp.wav = None; out['speech'] += 1
        s.commit()
    return out


def cost_report(days=1):
    """Model use per wearer over the last `days`, for the cost-per-day figure."""
    since = db.now() - dt.timedelta(days=days)
    rows = {}
    with db.session() as s:
        for c in s.query(db.ModelCall).filter(db.ModelCall.at >= since):
            r = rows.setdefault((c.user_id, c.function, c.provider, c.model), [0, 0, 0, 0.0])
            r[0] += 1; r[1] += c.input_tokens; r[2] += c.output_tokens; r[3] += c.audio_seconds
    return rows


if __name__ == '__main__':
    db.init()
    while True:
        print(db.now().isoformat(timespec='seconds'), sweep(), flush=True)
        time.sleep(5)
