"""Unified research tasks over existing Vibe and Dexter contracts."""
import asyncio
import copy
import json
import shutil
import time
import uuid
from datetime import datetime, timezone

from .config import VIBE_DIR, llm_config, setting
from .models import envelope, now, ticker
from .adapters.dexter import research as dexter_research
from .adapters.vibe import STRATEGIES, VibeAdapter
from .instruments import profile, validate_question
from .financial_research import prepare_research_evidence
from .news_admission import rejection_reason
from .news_summary_projection import latest_news_summary

ACTIVE = {'queued', 'preparing', 'running', 'stopping'}
TASK_KIND = 'workspace_task'


def vibe_status(rest, integration=None):
    """Merge the read-only REST probe with local CLI readiness.

    Kept explicit on purpose: the legacy `status` stays the REST result, while
    `rest_status` names it, `cli_ready` reports the local CLI/key, and
    `execution_verified` is always False — readiness is not a verified run.
    A REST outage must not mark an otherwise usable CLI engine as failed.
    """
    rest = rest or {}
    integration = integration or {}
    rest_state = 'ok' if rest.get('status') == 'ok' else 'unavailable'
    cli_ready = bool(integration.get('available'))
    merged = {k: v for k, v in rest.items() if k not in ('status', 'cli_ready', 'execution_verified')}
    merged.update({
        'status': rest_state,
        'rest_status': rest_state,
        'cli_ready': cli_ready,
        'execution_verified': False,
        'runtime_note': ('REST 在线' if rest_state == 'ok' else 'REST 未连接或未运行')
                + ('；本地 CLI 已就绪，历史 run 文件回退仍可用' if cli_ready else '；本地 CLI 未就绪'),
    })
    return merged


class TaskBusy(ValueError):
    pass


