"""Every setting in one place. Values marked (proposed) come from the requirements as proposals;
change them here or through the environment (TOTEM_<NAME>), never in the code that uses them.
Secrets are read from the environment only."""
import os
from dataclasses import MISSING, dataclass, field, fields


def _env(name, default, cast=str):
    v = os.environ.get('TOTEM_' + name.upper())
    if v is None: return default
    if cast is bool: return v.lower() in ('1', 'true', 'yes', 'on')
    if cast is list: return [x.strip() for x in v.split(',') if x.strip()]
    return cast(v)


@dataclass
class Settings:
    # --- storage ---
    database_url: str = 'sqlite:///./totem.db'
    image_dir: str = './data/images'
    firmware_dir: str = './data/firmware'
    latest_firmware: str = ''              # version offered to devices; empty = none
    public_url: str = 'http://localhost:8000'
    # --- secrets (environment only; empty defaults make the server refuse to start in live mode) ---
    token_key: str = ''                    # Fernet key that encrypts stored Google and Slack tokens
    device_tokens: list = field(default_factory=list)   # "token:device_id:user_id", comma separated
    agent_tokens: list = field(default_factory=list)    # "token:user_id:laptop|phone"
    log_password: str = ''                 # sign-in for the log page
    session_secret: str = ''
    google_client_id: str = ''
    google_client_secret: str = ''
    slack_client_id: str = ''
    slack_client_secret: str = ''
    # --- model providers, one per function ---
    provider_describe_frame: str = 'stub'
    provider_decide: str = 'stub'
    provider_transcribe_live: str = 'stub'
    provider_speak: str = 'stub'
    provider_plan_job: str = 'stub'
    provider_computer_step: str = 'stub'
    anthropic_model: str = 'claude-opus-5-5'            # (proposed) owner's choice
    connectors: str = 'fake'               # fake = record what would be sent; live = Google and Slack
    # --- device settings sent in "config" ---
    interval_s: int = 60                   # (proposed) seconds between photos
    frame_size: str = 'UXGA'
    reply_window_s: int = 6
    frame_deadline_s: float = 8.0          # answer /v1/frame within this, else recheck_s
    recheck_s: int = 5                     # (proposed)
    # --- guards (all proposed) ---
    max_unprompted_per_hour: int = 4
    confidence_floor: float = 0.6
    offer_pause_s: int = 20                # an offer that comes from speech waits for this much quiet
    quiet_in_meetings: bool = True
    # --- habits (proposed) ---
    yes_to_promote: int = 3
    yes_to_promote_sensitive: int = 10     # tasks that spend money or speak for the wearer
    # --- context ---
    context_minutes: int = 30
    calendar_hours: int = 2
    # --- keeping and deleting ---
    keep_photos_debug: bool = False        # development switch: keep photos for keep_photos_days
    keep_photos_days: int = 7
    keep_screenshots_days: int = 7         # (proposed)
    speech_max_s: int = 10                 # (proposed)
    job_time_limit_s: int = 300            # (proposed)
    expense_address: str = 'receipts@expensify.com'

    @classmethod
    def load(cls):
        kw = {}
        for f in fields(cls):
            default = f.default if f.default is not MISSING else f.default_factory()
            kw[f.name] = _env(f.name, default, type(default))
        return cls(**kw)


SENSITIVE_TASKS = {'expense_receipt', 'send_email', 'send_slack_message', 'send_whatsapp_message'}
JOB_TASKS = {'laptop_task', 'phone_task'}          # never promoted in v1; run only on a request
settings = Settings.load()
