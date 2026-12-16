import asyncio,hashlib,re
from datetime import datetime,timezone,timedelta
import feedparser
from ..config import setting
from ..models import envelope
from ..news_ingestion import NewsBatch,article_valid,publication_time,publication_raw
from ..news_admission import rejection_reason
ALIASES={'INTC':['intel'],'NVDA':['nvidia'],'AAPL':['apple'],'MSFT':['microsoft'],'TSLA':['tesla'],'AMZN':['amazon'],'GOOGL':['alphabet','google'],'GOOG':['alphabet','google'],'META':['meta platforms','facebook'],'AMD':['advanced micro devices','amd'],'SPY':['s&p 500','s&p500'],'QQQ':['nasdaq','invesco qqq'],'DIA':['dow jones'],'IWM':['russell 2000']}
def term_pattern(term):
    return r'(?<![A-Za-z0-9])'+re.escape(term)+r'(?![A-Za-z0-9])'
def relevant(title,symbol,extra_terms=()):
    terms=[symbol,*ALIASES.get(symbol,[]),*extra_terms]
    return any(isinstance(t,str) and len(t)>1 and re.search(term_pattern(t),title,re.I) for t in terms)
def prepare_relevant(symbol,extra_terms=()):
    terms=[symbol,*ALIASES.get(symbol,[]),*extra_terms]
    alternatives=[term_pattern(t) for t in terms if isinstance(t,str) and len(t)>1]
    if not alternatives:return lambda title:False
    pattern=re.compile('(?:'+'|'.join(alternatives)+')',re.I)
    def prepared(title):return pattern.search(title) is not None
    return prepared
def deduplicate(items):
    result={}
    for item in items:
        key=re.sub(r'\W+',' ',item['title']).strip().lower()
        if key in result:
            old=result[key]
            if item['url']!=old['url']:old.setdefault('alternate_urls',[]).append(item['url'])
        else:result[key]=dict(item)
    return list(result.values())
class NewsAdapter:
    def __init__(self,http):self.http=http;self.terms={}
    def item(self,title,url,published,source,raw=None):
        item=dict(title=title,url=url,published_at=published,source=source,published_at_raw=publication_raw(raw))
        if not article_valid(item):return None
        identity=re.sub(r'\W+',' ',title).strip().lower()
        return dict(item,id=hashlib.sha256(identity.encode()).hexdigest()[:16])
    async def yahoo(self,symbol):
        r=(await self.http.get('https://query1.finance.yahoo.com/v1/finance/search',params={'q':symbol,'quotesCount':1,'newsCount':50})).json()
        quotes=r.get('quotes',[])
        for quote in quotes if isinstance(quotes,list) else []:
            if not isinstance(quote,dict) or quote.get('symbol')!=symbol:continue
            name=quote.get('shortname') or quote.get('longname') or ''
            if not isinstance(name,str):continue
            base=re.split(r',|\bInc\b|\bCorporation\b|\bCorp\b|\bClass\b',name,flags=re.I)[0].strip()
            if len(base)>3:self.terms[symbol]=[base]
        rows=r.get('news',[])
        if not isinstance(rows,list):raise ValueError('Invalid news list')
        items=NewsBatch()
        for x in rows:
            if not isinstance(x,dict):items.invalid_count+=1;continue
            publisher=x.get('publisher')
            if publisher is not None and not isinstance(publisher,str):items.invalid_count+=1;continue
            raw=x.get('providerPublishTime')
            item=self.item(x.get('title'),x.get('link'),publication_time(raw,epoch=True),'Yahoo / '+(publisher or ''),raw)
            if item:items.append(item)
            else:items.invalid_count+=1
        return items
    async def rss(self,symbol,google=False):
        if google:
            query=(ALIASES.get(symbol) or [symbol])[0]+' stock when:7d'
            url='https://news.google.com/rss/search';params={'q':query,'hl':'en-US','gl':'US','ceid':'US:en'}
        else:url='https://feeds.finance.yahoo.com/rss/2.0/headline';params={'s':symbol,'region':'US','lang':'en-US'}
        r=await self.http.get(url,params=params);feed=await asyncio.to_thread(feedparser.parse,r.content);items=NewsBatch()
        for e in feed.entries:
            if not isinstance(e,dict):items.invalid_count+=1;continue
            title=e.get('title');link=e.get('link')
            if not article_valid({'title':title,'url':link}):items.invalid_count+=1;continue
            if google:title=title.rsplit(' - ',1)[0]
            publisher=e.get('source')
            publisher=publisher.get('title') if isinstance(publisher,dict) else None
            source='Google News RSS / '+(publisher if isinstance(publisher,str) and publisher else 'publisher') if google else 'Yahoo RSS'
            raw=e.get('published') or e.get('updated')
            item=self.item(title,link,publication_time(raw),source,raw)
            if not item:items.invalid_count+=1;continue
            if google:item['url_type']='aggregator_link_to_publisher'
            items.append(item)
        return items
    async def finnhub(self,symbol):
        key=setting('FINNHUB_API_KEY')
        if not key:return []
        end=datetime.now(timezone.utc).date();start=end-timedelta(days=7)
        rows=(await self.http.get('https://finnhub.io/api/v1/company-news',params={'symbol':symbol,'from':str(start),'to':str(end),'token':key})).json()
        if not isinstance(rows,list):raise ValueError('Invalid news list')
        items=NewsBatch()
        for x in rows:
            if not isinstance(x,dict):items.invalid_count+=1;continue
            publisher=x.get('source')
            if publisher is not None and not isinstance(publisher,str):items.invalid_count+=1;continue
            raw=x.get('datetime')
            item=self.item(x.get('headline'),x.get('url'),publication_time(raw,epoch=True),'Finnhub / '+(publisher or ''),raw)
            if item:items.append(item)
            else:items.invalid_count+=1
        return items
    async def fetch(self,symbol):
        results=await asyncio.gather(self.yahoo(symbol),self.rss(symbol),self.rss(symbol,True),self.finnhub(symbol),return_exceptions=True)
        items=[];errors=[];invalid=0
        for name,result in zip(('yahoo-search','yahoo-rss','google-news-rss','finnhub'),results):
            if isinstance(result,Exception):errors.append({'source':name,'error':type(result).__name__});continue
            if not isinstance(result,list):errors.append({'source':name,'error':'InvalidNewsList'});continue
            invalid+=getattr(result,'invalid_count',0)
            for x in result:
                if article_valid(x):items.append(x)
                else:invalid+=1
        rejected=sum(bool(rejection_reason(x)) for x in items)
        unique=deduplicate([x for x in items if not rejection_reason(x)]);rows=[x for x in unique if relevant(x['title'],symbol,self.terms.get(symbol,[]))]
        rows=sorted(rows,key=lambda x:x.get('published_at') or '',reverse=True)[:30]
        return envelope({'ticker':symbol,'items':rows,'errors':errors,'invalid_entries':invalid,'excluded_utility_pages':rejected,'excluded_unrelated':len(unique)-len([x for x in unique if relevant(x['title'],symbol,self.terms.get(symbol,[]))]),'coverage':'Deduplicated headlines explicitly naming ticker/company; may omit indirectly relevant stories. Aggregator links are labelled.'},'Yahoo search/RSS + Google News RSS'+(' + Finnhub' if setting('FINNHUB_API_KEY') else ''),'publication timestamps; collection latency variable',status=('partial' if errors or invalid else 'ok') if rows else 'unavailable')
