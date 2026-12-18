import json
import os
import struct

import pytest

from totem_server import connectors, db, engine, tasks, worker
from totem_server.config import settings
from totem_server.protocol import DecisionOut, TaskSpec

from conftest import AUTH, rows

BILL = 'A restaurant table. The wearer is paying a bill by card; total 84.50 EUR at Trattoria Rosa.'
CARD = 'A business card for Ana Ruiz, Acme GmbH.'
DESK = 'A desk with a laptop and a coffee cup.'


def test_bad_token_is_401(client):
    r = client.post('/v1/frame', data={'meta': '{"device_id":"totem-01","seq":1}'}, files={'image': ('f.jpg', b'\xff\xd8')},
                    headers={'Authorization': 'Bearer nope'})
    assert r.status_code == 401


def test_plain_scene_stays_silent_and_photo_is_deleted(dev):
    r = dev.frame(DESK)
    assert r['say'] is None and r['config'] == {'interval_s': 60, 'capture': True, 'frame_size': 'UXGA', 'recheck_s': None}
    assert [n.text for n in rows(db.Note)] == [DESK]
    assert all(f.path is None for f in rows(db.Frame))
    assert os.listdir(settings.image_dir) == []
    dev.frame(DESK)                                   # same scene: no new note, no decision
    assert len(rows(db.Note)) == 1 and len(rows(db.Decision)) == 1


def test_repeated_seq_is_ignored(dev):
    dev.frame(DESK, seq=7); dev.frame(BILL, seq=7)
    assert len(rows(db.Frame)) == 1 and len(rows(db.Prompt)) == 0


def test_expense_flow_from_an_uploaded_photo(client, dev):
    r = dev.frame(BILL)
    say = r['say']
    assert say and say['expects_reply'] and say['prompt_id'] and say['reply_window_s'] == 6
    wav = client.get(f"/v1/speech/{say['speech_id']}", headers=AUTH)
    assert wav.status_code == 200 and wav.content[:4] == b'RIFF'
    assert rows(db.Speech)[0].text == 'Should I expense this bill?'
    assert len(os.listdir(settings.image_dir)) == 1          # kept: a task needs it
    got = dev.talk(['W: yes'], mark='reply', prompt_id=say['prompt_id'], wait=1)
    assert got[-1]['say'] and rows(db.Speech)[-1].text == 'Done.'
    mail = [m for m in connectors.Fake.outbox if m['kind'] == 'email']
    assert len(mail) == 1 and mail[0]['to'] == 'receipts@expensify.com' and mail[0]['attachment'][0] == 'receipt.jpg'
    assert os.listdir(settings.image_dir) == []              # sent, so the photo is gone
    a = rows(db.Audit)[-1]
    assert 'expense_receipt done' in a.what and a.reply == 'yes'
    assert dev.frame(BILL + ' Still on the table, receipt printed.')['say'] is None     # one offer per thing


def test_no_silences_the_offer_for_the_day(dev):
    say = dev.frame(BILL)['say']
    dev.talk(['W: no thanks'], mark='reply', prompt_id=say['prompt_id'], wait=0)
    assert connectors.Fake.outbox == [] and len(rows(db.OfferBlock)) == 1
    assert os.listdir(settings.image_dir) == []
    with db.session() as s:
        s.query(db.Prompt).delete(); s.commit()               # even with the earlier question forgotten
    assert dev.frame('The bill again, being paid by card, total 84.50 EUR.')['say'] is None
    assert rows(db.Decision)[-1].guard == 'declined today'


def test_unclear_reply_repeats_once_then_drops(dev):
    say = dev.frame(BILL)['say']
    got = dev.talk(['W: hmm what'], mark='reply', prompt_id=say['prompt_id'], wait=1)
    assert got[-1]['say']['prompt_id'] == say['prompt_id']
    dev.talk(['W: uh'], mark='reply', prompt_id=say['prompt_id'], wait=0)
    assert rows(db.Prompt)[0].state == 'dropped' and connectors.Fake.outbox == []


