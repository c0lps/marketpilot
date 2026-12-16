# 热力图改为图内交互（2026-10-28）

## 范围

用户已确认：保留热力图，删除图二批量历史更新区与图三顶部整排筛选，交互收进图形内部。本包只改 4 个文件，未触碰后端、数据、其它包与 `main`/`Calendar`/`Research` 相关文件。

改动文件：

- `frontend/src/components/HeatmapDesk.tsx`
- `frontend/src/components/heatmapControls.css`（新增，局部样式）
- `scripts/check_heatmap_controls.cjs`（新增，真实 TSX 回归）
- `docs/HEATMAP_SIMPLIFICATION_20261028.md`（本文）

## 实际改动

1. **删除批量历史更新**：不再渲染"小样本更新（2 只）/更新当前股票池历史/只重试未取得历史/取消更新/继续未完成更新"、`历史更新：…` 长进度与 `全部板块→全部行业·股票池覆盖…` 诊断段落；移除 `useApi('/market-history',3000)`、`updateHistory` 及其完成通知 effect。后端历史数据、job 与 API 均未改动，也没有新建任务或 POST。
2. **去掉重复标题与顶排筛选**：删除"行业全景热力图"标题与整排股票池/周期/层级/板块/行业/市值/搜索筛选；来源切换保留为"行业证券图 / 标普板块 ETF"两个短按钮，不把来源覆盖的证券样本称作全部美股公司。
3. **默认层级改为板块**：`view` 默认 `sector`，`pool=all`、`period=1d`。点板块进入该板块行业，点行业进入该行业个股，点个股仍走 `select.current(symbol)` 打开个股行情（始终使用最新 `onSelect` ref），主钻取不再依赖下拉框。
4. **图内面包屑**：图内上沿显示"全部 / 当前板块 / 当前行业"，优先使用接口返回的 `sectors`/`industries` 名称，回退到点击时记住的名称；点上级名称返回上层，点"全部"重置为 `sector + all/all`。重置只改前端状态，不发 POST。
5. **图内"图表设置"**：右上角折叠小面板，默认不渲染，展开才挂股票池、收益周期、市值、搜索（原 state 与 GET 参数路径不变）。原层级/板块/行业下拉已删除；覆盖不足的非 `1d` 周期仍 `disabled`；指数成分刷新/导入保留在设置内、仅手动触发，并保留来源认证说明。
6. **口径说明收进 InfoHint**：图例旁新增"图表口径与覆盖"（InfoHint），把 4 个统计块（分类板块/行业、证券覆盖、上涨/下跌、市值覆盖）、覆盖与缺价格/缺涨跌数量、历史日期区间、来源时点与抓取时间、来源链接、权重与覆盖事实都收进说明。未取到的数字显示 `—`，不写 0；`stale`/错误/无数据仍以状态行直接显示。
7. **成分明细折叠**：明细表、排序与分页移到图下方"成分明细"折叠区，默认不渲染，显式展开才挂载；筛选、搜索、排序、页码都在父组件 state，收起再展开不丢值；行点击同样可下钻或打开股票。CSS 只用 `heatmap-controls-` / `heatmap-stage` 局部类，`industry-treemap` 尺寸未改，设置面板参与文档流、不覆盖画布，`@media(max-width:480px)` 与 `overflow-wrap:anywhere` 兜住窄屏。

## 验证（已执行）

```bash
node scripts/check_heatmap_controls.cjs
frontend/node_modules/.bin/tsc -p frontend/tsconfig.json --noEmit
```

结果：

- `check_heatmap_controls: all assertions passed`。脚本编译真实 `HeatmapDesk.tsx`，用假 React hooks / useApi / echarts / `usePersistentEChart` 驱动真实 `chart.on('click')` 回调，覆盖：默认无顶排表单与批量按钮、无 `/market-history` 请求、无 POST；默认 `view=sector` 且 GET 参数不变；点板块→行业、点行业→个股、点个股回调且换 `onSelect` 后使用最新 ref；面包屑返回上层/全部；设置显式打开才挂表单且参数仍进入原 GET、覆盖不足周期禁用；明细显式展开才挂载、收起不丢排序与搜索；`stale`/错误状态直接可见；缺失值显示 `—` 且无 `NaN/undefined`；CSS 选择器全部为局部前缀。
- `tsc --noEmit` 退出码 0。

## 未验证（交 Codex / 下一包）

- 未跑 `npm --prefix frontend run build`（按包约束由 Codex 执行）与真实浏览器 UI（点击、390 宽度、echarts 渲染）。
- 未启动/重启服务，未发布，未改任何配置或数据。
