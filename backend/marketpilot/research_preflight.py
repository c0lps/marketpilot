"""只读研究准备（preflight）契约。

回答"这个研究对象是什么、研究前需要哪些证据、哪些已经能用、哪些是已知缺口、
按什么阶段推进、费用为什么是未知"。本模块是**纯本地声明式**代码：

* 不调用 LLM、不启动任务/回测、不发起任何网络请求、不读券商账号或实际持仓；
* 不输出伪造的 DCF、估值、组合收益或相关系数——只声明计算这些值所需要的输入，
  缺少输入时明确标记为缺口，而不是填 0 或估计值；
* 费用金额与硬限额未配置时保持 ``None`` / ``unknown``。

原始事实、模型解释与交易结论在本契约里分列为不同字段，调用方不得把后两者当事实。
"""

from fastapi import APIRouter, Query

from .instruments import profile
from .models import now, ticker

RESEARCH_PROFILES = ('general', 'event', 'financial', 'trend', 'options', 'risk')
PROFILE_LABELS = {'general': '通用研究', 'event': '突发影响', 'financial': '财报基本面',
                  'trend': '趋势量价', 'options': '期权波动', 'risk': '风险情景'}

# 证据状态：available=本机已有只读契约；partial=契约存在但覆盖/授权不完整；gap=未接入。
AVAILABLE, PARTIAL, GAP = 'available', 'partial', 'gap'

# 身份未确认时的研究模板一律 unknown，不默认套用公司财务模板。
_ACC = 'research_applicability'
_FIN, _UNDER, _FUND, _SECTOR = 'company_financials', 'underlying_company_financials', 'fund_holdings_issuer', 'sector_exposure'


def _ev(evidence_id, label, dataset, state, applies_to, source, note):
    return {'id': evidence_id, 'label': label, 'dataset': dataset, 'state': state,
            'applies_to': applies_to, 'source': source, 'note': note}


