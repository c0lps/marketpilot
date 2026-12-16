# 具名 JSON 去冗余实验（2026-10-27 初稿）

状态：**四次真实探针完成，人工门槛未通过；候选未上线。** screen/confirm 未启动。
下方保留实施时说明，最新验收结果见末节。生产仍使用原提示。

## 目标与边界

只改变提示的“输出去重”：baseline 逐字使用生产 `QUICK_PROMPT`；candidate 在其后
追加一段 `sufficient-named:v1` 中文要求。事件 ID、输入 compact、解析、业务校验、
输出 token 上限均不变，`facts/scenarios` 仍允许 `[]`，空数组不等于质量通过。
控制器复用旧 `scripts/flash_format_lab/runner.py` 的 provider/LLM/Facade/NI/Store/
budget/usage/评估 helper，不复制 HTTP 或费用实现，不修改生产与旧实验。

- 实验账本（必须已存在，控制器不创建、不重置）：
- 实验输出目录（示例，须为绝对路径、不得与账本/生产 data 重叠）：

## 合同、上限与阶段

- 运行时契约沿用 `runner.runtime_contract()` 与 `preflight.check_contract`，并追加
  `scripts/flash_named_lab.py`、`backend/marketpilot/news_intelligence.py`、
  `adapters/llm.py`、`llm_budget.py` 的摘要，以及 `sufficient-named:v1` 组合提示摘要。
  源码、输入或计划漂移时收费路径拒绝；历史结果仍可 `analyze`。
- 模型/参数：`deepseek-flash`、`news_impact`、temperature 0.1、thinking disabled、
  `json_object`、max_tokens 1200。
- 跨日业务上限固定 50 CNY（Decimal），每次调用前统计该账本全部日期；原累计
  0.668712、134 行（133 settled / 1 uncertain）保留，`needs_review` 不清除。
- 固定安排：probe 4 次（company_mix、opinion_control 各 baseline/candidate 一轮），
  screen 24 次（7 组两轮合计 28 减去 probe 4），confirm 42 次（7 组 × 3 轮 × 2）。
  probe 结束自动停，不自动继续付费。
- 人工门槛：screen 收费前需 `probe-review.json {approved:true, plan_hash:<plan hash>}`；
  confirm 需 `screen-review.json` 同合同。控制器不生成 approved 回执，每阶段只执行一次，
  已有阶段记录（含 running/interrupted）拒绝付费重跑。任何异常/取消落终态、保留已开始
  样本、其余标 skipped。
- 分析门槛：仅对完整合格配对统计；每组取同轮 C/B 耗时比值中位，再取 7 组中位；
  token/body/header 分开报告。candidate 需人工全部通过、confirm 总体耗时至少改善
  10%（中位比值 ≤ 0.90）且无组中位退化 > 10%，才具备讨论生产采用的资格，仍由
  Codex 决定。人工审查文件：`{schema:"flash-named-manual-review:v1", approved:true,
  plan_hash:"...", groups:[7个组名]}`。

## CLI（cwd=`<PROJECT_ROOT>`）

```bash
# 1) 冻结输入、重建 compact、生成 probe/screen/confirm 计划（离线，不写账本）
.venv/bin/python scripts/flash_named_lab.py prepare \

# 2) dry-run 估价（默认，不收费）；确认后才加 --execute
.venv/bin/python scripts/flash_named_lab.py run \
  --phase probe

# 3) 执行四次 probe；结束后人工审查，通过才写 probe-review.json 并进入 screen
.venv/bin/python scripts/flash_named_lab.py run \
  --phase probe --execute

# 4) screen / confirm 同理，分别需要 probe-review.json / screen-review.json
.venv/bin/python scripts/flash_named_lab.py run ... --phase screen --execute
.venv/bin/python scripts/flash_named_lab.py run ... --phase confirm --execute

# 5) 读取持久记录做配对统计（离线）
.venv/bin/python scripts/flash_named_lab.py analyze \
  --manual-review /path/to/manual-review.json
```

## DSH交付时未执行事项（历史）

- 未运行 pytest；未运行任何真实模型/收费命令；未联网、未读凭据、未写业务账本。
- 待回填：`pytest tests/test_flash_named_lab.py -q` 结果、probe 实测账单与耗时、
  人工审查结论，以及是否进入 screen/confirm。
- 已知限制：真实延迟比值仅来自顺序执行的单次测量，不构成 SLA；空
  `facts/scenarios` 必须与人工核对重要数字/主体/否定/限定是否仍被保留。

## Codex独立验收与真实探针

新控制器20项测试、旧实验170项回归通过，181份生产及旧实验源码SHA未变。
Codex验收补了三处：后续收费必须核对前阶段完整合格样本及plan指纹，不能把
finished当passed；分析拒绝混入其它计划的阶段；输入字节与真实HTTP
response_body_ms/response_headers_ms分开统计，未将prompt字节当响应等待时间。
这些修补均在prepare与收费前完成。源文件清单首次有relative_to路径错误，修正
记录脚本后重新核验，未改生产代码。

原输入7组冻结，probe实际4次，全部完成；每个样本的schema/引用/标签覆盖和
用户非primary保守标签通过，缓存复读同id、额外模型调用0。

| 组别（各1对） | 原提示 | 候选 | 本次耗时减少 | 输出token 原→候选 |
|---|---:|---:|---:|---:|
| 公司混合材料 | 4193.221ms | 4087.759ms | 2.52% | 606→580 |
| 反讽/推广控制 | 2905.030ms | 2085.849ms | 28.20% | 397→218 |

不能外推总体节省或稳定SLA：只有两组单次配对，7组筛选与确认尚未运行。
公司组候选的response_body_ms为3751.036，基线3600.840；其总体稍快主要受到
响应头等待差异影响，不能仅凭少26个token就宣称生成更快。

人工门槛未通过：公司组输入只包含未经审计的“循环收入”评论，没有给出
关联方交易关系；候选scenarios.pathway却写“若存在关联循环交易”。这在条件句里
引入材料未支持的交易关系，违反原证据边界。保守标签/正确JSON并不能代替
语义审查。probe-review.json已approved=false，screen24次、confirm42次未执行，
未靠重跑同一提示等待随机过关。其它组尚未审查，未改生产提示/版本/校验器。

本轮业务账本保守新增¥0.020462；原跨日累计¥0.668712→¥0.689174，仍沿用
原¥50总额。134条历史行逐字段哈希未变；新增4条后共138行（137 settled、
原1条uncertain），needs_review=false，不代表平台账单已核实。

执行链按高峰单价估¥0.57352920，宿主自动标题缺usage另列，不是总费用。常规
开发测试由DSH编写，Codex仅做上述独立验收修补和真实费用启动。没有新增生产
模型调用、服务重启或UI发布；该负面结果与本地控制器是本轮成果，不宣称提速上线。

含任务/会话/用量、20及170项日志、pre-paid-check、MANUAL_GATE、live/plan与4个
原始输出/时序/cache记录、probe-review拒绝、probe-comparison及business-after。
原保守取消金额仍保留，不清理旧失败、不中断或覆盖旧实验。

工具审计补充：DSH有一次`true`占位命令，违反本包禁止bash/no-op约束，已如实记录；
未执行测试或收费命令、未创建后台job，写入仅限声明的3文件。范围声明不是沙箱。
生产仍健康、usage15/任务16/active0、预算未设；原32份快照/34份归档保持。
