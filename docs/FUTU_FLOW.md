# 富途原生资金数据接入（2026-10-04）

## 已验证结果

官方 Futu OpenD 10.11.7108 与独立 futu-api 10.11.7108 SDK 已部署。用户在OpenD窗口独立登录后，NVDA与AAPL真实只读资金请求均为ok。NVDA数据源日期2026-10-02（周末最近交易日）：

- 流入67.14亿美元、流出64.57亿美元、净流入2.57亿美元。
- 四档完整；分时391点，历史日250点、周52点、月12点。
- 分布源时间2026-10-02T23:59:58Z（北京10/03 07:59）；不把抓取时间写成源时间。
- 原始脱敏摘要见`futu-flow-live-probe.json`，只含公开个股资金字段、不含账号/持仓/凭据。
- 54项测试通过，前端构建通过，真实页面分时/日/周/月切换验证无控制台错误。构建保留已有大资源包警告。

当前成功仅针对资金接口和已试标的，不代表所有账户、标的、市场均有同等行情权限，也不代表整个MarketPilot报价已改用富途。没有购买行情卡；没有解锁交易、下单或调用账户/持仓接口。

## 实现

`ActivityAdapter.money_flow` 默认auto先尝试本机OpenD；如富途不可用且已配置Polygon，则按原路径回退。使用独立flow-v3缓存30秒，断源时保留原数据/源时间并标记stale。`Service.flow`不会把券商原生数据交给自定逐笔分档算法，也不会覆盖原生历史曲线。

富途`get_capital_distribution`映射八个流入/流出字段到特大/大/中/小四档；`get_capital_flow`读取分时、日、周、月。不存在的未分类额保持null，缺失金额不填0。分档阈值和主动方向采用券商定义，不声称等同当前Polygon推断方法。

历史接口只返回净流入系列，不能还原历史买入/卖出额。故资金页左侧始终为最近可得交易日分布，右侧随周期切换；历史净额按源值绘制，不做跨周期累计，也不制造历史饼图。仅常规盘；不是盘前盘后资金。返回status=ok表示取数成功，行情延迟仍未独立测量。

SDK在子进程运行，允许的SDK调用只有`OpenQuoteContext`、`get_capital_distribution`、`get_capital_flow`、连接超时及关闭。仅连接127.0.0.1，传入环境变量为HOME/PATH/LANG/TMPDIR原值，不含券商/LLM密钥；SDK输出日志隐藏，错误输出使用分类码，45秒超时终止子进程，退出关闭连接。

## 路径和复现

- app：`~/Github/tool/stock/futu-opend/Futu_OpenD.app`，需保持运行且已登录；关闭牛牛或TradingView不影响此只读连接。
- SDK：MarketPilot `data/futu-runtime/.venv`（忽略目录）。版本锁为`scripts/futu-sdk-requirements.lock`。
- 安装：`uv venv --python .venv/bin/python data/futu-runtime/.venv`，`uv pip install --python data/futu-runtime/.venv/bin/python -r scripts/futu-sdk-requirements.lock`。
- Probe：`.venv/bin/python scripts/probe_futu_flow.py NVDA`。
- API：`GET http://127.0.0.1:8787/api/flow/NVDA`。
- 可选设置：`MONEY_FLOW_PROVIDER=auto|futu|polygon`，`FUTU_OPEND_PORT=11111`；默认无须改env。
- 源文件备份：`data/futu-integration-backup/`，不含账号和env。

OpenD无需交易解锁。本机没有新增开机启动/外网监听/Telnet配置。退出OpenD后新数据会停止，界面以原时点/stale或不可用提示为准。

官方依据：[OpenD部署](https://openapi.futunn.com/futu-api-doc/quick/opend-base.html)、[资金分布](https://openapi.futunn.com/futu-api-doc/en/quote/get-capital-distribution.html)、[资金流向](https://openapi.futunn.com/futu-api-doc/en/quote/get-capital-flow.html)。
