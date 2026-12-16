# 事件详情快析进度：已发布（2026-10-28）

事件详情原先用每3秒的完整新闻GET判断快析结束，漏接了主新闻页已有的轻量进度链路。
现在复用真实`useQuickProgress`：首次wait=0、随后按revision长轮询；完整新闻保持30秒刷新。
模型终态立即显示，完整标记未到时明确“已完成，正在读取标记”，禁新收费且保留只读重取。
同job/ticker终态完整报告到达才释放；其它事件的stock_impacts不算当前事件标记。
失败、取消、中断如实显示。切文章/股票、迟到回执、备注草稿和费用门控保持隔离。

## 验证

- `node scripts/check_event_reader_actions.cjs`：23组通过。
- `node scripts/check_event_reader_progress.cjs`：17组通过，真实组件与真实进度hook，useApi为合成响应。
- 相关7个脚本通过：check_quick_progress、check_quick_handoff、check_quick_save、check_news_polling、check_event_note_save、check_news_actions、check_client_requests。
- `npm --prefix frontend run build`通过，Vite阶段2.75秒；构建入口已发布到现有8787服务，无后端重启。
- 真实组件、真实api/useApi/quickProgress + 本页合成fetch的同一浏览器单次对照：后台完成到提示2398.40ms→1.90ms。
  两次都由按钮安排350ms后提供终态和完整标记；记录实际完成时点，非从按钮点击开始计时。
  这只证明该次页面周期等待被去掉，不是Flash生成加速、实际网络SLA或总体平均节省。
- 合成真实UI另验收：标记延迟、GET失败、预算暂停下只读重取，POST保持1次，完成提示和未保存草稿保留；完整报告到达才结束交接。
- 桌面1280/窄屏390的合成及实际8787事件详情无横向溢出。实际页面费用按钮禁用、只读缓存按钮可用，控制台error/warn为0。
  实际生产未启动收费任务；模型终态通知和计时仅在合成页验收。截图证明显示状态，不证明实际投资判断。

## 实施与成本边界

DSH官方Flash/Low交付核心组件与新14组开发回归：


合计执行链高峰价估¥0.61180608，另有两条宿主标题请求缺usage未计入，不是平台总账单。
两批均因逐处编辑用尽检查点，未交齐常规自检/说明，不能称正常完成。Codex独立运行发现原23组22通过、新14组10通过，
随后只做小型夹具适配（重新render、表单stub、读取badge props、区分POST与完整GET、跨VM比较），以及一处已知终态进度错误文案守卫，补3个独立反例和本说明。
没有静默把后续大实现改为Codex。第三个测试收尾新会话输入未生效，未提交；仅4条创建元数据、没有模型请求。
首批为折行读取写过声明外`/tmp/er109.txt`，属于范围违规的临时文件，已记录；未读凭据或改生产数据，不把路径声明当沙箱。
两批命令job均已settled，各只有1个turn，无通知续跑或后台遗留。

业务模型新增0；原隔离账本仍138条、全日期保守¥0.689174/原¥50，原uncertain未清除。
生产usage15、任务16/active0、预算未设、自动分析budget_paused、32份快照/34份归档保持。
180份既有源码摘要保持，唯一变化是EventReader；该清单不包括新测试/说明。不重跑无关全后端：后端和业务提示未改，不能把旧1996项算成本次重新通过。

含原件、简报/session、40组回归回执、browser-before/after/handoff、布局截图及independent-audit。

后续仍需用实质不同且质量合格的方法验证Flash响应体生成瓶颈；此前被否决的数组/短ID/去冗余v1继续不用。
