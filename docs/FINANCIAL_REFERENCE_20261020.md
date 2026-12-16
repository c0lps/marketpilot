# 标准化财务参考：实施与验收 · 2026-10-20

已由 DSH Flash / Low 主体实施，Codex 独立检查、修正并验收，已托管重载至 `http://127.0.0.1:8787/`。
入口为“个股行情 → 财务参考”，API 为 `GET /api/fundamentals/{symbol}`。没有新增依赖或配置凭据。

## 功能与来源

参考星标 [deepentropy/tvscreener](https://github.com/deepentropy/tvscreener) 的财务字段与公开协议，复用本项目已固定的 `@mathieuc/tradingview@4.0.0`，没有安装或复制 tvscreener 包。读取 TradingView 匿名标准化财务金额，FY/FQ 在一次请求中返回；它是补充参考入口，不替代原始申报。

9 个指标覆盖营业收入、净利润、经营现金流、资本开支、供应商自由现金流、总资产、总负债、总债务、现金及短期投资。字段定义唯一保存于 `workers/tradingview-history/financial_fields.json`，Node 与 Python 共用；金额保留绝对原值，不再乘百万，不另造 FCF 公式。负值、0 有效，缺值/非法值保留 null；页面按亿/万显示，悬停保留原值精度。

页面首次只显示最新6个期间，可逐批加载全部；FY/FQ、利润表/现金流/资产负债切换纯本地完成。进入该页才发财务请求，默认首屏不读取；独立缓存15分钟，页面5分钟刷新，切走解除订阅。不会把新财务查询加入 Flash 热路径、默认行情、历史图表、研究提示词或保存的回测。

同日后续已减少一次重复scanner查询：当前报价源为TradingView时，只复用15秒内、同源且身份严格匹配的报价缓存中的交易所标识，不写报价缓存，不借用报价金额/币种/时间。原来直接解析交易所的路径仍作为不合格或缺失缓存的回退；[实现、回归与前后实验](FINANCIAL_LISTING_REUSE_20261020.md)。

## 数据质量核验

公开配置目录4318行；本轮只选择9个金额字段，不把目录行数当已接入指标数量。真实样本是 AAPL、NVDA、BABA、SPY；以下只适用于本轮样本，不是全历史审计。

| 标的 | FY / FQ期间 | 有效/可对齐金额单元格 | 结果 |
|---|---|---|---|
| AAPL | 20 / 32 | 468 / 468 | ok |
| NVDA | 20 / 32 | 468 / 468 | ok |
| BABA | 15 / 32 | 396 / 423 | partial，27个缺值不补零 |
| SPY、TSLL | 0 / 0 | 0 / 0 | not_applicable；本地确认ETF直接返回，无scanner/worker调用 |

“可对齐”指有效期间×9，不是原始财报完整度。指标数组必须与期间数组同长，否则整列置空并记问题，不猜测对齐；重复、乱序、未来、非法期间被拒绝。stock 与 dr 可提供参考，fund/etf 不套公司报表；未知身份保持未知。TSLL只给出底层TSLA入口，`underlying_lookup=not_performed`，不自动代查或加入自选。

重要反例：

- AAPL供应商来源标签2025/锚点2025-09-30，发行人财年结束实际为2025-09-27；其年度营业收入416,161,000,000、净利润112,010,000,000 USD与原表按百万换算的样本相符。[Apple原表](https://www.apple.com/newsroom/pdfs/fy2025-q4/FY25_Q4_Consolidated_Financial_Statements.pdf)
- NVDA供应商标签2025/锚点2026-01-31，对应发行人FY2026、结束日2026-01-25；营业收入215,938,000,000、GAAP净利润120,067,000,000 USD与原表样本相符。不能强制标签年份等于锚点年份，也不能统一加一年。[NVIDIA原始披露](https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Announces-Financial-Results-for-Fourth-Quarter-and-Fiscal-2026/)
- BABA供应商金额为USD，不代表发行人报告币种或已验证的换汇基础；供应商经营现金流与发行人便利USD列不完全相同，不据此补发行人币种或FX。[Alibaba原始披露入口](https://home.alibabagroup.com/en-US/document-1991237455038119936)

因此，`source_period_anchor`、`provider_period_label`单独显示，`reported_period_end`、`published_at`、`filed_at`、`issuer_reporting_currency`、`fx_rate`保持null，`fx_conversion_verified=false`；`timestamp=null`，retrieved_at只表示抓取时间。`eligibility.point_in_time`及`eligibility.valuation`均false。来源链接为同标的TradingView财务页面，不伪造SEC accession。

## 隔离与资源控制

- 独立one-shot Node进程，与图表worker不共享会话；一批字段一次getQuotes，完成后退出。
- 适配器单并发、最多32个pending，排队与执行合计10秒，服务总预算12秒；超时/排队取消/请求断连/关闭均等待清理和回收。
- 复用既有子进程环境策略并再次按白名单收紧；不继承HOME、模型密钥或NODE_OPTIONS，匿名authToken，debug=false。只验证依赖固定4.0.0，不自动安装。
- stdin≤4KiB，stdout单帧≤2MiB，严格校验id、symbol、EOF、退出码；来源异常不导出原始stderr或秘密。
- 独立缓存`financial-reference-v1:<symbol>`；dataset_hash绑定数值、币种、期间和指标定义，不含抓取时刻；不写历史snapshot或业务LLM账本。
- 能力目录新增`financial_reference`，状态partial；研究准备只声明可查的补充证据，保持原始申报需求，ETF底层证据只归于底层公司。目录/preflight无网络或模型调用。

Codex独立修正：stdout尾随内容从无界read改为read(1)，不等EOF即拒绝；Node等待stdout写入回调，避免大包未flush就exit；重复指标id/stem在spawn前拒绝；hash绑定来源字段定义。真实Node+400KB合法大帧+慢消费者回归通过。页面补齐缺失ticker/非法状态回执拒绝、unavailable残留金额隐藏、失败原因缺失的回退文案和底层按钮说明。

## 已执行验收

- 修改前相关基线82项通过；DSH后端首批130项，独立补反例后相关134项通过。前端静态能力/preflight相关34项通过。
- 最终完整后端：`.venv/bin/python -m pytest tests -q` → **855 passed，38.63s**，23条既有lxml弃用提示。
- `node scripts/check_financial_reference.cjs`、`check_client_requests.cjs`、`check_chart_viewport.cjs`通过。检查实际转译TSX的状态变化，不仅匹配源码字符串。
- `npm --prefix frontend run build`通过。新增财务页保持lazy加载，构建兼容资源保留机制照常运行。
- 生产API：NVDA首次1087.69ms、缓存5.63ms；BABA首次957.42ms；AAPL已暖缓存4.90ms；SPY/TSLL本地不适用响应2.37/1.97ms。此前独立worker样本约566–697ms。均为小样本、不同缓存条件，不是稳定SLA或整站/Flash提速承诺。
- 真实浏览器：AAPL、NVDA、BABA有对应表格；BABA部分可用、原币种未知与27个缺值计数正确。FY/FQ/分组切换和“更多期间”经CDP计数新增财务GET为0；FQ显示6→12→18→24→30→32，切FY恢复6。ETF底层请求点击前只有TSLL，点击后才出现TSLA，自选仍4只。切走卸载财务组件、恢复默认history请求；控制台0错误。
- 1280px文档宽度1280；390px文档宽度390，资产负债表内部宽551/容器338，页面无横向溢出。已保存桌面/手机截图，临时QA页关闭、视口恢复。
- 重载与验收后：32份历史payload哈希、29份原归档哈希保持；后台另新增1个news-revisions归档。任务16/active0、业务用量15、归档操作0；业务预算仍未配置，自动标志保持true/effective budget_paused。未启动付费业务模型、交易、发布或推送。

## DSH记录与费用口径

- 两批cwd均确认本项目，source_metadata均deepseek-flash；界面选择Flash/Low。按已核验价目复算主循环空闲价合计约 **¥0.55084**，峰值价约¥1.10169，排除标题等其他调用，**不是官方账单扣款**。没有新增预算或充值。


## 仍未完成

SEC原始申报结构化补充尚未接入；未配置真实联系身份`SEC_USER_AGENT`，没有编造邮箱或启用付费数据。供应商标准化金额不能确定原始披露日期、原币种或FX；当前也未做完整财务审计、Point-in-Time历史重建、DCF或组合收益计算。匿名公开读取成功不证明商业授权、交易所实时权限或长期可用性。
