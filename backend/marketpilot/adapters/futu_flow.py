"""Official Futu OpenD quote-only adapter; SDK runs in an isolated subprocess."""
import asyncio,json,math,os,socket
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from ..config import ROOT,setting
from ..models import envelope,ticker
NY=ZoneInfo('America/New_York')
BUCKETS={'extra_large':'super','large':'big','medium':'mid','small':'small'}
REASONS={'opend_not_running':'富途 OpenD 行情服务未就绪。请在已打开的 OpenD 中登录现有富途账号（127.0.0.1:11111）。','runtime_missing':'富途只读 SDK 环境未安装。','login_required':'OpenD 需要登录富途账号后才能获取资金数据。','permission_denied':'该账号的 OpenAPI 资金行情权限不足，请在 OpenD 核对；未购买行情卡。','provider_error':'OpenD 已连接，但暂未取得该股票的资金数据。','sdk_error':'富途 SDK 连接未完成，请检查 OpenD 登录状态。','timeout':'OpenD 行情请求超时，请检查登录状态和连接。'}

def number(v):return float(v) if isinstance(v,(int,float)) and math.isfinite(v) else None

def stamp(text):
    if not text or text=='N/A':return None
    try:
        dt=datetime.fromisoformat(str(text));return dt.replace(tzinfo=NY) if dt.tzinfo is None else dt.astimezone(NY)
    except ValueError:return None

def curve(rows):
    points={}
    for row in rows:
        dt=stamp(row.get('capital_flow_item_time'));net=number(row.get('in_flow'))
        if dt is None or net is None:continue
        points[int(dt.timestamp())]={'time':int(dt.timestamp()),'net':net,**{k:number(row.get(f'{"sml" if short=="small" else short}_in_flow')) for k,short in BUCKETS.items()}}
    return [p for _,p in sorted(points.items())]

def normalize(symbol,payload):
    data={'ticker':symbol,'distribution':{},'buckets':{},'net':None,'curve':curve(payload.get('flows',{}).get('intraday',[])),'unit':'USD','method':'Futu provider-native capital distribution and flow; regular session only','provider_native':True,'complete_session':False,'bucket_thresholds':None,'coverage':{'scope':'regular trading hours only','institution_identity':False},'errors':payload.get('errors',{})}
    dist=(payload.get('distribution') or [{}])[0];dt=stamp(dist.get('update_time'))
    for key,short in BUCKETS.items():
        buy=number(dist.get('capital_in_'+short));sell=number(dist.get('capital_out_'+short))
        if buy is not None and sell is not None:data['distribution'][key]={'buy':buy,'sell':sell,'unknown':None}
    if len(data['distribution'])==4:data['net']=sum(v['buy']-v['sell'] for v in data['distribution'].values())
    data['day']=dt.date().isoformat() if dt else None
    times=[stamp(row.get('last_valid_time')) for row in payload.get('flows',{}).get('intraday',[])];times=[t for t in times if t]
    data['curve_timestamp']=max(times).astimezone(timezone.utc).isoformat() if times else None
    data['views']={key:{'ticker':symbol,'distribution':{},'net':None,'curve':curve(payload.get('flows',{}).get(key,[])),'unit':'USD','curve_semantics':'provider period net inflow, not cumulative across periods','provider_native':True,'complete_session':False,'day':data['day']} for key in ('day','week','month')}
    status='ok' if len(data['distribution'])==4 and data['curve'] else 'partial' if data['distribution'] or data['curve'] or any(v['curve'] for v in data['views'].values()) else 'unavailable'
    if status=='unavailable':
        kind=payload.get('reason_code') or next(iter(payload.get('errors',{}).values()),'provider_error');data.update(reason_code=kind,reason=REASONS.get(kind,REASONS['provider_error']))
    result=envelope(data,'Futu OpenD official quote API','provider entitlement and update delay unverified',status,dt.astimezone(timezone.utc).isoformat() if dt else data['curve_timestamp'])
    # The envelope fallback is retrieval time, never a made-up source time.
    if dt is None and not data['curve_timestamp']:result['timestamp']=None
    return result

class FutuFlowAdapter:
    async def money_flow(self,symbol):
        symbol=ticker(symbol);runtime=ROOT/'data/futu-runtime/.venv/bin/python';port=int(setting('FUTU_OPEND_PORT','11111'))
        if not runtime.exists():return normalize(symbol,{'reason_code':'runtime_missing'})
        def available():
            try:
                with socket.create_connection(('127.0.0.1',port),timeout=.5):return True
            except OSError:return False
        if not await asyncio.to_thread(available):return normalize(symbol,{'reason_code':'opend_not_running'})
        environment={k:os.environ[k] for k in ('HOME','PATH','LANG','TMPDIR') if k in os.environ}
        process=await asyncio.create_subprocess_exec(str(runtime),str(ROOT/'scripts/futu_quote_worker.py'),symbol,'--port',str(port),stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,env=environment,cwd=ROOT/'data/futu-runtime')
        try:
            out,_=await asyncio.wait_for(process.communicate(),45)
            payload=json.loads(out.decode()) if process.returncode==0 else {'reason_code':'sdk_error'}
        except asyncio.TimeoutError:
            process.kill();await process.communicate();payload={'reason_code':'timeout'}
        except asyncio.CancelledError:
            process.kill();await process.communicate();raise
        except (ValueError,UnicodeError):payload={'reason_code':'sdk_error'}
        return normalize(symbol,payload)
