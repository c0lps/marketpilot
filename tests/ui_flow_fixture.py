"""Isolated localhost-only flow UI fixture; never modifies production/cache.
Run: .venv/bin/python tests/ui_flow_fixture.py; inspect http://127.0.0.1:8794
All non-flow GET API reads are forwarded to the local service. No writes.
"""
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.request import build_opener,ProxyHandler
from urllib.error import HTTPError
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json,mimetypes
from marketpilot.analytics.flow import aggregate_flow
from marketpilot.models import envelope
from marketpilot.adapters.flow_history import period_flow
ROOT=Path(__file__).resolve().parents[1]/'frontend'/'dist'
NY=ZoneInfo('America/New_York');start=datetime(2026,10,2,9,30,tzinfo=NY)
rows=[]
for i in range(40):
    value=[5000,50000,400000,1500000][i%4];direction=1 if i%7<4 else -1
    rows.append(dict(time=(start+timedelta(minutes=i*10)).timestamp(),price=100,size=value/100,notional=value,direction=direction,bucket='small' if value<10000 else 'medium' if value<=200000 else 'large'))
data=aggregate_flow(rows);data.update(day='2026-10-02',ticker='NVDA',complete_session=True)
response=envelope(data,'Synthetic UI fixture / 非真实行情','test only',timestamp='2026-10-02T20:00:00+00:00')
data['views']={'day':dict(data),'week':period_flow([{'data':data}],{},['2026-09-28','2026-09-29','2026-09-30','2026-10-01','2026-10-02']),'month':period_flow([{'data':data}],{},['2026-10-01','2026-10-02'])}
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/flow/'):
            payload=json.dumps(response,allow_nan=False).encode();kind='application/json';status=200
        elif self.path.startswith('/api/'):
            try:
                with build_opener(ProxyHandler({})).open('http://127.0.0.1:8787'+self.path,timeout=30) as r:payload=r.read();kind=r.headers.get('Content-Type','application/json');status=r.status
            except Exception:payload=b'{}';kind='application/json';status=502
        else:
            relative=self.path.split('?')[0].lstrip('/') or 'index.html';path=(ROOT/relative).resolve()
            if not path.is_relative_to(ROOT) or not path.is_file():self.send_error(404);return
            payload=path.read_bytes();kind=mimetypes.guess_type(path)[0] or 'application/octet-stream';status=200
            if relative=='index.html':payload=payload.replace(b'<body>',b'<body><div role="status" style="background:#654318;color:#fff;padding:10px;text-align:center">SYNTHETIC UI FIXTURE - NOT REAL MONEY FLOW</div>')
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
    def log_message(self,*args):pass
print('Synthetic UI fixture on http://127.0.0.1:8794',flush=True)
server=ThreadingHTTPServer(('127.0.0.1',8794),Handler)
try:server.serve_forever()
except KeyboardInterrupt:pass
finally:server.server_close()
