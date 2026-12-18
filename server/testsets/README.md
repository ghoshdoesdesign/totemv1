# Test sets

`run.py <folder>` sends every item through the real server calls on a fresh empty database and
compares the decision with its label. Nothing is sent to Google or Slack.

Pass marks (from the requirements): scenes labelled silent stay silent 95% or more; task scenes
get the right offer 80% or more; at least 50 photos and 20 conversations.

```
<folder>/photos/labels.json          <folder>/photos/*.jpg
<folder>/conversations/labels.json   <folder>/conversations/*.opuslp  (or .txt for the stub)
```

`labels.json` is a list:

```json
[{"file": "receipt01.jpg", "expect": {"outcome": "ask", "task": "expense_receipt"}},
 {"file": "street03.jpg",  "expect": {"outcome": "none"}}]
```

`outcome` is `none`, `tell`, `ask` or `do`. `task` is one of `expense_receipt`, `add_calendar_event`,
`save_contact`, `send_email`, `send_slack_message`, `send_whatsapp_message`, `set_reminder`.

Recorded conversations are `.opuslp` files: Opus frames, 16 kHz mono, 20 ms, each with a two-byte
big-endian length in front (the same as `/v1/audio`). They need a real transcription provider.

`sample/` is a small made-up set written by `make_sample.py` for the stub provider. It shows the
runner works; it is not the test set. Keep the real photos and recordings out of this public
repository: they show real people and papers.
