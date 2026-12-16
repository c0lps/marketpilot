# Flash 四格式实验室

Flash 快速初筛在四种 wire 格式（`baseline` / `ids_only` / `arrays_only` / `ids_and_arrays`）
下的真实代价实验：只替换给模型的 messages（短ID e1..eN 与数组描述），输出解码回原结构后
仍由既有 `validate_quick_result` 唯一裁定。默认 **dry-run**，不联网、不真实计费。

## 1. CLI

- `prepare`：从公开夹具与合成控制案例冻结 7 组输入，写 `plan.json` / `frozen-input.json`。
- 离线预检：`.venv/bin/python scripts/flash_format_lab/runner.py preflight --out DIR`；通过退出0，不合格输出稳定code/field并非0退出，不查询配置/余额或初始化预算。
- `run`（screen 阶段，7 组 × 4 格式 × 2 轮 = 56 槽）：`.venv/bin/python scripts/flash_format_lab/runner.py run --out DIR --ledger DIR [--execute]`。
- `confirm`（7 组 × 2 格式 × 3 轮 = 42 槽，需显式候选）：`… runner.py confirm --out DIR --ledger DIR --candidate ids_only [--execute]`。
- 分析：`.venv/bin/python scripts/flash_format_lab/analyze.py --out DIR`，在 DIR 写 `analysis.json` 与 `report.md`。

## 2. 输入与合成边界

夹具 `fixtures.json` 只描述分组、来源案例 ID 与预期元数据；公开正文与合成控制案例正文由
`prepare --public-source` / `--control-source` 读入后冻结。`user_material` 材料（观点/传闻/
否定/注入控制）的方向与幅度一律 `uncertain`/`unknown`。开发测试使用真实
`NewsIntelligence + LLM + LLMBudget + Store`，但以 `httpx.MockTransport` 与合成 key 喂模型，
`balance` 不联网、只写 `tmp_path`，不写生产 `data`、不碰账本历史。

## 3. 阶段门槛与成本统计

screen 每组每格式须完整 2 轮、机械门槛（protocol/coverage/social）全过；候选按七组
「候选/基线耗时中位比值之中位数」排序，距最快 ≤0.03 时优先 `ids_only`、`arrays_only`、
`ids_and_arrays`。confirm 需 3 轮全过、≥5/7 组更快、七组比值中位 ≤0.90、无组 >1.10、
输出 tokens 比值中位 ≤0.90。

成本分三栏报告、不合并：`usage` 已知小计（`is_total=false`，不是总费用）+ 调用但无法计价
的未知条数 + planned/skipped 未请求条数；`reservation` 只对显式 `estimate_cny` 求和并单列未知。
双 cache 字段都缺按全 miss 估价，单字段缺/total 不符/cache 不符/负数/bool 一律返回 `None`
（不记 0）。重复行、以及 key 不在期望 schedule 的额外行都不计价；额外行仍淘汰对应候选。
非法 confirm 候选（缺值/未知串/`baseline`）保守 `keep_baseline`，不崩溃。

## 4. 实际离线检查

主命令：`.venv/bin/python -m pytest scripts/flash_format_lab/test_lab.py scripts/flash_format_lab/test_preflight.py -q`。
2026-10-25 DSH实跑66项通过，真实试验发现的小修和4项反例加入后 **70 passed**。覆盖：四格式往返、坏引用/映射、输入隔离、提示尾保留；完整
screen（费用/恢复ID/cache 零调用）、候选淘汰、baseline 失败、禁止重跑、started 中断、跨日
累计 50、>100 usage 差分、preflight 异常、初四槽 CONTINUE/EOF；取消与异常后的费用保留；
排名/并列/缺槽/重复/baseline 坏槽；usage 手算（200 prompt=50hit+150miss、100 completion →
¥0.001102 高峰）与各类不可计价反例；assess 已知/未知/未请求分列、重复与额外行不抬价；
arrays 淘汰而 ids_only 仍可入选、confirm 用存活候选；running/缺 metric/NaN/bool/social 未过
保持 pending；`render_report` 含三栏文案、`main` 落盘 `analysis.json` / `report.md`。不跑全量
项目/build。

收费前契约预检新增61项开发测试，合计131项通过。新计划冻结提示、协议、报告schema与执行文件摘要，screen/confirm均校验完整槽位与费用参数；循环发生代码漂移即封存、停止后续请求。旧计划缺契约仍可分析/dry-run，但不能收费执行，不自动迁移历史。独立反例确认坏计划在配置、余额、预算和模型调用前停止。预检通过只表示结构与版本一致，不代表事实正确、质量合格或提速成立。

## 5. 真实试验状态与生产边界

开发测试不联网；Codex随后启动两版真实筛选，共47次调用。V1发现对象额外字段被实验适配器误拒，修复为只恢复引用、交原业务校验器裁定，并在新版本独立目录验证。V2发现候选格式错误后未跳过后续槽，已中止并修复所有失败淘汰、阶段异常封存和禁止中断续付费。失败原文与费用保留，阶段未改记成功。该时点的费用暂停是历史状态；2026-10-26用户已明确按保守费用继续原隔离额度，旧未知费用仍计入且未核账，原¥50总额不因换日重置。生产预算没有开启。`pending_manual_review`仍需人工签核，不自动confirm/上线。

2026-10-26当前实验协议为V3，全部实验测试170项通过。真实V3筛选34次，两个数组变体社交保守性失败、短ID正文仍有别名且筛选耗时未显示合格收益，人工不选候选、confirm未运行。另修生产输入source_label保留与quick_input.py执行依赖摘要，旧缺依赖契约的计划不能收费执行，须重新prepare；旧数据仍可分析。详情见docs/FLASH_PROTOCOL_V3_20261026.md、docs/QUICK_SOURCE_LABELS_20261026.md，静态测试或单例验收均不代表总体质量/提速通过。