def test_guards(dev):
    with db.session() as s:
        user = s.get(db.User, 'us_test')
        ask = DecisionOut(outcome='ask', speech='q', task=TaskSpec(kind='save_contact', params={'name': 'A'}), confidence=0.9)
        ctx = {'now': db.now().isoformat(timespec='minutes') + 'Z', 'calendar': []}
        assert engine.guard(s, user, ask, 'frame', ctx) == ('ask', '')
        assert engine.guard(s, user, ask.model_copy(update={'confidence': 0.2}), 'frame', ctx)[1] == 'confidence floor'
        assert engine.guard(s, user, ask.model_copy(update={'outcome': 'do'}), 'frame', ctx)[1] == 'do without a promoted habit'
        job = DecisionOut(outcome='ask', speech='q', task=TaskSpec(kind='laptop_task', params={}), confidence=0.9)
        assert engine.guard(s, user, job, 'frame', ctx)[1] == 'only on a request'
        assert engine.guard(s, user, job.model_copy(update={'outcome': 'do'}), 'request', ctx) == ('do', '')
        assert engine.guard(s, user, ask.model_copy(update={'outcome': 'do'}), 'request', ctx) == ('ask', 'ask first')
        t = db.now()
        meet = dict(ctx, calendar=[{'title': 'Sync', 'start': (t - db.dt.timedelta(minutes=5)).isoformat(), 'end': (t + db.dt.timedelta(minutes=25)).isoformat()}])
        assert engine.guard(s, user, ask, 'frame', meet)[1] == 'in a meeting'
        assert engine.guard(s, user, ask.model_copy(update={'urgent': True}), 'frame', meet) == ('ask', '')
        for i in range(settings.max_unprompted_per_hour):
            s.add(db.Speech(user_id=user.id, at=db.now(), text=str(i), unprompted=True))
        s.flush()
        assert engine.guard(s, user, ask, 'frame', ctx)[1] == 'hourly limit'
        bogus = DecisionOut(outcome='ask', speech='q', task=TaskSpec(kind='wire_money', params={}), confidence=1)
        assert engine.guard(s, user, bogus, 'frame', ctx)[1] == 'unknown task'


def test_habit_is_promoted_after_three_yeses_and_undo_returns_it_to_asking(dev):
    with db.session() as s:
        s.add(db.Habit(id='hb_card', user_id='us_test', trigger='a business card', task_kind='save_contact')); s.commit()
    settings.max_unprompted_per_hour = 99
    for i, name in enumerate(['Ana Ruiz', 'Bo Chen', 'Cy Diaz']):
        say = dev.frame(f'A business card for {name}, Acme GmbH.')['say']
        got = dev.talk(['W: yes'], mark='reply', prompt_id=say['prompt_id'], wait=2 if i == 2 else 1)
    promote = got[-1]['say']
    assert rows(db.Prompt)[-1].kind == 'promote' and promote['expects_reply']
    dev.talk(['W: yes'], mark='reply', prompt_id=promote['prompt_id'], wait=1)
    assert rows(db.Habit)[0].promoted
    r = dev.frame('A business card for Di Evans, Acme GmbH.')            # acts first, then tells
    assert r['say'] and not r['say']['expects_reply'] and rows(db.Speech)[-1].text == 'I saved the contact.'
    assert [c['name'] for c in connectors.Fake.outbox if c['kind'] == 'contact'][-1] == 'Di Evans'
    dev.talk(['W: undo that'], mark='request', wait=1)
    assert connectors.Fake.outbox[-1]['kind'] == 'delete_contact' and not rows(db.Habit)[0].promoted
    assert dev.frame('A business card for Ed Fox, Acme GmbH.')['say']['expects_reply']


def test_sensitive_habit_needs_ten_yeses(dev):
    with db.session() as s:
        s.add(db.Habit(id='hb_bill', user_id='us_test', trigger='a bill', task_kind='expense_receipt', yes_streak=3, yes_total=3)); s.commit()
    say = dev.frame(BILL)['say']
    dev.talk(['W: yes'], mark='reply', prompt_id=say['prompt_id'], wait=1)
    assert all(p.kind != 'promote' for p in rows(db.Prompt)) and rows(db.Habit)[0].yes_streak == 4


def test_listening_keeps_text_and_speakers_and_no_sound(dev):
    dev.talk(['O: How was the trip?', 'W: Good, thanks.'], wait=0)
    u = rows(db.Utterance)
    assert [(x.speaker, x.text) for x in u] == [('other', 'How was the trip?'), ('wearer', 'Good, thanks.')]
    assert rows(db.Speech) == []
    with db.session() as s:      # no table has a column that could hold the sound
        counters = {'last_audio_seq', 'audio_seconds'}      # numbers about the sound, never the sound
        assert not any(('audio' in c.name or 'opus' in c.name) and c.name not in counters
                       for t in db.Base.metadata.tables.values() for c in t.columns)


