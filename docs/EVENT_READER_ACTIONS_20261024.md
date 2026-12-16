# 事件详情操作归属、费用状态与已有评估 2026-10-24

本地生产前端已构建更新。EventReader现在使用与主新闻页相同的费用就绪判断，提供独立只读缓存按钮，并隔离不同文章的异步回执。刷新页面载入当前构建后生效；未强制刷新用户页面。

## 修正行为

- 按symbol/event_id为内部阅读组件绑定React key。切换文章或股票不继承旧bookmark/note/job/notice；卸载后忽略旧成功/失败回执及刷新，不取消后台已受理任务，也不伪装回滚已保存记录。
- 同步pending ref限制analyze/save/cache重入，按钮渲染前的重复点击也只接纳一次；alive门控拒绝旧关闭回调。接受的活跃模型任务另由同步impact ref门控，不能靠保留旧handler再次提交。
- 共享 `useApi('/llm-budget',60000)` 与原 `modelReadiness`，就绪前禁用新分析，回调再核对每次render更新的readiness ref。未设/暂停/用尽/加载/错误均禁止新POST；不改金额或预算。后台仍是实际费用裁决者。
- POST回执只有非空id、同ticker、八个已知状态才跟踪；queued/preparing/running/stopping是活跃态，只有completed/failed/cancelled/interrupted是终态。外股票/外任务/未知或坏历史条目不能误结束当前任务。立即返回completed时说明已完成并只读刷新标记，不写成模型仍在运行。
- “读取已有影响评估”始终是GET quick-cache，精确带当前事件ID，检查ticker/read_only/llm_calls/task_started和hit|miss，命中报告还检查ticker、completed与event_ids；无POST fallback。命中只显示原summary与原created_at，未命中明确未创建任务/未调用模型；不把原始模型stock_impacts转成已核实方向。现有安全化影响标签继续从原事件/刷新事件读取。
- 新增费用状态提示与按钮关联说明；查询缓存不需要开启费用。保存、采集、已有结果读取继续可用。刷新仅针对当前股票与收件箱。其它来源/发布时间/摘录/风险说明及深研/工作流/提醒/图表/导出回调保持。

## 验证

Codex新增 `node scripts/check_event_reader_actions.cjs`，真实TSX配合keyed生命周期与延迟合成HTTP。**最终23个场景均实际执行通过**，覆盖费用五状态、同render重复分析/保存、暂停后旧handler、关闭回调、活跃任务旧handler、跨文章旧分析/旧保存/旧缓存、错误任务、未知状态、preparing/stopping/坏历史条目、立即完成以及缓存GET miss/hit/非法回执。

检查器曾缺少异步超时：未完成Promise且无事件循环句柄时Node退出0，只打印前7项，不能据此认定通过。Codex补上每场景超时、执行数量23核对与结构化结果，同时修补DSH版遗漏的关闭前置门控/已受理活跃任务门控；没有重派。最终after.json与after.log分别保存全部23结果和executed=23/passed=23/failed=0。before使用同一强化检查器和保留原件执行，23不满足；其中包括新增只读入口要求，不能将其全称作23个既有功能回归。

既有收件箱8场景、新闻动作归属/费用/摘录回归、12个快析报告交接场景通过；`npm --prefix frontend run build`通过。168份其它源码哈希保持（96后端、72其它前端），导航/导出回调片段逐字相同。本轮**未重跑后端pytest、未重启后端**；不把上一批1788通过数当成本轮执行。

实际浏览器使用真实EventReader+合成回执：费用未设时更新按钮禁用、缓存可读并保留原记录时间；模拟费用就绪后双击仅1个模拟POST，切换文章后释放旧回执，新文章无旧通知/刷新；模拟费用再暂停仍可GET缓存。1280px与390px均无整页横溢、控制台无错误。浏览器中的POST/GET计数均为合成函数，不访问生产API/模型。截图中的dateTime为固定合成输出，生产仍使用既有北京时区格式；这不是本轮全站时间格式验收。

另对生产TSLA当前事件执行一次实际GET quick-cache：**miss、read_only=true、llm_calls=false、task_started=false、external_requests=false**，本次约5.784ms，仅运行检查，不是响应SLA。没有为演示命中构造真实报告、调用模型或改写历史；生产命中没有另做收费实验，合成命中与原后台合同分开。

32个目标快照、34归档哈希、15业务usage、16任务、0归档操作保持、活动0；生产日金额未设，auto_quick配置真、有效状态仍budget_paused。后端PID42483保持。未交易/回测/发送/公开发布/推送。

## 部署及边界

当前HTML入口 `/assets/index-DrP7bTJL.js` 含新缓存入口，HTTP内容哈希与本地构建一致：`2894c3c767fabc8269f977cd98c6fbee45a24f91d033d448bd5fd7d046d66ac9`。旧资源由既有retained-assets机制保留，不随意删除。合成loopback临时入口三个文件按清单哈希核验后清理，404确认，合成页面已关闭。

本轮保留原完整intelligence读取/跟踪频率，没有增加新的进度hook或轮询器；不宣称Flash生成速度提升。范围切换会重置该文章未保存的编辑状态，已保存本地记录保持。模型证据与语义质量仍受先前文档记录的限制，缓存展示不构成再次核实。

## DSH与成本


发送前沿用一小时内官方69.52元正余额与DSH不限额授权，计划估价0.20元；按本次规划单价及主循环usage估算 **¥0.19906824**，非平台账单。业务实验50元独立未使用；全程没有新增业务模型调用。

