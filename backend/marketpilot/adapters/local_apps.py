"""Typed, loopback-only integration for the existing MiroFish and Jev services."""
import asyncio
import json
import re
import time
from pathlib import Path

import httpx
from fastapi import HTTPException
from fastapi.responses import Response
from dotenv import dotenv_values

from ..config import ROOT, setting
TOOLS = Path(setting('MARKETPILOT_TOOLS_DIR') or ROOT / 'data' / 'integrations').expanduser()
JEV='http://127.0.0.1:17410'
MIRO='http://127.0.0.1:3000'
MIRO_API='http://127.0.0.1:5001'
PORTAL='http://127.0.0.1:8790'


class LocalApps:
    def __init__(self):
        self.client=httpx.AsyncClient(trust_env=False,timeout=8,follow_redirects=False)
        self.cache=None;self.cached_at=0;self.lock=asyncio.Lock()

    async def health(self,url):
        try:
            r=await self.client.get(url,timeout=2)
            return r.status_code==200, r.json() if 'json' in r.headers.get('content-type','') else {}
        except Exception:return False,{}

    async def status(self):
        async with self.lock:
            if self.cache is not None and time.monotonic()-self.cached_at<5:return self.cache
            (jev,j),(front,_),(back,_)=await asyncio.gather(self.health(JEV+'/health'),self.health(MIRO+'/'),self.health(MIRO_API+'/health'))
            env=dotenv_values(TOOLS/'github/MiroFish/.env')
            def configured(name):
                value=(env.get(name) or '').strip()
                return bool(value and not value.lower().startswith(('your_','replace_','sk-your')))
            graph_ready=configured('ZEP_API_KEY');llm_ready=configured('LLM_API_KEY')
            self.cache={
                'jev':{'name':'Jev 工作流','available':jev,'mode':j.get('mode','unknown'),
                       'url':JEV,'role':'批处理、规则判断与评测',
                       'note':'模拟模式；概率为 fixture，不代表真实模型准确率' if j.get('mode')=='demo' else '统一入口只提交 demo 工作流；真实服务在原控制台配置'},
                'mirofish':{'name':'MiroFish','available':front and back,'url':MIRO,
                            'role':'多智能体情景推演与报告','workflow_ready':llm_ready and graph_ready,
                            'note':'服务在线；Zep 未配置，建图/完整推演尚不可用' if not graph_ready else '推演会使用现有模型与图谱服务，需在原流程核对输入和额度'},
            }
            self.cached_at=time.monotonic();return self.cache

    async def start_services(self):
        # Reuse the existing, authenticated launcher. No arbitrary command endpoint.
        page=await self.client.get(PORTAL+'/')
        match=re.search(r"const token='([^']+)';",page.text)
        if page.status_code!=200 or not match:raise HTTPException(503,'本地启动门户不可用，请打开原启动器')
        r=await self.client.post(PORTAL+'/api/start',headers={'X-Portal-Token':match.group(1),'Origin':PORTAL})
        if r.status_code!=202:raise HTTPException(503,'本地服务启动请求失败')
        self.cached_at=0
        return {'status':'starting','note':'已提交给既有本地启动器；只启动服务，不提交模型或工作流任务'}

    async def jev(self,path,method='GET',body=None):
        # Only the mcp role is used. No access to admin settings or provider keys.
        try:
            tokens=json.loads((TOOLS/'jev/data/tokens.json').read_text());token=tokens.get('mcp')
        except (OSError,ValueError):raise HTTPException(503,'Jev 本地访问凭据未就绪') from None
        if not token:raise HTTPException(503,'Jev MCP 角色未就绪')
        try:r=await self.client.request(method,JEV+path,headers={'Authorization':'Bearer '+token},json=body)
        except httpx.HTTPError:raise HTTPException(503,'Jev 服务不可用，请启动本地服务') from None
        if r.status_code>=400:
            try:reason=r.json().get('detail','Jev 请求失败')
            except ValueError:reason='Jev 请求失败'
            raise HTTPException(r.status_code,str(reason)[:300])
        return r

    @staticmethod
    def id(value):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',value):raise HTTPException(422,'无效工作流 ID')
        return value

    async def overview(self):
        return (await self.jev('/api/overview')).json()

    async def runs(self):
        return (await self.jev('/api/runs')).json()

    async def detail(self,id):
        return (await self.jev('/api/runs/'+self.id(id))).json()

    async def create(self,body):
        if body.get('mode','demo')!='demo':raise HTTPException(422,'当前统一入口只支持已授权的 Jev 模拟模式')
        body={**body,'mode':'demo'}
        return (await self.jev('/api/jobs','POST',body)).json()

    async def control(self,id,action):
        if action not in ('pause','resume','retry'):raise HTTPException(422,'无效工作流操作')
        run=await self.detail(id)
        if run.get('mode')!='demo':raise HTTPException(409,'真实模式工作流请在原 Jev 控制台操作')
        return (await self.jev('/api/runs/'+self.id(id)+'/'+action,'POST',{})).json()

    async def export(self,id,format):
        if format not in ('json','csv'):raise HTTPException(422,'不支持的导出格式')
        r=await self.jev('/api/runs/'+self.id(id)+'/export?format='+format)
        return Response(r.content,media_type=r.headers.get('content-type','application/octet-stream'),headers={'Content-Disposition':r.headers.get('content-disposition',f'attachment; filename="jev-{id}.{format}"')})

    async def projects(self):
        try:r=await self.client.get(MIRO_API+'/api/graph/project/list',params={'limit':20});r.raise_for_status();data=r.json()
        except (httpx.HTTPError,ValueError):raise HTTPException(503,'MiroFish 项目列表暂不可用') from None
        return {'items':[{k:p.get(k) for k in ('project_id','name','status','created_at','updated_at')} for p in data.get('data',[])],'url':MIRO}

    async def close(self):await self.client.aclose()
