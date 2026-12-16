# Flash 实验协议 V3：显式类型与正文短ID约束（2026-10-26）

## 结论

协议版本从 `flash-format-lab:v2-object-pass-through` 升为
`flash-format-lab:v3-explicit-types-and-aliases`。本次只改提示首行的两处常量说明与版本号，
不修改 `build_messages` / `decode_output` 的行为，不放宽任何解码或业务校验，也不自动修补
模型输出。历史 V2 真实失败原文、费用记录与结论全部保留。

## 变更范围

1. **数组 horizon 类型说明**：`arrays_only` / `ids_and_arrays` 的五槽仍为
   `[event_id,direction,magnitude,reason,horizon]`，但在首行内明确
   `horizon必须为字符串，未知填unknown，不得为null`。`baseline` / `ids_only` 的原对象描述
   （`stock_impacts数组，每项含event_id、...`）保持逐字不变。
2. **正文短ID约束**：`ids_only` / `ids_and_arrays` 在原有
   `event_id和evidence_ids只复制输入中的e1..e6短字符串编号。` 之后新增一句：
   短编号仅用于结构化引用字段，`summary/reason/claim/pathway/confirmation/limitations`
   等正文不得出现 e1 等编号，改用可读事件名称/来源。`baseline` / `arrays_only` 无此句。

第一处修改位于 `IMPACT_ARRAY_SEGMENT`，仅在数组变体替换 `IMPACT_OBJECT_SEGMENT` 时进入首行；
第二处位于 `SHORT_ID_SENTENCE`（`SHORT_ID_REFERENCE_SENTENCE + SHORT_ID_BODY_SENTENCE`），
仅短ID变体追加。第一个换行之后的尾规则逐字保持；用户消息、输入全文与元数据不删改。

## 未改变的部分

- `baseline` 的 system 消息与生产 `QUICK_PROMPT` 逐字一致。
- `decode_output` 仍按原规则恢复长ID并拒绝坏形状：数组字段非字符串（含 `horizon=null`）
  继续报 `QuickWireError`；正文中出现的 `e1` 原样保留，不做改写或修补。
- 生产 `validate_quick_result`、`QuickReport`、生产提示与业务校验器均未改动；
  `horizon=null` 的对象仍被业务校验器拒绝。
- `runner` / `preflight` / 旧实验输出 / 账本 / `analyze` 未改动。版本号通过
  `runner.runtime_contract()` 进入运行时契约，旧 V2 契约在执行前被拒绝。

## 验证

```
.venv/bin/python -m pytest scripts/flash_format_lab/test_lab.py \
  scripts/flash_format_lab/test_preflight.py \
  scripts/flash_format_lab/test_protocol_v3.py -q
```

2026-10-26 DSH 离线实跑：**169 passed**（原 131 项 + 新增 38 项），退出码 0。
新增测试覆盖：四格式 baseline 原样、首行后尾规则逐字、输入不变、数组类型说明仅两个数组变体、
正文别名说明仅两个短ID变体、五槽名称不变、V3 版本进入 `runtime_contract` 且旧契约被拒绝；
合成 `horizon=null` 的 combined payload 被解码器与业务校验器同时拒绝，`horizon=unknown`
的独立合成合法夹具可往返；非法/重复/越界/数字或布尔 ID 继续拒绝；正文短ID不被解码器改写。

## 限制

- 未调用真实模型、未联网、未使用凭据、未启动收费实验；测试不能证明模型会遵守新增说明。
- 提示修改不是质量已通过的证据。V3 仍需真实新计划的筛选/确认/人工复核，生产保持不改。
- V2 已记录的失败与费用不回填、不重跑、不覆盖。

## 真实筛选与独立复核（2026-10-26）

按用户“不用等账单、继续调用”的授权，用原¥50隔离实验总额新建V3计划；七组事件与V2逐字相同，版本和文件摘要重新冻结，旧阶段不重跑。实际34次调用后正常结束：32 completed、2 eliminated、22 skipped。两个数组变体分别在social_mix把未核实的QCOM作者观点标成positive/low、mixed/low，违反本轮uncertain/unknown门槛，后续槽位全部跳过，没有重试/改标签。32个通过样本缓存复读同ID且额外模型调用0。

仅ids_only的baseline配对完成七组各两轮，机械候选成立；各组候选/基线耗时中位比值之中位为0.988794（筛选样本约快1.1%，不代表确认结果或稳定SLA），market和negation组比值分别约1.106/1.135。人工又在第8、44槽limitations中发现e1/e2/e3正文别名，未遵守V3自身正文约束。因此**没有人工批准候选，没有运行confirm，没有切换生产格式**。不将耗时较小或机械合格说成质量等价/提速达标。

人工复核还发现opinion_control的Discord事件在compact中缺来源标签，baseline/ids_only都曾将两条归属Reddit。原存储source确为Discord，输入builder只投影X/Reddit platform而未传source名称；这是输入缺失，不能归咎于压缩格式或模型本身。后续生产修复见[来源标签保留](QUICK_SOURCE_LABELS_20261026.md)，其缓存签名与执行契约均已验证；V3旧数据不能作为修复后当前输入的性能结论。

