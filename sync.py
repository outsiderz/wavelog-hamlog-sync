#!/usr/bin/env python3
"""One-way Wavelog to HAMLOG bridge, Python 3.10+ (Linux)."""
import argparse
import fcntl
import json
import os
import re
import socket
import uuid
import sys
import time
from pathlib import Path
from urllib import error, parse, request

VERSION = '0.1.1'
HAMLOG = 'https://hamlog.online/api/v2'
ALLOWED = set('''STATION_CALLSIGN CALL QSO_DATE TIME_ON QSO_DATE_OFF TIME_OFF
BAND FREQ MODE SUBMODE RST_SENT RST_RCVD NAME QTH GRIDSQUARE STATE CNTY CQZ
ITUZ IOTA COMMENT QSL_VIA PROP_MODE SAT_NAME CONTEST_ID STX SRX MY_GRIDSQUARE
MY_STATE MY_CNTY MY_NAME MY_CITY MY_COUNTRY MY_CQ_ZONE MY_ITU_ZONE'''.split())
TAG = re.compile(r'<([A-Z0-9_]+)(?::(\d+)(?::[^>]+)?)?>', re.I)


def decode_adif(value):
    header = re.search(r'<EOH>', value, re.I)
    if header:
        value = value[header.end():]
    result, record, pos = [], {}, 0
    while pos < len(value):
        tag = TAG.match(value, pos)
        if not tag:
            if value[pos].isspace():
                pos += 1
                continue
            raise ValueError('Malformed ADIF')
        name, length = tag.group(1).upper(), tag.group(2)
        pos = tag.end()
        if name == 'EOR':
            if not record:
                raise ValueError('Empty ADIF record')
            result.append(record)
            record = {}
            continue
        if length is None:
            raise ValueError('Missing field length')
        n = int(length)
        if pos + n > len(value):
            raise ValueError('Truncated ADIF field')
        field = value[pos:pos+n]
        pos += n
        if name in ALLOWED and field.strip():
            record[name] = field.strip()
    if record:
        raise ValueError('Missing EOR')
    return result


def encode_adif(record, callsign):
    record = dict(record)
    if not all(record.get(k) for k in ('CALL','QSO_DATE','TIME_ON','MODE')):
        raise ValueError('Required QSO field missing')
    if not (record.get('BAND') or record.get('FREQ')):
        raise ValueError('QSO needs BAND or FREQ')
    if record.get('STATION_CALLSIGN', callsign).upper() != callsign:
        raise ValueError('Station callsign mismatch')
    record['STATION_CALLSIGN'] = callsign
    for k in ('CALL','BAND','MODE','SUBMODE'):
        if k in record:
            record[k] = record[k].upper()
    return ''.join(f'<{k}:{len(v.encode("utf-8"))}>{v}' for k,v in record.items() if k in ALLOWED) + '<EOR>'


def save(path, data):
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


class ApiError(Exception):
    def __init__(self, status, code='', retry_after=0):
        self.status, self.code, self.retry_after = status, code, retry_after
        super().__init__(f'HTTP {status}')


class ReauthorizationRequired(RuntimeError):
    pass


class RefreshDeferred(RuntimeError):
    pass


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api(url, data=None, token=None, form=False):
    headers = {'Accept':'application/json','User-Agent':f'Wavelog-HAMLOG-Sync/{VERSION}'}
    body = None
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if data is not None:
        body = (parse.urlencode(data) if form else json.dumps(data)).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
    req = request.Request(url, data=body, headers=headers)
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=30) as resp:
            return json.load(resp)
    except error.HTTPError as exc:
        try:
            code = json.load(exc).get('error','')
        except (ValueError, AttributeError):
            code = ''
        try:
            retry = int(exc.headers.get('Retry-After','60'))
        except ValueError:
            retry = 300
        raise ApiError(exc.code, code, retry) from None