def _evidence_required(instrument, research_profile):
    """按身份与研究类型给出需要的证据；逐项标注是否已可用。"""
    kind = instrument['asset_type']
    applicability = instrument[_ACC]
    items = [
        _ev('identity', '标的身份与资产类型', None, AVAILABLE if kind != 'unknown' else GAP,
            instrument['ticker'], 'local research registry',
            '身份来自明确本地清单；未确认的币种/交易所保持 null。'),
        _ev('quote', '报价快照（来源时点、检索时点、会话与延迟分开）', 'quote', AVAILABLE,
            instrument['ticker'], '可配置行情来源，见 GET /api/data-capabilities',
            '来源侧延迟未由本机验证；stale 必须保留原时间戳。'),
        _ev('history', 'K 线历史（周期起点的可用性口径）', 'history', AVAILABLE,
            instrument['ticker'], '公开历史接口', '各 interval 深度有限，未验证更长深度。'),
    ]
    if applicability[_FIN] == 'applicable':
        items += [
            _ev('fundamentals', '公司财务与公告（申报/公告时点，不是查询时刻）', 'fundamentals_filings',
                PARTIAL, instrument['company_financials_owner'] or instrument['ticker'],
                'SEC 公开申报 + 可配置财务入口', '未验证完整机构级点时基本面覆盖；缺值保持缺失。'),
            _ev('institutional', '内部人交易 / 机构持仓申报（申报滞后属数据本身）', 'institutional',
                PARTIAL, instrument['ticker'], 'SEC EDGAR 公开申报',
                '13F 不能反查某标的完整机构持有人；未解析申报只保留链接。'),
            # 标准化参考只是可查的补充入口，不升级为原始申报，也不代表 PIT/DCF 就绪。
            _ev('financial_reference', '标准化财务参考（供应商 FY/FQ 金额，非原始申报）',
                'financial_reference', PARTIAL, instrument['company_financials_owner'] or instrument['ticker'],
                '本机只读入口 GET /api/fundamentals/{symbol}；preflight 不调用、不抓取',
                '期间标签与日期锚点不是发行人财年或报告期，发布/申报时间未知，金额币种与 FX 未核验；'
                '不能替代原始申报需求；本接口不输出 DCF 或估值，也不构成 Point-in-Time 就绪。'),
        ]
    if applicability[_UNDER] == 'applicable' and instrument['underlying']:
        items.append(_ev('underlying_financials',
                         f"底层公司 {instrument['underlying']} 的财务与事件（不等于 ETF 自身财务）",
                         'fundamentals_filings', PARTIAL, instrument['underlying'],
                         '底层公司公开申报', 'ETF 的净值与底层公司财务是两个口径，不得互相替代。'))
        items.append(_ev('underlying_financial_reference',
                         f"底层公司 {instrument['underlying']} 的标准化财务参考（不等于 ETF 自身财务）",
                         'financial_reference', PARTIAL, instrument['underlying'],
                         '本机只读入口 GET /api/fundamentals/{symbol}；preflight 不调用、不抓取',
                         '仅声明该参考可查；期间标签与锚点不是发行人日期，发布/申报未知，币种与 FX 未核验；'
                         '不构成 Point-in-Time 或 DCF 就绪。'))
    if applicability[_FUND] == 'applicable':
        items.append(_ev('fund_issuer', 'ETF 发行人、费用与跟踪风险材料', None, GAP,
                         instrument['ticker'], '尚无本机只读入口',
                         '本机未接入基金招募书/费率与发行人披露的自动解析；需人工取得的材料仍需标注来源。'))
    if applicability[_SECTOR] == 'applicable':
        items.append(_ev('sector_weights', '板块权重（指数口径，不是 ETF 资产规模）', 'global_markets',
                         PARTIAL, instrument['ticker'], 'GET /api/sector-heatmap（来源页解析）',
                         '标普500流通市值权重；ETF 自身成分与权重未接入。'))
    if research_profile in ('event', 'general', 'risk'):
        items.append(_ev('news', '新闻与公告证据（标题/链接/发布时刻/来源）', 'news', AVAILABLE,
                         instrument['ticker'], '公开 RSS/搜索聚合', '媒体线索未核实；LLM 内容只作证据。'))
    if research_profile in ('options', 'general', 'risk'):
        items.append(_ev('options', '期权链快照（无逐笔成交）', 'options', AVAILABLE,
                         instrument['ticker'], '本机会话 scanner + 沙盒回退',
                         '不提供逐笔成交与成交方向。'))
    if research_profile in ('trend', 'general'):
        items.append(_ev('trade_flow', '资金流/聚合成交（不替代逐笔）', 'trade_flow', PARTIAL,
                         instrument['ticker'], 'Futu 只读 / Polygon（可配置）',
                         '逐笔 tape 完整覆盖未验证；无覆盖时标记 unavailable。'))
    return items


def _identity_gaps(instrument):
    gaps = []
    if instrument['asset_type'] == 'unknown':
        gaps.append('资产类型未确认：研究前先核对公司或 ETF 身份，不默认套用公司财务模板。')
    if instrument['identity_state'] != 'confirmed':
        gaps.append('该代码不在本地明确清单内；身份为 unconfirmed，不代表已确认不是公司。')
    gaps.append('币种与交易所未确认，保持 null；不从代码后缀推断市场或交易所。')
    gaps.append('本机没有完整证券主数据；本地清单为不完整的研究注册表。')
    if instrument['asset_type'] == 'etf' and not instrument['underlying']:
        gaps.append('ETF 自身持仓明细、权重与费用未接入本机；只能先声明需要这些材料。')
    if instrument[_ACC][_FIN] == 'unknown':
        gaps.append('公司财务模板适用性为 unknown：身份确认前不声明适用。')
    return gaps


