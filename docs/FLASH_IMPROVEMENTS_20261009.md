# MarketPilot Flash 改进批次记录（2026-10-09）


## 1. 已实现内容（代码事实）

| 范围 | 实现 | 关键契约 |
|---|---|---|
| 能力目录 | `GET /api/data-capabilities` + 前端折叠入口 | 按数据集声明 `asset_scope` / `endpoints` / `data_contract` / `time_semantics` / `permission` / `gaps`；`exchange_realtime=unknown`，公开回退不冒充交易所实时 |
| 标的身份 | `instruments` 身份注册表（SECTORS/ETF 语义） | 板块 ETF 的公司财务 `not_applicable`；TSLL 记录 `underlying=TSLA` 且公司财务归属底层公司；币种/交易所未确认一律 `null`，不从代码后缀推断 |
| 研究准备 | `GET /api/research-preflight/{symbol}?research_profile=` 并接入 ResearchDesk | 只读准备：不调用 LLM、不启动任务、不访问券商、不输出 DCF/估值区间/组合收益或相关系数；费用与硬限额未知时为 `unknown`/`null`，不写 0、不估算 |
| 市场聚合 | `market-dashboard-v1` 按 `min_cap` 隔离的 5s TTL + single-flight + 响应副本 | 不同 `min_cap` 为独立缓存条目；命中缓存时源 `timestamp` / `retrieved_at` 保持不变，不伪装成新数据 |
| 源预算 | 源 6s + 外层收尾 1s（总上限 7s，含排队） | 首次慢源保留 `stale` 行而不是丢弃整表，源时间戳与检索时间戳不变 |

业务默认 Pro 模型未改动；本轮未触发业务LLM/付费研究、外部通知或交易。实现与验收由收费DSH Flash/Low执行，费用计入用户批准的¥5总预算；文内阶段金额不是最终账单。

## 2. 测试与验证口径

- 后端：`.venv/bin/python -m pytest tests -q` → **290 passed, 9 warnings in 9.62s**；9 项均为既有 lxml `strip_cdata` DeprecationWarning，无隐藏警告。（相对上一基线 255 项为 +35 项测试。）
- 前端：生产构建通过（本会话复核 `reports/finance-solutions-20261009` 的 data-app 构建见下）。
- 独立验收：CodeX 侧 target tests 35 项通过；旧客户端轮询检查通过。
- 本会话现场复验（只读）：见 `docs/ACCEPTANCE.md` 的「2026-10-09 三批改进部署与文档收尾」一节（health、data-capabilities、XLK/TSLL preflight、market-dashboard 冷/热/隔离、tasks active=0）。

## 3. 生效范围

- 后端进程：`marketpilot_local.py stop` → `start`，先起 PID **47023**；12:15:47 该进程被 SIGTERM 优雅退出（server.log `Finished server process [47023]`）后由同一 `start` 命令重启为 PID **47980**（当前唯一监听者，pidfile 一致，`/api/health` 200）。重启前后 8787 只有一个 uvicorn 监听，未出现重复服务。重启前 `GET /api/tasks` active=0（16 条历史：completed 10 / failed 4 / cancelled 1 / interrupted 1）。
- 报告应用：`reports/finance-solutions-20261009` 用报告内 AGENTS.md 指定命令构建成功（`buildKind=separate-data-v1`，`moduleCount=6`，`assetCount=4`）；`http://127.0.0.1:8791/` 静态服务直接读 `dist/`，实测 `GET /` 200，sidecar sha256 与构建输出 `snapshotSha256` 一致。
- 未改动/未重启：DSH、Vibe、Jev、MiroFish 均未重启；未编辑安装、配置或凭据文件。

## 4. 回滚


```
backup/backend/marketpilot/app.py
backup/backend/marketpilot/instruments.py
backup/backend/marketpilot/service.py
backup/frontend/src/components/DataSource.tsx
backup/frontend/src/components/ResearchDesk.tsx
backup/frontend/src/components/WorkspaceHelp.tsx
backup/docs/ACCEPTANCE.md
```

回滚步骤：停服 → 把上述文件复制回各自原路径（`backend/marketpilot/`、`frontend/src/components/`、`docs/`）→ `npm --prefix frontend run build` → `marketpilot_local.py start`。回滚会丢弃能力目录、研究准备接口与聚合缓存改造，需同时撤回本节文档描述，避免文档与代码不一致。

## 5. 未完成的外部条件（不构成已实现）

- `/api/health` 的 `vibe` 仍为 `unavailable / ConnectError`（http://127.0.0.1:8899）；Vibe 相关能力需上游正常运行后再验收。
- 供应商实时授权与延迟未验证：`exchange_realtime=unknown`，低延迟 HTTP 不是实时数据证明；ETF 发行人/费率/跟踪材料本机无自动入口，仍是 `gap`。
- 未验证：完整机构持仓与逐笔、点时基本面、真实研究效果、付费源可用性；报告中的竞品性能未安装运行，不作排名。
- 冷 2.965s 与热 0.006–0.037s 是单次现场观测，不是 SLA；探针只覆盖 XLK/TSLL 与默认 `min_cap`。
- 金额类字段为启动前估算，本机桥没有实时硬金额计费器，不能当作余额或硬限额证明。

