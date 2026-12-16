from ..network import external_client
"""Local transport compatibility for an unchanged Vibe CLI.
Preserve DeepSeek reasoning between SDK rounds, in memory only.
Only ephemeral task credentials can call this bridge; raw provider keys stay here.

The bridge shares the same local ledger and token store as MarketPilot: a
missing ``max_tokens`` is filled with the host per-request ceiling before the
payload is priced or sent, and every terminal path (success, HTTP error, bad
JSON, broken stream, client cancellation) settles the reservation in a
``finally`` that drains accepted local writes before honoring cancellation.
"""
import asyncio
import copy
import json
import logging
import secrets
import uuid
from collections import OrderedDict

import httpx
from fastapi import HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from ..config import llm_config, setting
from ..llm_budget import LLMBudgetError, MAX_REQUEST_OUTPUT, estimable, requested_output
from ..models import now
from ..accepted_work import drain_accepted,complete_cleanup,checkpoint_if_cancelled

STREAM_CLOSE_TIMEOUT=5

USAGE_FIELDS = ('prompt_tokens', 'completion_tokens', 'total_tokens',
                'prompt_cache_hit_tokens', 'prompt_cache_miss_tokens')


def signature(message):
    calls=message.get('tool_calls') or []
    ids=tuple(sorted(str(call.get('id','')) for call in calls))
    if ids:return ('tools',ids)
    content=message.get('content') or ''
    if not isinstance(content,str):content=json.dumps(content,sort_keys=True)
    return ('text',content)


