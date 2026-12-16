# 期权数据源核验与选择（2026-10-04）

目标：用期权市场证据辅助个股方向/风险研究，不把单笔Call/Put成交、GEX或Max Pain当成确定性价格预测。

## 本机实测

- 富途OpenD：NVDA未来14天期权链请求失败，分类为permission_denied。仅确认行情权限不足，尚未确认具体是底层证券还是OPRA权限；不能建议仅购买某张卡就一定解决。未改权限、未购买服务。见futu-options-capability-probe.json。现有资金接口仍正常。
- TradingView认证Options scanner：底层NASDAQ:NVDA返回4231个可用合约总数（只抽样4条，未下载全链）。近到期2026-10-09、行权价230–235的六条Call/Put，bid/ask、IV、Delta、Gamma可用；update_mode全部delayed_streaming_900。此次volume及三种候选OI字段均为空，不证明任何TradingView界面都没有OI，只说明此已验证接口未取到它们。见tradingview-options-near-atm-probe.json。
- 上述股票quote模式streaming不代表期权也是streaming。Options响应time是响应时间，非成交时间。没有把延迟期权数据接成实时信号。
- 既有Tradier适配当前为Sandbox接口；官方Sandbox期权延迟15分钟，Greeks不提供，不能把它用于实盘微观结构分析。

## 选择

| 来源 | 合适用途 | 当前限制 |
| --- | --- | --- |
| 富途官方API | 复用已有OpenD，期权链/成交量/OI/IV/Greeks/报价，以及权限允许时的逐笔 | 本机期权链权限未过；需核对实际行情权限后验证，不承诺额外费用为零 |
| TradingView | 看盘、期权报价和IV/Greeks对照 | 本次接口期权15分钟延迟且未获得成交量/OI，不宜作为实时流主源 |
| Massive（原Polygon）OPRA | 自建美股期权实时成交+报价匹配、合约链和统计 | 未配置API Key或验证套餐；需要相应数据权限，未购买 |
| ThetaData | 历史期权成交/报价与Greeks重建、策略回测候选 | 未做本机接入/横向数据质量实测，需要核实历史范围与权限 |
| Tradier | 已有其券商账户时的期权链/报价 | 官方Greeks小时更新；Sandbox不提供Greeks且延迟，非本次优先 |

建议先核对已有富途期权API权限，能使用时作为第一版来源。如果重点是真正盘中逐笔期权资金流，再评估Massive；如果重点是验证历史预测方法，再评估ThetaData。

至少需要按到期日/行权价统计Call/Put成交量和OI、OI源日期、IV偏斜/期限结构、价差流动性及成交相对NBBO位置。OI不能当成盘中实时新增仓位；成交主动方向属于推断，开平仓和复杂组合未识别时须保留unknown。仅OI不能证明做市商净Gamma仓位，GEX应明确符号假设；Max Pain、Call/Put比和异常成交必须经过时间对齐、样本外/走步回测，不直接生成确定性涨跌。

官方来源：
- https://openapi.futunn.com/futu-api-doc/en/quote/get-option-chain.html
- https://www.tradingview.com/support/solutions/43000760837-options-chain-overview/
- https://github.com/shner-elmo/TradingView-Screener/blob/master/src/tradingview_screener/screeners.py
- https://massive.com/docs/rest/options/overview
- https://thetadata.net/docs/operations_excel/option_history_greeks_all.html
- https://docs.tradier.com/docs/market-data
- https://www.cboe.com/document/tech-spec/document/technical-specifications/cboe-titanium-u.s.-options-complex-book-process
