"""Isolated quote-only Futu SDK worker. No accounts, trades or unlock calls."""
import argparse,contextlib,json,logging,math,os,socket

def clean(value):
    if isinstance(value,dict):return {k:clean(v) for k,v in value.items()}
    if isinstance(value,list):return [clean(v) for v in value]
    if isinstance(value,float) and not math.isfinite(value):return None
    return value

def error_kind(message):
    text=str(message).lower()
    if any(t in text for t in ('permission','权限','entitlement','购买','行情卡')):return 'permission_denied'
    if any(t in text for t in ('login','登录','登陆')):return 'login_required'
    return 'provider_error'

def run(symbol,port):
    if not symbol.replace('.','').replace('-','').isalnum():return {'status':'unavailable','reason_code':'invalid_symbol'}
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=1):pass
    except OSError:return {'status':'unavailable','reason_code':'opend_not_running'}
    with open(os.devnull,'w') as quiet,contextlib.redirect_stdout(quiet):
        from futu import OpenQuoteContext,RET_OK,PeriodType
        logging.getLogger('FTFileLog').disabled=True;logging.getLogger('FTConsoleLog').disabled=True
        context=OpenQuoteContext(host='127.0.0.1',port=port)
        context.set_sync_query_connect_timeout(5)
        try:
            result={'distribution':None,'flows':{},'errors':{}}
            ret,dist=context.get_capital_distribution('US.'+symbol)
            if ret==RET_OK:result['distribution']=clean(json.loads(dist.to_json(orient='records')))
            else:result['errors']['distribution']=error_kind(dist)
            for key,period in [('intraday',PeriodType.INTRADAY),('day',PeriodType.DAY),('week',PeriodType.WEEK),('month',PeriodType.MONTH)]:
                ret,rows=context.get_capital_flow('US.'+symbol,period_type=period)
                if ret==RET_OK:result['flows'][key]=clean(json.loads(rows.to_json(orient='records')))
                else:result['errors'][key]=error_kind(rows)
            result['status']='ok' if result['distribution'] and result['flows'].get('intraday') else 'partial' if result['distribution'] or any(result['flows'].values()) else 'unavailable'
            return result
        finally:context.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('symbol');parser.add_argument('--port',type=int,default=11111);args=parser.parse_args()
    try:payload=run(args.symbol,args.port)
    except Exception:payload={'status':'unavailable','reason_code':'sdk_error'}
    print(json.dumps(payload,ensure_ascii=False,allow_nan=False))
