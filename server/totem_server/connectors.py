"""The wearer's accounts: Gmail, Google Calendar, Google Contacts and Slack.

TOTEM_CONNECTORS=fake records what would have been sent (tests, the simulator, first runs).
TOTEM_CONNECTORS=live uses the tokens stored by the sign-ins on the log page.
The live calls are written from Google's and Slack's public REST documentation and have NOT been
run against real accounts yet: that needs the owner's app credentials."""
import base64
import datetime as dt
import json
from email.message import EmailMessage

from cryptography.fernet import Fernet

from . import db
from .config import settings

GOOGLE_SCOPES = ['https://www.googleapis.com/auth/gmail.send',        # expense_receipt, send_email
                 'https://www.googleapis.com/auth/gmail.readonly',    # recent email as context
                 'https://www.googleapis.com/auth/calendar.events',   # events and reminders, read and write
                 'https://www.googleapis.com/auth/contacts']          # save_contact and its undo
SLACK_USER_SCOPES = ['chat:write', 'search:read']                      # post as the wearer; recent messages as context


def _fernet():
    if not settings.token_key: raise RuntimeError('TOTEM_TOKEN_KEY is not set; stored tokens cannot be read')
    return Fernet(settings.token_key.encode())


def store_tokens(s, user_id, provider, tokens, scopes='', label=''):
    for a in s.query(db.Account).filter_by(user_id=user_id, provider=provider): s.delete(a)
    s.add(db.Account(user_id=user_id, provider=provider, token_enc=_fernet().encrypt(json.dumps(tokens).encode()),
                     scopes=scopes, label=label))


def load_tokens(s, user_id, provider):
    a = s.query(db.Account).filter_by(user_id=user_id, provider=provider).first()
    return json.loads(_fernet().decrypt(a.token_enc)) if a else None


class NotConnected(RuntimeError):
    pass


class Fake:
    """Keeps everything in memory. `outbox` is what the tests read."""
    outbox = []
    calendar = []       # [{"title", "start", "end"}] ISO strings, UTC
    email = []          # [{"from", "subject", "snippet"}]
    slack = []          # [{"user", "text"}]
    _n = 0

    def __init__(self, s=None, user_id=None): pass

    @classmethod
    def reset(cls):
        cls.outbox, cls.calendar, cls.email, cls.slack, cls._n = [], [], [], [], 0

    def _rec(self, kind, **kw):
        Fake._n += 1
        rec = {'kind': kind, 'id': f'fake{Fake._n}', **kw}
        Fake.outbox.append(rec)
        return rec

    def send_email(self, to, subject, body, attachment=None):
        return {'id': self._rec('email', to=to, subject=subject, body=body,
                                attachment=(attachment[0], len(attachment[1])) if attachment else None)['id']}

    def create_event(self, title, start, end=None, location='', reminder=False):
        return {'id': self._rec('event', title=title, start=start, end=end, location=location, reminder=reminder)['id']}

    def delete_event(self, id): self._rec('delete_event', target=id)

    def create_contact(self, fields): return {'id': self._rec('contact', **fields)['id']}

    def delete_contact(self, id): self._rec('delete_contact', target=id)

    def slack_post(self, channel, text):
        r = self._rec('slack', channel=channel, text=text)
        return {'channel': channel, 'ts': r['id']}

    def slack_delete(self, channel, ts): self._rec('delete_slack', channel=channel, target=ts)

    def calendar_events(self, hours): return list(Fake.calendar)

    def recent_email(self, terms): return [m for m in Fake.email if any(t.lower() in json.dumps(m).lower() for t in terms)]

    def recent_slack(self, terms): return [m for m in Fake.slack if any(t.lower() in json.dumps(m).lower() for t in terms)]


