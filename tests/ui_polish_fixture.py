"""Isolated failure-state UI validation. GET-only, no paid research or writes.
Run .venv/bin/python tests/ui_polish_fixture.py, visit 127.0.0.1:8796.
"""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.request import build_opener,ProxyHandler
import json,mimetypes
ROOT=Path(__file__).resolve().parents[1]/'frontend/dist'
class Handler(BaseHTTPRequestHandler):
    map_requests=0
    def do_GET(self):
        if self.path=='/maps/world-land.json':
            Handler.map_requests+=1
            if Handler.map_requests==1:self.send_error(503);return
        if self.path.startswith('/api/tasks/fixture-unavailable'):
            data=json.dumps({'detail':'验证任务不存在'}).encode();kind='application/json';status=404
        elif self.path.startswith('/api/'):
            try:
                with build_opener(ProxyHandler({})).open('http://127.0.0.1:8787'+self.path,timeout=40) as r:data=r.read();kind=r.headers.get('Content-Type','application/json');status=r.status
            except Exception:data=b'{}';kind='application/json';status=502
        else:
            relative=self.path.split('?')[0].lstrip('/') or 'index.html';file=(ROOT/relative).resolve()
            if not file.is_relative_to(ROOT) or not file.is_file():self.send_error(404);return
            data=file.read_bytes();kind=mimetypes.guess_type(file)[0] or 'application/octet-stream';status=200
            if relative=='index.html':data=data.replace(b'<body>',b'<body><div role="status" style="background:#654318;color:white;text-align:center;padding:8px">ISOLATED FAILURE TEST - NOT PRODUCTION</div><script>localStorage.setItem("marketpilot-active-research","fixture-unavailable")</script>')
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def log_message(self,*args):pass
if __name__=='__main__':
    server=ThreadingHTTPServer(('127.0.0.1',8796),Handler)
    print('Isolated GET-only fixture: http://127.0.0.1:8796',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