def _plan(instrument, research_profile, evidence):
    gaps = [row['label'] for row in evidence if row['state'] == GAP]
    partial = [row['label'] for row in evidence if row['state'] == PARTIAL]
    applicability = instrument[_ACC]
    templates = []
    if applicability[_FIN] == 'applicable':
        templates.append('公司财务模板（适用：财报、现金流、申报）')
    if applicability[_UNDER] == 'applicable':
        templates.append(f"底层公司模板（适用：{instrument['underlying']} 的财务与事件）")
    if applicability[_FUND] == 'applicable':
        templates.append('基金模板（适用：发行人、费用、跟踪与流动性）')
    if applicability[_SECTOR] == 'applicable':
        templates.append('板块模板（适用：板块权重与成分暴露）')
    if not templates:
        templates.append('未确认适用模板：先完成身份确认，再选择模板。')
    return [
        {'stage': 1, 'title': '身份与口径确认',
         'status': 'ready' if instrument['identity_state'] == 'confirmed' else 'needs_confirmation',
         'tasks': [f"研究类型：{PROFILE_LABELS.get(research_profile, research_profile)}。",
                   '确认资产类型（公司 / ETF / 未确认），未确认时先核对而不是假设。',
                   '确认币种与交易所；当前未确认，保持 null。',
                   '区分来源时点、检索时点与市场会话。']},
        {'stage': 2, 'title': '证据准备',
         'status': 'blocked_pending_evidence' if gaps else 'ready',
         'tasks': [f"[{row['state']}] {row['label']}" for row in evidence],
         'blocking_gaps': gaps, 'partial_coverage': partial},
        {'stage': 3, 'title': '分析模板',
         'status': 'ready' if instrument['asset_type'] != 'unknown' else 'needs_confirmation',
         'tasks': templates,
         'note': '仅声明模板适用性；本接口不执行分析，也不产出估值或收益数值。'},
        {'stage': 4, 'title': '结论与限制',
         'status': 'ready',
         'tasks': ['原始事实、模型解释与交易结论分开标注，不得互相冒充。',
                   '未验证与缺失项保持缺失，不用 0 或估计值填充。',
                   '费用与授权状态按本接口的 unknown 语义如实标注。']},
    ]


# 多标的/组合方向的准备检查表：只声明需要什么输入，缺输入时不能算出的结果明确写出。
PORTFOLIO_REQUIREMENTS = (
    {'id': 'weights', 'requirement': '每只标的的权重（合计 100%）与再平衡规则',
     'state': 'missing_required_input', 'blocks': '持仓曝露与权重贡献',
     'note': '未提供权重时不能计算持仓曝露；本接口不伪造权重。'},
    {'id': 'currency', 'requirement': '各标的币种与汇率口径',
     'state': 'unconfirmed', 'blocks': '跨币种汇总与组合估值',
     'note': '币种未确认时不得把不同币种数值直接相加。'},
    {'id': 'price_timestamp', 'requirement': '同一 as-of 的标的估值时点（来源时点与检索时点分开）',
     'state': 'missing_required_input', 'blocks': '组合估值时点一致性',
     'note': '不同来源延迟不可比；必须记录各标的的报价时点。'},
    {'id': 'history_overlap', 'requirement': '足够长且相互重叠的历史区间',
     'state': 'missing_required_input', 'blocks': '组合收益与相关系数',
     'note': '缺历史重叠窗口时不能计算组合收益或相关系数；本接口不给出任何数值。'},
)


def _portfolio_checklist(symbols):
    listed = [ticker(s) for s in symbols] if symbols else []
    return {
        'symbols': listed,
        'status': 'prepared_checklist_only',
        'computed_values': None,
        'requirements': [dict(row) for row in PORTFOLIO_REQUIREMENTS],
        'note': '仅声明组合研究需要哪些输入与哪些计算因此不可做；未计算任何曝露、收益或相关系数。',
    }


def _limits(instrument):
    limits = [
        '本接口只做研究准备：不调用 LLM、不启动任务、不访问券商、不读实际持仓或钱包。',
        '不输出 DCF、估值区间、组合收益或相关系数；这些计算所需的输入在本契约中只是待办项。',
        '费用金额与硬限额未配置时为 unknown / null，不写 0、不估算。',
        '原始事实、模型解释与交易结论分开；模型解释与交易结论不构成事实或投资建议。',
        '本地身份清单不完整；未确认的币种与交易所保持 null。',
    ]
    if instrument['asset_type'] == 'etf' and instrument['underlying']:
        limits.append(f"{instrument['ticker']} 的杠杆/路径依赖与发行人条款需另行核对，底层公司财务不归属 ETF 本身。")
    if instrument['asset_type'] == 'etf' and not instrument['underlying']:
        limits.append(f'{instrument["ticker"]} 是 ETF：公司财务模板不适用，ETF 持仓与发行人材料为待取得项。')
    return limits


