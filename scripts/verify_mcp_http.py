import asyncio,json,httpx
from pathlib import Path
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
async def main():
 def factory(**kwargs):return httpx.AsyncClient(trust_env=False,**kwargs)
 async with streamablehttp_client('http://127.0.0.1:8788/mcp',httpx_client_factory=factory) as (read,write,_):
  async with ClientSession(read,write) as session:
   await session.initialize();tools=await session.list_tools();r=await session.call_tool('get_quote',{'ticker':'AAPL'})
   result={'transport':'streamable-http','tools':len(tools.tools),'is_error':r.isError}
   Path('docs/mcp-http-verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
asyncio.run(main())
