# 观察记录归档与恢复 · 2026-10-19

Codex 直接实施。本轮针对 sentiment、options_tv_events、alert 的归档完整性与双库中断恢复，没有清理正式数据、恢复旧记录或调用付费模型。

## 改进

原流程仅凭 gzip 文件写出后移除活跃记录，恢复可能覆盖同 ID 的现有数据；SQLite 与 DuckDB 任一阶段失败也缺少可重试记录。现在先写完并验证归档及 manifest，再提交 SQLite 的精确删除和待处理操作。DuckDB 镜像成功后才把操作标记完成，失败保留归档和 pending 记录。

- 新归档附 `.jsonl.gz.manifest.json`：记录格式、条数、压缩与正文 SHA256、字节数、记录时间范围及类型／股票范围。校验包括 gzip 尾部、字段、JSON、重复 ID、路径和范围；归档仅允许托管 `data/archives/` 内的普通文件。
- 完整验证后才恢复，不覆盖现有不同记录；同时检查 SQLite 和 DuckDB 的冲突。相同记录重复恢复不重复插入。保留原时间字符串及 payload 文本。
- 文件逐行读入私有临时 SQLite 暂存库，避免整批载入内存；单行限制 64 MiB。旧观察归档仍可读，但仅标记 `legacy_crc_only`，不补造 manifest 或声称已有可信来源证明。
- 同一 Store 的保存／归档／恢复串行化；留存清理失败不会把已经保存的新观察误报为保存失败。存在 pending 操作时暂停 DuckDB 的 Parquet 导出，避免导出已知未同步状态。
- 恢复与镜像重试均绑定原文件指纹；归档变化时拒绝继续，镜像回放遇到冲突保留待处理状态，保护后来已经恢复或更新的记录。

## 工具使用

在项目根目录使用已有 `.venv`，无需新增依赖。输入为受支持的观察归档或操作 ID，输出为 JSON 摘要；不会打印记录正文或调用模型。`--data-dir` 可选择另一数据目录，归档仍须在该目录的 `archives/` 下。

```bash
# 只读检查文件；不打开 DuckDB，可在服务运行期间执行
.venv/bin/python scripts/restore_observation_archive.py data/archives/某批次.jsonl.gz

# 只读查看待处理操作
.venv/bin/python scripts/restore_observation_archive.py --pending

# 真正恢复；先检查任务已停止，再通过既有托管启动器停止服务，避免 DuckDB 文件锁
.venv/bin/python scripts/restore_observation_archive.py data/archives/某批次.jsonl.gz --apply

# 查看某操作的文件和指纹，随后显式重试镜像同步
.venv/bin/python scripts/restore_observation_archive.py --reconcile 操作ID
.venv/bin/python scripts/restore_observation_archive.py --reconcile 操作ID --apply
```

文件预览验证完整性，**不检查活跃库冲突**；冲突在 apply 的写入前检查。写操作使用 DuckDB，服务运行时可能因锁失败，脚本不会自动停服务。使用现有 `marketpilot_local.py stop/start` 管理服务，操作后重新检查 `--pending`。返回 `failed_or_pending` 时先查看待处理记录，不能仅凭脚本退出码假定两库都未写入。不要手工删除 pending 所绑定的原归档或覆盖当前冲突记录。

## 验收

相关改前基线 33 项通过。新增 24 项回归，最终完整后端 **663 passed，23 项既有 lxml 弃用提示**。包括晚出现的非法类型／重复 ID／截断 gzip、manifest 篡改、写盘与 SQLite 提交失败、DuckDB 首次写后失败的事务回滚、重复恢复、镜像冲突、延后重试、路径／符号链接拒绝、服务占用 DuckDB 时的真实 CLI 预览以及 pending 导出门控。坏 JSON 在旧实现中已能整文件拒绝，没有将此声称为新复现缺陷。

通过既有托管启动器重载，服务健康正常；新操作表已创建，操作总数 0、pending 0。32 份 news_impact／mtf_backtest／workspace_task 原 payload 哈希、15 条模型用量、16 条历史任务和全部 21 个原归档文件哈希保持不变，没有新增生产归档文件。旧观察归档 1 个／218 行经只读验证；另外 20 个为不同格式的新闻版本归档，本轮只核对原文件哈希，未宣称内容逐项通过新格式验证。业务预算未配置、自动快析开关保持开启、有效状态仍为 budget_paused。


## 剩余边界

SQLite 为主库，DuckDB 为镜像；这是持久化操作记录与重放机制，不是跨数据库共同事务。常规保存路径的任意双库失败尚未全部纳入日志；多个独立 Store／进程同时写入、断电及永久磁盘损坏未完成专项认证。校验只能证明文件完整性，不能证明金融事实真实。

每股 1000 条／90 天的既有留存策略未变，研究／任务／回测／用量不纳入清理。按日周合并批次、磁盘容量监测和更广泛类型治理仍待后续；未声称磁盘占用已经下降。已有新闻版本归档不改为本格式。