def profile_key(research_profile):
    """校验研究类型；不支持的取值明确报错，绝不静默回落到 general。"""
    if research_profile not in RESEARCH_PROFILES:
        raise ValueError(f'unsupported_research_profile: {research_profile!r}；'
                         f'允许值：{", ".join(RESEARCH_PROFILES)}')
    return research_profile


def quality_summary(instrument, evidence, identity_gaps, plan):
    """机读质量汇总：只聚合声明式缺口，不做报文量纲质检、不调用 LLM。"""
    gap_labels = [row['label'] for row in evidence if row['state'] == GAP]
    partial_labels = [row['label'] for row in evidence if row['state'] == PARTIAL]
    available = sum(1 for row in evidence if row['state'] == AVAILABLE)
    blocking = []
    for stage in plan or []:
        if isinstance(stage, dict):
            blocking.extend(stage.get('blocking_gaps') or [])
    readiness = 'ready'
    if instrument.get('asset_type') == 'unknown' or instrument.get('identity_state') != 'confirmed':
        readiness = 'needs_identity'
    elif gap_labels or blocking:
        readiness = 'blocked_pending_evidence'
    elif partial_labels:
        readiness = 'partial_coverage'
    return {
        'readiness': readiness,
        'evidence_counts': {
            'available': available,
            'partial': len(partial_labels),
            'gap': len(gap_labels),
            'identity_gap_count': len(identity_gaps or []),
        },
        'blocking_gaps': list(dict.fromkeys(blocking or gap_labels)),
        'partial_coverage': partial_labels,
        'identity_gap_count': len(identity_gaps or []),
        'note': 'quality_summary 只汇总本契约内的证据/身份缺口，不做价格量纲或来源时点报文质检；后者见 /api/research-quality。',
    }


def preflight(symbol, research_profile='general', symbols=None):
    """构建只读研究准备契约。纯本地计算，无 I/O、无模型、无任务。"""
    key = profile_key(research_profile)
    instrument = profile(symbol)
    evidence = _evidence_required(instrument, key)
    identity_gaps = _identity_gaps(instrument)
    plan = _plan(instrument, key, evidence)
    return {
        'symbol': instrument['ticker'],
        'served_at': now(),
        'research_profile': key,
        'research_profile_label': PROFILE_LABELS[key],
        'read_only': True,
        'external_requests': False,
        'llm_calls': False,
        'task_started': False,
        'identity': instrument,
        'identity_gaps': identity_gaps,
        'evidence_required': evidence,
        'gaps': [row['label'] for row in evidence if row['state'] == GAP],
        'plan': plan,
        'quality_summary': quality_summary(instrument, evidence, identity_gaps, plan),
        'portfolio_checklist': _portfolio_checklist(symbols),
        'cost': {
            'status': 'unknown',
            'amount': None,
            'currency': None,
            'budget_limit': None,
            'note': '本准备接口不调用模型、不估算研究总费用，保持 unknown；实际本机日金额与保守预留状态见 /api/llm-budget，预留控制不是平台账户硬限额。业务默认模型不变，本接口不读取凭据。',
        },
        'separation': {
            'raw_facts': '来源可核验的原始事实（含链接与发布/申报时刻）。',
            'model_interpretation': '模型或研究者的推断，必须与事实字段分开标注。',
            'trade_conclusion': '交易结论仅供研究参考，不属于事实，也不构成投资建议。',
        },
        'limits': _limits(instrument),
    }


router = APIRouter(prefix='/api')


@router.get('/research-preflight/{symbol}')
async def research_preflight(symbol: str,
                             research_profile: str = Query(default='general', max_length=16),
                             symbols: str = Query(default='', max_length=220)):
    """只读研究准备。无 LLM、无任务、无券商、无网络、不读实际持仓。"""
    profile_key(research_profile)  # 不支持的取值 → 422，不静默回落到 general
    listed = [s for s in (part.strip() for part in symbols.split(',')) if s]
    if len(listed) > 20:
        raise ValueError('组合准备检查表最多 20 只标的')
    return preflight(symbol, research_profile, listed)
