# efinance 是否可替代 OpenD / TradingView

评估日期：2026-10-05（北京）。用户最近Star的相关仓库为 Micro-sheep/efinance、D4Vinci/Scrapling。efinance审查固定commit：`c8fd370a3109b2d14a121e3a32a86e9c8354b01b`。当前任务只做评估与小样本验证，没有安装新依赖、替换生产配置或调用付费模型。

**结论：efinance可列为美股历史K线、常规报价的补充候选，不能整体替代当前OpenD资金和TradingView报价/期权。报价可取得，不等于已确认盘中实时。**

| 当前用途 | efinance核查结果 | 建议 |
|---|---|---|
| OpenD：美股资金分布、流入/流出饼图与曲线 | NVDA、AAPL资金分钟接口成功返回JSON，但klines均为空；贵州茅台相同接口返回240条。文档get_history_bill明确写沪深市场，公开字段主要为净流入，没有当前饼图要求的各档独立流入/流出。 | 不能替代。保留Futu原生美股数据。不能将空结果当0，也不能仅凭净值反推流入/流出。 |
| TradingView：美股报价、盘前/盘后 | 两股常规收盘价分别233.95、333.69，与当前TV regular报价一致。接口实际重定向到push2delay.eastmoney.com；返回f124对应纽约2026-10-02 16:00，交易日f297=20261002。小样本没有返回独立盘后价格；TV当次display_price分别234.22、333.60（含盘后）。 | 可研究为常规/延迟报价备源；未证明延迟秒数、开市时及时性或盘后覆盖，不替换主源。delayed域名本身不能推出15分钟或其他精确延迟。 |
| TradingView：美股期权链、IV、Greeks、排行/快照异动 | 仓库公开目录、stock/common getter接口清单未发现美股期权链、IV/Greeks、OI或期权逐笔接口。futures主要是中国期货市场，不能据名称推成美股期权。 | 不能替代期权源，也不能补上当前成交量/OI/逐笔缺口。 |
| 历史K线 | NVDA日K请求（klt101、fqt0不复权）返回9月28日到10月2日5条；日期唯一、OHLC有效。第二次相同日K请求RemoteProtocolError，没有反复重试。 | 有用的候选，但不是稳定性验收；若接入需超时/退避、缓存、明确复权/单位与来源，先影子比对。 |

## 方法与证据

- efinance是个人维护的免费Python封装，上游主要是东方财富网页接口；没有独立行情授权、交易所覆盖或时延SLA的已核验证据。
- 原始代码搜索接口对NVDA/AAPL均HTTP200，但业务code404/msg `Path mismatch`，未能取得行情ID。通过东方财富官方页面确认105.NVDA/105.AAPL后直接请求上游。
- 单次最多2个并发、10秒超时。没有下载全市场，没有安装/运行上游仓库；没有提交账号/Cookie。部分资金HTTP端点为便于验证改用HTTPS，明确不是未修改SDK的安装验收。只跟随观察到的HTTPS push2delay.eastmoney.com重定向；没有绕过认证或关闭TLS验证。
- NVDA/AAPL当前资金曲线0/0条，沪深对照240条且时间唯一。这支持“这两个美股当前不可用”，不是对所有美股永久不支持的证明。
- 股票报价仅比较常规时段字段，未将盘后价格与常规收盘混比。两个样本常规价格差均0；不能由休市数据推断盘中准确率、实时延迟或所有证券覆盖。
- 额外实现风险：上游默认fqt1复权；get_quote_history_single使用verify=False；部分端点HTTP；返回Unix更新时间转换为主机本地时间后删除原字段。若以后适配，需保留原始Unix时间、用显式时区并保持TLS验证。
- README标MIT许可，同时有“仅供学习交流/不得商业用途”的声明；后续公开/商业用途要核对代码与数据两层使用范围。本次本地只读评估未传播账户资料。
- Scrapling是网页抓取框架，适合补充公开新闻/财报网页提取与页面结构变化处理；不是行情供应商，其抓取能力不自动提供美股资金/期权字段。本轮未安装或深测它。

## 可复查材料

- [Notebook](../data/provider-review-20261005/assessment.ipynb)：只读本次JSON，包含报价价格差、资金空值与时间唯一、K线检查；已执行对应代码单元（标准Python，不联网）。
- [搜索/初次测试](../data/provider-review-20261005/probe.json)、[不跟随跳转](../data/provider-review-20261005/direct-probe.json)、[跟随延迟域](../data/provider-review-20261005/followed-probe.json)、[当前TradingView对照](../data/provider-review-20261005/current-comparison.json)。均为小样本公开行情/请求元数据，非私有账户信息。
- [只读探针](../scripts/probe_efinance_source.py)：项目venv执行，输出路径为第一参数；`--verified-ids`仅使用本轮独立验证的两个行情ID。后续环境可能改变，命令再次运行会产生新的联网采样，不表示数据永久可用。

## 原始来源

- [efinance](https://github.com/Micro-sheep/efinance)
- [固定版本stock接口](https://github.com/Micro-sheep/efinance/blob/c8fd370a3109b2d14a121e3a32a86e9c8354b01b/efinance/stock/getter.py)
- [固定版本common实现](https://github.com/Micro-sheep/efinance/blob/c8fd370a3109b2d14a121e3a32a86e9c8354b01b/efinance/common/getter.py)
- [NVDA行情ID](https://quote.eastmoney.com/unify/r/105.NVDA)、[AAPL行情ID](https://quote.eastmoney.com/q/105.aapl.html)
- [Scrapling](https://github.com/D4Vinci/Scrapling)
