# 研究核心证据并行准备（2026-10-23）

## 已部署结果

Workspace原先先等quote/history/可选financial完成，再读取新闻证据。现将这两个独立I/O组同时准备，仍在全部完成后才调用原引擎。新闻、行情、财务的范围、顺序、引用归属、金额/时间字段和模型参数保持；不通过删输入、缩输出或换模型提速。

新闻只对显式news_request或既有managed Dexter路径读取，财务只对显式financial研究读取；普通Vibe无新闻请求时不增加NI访问，回测不走新准备阶段。event_ids原对象和顺序传递，不额外查询、复制选择或放大既有来源并发槽位。成功证据列表仍为news→quote→history→可选financial→identity→原日历/期权。

新job.timings.core_evidence_prepare_ms只记录本调用核心证据准备及必要收尾耗时，不传入模型evidence，不回填历史任务。失败/取消也记录；不等于全部准备、首token或引擎总耗时。

## 同源交替回放

同一进程交替运行改前完整Workspace/准备函数快照与改后版本，各7次。quote/history/financial/news各为100ms受控等待；财务使用上一轮真实AAPL响应的冻结副本，来源时间固定，模型用本地确定性替身。临时Store独立保存任务，不触碰生产库。

| 阶段 | 改前中位 | 改后中位 |
|---|---:|---:|
| 开始准备到假引擎进入 | 236.535ms | 129.280ms |
| 完整本地任务（含临时持久化） | 246.144ms | 137.858ms |
| 新核心I/O准备计时 | 未记录 | 102.100ms |

到假引擎前约减少45.3%。每次仍各读取四类来源一次，原selected-b/selected-a顺序保持；14份送入模型的evidence逐字段相等，SHA256均为 `ac406d6ce879007567313db80641ddaaf91545faf5e6a5907419781d4d72d242`。不是只比较ID或计数。

此为本地受控延迟样本，并非实盘网络长期分布；没有生产收费模型请求，不能外推Flash供应商生成速度、首token、整站或每种任务的端到端节省率。日历/期权等后续阶段未在本轮重新编排。

## 取消与异常修复

独立反例复现：父取消经gather先传播到子任务，再由收尾逻辑二次cancel，会打断子任务带await的finally，出现closed列表为空。修复为拥有原聚合Future的句柄、shield正常等待，再由拥有者统一发出取消并完整等待。中间仅shield还出现“_GatheringFuture exception was never retrieved”，因此_settle_all同时等待原聚合Future，消费其最终异常；最终重复取消的独立检查及loop exception handler均无未处理Future。

该修复也覆盖既有prepare_market_research的同一取消边界，仅更改等待/收尾，不改财务读取、选择、口径或结果。同步创建错误、新闻/quote/history失败保留原异常类型，不包装ExceptionGroup；取消或失败的准备不调用模型。

## 验收与部署

- 修改前相关62项通过。
- DSH未交付测试文件，首次定向命令因文件不存在未运行；Codex补专项。新测试首次收集误用pytest保留参数名request，改为news_request后重跑，收集失败记录保留。
- 最终相关 **75 passed**，新增13项覆盖四源event barrier、模式准入、原ID对象、证据顺序、同步/异步错误、重复取消的异步finally与无Future警告、回测不变、准备计时及不进入模型输入。
- 全量 **1519 passed、35 warnings、54.31s**（同前34条lxml提示＋重复ZIP夹具1条）。
- AST比对：Workspace仅execute；financial_research新增组合helper，既有prepare_market_research/_settle_all只改等待和收尾；财务选择/引用、模型/预算、API和前端均未改。
- 已通过原托管launcher重载，真实health=ok、AAPL情报可读；32历史payload、34归档hash、业务用量15、任务16/active0、archive_operations0、未设业务预算/budget_paused保持。后台来源采集的原策略不改。
- 无前端变化，未重复build/布局验收。未运行生产研究，运行路径的验证来自实际Workspace＋临时Store＋受控来源/假模型，不能称真实收费研究端到端验收。

## DSH、余额与费用


官方用量页04:06:16.999Z（北京时间12:06）刷新现金¥42.50／赠金¥28.47；发送前即时guard检查年龄30.825秒，终态会话审计亦在一小时内。用户DSH不限额授权沿用，业务额度仍暂停。未命中26353／命中961664／输出10485 token，按预检假设2/0.04/8元每百万估价 **¥0.17505256**（计划¥0.35，非硬限额、非账单、不含辅助调用）。