## 6. 检查点（第 28 步前落盘）

- 已完成：部署重启、5 组只读探针、pytest 290 复验、报告 data.json 定点更新（仅 `report.findings` 与 `queries.validation.rows`，73 profiles / 127 scope / id / 来源保持不变）、data-app 构建、三处文档更新。
- 未完成：外部条件类验收（Vibe 8899、供应商实时授权、ETF 费率/发行人材料）。
- 改动路径：`docs/ACCEPTANCE.md`、`docs/FINANCE_SOLUTIONS_COMPARISON.md`、`docs/FLASH_IMPROVEMENTS_20261009.md`、`README.md`、`reports/finance-solutions-20261009/src/data.json`。
- 下一步：待上游 Vibe 可用与获得数据授权后，再按同一验收口径复测；本文件与 ACCEPTANCE 同步更新。

## 7. 2026-10-09 后续收尾（报价语义文案、字号下限、配置文案、重新部署）

上一节（session-499067dd）已完成 us_monetary 报价语义与前端字体/配置文案改造；本节是最终收尾，**只做一处必要文案修正、重新构建与部署，不改业务模型、不新增业务实现**。

- **报价语义文案（唯一代码改动）**：`backend/marketpilot/capabilities.py` 的 `us_monetary` 记录中，`"本机没有官方宏观数据源"` 是过宽断言（本机另有经济日历/官方日程等入口），改为 `"本报价模块不提供 CPI/非农/利率决议发布值；经济日历与官方日程为独立入口，不用报价替代统计"`。保留 7 项报价（DX-Y.NYB、EURUSD=X、GBPUSD=X、JPY=X、^TNX、^IRX、CHF=X）与各自单位、保留 Yahoo Finance chart 来源、`regularMarketTime` 源侧时刻与时段口径、非周月宏观序列声明，且**不宣称实时**。
- **前端字号与配置文案（上节已落地，本节只记录未改动）**：`frontend/src/components/dataCapabilities.css` 可见正文 **13px**、次级/键名/徽标 **12px**、卡片标题 14px；`DataCapabilities.tsx` 明确"未显式配置（默认/上游来源未探测）"，并注明"未显式配置"不等于不可用（Futu 等有默认值、LLM 有上游配置回退），"已显式配置"也不等于已获授权或数据实时，页面不显示配置值。
- **测试口径**：本轮复跑 `tests/test_capabilities.py` → **13 passed**；本批次声明的全量基线为 **291 passed**（290 + 1 项报价语义回归检查；9 项既有 lxml `strip_cdata` DeprecationWarning）。收尾实测时工作区已被并行的情报审计批次扩充（新增 `tests/test_intelligence_acceptance.py`、`tests/test_vibe_run_discovery.py` 等），`pytest tests -q` 当前实测 **337 passed, 9 warnings**；两个数字口径不同，291 是本批次声明基线，337 是收尾时工作区总数，不互相覆盖。
- **重新部署**：前端 `npm --prefix frontend run build` 通过（生产产物 `frontend/dist`，index.html 437B，assets 重新生成）；部署前 `GET /api/tasks` active=0（16 条历史：completed 10 / failed 4 / cancelled 1 / interrupted 1），用既有 `marketpilot_local.py stop`（校验托管 PID 归属 `-m uvicorn marketpilot.app:app` 后才发 SIGTERM，1s 内端口释放）再 `start`。首轮重启为 PID **47980**；承载该 `start` 的后台收尾作业被宿主结束后进程随之退出（`server.log` 记录 `Finished server process [47980]`），遂用**同一脚本**再次 `start`，最终 PID **52572** 监听 `127.0.0.1:8787`（`nohup` 分离运行，存活已跨命令复验）。仅重启 MarketPilot，未动 DSH/Vibe/Jev/MiroFish，未编辑其他配置或凭据。
- **只读复验（GET，未触发研究/回测/下单/发送）**：`GET /api/data-capabilities?dataset=us_monetary` 200 并返回新文案（旧断言已消失，`code_contract=backend/marketpilot/adapters/market_sentiment.py:MONETARY`）；全目录 11 条记录中带 `required_config` 的 7 个数据集，其 API 返回的 `value` 全部为 `null`（源码 getter 不导出配置值）；`GET /api/research-preflight/XLK?research_profile=financial` 仍为 `read_only=true / llm_calls=false / external_requests=false / task_started=false`；探针后 `GET /api/tasks` active 仍为 0。
- **本轮成本口径**：本轮预算 **¥5**；当前已记录的完成回复按高峰价**保守估算 ¥2.33345744**（不含 title 生成与后台开销，**不是发票，也不是硬限额实时计费**；金额为声明值，本机桥没有实时硬金额计费器）。
- **未完成（外部条件）**：与第 5 节一致——供应商实时授权/延迟未验证、付费源与点时基本面未验证。Vibe 8899 在本轮首次复验时为 `unavailable/ConnectError`；15:01 复测时上游已自行恢复 `status=ok`（外部变化，不是本轮改动带来），Vibe 相关能力仍应按上游可用性单独验收。
