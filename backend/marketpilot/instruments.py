"""Small explicit research registry, not a complete security master.

身份判断只用**已明确写死的本地清单**：公司别名、ETF 代码、底层关联和
:data:`~marketpilot.adapters.market.SECTORS` 里的板块 ETF。代码后缀、名字长度或
字母形状都不用来猜市场/交易所；币种与交易所未确认时保持 ``None``。
"""
import re
from .models import ticker
from .adapters.news import ALIASES
from .adapters.market import SECTORS

ETF_UNDERLYINGS = {'TSLL': 'TSLA'}
# 宽基/债券/加密等非板块 ETF：身份明确，但没有单一底层公司。
ETF_SYMBOLS = {'TSLL', 'SPY', 'QQQ', 'DIA', 'IWM', 'TLT', 'HYG', 'RSP', 'IBIT'}
# 板块 ETF 复用已有板块清单（service 的指数/板块行也用它），不新建第二份映射。
SECTOR_ETFS = dict(SECTORS)
ETF_SYMBOLS = ETF_SYMBOLS | set(SECTOR_ETFS)
COMPANY_NAMES = {'TSLA': ['特斯拉', 'telsa'], 'AAPL': ['苹果公司', '苹果财报'],
                 'NVDA': ['英伟达'], 'MSFT': ['微软'], 'AMZN': ['亚马逊'],
                 'GOOGL': ['谷歌'], 'GOOG': ['谷歌'], 'META': ['脸书']}

# 研究模板适用性取值：只声明"该模板是否适用于本标的"，不代表模板已跑出结果。
APPLICABLE = 'applicable'
NOT_APPLICABLE = 'not_applicable'
UNKNOWN = 'unknown'


def _applicability(kind, sector, underlying):
    """逐模板标注适用性；未知标的一律 unknown，不默认套用公司财务模板。"""
    if kind == 'company':
        return {'company_financials': APPLICABLE, 'underlying_company_financials': NOT_APPLICABLE,
                'fund_holdings_issuer': NOT_APPLICABLE,
                'sector_exposure': NOT_APPLICABLE}
    if kind == 'etf' and underlying:
        return {'company_financials': NOT_APPLICABLE, 'underlying_company_financials': APPLICABLE,
                'fund_holdings_issuer': APPLICABLE, 'sector_exposure': NOT_APPLICABLE}
    if kind == 'etf' and sector:
        return {'company_financials': NOT_APPLICABLE, 'underlying_company_financials': NOT_APPLICABLE,
                'fund_holdings_issuer': APPLICABLE, 'sector_exposure': APPLICABLE}
    if kind == 'etf':
        return {'company_financials': NOT_APPLICABLE, 'underlying_company_financials': NOT_APPLICABLE,
                'fund_holdings_issuer': APPLICABLE, 'sector_exposure': NOT_APPLICABLE}
    return {'company_financials': UNKNOWN, 'underlying_company_financials': UNKNOWN,
            'fund_holdings_issuer': UNKNOWN, 'sector_exposure': UNKNOWN}


def profile(symbol):
    symbol = ticker(symbol)
    underlying = ETF_UNDERLYINGS.get(symbol)
    sector = SECTOR_ETFS.get(symbol)
    kind = 'etf' if symbol in ETF_SYMBOLS else 'company' if symbol in ALIASES else 'unknown'
    if underlying:
        note = (f'{symbol} 是 ETF；底层公司事件关联 {underlying}，公司财务归属底层公司。需另行核对发行人、杠杆、费用和路径依赖。')
    elif sector:
        note = (f'{symbol} 是板块 ETF（{sector}）；财务数据属于成分公司而不是 ETF 本身，研究关注成分与权重、发行人、费用和跟踪风险。')
    elif kind == 'etf':
        note = 'ETF 研究关注持仓暴露、发行人、费用与跟踪风险；不套用单家公司财务模板。'
    elif kind == 'company':
        note = '公司财务与事件研究。'
    else:
        note = '资产类型尚未确认；研究前核对公司或 ETF 身份，不自动假设为公司。'
    if underlying:
        company_financials = underlying          # 杠杆单股 ETF：财务归属底层公司
    elif kind == 'company':
        company_financials = symbol
    else:
        company_financials = None                # ETF 无单一归属公司 / 身份未确认
    return {'ticker': symbol, 'asset_type': kind, 'underlying': underlying,
            'related_symbols': [symbol, underlying] if underlying else [symbol],
            # 身份状态：清单内明确 → confirmed；不在清单内 → unconfirmed（不等于"不是公司"）。
            'identity_state': 'confirmed' if kind != 'unknown' else 'unconfirmed',
            'sector': sector,
            'company_financials_owner': company_financials,
            'research_applicability': _applicability(kind, sector, underlying),
            # 未确认的元数据保持 null：不从代码后缀或名称推断市场与交易所。
            'currency': None, 'exchange': None,
            'unconfirmed_fields': ['currency', 'exchange'],
            'basis': 'explicit local research registry; incomplete', 'note': note}


def validate_question(symbol, question):
    """Reject an unanchored known-company mismatch; comparisons remain allowed."""
    instrument = profile(symbol)
    mentioned = set()
    for code in set(ALIASES) | ETF_SYMBOLS:
        names = [code, *ALIASES.get(code, []), *COMPANY_NAMES.get(code, [])]
        for name in names:
            pattern = re.escape(name) if re.search('[\u4e00-\u9fff]', name) else r'(?<![A-Za-z0-9])' + re.escape(name) + r'(?![A-Za-z0-9])'
            if re.search(pattern, question, re.I):
                mentioned.add(code)
                break
    anchors = set(instrument['related_symbols'])
    if mentioned and not mentioned & anchors:
        raise ValueError(f'研究对象冲突：当前为 {symbol}，问题提到 {" / ".join(sorted(mentioned))}。请切换股票或在问题中明确比较对象。')
    return instrument