class Workspace:
    def __init__(self, service):
        self.service = service
        self.jobs = {}
        self.workers = {}
        self.shutdown = False

    async def restore(self):
        for job in await asyncio.to_thread(self.service.store.recent, TASK_KIND, 100):
            if not isinstance(job, dict) or not job.get('id'):
                continue
            if job.get('status') in ACTIVE:
                job.update(status='interrupted', stage='服务重启，原研究任务已中断', finished_at=now())
                await self.persist(job)
            self.jobs[job['id']] = job

    async def persist(self, job):
        await asyncio.to_thread(self.service.store.save, job['id'], TASK_KIND, job['ticker'], copy.deepcopy(job))

    def view(self, job, include_result=True):
        result = {k: v for k, v in job.items() if include_result or k not in ('result', 'evidence')}
        output = job.get('result') or {}
        data = output.get('data') or {}
        actual = data.get('analysis_engine') or job.get('actual_engine')
        if not actual and str(output.get('source','')).startswith('Dexter'):
            actual='Dexter'
        result['actual_engine'] = actual or 'not_recorded'
        result['fallback'] = result['actual_engine'] == 'MarketPilot evidence reasoning'
        result['result_status'] = output.get('status')
        result['instrument'] = job.get('instrument') or profile(job['ticker'])
        gaps = list((data.get('structured') or {}).get('limitations', []))
        for evidence in job.get('evidence', []):
            value = evidence.get('result') or {}
            if evidence.get('tool') == 'news_intelligence_evidence':
                gaps.extend(value.get('missing', []))
                if any(rejection_reason(item) for item in value.get('events', [])):
                    gaps.append('历史报告引用了报价／图表／转换页面；新闻准入修复后需重新核验。')
            elif evidence.get('tool')=='financial_reference':
                gaps.append('标准化财务参考是供应商口径选段，不是完整原始申报，不能用于DCF、估值或点时回测。')
                if value.get('status') not in ('ok',):gaps.append(f"financial_reference：{value.get('status','unknown')}")
                gaps.extend(item for item in (value.get('data') or {}).get('limitations',[]) if isinstance(item,str))
            elif value.get('status') in ('partial', 'stale', 'unavailable'):
                gaps.append(f"{evidence['tool']}：{value['status']}")
        try:
            validate_question(job['ticker'], job.get('question') or '')
        except ValueError:
            gaps.append('历史研究问题与任务标的冲突，请重新核验对象。')
        result['evidence_limitations'] = list(dict.fromkeys(gaps))
        result['report_summary']=str(data.get('structured',{}).get('summary') or data.get('answer') or '')[:350] if isinstance(data.get('structured',{}),dict) else str(data.get('answer') or '')[:350]
        result['market_session']=job.get('market_session')
        result['evidence_status'] = 'limited' if gaps or output.get('status') in ('partial', 'stale', 'unavailable') else 'not_assessed'
        end = result.get('finished_at') or now()
        result['elapsed_seconds'] = max(0, round((datetime.fromisoformat(end) - datetime.fromisoformat(result['created_at'])).total_seconds(), 1))
        return result

    def list(self):
        return [self.view(j, False) for j in sorted(self.jobs.values(), key=lambda j: j['created_at'], reverse=True)[:100]]

    def news_summary(self, symbol):
        """The same global 100-job window, without report/evidence processing."""
        return latest_news_summary(self.jobs, symbol)

    async def get(self, id):
        job = self.jobs.get(id)
        if job is None:
            old = await asyncio.to_thread(self.service.store.snapshot, id)
            if isinstance(old, dict) and old.get('kind') in ('backtest', 'vibe', 'dexter') and old.get('id') == id:
                job = old
        return self.view(job) if job else None

    def integrations(self):
        config = llm_config()
        cli = (VIBE_DIR / '.venv/bin/vibe-trading').is_file()
        runner = (VIBE_DIR / 'Dexter/src/vibe-runner.ts').is_file()
        bun = bool(shutil.which('bun'))
        budget = getattr(self.service, 'budget', None)
        limit = budget.daily_limit() if budget is not None else None
        review = budget.review_required() if budget is not None else False
        # The controlled evidence path needs an explicit local amount and no
        # pending review; native Dexter talks to a hard-coded official host that
        # this ledger cannot see.
        managed = budget is not None and limit is not None and limit > 0 and not review
        native = runner and bun and bool(config['key'])
        if not native:
            dexter_note = '本地运行环境或模型凭据未就绪。'
        else:
            dexter_note = '原生 Dexter 直连硬编码官方域名，本机预留账本无法计量，当前不执行；深研改用受控 MarketPilot 证据推理。'
            if not managed:
                dexter_note += (' 存在无法核实的保守计费记录，需重新保存日金额后受控深研才可用。' if review
                                else ' 本机日金额未设置或已暂停，受控深研暂不可用。')
        return {
            'marketpilot': {'available': True, 'name': 'MarketPilot', 'role': '行情、新闻情绪、证据与任务记录'},
            'vibe': {'available': cli and bool(config['key']), 'name': 'Vibe-Trading',
                     'role': '策略研究与既有回测引擎', 'transport': 'public CLI; REST used for run discovery',
                     'note': '独立研究运行目录；生成结果需要审核', 'read_only_trading': True,
                     'budget_managed': budget is not None, 'needs_review': review},
            'dexter': {'available': managed, 'native_available': native, 'budget_managed': budget is not None,
                       'needs_review': review, 'workflow_ready': managed, 'name': 'Dexter',
                       'role': '公司、财报与估值深度研究', 'transport': '受控 MarketPilot 证据推理（原生 Dexter 未计量，暂不执行）',
                       'note': dexter_note, 'read_only': True},
            'model': config['model'],
        }

    async def start(self, kind, symbol, question='', strategy='trend', news_request=None,research_profile='general',context_request=None):
        symbol = ticker(symbol)
        if kind not in ('backtest', 'vibe', 'dexter'):
            raise ValueError('Unknown workspace task kind')
        question = question.strip()
        if kind != 'backtest' and not question:
            raise ValueError('研究问题不能为空')
        instrument = validate_question(symbol, question) if kind != 'backtest' else profile(symbol)
        if kind == 'backtest' and strategy not in STRATEGIES:
            raise ValueError('Unknown strategy')
        engine = 'dexter' if kind == 'dexter' else 'vibe'
        # Check the local ledger *before* starting a charged engine, so a CLI is
        # never launched only to have every model request refused later.
        budget = getattr(self.service, 'budget', None)
        if budget is not None:
            limit = budget.daily_limit()
            if limit is None:
                raise ValueError('本机日金额未设置：模型请求会被拒绝，已拒绝启动；可在研究台显式设置')
            if limit == 0:
                raise ValueError('本机日金额为 0，收费请求已暂停，已拒绝启动')
            if budget.review_required():
                raise ValueError('存在无法核实的保守计费记录，需重新保存日金额后再启动收费研究')
        if not self.integrations()[engine]['available']:
            raise ValueError(f'{engine} 的本地运行环境或模型凭据未就绪')
        if any(j['engine'] == engine and j['status'] in ACTIVE for j in self.jobs.values()):
            raise TaskBusy(f'{engine} 已有任务运行，请等待或停止该任务')
        if len(self.jobs) >= 200:
            for old in sorted(self.jobs.values(), key=lambda j: j['created_at']):
                if old['status'] not in ACTIVE:
                    self.jobs.pop(old['id'], None)
                    self.workers.pop(old['id'], None)
                    if len(self.jobs) < 150:
                        break
        id = str(uuid.uuid4())
        job = {'id': id, 'kind': kind, 'engine': engine, 'ticker': symbol,
               'instrument': instrument, 'actual_engine': 'not_started','research_profile':research_profile,'context_request':context_request,
               'question': question, 'strategy': strategy if kind == 'backtest' else None,
               'status': 'queued', 'stage': '任务已接收', 'created_at': now(),
               'updated_at': now(), 'finished_at': None, 'result': None, 'evidence': []}
        from .analytics.market_sessions import us_market_clock
        job['market_session']=us_market_clock(job['created_at']).get('session')
        if news_request:job['news_request']=news_request
        self.jobs[id] = job
        try:
            await self.persist(job)
        except Exception:
            self.jobs.pop(id, None)
            raise
        self.workers[id] = asyncio.create_task(self.execute(job))
        return self.view(job)

    async def execute(self, job):
        try:
            job.update(status='preparing', stage='准备带时间戳的行情与研究证据', updated_at=now())
            await self.persist(job)
            if job['kind'] == 'backtest':
                job['actual_engine'] = 'Vibe-Trading'
                job.update(status='running', stage='Vibe 引擎运行中，等待生成与回测结果', updated_at=now())
                await self.persist(job)
                result = await self.service.vibe.run(job['ticker'], job['strategy'])
            else:
                # Financial mode prepares the standardized reference alongside
                # quote/history; every other profile keeps exactly the previous
                # provider reads. Backtests never enter this branch.
                with_financial = job.get('research_profile') == 'financial' and job['kind'] != 'backtest'
                # A real Service always carries the local ledger: a dexter task it
                # manages can never be metered natively, so it runs the controlled
                # evidence path and always carries collected news evidence, not
                # only when the caller explicitly selected events.
                budget = getattr(self.service, 'budget', None)
                has_llm = hasattr(self.service, 'llm')
                managed_dexter = job['kind'] == 'dexter' and budget is not None and has_llm
                # News is read only for an explicit news_request or a managed
                # dexter task; every other profile keeps exactly the previous reads.
                with_news = bool(job.get('news_request') or managed_dexter)
                event_ids = (job.get('news_request') or {}).get('event_ids')
                # Quote/history(/financial) and the news bundle are independent
                # reads, so both groups start together and are prepared once.
                prepare_started = time.monotonic()
                try:
                    quote, history, financial_context, news = await prepare_research_evidence(
                        self.service, job['ticker'], with_financial=with_financial,
                        with_news=with_news, event_ids=event_ids)
                finally:
                    job.setdefault('timings', {})['core_evidence_prepare_ms'] = round(
                        (time.monotonic() - prepare_started) * 1000, 3)
                compact_history = {k: history.get(k) for k in ('timestamp', 'source', 'delay', 'status')}
                compact_history['data'] = {'latest_indicators': history.get('data', {}).get('indicators', {}).get('latest', {}),
                                           'last_daily_bars': history.get('data', {}).get('bars', [])[-5:]}
                if job.get('news_request'):
                    from .analytics.news_risk import historical_risk
                    compact_history['data']['historical_risk']=historical_risk(history.get('data',{}).get('bars',[]))
                    qd=quote.get('data',{})
                    high,low,previous=qd.get('day_high'),qd.get('day_low'),qd.get('previous_close')
                    if all(isinstance(v,(int,float)) for v in (high,low,previous)) and previous>0:
                        qd['range_pct_vs_previous_close']=round((high-low)/previous*100,3)
                job['evidence'] = [{'tool': 'get_quote', 'result': quote}, {'tool': 'get_price_history', 'result': compact_history}]
                if financial_context is not None:
                    job['evidence'].append({'tool': 'financial_reference', 'result': financial_context})
                # Legacy explicit-evidence fallback (no ledger present): a
                # news/context request already carries its own evidence.
                legacy_dexter = (job['kind'] == 'dexter' and not managed_dexter and has_llm
                                 and bool(job.get('news_request') or job.get('context_request'))
                                 and not setting('FINANCIAL_DATASETS_API_KEY'))
                evidence_dexter = managed_dexter or legacy_dexter
                if with_news:
                    job['evidence'].insert(0,{'tool':'news_intelligence_evidence','result':news})
                # Preserve the public evidence-list contract; include asset identity as evidence.
                job['evidence'].append({'tool': 'instrument_identity', 'result': {'source':'local registry','status':'partial' if job['instrument']['asset_type']=='unknown' else 'ok','data':job['instrument']}})
                if job.get('context_request'):
                    request=job['context_request']
                    if request.get('calendar_id'):
                        from .catalysts import Catalysts
                        calendar=await Catalysts(self.service).view(job['ticker'],request.get('calendar_query_date'))
                        selected=[e for e in calendar['events'] if e['id']==request['calendar_id']]
                        if not selected:raise ValueError('日历证据已不可用，请重新选择')
                        job['evidence'].append({'tool':'calendar_evidence','result':{'status':'partial','source':'official schedules + recorded vintages','data':selected}})
                    if request.get('option_snapshot'):
                        options=await self.service.options(job['ticker'])
                        od=options.get('data',{});compact={k:od.get(k) for k in ['ticker','coverage','missing_fields','capabilities','update_modes']}
                        spot=(quote.get('data',{}).get('regular') or quote.get('data',{})).get('price')
                        contracts=od.get('contracts',[])
                        if isinstance(spot,(int,float)):
                            contracts=sorted(contracts,key=lambda c:(c.get('expiration',''),abs(c.get('strike',spot)-spot)))
                        compact['contracts']=contracts[:20]
                        compact['sample_scope']='最多20个近期到期、距参考价较近的已返回合约；不是全链或全市场；源缺字段不推造' 
                        job['evidence'].append({'tool':'option_snapshot','result':{**options,'data':compact}})
                context = json.dumps(job['evidence'], ensure_ascii=False)
                job.update(status='running', stage=f'{job["engine"]} 只读研究运行中，等待引擎返回', updated_at=now())
                await self.persist(job)
                if job['kind'] == 'dexter':
                    if evidence_dexter:
                        job['actual_engine']='MarketPilot evidence reasoning'
                        job['native_dexter_status']='未执行：原生 Dexter 直连硬编码官方域名，本机预留账本无法计量'
                        job['stage']='基于已采集证据深研；原生 Dexter 未计量，暂不执行'
                        await self.persist(job)
                        result=await self.service.news_intelligence.evidence_deep(job['ticker'],job['question'],job['evidence'])
                    else:
                        job['actual_engine']='Dexter'
                        await self.persist(job)
                        result = await dexter_research(f'研究美股 {job["ticker"]}。资产口径：{job["instrument"]["note"]}。{job["question"]}', context, 4)
                    answer = result.get('data', {}).get('answer')
                    if answer:
                        result['data']['answer'] = VibeAdapter.safe_text(answer)
                else:
                    job['actual_engine']='Vibe-Trading'
                    await self.persist(job)
                    result = await self.service.vibe.research(job['ticker'], job['question'], context)
            result_status = result.get('status')
            job.update(result=result, status='failed' if result_status == 'unavailable' else 'completed',
                       stage='结果已返回，存在未完成项或证据缺口' if result_status == 'partial' else '研究失败，请查看结果说明' if result_status == 'unavailable' else '任务完成，结果与来源已保存')
        except asyncio.CancelledError:
            job.update(status='interrupted' if self.shutdown else 'cancelled',
                       stage='服务停止，研究已中断' if self.shutdown else '研究已停止，子进程已清理')
        except Exception as exc:
            job.update(status='failed', stage='研究任务失败',
                       result=envelope({'reason': type(exc).__name__}, job['engine'], 'unknown', 'unavailable'))
        finally:
            job.update(updated_at=now(), finished_at=now())
            await self.persist(job)

    async def cancel(self, id):
        job = self.jobs.get(id)
        if job is None:
            return None
        worker = self.workers.get(id)
        if worker and not worker.done():
            job.update(status='stopping', stage='正在停止研究并清理子进程', updated_at=now())
            await self.persist(job)
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            if job['status'] in ACTIVE:
                job.update(status='cancelled',stage='研究已停止',updated_at=now(),finished_at=now())
                await self.persist(job)
        return self.view(job)

    async def close(self):
        self.shutdown = True
        for worker in self.workers.values():
            if not worker.done():
                worker.cancel()
        await asyncio.gather(*self.workers.values(), return_exceptions=True)
        for job in self.jobs.values():
            if job['status'] in ACTIVE:
                job.update(status='interrupted',stage='服务停止，研究已中断',updated_at=now(),finished_at=now())
                await self.persist(job)
