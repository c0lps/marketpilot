# MarketPilot 新闻来源、延迟与关键词监测方案

日期：2026-10-05（北京）。本轮定向检查代码、实际配置布尔值、只读缓存，测试公开标题接口，并检索用户本地与GitHub归档/官方仓库。不部署爬虫、不创建持续自动化、不发送通知、不调用付费模型。结论：需要新增后台新闻采集；优先订阅/API，无订阅源的公开网页再定点抓取。

## 当前管线

| 来源 | 状态 | 手段与范围 |
|---|---|---|
| Yahoo Finance search | 启用，实测可用 | query1.finance.yahoo.com/v1/finance/search，q=股票代码、newsCount50，同时查询公司名帮助标题匹配；结果可能夹杂不相关标题 |
| Yahoo Finance RSS | 启用，实测可用 | feeds.finance.yahoo.com/rss/2.0/headline，s=股票代码、regionUS、langen-US |
| Google News RSS | 启用，实测可用 | news.google.com/rss/search，英文公司别名+stock+when:7d、US英语；新闻链接是聚合器转跳，不是已解析原文 |
| Finnhub company-news | 代码存在，当前未启用 | FINNHUB_API_KEY未配置；不能计入当前实际来源 |
| SEC 8-K链接补充 | 代码存在，当前未启用 | SEC_USER_AGENT未配置。代码取发行人submission中的8-K，新闻列表仅追加链接，不取正文；当前只用filingDate和UTC午夜占位，启用前应保留日期精度并接acceptanceDateTime，不能当作秒级发布时间 |

实现：backend/marketpilot/adapters/news.py。3个公开源并发HTTP/RSS，feedparser解析；只匹配标题中的ticker/硬编码公司别名/搜索所得公司名。规范化标题去重，按published_at倒序，后端最多30条，资讯页显示12条。没有正文抓取、宏观关键词规则、独立全市场事件采集或语义事件聚类。

Service._news_full先把原始标题入news-raw-v2缓存，再并行FinBERT标题评分与LLM标题摘要；摘要不是读取新闻全文得到的判断。相同输入的成功摘要有7天内容指纹缓存、两个LLM并发槽位。完整news响应仍走sentiment-v2缓存，TTL600秒。原始新闻与评分/摘要没有独立的常规展示刷新周期。冷请求9秒仍未完成时返回旧结果或部分原始标题，处理任务继续后台运行。

## 延迟与实际验证

延迟应拆成：发行方发布/聚合器收录 → Pilot下一次采集 → 标题评分/摘要 → 前端展示。当前没有逐条first_seen_at、source_updated_at、source_published_at精度和源级历史采样，无法计算发布到发现的真实P50/P95。

- 资讯页每次请求结束后约15秒再轮询（不是严格15秒全链路更新），只有资讯tab启用请求。
- 后端完整新闻缓存10分钟；持续开着资讯页时，系统可再增加接近10分钟的采集等待，此外还有上游收录/缓存、抓取及处理耗时。关闭相关入口没有独立采集循环，不能给延迟上限。存在情绪提醒时alert_loop每30秒可能触发sentiment，但仍受600秒缓存约束，不等于通用新闻监测。
- 实查NVDA正式原始缓存获取时刻是2026-10-04 11:41:53北京，评分缓存写入11:41:59北京；当前sentiment_drop规则数0。缓存停留是按需采集的实际证据。本次探针不会更新正式缓存。
- 2026-10-05 01:53北京，单次NVDA标题接口测试：Google0.641秒/100标题/96匹配；Yahoo RSS1.032秒/20标题/3匹配；Yahoo search1.390秒/50标题/6匹配。合并146个规范化标题，98个相关，最终30条。首次另一采样也全部成功；不能据两次采样推稳定性SLA。
- 本次Yahoo相关标题最新发布时间为北京时间10月5日01:33，Google为10月5日00:16:05。这仅是接口里最新文章的发布时间，不能把文章年龄当作收录延迟，更不能声称“Google延迟97分钟”。
- 每HTTP阶段8秒超时、失败最多再尝试一次，429会按host退避60秒；不是整个新闻任务8秒总超时，也不是秒级新闻推送。

## 是否需要爬虫与推荐结构

需要持续事件采集能力，但先改调度与数据流比先换爬虫更有效。建议直接复用Pilot现有HTTP/feedparser和SQLite，新增明确来源清单、独立后台任务及“市场新闻雷达”；未打开页面也继续采集（前提是本机服务运行、电脑未休眠、网络可用）。

建议起步10个左右源，不全网抓取：

1. 官方：Fed新闻/讲话RSS、BLS数据发布RSS、SEC公司申报API、自选公司的IR新闻/财报页面。SEC官方API提供无Key的发行人提交数据，官方描述submissions通常在披露后小于1秒更新；这是上游典型处理延迟，不是Pilot延迟保证。现在的SEC适配还缺真实User-Agent和时间精度，应先完善。
2. 新闻覆盖：保留Yahoo/Google；按需要增加财经快讯源。先找官方RSS/公开API，验证可用性和缓存，再考虑RSSHub已有route。不要把热榜等同于最新事件；不要把多个工具访问同一聚合器算成多个独立信源。
3. 网页补充：只有没有订阅源的固定公开网页使用Scrapling，针对新闻列表CSS/结构化JSON、canonical URL、日期字段抽取；新链接才按需抓正文，不每轮重抓全文/运行浏览器。付款墙、登录权限、验证码和站点限制另行处理，当前未作绕过或配置。

