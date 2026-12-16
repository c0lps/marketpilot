import numpy as np
import pandas as pd

def wilder_rsi(values, period):
    """SMA seed followed by Wilder smoothing; no values before warm-up."""
    delta=values.diff(); out=pd.Series(np.nan,index=values.index,dtype=float)
    if len(values)<=period:return out
    gain=float(delta.iloc[1:period+1].clip(lower=0).mean())
    loss=float((-delta.iloc[1:period+1].clip(upper=0)).mean())
    for i in range(period,len(values)):
        if i>period:
            change=float(delta.iloc[i]);gain=(gain*(period-1)+max(change,0))/period;loss=(loss*(period-1)+max(-change,0))/period
        out.iloc[i]=100 if loss==0 and gain>0 else 50 if gain==loss==0 else 100-100/(1+gain/loss)
    return out

def extra_indicators(f,kdj_length=9,crsi_rank=100):
    close=f.close.astype(float);streak=[];run=0
    for change in close.diff():
        run=0 if pd.isna(change) or change==0 else max(run,0)+1 if change>0 else min(run,0)-1
        streak.append(run)
    roc=close.pct_change(fill_method=None)*100
    # Compare the current return with the preceding 100 returns, excluding itself.
    rank=roc.rolling(crsi_rank+1,min_periods=crsi_rank+1).apply(lambda x:100*np.count_nonzero(x[:-1]<x[-1])/crsi_rank,raw=True)
    crsi=(wilder_rsi(close,3)+wilder_rsi(pd.Series(streak,index=f.index,dtype=float),2)+rank)/3
    low=f.low.rolling(kdj_length).min();high=f.high.rolling(kdj_length).max()
    rsv=((close-low)/(high-low).replace(0,np.nan)*100).mask((high-low)==0,50)
    k=pd.Series(np.nan,index=f.index,dtype=float);d=k.copy();pk=pdv=50.
    for i,value in enumerate(rsv):
        if pd.notna(value):
            pk=(2*pk+float(value))/3;pdv=(2*pdv+pk)/3;k.iloc[i]=pk;d.iloc[i]=pdv
    return {'crsi':crsi,'kdj_k':k,'kdj_d':d,'kdj_j':3*k-2*d}

def indicators(bars):
    if not bars: return {}
    f=pd.DataFrame(bars); c=f.close.astype(float); v=pd.to_numeric(f.volume,errors='coerce').astype(float);v=v.mask(v<0)
    delta=c.diff(); gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean(); loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rsi=100-100/(1+gain/loss.replace(0,np.nan)); rsi=rsi.mask((loss==0)&(gain>0),100).mask((loss==0)&(gain==0),50)
    ma=c.rolling(20).mean(); std=c.rolling(20).std(ddof=0)
    ema12=c.ewm(span=12,adjust=False).mean(); ema26=c.ewm(span=26,adjust=False).mean(); macd=ema12-ema26
    tr=pd.concat([f.high-f.low,(f.high-c.shift()).abs(),(f.low-c.shift()).abs()],axis=1).max(axis=1)
    day=pd.to_datetime(f.time,unit='s',utc=True).dt.tz_convert('America/New_York').dt.date
    vw=((f.high+f.low+c)/3*v).groupby(day).cumsum()/v.groupby(day).cumsum().replace(0,np.nan)
    incomplete=v.isna().groupby(day).cummax();vw=vw.mask(incomplete)
    columns={'ma20':ma,'ma50':c.rolling(50).mean(),'ema12':ema12,'ema26':ema26,'macd':macd,'macd_signal':macd.ewm(span=9,adjust=False).mean(),'rsi14':rsi,'bb_upper':ma+2*std,'bb_lower':ma-2*std,'atr14':tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean(),'vwap':vw,'support':f.low.rolling(20).min(),'resistance':f.high.rolling(20).max()}
    columns.update(extra_indicators(f))
    latest={k:round(float(s.iloc[-1]),6) if pd.notna(s.iloc[-1]) else None for k,s in columns.items()}
    latest['volume_ratio']=float(v.iloc[-1]/v.iloc[-21:-1].mean()) if len(v)>=21 and v.iloc[-21:].notna().all() and v.iloc[-21:-1].mean()>0 else None
    latest['price_volume_divergence']=bool(c.iloc[-1]>c.iloc[-20] and v.iloc[-5:].mean()<v.iloc[-20:-5].mean()) if len(c)>20 and v.iloc[-20:].notna().all() else None
    latest['vwap_scope']='US Eastern calendar day; daily bars yield typical price only'
    return {'latest':latest,'series':{k:[{'time':int(t),'value':float(x)} for t,x in zip(f.time,s) if pd.notna(x)] for k,s in columns.items()}}