class VibeLLMBridge:
    def __init__(self,budget=None,store=None):
        self.sessions={}
        self.counters={}
        self.budget=budget
        self.store=store
        self.usage_record_errors=0
        self.stream_cleanups={}
        self.client=external_client(timeout=httpx.Timeout(150,connect=15))

    def acquire(self):
        token='sk-marketpilot-local-'+secrets.token_urlsafe(32)
        self.sessions[token]=OrderedDict()
        self.counters[token]={'requests':0,'repaired_messages':0}
        return token

    def release(self,token):
        self.sessions.pop(token,None)
        self.counters.pop(token,None)

    def stats(self,token):return dict(self.counters.get(token,{}))

    def check(self,authorization):
        if not authorization or not authorization.startswith('Bearer '):raise HTTPException(403,'Internal task authorization required')
        token=authorization[7:]
        if token not in self.sessions:raise HTTPException(403,'Invalid or expired internal task credential')
        return token

    def remember(self,token,message):
        reasoning=message.get('reasoning_content')
        if token not in self.sessions or not isinstance(reasoning,str) or not reasoning:return
        cache=self.sessions[token];cache[signature(message)]=reasoning
        while len(cache)>64:cache.popitem(last=False)

    def repair(self,token,payload):
        repaired=copy.deepcopy(payload)
        cache=self.sessions[token]
        self.counters[token]['requests']+=1
        for message in repaired.get('messages',[]):
            if message.get('role')=='assistant' and not message.get('reasoning_content'):
                saved=cache.get(signature(message))
                if saved is not None:
                    message['reasoning_content']=saved
                    self.counters[token]['repaired_messages']+=1
        return repaired

    def headers(self):
        config=llm_config()
        if not config['key']:raise HTTPException(503,'Model credentials unavailable')
        return {'Authorization':'Bearer '+config['key'],'Content-Type':'application/json'}

    def output_budget(self,payload):
        """Fill or reject the single-request output ceiling before any HTTP.

        A payload without ``max_tokens`` is filled with the host ceiling so the
        ledger estimate and the bytes actually sent agree. Bool/non-integer/
        over-cap/``max_completion_tokens`` conflicts and non-text (image/audio)
        inputs are rejected with a stable code instead of being guessed.
        """
        if payload.get('max_tokens') is None and payload.get('max_completion_tokens') is None:
            payload['max_tokens']=MAX_REQUEST_OUTPUT
        try:
            requested_output(payload)
        except LLMBudgetError as exc:
            raise HTTPException(400,{'code':exc.code,'message':str(exc)}) from None
        if not estimable(payload):
            raise HTTPException(400,{'code':'unestimable_input','message':'请求含非文本内容，无法按字节保守估价，已拒绝'})
        return payload

    async def _log_usage(self,model,status,usage,http_attempted=True,reservation=None):
        if not self.store:return
        clean=None
        if isinstance(usage,dict):
            filtered={k:v for k,v in usage.items() if k in USAGE_FIELDS and isinstance(v,int) and not isinstance(v,bool) and v>=0}
            clean=filtered or None
        record={'id':str(uuid.uuid4()),'timestamp':now(),'model':str(model or ''),
                'purpose':'vibe_bridge','status':status,'usage':clean,'http_attempted':http_attempted,'budget_reservation_id':reservation}
        try:await asyncio.to_thread(self.store.record_llm_usage,record)
        except Exception:
            self.usage_record_errors+=1
            logging.getLogger(__name__).warning('Vibe bridge usage record could not be saved')

    async def _finish(self,reservation,usage,status,model,http_attempted=True):
        await complete_cleanup(self._finish_record(reservation,usage,status,model,http_attempted))

    async def _finish_record(self,reservation,usage,status,model,http_attempted):
        await self._log_usage(model,status,usage,http_attempted,reservation)
        if reservation is not None and self.budget is not None:
            try:await asyncio.to_thread(self.budget.settle,reservation,usage,status)
            except Exception:logging.getLogger(__name__).warning('Vibe bridge budget settlement failed')

    async def models(self,authorization):
        self.check(authorization)
        response=await self.client.get(llm_config()['base']+'/models',headers=self.headers())
        return JSONResponse(response.json(),status_code=response.status_code)

    async def completions(self,authorization,payload):
        token=self.check(authorization)
        payload=self.repair(token,payload)
        model=payload.get('model')
        config=llm_config()
        if model!=config['model']:
            raise HTTPException(400,'Only the configured research model is allowed')
        payload=self.output_budget(payload)
        if payload.get('stream') and payload.get('stream_options') is not None and not isinstance(payload['stream_options'],dict):
            raise HTTPException(400,'stream_options must be an object')
        url=config['base']+'/chat/completions'
        # Vibe shares the single local ledger; its spend is reserved before HTTP
        # and settled from real usage, streamed or not. An unset/paused/review
        # ledger refuses here, so no provider HTTP happens at all.
        reservation=None;reserve_cancelled=False
        if self.budget is not None:
            try:
                reservation,reserve_cancelled=await drain_accepted(asyncio.to_thread(self.budget.reserve,model,'vibe_bridge',payload,payload.get('max_tokens'),config['base']))
            except Exception as exc:
                code=getattr(exc,'code','budget_rejected')
                raise HTTPException(429,{'code':code,'message':'本机保守预留控制已拒绝该请求（非平台硬上限）：'+str(exc)}) from None
        try:
            if reserve_cancelled:raise asyncio.CancelledError
            await checkpoint_if_cancelled()
        except BaseException as exc:
            await self._finish(reservation,None,'cancelled' if isinstance(exc,asyncio.CancelledError) else 'failed',model,http_attempted=False)
            raise
        if not payload.get('stream'):
            return await self._non_stream(token,payload,reservation,url,model)
        return await self._stream(token,payload,reservation,url,model)

    async def _non_stream(self,token,payload,reservation,url,model):
        usage=None
        status='failed'
        state={'settled':False}
        async def finish(current,result):
            if state['settled']:return
            state['settled']=True
            await self._finish(reservation,current,result,model)
        try:
            response=await self.client.post(url,headers=self.headers(),json=payload)
            code=response.status_code
            if code==200:
                try:data=response.json()
                except ValueError:
                    data={'error':{'message':'Upstream model request returned invalid JSON'}}
                    code=502
                else:
                    status='ok'
                    for choice in data.get('choices',[]):self.remember(token,choice.get('message',{}))
                    usage=data.get('usage')
            else:
                try:data=response.json()
                except ValueError:data={'error':{'message':'Upstream model request failed'}}
            return JSONResponse(data,status_code=code)
        except asyncio.CancelledError:
            status='cancelled';raise
        finally:
            await finish(usage,status)

    async def _stream(self,token,payload,reservation,url,model):
        # Ask the provider to emit a final usage chunk so the ledger settles on
        # real numbers; without it the reservation stays conservative.
        stream_payload=dict(payload);stream_payload['stream_options']={**(payload.get('stream_options') or {}),'include_usage':True}
        state={'settled':False,'usage':None,'terminal_status':'failed'}
        upstream=None;cleanup_lock=asyncio.Lock();stream_id=uuid.uuid4().hex
        async def finish(current,result):
            if state['settled']:return
            state['settled']=True
            await self._finish(reservation,current,result,model)
        async def close_upstream():
            nonlocal upstream
            if upstream is not None:
                try:await asyncio.wait_for(upstream.aclose(),STREAM_CLOSE_TIMEOUT)
                except Exception:logging.getLogger(__name__).warning('Vibe stream close failed; accounting continues')
                upstream=None
        async def cleanup(current,result):
            async def work():
                async with cleanup_lock:
                    await close_upstream()
                    await finish(current,result)
                    self.stream_cleanups.pop(stream_id,None)
            await complete_cleanup(work())
        async def finalize_saved():
            await cleanup(state['usage'],'ok' if state['usage'] is not None else state['terminal_status'])
        try:
            upstream=await self.client.send(self.client.build_request('POST',url,headers=self.headers(),json=stream_payload),stream=True)
        except BaseException as exc:
            # Stream establishment failed: no usage exists, keep the reservation.
            await cleanup(None,'cancelled' if isinstance(exc,asyncio.CancelledError) else 'failed')
            raise
        if upstream.status_code!=200:
            code=upstream.status_code
            try:
                body=await upstream.aread()
                try:data=json.loads(body)
                except ValueError:data={'error':{'message':'Upstream model request failed'}}
                return JSONResponse(data,status_code=code)
            finally:
                await cleanup(None,'failed')
        self.stream_cleanups[stream_id]=finalize_saved
        async def relay():
            message={'content':'','reasoning_content':'','tool_calls':[]};calls={};usage=None;failed=False
            try:
                async for line in upstream.aiter_lines():
                    if line.startswith('data: '):
                        raw=line[6:]
                        if raw!='[DONE]':
                            try:chunk=json.loads(raw)
                            except ValueError:chunk={}
                            if isinstance(chunk.get('usage'),dict):usage=chunk['usage'];state['usage']=usage
                            for choice in chunk.get('choices',[]):
                                if choice.get('index',0)!=0:continue
                                delta=choice.get('delta',{})
                                if isinstance(delta.get('content'),str):message['content']+=delta['content']
                                if isinstance(delta.get('reasoning_content'),str):message['reasoning_content']+=delta['reasoning_content']
                                for part in delta.get('tool_calls',[]):
                                    call=calls.setdefault(part.get('index',0),{'id':'','function':{'name':'','arguments':''}})
                                    if part.get('id'):call['id']+=part['id']
                                    for key in ('name','arguments'):
                                        fragment=(part.get('function') or {}).get(key)
                                        if fragment:call['function'][key]+=fragment
                                if choice.get('finish_reason') is not None:
                                    message['tool_calls']=[calls[k] for k in sorted(calls)]
                                    self.remember(token,message)
                        else:
                            message['tool_calls']=[calls[k] for k in sorted(calls)]
                            self.remember(token,message)
                    yield (line+'\n').encode()
            except BaseException:
                failed=True
                raise
            finally:
                # Cancelled/broken stream with no usage keeps the conservative
                # reservation; a real usage chunk settles on the provider numbers.
                state['terminal_status']='ok' if usage is not None or not failed else 'failed'
                await cleanup(usage,state['terminal_status'])
        class ManagedStream(StreamingResponse):
            async def __call__(response,scope,receive,send):
                try:await super().__call__(scope,receive,send)
                finally:await finalize_saved()
        return ManagedStream(relay(),media_type='text/event-stream',headers={'Cache-Control':'no-cache'})

    @property
    def base_url(self):
        return 'http://127.0.0.1:'+setting('MARKETPILOT_PORT','8787')+'/api/vibe-llm/v1'

    async def close(self):
        await complete_cleanup(self._close_streams_and_client())

    async def _close_streams_and_client(self):
        for cleanup in list(self.stream_cleanups.values()):
            try:await cleanup()
            except Exception:logging.getLogger(__name__).warning('Vibe stream shutdown accounting failed')
        self.sessions.clear()
        self.counters.clear()
        await self.client.aclose()
