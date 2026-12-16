# 宏观新闻关联质量修复（2026-10-21）

检查点文件。状态：实施与定向验证完成，待 Codex 全量回归/部署。

## 目标

现有 `NewsIntelligence.matches` 把宏观来源条目的 `kind`（policy/supply/shock）直接当作宏观关联证据，
再加上一条很窄的本地事故黑名单，导致普通刑事、诈骗、袭击议员、心脏病、文化争论、本地招聘会等
标题被误判为宏观关联。官方来源本身不能证明经济传导，`kind` 也不等于宏观重要性。

本次改为：仅当标题命中**明确的宏观传导通道**时，宏观来源条目才进入宏观关联；
标题级结果只是**规则候选**，既不是事实认定，也不构成任何公司直接暴露的证明。

## 设计

- 新增 `backend/marketpilot/macro_relevance.py`，纯函数 `macro_channel(title) -> str|None`。
  不访问服务、配置、缓存或模型；非字符串输入返回 `None`。
- 通道（短中文标签，按顺序取首个命中）：
  1. 货币政策：Fed/FOMC/央行决议、利率、货币政策、基点（含美联储中文字样）。
  2. 通胀数据：CPI/PCE、物价指数、通胀报告/数据。
  3. 就业数据：非农、失业率、就业报告/数据、jobless claims（`payroll software` 等消费语境外）。
  4. 增长与消费：GDP、经济展望、贸易差额、个人消费/收入。
  5. 贸易与关税：tariffs/关税。
  6. 经济制裁：需经济/贸易/行业/银行/能源等宏观语境，个人或本地制裁不算。
  7. 芯片与半导体供应：需工厂、供应、短缺、停产、出口等传导语境，`chip shop` 不算。
  8. 能源供应：油、原油、LNG、天然气等 + 价格/供应/中断等传导语境。
  9. 航运通道：霍尔木兹、红海、苏伊士，或航运 + 中断/袭击/封锁。
 10. 系统性金融：银行挤兑、银行业危机、主权/债务违约、信用/金融危机、市场崩盘、熔断。
 11. 美债与利率市场：Treasury/bond yields、美债/国债/债券收益率。
 12. 地缘冲突：主要冲突地区/国家 + 入侵、战争、军事行动、导弹/空袭、冲突升级；仅有 attack/war 等泛词不算。

- `news_intelligence.py` 仅在 `item['scope']=='macro'` 时调用该函数，移除旧的 `kind` 兜底与
  窄黑名单；公司、底层公司、自定义主题、排除词与拒绝规则的优先级保持不变，社交摘录仍不能外溢。
- `merged_events` 对宏观命中追加可选字段 `macro_channel`，并把 `association_note` 改为
  `宏观关联（<channel>，规则候选），尚未确认公司直接暴露`；其他匹配分支与存储行、历史报告、
  自动签名、数据结构均不变。

## 改动路径（仅 4 个）

- 新增 `backend/marketpilot/macro_relevance.py`
- 修改 `backend/marketpilot/news_intelligence.py`（import、matches 宏观分支、merged_events 两个字段）
- 新增 `tests/test_macro_relevance.py`
- 本文件 `docs/MACRO_RELEVANCE_20261021.md`

## 验证计划

- 纯函数：简报 10 条负例全部 `None`，17 条正例全部返回候选通道；身份子串
  `award`、`leadership`、`chip-shop`、`sanctionsatlocalsportsclub` 不命中。
- 集成（真实 `NewsIntelligence` + 临时 `Store`）：本地诈骗被移除、公司 AAPL 诈骗保留、
  自定义主题 opt-in 保留、排除词最高优先级、社交摘录不外溢、原有官方宏观数据与真实战争仍命中、
  `source_primary=True` 的银行收购仍不自动接受、宏观事件附带通道与候选声明、排序/去重/120 上限/
  公司范围不变。
- 定向测试：`.venv/bin/python -m pytest tests/test_macro_relevance.py tests/test_news_intelligence.py
  tests/test_news_ingestion_quality.py tests/test_social_material.py -q`。
- 不做全量测试、build、启动服务、实际网络请求、生产写库。

## 已知限制（意图内）

