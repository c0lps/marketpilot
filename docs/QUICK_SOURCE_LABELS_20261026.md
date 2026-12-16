# Flash 快析输入中的来源标签（2026-10-26）

状态：输入投影、审计记录与实验契约接线已完成；本文件只说明边界，不宣称质量或速度提升。

## 字段语义

- `source_label` 是存储事件里**已有的**非空白 `source` 字符串，按 Unicode 码点原样取前 160 个；它只表示该事件所附带的来源名称。
- 缺失、空串、全空白、非字符串一律不产出标签；不会从 URL、标题、事件 ID 或对象字符串推断来源。
- `source_platform` 保持原规则，只允许 `x` / `reddit`；新增标签不增加平台权限，也不引入 Discord API 或采集能力。
- 标签不改变提示版本、标题/摘要上限、信任级别、时间语义与评分字段；它不是独立核实。

## 审计记录

每条 `selection.events` 行在发送了标签时才带 `source_label_available_chars` / `source_label_sent_chars` / `source_label_truncated`；`input_scope.source_label_truncated` 只在真的截断时出现。`scope_note(selection)` 只写记录到的标签条数与截断条数，并保留“不代表已读原帖或全文”的边界；旧版 selection 删除新字段后仍按原范围说明输出，部分损坏的标签元数据则保守返回空串。

## 缓存与实验契约

- 有 `source` 的事件现在会进入 compact，原先未包含标签的输入签名会变化，旧报告保留不动。发送给模型的标签内容变化会改变签名；仅160字符上限以外的未发送尾部变化，不能据此声称签名一定变化或模型读到了尾部。
- 实验预检的运行时契约新增 `quick_input.py` 的真实文件 SHA-256。旧计划缺少该摘要，会以 `contract_files_missing` 被拒绝（仅 dry-run 的 legacy 例外仍保留）；只改该文件摘要则以 `contract_file_drift` 拒绝。修复方式是重新 `prepare`，不能重放旧计划。

## 验证与限制

- 开发测试：`tests/test_quick_source_labels.py` 20 项；相关来源测试（含 `test_quick_input_scope.py`、`test_flash_path.py`）51 项；实验测试 `test_lab.py`/`test_preflight.py`/`test_protocol_v3.py` 170 项；全部 backend 测试 `tests` 1971 项通过。
- 全部使用合成事件与临时存储，未调用真实模型、provider 或网络；签名测试走真实 `NewsIntelligence.quick_inputs` 与 `evidence_status`，只替换事件来源。
- 未验证真实模型对标签的解读是否正确，也未验证真实采集里的来源名质量；旧缓存是否失效由 compact 内容决定，本说明不承诺任何覆盖或准确率变化。

## 独立验收、单例真实调用与部署

Codex独立实跑新20项通过，核对DSH原始日志：实验170 passed、全后端1971 passed/35条既有lxml警告，实际退出0。预检旧V3计划以contract_files_missing拒绝，新quick_input依赖不会被遗漏。原source投影主体与stage1原件哈希一致，没有为通过测试重写主体。之后通过既有launcher受控重载服务，健康检查通过；生产预算仍未配置，自动分析有效状态budget_paused，原生产业务usage15/任务16/活跃0/32目标快照/34归档保持。

按用户原¥50临时实验额度，另做1次原格式真实Flash来源功能验收（不是速度对照试验）：真实NI/LLM/预算链，冻结的两条合成材料source分别Reddit、Discord；实际发送的compact保留两者，输入与消息一致性有断言。job completed，原ID完整、两条标签仍uncertain/unknown；首次端到端3294.428ms，缓存复读命中同ID、额外模型调用0。原输出只泛称社交媒体，没有再错误说成全部Reddit，但也没有逐项复述平台；**这一例不能证明平台理解准确率，也不能证明提速**。不改写原输出，不新增Discord API或采集权限。

单例后隔离账本134条（133 settled、1 uncertain），含原取消项保守¥0.034768；跨日保守累计¥0.668712，原¥50总额保持，review按用户明确授权解除不代表费用已核实。Source修复两批DSH费用高峰已知估价合计¥0.50164848，非官方账单，与业务实验分账。第一批30步检查点只交主体，第二批正常完成测试/依赖/说明，未把前批改记完整。