def test_promise_heard_becomes_an_offer_after_a_pause(dev):
    settings.offer_pause_s = 3600
    dev.talk(["O: Can you share it?", "W: I'll send you the deck tomorrow."], wait=0)
    assert rows(db.Prompt)[0].state == 'held' and rows(db.Speech) == []          # people are still talking
    settings.offer_pause_s = 0
    assert worker.sweep()['released'] == 1
    assert rows(db.Speech)[0].text == 'Should I send the deck now?' and rows(db.Speech)[0].unprompted
    assert dev.frame(DESK)['say']['expects_reply']                                # delivered at the next contact


def test_request_is_answered(dev):
    t = db.now() + db.dt.timedelta(minutes=30)
    connectors.Fake.calendar = [{'title': 'Budget review', 'start': t.isoformat(), 'end': (t + db.dt.timedelta(hours=1)).isoformat()}]
    got = dev.talk(["W: what's my next meeting?"], mark='request', wait=1)
    assert got[-1]['say'] and rows(db.Speech)[-1].text.startswith('Your next meeting is Budget review')
    assert not rows(db.Speech)[-1].unprompted
    got = dev.talk(['W: what is the capital of Peru'], mark='request', wait=1)
    assert rows(db.Speech)[-1].text == "I don't know."


def test_stored_sound_upload(client, dev):
    frames = [b'W: what is this', ]
    blob = b''.join(struct.pack('>H', len(f)) + f for f in frames)
    dev.frame('A red bicycle leaning on a wall.', trigger='hold')
    meta = {'device_id': 'totem-01', 'seq': 1, 'trigger': 'hold', 'session_id': 's1', 'piece': 0, 'final': True, 'codec': 'opus-lp', 'link': 'wifi'}
    r = client.post('/v1/audio', data={'meta': json.dumps(meta)}, files={'audio': ('a.bin', blob)}, headers=AUTH)
    assert r.status_code == 200 and r.json()['say']
    assert rows(db.Speech)[-1].text == 'A red bicycle leaning on a wall.'


def test_mute_from_the_log_page(client, dev):
    assert client.post('/login', data={'password': 'wrong'}).status_code == 401
    assert client.post('/login', data={'password': 'open-sesame'}, follow_redirects=False).status_code == 303
    client.post('/log/mute', data={'on': '1'})
    r = dev.frame(BILL)
    assert r['config']['capture'] is False and r['say'] is None and rows(db.Frame) == [] and rows(db.Note) == []
    dev.talk(['W: secret'], wait=0)
    assert rows(db.Utterance) == []
    client.post('/log/mute', data={'on': '0'})
    assert dev.frame(BILL)['config']['capture'] is True


def test_log_page_timeline_undo_and_delete(client, dev):
    assert client.get('/log', follow_redirects=False).status_code == 303          # signed out
    client.post('/login', data={'password': 'open-sesame'})
    say = dev.frame('A poster for the summer party on 2027-06-12T18:00.')['say']
    dev.talk(['W: yes'], mark='reply', prompt_id=say['prompt_id'], wait=1)
    page = client.get('/log').text
    assert 'summer party' in page and 'add_calendar_event: done' in page and 'Undo' in page
    task = rows(db.Task)[0]
    client.post('/log/undo', data={'task_id': task.id})
    assert rows(db.Task)[0].status == 'undone' and connectors.Fake.outbox[-1]['kind'] == 'delete_event'
    client.post('/log/delete', data={'scope': 'entry', 'kind': 'note', 'id': rows(db.Note)[0].id})
    assert rows(db.Note) == []
    client.post('/log/delete', data={'scope': 'everything'})
    assert all(rows(m) == [] for m in (db.Decision, db.Speech, db.Task, db.Frame, db.Utterance, db.Audit))