- 纯标题规则，召回不可能完备；未命中不等于无关，命中也不等于已确认影响。
- 不做概率、评分、价格影响或 LLM 判断。
- 不因来源是 BBC 就整批过滤；真实系统性风险与重大战争仍保留。

## 实施结果（2026-10-21）

- 新增 `backend/marketpilot/macro_relevance.py`：13 个候选通道有序匹配，纯函数，非字符串/空白返回 `None`。
- `news_intelligence.py` 仅 3 处改动：import；`matches` 删除 `kind` 兜底与窄黑名单，改为
  `item['scope']=='macro'` 时调用 `macro_channel(title)`；`merged_events` 追加
  `macro_channel` 与带通道的 `association_note`。公司/底层/主题/排除/拒绝优先级与合并、去重、
  排序、120 上限均未改动。
- 新增 `tests/test_macro_relevance.py`：10 条指定负例 + 4 条同形负例 + 17 条正例 + 4 个身份子串
  + 非字符串输入 + 集成（本地诈骗移除、公司 AAPL 诈骗保留、主题 opt-in、排除词优先、社交摘录
  不外溢、官方宏观数据与真实战争保留、官方银行收购不自动接受、去重/排序）。

## 验证结果

    .venv/bin/python -m pytest tests/test_macro_relevance.py tests/test_news_intelligence.py \
      tests/test_news_ingestion_quality.py tests/test_social_material.py -q
    152 passed in 3.38s

补充相关序列测试（不在简报定向命令内）：

    tests/test_flash_event_selection.py tests/test_news_impact_labels.py \
    tests/test_news_heat_pipeline.py tests/test_tradingvane_priority.py
    69 passed in 1.94s

未执行：全量测试、build、server、实际网络、生产写库、replay/状态保护脚本（Codex 负责）。

## Codex 独立修正与冻结数据回放

DSH在28步检查点停止，产物与定向结果已保存，未正常完成会话；没有另开模型会话绕过步数。Codex独立补测先得到3失败/12通过：战争纪念馆误判、Bank of England与ECB利率漏判。已扩展央行名称，地缘规则改为明确军事行动／冲突升级／停火，删除仅“国家＋war/strike”等泛词的准入；航运也需受阻／袭击等通道条件，不因红海地名就命中。新增关键矿产供应通道，避免稀土出口停供被误归到泛地缘冲突。额外覆盖体育私人生活、劳动罢工、油画、游轮旅游及中文风景画等反例。

最终定向175项通过。规则结果仍是标题级候选，未来变化、纪念性语境和隐含传导不保证全部识别；没有进行全文事实核验或评估股价影响。

冻结2000条生产行的只读副本，其中宏观源61条；AAPL旧宏观命中8条。5个标的（AAPL/NVDA/TSLA/MSFT/XLK）相同回放中：

- 原有company/underlying/theme匹配和全部非macro来源行的匹配保持一致。
- 移除7条泛风险误关联：刑事诈骗、袭击议员、鲨鱼袭击、运动员私人生活、竞选人身攻击等。
- 保留关税诉讼为贸易与关税候选，新增识别1条胡塞导弹袭击报道为地缘候选；这不是仅减少条数的过滤器。
- 没有删除采集资料、修改历史报告、增加模型请求或改变业务模型预算。

5轮AAPL全2000行纯匹配中位9.169→12.492ms。规则更细带来约3.3ms局部扫描开销；本轮目标是减少无关输入，不声称Flash延迟或费用节省比例，也不把上述小样本当普遍准确率。


沿用用户不限额DSH授权，官方现金42.50元核验06:44:13Z、提交07:36Z仍在1小时内；主循环27,419未缓存输入/1,539,072缓存输入/23,076输出tokens，按预检假设高峰单价2/0.04/8元每百万tokens估算约¥0.301，非官方账单，可能不含辅助调用。业务模型预算未设置，自动快析仍保持budget_paused。

最终部署／全量／页面结果见[验收记录](ACCEPTANCE.md)。

最终全量1261项通过，34条既有同类lxml弃用提示。后端已托管重载；真实AAPL接口112条、宏观候选2条，关税说明与待核实边界在页面显示，误关联负例不再返回。1280/390px无横向溢出，控制台0错误，临时页与视口已恢复。保护复核：32历史payload、30归档hash、业务用量15、任务16/active0和预算状态保持。本轮没有前端源文件修改，未重复构建前端。
