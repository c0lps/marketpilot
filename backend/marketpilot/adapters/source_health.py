"""Safe, structured source failures; never serialize request URLs or credentials."""
import asyncio
import httpx

MESSAGES={
    'collection_queue_timeout':'采集排队超时，尚未请求来源，等待下一轮采集',
    'rate_limited':'来源限流，正在退避',
    'source_backoff':'来源限流退避中',
    'symbol_missing':'来源未提供该代码',
    'access_denied':'来源访问权限不足',
    'timeout':'来源连接或排队超时',
    'connection_failed':'来源连接失败',
    'invalid_data':'来源数据缺失或格式异常',
    'upstream_failure':'来源服务暂不可用',
}

def failure(provider,exc):
    code=getattr(exc,'code',None)
    if code not in MESSAGES:
        code='timeout' if isinstance(exc,(asyncio.TimeoutError,httpx.TimeoutException)) else 'connection_failed' if isinstance(exc,httpx.HTTPError) else 'invalid_data' if isinstance(exc,(ValueError,KeyError,TypeError)) else 'upstream_failure'
    result={'provider':provider,'code':code,'message':MESSAGES[code]}
    retry=getattr(exc,'retry_after_seconds',None)
    if isinstance(retry,(int,float)) and retry>0:result['retry_after_seconds']=retry
    return result
