# Totem server core (plan step 4)

The server takes photos and sound from the device, decides whether to stay silent, say a line,
ask, or act, runs the tasks, and serves the log page with the Google and Slack sign-ins.

## State

| Part | State |
|---|---|
| Server calls `/v1/frame`, `/v1/audio`, `/v1/speech`, `/v1/firmware`, `/v1/listen`, `/v1/agent` | Written; 21 tests pass with the stub provider and fake connectors |
| Expense flow from an uploaded photo | Passes in tests and against a running server (stub provider, fake mail) |
| Test-set runner | Written; runs the small made-up sample. **The real sets (50+ photos, 20+ conversations) are not here yet**, so "both test sets pass" is not met |
| Claude provider (photo notes, decisions, job plans) | Written, **never run**: no key was used |
| Transcription and speech providers | **Not chosen.** Only the stub exists (it reads text and returns a tone) |
| Google and Slack connectors | Written from the public API documents, **never run** against a real account |
| Docker Compose with Postgres | Written, **never run**: no Docker daemon was available. Tests use SQLite |
| `computer_step` (screen jobs) | Stub only; belongs to step 7 |

Needed from the owner: Google and Slack app credentials, the choice of providers for
transcription and speech (and a yes to Claude for the other three), and the two labelled test sets.

## Run it

Without Docker, with the stub provider:

```bash
pip install -r requirements.txt
```

```bash
TOTEM_DEVICE_TOKENS=devtoken:totem-01:sam TOTEM_LOG_PASSWORD=choose-one TOTEM_SESSION_SECRET=choose-one \
  uvicorn totem_server.app:app --port 8000
```

```bash
python3 -m totem_server.worker
```

The worker is a second process: it releases held offers, closes unanswered questions and deletes
files that are no longer needed. The log page is at `http://localhost:8000/log`.

With Docker (Postgres, api and worker): copy `.env.example` to `.env`, fill it in, then

```bash
docker compose up --build
```

## Tests

```bash
python3 -m pytest -q tests
```

```bash
python3 testsets/run.py testsets/sample
```

The runner's format and pass marks are in `testsets/README.md`.

## Settings

Every setting is in `totem_server/config.py` and is set with `TOTEM_<NAME>` in the environment.
Values the requirements call "proposed" (photo interval, the four-lines-an-hour limit, three yeses
before a habit, and so on) live there and nowhere else. Secrets come only from the environment.

## Model providers

Six functions, each with its own provider: `describe_frame`, `decide`, `transcribe_live`, `speak`,
`plan_job`, `computer_step`. Set `TOTEM_PROVIDER_<FUNCTION>` to `stub` or `claude`.

- `stub` needs no key. It reads a note hidden in a test photo and text in place of sound. It is for tests only.
- `claude` offers `describe_frame`, `decide` and `plan_job`. It needs `ANTHROPIC_API_KEY`. The model
  name is `TOTEM_ANTHROPIC_MODEL`.
- A new provider is one file in `totem_server/models/` with the functions it offers.

## Google sign-in setup

1. In Google Cloud Console create a project. Under "APIs and services" enable the Gmail API,
   Google Calendar API and People API.
2. Set up the OAuth consent screen (type External, add yourself as a test user) with these scopes:
   `gmail.send`, `gmail.readonly`, `calendar.events`, `contacts`.
3. Create credentials: OAuth client ID, type "Web application". Authorised redirect URI:
   `<TOTEM_PUBLIC_URL>/connect/google/callback`
4. Put the client ID and secret in `TOTEM_GOOGLE_CLIENT_ID` and `TOTEM_GOOGLE_CLIENT_SECRET`.
   Set `TOTEM_TOKEN_KEY` (command in `.env.example`) and `TOTEM_CONNECTORS=live`.
5. Open the log page and press "Connect Google".

## Slack sign-in setup

1. At api.slack.com/apps create an app "from scratch" in your workspace.
2. Under "OAuth & Permissions" add the redirect URL `<TOTEM_PUBLIC_URL>/connect/slack/callback`
   (Slack requires https) and the **User Token Scopes** `chat:write` and `search:read`.
3. Put the client ID and secret from "Basic Information" in `TOTEM_SLACK_CLIENT_ID` and
   `TOTEM_SLACK_CLIENT_SECRET`.
4. Open the log page and press "Connect Slack".

The stored Google and Slack tokens are encrypted with `TOTEM_TOKEN_KEY`. "Remove" on the log page deletes them.

## Layout

| File | What it holds |
|---|---|
| `totem_server/app.py` | The six server calls |
| `totem_server/engine.py` | The photo and sound pipelines, guards, replies, habits |
| `totem_server/tasks.py` | The tasks, undo, and the checks on job steps |
| `totem_server/connectors.py` | Google and Slack (live) and the fake that tests use |
| `totem_server/models/` | The six model functions and their providers |
| `totem_server/logpage.py`, `templates/` | The log page and sign-ins |
| `totem_server/worker.py` | Housekeeping loop and the cost report |
| `PROTOCOL.md` | Message details the device, phone and laptop code must match |
