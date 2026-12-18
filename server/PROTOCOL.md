# Wire details

The requirements give the calls and the message shapes. This file records the details they leave
open, as built. The device simulator, firmware and apps must match it. Each one is a proposal.

## Sign-in

Every call carries `Authorization: Bearer <token>`. WebSockets may use `?token=` instead.
Device tokens: `TOTEM_DEVICE_TOKENS="token:device_id:user_id"`. App tokens: `TOTEM_AGENT_TOKENS="token:user_id:laptop|phone"`.

## POST /v1/frame

Multipart form: field `meta` (JSON: `device_id, seq, age_ms, trigger, battery_mv, fw_version, link`)
and file `image` (JPEG). Answers with the response shape `{say, config, ota}`. If the decision is
not ready in `frame_deadline_s` (8 s) the answer has no `say` and `config.recheck_s` is set.
A repeated `seq` is answered without being processed again.

## POST /v1/audio

Multipart form: `meta` (as above plus `session_id, piece, final, codec`) and file `audio`.
Codec `opus-lp`: Opus frames (16 kHz mono, 20 ms), each with a two-byte big-endian length in front.
Pieces of one `session_id` are joined in `piece` order and handled when `final` is true.

## GET /v1/speech/{speech_id}

WAV, 16 kHz, 16-bit, mono. Gone ten minutes after it was made.

## WS /v1/listen (device or phone app to server)

Binary message: one Opus frame. Text messages are JSON:

| Up | Meaning |
|---|---|
| `{"type":"hello","meta":{...}}` | Battery, firmware version, link |
| `{"type":"mark","mark":"ambient"\|"request"\|"reply","prompt_id":...}` | What the frames that follow are |
| `{"type":"end"}` | The request or reply is complete |
| `{"type":"event","event":"wake"\|"hold_start"\|"hold_end"}` | Starts or ends a request |
| `{"type":"event","event":"app_mute","on":true}` | The Mute switch in the app |
| `{"type":"event","event":"battery","battery_mv":3900}` | |

| Down | Meaning |
|---|---|
| `{say, config, ota}` | Same shape as the `/v1/frame` answer; sent on connect and when there is a line to play |
| `{"type":"ack","of":"end"}` | The sound was taken; the sender may drop its copy |

Ambient frames are handled every 100 frames (2 s).

## WS /v1/agent (laptop or phone app to server)

| Up | Meaning |
|---|---|
| `{"type":"observe","job_id":...,"history":[...],"has_screenshot":true}` then one binary PNG | Ask for the next action |
| `{"type":"step", ...Step}` | Report a step (`running, needs_confirmation, done, failed, stopped`) |
| `{"type":"messages","source":"whatsapp","items":[{"sender","text"}]}` | Messages handed over as context |

| Down | Meaning |
|---|---|
| `{"type":"job", ...JobSpec}` | Start a job |
| `{"type":"action","job_id":..., ...}` | Do this action |
| `{"type":"hold","job_id":...,"pending":{...}}` | Wait: the wearer is being asked |
| `{"type":"confirm","job_id":...,"ok":true\|false}` | The wearer's answer: do the pending action, or drop it |
| `{"type":"stop","job_id":...}` | Stop now |
