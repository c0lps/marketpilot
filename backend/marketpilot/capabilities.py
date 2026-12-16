"""只读数据能力与权限目录。

单一事实来源：数据结构为**声明式**，逐项写明市场/资产范围、来源、时点与延迟
口径、权限/配置前提、缺口、证据状态与读写边界。目录描述的是**已实现的接口契约**，
不是"连接成功即实时权限"。

硬性边界（由本模块保证，不依赖调用方自觉）：

* GET /api/data-capabilities 不发起任何外部请求，不启动任务/回测/行情轮询，
  不读取券商账号，不产生 LLM 调用。配置探测只调用 :func:`configured` 判断
  布尔存在性，绝不返回值本身。
* 目录为只读（``read_only`` 恒为 True，读写边界写明）。行情、研究等写入口
  需要显式 POST 且不在本目录范围内。
* :func:`capability_records` 末尾执行出口自检，任何值若包含 URL、密钥形态
  字符串或券商账号字段，直接失败而不是把疑似凭据发到前端。
"""

import re
from typing import Any

from fastapi import APIRouter, Query

# 证据状态：只有这两类可写入目录；未验证的供应商权限一律 not_verified。
EVIDENCE_STATES = ("implemented", "partial", "not_verified")
# 权限状态：unknown 表示没有连接过交易所/券商，不等于"没有权限"，也不等于"有权限"。
PERMISSION_STATES = ("unknown", "not_applicable", "not_verified", "configured")

# 出口安全自检：命中即拒绝输出，避免把配置值或账户字段混进前端响应。
_SECRET_SHAPED = re.compile(r"(?i)(sk-[a-z0-9]{8,}|bearer\s+[a-z0-9._-]{12,}|xox[baprs]-[a-z0-9-]{10,})")
_URL_SHAPED = re.compile(r"(?i)\bhttps?://")
_ACCOUNT_KEYS = frozenset({"account", "account_id", "acc_id", "trade_password", "unlock_password", "fund_account", "sec_account"})


def configured(name: str) -> bool:
    """配置存在性探测：只返回布尔，不返回、不记录、不转发任何值。"""
    from .config import setting

    return bool(str(setting(name, "")).strip())


def _read_boundary() -> dict:
    return {"read_only": True, "writes": "none", "external_requests": False,
            "note": "目录本身只读；行情与研究的写入口需显式 POST，且不在本目录范围内。"}


def _record(dataset_id, label, category, market, assets, endpoints, contract,
            source_provider, source_interface, time_semantics, permission, gaps,
            evidence_state, entrypoints, code_contract, read_boundary=None) -> dict:
    return {
        "id": dataset_id,
        "label": label,
        "category": category,
        "market_scope": market,
        "asset_scope": assets,
        "endpoints": endpoints,
        "data_contract": contract,
        "source": {"provider": source_provider, "interface": source_interface,
                   "verification": "已验证的实现契约（本机代码路径），非供应商授权声明"},
        "time_semantics": time_semantics,
        "permission": permission,
        "gaps": gaps,
        "evidence_state": evidence_state,
        "entrypoints": entrypoints,
        "code_contract": code_contract,
        "read_write_boundary": read_boundary or _read_boundary(),
    }


def _permission(required_config: list[str], exchange_realtime: str, broker_account: str,
                note: str, configured_keys: set[str] | None = None,
                public_endpoints: bool = False) -> dict:
    """权限前提。

    ``configured`` 只表示本机配置键**存在**，不代表供应商已授权或数据为实时。
    ``exchange_realtime`` 与 ``broker_account`` 默认 unknown / not_applicable，
    因为本应用只在只读行情 SDK 上读取公开/配置来源、不宣称交易所实时权限、
    也不读取资金或交易账号。
    ``public_endpoints`` 逐数据集声明：入口是否为**无需凭据的公开接口**，
    仅描述接口性质，不表示实现已验证或供应商已授权；不得统一置 True。
    """
    keys = [{"key": k, "configured": (k in (configured_keys or set())), "value": None} for k in required_config]
    state = "not_applicable" if not required_config else ("configured" if any(k["configured"] for k in keys) else "unknown")
    return {
        "state": state if state in PERMISSION_STATES else "unknown",
        "required_config": keys,
        "public_endpoints": bool(public_endpoints),
        "exchange_realtime": exchange_realtime,
        "broker_account": broker_account,
        "note": note,
    }


