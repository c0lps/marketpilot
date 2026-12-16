# 标准化财务参考进入显式财务研究（2026-10-23）

后续已将市场/财务与新闻两个独立准备阶段并行，本文末尾“新闻阶段仍在其后”为本批历史状态；最新取消与速度验收见 [并行准备记录](PARALLEL_RESEARCH_EVIDENCE_20261023.md)。

## 已部署结果与使用

研究台现有“研究类型 → 财报基本面”（`research_profile=financial`）会准备一份`financial_reference`证据，交给原研究引擎。一般研究、短期新闻快析与回测不新增该读取；收费准入、模型和生成参数不变。当前业务日金额未设置，因此本轮没有启动生产收费财务深研，也不声称验证模型解释或预测质量。

免费核对入口：`GET /api/research-financial-context/{symbol}`，例如 [AAPL](http://127.0.0.1:8787/api/research-financial-context/AAPL)。此接口不调用模型、不创建任务，不读取业务额度；复用已有Service.financials缓存/数据源，缓存可能更新。原始财务页面与接口不变，原研究预检仍是纯本地规划，不隐式抓取。

## 修复的断点

旧Workspace即使research_profile=financial，也只准备新闻、行情与身份及可选日历/期权。临时真实Workspace任务回放中，财务读取次数0，报告证据没有financial_reference；改后次数1、原证据之外增加该工具，一般模式仍为0。

9项标准化金额复用已验证的TradingView源/固定manifest，不部署新平台，不重新实现指标计算：营业收入、净利润、经营现金流、资本开支、供应商自由现金流、总资产、总负债、总债务、现金及短期投资。只取本源最新2行FY／4行FQ，保持原顺序和值，包括负值、0与null；不按来源锚点推算发行人财年结束或发布日期。

## 来源、口径与身份

- 保留金额币种与报价币种为两个字段，不互相填充；发行人币种、FX、披露/申报/官方报告期结束日期按此源契约保持未知。
- 公司代码必须与目标股票一致（包括NASDAQ:AAPL等限定代码），来源链接必须是同一公司TradingView财务链接；错误股票、NaN/布尔金额、无币种金额、错期间/乱序/超大数组、非法时间/指纹拒绝。
- 成功/stale保留原retrieved_at、timestamp=null；新增prepared_at表示本次整理时点。没有源时点就保持null，不把准备时间当供应商抓取时间。stale不被改写成ok；真实不可用使用固定unavailable说明。
- 保留原始全数据集指纹`source_dataset_hash`，另以有界选段、目标、币种和范围元数据计算`selection_hash`。两者不是同一数据范围；不把选段hash冒充原始申报认证。
- `data.quality.scope=selected_rows_only`，可用/缺失金额格计数只针对本次6行。FY/FQ的source_row_count与selected_row_count分别说明原数据量和选段量。
- 已知ETF/基金（包括TSLL/XLK）本地返回not_applicable，不读取提供商、不自动代查底层，`underlying_lookup=not_performed`。
- eligibility.point_in_time与valuation保持false：不是原始申报、共识或已核验估值数据，不能用于DCF/估值/点时回测。报告历史的系统限制面板也保留这些说明，即使源status=ok。

## 准备链路与报告引用

quote、history与可选财务读取并发准备；本次新建任务拥有句柄，任一失败/父取消后取消并等待其余任务，复用已有accepted_work清理设施。财务读取6秒协作预算，普通异常/超时安全降级；不启动常驻后台任务。底层Service已有共享缓存与worker资源策略沿用，不声称取消一个调用就回滚已接受的缓存工作。

新闻证据准备仍沿用原Workspace后续阶段，本轮没有把所有新闻/财务读取重排为同一个并发批次，不能承诺总准备时间不增加；财务冷读取可能增加等待。之后若继续优化整条链路，应在不改变证据选择和取消语义前提下验收该阶段关系。

证据深研只有实际输入该工具时才接受financial_reference引用，报告显示“标准化财务参考证据”，不会错误标成“历史K线证据”。错股票输入在模型调用前拒绝；固定提示说明供应商期间/币种/缺值/适用限制。原schema、三时间尺度、引用校验、模型、max_tokens=3600、timeout=80及外围120秒保持。LLM文字仍需核对，不因ID校验就认证因果或财务结论。

## 实际数据与验收

本轮现有AAPL财务接口实际只读请求1915.67ms，返回source=TradingView standardized financial reference (anonymous)、NASDAQ:AAPL、USD，20行FY＋32行FQ、468个可用金额格。来源 [TradingView AAPL financials](https://www.tradingview.com/symbols/NASDAQ-AAPL/financials-overview/)，供应商期间与披露时点限制仍适用。

冻结同一响应回放：取2FY＋4FQ共54格，原值/负值/null日期逐字段相等、原对象不变。JSON字符量27572→5542，仅说明新增研究上下文被限制，**不是此前模型费用下降**（旧研究根本没有这些财务数据）。

托管重载后真实免费入口：AAPL 6.528ms（命中既有财务缓存），status=ok、54/54格、原retrieved_at=2026-10-23T01:55:25.621465Z，prepared_at为02:09:28.643476Z；TSLL1.421ms，not_applicable、0行、retrieved_at=null且没有代查底层。该暖样本不是提供商冷延迟SLA。

- 修改前相关45项通过；最终新旧相关71项通过，完整后端 **1506 passed、35 warnings、53.72s**（同前34条lxml提示＋重复ZIP夹具1条）。
- 新测试覆盖2FY/4FQ与9项金额、0/负数/null、两种币种、来源/选段hash、错误归属/单位/期间/顺序、stale、ETF、错误/超时、并发启动与取消收尾。
- 实际ASGI新GET路由正常，错误代码422、ETF无提供商读取、断连499并清理本调用财务任务；模型/预算/Store guard不被访问。
- 临时Workspace金融/一般模式证据注入差异、预算为空时先拒绝收费启动均验证；假LLM仅在工具存在时可引用financial_reference、正确标签与原调用参数保持。真实收费模型未运行。
- AST比对：Workspace仅execute/view；NI仅evidence_deep与内嵌references；App仅新增路由，既有接口函数未改；Service/adapter/worker及前端冻结不改。
- 已原托管launcher重载；32历史payload、34归档hash、用量15、任务16/active0、archive_operations0、未设业务预算/budget_paused保持。无前端修改，未重复build/声称新增UI布局验收。

## DSH角色、额度与证据


官方余额2026-10-23T01:53:36.479Z刷新现金¥42.50、赠金¥28.81；发送前即时guard年龄32.621秒，终态会话时间审计32.745秒，满足一小时规则。用户DSH不限额授权沿用，不改变业务模型额度。主循环未命中41108／缓存命中1804288／输出22832 token，按预检假设2/0.04/8元每百万估价 **¥0.33704352**；计划¥0.60不是硬上限，估价非账单且不含辅助调用。