class Bridge:
    def __init__(self, directory):
        self.d = directory
        self.cfg = load(directory / 'config.json')
        self.station = int(self.cfg['station_id'])
        self.call = self.cfg['callsign'].upper()
        self.base = self.cfg['wavelog_url'].rstrip('/') + '/index.php/api'
        self.tokens = directory / 'tokens.json'
        self.pending = directory / 'refresh.pending'
        self.cursor = directory / 'cursor.json'
        self.backoff = directory / 'backoff.json'
        self.identity = {'station_id':self.station,'callsign':self.call,'wavelog_url':self.cfg['wavelog_url'].rstrip('/')}
        if parse.urlsplit(self.base).scheme not in ('http','https'):
            raise ValueError('Wavelog URL must be HTTP(S)')

    def store_tokens(self, tokens):
        if not tokens.get('access_token') or not tokens.get('refresh_token'):
            raise ValueError('Invalid OAuth response')
        tokens['obtained_at'] = time.time()
        save(self.tokens, tokens)

    def connect(self):
        d = api(HAMLOG+'/oauth/authorization', {'application_name':'Wavelog HAMLOG Sync','device_name':self.cfg.get('device_name','Linux bridge'),'scope':'qsos:read qsos:write'}, form=True)
        print('Open:', d['verification_uri'], '\nCode:', d['user_code'], flush=True)
        interval = max(1, int(d['interval']))
        deadline = time.monotonic() + int(d['expires_in'])
        while time.monotonic()+interval < deadline:
            time.sleep(interval)
            try:
                tokens = api(HAMLOG+'/oauth/token', {'grant_type':'urn:ietf:params:oauth:grant-type:device_code','device_code':d['device_code']}, form=True)
            except ApiError as exc:
                if exc.code == 'authorization_pending':
                    continue
                if exc.code == 'slow_down':
                    interval = max(interval+5, exc.retry_after)
                    continue
                raise
            info = api(HAMLOG+'/connection', token=tokens['access_token'])
            if self.call not in info['station_callsigns'] or not {'qsos:read','qsos:write'} <= set(info['permissions']):
                raise ValueError('Connection missing configured station or permissions')
            self.store_tokens(tokens)
            self.pending.unlink(missing_ok=True)
            print('Connected successfully')
            return
        raise RuntimeError('Device code expired; connect again')

    def access(self):
        t = load(self.tokens)
        if self.pending.exists():
            pending = load(self.pending)
            attempt = pending.get('attempt')
            if attempt and t.get('refresh_attempt') == attempt:
                # The replacement token was persisted before the process stopped.
                self.pending.unlink()
                print('Recovered completed OAuth refresh', flush=True)
            else:
                raise ReauthorizationRequired('OAuth refresh outcome uncertain; run connect')
        if time.time() < t.get('obtained_at',self.tokens.stat().st_mtime) + int(t['expires_in']) - 300:
            return t['access_token']
        attempt = uuid.uuid4().hex
        save(self.pending, {'started':time.time(), 'attempt':attempt})
        try:
            new = api(HAMLOG+'/oauth/token', {'grant_type':'refresh_token','refresh_token':t['refresh_token']}, form=True)
        except error.URLError as exc:
            # DNS lookup failure or refused TCP connection means no HTTP request
            # reached the token endpoint. Other transport failures are ambiguous.
            if isinstance(exc.reason, (socket.gaierror, ConnectionRefusedError)):
                save(self.backoff, {'until':time.time()+300})
                self.pending.unlink()
                raise RefreshDeferred('OAuth connection failed before request; retry in 300s') from None
            raise
        new['refresh_attempt'] = attempt
        self.store_tokens(new)
        self.pending.unlink()
        print('OAuth token refreshed', flush=True)
        return new['access_token']

    def notify_reauthorization(self):
        # Opt-in, local secret file. Do not log request URLs or response bodies.
        if not self.pending.exists() or not (self.d/'telegram.json').is_file():
            return
        try:
            pending = load(self.pending)
            if pending.get('notified') or time.time() < pending.get('notify_after', 0):
                return
            pending['notify_after'] = time.time()+3600
            save(self.pending, pending)
            cfg = load(self.d/'telegram.json')
            token = cfg['bot_token']
            if not isinstance(token, str) or not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token):
                raise ValueError('Invalid bot token')
            result = api('https://api.telegram.org/bot'+token+'/sendMessage', {
                'chat_id':cfg['chat_id'],
                'text':f'Wavelog HAMLOG Sync ({self.call}): OAuth reauthorization required. Run sync.py connect.'
            })
            if result.get('ok') is not True:
                raise RuntimeError('Telegram delivery rejected')
            pending['notified'] = True
            save(self.pending, pending)
        except Exception:
            print('Telegram notification failed (details suppressed)', file=sys.stderr, flush=True)

    def sync(self):
        if self.backoff.exists() and time.time() < load(self.backoff)['until']:
            return
        old = load(self.cursor) if self.cursor.exists() else {'last_id':0, 'identity':self.identity}
        if old.get('identity') != self.identity:
            raise ValueError('Cursor belongs to a different station; use a separate state directory')
        cursor = int(old['last_id'])
        token = self.access()
        result = api(self.base+'/get_contacts_adif', {'key':(self.d/'wavelog.key').read_text().strip(),'station_id':self.station,'fetchfromid':cursor,'limit':50})
        count = int(result.get('exported_qsos',-1))
        if count == 0:
            if result.get('status') not in ('successful','success'):
                raise RuntimeError('Unexpected empty Wavelog response')
            print(f'No new QSO; cursor={cursor}')
            return
        if result.get('status') != 'successful' or not 1 <= count <= 50:
            raise RuntimeError('Wavelog export unsuccessful')
        records = decode_adif(result['adif'])
        last_id = int(result['lastfetchedid'])
        if len(records) != count or last_id <= cursor:
            raise RuntimeError('Invalid Wavelog page')
        for record in records:
            response = api(HAMLOG+'/qsos?'+parse.urlencode({'station_callsign':self.call}), {'adif':encode_adif(record,self.call)}, token=token)
            items = response.get('results',[])
            if (response.get('saved') != 1 or len(items) != 1 or items[0].get('status') != 'saved' or items[0].get('synchronization') != 'complete' or not items[0].get('qso_id')):
                raise RuntimeError('HAMLOG did not fully save QSO; cursor unchanged')
        save(self.cursor, {'last_id':last_id,'identity':self.identity})
        print(f'Sync completed: {count} QSO; cursor={last_id}', flush=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, default=Path(os.environ.get('SYNC_STATE','/var/lib/wavelog-hamlog-sync')))
    parser.add_argument('command', choices=['connect','once','run'])
    args = parser.parse_args()
    args.state.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (args.state/'sync.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        bridge = Bridge(args.state)
        if args.command == 'connect':
            bridge.connect()
            return
        while True:
            try:
                bridge.sync()
            except ApiError as exc:
                if exc.status in (429,503) and not bridge.pending.exists():
                    save(bridge.backoff, {'until':time.time()+max(60,exc.retry_after)})
                print(f'Sync failed: HTTP {exc.status}',file=sys.stderr,flush=True)
                if bridge.pending.exists():
                    print('OAuth refresh outcome uncertain; reauthorize using connect',file=sys.stderr,flush=True)
                    bridge.notify_reauthorization()
                if args.command == 'once':
                    raise SystemExit(1)
            except RefreshDeferred as exc:
                print(str(exc),file=sys.stderr,flush=True)
                if args.command == 'once':
                    raise SystemExit(1)
            except Exception as exc:
                # Avoid printing arbitrary exception payloads that may contain credentials.
                print('Sync failed: '+type(exc).__name__,file=sys.stderr,flush=True)
                if bridge.pending.exists():
                    print('OAuth refresh outcome uncertain; reauthorize using connect',file=sys.stderr,flush=True)
                    bridge.notify_reauthorization()
                if args.command == 'once':
                    raise SystemExit(1)
            if args.command == 'once':
                return
            time.sleep(max(15,int(bridge.cfg.get('interval',60))))


if __name__ == '__main__':
    main()
