"""Reuse the audited upstream read-only runner, without importing Vibe internals."""
import asyncio,json,os,shutil,signal
from ..config import VIBE_DIR,DATA,llm_config,setting
from ..models import envelope

async def research(query,context='',max_iterations=4):
    runner=VIBE_DIR/'Dexter/src/vibe-runner.ts';bun=shutil.which('bun')
    if not bun or not runner.exists():return envelope({'reason':'Audited Dexter runner or Bun missing'},'Dexter','research','unavailable')
    config=llm_config();env={k:os.environ[k] for k in ('PATH','HOME','LANG','TMPDIR','HTTPS_PROXY','HTTP_PROXY','NO_PROXY','SSL_CERT_FILE','SSL_CERT_DIR') if k in os.environ}
    env.update(DEEPSEEK_API_KEY=config['key'],VIBE_DEXTER_MODEL=config['model'])
    for key in ('FINANCIAL_DATASETS_API_KEY','EXASEARCH_API_KEY','TAVILY_API_KEY','PERPLEXITY_API_KEY','LANGSEARCH_API_KEY'):
        value=setting(key)
        if value:env[key]=value
    cwd=DATA/'dexter';cwd.mkdir(exist_ok=True)
    proc=await asyncio.create_subprocess_exec(bun,'run',str(runner),cwd=cwd,env=env,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,start_new_session=True)
    try:
        out,err=await asyncio.wait_for(proc.communicate(json.dumps({'query':query,'context':context[:12000],'maxIterations':min(10,max(1,max_iterations))}).encode()),240)
    except (asyncio.TimeoutError,asyncio.CancelledError) as exc:
        try:os.killpg(proc.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:await asyncio.wait_for(proc.communicate(),3)
        except asyncio.TimeoutError:
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            await proc.communicate()
        if isinstance(exc,asyncio.CancelledError):raise
        return envelope({'reason':'Dexter timed out'},'Dexter','research','unavailable')
    if len(out)+len(err)>2000000:return envelope({'reason':'Output exceeds limit'},'Dexter','research','unavailable')
    for line in reversed(out.decode(errors='replace').splitlines()):
        if line.startswith('__VIBE_DEXTER_RESULT__'):
            result=json.loads(line[len('__VIBE_DEXTER_RESULT__'):])
            # Do not expose tool arguments/raw internal logs.
            data={k:result.get(k) for k in ('ok','answer','model','iterations','totalTimeMs','safety')}
            return envelope(data,'Dexter audited read-only runner','per cited source','ok' if result.get('ok') else 'unavailable')
    return envelope({'reason':'No structured Dexter response'},'Dexter','research','unavailable')