起步间隔是设计建议，不是实测SLA：重要官方feed60–120秒；普通财经/公司页面2–5分钟；低更新页面10–30分钟。按站点允许频率、条件GET/ETag、源缓存、HTTP429退避调整。已知事件日可针对相关源短暂提频，不能用一个全局30秒频率压所有站点。RSSHub当前route缓存默认300秒，单纯把Pilot轮询缩到30秒也不会突破这层缓存；选中route时须评估源缓存并单独调整自建实例。

规则分三层：宏观（Fed/FOMC/rate cut/CPI/payrolls/tariff/sanctions/原油/利率）、行业（AI/GPU/chip/export controls/datacenter/semiconductor）、公司（ticker/公司名/关键产品/earnings/guidance/buyback/订单/诉讼）。需要词边界、AND/OR/排除词，不能只靠几个字符串，也不能把所有“AI/Apple”提及都当高相关。重要官方feed先全量收取发布条目，再分类，避免关键词先过滤掉关键公告。

落库字段：直接与聚合链接、publisher、原始/精度标记的published_at、first_seen_at、last_seen_at、updated_at、内容hash、事件ID、匹配规则、ticker/sector/macro标签、来源级成功/失败/下次重试/缓存年龄。按URL/hash识别更新、按事件归并转载，保留最早可证实的发布时间；日期精度只有日时不得补成精确新闻时刻。

标题和来源到达先展示；FinBERT/翻译/LLM分析异步补充。规则与去重可本地完成，模型只针对新增且重要的事件或用户展开分析，不能每分钟把全部旧新闻交给LLM。需同时记录漏报/误报样例、新事件数、重复率、源故障和队列积压；真实披露到发现延迟与抓取耗时分开。

## 成熟方案对照

截至本次核查，以下仓库均未archive，维护与许可状态以candidate-metadata.json为准；没有在本机部署或运行验证，不以Star证明数据实时。

| 项目 | 来源/作用 | 本次取舍 |
|---|---|---|
| Scrapling | 用户新Star；PythonHTTP/动态网页、选择器、并发spider；BSD3 | 适合少量固定网页补抓。其spider队列调度不是按钟表周期监测；仍需Pilot后台循环/外部定时与事件库。优先普通HTTP，动态浏览器按需。 |
| RSSHub | 官方新检索；已有网站RSS路由、可自建；AGPL3 | 无官方RSS时可优先复用route；默认300秒缓存需核查。不把公共实例当秒级SLA。 |
| changedetection.io | 官方新检索；固定网址变化监测、CSS/关键词/正则、可配检查时段和REST API；Apache2 | 若用户需要立即可视化配置“网址+关键词+周期”，最贴近现成工具；还需适配结构化新闻与Pilot去重，不必再部署第二套主看板。 |
| Horizon | 用户正式归档Thysrael/Horizon，源码MIT，已有RSS/Atom、Google、金融内容源，AI配置/画像与每日简报 | 适合晚间/早晨筛选阅读与深研究，不作为分钟级主采集器。参考profile/event去重或以后作为简报层。 |
| TrendRadar | 用户往期归档含CharlieDaQin fork/收藏信息；本轮核对sansan0维护主仓库，GPL3。RSS、关键词、增量模式、时间表、MCP | 成熟的主题热点订阅方案，可借鉴关键词/增量状态；默认热榜依赖NewsNow，热榜不保证美股原始快讯完备。若独立部署可关闭AI/外部推送，本次没有启用。 |
| NewsNow | TrendRadar依赖，MIT；聚合热门/最新榜单 | 可用于注意力/中文市场热点背景，不替代原始公告。不能把第三方API响应时刻当作文章发布时间。 |
| Crawl4AI / Firecrawl | 用户旧归档README包含；网页/全文抽取，Apache2/AGPL3 | 比少量固定站点所需更重。Pilot不需要重新部署通用站点抓取平台；只有大规模正文抽取时再评估。 |
| TradingAgents / daily_stock_analysis / company-research-agent | 用户72个重点归档中存在 | 是研究/日报链路，非低延迟资讯采集基础设施，不因已归档就塞进实时抓取链。 |

首选组合：Pilot现有订阅处理+独立后台采集+Scrapling定点补抓，RSSHub按route需求补充。优先解决“页面关闭就停、600秒缓存、宏观关键词缺失、仅标题、时间与事件身份不完整”，而不是换一个更大的聚合前端。若要求无代码配置固定网站监测，changedetection.io为替代实现路径；Horizon留在简报研究层。

## 验证材料

- [精确时刻与匹配采样](../data/news-review-20261005/detailed-source-probe.json)、[配置与正式缓存证据](../data/news-review-20261005/current-pipeline.json)、[候选维护/许可元数据](../data/news-review-20261005/candidate-metadata.json)
- [Notebook](../data/news-review-20261005/assessment.ipynb)：仅读已捕获元数据，已执行同一检查代码，不联网、不花模型额度。
- [只读标题探针](../scripts/probe_news_sources.py)：不实例化Service/Store/LLM/FinBERT、不改变正式缓存。运行会读取3个公开源的新快照。
- 正式应用代码未改。本轮没有验证真实新闻端到端传播时延、爬虫发布日行为、登录/付费媒体抓取或新服务启动。

原始参考：
