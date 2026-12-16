#!/usr/bin/env python3
"""Start/status/stop MarketPilot local service without touching upstream Vibe."""
import argparse,json,os,signal,subprocess,sys,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data';PID=DATA/'server.pid'
def status():
 try:
  opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
  with opener.open('http://127.0.0.1:8787/api/health',timeout=6) as r:return json.load(r)
 except Exception:return None

def main():
 parser=argparse.ArgumentParser();parser.add_argument('action',choices=['start','status','stop']);a=parser.parse_args()
 if a.action=='status':
  result=status();print(json.dumps(result or {'status':'stopped'},ensure_ascii=False));return 0 if result else 1
 if a.action=='start':
  if status():print('MarketPilot already running: http://127.0.0.1:8787');return 0
  if not (ROOT/'frontend/dist/index.html').exists():raise SystemExit('Run npm --prefix frontend run build in the project first')
  DATA.mkdir(exist_ok=True);logs=ROOT/'logs';logs.mkdir(exist_ok=True)
  with (logs/'server.log').open('ab') as log:
   process=subprocess.Popen([str(ROOT/'.venv/bin/python'),'-m','uvicorn','marketpilot.app:app','--host','127.0.0.1','--port','8787','--no-access-log'],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
  PID.write_text(str(process.pid))
  for _ in range(30):
   if status():
    print('MarketPilot started: http://127.0.0.1:8787 (keep this terminal open; Ctrl+C to stop)',flush=True)
    try:return process.wait()
    except KeyboardInterrupt:
     process.terminate();return process.wait(timeout=20)
   if process.poll() is not None:raise SystemExit('Startup failed. Inspect project logs/server.log locally.')
   time.sleep(.5)
  raise SystemExit('Startup not ready; inspect project logs/server.log')
 if not PID.exists():raise SystemExit('No managed PID; service may have been started in another terminal. Stop it there.')
 pid=int(PID.read_text());command=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True).stdout
 if '-m uvicorn marketpilot.app:app' not in command:raise SystemExit('PID no longer belongs to MarketPilot; refusing to stop another process')
 os.kill(pid,signal.SIGTERM);print('Stop requested for managed MarketPilot process')
if __name__=='__main__':sys.exit(main())
