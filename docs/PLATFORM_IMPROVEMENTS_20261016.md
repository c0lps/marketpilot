# MarketPilot 金融数据与量化方案改进（2026-10-16）

## 结果与入口

8787 的「研究与回测 → 量化实验」增加只读实验工作台。基于已有 Vibe run 展示筛选、指标对照、输入口径差异、资金曲线和对照 JSON 导出，复用现有研究准备与任务配置。生产服务已通过既有启动器重启，当前唯一监听 PID 32951，仍绑定 127.0.0.1:8787。

本轮范围是已授权的本地产品改进，没有新增自动下单接口、模型任务或新付费服务。研究模型配置和原有策略审核流程继续按项目规则执行。

## 已有方案与当前高 Star 候选

复用了本机 `docs/FINANCE_SOLUTIONS_COMPARISON.md` 的 127 仓库/73 纳入项比较、`docs/STRATEGIES.md` 的审核绑定约束，以及本地 LEAN、Dexter 与既有 Vibe 公共接口。LEAN/Dexter 目录没有可读的 Git HEAD，未将本机快照声称为特定上游 commit。

本次用 GitHub 官方 API 刷新以下 14 个相关方案，并对 `stock-data`、`quantitative-finance`、`algorithmic-trading` 三个 topic 按 Star 降序检索。topic 会漏掉未加对应标签的仓库，以下是分类后选取的高关注方案，**不是全球穷尽排名或性能排名**。Star 快照时间：2026-10-16T01:58:01.258828+08:00。原始元数据与检索结果位于 `data/finance-platform-review-20261016/repositories.json`、`searches.json`。

