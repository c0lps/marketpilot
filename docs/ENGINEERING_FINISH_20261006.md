# 表单、监测同步、加载与可恢复保留优化

日期：2026-10-06。对应本轮优化方向复核，不改动报价/资金颜色、数据权限和交易边界。

## 已完成

1. **表单标识**：统一 FormInput/FormSelect/FormTextarea，React useId 为缺失标识生成稳定实例 ID/name，保留显式 ID 与标签/快捷键绑定。StockChart 副图控件使用实例前缀，避免多个图表重复 ID。AST 迁移脚本默认预览，可按单文件小样本执行，重复运行不再产生修改。
2. **监测同步**：前端显示同步中/失败/重试，中文网络错误；取消旧请求并忽略旧回包。请求带页面客户端 ID 和递增序号，服务端拒绝同客户端过时请求，防止旧范围覆盖新选择。兼容原有不带序号的调用。
3. **首屏拆分**：保留轻量 NewsSummary，事件详情、Markdown、策略说明及图表工作台按需加载。新增 summary API 仅返回摘要、状态与计数，不下发整份事件/配置/报告。
4. **静态 gzip**：只包装静态资源，动态/私有 API 和 WebSocket 保持原路径。返回 Content-Encoding:gzip 和 Vary，未声称压缩减少 JS 执行量。
5. **旧构建保留**：最近3组保留热文件，72小时兼容窗口内其他模块保存在独立 gzip 冷目录；旧 URL 可读取冷文件，包含递归懒加载/共享/CSS依赖。原子发布资源后切换 index，构建全程文件锁。64 MiB 是告警阈值，不能为强行达标静默丢弃保护中的旧版本。历史没有清单的构建按依赖保守恢复，冷目录不直接作为公开目录暴露。
6. **新闻版本治理**：新增 item_id/recorded_at 索引。每条内容最近20版、90天为热数据默认范围，超出的版本先写入验证过的可恢复 gzip 归档，成功后才从热表移除；单批最多5000。归档异常保留记录、日志告警，不把正常新闻采集误判为来源失败。归档还原幂等，不压缩用户报告/备注/经济发布版本。

## 前后对照

| 项目 | 修改前 | 修改后实测 |
|---|---:|---:|
| 入口 JS 原文件 | 653,583 B | 268,169 B（减少约59%） |
| 入口实际 HTTP 传输 | 未启用gzip，653,583 B | gzip 86,175 B |
| 静态资源热+冷空间 | 15,511,009 B | 约8.13 MB，热约3.53 MB、冷约4.60 MB |
| 新闻摘要 API | 全事件/配置返回 | 本次810 B，仅摘要与状态 |
| 图表页控件 | 存在缺少id/name | 实际19个：缺失0、重复0、未命名0 |
| 新闻来源设置与列表 | 循环控件未统一标识 | 实际67个：缺失0、重复0、未命名0 |

入口减小不是全部页面传输量或交互耗时同比下降；价格页需要的图表模块仍会加载。摘要大小、字段数量和保留空间是本次观察，不是固定常量。

## 验证

- 修改前全量182 passed；修改后188 passed，保留上游 lxml 弃用警告。
- TypeScript/Vite production build 通过，此轮无大于500kB的块警告。
- 表单 SSR 验证多个实例 ID 唯一、显式标签目标/name 保留，AST 迁移复跑预览0修改。
- 真实图表页和新闻来源循环控件检查通过；临时页阻断监测请求后显示失败及重试，解除阻断并重试后恢复。
- 当前 JS、历史入口及历史研究懒加载模块原 URL 均200/gzip；静态兼容测试覆盖4次构建、冷文件与身份编码、依赖图、过期清理。
- 新闻版本归档测试覆盖写盘失败不删除、可恢复、幂等与索引。本机归档预览 candidates=0，本轮没有删除生产新闻历史。
- 服务重载前确认没有活跃模型任务；没有提交收费研究/回测/通知，没有推送 GitHub。

## 维护方式

```bash
# 表单维护：先预览；可 --file=frontend/src/components/ChartWorkbench.tsx
node scripts/normalize_form_controls.cjs
node scripts/normalize_form_controls.cjs --apply

# 新闻版本：先预览，再按需应用或恢复确切的本机归档
PYTHONPATH=backend .venv/bin/python scripts/manage_news_revisions.py
PYTHONPATH=backend .venv/bin/python scripts/manage_news_revisions.py --apply
PYTHONPATH=backend .venv/bin/python scripts/manage_news_revisions.py --restore data/archives/news-revisions-具体编号.jsonl.gz
```

构建维护随原有 `npm --prefix frontend run build` 执行；状态清单位于 `frontend/.retained-assets/builds.json`。不要手工只删旧入口、忽略它依赖的其他文件；已有保护窗口不是无限期兼容承诺。

界面证据：[同步故障注入](tradingvane-review/engineering-watch-failure.png)。临时阻断已清除，重试后恢复，测试标签页已关闭。
