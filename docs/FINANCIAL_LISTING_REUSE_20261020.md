# 财务读取复用新鲜报价标识 · 2026-10-20

问题：页面已有新鲜TradingView报价时，独立财务缓存miss仍再次查询scanner取得交易所标识，然后才取财务。原有同股票并发锁已经把6个冷请求合并为1次财务/1次scanner，本批不重新实现并发合并；减少的是这次重复scanner。

DSH Flash/Low实施主体；Codex独立补齐异常值保护、测试时钟与取消收尾后验收。代码仅新增`backend/marketpilot/financial_listing_cache.py`、`tests/test_financial_listing_cache.py`，并小范围接入`Service.financials`，没有改公共cached/bounded/quote/history策略、worker或前端。

## 读取路径与不变条件

当前`QUOTE_PROVIDER=tradingview`且财务自身缓存miss/过期时，只读现有`quote-v4:tradingview:<symbol>`。纯函数必须同时确认：

- Store二元缓存结构、更新时间有限且非bool，年龄0≤age<15秒；15秒及未来均拒绝。
- status只ok/partial，source精确为`TradingView authenticated scanner`或`TradingView scanner (anonymous)`；无fallback字段、无error。
- ticker严格等于当前代码，qualified只NASDAQ/NYSE/AMEX/CBOE且ticker一致，listing_exchange与prefix一致。
- retrieved_at是带时区的合法时间，年龄同样0≤age<15秒，不能用缓存写入时间掩盖来源已旧。

合格只返回qualified字符串，直接请求原财务worker。未命中、过期、错误源、坏结构或缓存读取异常，回到原来的两秒有界scanner路径；不猜NASDAQ，不用旧财务的公司代码补身份。当前provider非TradingView不读这个报价缓存。已确认ETF在所有缓存/来源调用前本地短路。

不写/删除/刷新quote缓存，不把报价金额、币种、抓取时间合并到财务；worker的身份校验、实际财务retrieved_at、dataset_hash和未核验字段原样保留。财务独立15分钟缓存、12秒全链预算、断连/取消回收、同key锁照常；不调用业务LLM、不写历史snapshot、不开额外任务。新的只读缓存线程取消后不会继续启动scanner或worker。

## 独立反例与回归

DSH到20步检查点停止（终态error），未另开会话绕过。初次日志为3 failed/48 passed：同一边界样本取两次实时时钟造成微秒级未来/过期误判；取消后新请求的预期仍要求scanner一次，但此时新鲜缓存理应跳过；取消测试还用了线程不安全的asyncio.Event.set与固定sleep。Codex改为一个固定时钟构造边界、线程安全事件与明确release/finished收尾，没有放宽产品校验。

Codex另外构造两项产品反例，先得到2 failed：source为列表会在frozenset检查时TypeError，超大整数时间戳会在math.isfinite时OverflowError；二者应当回原scanner而不是让财务读取失败。现对source先确认字符串，有限数值检查安全拒绝超大整数，并加入真实Store中的列表source回退测试。

修改前相关基线70 passed；独立修正后相关123 passed；再补实际dataset_hash保持和坏source集成反例，最终全量 `.venv/bin/python -m pytest tests -q` → **909 passed，41.09秒**，23条既有lxml弃用提示。新文件54项包含双时间/来源/身份拒绝、缓存只读、财务金额/时间/hash保持、6并发只1个worker、provider/ETF短路、财务cache hit不读quote、缓存读取异常、慢cache/scanner/worker取消传播与锁释放。前端未改，不重复构建。

## 前后实验

所有比较都通过真实Service与临时Store，保留相同已新鲜取得的同源报价；财务缓存从空开始，没有删除生产缓存。before从本批修改前冻结Service模块加载，after加载当前实现。

| 试验 | 修改前中位数 | 修改后中位数 | 下降 | 额外scanner |
|---|---:|---:|---:|---|
| 固定scanner等待120ms、财务40ms；每组5次、每次6并发 | 164.949ms | 45.018ms | 72.71% | 每轮1→0，财务始终1 |
| 真实公开来源；每组3次AAPL冷财务 | 777.654ms | 355.644ms | 54.27% | 每次1→0 |

真实六次财务dataset_hash完全一致，仍是独立匿名财务来源，抓取时间各自保留。初始页面报价获取不计入此处财务读取耗时。公网状态未控制、前后顺序固定，3样本不足以建立稳定性能百分比；只有合格报价缓存命中才省一次scanner，其他路径保持原行为。不能外推成整站、默认图表、Flash推理或Token费用下降54%。

## 执行成本与证据



## 托管重载与生产验收

全量回归通过后，以既有marketpilot_local.py停止并启动服务。生产AMZN财务缓存原先未新鲜命中；先取得TradingView报价并确认报价缓存满足新校验器，再读取财务，623.958ms返回ok、FY20/FQ32，实际财务抓取时间与报价时间分开，quote缓存payload与updated未被改写。这个单次AMZN耗时不与AAPL样本作百分比比较。SPY仍本地not_applicable（1.658ms）；默认AAPL日K仍Yahoo Finance、251条、ok。

重载前后32份历史payload、30个原归档hash全部保持，无新增归档；业务用量15、任务16/active0、归档操作0、业务预算未配置、自动标志true/effective budget_paused均保持。旧adapter/worker/API/前端与旧测试等15个已有文件对上一批交付hash保持。本批没有UI改动，未重复浏览器/构建验收，也不声称重新检查所有页面。

SEC原始财报结构化补充、PIT、DCF等其他缺口未因这项优化而完成。
