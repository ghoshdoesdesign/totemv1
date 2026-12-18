"""Database records. Every record carries user_id: there is one wearer in v1, but nothing assumes it."""
import datetime as dt
import threading
import uuid

from sqlalchemy import JSON, event, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import settings


def now():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)   # stored as naive UTC


def new_id(prefix):
    return f'{prefix}_{uuid.uuid4().hex[:12]}'


class Base(DeclarativeBase):
    pass


def _pk(prefix):
    return mapped_column(String(24), primary_key=True, default=lambda: new_id(prefix))


class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = _pk('us')
    name: Mapped[str] = mapped_column(String(80), default='')
    muted: Mapped[bool] = mapped_column(Boolean, default=False)       # the Mute switch: capture false
    allowed_apps: Mapped[list] = mapped_column(JSON, default=list)    # apps a job may use
    voice_sample_note: Mapped[str] = mapped_column(Text, default='')  # provider's handle for the wearer's voice


class Device(Base):
    __tablename__ = 'devices'
    id: Mapped[str] = mapped_column(String(40), primary_key=True)     # device_id from meta
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    last_frame_seq: Mapped[int] = mapped_column(Integer, default=-1)
    last_audio_seq: Mapped[int] = mapped_column(Integer, default=-1)
    battery_mv: Mapped[int] = mapped_column(Integer, default=0)
    fw_version: Mapped[str] = mapped_column(String(24), default='')
    link: Mapped[str] = mapped_column(String(12), default='')
    last_contact: Mapped[dt.datetime] = mapped_column(DateTime, nullable=True)


class Frame(Base):
    __tablename__ = 'frames'
    id: Mapped[str] = _pk('fr')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    device_id: Mapped[str] = mapped_column(String(40))
    seq: Mapped[int] = mapped_column(Integer)
    captured_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    trigger: Mapped[str] = mapped_column(String(8), default='timer')
    path: Mapped[str] = mapped_column(String(300), nullable=True)     # None once the photo is deleted
    needed_by_task: Mapped[bool] = mapped_column(Boolean, default=False)


class Note(Base):
    __tablename__ = 'notes'
    id: Mapped[str] = _pk('nt')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    frame_id: Mapped[str] = mapped_column(String(24))
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    text: Mapped[str] = mapped_column(Text)


class Utterance(Base):
    __tablename__ = 'utterances'
    id: Mapped[str] = _pk('ut')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    speaker: Mapped[str] = mapped_column(String(8))                   # wearer | other
    kind: Mapped[str] = mapped_column(String(8), default='ambient')   # ambient | request | reply
    text: Mapped[str] = mapped_column(Text)


class Decision(Base):
    __tablename__ = 'decisions'
    id: Mapped[str] = _pk('dc')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    source: Mapped[str] = mapped_column(String(8))                    # frame | speech | request
    outcome: Mapped[str] = mapped_column(String(8))                   # what the model returned
    final: Mapped[str] = mapped_column(String(8))                     # after the guards
    guard: Mapped[str] = mapped_column(String(60), default='')        # which guard silenced it
    speech: Mapped[str] = mapped_column(Text, default='')
    task_kind: Mapped[str] = mapped_column(String(32), default='')
    task_params: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_frame: Mapped[str] = mapped_column(String(24), default='')
    habit_id: Mapped[str] = mapped_column(String(24), default='')
    reason: Mapped[str] = mapped_column(Text, default='')
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)


class Speech(Base):
    __tablename__ = 'speech'
    id: Mapped[str] = _pk('sp')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    text: Mapped[str] = mapped_column(Text)
    wav: Mapped[bytes] = mapped_column(LargeBinary, nullable=True)    # dropped once played or replaced
    unprompted: Mapped[bool] = mapped_column(Boolean, default=False)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    expects_reply: Mapped[bool] = mapped_column(Boolean, default=False)
    prompt_id: Mapped[str] = mapped_column(String(24), default='')


class Prompt(Base):
    """An open question to the wearer: an offer, a promotion question or a job confirmation."""
    __tablename__ = 'prompts'
    id: Mapped[str] = _pk('pr')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime)
    kind: Mapped[str] = mapped_column(String(12), default='offer')    # offer | promote | job_step
    decision_id: Mapped[str] = mapped_column(String(24), default='')
    ref: Mapped[str] = mapped_column(String(24), default='')          # habit or job id
    question: Mapped[str] = mapped_column(Text, default='')
    offer_key: Mapped[str] = mapped_column(String(120), default='')
    state: Mapped[str] = mapped_column(String(10), default='open')    # open | yes | no | change | dropped
    repeats: Mapped[int] = mapped_column(Integer, default=0)


class OfferBlock(Base):
    """A "no" silences that offer for the rest of the day."""
    __tablename__ = 'offer_blocks'
    id: Mapped[str] = _pk('ob')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    offer_key: Mapped[str] = mapped_column(String(120))
    day: Mapped[str] = mapped_column(String(10))


