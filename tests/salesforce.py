#!/usr/bin/env python3
"""The actions package against a stand-in Salesforce org, in both modes.

A small HTTP server answers the parts of Salesforce's REST API the
connector uses: an sObject read (its fields, `attributes` and
`LastModifiedDate`), a PATCH that honours `If-Unmodified-Since` (412 where
the record changed after that second) and refuses a second record with the
same idempotency key (the unique external ID field), a SOQL query by that
key, a bearer token, and `Sforce-Limit-Info` on every answer. Three test
hooks change a record behind the connector's back, make the next PATCH
apply and then close the connection unanswered, and count a record's
writes. tests/salesforce/run.co runs against a fresh org under `crow run
-i` and compiled; both must print the expected lines. Standard library only.

Usage: python3 tests/salesforce.py [path to crow]   (exits 1 on any failure)"""
import email.utils
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES = os.path.join(os.path.dirname(HERE), 'packages')
MAGPIE = os.path.abspath(os.environ.get('MAGPIE', os.path.join(os.path.dirname(HERE), '..', 'magpie')))
CROW = os.path.abspath(shutil.which(sys.argv[1] if len(sys.argv) > 1 else 'crow') or sys.argv[1])
TOKEN = 'test-token'
BASE = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)

EXPECTED = """preview: OwnerId "005000000000OLD" -> "005000000000ADA"
preview: Status "New" -> "Working"
written: verified at version 1797674401000
executed again: verified
changed after its preview: failed: conflict: record 00Q000000000002 changed since it was previewed
answer lost: verified, writes the org saw: 1
a refused token: 401: Salesforce refused the read: [{"errorCode":"INVALID_SESSION_ID","message":"Session expired or invalid"}]
api use: api-usage=14/15000
"""


class Org:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.clock = 0
        self.calls = 0
        self.lose_next = False
        self.records = {}
        self.writes = {}
        for i in (1, 2, 3):
            rid = f'00Q00000000000{i}'
            self.records[rid] = {'Id': rid, 'OwnerId': '005000000000OLD', 'Status': 'New', 'Company': f'Company {i}',
                                 'Raven_Key__c': None, 'modified': BASE}
            self.writes[rid] = 0

    def tick(self):
        self.clock += 1
        return BASE + timedelta(seconds=self.clock)


ORG = Org()


def sf_date(t):
    return t.strftime('%Y-%m-%dT%H:%M:%S.000+0000')


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def answer(self, status, body=None):
        data = b'' if body is None else json.dumps(body, separators=(',', ':')).encode()
        self.send_response(status)
        with ORG.lock:
            ORG.calls += 1
            calls = ORG.calls
        self.send_header('Sforce-Limit-Info', f'api-usage={calls}/15000')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        if self.headers.get('Authorization') != f'Bearer {TOKEN}':
            self.answer(401, [{'errorCode': 'INVALID_SESSION_ID', 'message': 'Session expired or invalid'}])
            return False
        return True

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(n) or b'{}')

    def record_of(self):
        m = re.match(r'^/services/data/v\d+\.\d+/sobjects/Lead/([^/?]+)$', self.path)
        return m.group(1) if m else None

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path.startswith('/test/writes/'):
            rid = u.path.rsplit('/', 1)[1]
            data = str(ORG.writes.get(rid, 0)).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if not self.authorized():
            return
        if re.match(r'^/services/data/v\d+\.\d+/query$', u.path):
            q = urllib.parse.parse_qs(u.query).get('q', [''])[0]
            m = re.match(r"^SELECT Id FROM Lead WHERE Raven_Key__c = '((?:[^'\\]|\\.)*)'$", q)
            if not m:
                self.answer(400, [{'errorCode': 'MALFORMED_QUERY', 'message': q}])
                return
            key = m.group(1)
            with ORG.lock:
                found = [{'attributes': {'type': 'Lead'}, 'Id': r['Id']} for r in ORG.records.values() if r['Raven_Key__c'] == key]
            self.answer(200, {'totalSize': len(found), 'done': True, 'records': found})
            return
        rid = self.record_of()
        with ORG.lock:
            r = ORG.records.get(rid)
            if r is None:
                shown = None
            else:
                shown = {'attributes': {'type': 'Lead', 'url': self.path}}
                shown.update({k: v for k, v in r.items() if k != 'modified'})
                shown['LastModifiedDate'] = sf_date(r['modified'])
        if shown is None:
            self.answer(404, [{'errorCode': 'NOT_FOUND', 'message': 'The requested resource does not exist'}])
        else:
            self.answer(200, shown)

    def do_POST(self):
        self.body()
        if self.path == '/test/lose':
            ORG.lose_next = True
        elif self.path.startswith('/test/bump/'):
            rid = self.path.rsplit('/', 1)[1]
            with ORG.lock:
                ORG.records[rid]['Company'] = 'Renamed'
                ORG.records[rid]['modified'] = ORG.tick() + timedelta(seconds=30)
        self.send_response(200)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_PATCH(self):
        if not self.authorized():
            return
        rid = self.record_of()
        change = self.body()
        with ORG.lock:
            r = ORG.records.get(rid)
            if r is None:
                status, body = 404, [{'errorCode': 'NOT_FOUND', 'message': 'no such record'}]
            else:
                since = self.headers.get('If-Unmodified-Since')
                key = change.get('Raven_Key__c')
                taken = key is not None and any(o['Raven_Key__c'] == key for o in ORG.records.values() if o['Id'] != rid)
                if since and r['modified'].replace(microsecond=0) > email.utils.parsedate_to_datetime(since):
                    status, body = 412, [{'errorCode': 'PRECONDITION_FAILED', 'message': 'The record changed'}]
                elif taken:
                    status, body = 400, [{'errorCode': 'DUPLICATE_VALUE', 'message': 'duplicate value found: Raven_Key__c'}]
                else:
                    r.update(change)
                    r['modified'] = ORG.tick()
                    ORG.writes[rid] += 1
                    status, body = 204, None
            lose = ORG.lose_next and status == 204
            ORG.lose_next = False
        if lose:
            # the write is made, and the answer never comes
            self.close_connection = True
            self.connection.shutdown(2)
            return
        self.answer(status, body)


def main():
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_address[1]}'
    work = tempfile.mkdtemp(prefix='raven-salesforce-')
    os.makedirs(os.path.join(work, 'crow_modules'))
    for name in ('actions', 'flow', 'journal', 'llm', 'routing'):
        os.symlink(os.path.join(PACKAGES, name), os.path.join(work, 'crow_modules', name))
    os.symlink(os.path.join(MAGPIE, 'packages', 'magpie'), os.path.join(work, 'crow_modules', 'magpie'))
    shutil.copy(os.path.join(HERE, 'salesforce', 'run.co'), os.path.join(work, 'run.co'))
    env = dict(os.environ, SF_URL=url, SF_TOKEN=TOKEN, SF_WRONG='expired')
    failed = False
    modes = (('interpreted', ['run', '-i', 'run.co']), ('compiled', ['run', 'run.co']))
    if os.environ.get('RAVEN_SF_ONLY') == 'interpreted':
        modes = modes[:1]
    for mode, args in modes:
        ORG.reset()
        p = subprocess.run([CROW] + args, cwd=work, env=env, capture_output=True, text=True, timeout=1200)
        if p.returncode != 0 or p.stdout != EXPECTED:
            failed = True
            print(f'  FAIL  salesforce ({mode})')
            print(p.stdout)
            print(p.stderr[-3000:])
        else:
            print(f'  ok    salesforce ({mode})')
    server.shutdown()
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
