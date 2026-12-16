# 2026-10-24 我的市场首页优化

本轮按 Sites 技能的本地预览流程优化现有 MarketPilot 首页。Sites 当前账号的 owner/editor 网站列表均为空；本地应用依赖 FastAPI、WebSocket、本机行情登录会话和工作流，未创建或部署 Sites 云站点，未上传项目源码。预览地址 http://127.0.0.1:8787/ 。

## 变化

- 桌面首页自选与风险分栏，下方事件、日历、研究任务三列；1100px 以下两列/单列，480px 以下自选卡片单列。
- 提升价格、代码和涨跌幅辨识度，新增情报收件箱及当前股票行情入口，保留原筛选/排序/管理自选路径。
- 报价卡片显式显示供应商延迟说明，源时间缺失仍为 —，检索时间单独显示；价格保持中性色，涨跌幅保留涨绿跌红及正负号。
- 风险详细来源可展开，折叠时保留状态与延迟提示；日收盘备用在折叠摘要也显示交易日与“非盘中”，不把获取时间当源时间。
- 新样式仅作用于首页，未改后端、行情/研究参数或付费请求逻辑。

## 文件

- `frontend/src/components/PersonalWorkspace.tsx`：首页结构、快捷入口、报价延迟与风险来源披露。
- `frontend/src/components/homeDashboard.css`：限定首页范围的响应式样式。
- `frontend/src/main.tsx`：加载首页样式。

## 验证

修改前：生产构建、自选首页和共享请求检查通过。
修改后：`npm --prefix frontend run build`，`check_personal_home.cjs`、`check_client_requests.cjs`、`check_macro_indicators.cjs`、`check_home_dashboard.cjs` 全部通过。

另使用真实 PersonalHome TSX 离线渲染，确认日收盘日期/非盘中在闭合摘要可见、完整来源留存、合法零值不丢、缺失价格仍为 —；不调用模型。结果 `data/ui-dashboard-20261024/semantic-check.json`。

真实浏览器检查 1280px 桌面及 390px 手机：document 滚动宽度等于视口宽度；手机首页无越界元素。验证搜索无匹配、清除筛选、代码排序后恢复原序、来源展开/收起，以及情报收件箱快捷导航并返回首页；控制台错误列表为空。已恢复默认视口和首页。

截图：`data/ui-dashboard-20261024/desktop.jpg`、`mobile.jpg`、`desktop-preview.jpg`。源码原件与 SHA256 清单在该目录 `original/` 及 `original-sha256.json`；构建日志为 `build.log`。仅保存在本机。

没有运行付费研究、回测或新供应商权限验证。未修改后端，未重新执行完整 pytest；前端验证不代表报价实时性或投资结论正确。已有启动器已启动本地服务，未重启或修改 Vibe 等上游服务。没有提交、推送或公开发布。

## 恢复

从 `data/ui-dashboard-20261024/original/` 恢复对应的 main.tsx 和 PersonalWorkspace.tsx，移除新增 homeDashboard.css，再执行前端构建即可恢复原展示。其他业务数据不需要变动。

## 完成审查补充

最终审查修正了风险详细来源折叠时隐藏旧数据/部分/不可用状态的问题，状态现与延迟或交易日始终同屏可见。新增 `node scripts/check_home_dashboard.cjs`，直接渲染产品 TSX，覆盖五类来源状态、日收盘日期/非盘中、未知延迟、合法零与缺失价格。无需网络、模型或新增依赖。

构建与四组前端检查通过。真实 1600/1024/768/390px 检查页面宽度均等于视口宽度；当前股票快捷入口实际打开 NVDA 个股页，随后恢复首页与默认视口。最终浏览器错误列表为空。来源状态仅通过合成渲染核验降级情况，未人为中断生产数据源；不宣称所有供应商失败已端到端复现。

当前源码、构建产物、原件备份及新增检查脚本的哈希记录为 `data/ui-dashboard-20261024/final-state.json`，四宽度与快捷导航证据为 `final-browser-audit.json`。CSS 选择器使用检查确认本轮类名仅用于个人首页。Sites 1.1.2 技能及本地预览流程已重新核对；既有本地应用架构与身份依赖保持。
