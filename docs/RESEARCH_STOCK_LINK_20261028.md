# 研究页与股票选择联动（2026-10-28）

## 合同（已实现，不再改产品代码）

- 股票由 `main.tsx` 根 `symbol/setSymbol`（同一个 `useState`）单一控制；`StockWorkspace.onSelect` 直接复用 `setSymbol`，`ResearchDesk`/`StrategyEvidence`/`QuantResearchDesk` 的 `symbol` 都是同一标识符，Quant 额外 `key={symbol}` 随股票重建。
- 研究 tabs 保持 `dexter → vibe → research → experiments`，首次进入是公司深研；根研究标题的 `FormSelect aria-label="研究股票"` 用 `value={symbol}`、`onChange={e=>setSymbol(e.target.value)}`，options 为当前 symbol + 自选去重。无新增股票 state，也不自动提交回测。
- QuantResearchDesk 初始筛选等于当前股票；切股票时重置筛选/搜索/比较；清除筛选回到当前股票，用户仍可显式选“全部”；配置只回调 `onConfigure`，根仍带 symbol。
- `WatchTools` 删除重复的“按代码或名称过滤自选”，保留“按公司名称查找股票”；`ResearchDesk` 删除 `research-cost-note` 那句费用说明，`/tasks` 提交仍带 `ticker:symbol`。

## 开发回归（本包唯一新增检查）

`node scripts/check_research_selection.cjs`：真实 TS AST 求值 `sections`，验证 select 绑定与真实 `onChange` 把 `target.value` 交给根 setter 且 0 次 api/网络；`StockWorkspace.onSelect`、三个研究组件与 Quant `key` 均指向同一 `symbol`。再用假 React hooks 编译执行真实 `QuantResearchDesk`（合成 INTC/TSLA run，api 调用即抛错），验证初始 INTC、目录仅 INTC、切 TSLA 清空旧比较、显式 all 后清除回 TSLA、useMemo 按 `catalog.data` 缓存、catalog 未被改写、无 POST。
同批 `node scripts/check_experiments.cjs`、`node scripts/check_research_ownership.cjs`（原 21 个场景）均通过。

## 未验证

未跑真实浏览器 UI、未连后端/读取真实 runs 或 data、未发布。真实业务模型新增 0，生产预算/数据与收费链路未改；本包只做开发回归与短说明，最终发布、截图、实际费用及全面验收由 Codex 补。
