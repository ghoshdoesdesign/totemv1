"""The one module that talks to models. Six functions; the provider for each is chosen in
configuration (TOTEM_PROVIDER_<FUNCTION>). Every call is logged to model_calls for the cost report.

    describe_frame(jpeg)                    -> one to three sentences
    decide(mode, context)                   -> DecisionOut
    transcribe_live(frames)                 -> [(speaker, text)], speaker is 'wearer' or 'other'
    speak(text)                             -> WAV bytes, 16 kHz, 16-bit, one channel
    plan_job(request, allowed_apps, target) -> JobSpec
    computer_step(job, screenshot, history) -> {"action": ..., "kind": ..., "done": bool, "result": str}
"""
import importlib
import time

from .. import db
from ..config import settings

FUNCTIONS = ('describe_frame', 'decide', 'transcribe_live', 'speak', 'plan_job', 'computer_step')


class NotConfigured(RuntimeError):
    pass


def _provider(function):
    name = getattr(settings, 'provider_' + function)
    try:
        mod = importlib.import_module(f'{__name__}.{name}')
    except ModuleNotFoundError as e:
        raise NotConfigured(f'no provider "{name}" for {function}') from e
    if not hasattr(mod, function):
        raise NotConfigured(f'provider "{name}" does not offer {function}')
    return name, mod


def _call(function, user_id, *a, **kw):
    name, mod = _provider(function)
    t = time.monotonic()
    usage = {}
    out = getattr(mod, function)(*a, usage=usage, **kw)
    # Recorded after the caller's own transaction commits: a second writer inside it would block on SQLite.
    db.after_commit(db.ModelCall(user_id=user_id or '', at=db.now(), function=function, provider=name,
                                 model=usage.get('model', ''), input_tokens=usage.get('input_tokens', 0),
                                 output_tokens=usage.get('output_tokens', 0), seconds=time.monotonic() - t,
                                 audio_seconds=usage.get('audio_seconds', 0.0)))
    return out


def describe_frame(jpeg, user_id=''):
    return _call('describe_frame', user_id, jpeg)


def decide(mode, context, user_id=''):
    """mode: frame | speech | request | reply. context: plain dict built by pipeline/context.py."""
    return _call('decide', user_id, mode, context)


def transcribe_live(frames, user_id=''):
    return _call('transcribe_live', user_id, frames)


def speak(text, user_id=''):
    return _call('speak', user_id, text)


def plan_job(request, allowed_apps, target='laptop', user_id=''):
    return _call('plan_job', user_id, request, allowed_apps, target)


def computer_step(job, screenshot, history, user_id=''):
    return _call('computer_step', user_id, job, screenshot, history)
