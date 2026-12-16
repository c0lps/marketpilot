import asyncio,json,time,uuid,smtplib,math,copy
from email.message import EmailMessage
from .config import setting
from .models import now
from .alert_preferences import DEFAULTS,quiet

KINDS={'price_above','price_below','change_pct','volume_ratio','large_trade','sentiment_drop','metric_above','metric_below'}
def evaluate(rule,current,previous=None):
    value=current.get(rule['kind'])
    if not isinstance(value,(int,float)) or not math.isfinite(value): return False
    if rule['kind'] in ('price_below','sentiment_drop','metric_below'): return value<=rule['threshold']
    return value>=rule['threshold']

class Alerts:
    def __init__(self,service): self.service=service; self.events=service.store.recent('alert',100)
    def rules(self):
        with self.service.store.connect() as db: return [json.loads(x[0]) for x in db.execute('SELECT payload FROM alerts').fetchall()]
    def add(self,rule):
        rule.update(id=str(uuid.uuid4()),last_trigger=0,active=False)
        with self.service.store.connect() as db: db.execute('INSERT INTO alerts VALUES (?,?)',(rule['id'],json.dumps(rule)))
        return rule
    def remove(self,id):
        with self.service.store.connect() as db: db.execute('DELETE FROM alerts WHERE id=?',(id,))
    def preferences(self):
        saved=self.service.store.get('alert-preferences');return {**DEFAULTS,**(saved[0] if saved else {})}
    async def check(self):
        preferences=await asyncio.to_thread(self.preferences)
        if not preferences['enabled']:return
        for rule in await asyncio.to_thread(self.rules):
            if not rule.get('enabled',True):continue
            q=await self.service.quote(rule['ticker']); data=q.get('data',{})
            before=json.dumps(rule,sort_keys=True)
            age=q.get('age_seconds')
            if rule['kind'] in ('price_above','price_below','change_pct') and (q['status']!='ok' or not isinstance(age,(int,float)) or not math.isfinite(age) or age>1800):
                rule['data_status']='源成交时间未提供，暂不判定价格提醒' if age is None else '源数据过期或不可用，暂不判定'
                if json.dumps(rule,sort_keys=True)!=before:await asyncio.to_thread(self.update,rule)
                continue
            current={'price_above':data.get('price'),'price_below':data.get('price'),'change_pct':abs(data['change_pct']) if data.get('change_pct') is not None else None}
            if rule['kind'] in ('metric_above','metric_below'):
                metrics=await self.service.sentiment_indicators();item=next((i for i in metrics.get('data',{}).get('items',[]) if i['id']==rule.get('metric_id')),None)
                valid=item and item.get('status')=='ok' and (item.get('timestamp') or item.get('as_of'))
                if valid:
                    from datetime import datetime,timezone
                    try:
                        stamp=datetime.fromisoformat(str(item.get('timestamp') or item.get('as_of')).replace('Z','+00:00'))
                        if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
                        age=(datetime.now(timezone.utc)-stamp).total_seconds()
                        valid=0<=age<=(7*86400 if item.get('observation_basis')=='daily_close' else 1800)
                    except (ValueError,TypeError):valid=False
                current[rule['kind']]=item.get('value') if valid else None
                q={'source':(item or {}).get('source'),'timestamp':(item or {}).get('timestamp'),'data':item or {},'basis':'source observation; not a trade alert'}
            if rule['kind']=='volume_ratio':
                h=await self.service.history(rule['ticker']);current['volume_ratio']=h.get('data',{}).get('indicators',{}).get('latest',{}).get('volume_ratio') if h['status']=='ok' else None
            if rule['kind']=='large_trade':
                f=await self.service.flow(rule['ticker']); current['large_trade']=max((r['notional'] for r in f.get('data',{}).get('trades',[])),default=None) if f['status']=='ok' else None
            if rule['kind']=='sentiment_drop':
                n=await self.service.sentiment(rule['ticker']); points=n.get('data',{}).get('trend_24h',[])
                current['sentiment_drop']=points[-1]['score']-points[-2]['score'] if len(points)>=2 and n['status']=='ok' else None
            if current.get(rule['kind']) is None:
                rule['data_status']='当前来源未提供所需指标，暂不判定'
                if json.dumps(rule,sort_keys=True)!=before:await asyncio.to_thread(self.update,rule)
                continue
            rule['data_status']='数据可用'
            test=dict(rule)
            if rule.get('active'):
                margin=abs(rule['threshold'])*preferences['hysteresis_pct']/100
                test['threshold']+=margin if rule['kind'] in ('price_below','sentiment_drop','metric_below') else -margin
            triggered=evaluate(test,current)
            if triggered and not rule.get('active') and time.time()-rule.get('last_trigger',0)>preferences['cooldown_seconds']:
                event={'id':str(uuid.uuid4()),'timestamp':now(),'rule':copy.deepcopy(rule),'value':current.get(rule['kind']),'quote':q,'delivery':'quiet_local_only' if quiet(preferences,now()) else 'local_only'}
                if setting('ALERT_DELIVERY_ENABLED','false')=='true' and not quiet(preferences,now()):
                    try: await self.deliver(event); event['delivery']='sent'
                    except Exception as exc: event['delivery']='failed:'+type(exc).__name__
                self.events.insert(0,event); self.events=self.events[:100]
                await asyncio.to_thread(self.service.store.save,event['id'],'alert',rule['ticker'],event)
                rule['last_trigger']=time.time()
            rule['active']=triggered
            if json.dumps(rule,sort_keys=True)!=before:await asyncio.to_thread(self.update,rule)
    def update(self,rule):
        with self.service.store.connect() as db:db.execute('UPDATE alerts SET payload=? WHERE id=?',(json.dumps(rule),rule['id']))
    async def deliver(self,event):
        url=setting('ALERT_WEBHOOK_URL')
        if url:
            r=await self.service.http.client.post(url,json=event);r.raise_for_status()
        if setting('SMTP_HOST'):
            def send():
                msg=EmailMessage();msg['Subject']='MarketPilot '+event['rule']['ticker'];msg['From']=setting('ALERT_EMAIL_FROM');msg['To']=setting('ALERT_EMAIL_TO');msg.set_content(json.dumps(event,ensure_ascii=False))
                with smtplib.SMTP(setting('SMTP_HOST'),int(setting('SMTP_PORT','587')),timeout=15) as s:
                    s.starttls()
                    if setting('SMTP_USER'): s.login(setting('SMTP_USER'),setting('SMTP_PASSWORD'))
                    s.send_message(msg)
            await asyncio.to_thread(send)
