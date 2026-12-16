# 新闻来源退避剩余时间（2026-10-24）

## DSH产物范围

DSH阶段新增两个代码/测试文件，只做纯计算，不接线、不改现有采集器：

- `backend/marketpilot/source_cooldown.py`
- `tests/test_source_cooldown.py`

## 接口

```python
source_retry_remaining(health, *, at=None) -> float
```

- 只在 `health` 为 dict、`status == 'unavailable'`、`error ∈ {access_denied, rate_limited, source_backoff}`、
  `backoff_seconds` 为有限正 `int/float`（拒绝 `bool`/`NaN`/`inf`/0/负数/非数字）、
  `last_attempt` 为带时区且可解析的 ISO 字符串时计算，否则返回 `0.0`。
- `last_attempt` 支持 `Z`、`+00:00` 及其他合法时区，统一转为 UTC epoch。
- `at` 默认 `time.time()`；显式传入必须是有限 `int/float`（拒绝 `bool`/`NaN`/`inf`/非数字），
  非法即返回 `0.0`。
- 剩余 = `max(0, min(backoff_seconds, last_attempt_epoch + backoff_seconds - at))`，
  未来时间戳不会把剩余扩大到完整 backoff 之外。
- 仅标准库；无 IO、无网络、不修改 `health`，不使用 `retry_after_seconds` 重启退避。

## 已跑检查

```
.venv/bin/python -m pytest tests/test_source_cooldown.py -q
48 passed
```

覆盖：三类错误码、部分流逝/精确到期/过期、`Z` 与 `+08:00` 等价、未来时间上界、
非退避状态与缺失字段、`bool`/`NaN`/`inf`/0/负/非数字 delay、缺失/无时区/错误时间、
非法 `at`、默认 `at`、输入不变、返回值类型与区间。未跑全量测试。

## Codex接线与集成验收

已将函数接入`NewsIntelligence.collect_due`和`source_state`。调度前一次批量恢复缺少的已存来源健康记录；失败来源的期限独立于可重置的正常调度时间。手动刷新、直接force_symbol、保存配置清空due、服务重启都不能提前请求仍在退避中的来源，其他健康来源仍可正常刷新。不是新增或延长退避策略，collect_one原有900秒拒绝访问退避与供应商限流值保持。

页面返回的retry_after_seconds按last_attempt和backoff_seconds计算剩余并向上取整；只读投影，不改已存失败时间、上次成功时间或重新开启一次等待。已过期/坏格式元数据不会构造无限退避，不从缺失时间推造日期。

- 新增8项实际采集器/ASGI刷新接口集成检查：原版7失败1通过，修正后全通过。三种失败码、强制刷新、设置重置、重启批量恢复、到期重试、倒计时与原件不变均覆盖。四轮合成强制采集中失败适配器调用4→1，另两健康来源各4次；这是合成适配器计数，不是线上HTTP流量或Flash速度结论。
- 48项纯函数单元检查通过；与既有采集/验收合计122相关检查通过。完整后端1647 passed、35项既有lxml弃用警告。
- 其他90个后端Python文件与全部73个前端源码哈希不变；原NewsIntelligence除collect_due/source_state两方法及import外，其余方法AST相同。没有前端改动，未重建前端。
- 无活动任务时经现有管理器重载后端。实际NVDA资讯读取120条事件；两条BLS access_denied记录保留原last_attempt/last_success，重载后等待秒数130→66，没有重载即重新尝试或把旧失败当新失败。当前只验证该时间窗，未做长时间供应商压测，BLS访问权限仍未恢复。
- 32个目标历史快照和34个归档哈希、15业务usage、16任务、active0及archive_operations0不变。业务日预算未设，auto_quick标志不变，有效状态仍budget_paused。无生产模型调用、交易、发送、推送或凭据变更。

## DSH执行及成本


## 证据与限制


本次修复的是可绕过的采集退避和不准确的等待提示；不宣称解决供应商拒绝访问，也不宣称降低模型生成时间。冷启动新增一次本地批量健康读取，避免逐来源恢复查询；没有为绕过限流修改代理、身份或请求其他镜像。
