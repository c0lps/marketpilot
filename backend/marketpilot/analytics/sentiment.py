import asyncio, threading, json, os, sys, math, copy
from collections import OrderedDict
from ..config import setting

SCORE_CACHE_CAPACITY=2048
SCORE_VERSION='finbert-english-title-pos-minus-neg-256-v1'

class FinBert:
    def __init__(self):
        self.model=None; self.lock=threading.Lock(); self.error=None
        self.worker=None; self.worker_lock=asyncio.Lock()
        self.score_cache=OrderedDict()
    def score_sync(self,items):
        if setting('FINBERT_ENABLED','true').lower()!='true': return {'status':'disabled','score':None,'items':items}
        with self.lock:
            try:
                if self.model is None:
                    from transformers import pipeline
                    self.model=pipeline('text-classification',model='ProsusAI/finbert',device=-1)
                # Return all classes: signed expectation P(pos)-P(neg), not top-label confidence.
                scores=self.model([x['title'] for x in items],top_k=None,truncation=True,max_length=256,batch_size=16) if items else []
                result=[]
                for item,values in zip(items,scores):
                    probs={v['label'].lower():v['score'] for v in values}
                    result.append(dict(item,sentiment=probs.get('positive',0)-probs.get('negative',0),probabilities=probs))
                return {'status':'ok' if result else 'unavailable','score':sum(x['sentiment'] for x in result)/len(result) if result else None,'items':result,'model':'ProsusAI/finbert','scope':'English headline sentiment, not forecast return'}
            except Exception as exc:
                self.error=type(exc).__name__
                return {'status':'unavailable','score':None,'items':items,'reason':self.error}
    async def score(self,items):
        if setting('FINBERT_ENABLED','true').lower()!='true':
            return {'status':'disabled','score':None,'items':items}
        if not items:
            return {'status':'unavailable','score':None,'items':items}
        if any(not isinstance(item,dict) or not isinstance(item.get('title'),str) or not item['title'].strip() for item in items):
            return {'status':'unavailable','score':None,'items':items,'reason':'invalid_headlines'}
        # Serialize admission as well as IPC: a queued request rechecks the cache
        # after the prior one finishes. Cache metrics only, never source evidence.
        async with self.worker_lock:
            if self.worker is not None and self.worker.returncode is not None:self.score_cache.clear()
            values={};missing=[];hits=0
            for item in items:
                title=item['title']
                if title in self.score_cache:
                    hits+=1;values[title]=self.score_cache[title];self.score_cache.move_to_end(title)
                elif title not in values:
                    values[title]=None;missing.append(title)
            diagnostics={'version':SCORE_VERSION,'hits':hits,'requested':len(missing),'inferred':0,
                         'deduplicated':len(items)-len(values),'capacity':SCORE_CACHE_CAPACITY}
            if missing:
                # FinBERT sees titles only. IDs, excerpts, URLs and changing source
                # health are not inference inputs and stay in the parent process.
                result=await self._worker_score([{'title':title} for title in missing])
                rows=result.get('items') if isinstance(result,dict) else None
                valid=isinstance(result,dict) and result.get('status')=='ok' and result.get('model')=='ProsusAI/finbert' and isinstance(rows,list) and len(rows)==len(missing)
                if valid:
                    for title,row in zip(missing,rows):
                        if not self._valid_score(row,title):valid=False;break
                if not valid:
                    if isinstance(result,dict) and result.get('status')!='ok':
                        reason=result.get('reason') or 'worker_unavailable'
                    else:reason='invalid_worker_result';await self.close()
                    self.error=reason;diagnostics['entries']=len(self.score_cache)
                    return {'status':'unavailable','score':None,'items':items,'reason':reason,'scoring_cache':diagnostics}
                # Validate the complete response before admitting any cache row.
                for title,row in zip(missing,rows):
                    metrics={'sentiment':float(row['sentiment']),'probabilities':dict(row['probabilities'])}
                    values[title]=metrics;self.score_cache[title]=metrics
                    while len(self.score_cache)>SCORE_CACHE_CAPACITY:self.score_cache.popitem(last=False)
                diagnostics['inferred']=len(missing)
            diagnostics['entries']=len(self.score_cache);self.error=None
            # Use per-call values even when this batch exceeded the LRU capacity.
            scored=[dict(item,**copy.deepcopy(values[item['title']])) for item in items]
            return {'status':'ok','score':sum(x['sentiment'] for x in scored)/len(scored),'items':scored,
                    'model':'ProsusAI/finbert','scope':'English headline sentiment, not forecast return','scoring_cache':diagnostics}

    @staticmethod
    def _valid_score(row,title):
        if not isinstance(row,dict) or row.get('title')!=title:return False
        score=row.get('sentiment');probs=row.get('probabilities')
        if type(score) not in (float,int) or not -1<=score<=1 or not math.isfinite(score):return False
        if not isinstance(probs,dict) or set(probs)!={'positive','negative','neutral'}:return False
        if any(type(v) not in (float,int) or not 0<=v<=1 or not math.isfinite(v) for v in probs.values()):return False
        return abs(sum(probs.values())-1)<.001 and abs(score-(probs['positive']-probs['negative']))<.000001

    async def _worker_score(self,items):
        # Keep PyTorch and LightGBM's OpenMP runtimes in separate processes on macOS.
        try:
            if self.worker is None or self.worker.returncode is not None:
                env={k:os.environ[k] for k in ('PATH','HOME','LANG','TMPDIR','SSL_CERT_FILE','SSL_CERT_DIR','HTTP_PROXY','HTTPS_PROXY','NO_PROXY') if k in os.environ}
                env.update(OMP_NUM_THREADS='1',TOKENIZERS_PARALLELISM='false')
                self.worker=await asyncio.create_subprocess_exec(
                    sys.executable,'-m','marketpilot.analytics.finbert_worker',
                    stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,env=env,start_new_session=True,
                    limit=1000000,
                )
            self.worker.stdin.write((json.dumps(items)+'\n').encode())
            await self.worker.stdin.drain()
            raw=await asyncio.wait_for(self.worker.stdout.readline(),90)
            if not raw: raise RuntimeError('FinBERT worker stopped')
            result=json.loads(raw)
            if result.get('status')!='ok': self.error=result.get('reason','worker_unavailable')
            return result
        except asyncio.CancelledError:
            await self.close()
            raise
        except Exception as exc:
            self.error=type(exc).__name__
            await self.close()
            return {'status':'unavailable','score':None,'items':items,'reason':self.error}

    async def close(self):
        worker=self.worker; self.worker=None
        self.score_cache.clear()
        if worker is not None and worker.returncode is None:
            try: worker.terminate()
            except ProcessLookupError: return
            try: await asyncio.wait_for(worker.wait(),5)
            except asyncio.TimeoutError:
                try: worker.kill()
                except ProcessLookupError: pass
                await worker.wait()