class Task(Base):
    __tablename__ = 'tasks'
    id: Mapped[str] = _pk('tk')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(10), default='pending')  # pending | done | failed | undone
    result: Mapped[dict] = mapped_column(JSON, default=dict)            # holds what Undo needs
    decision_id: Mapped[str] = mapped_column(String(24), default='')
    habit_id: Mapped[str] = mapped_column(String(24), default='')
    evidence_frame: Mapped[str] = mapped_column(String(24), default='')


class Audit(Base):
    __tablename__ = 'audit'
    id: Mapped[str] = _pk('au')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    what: Mapped[str] = mapped_column(Text)
    ref: Mapped[str] = mapped_column(String(24), default='')           # task or job id
    habit_id: Mapped[str] = mapped_column(String(24), default='')
    request: Mapped[str] = mapped_column(Text, default='')
    reply: Mapped[str] = mapped_column(String(12), default='')


class Habit(Base):
    __tablename__ = 'habits'
    id: Mapped[str] = _pk('hb')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    trigger: Mapped[str] = mapped_column(Text)
    task_kind: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(10), default='setup')   # setup | said | pattern
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    promoted: Mapped[bool] = mapped_column(Boolean, default=False)     # A Minute Ahead
    asked_to_promote: Mapped[bool] = mapped_column(Boolean, default=False)
    yes_streak: Mapped[int] = mapped_column(Integer, default=0)
    yes_total: Mapped[int] = mapped_column(Integer, default=0)
    no_total: Mapped[int] = mapped_column(Integer, default=0)
    undo_total: Mapped[int] = mapped_column(Integer, default=0)


class Job(Base):
    __tablename__ = 'jobs'
    id: Mapped[str] = _pk('jb')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    target: Mapped[str] = mapped_column(String(8))
    goal: Mapped[str] = mapped_column(Text)
    allowed_apps: Mapped[list] = mapped_column(JSON, default=list)
    time_limit_s: Mapped[int] = mapped_column(Integer, default=300)
    confirm_before: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(12), default='queued')  # queued | running | waiting | done | failed | stopped
    result: Mapped[str] = mapped_column(Text, default='')
    request: Mapped[str] = mapped_column(Text, default='')


class JobStep(Base):
    __tablename__ = 'job_steps'
    id: Mapped[str] = _pk('js')
    job_id: Mapped[str] = mapped_column(ForeignKey('jobs.id'), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    at: Mapped[dt.datetime] = mapped_column(DateTime)
    action: Mapped[str] = mapped_column(Text)
    screenshot: Mapped[str] = mapped_column(String(300), default='')
    status: Mapped[str] = mapped_column(String(20))


class Account(Base):
    __tablename__ = 'accounts'
    id: Mapped[str] = _pk('ac')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    provider: Mapped[str] = mapped_column(String(10))                 # google | slack
    token_enc: Mapped[bytes] = mapped_column(LargeBinary)             # encrypted at rest
    scopes: Mapped[str] = mapped_column(Text, default='')
    label: Mapped[str] = mapped_column(String(120), default='')


class Message(Base):
    """Messages handed over by the wearer's own devices (WhatsApp notifications on Android)."""
    __tablename__ = 'messages'
    id: Mapped[str] = _pk('ms')
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    source: Mapped[str] = mapped_column(String(10))
    sender: Mapped[str] = mapped_column(String(120), default='')
    text: Mapped[str] = mapped_column(Text)


_engine = None
_Session = None


def init(url=None):
    global _engine, _Session
    url = url or settings.database_url
    kw = {'connect_args': {'check_same_thread': False}} if url.startswith('sqlite') else {}
    if url.endswith(':memory:') or url == 'sqlite://':
        from sqlalchemy.pool import StaticPool
        kw['poolclass'] = StaticPool
    _engine = create_engine(url, **kw)
    Base.metadata.create_all(_engine)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    event.listen(_Session, 'after_commit', _write_later)
    return _engine


_later = threading.local()


def after_commit(row):
    """Keep a row to be written once this thread's current transaction has committed."""
    if not hasattr(_later, 'rows'): _later.rows = []
    _later.rows.append(row)


def _write_later(_session=None):
    rows, _later.rows = getattr(_later, 'rows', []), []
    if not rows: return
    with _Session() as s:
        s.add_all(rows); s.commit()


def session():
    if _Session is None: init()
    return _Session()


def audit(s, user_id, what, ref='', habit_id='', request='', reply=''):
    s.add(Audit(user_id=user_id, at=now(), what=what, ref=ref, habit_id=habit_id, request=request, reply=reply))


class ModelCall(Base):
    """One row per model call, so the cost per wearer per day can be measured."""
    __tablename__ = 'model_calls'
    id: Mapped[str] = _pk('mc')
    user_id: Mapped[str] = mapped_column(String(24), index=True, default='')
    at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    function: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(40), default='')
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    seconds: Mapped[float] = mapped_column(Float, default=0.0)
    audio_seconds: Mapped[float] = mapped_column(Float, default=0.0)