def _time(as_of: str, delay: str, session: str) -> dict:
    return {"as_of": as_of, "delay": delay, "session": session}


_TIME_PUBLIC_QUOTE = _time("来源侧快照时间；TradingView scanner 不返回可核验的成交时间戳（source_time_available=false），Futu 快照与公开回退按各自响应字段为准",
                           "来源侧延迟未由本机验证；响应字段 delay_level 只在可判定时给出",
                           "美股常规时段为主，盘前盘后是否覆盖以响应的 session 字段为准")
_TIME_OFFICIAL = _time("官方发布时刻或申报提交时刻", "公告/申报按发布方节奏，无固定实时性", "非交易时段也可更新")
_TIME_HISTORY = _time("每根 bar 的时间是周期起点（interval 起点），可用性按周期结束时间计算；不是每根官方成交时刻",
                      "由来源声明；分钟线历史深度受限（1m 约 5 天），非实时", "按 interval 与来源交易日")
_TIME_FILING = _time("数据日期口径：申报提交/披露时点（filingDate）与对应报告期，不是目录查询发生的时刻",
                     "Form 4 通常约 2 个工作日；13F-HR 最长约 45 天（申报滞后为数据本身属性）",
                     "非交易时段也可提交，不按交易日更新")


def _datasets(configured_keys: set[str]) -> list[dict]:
    def perm(req, rt="unknown", acct="not_applicable", note="", public_endpoints=False):
        # 闭包需透传 public_endpoints：它逐数据集声明入口是否为公开接口，
        # 不能被默认值吞掉，否则会误标权限性质。
        return _permission(req, rt, acct, note, configured_keys, public_endpoints)
    no_key = perm([], public_endpoints=True,
                  note="使用公开接口，无需配置；不因此获得交易所实时权限，也不代表实现已验证。")
    rows = [
        _record(
            "quote", "报价快照", "行情", ["美股", "ETF"], ["个股", "指数", "ETF"],
            ["GET /api/quote/{symbol}", "WS /ws (type=subscribe → type=quote)"],
            "数据字段：ticker/price/涨跌/成交量/会话 + regular/extended；envelope：data/source/timestamp/retrieved_at/delay/delay_level/status（session、fallback 等按调用附加）",
            "可配置：TradingView scanner（本机桌面会话 cookies，可能退化为匿名）、Futu OpenD 本机只读快照、公开行情接口回退（QUOTE_PROVIDER 决定首选）",
            "HTTPS scanner 接口 / 本机 OpenD 只读桥接 / 公开行情接口",
            _TIME_PUBLIC_QUOTE,
            perm(["QUOTE_PROVIDER", "FUTU_SNAPSHOT_ENABLED", "FUTU_OPEND_PORT"], public_endpoints=False,
                 rt="unknown", note="TradingView 为本机会话 scanner、Futu 为本机只读 OpenD 快照，均非成交 tape；公开回退不等于交易所实时授权。"),
            ["未验证任何来源的交易所实时授权；TradingView scanner 不返回可核验成交时间戳，不得当作逐笔成交或公开免费接口",
             "OpenD 未运行时按实际 fallback 回退到公开来源，并以 fallback 字段标注原来源",
             "降级/陈旧数据以 status=stale 并保留原时间戳返回，不伪装成实时"],
            "implemented", ["/api/quote/{symbol}"], "backend/marketpilot/service.py:quote"),
        _record(
            "history", "K 线历史", "行情", ["美股", "ETF", "全球指数"], ["个股", "指数", "ETF"],
            ["GET /api/history/{symbol}?interval=1m|5m|15m|1h|1d|1wk"],
            "字段：bars(时间/开高低收/量/adj_close)、interval、可用性标记(available_at/closed_when_fetched)；envelope 区分 source/timestamp（来源时间）与 retrieved_at（检索时刻）",
            "Yahoo Finance 公开接口（可选 yfinance 回退）；interval 决定粒度，未支持值直接报错",
            "公开网页接口",
            _TIME_HISTORY,
            no_key,
            ["分钟线在部分来源可能被限制或聚合延迟", "各 interval 历史深度有限（1m 约 5 天、1wk 约 5 年），未验证更长深度"],
            "implemented",
            ["/api/history/{symbol}"], "backend/marketpilot/service.py:history"),
        _record(
            "global_markets", "全球指标与市场广度", "行情", ["全球指数", "期货", "外汇", "债券收益率", "加密"], ["指数", "期货", "FX", "收益率", "加密"],
            ["GET /api/global-markets", "GET /api/global-markets/history", "GET /api/futures-indicators", "GET /api/us-monetary-indicators", "GET /api/market-sentiment"],
            "字段：分组指标行、报价、来源与时点；不提供指数→ETF/期货替换",
            "公开来源聚合（各指标声明自身来源）；全球/期货/外汇/美债收益率最新报价优先使用 "
            "Yahoo Finance Spark 同源批量接口（10ms 合并、每批最多 18 个代码，样本为供应商稀疏收盘采样），"
            "主源 1.5 秒总预算内失败时回退同源 chart 最新报价，不宣称独立第二来源",
            "公开网页接口 + 来源状态标记",
            _time("各指标自带报价时间；聚合结果附带 served_at", "因指标而异，未统一保证实时", "跨市场，交易时段不同"),
            no_key,
            ["不同市场的交易时段与延迟不可比", "聚合超时按现有预算部分返回并标记 stale"],
            "implemented", ["/api/global-markets", "/api/futures-indicators", "/api/market-sentiment"],
            "backend/marketpilot/adapters/global_markets.py"),
        _record(
            "fundamentals_filings", "基本面与公告", "基本面", ["美股"], ["个股"],
            ["GET /api/filings/{symbol}", "GET /api/instruments/{symbol}", "GET /api/market-dashboard"],
            "字段：公告列表/来源链接/提交时刻；标的身份含 ETF 底层提示，不把 ETF 当作指数替代",
            "可配置：SEC（SEC_USER_AGENT）与公开申报接口；无财务数据授权时明确缺失",
            "公开申报接口 + 可配置财务数据入口",
            _TIME_OFFICIAL,
            perm(["SEC_USER_AGENT", "FINANCIAL_DATASETS_API_KEY"], public_endpoints=True,
                 note="SEC 公开申报无需账号，SEC_USER_AGENT 只是联系身份声明；FINANCIAL_DATASETS_API_KEY 只决定深层财务工具是否可用，配置存在不等于已获数据授权，也不提升实现验证等级。"),
            ["未验证完整机构级点时基本面（point-in-time）覆盖", "缺失字段保持 unavailable，不用估算填充"],
            "partial",
            ["/api/filings/{symbol}", "/api/instruments/{symbol}"],
            "backend/marketpilot/service.py:filings"),
        _record(
            "security_directory", "离线证券名称目录", "标的目录", ["美股"], ["股票类候选", "ETF候选"],
            ["GET /api/symbol-search?q={query}"],
            "items最多12条；symbol/name/directory_asset_type/directory_exchange/mic/currency为目录参考；"
            "asset_type与identity_state仍来自本地研究清单，selectable=false表示同代码多候选；"
            "metadata含source_commit、repository_commit_at、source_retrieved_at、source_as_of=null，source_count为目录条数",
            "FinanceDatabase固定版本美国交易所目录分片（MIT）", "本地JSON只读检索，无运行时网络",
            _time("source_as_of=null；仓库提交、下载时刻不充当证券记录有效时点",
                  "离线参考快照，无盘中报价或自动更新", "本地检索，不随交易时段刷新"),
            perm([], note="无需密钥或券商账号；目录许可不代表交易所实时权限或证券当前可交易性。"),
            ["非完整证券主数据；已过滤来源标记退市的记录，但目录delisted=False不证明当前可交易",
             "目录分类、币种与交易所不替代行情确认、发行人报告币种或研究身份核验",
             "未匹配不等于代码不存在；同代码多候选不可自动加入"],
            "partial", ["/api/symbol-search?q=AAPL"], "backend/marketpilot/security_directory.py:SecurityDirectory.search"),
        _record(
            "financial_reference", "标准化财务参考（FY/FQ 金额指标）", "基本面", ["美股"], ["个股", "ETF"],
            ["GET /api/fundamentals/{symbol}"],
            "字段：envelope status/source/retrieved_at/timestamp=null/dataset_hash；data ticker/company_symbol/"
            "instrument_type/applicability/amount_currency/quote_currency/issuer_reporting_currency/fx_rate/"
            "fx_conversion_verified、metrics 固定 9 项金额（营业收入/净利润/经营现金流/资本开支/自由现金流（供应商口径）/"
            "总资产/总负债/总债务/现金及短期投资）、periods FY/FQ 的 rows/issues/available、quality 计数、"
            "limitations、eligibility=point_in_time:false,valuation:false；row 带 provider_period_label 与 "
            "source_period_anchor(YYYY-MM-DD)，reported_period_end/published_at/filed_at 恒为 null；"
            "ETF 返回 not_applicable，可能附 underlying_company 与 underlying_lookup=not_performed",
            "TradingView 匿名财务页面（本机 one-shot Node 子进程，独立缓存；不是 SEC 申报原文，也不是付费财务数据授权）",
            "本机子进程桥接 + 匿名公开页面解析",
            _time("timestamp=null；期间日期是供应商标签锚点，不是发行人财年、报告期结束日或申报/披露时点",
                  "无 LLM、无研究任务；单次本地读取有上限，独立 15 分钟缓存，供应商延迟与实时性未核验",
                  "非交易时段也可读取；不按交易日更新"),
            perm([], public_endpoints=True,
                 note="匿名公开页面读取，无配置键；不宣称商业或实时数据权限已授权，也不代表发行人披露口径。"),
            ["供应商期间标签/锚点不等于发行人真实财年或报告期结束日，报告期结束、发布与申报时间保持 null",
             "amount_currency 只是供应商金额币种；issuer_reporting_currency 与 fx_rate 未核验（null），不换汇、不默认 USD，绝不改名为原始报告币种",
             "全快照 quality 分母为可对齐期间 × 9 的可对齐单元格，不是原始财报完整度；ETF 返回 not_applicable 且不虚构底层",
             "不能当作 Point-in-Time、DCF 或估值就绪输入；不替代 fundamentals_filings 的原始申报需求"],
            "partial",
            ["/api/fundamentals/{symbol}"], "backend/marketpilot/service.py:financials"),
        _record(
            "news", "新闻与情绪证据", "新闻", ["美股", "全球宏观"], ["个股", "宏观事件"],
            ["GET /api/news/{symbol}", "GET /api/intelligence/{symbol}", "GET /api/news-heat", "GET /api/intelligence/{symbol}?view=summary"],
            "字段：标题/URL/发布时间/首次发现时刻/来源；媒体说法与原始事实分离，LLM 内容仅作证据",
            "可配置：Finnhub（FINNHUB_API_KEY 存在时额外来源）；其余为公开 RSS/搜索聚合",
            "公开 RSS/搜索 + 可选付费来源",
            _time("publication timestamps；collection latency variable", "采集延迟可变，未保证实时", "含非交易时段"),
            perm(["FINNHUB_API_KEY"], public_endpoints=True,
                 note="配置存在只增加来源，不改变新闻本身的时间口径；聚合链接单独标注。"),
            ["未验证付费新闻源覆盖完整性", "间接相关报道可能遗漏，快照会声明该限制"],
            "implemented", ["/api/news/{symbol}", "/api/intelligence/{symbol}"],
            "backend/marketpilot/adapters/news.py"),
        _record(
            "options", "期权链与分析", "期权", ["美股"], ["个股期权", "指数期权"],
            ["GET /api/options/{symbol}", "GET /api/options-events/{symbol}"],
            "字段：合约/行权价/隐含波动/成交与持仓（来自期权链快照）+ 延迟声明；trade_feed_available=false 时无逐笔",
            "TradingView options scanner（本机桌面会话，主路径）+ Tradier 沙盒回退（TRADIER_SANDBOX_TOKEN）",
            "本机会话 scanner + 可配置沙盒接口",
            _time("期权链快照的本地观察时刻（observed_at）；不提供逐笔成交时间", "延迟按来源声明（Tradier 沙盒约 15 分钟），未验证实时", "美股常规时段"),
            perm(["TRADIER_SANDBOX_TOKEN"], public_endpoints=False,
                 note="Tradier 沙盒仅为回退来源且为延迟/沙盒数据，不能当作实时或可交易行情；主路径依赖本机登录会话，不是公开端点。"),
            ["未验证交易所期权实时权限（OPRA）",
             "不提供逐笔成交、成交方向与成交额；volume×last 只能是换手估算，不是已观察成交额",
             "scanner 快照的 source_time_available=false"],
            "implemented", ["/api/options/{symbol}", "/api/options-events/{symbol}"],
            "backend/marketpilot/adapters/tradingview_options.py"),
        _record(
            "trade_flow", "资金流与成交流（分级/聚合）", "资金", ["美股"], ["个股"],
            ["GET /api/flow/{symbol}"],
            "字段：分级成交/资金流指标与来源；不使用 K 线成交量冒充逐笔成交",
            "可配置：Futu 本机 OpenD 只读流量、Polygon trades/quotes（MONEY_FLOW_PROVIDER / POLYGON_API_KEY）",
            "本机 OpenD 只读桥接 / 可配置聚合接口",
            _time("成交发生时间或快照时间，仅在来源提供时给出，否则为 None；目录不推断成交时刻",
                  "本机 OpenD 覆盖范围与免费账户限制未验证；Polygon 覆盖未验证", "美股常规时段"),
            perm(["MONEY_FLOW_PROVIDER", "POLYGON_API_KEY", "FUTU_OPEND_PORT"], public_endpoints=False,
                 note="无 Polygon/Futu 覆盖时标记 unavailable，不用代理指标顶替；Futu 只读行情 SDK，不读资金/交易账号、不下单。"),
            ["逐笔成交（tape）完整覆盖未验证，部分来源只提供聚合分级，成交源时间也可能不可得",
             "不得把聚合成交量当作单笔成交，也不得伪造机构资金方向"],
            "partial", ["/api/flow/{symbol}"], "backend/marketpilot/adapters/activity.py"),
        _record(
            "institutional", "机构持仓申报与内部人交易（SEC 申报）", "机构", ["美股"], ["个股", "基金"],
            ["GET /api/filings/{symbol}"],
            "字段：申报类型/提交时刻(filingDate)/accession/链接；近期最多 5 份 Form 4 解析成内部人交易，其余申报只保留链接",
            "SEC EDGAR 公开申报接口（User-Agent 身份声明，无账号）",
            "公开申报接口",
            _TIME_FILING,
            perm(["SEC_USER_AGENT"], public_endpoints=True,
                 note="SEC 公开申报无需账号，SEC_USER_AGENT 只是联系身份声明；配置存在不提升实现验证等级，申报滞后属于数据本身属性。"),
            ["13F-HR 是申报人层面的持仓申报，不能反查某标的的完整机构持有人；Form 4 只覆盖内部人，约 2 个工作日",
             "未解析的申报保持链接，不推断持仓；多实体申报与修订未验证完整归集"],
            "partial", ["/api/filings/{symbol}"], "backend/marketpilot/adapters/activity.py:filings"),
        _record(
            "research_backtest", "研究与回测", "研究", ["美股"], ["个股"],
            ["GET /api/signals/{symbol}", "GET /api/runs", "GET /api/workspace/status", "POST /api/tasks", "POST /api/backtest"],
            "字段：信号与回测产物绑定 symbol/interval/参数/内容哈希；agent 产物不自动晋级为已验证回测",
            "本地 Vibe（8899）与 Dexter 桥接、本地 LLM 配置",
            "本机进程/公开 CLI 桥接",
            _time("研究产物生成时刻与数据 as-of；回测按历史窗口", "研究是非实时任务，完成时刻不等于数据时刻", "按需运行"),
            perm(["DEEPSEEK_API_KEY", "VIBE_URL", "VIBE_DEPLOY_DIR"], public_endpoints=False,
                 note="配置存在不代表上游可用或已授权；Vibe 未运行时入口标记不可用；本机 LLM 与 Vibe 均非公开端点。",
                 acct="not_applicable"),
            ["不自动启动付费研究或外部通知", "模型与回测结果需人工复核，目录不宣称研究效果"],
            "implemented", ["/api/signals/{symbol}", "/api/runs", "/api/workspace/status"],
            "backend/marketpilot/workspace.py"),
        _record(
            "workspace_status", "工作区与引擎状态", "运维", ["本机"], ["服务"],
            ["GET /api/workspace/status", "GET /api/health"],
            "字段：本机入口可用性/角色/说明；model 字段不返回",
            "本机进程与集成配置",
            "本机状态探测（目录不触发探测）",
            _time("状态查询时刻", "实时状态，非行情", "本机"),
            perm([], public_endpoints=False, note="本机进程状态入口，不是公开数据端点。"),
            ["状态只反映本机入口，不代表上游数据授权或质量"], "implemented",
            ["/api/workspace/status"], "backend/marketpilot/workspace.py:integrations"),
        _record(
            "treasury_par_curve", "官方日度国债平价收益率曲线", "官方宏观", ["美国"], ["国债收益率"],
            ["GET /api/official/treasury-curve"],
            "字段：envelope status/source/retrieved_at/timestamp=null/delay_level；data dataset=treasury_par_yield_curve、"
            "observation_basis=daily_treasury_par_yield_curve、unit=percent、spread_unit=basis_points、as_of、previous_as_of、"
            "tenors 固定 14 个期限（含 1.5 个月）、latest/previous 的 values、changes_bp、spreads_bp（10y_2y / 10y_3m）、"
            "previous_spreads_bp、spread_changes_bp、history 最多 60 行、years_requested、published_at=null、"
            "observation_age_days、quality 缺值计数与 issues；缺失为 null，不补 0、不插值",
            "美国财政部官方日度平价收益率曲线 XML feed（官方 host/path，公开、无需凭据，通常当年，必要时最多2个年度）",
            "公开官方 XML feed；按需流式读取（最多 2 MiB），独立 30 分钟缓存，非实时行情通道",
            _time("官方观测日（来源只给日期，NEW_DATE 为午夜，不代表精确发布或成交时刻）；timestamp=null",
                  "日度序列，非盘中；距纽约今天超过 7 个自然日标 stale，缓存过期失败保留原观测日与抓取时间",
                  "每个官方观测日一次；周末与节假日无发布"),
            perm([], public_endpoints=True,
                 note="公开官方接口，无需密钥或券商账号；不因此获得交易所实时权限，也不是盘中报价。"),
            ["官方日度平价收益率曲线不是 ^TNX / ^IRX 报价替代，也不是政策利率或利率决议",
             "只有观测日，精确发布时间未知；不从午夜或抓取时间推导",
             "缺值保持 null、点差仅同日对齐；精确发布时间未知，不能据此用于点时回测、自动估值或交易信号",
             "缓存 30 分钟；来源失败时按 stale 保留旧值或明确 unavailable，不用其他来源顶替"],
            "partial",
            ["/api/official/treasury-curve"], "backend/marketpilot/adapters/treasury_curve.py:TreasuryCurveAdapter"),
        _record(
            "us_monetary", "美元指数 / 外汇 / 美债收益率报价", "行情", ["外汇", "美国"], ["美元指数", "外汇汇率", "国债收益率"],
            ["GET /api/us-monetary-indicators"],
            "字段：id/label/value/change/change_pct/unit/timestamp/as_of/source/status/delay/fallback/diagnostics；"
            "7 项报价（符号 · 单位）：DX-Y.NYB 美元指数 · 点、EURUSD=X 欧元 / 美元 · USD/EUR、GBPUSD=X 英镑 / 美元 · USD/GBP、"
            "JPY=X 美元 / 日元 · JPY/USD、^TNX 美债10年收益率 · %、^IRX 13周国库券贴现率 · %、CHF=X 美元 / 瑞郎 · CHF/USD；"
            "value 是报价水平，不是宏观统计值；缺失时 status=unavailable 且 value=null",
            "Yahoo Finance Spark 同源批量最新报价（10ms 合并、每批最多 18 个代码，样本为供应商稀疏收盘采样）"
            "优先，失败时在同一主源 1.5 秒总预算内回退同源 chart 最新报价；"
            "本机 dashboard_quote 路径 60 秒缓存，无配置键；"
            "本报价模块不提供 CPI/非农/利率决议发布值；经济日历与官方日程为独立入口，不用报价替代统计",
            "公开报价接口（最新 regularMarketPrice / regularMarketTime）；不是官方宏观发布序列",
            _time("报价快照的来源侧时刻（regularMarketTime）；不是数据期，也不是官方发布时刻",
                  "报价可盘中更新；供应商延迟未由本机核验（适配器标注 provider delay unverified，缓存 60 秒）",
                  "按各标的市场时段，不是官方宏观序列的发布日程；盘前盘后覆盖取决于来源"),
            no_key,
            ["不是周月宏观序列：没有 CPI/非农/利率决议等官方发布数据，也没有数据期、前值修订与发布日历口径",
             "利率与收益率条目是收益率百分数（^TNX 10 年、^IRX 13 周贴现率），不是价格或货币金额，不能当作政策利率或加息/降息决议",
             "供应商延迟与是否实时未由本机核验；来源失败时按实际 fallback 或不返回，不用代理序列替换"],
            "partial",
            ["/api/us-monetary-indicators"], "backend/marketpilot/adapters/market_sentiment.py:MONETARY"),
    ]
    return rows