def test_laptop_job_runs_only_on_request_and_reports(client, dev):
    client.post('/login', data={'password': 'open-sesame'})
    client.post('/log/apps', data={'apps': 'Finder, Keynote'})
    dev.talk(['W: export the sales deck as a PDF on my laptop'], mark='request', wait=1)
    assert rows(db.Speech)[-1].text.startswith('Your laptop is offline')
    with client.websocket_connect('/v1/agent', headers={'Authorization': 'Bearer laptok'}) as ag:
        dev.talk(['W: export the sales deck as a PDF on my laptop'], mark='request', wait=0)
        job = ag.receive_json()
        assert job['type'] == 'job' and job['target'] == 'laptop' and job['allowed_apps'] == ['Finder', 'Keynote']
        assert job['time_limit_s'] == 300 and 'send' in job['confirm_before']
        ag.send_json({'type': 'step', 'job_id': job['job_id'], 'action': 'Email the PDF to Sam.', 'status': 'needs_confirmation'})
        ag.send_json({'type': 'messages', 'source': 'whatsapp', 'items': [{'sender': 'Sam', 'text': 'see you at 6'}]})
        got = dev.talk(['W: yes'], mark='reply', wait=0)
        assert ag.receive_json() == {'type': 'confirm', 'job_id': job['job_id'], 'ok': True}
        ag.send_json({'type': 'step', 'job_id': job['job_id'], 'action': 'export', 'status': 'done', 'result': 'The PDF is on your desktop.'})
        ag.send_json({'type': 'messages', 'source': 'whatsapp', 'items': []})      # a round trip, so the step is handled
        ag.send_json({'type': 'observe', 'job_id': 'jb_none', 'has_screenshot': False})
        assert ag.receive_json()['type'] == 'stop'
    assert rows(db.Job)[-1].status == 'done' and rows(db.Speech)[-1].text == 'The PDF is on your desktop.'
    assert [m.text for m in rows(db.Message)] == ['see you at 6']
    assert any(a.reply == 'yes' and 'job step' in a.what for a in rows(db.Audit))


def test_job_action_rules():
    job = db.Job(allowed_apps=['Keynote'], confirm_before=['send'])
    assert tasks.guard_action(job, {'kind': 'password', 'action': 'type the password'})[0] == 'refuse'
    assert tasks.guard_action(job, {'kind': 'pay'})[0] == 'refuse'
    assert tasks.guard_action(job, {'kind': 'click', 'app': 'Mail'})[0] == 'refuse'
    assert tasks.guard_action(job, {'kind': 'delete', 'app': 'Keynote', 'action': 'Delete slide 3.'})[0] == 'confirm'
    assert tasks.guard_action(job, {'kind': 'click', 'app': 'Keynote'})[0] == 'ok'


def test_tokens_are_encrypted_at_rest():
    db.init('sqlite://')
    with db.session() as s:
        s.add(db.User(id='u1')); s.flush()
        connectors.store_tokens(s, 'u1', 'google', {'refresh_token': 'very-secret'})
        s.flush()
        assert b'very-secret' not in s.query(db.Account).one().token_enc
        assert connectors.load_tokens(s, 'u1', 'google') == {'refresh_token': 'very-secret'}


def test_firmware_offer_and_download(client, dev):
    os.makedirs(settings.firmware_dir, exist_ok=True)
    with open(os.path.join(settings.firmware_dir, '0.2.0.bin'), 'wb') as f: f.write(b'firmware-image')
    settings.latest_firmware = '0.2.0'
    ota = dev.frame(DESK)['ota']
    assert ota['version'] == '0.2.0' and len(ota['sha256']) == 64 and ota['url'].endswith('/v1/firmware/0.2.0')
    assert client.get('/v1/firmware/0.2.0', headers=AUTH).content == b'firmware-image'
    assert client.get('/v1/firmware/0.2.0').status_code == 401


def test_slow_decision_answers_with_recheck(client, dev, monkeypatch):
    import time
    from totem_server.models import stub
    real = stub.describe_frame
    monkeypatch.setattr(stub, 'describe_frame', lambda jpeg, usage: (time.sleep(0.6), real(jpeg, usage))[1])
    monkeypatch.setattr(settings, 'frame_deadline_s', 0.1)
    r = dev.frame(BILL)
    assert r['say'] is None and r['config']['recheck_s'] == settings.recheck_s
    time.sleep(1.0)
    assert dev.frame(DESK)['say']['expects_reply']            # the answer arrives at the next contact


def test_works_on_a_database_file_and_counts_model_calls(client, dev, tmp_path):
    """The in-memory test database shares one connection and hides write locks; a file does not."""
    db.init(f'sqlite:///{tmp_path}/totem.db')
    with db.session() as s:
        s.add(db.User(id='us_test', name='t')); s.flush(); s.add(db.Device(id='totem-01', user_id='us_test')); s.commit()
    r = dev.frame(BILL)
    assert r['say'] and r['say']['expects_reply']
    dev.talk(['W: Yes.'], mark='reply', prompt_id=r['say']['prompt_id'])
    assert [t.status for t in rows(db.Task)] == ['done']
    calls = {c.function for c in rows(db.ModelCall)}
    assert {'describe_frame', 'decide', 'speak'} <= calls
    assert worker.cost_report(1)
