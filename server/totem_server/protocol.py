"""Message shapes from "Links and protocol" in the requirements."""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Meta(BaseModel):
    device_id: str
    seq: int
    age_ms: int = 0
    trigger: Literal['timer', 'tap', 'hold', 'wake'] = 'timer'
    battery_mv: int = 0
    fw_version: str = ''
    link: Literal['bluetooth', 'wifi'] = 'bluetooth'
    # /v1/audio only
    session_id: Optional[str] = None
    piece: Optional[int] = None
    final: Optional[bool] = None
    codec: Optional[str] = None


class Say(BaseModel):
    speech_id: str
    expects_reply: bool = False
    prompt_id: Optional[str] = None
    reply_window_s: Optional[int] = None


class Config(BaseModel):
    interval_s: int
    capture: bool
    frame_size: str
    recheck_s: Optional[int] = None


class Ota(BaseModel):
    version: str
    url: str
    sha256: str


class Response(BaseModel):
    say: Optional[Say] = None
    config: Config
    ota: Optional[Ota] = None


class TaskSpec(BaseModel):
    kind: str
    params: dict = Field(default_factory=dict)
    evidence_frame: Optional[str] = None


class DecisionOut(BaseModel):
    """What decide() returns. `reply` is filled only when it sorts a spoken reply."""
    outcome: Literal['none', 'tell', 'ask', 'do'] = 'none'
    speech: str = ''
    task: Optional[TaskSpec] = None
    habit_id: Optional[str] = None
    reason: str = ''
    confidence: float = 0.0
    urgent: bool = False
    reply: Optional[Literal['yes', 'no', 'change', 'unclear']] = None


class JobSpec(BaseModel):
    job_id: str = ''
    target: Literal['laptop', 'phone'] = 'laptop'
    goal: str
    allowed_apps: list[str] = Field(default_factory=list)
    time_limit_s: int = 300
    confirm_before: list[str] = Field(default_factory=lambda: ['send', 'delete', 'share', 'settings'])


class Step(BaseModel):
    job_id: str
    action: str = ''
    screenshot: str = ''          # a reference; the image itself goes through /v1/agent as bytes
    status: Literal['running', 'needs_confirmation', 'done', 'failed', 'stopped']
    result: str = ''