class Live:
    def __init__(self, s, user_id):
        self.s, self.user_id = s, user_id
        self._g = None

    # ---- Google ----
    def _google(self):
        import httpx
        if self._g: return self._g
        tok = load_tokens(self.s, self.user_id, 'google')
        if not tok: raise NotConnected('Google is not connected')
        r = httpx.post('https://oauth2.googleapis.com/token', data={
            'client_id': settings.google_client_id, 'client_secret': settings.google_client_secret,
            'refresh_token': tok['refresh_token'], 'grant_type': 'refresh_token'}, timeout=15)
        r.raise_for_status()
        self._g = httpx.Client(headers={'Authorization': 'Bearer ' + r.json()['access_token']}, timeout=20)
        return self._g

    def _gj(self, method, url, **kw):
        r = self._google().request(method, url, **kw)
        r.raise_for_status()
        return r.json() if r.content else {}

    def send_email(self, to, subject, body, attachment=None):
        m = EmailMessage()
        m['To'], m['Subject'] = to, subject
        m.set_content(body or ' ')
        if attachment: m.add_attachment(attachment[1], maintype='image', subtype='jpeg', filename=attachment[0])
        raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
        return {'id': self._gj('POST', 'https://gmail.googleapis.com/gmail/v1/users/me/messages/send', json={'raw': raw})['id']}

    def create_event(self, title, start, end=None, location='', reminder=False):
        st = dt.datetime.fromisoformat(start)
        en = dt.datetime.fromisoformat(end) if end else st + (dt.timedelta(minutes=15) if reminder else dt.timedelta(hours=1))
        body = {'summary': title, 'location': location, 'start': {'dateTime': _rfc(st)}, 'end': {'dateTime': _rfc(en)}}
        if reminder: body['reminders'] = {'useDefault': False, 'overrides': [{'method': 'popup', 'minutes': 0}]}
        return {'id': self._gj('POST', 'https://www.googleapis.com/calendar/v3/calendars/primary/events', json=body)['id']}

    def delete_event(self, id):
        self._gj('DELETE', f'https://www.googleapis.com/calendar/v3/calendars/primary/events/{id}')

    def create_contact(self, f):
        body = {'names': [{'unstructuredName': f.get('name', '')}]}
        if f.get('email'): body['emailAddresses'] = [{'value': f['email']}]
        if f.get('phone'): body['phoneNumbers'] = [{'value': f['phone']}]
        if f.get('company'): body['organizations'] = [{'name': f['company']}]
        return {'id': self._gj('POST', 'https://people.googleapis.com/v1/people:createContact', json=body)['resourceName']}

    def delete_contact(self, id):
        self._gj('DELETE', f'https://people.googleapis.com/v1/{id}:deleteContact')

    def calendar_events(self, hours):
        t = dt.datetime.now(dt.timezone.utc)
        d = self._gj('GET', 'https://www.googleapis.com/calendar/v3/calendars/primary/events', params={
            'timeMin': (t - dt.timedelta(hours=hours)).isoformat(), 'timeMax': (t + dt.timedelta(hours=hours)).isoformat(),
            'singleEvents': 'true', 'orderBy': 'startTime', 'maxResults': 10})
        return [{'title': e.get('summary', ''), 'start': e['start'].get('dateTime', e['start'].get('date', '')),
                 'end': e['end'].get('dateTime', e['end'].get('date', ''))} for e in d.get('items', [])]

    def recent_email(self, terms):
        if not terms: return []
        q = '(' + ' OR '.join(f'"{t}"' for t in terms[:6]) + ') newer_than:7d'
        ids = self._gj('GET', 'https://gmail.googleapis.com/gmail/v1/users/me/messages', params={'q': q, 'maxResults': 5})
        out = []
        for m in ids.get('messages', []):
            d = self._gj('GET', f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{m['id']}",
                         params={'format': 'metadata', 'metadataHeaders': ['From', 'Subject']})
            h = {x['name']: x['value'] for x in d.get('payload', {}).get('headers', [])}
            out.append({'from': h.get('From', ''), 'subject': h.get('Subject', ''), 'snippet': d.get('snippet', '')})
        return out

    # ---- Slack ----
    def _slack(self, method, **data):
        import httpx
        tok = load_tokens(self.s, self.user_id, 'slack')
        if not tok: raise NotConnected('Slack is not connected')
        r = httpx.post(f'https://slack.com/api/{method}', data=data, timeout=15,
                       headers={'Authorization': 'Bearer ' + tok['access_token']})
        d = r.json()
        if not d.get('ok'): raise RuntimeError(f"Slack {method}: {d.get('error')}")
        return d

    def slack_post(self, channel, text):
        d = self._slack('chat.postMessage', channel=channel, text=text)
        return {'channel': d['channel'], 'ts': d['ts']}

    def slack_delete(self, channel, ts): self._slack('chat.delete', channel=channel, ts=ts)

    def recent_slack(self, terms):
        if not terms: return []
        d = self._slack('search.messages', query=' OR '.join(terms[:6]), count=5, sort='timestamp')
        return [{'user': m.get('username', ''), 'text': m.get('text', '')} for m in d.get('messages', {}).get('matches', [])]


def _rfc(t):
    return (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).isoformat()


def get(s, user_id):
    return Live(s, user_id) if settings.connectors == 'live' else Fake(s, user_id)
