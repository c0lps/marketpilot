from ..network import external_client
import asyncio, time, math
import httpx

class SourceError(Exception):
    def __init__(self,code,retry_after_seconds=None):
        super().__init__(code);self.code=code;self.retry_after_seconds=retry_after_seconds
class Http:
    def __init__(self):
        self.client=external_client(timeout=8, headers={'User-Agent':'Mozilla/5.0 MarketPilot/0.1'}, follow_redirects=True)
        self.semaphore=asyncio.Semaphore(6)
        self.cooldowns={}
    async def get(self,url,**kwargs):
        host=httpx.URL(url).host
        if time.monotonic()<self.cooldowns.get(host,0): raise SourceError('source_backoff',math.ceil(self.cooldowns[host]-time.monotonic()))
        async with self.semaphore:
            if time.monotonic()<self.cooldowns.get(host,0):raise SourceError('source_backoff',math.ceil(self.cooldowns[host]-time.monotonic()))
            for attempt in range(2):
                try:
                    r=await self.client.get(url,**kwargs)
                    if r.status_code==429:
                        try:wait=max(1,min(300,int(r.headers.get('Retry-After','60'))))
                        except ValueError:wait=60
                        self.cooldowns[host]=time.monotonic()+wait
                        raise SourceError('rate_limited',wait)
                    if r.status_code==404:raise SourceError('symbol_missing')
                    if r.status_code in (401,403):raise SourceError('access_denied')
                    if r.status_code>=500 and attempt==0:
                        await asyncio.sleep(.4); continue
                    r.raise_for_status(); return r
                except httpx.HTTPError as exc:
                    if attempt:
                        code='timeout' if isinstance(exc,httpx.TimeoutException) else 'upstream_failure' if isinstance(exc,httpx.HTTPStatusError) else 'connection_failed'
                        raise SourceError(code) from None
                    await asyncio.sleep(.4)
        raise SourceError('upstream_failure')
    async def close(self): await self.client.aclose()