DEFAULT_MARKETS = ("美股", "ETF", "全球指数", "全球宏观", "美国", "本机")


def _assert_exportable(payload: dict) -> None:
    """出口自检：不泄漏 URL、密钥形态字符串或券商账号字段。"""
    stack: list[Any] = [payload]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                if str(key).lower() in _ACCOUNT_KEYS:
                    raise ValueError("capability catalog must not expose account fields: " + str(key))
                stack.append(value)
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
        elif isinstance(item, str):
            if _SECRET_SHAPED.search(item) or _URL_SHAPED.search(item):
                raise ValueError("capability catalog must not expose credentials or URLs")


def capability_records(market: str | None = None, dataset: str | None = None) -> dict:
    """构建只读能力目录。

    ``market``/``dataset`` 仅做本地筛选，不触发任何 I/O。配置探测只取布尔存在性。
    """
    keys = {name for name in
            ("QUOTE_PROVIDER", "FUTU_SNAPSHOT_ENABLED", "FUTU_OPEND_PORT", "SEC_USER_AGENT",
             "FINNHUB_API_KEY", "TRADIER_SANDBOX_TOKEN", "POLYGON_API_KEY", "MONEY_FLOW_PROVIDER",
             "FINANCIAL_DATASETS_API_KEY", "DEEPSEEK_API_KEY", "VIBE_URL", "VIBE_DEPLOY_DIR")
            if configured(name)}
    records = _datasets(keys)
    markets = list(dict.fromkeys([m for row in records for m in row["market_scope"]]))
    datasets = [{"id": row["id"], "label": row["label"], "category": row["category"]} for row in records]
    if market and market not in ("all", ""):
        records = [row for row in records if market in row["market_scope"]]
    if dataset and dataset not in ("all", ""):
        records = [row for row in records if row["id"] == dataset]
    payload = {
        "records": records,
        "count": len(records),
        "total": len(datasets),
        "filters": {"market": market or "all", "dataset": dataset or "all"},
        "markets": markets,
        "datasets": datasets,
        "definitions": {
            "permission_state": {
                "unknown": "尚无证据表明已获授权，也未被拒绝；不得据此宣称有实时权限",
                "configured": "本机配置键存在，仅说明配置出现，不代表供应商授权或数据实时",
                "not_verified": "条件存在但未验证",
                "not_applicable": "该数据集不涉及此权限维度",
            },
            "evidence_state": {
                "implemented": "接口契约已在本机实现并可查看",
                "partial": "契约已实现但覆盖或授权不完整，缺口已逐项列出",
                "not_verified": "未验证，不补造实现",
            },
            "read_write_boundary": "只读目录；写入口需显式 POST，且不在本目录范围内。",
        },
        "limits": "本目录只描述已实现的接口契约与本机配置存在性；不验证供应商授权、不验证交易所实时权限、不发起外部请求。"
                  "配置出现、公开接口可访问、来源可用与交易所实时权限是四件不同的事。",
    }
    _assert_exportable({"records": records, "markets": markets, "datasets": datasets})
    return payload


def dataset_ids() -> list[str]:
    return [row["id"] for row in _datasets(set())]


router = APIRouter(prefix="/api")


@router.get("/data-capabilities")
async def data_capabilities(market: str = Query(default="all", max_length=32),
                            dataset: str = Query(default="all", max_length=32)):
    """只读能力目录。无外部请求、无任务、无模型调用、无券商账号。"""
    return capability_records(market, dataset)
