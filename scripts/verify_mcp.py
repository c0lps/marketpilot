"""Real MCP stdio protocol smoke test; never prints keys."""
import asyncio,json
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
 root=Path(__file__).resolve().parents[1]
 params=StdioServerParameters(command=str(root/'scripts/mcp.sh'))
 async with stdio_client(params) as (read,write):
  async with ClientSession(read,write) as session:
   await session.initialize();tools=await session.list_tools()
   result=await session.call_tool('get_quote',{'ticker':'NVDA'})
   data={'tools':[t.name for t in tools.tools],'call_error':result.isError,'response_blocks':len(result.content)}
   (root/'docs/mcp-verification.json').write_text(json.dumps(data,indent=2));print(json.dumps(data))
asyncio.run(main())
