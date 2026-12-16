"""Small quote-only options capability probe. Run with isolated Futu runtime."""
import contextlib,json,logging,os
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
with open(os.devnull,'w') as quiet,contextlib.redirect_stdout(quiet):
    from futu import OpenQuoteContext,RET_OK
    logging.getLogger('FTFileLog').disabled=True;logging.getLogger('FTConsoleLog').disabled=True
    context=OpenQuoteContext(host='127.0.0.1',port=11111);context.set_sync_query_connect_timeout(5)
    result={'ticker':'NVDA','quote_only':True,'snapshot_contracts':0}
    try:
        start=datetime.now(ZoneInfo('America/New_York')).date();end=start+timedelta(days=14)
        ret,chain=context.get_option_chain('US.NVDA',start=str(start),end=str(end))
        result['chain_ok']=ret==RET_OK
        if ret==RET_OK:
            result['chain_contracts']=len(chain);codes=chain.code.tolist()[:4]
            ret,snap=context.get_market_snapshot(codes);result['snapshot_ok']=ret==RET_OK
            if ret==RET_OK:
                result['snapshot_contracts']=len(snap)
                fields=['volume','option_open_interest','option_implied_volatility','option_delta','option_gamma','option_vega','option_theta','last_price','update_time']
                result['field_coverage']={f:int(snap[f].notna().sum()) if f in snap else 0 for f in fields}
                result['sample']=json.loads(snap[[f for f in ['code',*fields] if f in snap]].to_json(orient='records'))
            else:result['snapshot_error']='permission_denied' if any(t in str(snap).lower() for t in ['权限','permission','购买']) else 'provider_error'
        else:result['chain_error']='permission_denied' if any(t in str(chain).lower() for t in ['权限','permission','购买']) else 'provider_error'
    finally:context.close()
print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
