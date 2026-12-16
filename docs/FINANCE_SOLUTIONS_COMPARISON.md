# MarketPilot 金融方案对比与优化（2026-10-09）

完整归档覆盖127个唯一仓库：51个核心方案、22个外围金融资源/明确子模块、54个排除项。73个纳入项各有定位、市场、架构、数据源、授权/成本、布局、性能证据、维护/许可、MarketPilot对照和采用判断。4个404保留历史描述并明确不可验证，不补造实现。

运行报告：http://127.0.0.1:8791/ 。查看完整Markdown：data/finance-comparison-20261009/comparison.md；原始收集及哈希：collected.json、scope.json、comparison.json、validation.json；4份公开界面截图和额外官方架构/数据文档均保留。

## 优先改进判断

| 方向 | 参考 | 当前状态/建议 |
|---|---|---|
| 数据能力与权限目录 | OpenBB、tick-stock-panel、global-stock-data | 现有多适配器与源健康已有基础；应按资产/市场/数据集/权限/时间口径统一声明，而非以连接成功宣称实时（2026-10-09：已落地只读 `GET /api/data-capabilities`，权限仍为 unknown） |
| 标的身份与覆盖 | FinanceDatabase、PanWatch | 支持更多主数据与交易所身份，不能把同名代码或ETF替代为另一资产；目录不等于行情源（2026-10-09：研究准备接口已按 ETF 语义处理 XLK/TSLL，币种与交易所未确认保持 null） |
| 基本面/组合研究 | financial-services、QuantMind、Fincept | 增强财务假设、可比公司和组合归因之前先补点时与许可条件；不重写已有验证过的Vibe引擎 |
| 研究成本与证据 | TradingAgents、UZI、vibe-astock | 采用分阶段模型、预算、引用与检查点；不能自动改变MarketPilot项目固定业务模型、开启付费研究或外部通知 |
| 界面组织 | PanWatch、easy-stock、OpenStock、tick-stock-panel | 已实际检查4份公开截图；借鉴对象内研究入口、上下文联动和源覆盖标签，保持当前5组一级导航与按需加载 |
| 响应与降级 | 本机只读探针与现有异步代码 | quote重复缓存约10ms；market-dashboard中位约6.09s且stale；calendar首次3.62s、重复约43ms且stale。每端点仅3样本，不是冷源或长期SLA；现有6s聚合预算已有部分返回设计 |

## 已实施修复

frontend/src/lib/api.ts 的 load 入口在页面隐藏时也拒绝新请求，解决隐藏状态新挂载与强制刷新仍取数的问题；快速隐藏后切回时若旧请求仍在中止结算，标记立即补发一次，避免等待整轮周期，减少后台重复源调用。

scripts/check_client_requests.cjs 增加document visibility环境，验证隐藏挂载/强制刷新不fetch、可见后仅恢复一次，并保留原共享请求、取消、超时、静默WS补取检查。测试通过；生产前端构建通过。后端当前基线255项通过，9项现有lxml弃用警告，没有隐藏警告。


2026-10-09 后续（仅部署与文档收尾，无业务代码改动）：能力目录与研究准备已从"建议"变成本机只读实现——`GET /api/data-capabilities` 按数据集声明权限/时间语义/缺口（`exchange_realtime=unknown`）；`GET /api/research-preflight/{symbol}?research_profile=financial` 只做研究准备（`read_only=true`、`llm_calls=false`、不跑 DCF 或组合数值、不启动任务；XLK 判板块 ETF 且公司财务不适用，TSLL 底层关联 TSLA，两者币种/交易所保持 `null`、费用 `unknown`）。market-dashboard 按 `min_cap` 隔离 5s TTL / single-flight / 响应副本，源预算 6s + 外层收尾 1s（总上限 7s 含排队），首次慢源保留 stale 行且源 `timestamp`/`retrieved_at` 不变；现场冷 2.965s、同 `min_cap` 复取 0.006–0.037s。后端基线由 255 升至 **290 passed**（9 项既有 lxml 警告）。服务经既有 `marketpilot_local.py` 重启（重启前 active 任务 0；PID 47023 于 12:15:47 优雅退出后同一命令重启为 PID 47980，仍为 127.0.0.1:8787 唯一监听者）。部署证据、回滚与未完成外部条件见 [FLASH_IMPROVEMENTS_20261009.md](FLASH_IMPROVEMENTS_20261009.md)。

2026-10-09 最终收尾（一处代码文案修正 + 重构建重启）：`us_monetary` 记录把过宽的"本机没有官方宏观数据源"改为"本报价模块不提供 CPI/非农/利率决议发布值；经济日历与官方日程为独立入口，不用报价替代统计"，7 项报价、Yahoo 来源、单位、来源时刻与时段、非周月序列声明全部保留且不宣称实时；能力目录可见正文 13px、次级 12px，"未显式配置"明确不等于不可用（目录不导出配置值，API 返回 `value=null`）。本批次全量基线由 290 升至 **291 passed**（新增报价语义回归检查）；收尾实测时工作区已被并行情报审计批次扩充，`pytest tests -q` 当前实测 **337 passed**（9 项既有 lxml 警告，两个口径不同不互相覆盖）。前端生产构建通过，`GET /api/tasks` active=0 后用既有脚本重启（首轮 PID 47980，其后收尾作业结束该进程被终止，同脚本重启为 PID 52572，127.0.0.1:8787）。本轮不触发业务 LLM/研究/交易，通过收费 DSH Flash 执行；预算 ¥5，已记录完成回复按高峰价保守估算 **¥2.33345744**（不含 title/后台，非发票，非硬限额）。

## 真实限制

没有把所有第三方项目安装运行，不提供虚构的竞品响应时间、利润或可靠性排名。竞争项目的代码许可和数据许可是不同条件。Vibe 8899当前不可用，需要已有上游正常运行后再验收；数据源权限、完整机构持仓/逐笔、点时基本面和真实研究效果也不能靠fixtures确认。可确定的当前缺陷已修正，架构扩展与新增金融能力属于后续有明确验收的工程批次，未宣称实现。