| 仓库 | Star 快照 | 角色 | 最近 push（UTC） |
| --- | ---: | --- | --- |
| [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) | 111,339 | Agent 投研 | 2026-10-03 |
| [openbq-org/OpenBB](https://github.com/openbq-org/OpenBB) | 74,260 | 数据平台 | 2026-10-15 |
| [ZhuLinsen/daily_stock_analysis](https://github.com/ZhuLinsen/daily_stock_analysis) | 66,411 | 股票研究应用 | 2026-10-15 |
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | 55,418 | 加密策略/回测 | 2026-10-15 |
| [microsoft/qlib](https://github.com/microsoft/qlib) | 49,381 | 量化研究 | 2026-10-14 |
| [vnpy/vnpy](https://github.com/vnpy/vnpy) | 45,885 | 交易框架 | 2026-10-06 |
| [HKUDS/Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) | 35,567 | 现有研究/回测上游 | 2026-10-15 |
| [Fincept-Corporation/FinceptTerminal](https://github.com/Fincept-Corporation/FinceptTerminal) | 32,531 | 综合研究终端 | 2026-10-13 |
| [ranaroussi/yfinance](https://github.com/ranaroussi/yfinance) | 25,529 | 行情数据 | 2026-10-12 |
| [mementum/backtrader](https://github.com/mementum/backtrader) | 23,486 | 回测引擎 | 2024-08-19 |
| [akfamily/akshare](https://github.com/akfamily/akshare) | 22,942 | 金融数据接口 | 2026-10-14 |
| [QuantConnect/Lean](https://github.com/QuantConnect/Lean) | 22,020 | 事件驱动引擎 | 2026-10-15 |
| [AI4Finance-Foundation/FinRL](https://github.com/AI4Finance-Foundation/FinRL) | 16,665 | 强化学习研究 | 2026-10-13 |
| [polakowo/vectorbt](https://github.com/polakowo/vectorbt) | 9,385 | 向量化研究 | 2026-10-14 |

## 采用到本机的部分

| 参照 | 采用的设计 | 本机实现 |
| --- | --- | --- |
| [OpenBB](https://github.com/openbq-org/OpenBB) | 数据与提供者契约、公开元数据 | Vibe REST 回测列表保留标的、区间、费用、源、引擎、代码哈希与分段记录；配置仅返回比较所需键。缺失值保持 null/「—」。 |
| [Qlib Recorder](https://qlib.readthedocs.io/en/latest/component/recorder.html) | run 为单位记录参数、指标和产物，筛选实验 | 按标的、run ID、证据筛选；按原始 Sharpe、年化收益、回撤绝对值排序；最多 3 条对照，筛选不会清空已选实验。 |
| [Freqtrade 前视偏差检查](https://www.freqtrade.io/en/stable/lookahead-analysis/) | 漂亮回测不能代替偏差核验 | 比较标的、期间、周期、初始资金/币种、佣金、滑点、数据源、复权、数据版本、引擎和调仓方式；未知与不同分开展示，不给自动优胜结论。 |
| [LEAN](https://github.com/QuantConnect/Lean) 及本地副本 | 模块化引擎、实验输入与结果分离 | 复用现有 Vibe 引擎与 run，不复写引擎；按原始真实 equity 日期画曲线，首个有效观测归一化为 100，原始指标不重算。 |
| vectorbt / 现有 MarketPilot 回测资料库 | 快速对照多个实验 | 比较表、代码哈希、分段记录、JSON 导出与现有策略配置入口联通；不从 run 名称猜测策略实现。 |

AKShare/yfinance 仍是来源接口而非所有市场实时权限的证明。Freqtrade 的主要市场是加密资产，vn.py 的网关与 FinRL 的模型不是本次美股只读工作台的直接替换件。Star 大小没有被用来决定部署所有依赖；本轮没有安装上述整套平台或复制其实现代码。

## 代码与语义

- `frontend/src/components/QuantResearchDesk.tsx`、`quantResearch.css`：按需加载的新工作台，来源概况、目录、比较、真实曲线、导出和研究入口。
- `frontend/src/lib/experiments.ts`：纯函数处理唯一 ID、`.US` 标的后缀、有限指标、缺失/零值、有效日期、比较口径和脱离私密路径的导出。
- `frontend/src/main.tsx`：研究一级导航默认进入量化实验，原策略证据、策略研究与公司深研保留可见入口。
- `backend/marketpilot/adapters/vibe.py`：跨本地产物根目录按 run_id 去重；NaN、Infinity、空值与坏指标按字段转 null，不丢整条 run；REST 元数据保留可比字段，配置使用白名单。
- 新后端回归覆盖：非有限指标、坏 CSV 字段、重复根目录 run、比较元数据白名单；真实来源未出现此类坏值的结论不由 fixture 反推。

`code_sha256` 是当前保存的策略代码文件哈希，不单独证明运行时文件未变。walk-forward 仅显示已有窗口数；五段诊断不是严格样本外重训验收，审核仍由既有清单与四份产物哈希绑定执行。

## 验证与生效

- 改前：后端 **384 passed**；前端生产构建通过。
- 改后：`.venv/bin/python -m pytest tests -q` → **388 passed, 9 warnings**。9 项为既有 lxml `strip_cdata` 弃用警告。
- `node scripts/check_experiments.cjs` 通过：缺失/零值、非有限值、非法日期、组合/期间差异、缺失滑点、不同代码哈希、筛选排序不改原数组、真实曲线归一化、导出范围、实际 TSX 空态与指标渲染。
- `node scripts/check_client_requests.cjs` 通过：复用已有共享/取消/隐藏页面请求语义。
- `npm --prefix frontend run build` 通过；实验页 JS/CSS 懒加载。
- 实际浏览器：目录读取 **10** 个唯一 run，**9** 条有代码哈希与滚动分段记录；2 条 NVDA 的真实曲线可见；混入 TSLA 时明确标的/区间差异；选择 3 条后第四个未选框禁用；空筛选保留已选比较；三条 JSON 导出成功且未含本机路径/私密配置；跳转既有策略配置表单成功。控制台未捕获 error/warn。
- 390×844：document/body 宽均 **390px**，1000px 目录表和 680px 对照表在各自容器横向滚动；测试后恢复浏览器尺寸。
- 重启前后 active task 均为 **0**，保存任务仍 **16** 条；`paper_orders_enabled=false`。最终 API 单次样本：health 0.012s、runs 0.019s、tasks 0.003s、preflight 0.001s；不是冷热基准或长期 SLA。
- 完整现场结果：`data/finance-platform-review-20261016/live-verification.json`。导出验证：`export-verification.json`。截图：`screenshots/desktop-catalog.jpg`、`comparison.jpg`、`mobile.jpg`。

## 当前缺口与恢复

历史 run 缺失资金币种、滑点、复权口径和数据版本哈希，本轮明确显示这些缺口，未把相同提供者当作相同点时数据，也未宣称策略已验证或能稳定获利。没有新的交易所数据授权、逐笔或基本面许可验收。指标读取既有产物，没有触发新回测或模型评估。


项目在父仓库中原本为 untracked，本次没有初始化新仓库或提交/推送。数据证据与原件保存在本机；不将数据目录、凭据或上游配置上传。
