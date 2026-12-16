"""Thin stdio/Streamable HTTP bridge to the running local API."""
import sys,json
import httpx
from mcp.server.fastmcp import FastMCP
from .models import now
mcp=FastMCP('MarketPilot',host='127.0.0.1',port=8788,stateless_http=True)
async def request(path,method='GET',body=None):
    try:
        async with httpx.AsyncClient(trust_env=False,base_url='http://127.0.0.1:8787',timeout=100) as client:
            r=await client.request(method,path,json=body);r.raise_for_status();data=r.json()
        stamp=data.get('timestamp',now());source=data.get('source','MarketPilot API');delay=data.get('delay','per item')
        return {'json':data,'markdown':f'**{source}** · {stamp} · {delay}\n\n```json\n{json.dumps(data,ensure_ascii=False)}\n```','timestamp':stamp,'source':source,'delay':delay}
    except Exception as exc: return {'json':{'status':'unavailable','reason':type(exc).__name__},'markdown':'MarketPilot unavailable; start the local service.','timestamp':now(),'source':'MarketPilot','delay':'unknown'}
READ={'readOnlyHint':True,'destructiveHint':False,'openWorldHint':True}
@mcp.tool(annotations=READ)
async def get_quote(ticker:str)->dict: return await request('/api/quote/'+ticker)
@mcp.tool(annotations=READ)
async def get_price_history(ticker:str,interval:str='1d')->dict: return await request('/api/history/'+ticker+'?interval='+interval)
@mcp.tool(annotations=READ)
async def get_news_sentiment(ticker:str)->dict: return await request('/api/news/'+ticker)
@mcp.tool(annotations=READ)
async def get_money_flow(ticker:str)->dict: return await request('/api/flow/'+ticker)
@mcp.tool(annotations=READ)
async def get_unusual_activity(ticker:str)->dict: return await request('/api/options/'+ticker)
@mcp.tool(annotations=READ)
async def get_insider_trades(ticker:str)->dict: return await request('/api/filings/'+ticker)
@mcp.tool(annotations=READ)
async def run_strategy_signals(ticker:str)->dict: return await request('/api/signals/'+ticker)
@mcp.tool(annotations={'readOnlyHint':False,'destructiveHint':False,'openWorldHint':True})
async def run_backtest(ticker:str,strategy:str='trend')->dict:
    """Start research-only Vibe simulation; writes local artifacts and may incur LLM usage. Never places orders. Returns job_id; inspect with get_backtest_status."""
    return await request('/api/backtest','POST',{'ticker':ticker,'strategy':strategy})
@mcp.tool(annotations=READ)
async def get_backtest_status(job_id:str)->dict:return await request('/api/backtest/'+job_id)
@mcp.tool(annotations=READ)
async def compare_tickers(tickers:list[str])->dict:
    import asyncio
    return {'json':{'quotes':await asyncio.gather(*(get_quote(t) for t in tickers[:10]))},'timestamp':now(),'source':'MarketPilot','delay':'per quote','markdown':'Compare quote sources and timestamps before interpreting differences.'}
@mcp.tool(annotations=READ)
async def get_market_overview()->dict:return await request('/api/overview')
@mcp.tool(annotations=READ)
async def get_data_capabilities(market:str='all')->dict:
    """只读数据能力目录；不发起外部请求、不读密钥。"""
    suffix='' if market=='all' else f'?market={market}'
    return await request('/api/data-capabilities'+suffix)
@mcp.tool(annotations=READ)
async def get_research_preflight(ticker:str,research_profile:str='general')->dict:
    """只读研究准备；不调用 LLM、不启动任务。"""
    return await request(f'/api/research-preflight/{ticker}?research_profile={research_profile}')
@mcp.tool(annotations=READ)
async def get_watchlist_pulse()->dict:
    """自选股结构化日简报（无 LLM）。"""
    return await request('/api/watchlist-pulse')
@mcp.tool(annotations=READ)
async def get_market_breadth()->dict:
    """样本市场宽度摘要（非全市场）。"""
    return await request('/api/market-breadth')
@mcp.tool(annotations=READ)
async def get_macro_regime()->dict:
    """宏观 regime 研究标签（advisory）。"""
    return await request('/api/macro-regime')
@mcp.tool(annotations=READ)
async def get_risk_circuit(ticker:str='')->dict:
    """研究风险熔断建议（不下单）。"""
    path='/api/risk-circuit'+(f'?symbol={ticker}' if ticker else '')
    return await request(path)
@mcp.tool(annotations=READ)
async def get_signal_postmortem(ticker:str)->dict:
    """策略信号结构化复盘。"""
    return await request(f'/api/signals/{ticker}/postmortem')
@mcp.tool(annotations=READ)
async def get_vol_target_size(ticker:str,target_vol:float=0.15)->dict:
    """波动率目标仓位建议（advisory）。"""
    return await request(f'/api/vol-target/{ticker}?target_vol={target_vol}')
@mcp.tool(annotations=READ)
async def get_source_health()->dict:
    """统一源健康与配置存在性（不回传密钥）。"""
    return await request('/api/source-health')
if __name__=='__main__':mcp.run(transport='streamable-http' if '--http' in sys.argv else 'stdio')
