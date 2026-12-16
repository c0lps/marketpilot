import type {MouseEvent, ReactNode} from 'react';

/** soft-on-* class for chart path CTA (news / calendar / other path / ghost). */
export function softOnClass(
  chartTab: string | null | undefined,
  mode: 'always-path' | 'maybe-path' | 'gated' = 'maybe-path',
  gatedOn = true,
): string {
  if (mode === 'gated' && !gatedOn) return 'ghost';
  if (chartTab === 'news') return 'ghost soft-on-news';
  if (chartTab === 'calendar') return 'ghost soft-on-cal';
  if (mode === 'always-path') return 'ghost soft-on-path';
  if (chartTab && chartTab !== 'price') return 'ghost soft-on-path';
  return 'ghost';
}

/** soft 条默认题注；footer 看盘判断用「复制定位」变体（勿并入本钮）。 */
export const SOFT_JUDGMENT_TITLE = '回到个股判断 · Shift+点击复制 · Shift+q';
export const FOOTER_JUDGMENT_TITLE = '回到个股判断 · Shift+点击复制定位 · Shift+q';
/** footer 按钮文案 / Shift 复制（与 SoftJudgmentBtn「回判断」分流）. */
export const FOOTER_JUDGMENT_COPY = '看盘判断 · 大事小事 + 市场对照 · 无笔记 · 无下单';

export function SoftJudgmentBtn({
  onClick,
  title = SOFT_JUDGMENT_TITLE,
  className = 'ghost',
}: {
  onClick: (e: MouseEvent) => void;
  /** soft 默认；勿把 footer「复制定位」变体硬塞进 soft 条。 */
  title?: string;
  /** 默认 ghost；头栏 qh-hint-hit 等可覆盖。 */
  className?: string;
}) {
  return (
    <button
      type="button"
      className={className}
      title={title}
      aria-keyshortcuts="Shift+q"
      onClick={onClick}
    >
      回判断
    </button>
  );
}

/** more/market soft 中钮：开热力 / 开趋势 / 开日历 / 去搜索（Shift 复制 label）。 */
export function SoftDeskCta({
  label,
  title,
  onGo,
  keyshortcuts,
  ariaLabel,
  leadingSpace = true,
}: {
  label: string;
  title: string;
  onGo: () => void;
  keyshortcuts?: string;
  ariaLabel?: string;
  leadingSpace?: boolean;
}) {
  const resolvedAria = ariaLabel !== undefined ? ariaLabel : softDeskAriaLabel(label);
  return (
    <>
      {leadingSpace ? ' ' : null}
      <button
        type="button"
        className="ghost"
        title={title}
        aria-label={resolvedAria}
        aria-keyshortcuts={keyshortcuts}
        onClick={async (e) => {
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(label);
            } catch {}
            return;
          }
          onGo();
        }}
      >
        {label}
      </button>
    </>
  );
}

/** Derive aria-keyshortcuts for SoftDeskCta from soft mid-button label. */

/** SoftDeskCta / more·market「开日历」→ 大事日历台（Alt+4）；判断页亦可用 e。图·催化热键 e 走 PathCtas.PATH_CHART_CALENDAR_TITLE / SoftCalendar，勿混。 */
/** Soft CTA 共用：再点滚动并高亮图区。 */
export const SOFT_SCROLL_HIGHLIGHT = '再点可滚到并高亮图区·会播报';
/** 通用：· Shift+点击复制（题注后缀）。 */
export const SOFT_SHIFT_COPY_TAIL = ' · Shift+点击复制';
/** · Shift+点击复制标题（分组标题等）。 */
export const SOFT_SHIFT_COPY_TITLE_TAIL = ' · Shift+点击复制标题';
/** · Shift+点击复制迷你走势。 */
export const SOFT_SHIFT_COPY_SPARK_TAIL = ' · Shift+点击复制迷你走势';
/** · Shift+点击复制开盘时间。 */
export const SOFT_SHIFT_COPY_OPEN_TIME_TAIL = ' · Shift+点击复制开盘时间';
/** · Shift+点击复制扫读。 */
export const SOFT_SHIFT_COPY_SCAN_TAIL = ' · Shift+点击复制扫读';
/** · Shift+点击复制扫读行。 */
export const SOFT_SHIFT_COPY_SCAN_ROW_TAIL = ' · Shift+点击复制扫读行';
/** · Shift+点击复制状态。 */
export const SOFT_SHIFT_COPY_STATUS_TAIL = ' · Shift+点击复制状态';
/** · Shift+点击复制当前基准说明。 */
export const SOFT_SHIFT_COPY_BENCH_NOTE_TAIL = ' · Shift+点击复制当前基准说明';
/** · Shift+点击复制分时涨跌。 */
export const SOFT_SHIFT_COPY_INTRADAY_TAIL = ' · Shift+点击复制分时涨跌';
/** · Shift+点击复制5日α。 */
export const SOFT_SHIFT_COPY_5D_ALPHA_TAIL = ' · Shift+点击复制5日α';
/** · Shift+点击复制 · 单击开日历。 */
export const SOFT_SHIFT_COPY_CAL_CLICK_TAIL = ' · Shift+点击复制 · 单击开日历';
/** · Shift+点击复制 · Alt+看舆情。 */
export const SOFT_SHIFT_COPY_NEWS_ALT_TAIL = ' · Shift+点击复制 · Alt+看舆情';
/** · Shift+点击复制 · 点击开趋势。 */
export const SOFT_SHIFT_COPY_TREND_CLICK_TAIL = ' · Shift+点击复制 · 点击开趋势';
/** · Shift+点击复制定位。 */
export const SOFT_SHIFT_COPY_LOCATE_TAIL = ' · Shift+点击复制定位';
/** · Shift+点击复制当前。 */
export const SOFT_SHIFT_COPY_CURRENT_TAIL = ' · Shift+点击复制当前';
/** · Shift+点击复制布局扫读。 */
export const SOFT_SHIFT_COPY_LAYOUT_SCAN_TAIL = ' · Shift+点击复制布局扫读';
/** · Shift+点击复制日期。 */
export const SOFT_SHIFT_COPY_DATE_TAIL = ' · Shift+点击复制日期';
/** 裸题注：Shift+点击复制（无前置中点）。 */
export const SOFT_SHIFT_COPY_PLAIN = 'Shift+点击复制';
/** 裸题注：Shift+点击复制标题。 */
export const SOFT_SHIFT_COPY_TITLE_PLAIN = 'Shift+点击复制标题';
export const SOFT_SHIFT_COPY_GAP_EMPTY = 'Shift+点击复制跳空空态';
export const SOFT_SHIFT_COPY_ALPHA_EMPTY = 'Shift+点击复制α空态';
export const SOFT_SHIFT_COPY_RECENT_EMPTY = 'Shift+点击复制最近空态';
export const SOFT_SHIFT_COPY_HOTKEY_HINT = 'Shift+点击复制热键提示';
export const SOFT_SHIFT_COPY_WATCH_FEW = 'Shift+点击复制自选较少提示';
export const SOFT_SHIFT_COPY_RANGE_HL = '；Shift+点击复制样本高低';
export const SOFT_SHIFT_COPY_SENTIMENT = 'Shift+点击复制情绪轨迹';
export const SOFT_SHIFT_COPY_TODAY_HDR = 'Shift+点击复制今天标题';
export const SOFT_SHIFT_COPY_EARLIER_HDR = 'Shift+点击复制更早标题';
export const SOFT_SHIFT_COPY_COPYTEXT_TAIL = ' · Shift+点击复制文案';
export const SOFT_SHIFT_COPY_LABEL_PLAIN = 'Shift+点击复制标签';
export const SOFT_SHIFT_COPY_CAPTION = 'Shift+点击复制图注';
export const SOFT_SHIFT_COPY_TOOL_STATE = 'Shift+点击复制工具区状态 · 热键 w · Shift+w 循环更多页';
export const SOFT_SHIFT_COPY_AVG_STATE = 'Shift+点击复制均线状态 · 热键 a';
/** Shift+点击复制标签 · … · SCROLL（SW 价量/舆情/催化页签）。 */
export const SOFT_SHIFT_COPY_LABEL_SCROLL_MID = 'Shift+点击复制标签 · ';
export const SOFT_SHIFT_COPY_INTERVAL_MID = 'Shift+点击复制该周期 · 热键 ';
export const SOFT_SHIFT_COPY_EVENT_LOC = 'Shift+点击复制事件定位';
export const SOFT_SHIFT_COPY_CALIBER = 'Shift+点击复制口径';
export const SOFT_SHIFT_COPY_REPLAY = '开关历史K线回放（本机）· Shift+点击复制';
export const SOFT_HOME_ENTER_JUDGMENT_TITLE = '点击进入判断 · Shift+点击复制 · Alt+点击开图（跟上次页签）';
export const SOFT_SHIFT_COPY_BT_STATUS = ' · Shift+点击复制底栏状态';
export const SOFT_SHIFT_COPY_BG_STATE = 'Alt+M · Shift+点击复制背景状态';
export const SOFT_SHIFT_COPY_FX_STATE = 'Shift+点击复制期货/货币显示状态';
export const SOFT_SHIFT_COPY_TIP = 'Shift+点击复制提示';
export const SOFT_SHIFT_COPY_PAGE_TITLE = 'Shift+点击复制页标题';
export const SOFT_SHIFT_COPY_CATEGORY = 'Shift+点击复制分类';
export const SOFT_SHIFT_COPY_REGION = 'Shift+点击复制地区';
export const SOFT_SHIFT_COPY_PERIOD = 'Shift+点击复制该周期';
export const SOFT_SHIFT_COPY_FIELD = 'Shift+点击复制字段';
export const SOFT_SHIFT_COPY_SCENARIO = 'Shift+点击复制情景';
export const SOFT_SHIFT_COPY_MOVE = 'Shift+点击复制异动';
export const SOFT_SHIFT_COPY_CHART_TITLE = 'Shift+点击复制图表标题';
export const SOFT_SHIFT_COPY_RUN_ID = 'Shift+点击复制 run id';
export const SOFT_SHIFT_COPY_USAGE_SCAN = 'Shift+点击复制用量扫读';
export const SOFT_SHIFT_COPY_FEE_SCAN = 'Shift+点击复制费用扫读';
export const SOFT_SHIFT_COPY_REQ_ID = 'Shift+点击复制请求ID';
export const SOFT_SHIFT_COPY_SRC_SCAN = 'Shift+点击复制来源扫读';
export const SOFT_SHIFT_COPY_DATASET = 'Shift+点击复制数据集标识';
export const SOFT_SHIFT_COPY_VERIFY_STATS = 'Shift+点击复制核对统计';
export const SOFT_SHIFT_COPY_PERIOD_SCAN = 'Shift+点击复制该期间扫读';
export const SOFT_SHIFT_COPY_METRIC_SCAN = 'Shift+点击复制该指标扫读';
export const SOFT_SHIFT_COPY_AMOUNT = 'Shift+点击复制金额';
export const SOFT_SHIFT_COPY_NETFLOW = 'Shift+点击复制净流入';
export const SOFT_SHIFT_COPY_PATH = 'Shift+点击复制路径';
export const SOFT_SHIFT_COPY_OHLC = 'Shift+点击复制 OHLC';
export const SOFT_SHIFT_COPY_SUBPLOT = 'Shift+点击复制副图数值';
export const SOFT_SHIFT_COPY_MEASURE = 'Shift+点击复制测量';
export const SOFT_SHIFT_COPY_CALIBER_NOTE = 'Shift+点击复制口径说明';
export const SOFT_SHIFT_COPY_REPLAY_RESULT = 'Shift+点击复制回放结论';
export const SOFT_SHIFT_COPY_STRAT_SCAN = 'Shift+点击复制策略扫读';
export const SOFT_SHIFT_COPY_EVENT_SCAN = 'Shift+点击复制事件扫读';
export const SOFT_SHIFT_COPY_TRADE = 'Shift+点击复制成交';
export const SOFT_SHIFT_COPY_PERIOD_CMP = 'Shift+点击复制该周期对照';
export const SOFT_SHIFT_COPY_TENOR = 'Shift+点击复制该期限';
export const SOFT_SHIFT_COPY_SPREAD = 'Shift+点击复制利差';
export const SOFT_SHIFT_COPY_REPLAY_T = 'Shift+点击复制回放时点';
export const SOFT_SHIFT_COPY_QUALITY = 'Shift+点击复制 quality_summary';
export const SOFT_SHIFT_COPY_STAGE = 'Shift+点击复制阶段';
export const SOFT_SHIFT_COPY_HINT_FULL = 'Shift+点击复制说明全文 · Esc 关闭气泡';
export const SOFT_SHIFT_COPY_EVENT_PLAIN = 'Shift+点击复制事件';
export const SOFT_SHIFT_COPY_MODE = 'Shift+点击复制模式';
export const SOFT_SHIFT_COPY_PROJECT_ID = 'Shift+点击复制项目 id';
export const SOFT_SHIFT_COPY_RANK = 'Shift+点击复制排行';
/** SoftNews 题注共用尾。 */
export const SOFT_NEWS_TITLE_TAIL = SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_TAIL;
/** 图·催化日历（热键 e）。≠ SoftDesk 大事日历台 Alt+4；判断页正文开日历用 SJ_DESK_CALENDAR_TITLE（e 优先）。 */
export const PATH_CHART_CALENDAR_TITLE = '打开个股图·催化日历（热键 e；≠大事日历台 Alt+4）· ' + SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_TAIL;
/** SoftChart 回路径题注中段（Shift 强制价量 + 滚动高亮 + Alt 复制）。 */
export const SOFT_CHART_RETURN_MID = 'Shift强制价量；' + SOFT_SCROLL_HIGHLIGHT + '；Alt点复制标签';
/** PathCtas/SJ 开K线题注（含 Alt/Alt+Shift；≠ SoftDesk CHART_PATH 无 Alt 变体）。 */
export const SOFT_CHART_OPEN_ALT_TITLE = '打开图页核对路径（跟上次页签）· Alt开图 · Alt+Shift价量 · ' + SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_TAIL;
/** 判断页报价区：打开K线核对（无 Alt 变体；滚动高亮共用）。 */
export const SOFT_CHART_VERIFY_TITLE = '打开K线核对 · ' + SOFT_NEWS_TITLE_TAIL;
export const SOFT_CHART_VERIFY_EXISTING_TITLE = '打开K线核对已有数值 · ' + SOFT_NEWS_TITLE_TAIL;
/** 判断页分时/日线空态：打开完整K线。 */
export const SOFT_CHART_FULL_TITLE = '打开完整K线 · ' + SOFT_NEWS_TITLE_TAIL;
/** 报价同步中：可先开K线（含 Alt/Alt+Shift）。 */
export const SOFT_CHART_PENDING_ALT_TITLE = '报价同步中时可先开K线核对已有路径 · Alt开图 · Alt+Shift价量 · ' + SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_TAIL;
/** 判断页迷你走势开K线。 */
export const SOFT_CHART_SPARK_TITLE = '打开K线 · ' + SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_SPARK_TAIL;
export const SOFT_DESK_TRENDS_LABEL = '开趋势';
export const SOFT_DESK_OPEN_CALENDAR_LABEL = '开日历';
export const SOFT_NEWS_CTA_LABEL = '看舆情';
/** PathCtas extras「开收件箱」（≠ SoftNews 看舆情；进舆情收件箱台）。 */
export const SOFT_DESK_INBOX_LABEL = '开收件箱';
export const SOFT_DESK_HEATMAP_LABEL = '开热力';
export const SOFT_DESK_SEARCH_LABEL = '去搜索';
export const SOFT_DESK_CHART_LABEL = '开K线';
/** 判断页统计点：打开K线 · Shift+点击复制… */
export const SOFT_CHART_STAT_COPY_MID = SOFT_DESK_CHART_LABEL + SOFT_SHIFT_COPY_TAIL;
/** 判断页相对强弱点：打开趋势 · Shift+点击复制… */
export const SOFT_TREND_STAT_COPY_MID = SOFT_DESK_TRENDS_LABEL + SOFT_SHIFT_COPY_TAIL;
/** 判断页脉搏卡后缀：· 打开趋势 · Shift+点击复制（≠ SoftDesk 短标「开趋势」）。 */
export const SOFT_TREND_OPEN_COPY_TAIL = ' · 打开趋势' + SOFT_SHIFT_COPY_TAIL;
/** 脉搏卡：；点击打开市场趋势 · Shift+点击复制。 */
export const SOFT_TREND_CLICK_OPEN_TAIL = '；点击打开市场趋势' + SOFT_SHIFT_COPY_TAIL;
/** 脉搏卡：；打开市场趋势 · Shift+点击复制（≠ OPEN_COPY_TAIL 中点「打开趋势」）。 */
export const SOFT_TREND_OPEN_SEMI_TAIL = '；打开市场趋势' + SOFT_SHIFT_COPY_TAIL;
/** 宏观/样本：；点击展开市场对照。 */
export const SOFT_MARKET_EXPAND_TAIL = '；点击展开市场对照';
/** 样本宽度兜底文案。 */
export const SOFT_BREADTH_SCOPE_FALLBACK = '样本宽度';
/** 基准切换题注尾：· 热键 b/Shift+b · Shift+点击复制。 */
export const SOFT_BENCH_HK_COPY_TAIL = ' · 热键 b/Shift+b' + SOFT_SHIFT_COPY_TAIL;
/** 事件加载中无舆情回调时的提示。 */
export const SOFT_NEWS_CHECK_SRC_HINT = '也可先打开舆情核对原文';
/** 模型芯片：· 点击定位模型区 · Shift+点击复制。 */
export const SOFT_MODEL_LOCATE_COPY_TAIL = ' · 点击定位模型区' + SOFT_SHIFT_COPY_TAIL;
/** 只读模型兜底 note。 */
export const SOFT_MODEL_READONLY_NOTE = '只读历史解析，不会自动扣费';
/** 首页异动等：· Shift+点击复制 · Alt+开图。 */
export const SOFT_SHIFT_ALT_CHART_TAIL = SOFT_SHIFT_COPY_TAIL + ' · Alt+开图';
/** 首页 α/跳空计数：· Shift+点击复制 · Alt+开图 · Alt+Shift价量 · SCROLL… */
export const SOFT_SHIFT_ALT_PRICE_SCROLL_MID = SOFT_SHIFT_COPY_TAIL + ' · Alt+开图 · Alt+Shift价量 · ';
/** 判断页宏观标签兜底（非仓位指令）。 */
export const SOFT_MACRO_REGIME_FALLBACK = '宏观研究标签，非仓位指令';
/** 判断页扩展时段：打开K线核对 · … · Shift+点击复制扩展报价。 */
export const SOFT_CHART_EXTENDED_TITLE = SOFT_CHART_VERIFY_TITLE + '扩展报价';
/** 休市会话：打开大事日历看开盘语境（SJ/SW/PW 共用 mid）。 */
export const SOFT_CALENDAR_OPEN_CONTEXT_MID = '打开大事日历看开盘语境';
/** 会话可点：打开K线核对会话。 */
export const SOFT_CHART_SESSION_MID = '打开K线核对会话';
/** 判断页脉搏卡：打开市场趋势核对… */
export const SJ_TRENDS_CHECK_MID = '打开市场趋势核对';
export const SOFT_CALENDAR_CTA_LABEL = '去日历';
export const SOFT_PREV_DESK_DEFAULT_LABEL = '回上一台';
/** soft「回上一台」短标映射（prevDeskTab → 文案）。 */
export const SOFT_PREV_DESK_LABELS: Record<string, string> = {
  judgment: '回判断台',
  overview: '回总览',
  trends: '回趋势',
  calendar: '回日历',
  home: '回首页',
  market: '回国债',
  heatmap: '回热力',
  options: '回期权',
  inbox: '回舆情',
  alerts: '回提醒',
  dexter: '回研究',
  quant: '回量化',
  jev: '回工作流',
  budget: '回预算',
  vibe: '回回测',
  research: '回证据',
  experiments: '回实验',
  tasks: '回任务',
  mirofish: '回MiroFish',
};
export function softPrevDeskLabel(tab: string | null | undefined): string {
  if (!tab) return '';
  return SOFT_PREV_DESK_LABELS[tab] || `回${tab}`;
}
export function softPrevDeskTitle(prevDeskTab: string): string {
  return `热键 q · 回到上一台 ${prevDeskTab}（非判断收束；收束用 Shift+q）` + SOFT_SHIFT_COPY_TAIL;
}

/** SoftDesk/SJ 趋势共用：宏观脉搏≠个股。 */
export const SOFT_MACRO_NE_STOCK = '宏观脉搏≠个股';
export const SOFT_DESK_TRENDS_TITLE = '打开全球市场趋势（热键 Alt+3）· ' + SOFT_MACRO_NE_STOCK + SOFT_SHIFT_COPY_TAIL;
export const SOFT_DESK_HEATMAP_TITLE = '打开更多·行业热力图找标的 · 无独立热键 · 选股后请回判断收束（Shift+q）' + SOFT_SHIFT_COPY_TAIL;
export const SOFT_DESK_SEARCH_TITLE = '聚焦搜索加自选（热键 /）' + SOFT_SHIFT_COPY_TAIL;
export const SOFT_DESK_INBOX_TITLE = '打开舆情收件箱看当日舆情' + SOFT_SHIFT_COPY_TAIL;
/** SoftDesk mid「开K线」题注（无 Alt；≠ SoftChart OPEN_ALT 含 Alt/Alt+Shift）。 */
export const SOFT_DESK_CHART_PATH_TITLE = '打开图页核对路径（跟上次页签）· ' + SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_TAIL;
export const SOFT_DESK_CALENDAR_TITLE = '打开大事日历台（热键 Alt+4；判断页亦可用 e）· 宏观/同日日程' + SOFT_SHIFT_COPY_TAIL;
/** 判断页正文「开日历」：e 优先；全局亦可 Alt+4。≠ SoftCalendar/PathCtas 图·催化 e。 */
export const SJ_DESK_CALENDAR_TITLE = '打开大事日历台（判断页热键 e；全局 Alt+4）· 宏观/同日日程' + SOFT_SHIFT_COPY_TAIL;
/** 判断页「m 趋势」：m 优先；全局亦可 Alt+3。≠ SoftDesk TRENDS_TITLE（Alt+3）。 */
export const SJ_DESK_TRENDS_TITLE = '打开全球市场趋势（判断页热键 m；全局 Alt+3）· ' + SOFT_MACRO_NE_STOCK + SOFT_SHIFT_COPY_TAIL;
/** 判断页正文「市场趋势」短题注（无「全球」；同 m/Alt+3）。 */
export const SJ_DESK_TRENDS_SHORT_TITLE = '打开市场趋势（判断页热键 m；全局 Alt+3）· ' + SOFT_MACRO_NE_STOCK + SOFT_SHIFT_COPY_TAIL;
/** SoftChart 按钮短标「打开完整K线」。 */
export const SOFT_CHART_FULL_LABEL = '打开完整K线';
export const SJ_DESK_CALENDAR_CHECK_TITLE = '打开大事日历台核对同日日程（判断页热键 e；全局 Alt+4）· 宏观/同日日程' + SOFT_SHIFT_COPY_TAIL;
export const SJ_DESK_CALENDAR_NEAR_TITLE = '打开大事日历台核对临近日程（判断页热键 e；全局 Alt+4）· 宏观/同日日程' + SOFT_SHIFT_COPY_TAIL;
export const SJ_DESK_CALENDAR_OPEN_TIME_TITLE = '打开大事日历台 · 宏观/同日日程' + SOFT_SHIFT_COPY_OPEN_TIME_TAIL;
export const SJ_DESK_CALENDAR_OPEN_SIMPLE_TITLE = '打开大事日历' + SOFT_SHIFT_COPY_TAIL;
export function softDeskKeyshortcuts(label: string): string | undefined {
  if (label === SOFT_DESK_OPEN_CALENDAR_LABEL) return 'Alt+4'; // 大事日历台；判断页亦可用 e（≠ PathCtas 图·催化 e）
  if (label === SOFT_DESK_TRENDS_LABEL) return 'Alt+3';
  if (label === SOFT_DESK_SEARCH_LABEL) return '/';
  // 开热力：无独立热键
  return undefined;
}

/** 开热力无独立热键 — soft mid aria-label（与 title 区分：aria 强调选股后回判断）. */
export function softDeskAriaLabel(label: string): string | undefined {
  if (label === SOFT_DESK_HEATMAP_LABEL) return '打开更多·行业热力图（无独立热键；选股后请回判断收束 Shift+q）';
  return undefined;
}

export function SoftPrevDeskBtn({
  label,
  prevDeskTab,
  onClick,
}: {
  label: string;
  prevDeskTab: string;
  onClick: () => void;
}) {
  return (
    <>
      {' '}
      <button
        type="button"
        className="ghost"
        title={softPrevDeskTitle(prevDeskTab)}
        aria-keyshortcuts="q"
        onClick={async (e) => {
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(`${SOFT_PREV_DESK_DEFAULT_LABEL} · ${prevDeskTab}`);
            } catch {}
            return;
          }
          onClick();
        }}
      >
        {label || SOFT_PREV_DESK_DEFAULT_LABEL}
      </button>
    </>
  );
}

export function SoftNewsBtn({
  onClick,
  copyText = SOFT_NEWS_CTA_LABEL,
}: {
  onClick: () => void;
  copyText?: string;
}) {
  return (
    <>
      {' '}
      <button
        type="button"
        className="ghost"
        title={SOFT_NEWS_BTN_TITLE}
        aria-keyshortcuts="n"
        onClick={async (e) => {
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(copyText);
            } catch {}
            return;
          }
          onClick();
        }}
      >
        {SOFT_NEWS_CTA_LABEL}
      </button>
    </>
  );
}

/** SoftChartPathBtn「回催化」：图·催化 e；≠ SoftDesk 大事日历 Alt+4。 */

/** Soft 正文共用路径出口短句（看舆情/去日历/回路径）；勿改热键语义。 */

/** 图页 soft 正文共用尾：再点已在* / 页签滚动高亮（标签用 SOFT_ALREADY_*）。 */
export const SOFT_OVERVIEW_SOFT_TAIL = '或页签可滚到并高亮图区·会播报。本页';
export const SOFT_OVERVIEW_SOFT_ESC = ' · Esc分层（面板/说明优先） · q' + SOFT_PREV_DESK_DEFAULT_LABEL + ' · Shift+q判断 · u复制标题 · ?指引。';

export const SOFT_NEWS_BTN_TITLE = '打开当日舆情（热键 n）· ' + SOFT_NEWS_TITLE_TAIL;
/** 判断页「看舆情」情报变体（同热键 n；滚动高亮共用）。 */
export const SOFT_NEWS_INTEL_TITLE = '打开舆情情报（热键 n）· ' + SOFT_NEWS_TITLE_TAIL;
/** 费用台：打开舆情情报费用控制（非 soft 条热键题注）。 */
export const SOFT_NEWS_BUDGET_TITLE = '打开舆情情报费用控制';
/** SoftNews 核对题注共用尾：（热键 n）· TITLE_TAIL。 */
export const SOFT_NEWS_CHECK_N_TAIL = '（热键 n）· ' + SOFT_NEWS_TITLE_TAIL;
/** 判断页：打开舆情核对发布时间（热键 n）· … */
export const SOFT_NEWS_CHECK_PUBLISHED_TITLE = '打开舆情核对发布时间' + SOFT_NEWS_CHECK_N_TAIL;
/** 判断页：打开舆情/情报核对原文（热键 n）· … */
export const SOFT_NEWS_CHECK_INTEL_SRC_TITLE = '打开舆情/情报核对原文' + SOFT_NEWS_CHECK_N_TAIL;
/** 判断页：打开舆情核对原文（热键 n）· … */
export const SOFT_NEWS_CHECK_SRC_TITLE = '打开舆情核对原文' + SOFT_NEWS_CHECK_N_TAIL;
/** 判断页：打开舆情核对事件（热键 n）· … */
export const SOFT_NEWS_CHECK_EVENT_TITLE = '打开舆情核对事件' + SOFT_NEWS_CHECK_N_TAIL;
/** 判断页事件卡：打开舆情/情报（热键 n）· …（含斜杠；≠ INTEL 无斜杠）。 */
export const SOFT_NEWS_INTEL_SLASH_TITLE = '打开舆情/情报' + SOFT_NEWS_CHECK_N_TAIL;
/** 判断页今天/更早分组：打开舆情核对…事件 · Shift+点击复制标题。 */
export const SOFT_NEWS_CHECK_TODAY_TITLE = '打开舆情核对今天事件' + SOFT_SHIFT_COPY_TITLE_TAIL;
export const SOFT_NEWS_CHECK_EARLIER_TITLE = '打开舆情核对更早事件' + SOFT_SHIFT_COPY_TITLE_TAIL;
export const SOFT_DISMISS_BTN_TITLE = '不再显示 soft 路径提示（Esc；面板/监测同步优先时不抢；? 指引可恢复；收束仍可用 Shift+q）' + SOFT_SHIFT_COPY_TAIL;
export const SOFT_DISMISS_BTN_COPY = '不再提示 soft（Esc；面板/监测同步优先时不抢；? 指引可恢复）';
/** 指引：恢复 soft 路径提示（? 与不再提示对应）· Shift+点击复制。 */
export const SOFT_RESTORE_SOFTNOTE_TITLE = '重新显示 soft 路径提示（? 与不再提示对应）· ' + SOFT_SHIFT_COPY_PLAIN;
/** 工作台设置：恢复判断提示条（也可从指引 Shift 恢复）。 */
export const SOFT_RESTORE_SOFTNOTE_SETTINGS_TITLE = '布局工具条·重新显示 soft 路径提示条 · Shift+点击也可从指引恢复';
export const SOFT_TIP_PATH_EXITS = '也可 soft 回路径/' + SOFT_NEWS_CTA_LABEL + '/' + SOFT_CALENDAR_CTA_LABEL + '（' + SOFT_SCROLL_HIGHLIGHT + '）';
export const SOFT_TIP_PATH_EXITS_ESC = SOFT_TIP_PATH_EXITS + '。Esc可收 soft（面板/说明优先）。';
/** 收件箱已在舆情：省略「看舆情」，强调图·催化。 */
export const SOFT_TIP_PATH_EXITS_INBOX = '也可 soft 回路径/' + SOFT_CALENDAR_CTA_LABEL + '（图·催化·再点会播报）。';
/** 趋势台：图·催化短标 + SoftDesk「开日历」大事台分流。 */
export const SOFT_TIP_PATH_EXITS_TRENDS = '也可 soft 回路径/' + SOFT_NEWS_CTA_LABEL + '/' + SOFT_CALENDAR_CTA_LABEL + '（图·催化·再点会播报）；或 soft「' + SOFT_DESK_OPEN_CALENDAR_LABEL + '」进大事日历台。';
/** 大事日历台：图页催化用「去日历」，勿与 SoftDesk 开日历混淆。 */
export const SOFT_TIP_PATH_EXITS_CALENDAR_DESK = '也可 soft 回路径/' + SOFT_NEWS_CTA_LABEL + '；图页催化请用「' + SOFT_CALENDAR_CTA_LABEL + '」（' + SOFT_SCROLL_HIGHLIGHT + '）。';
export const SOFT_TIP_PATH_EXITS_HEAT_ESC = '也可 soft「' + SOFT_DESK_HEATMAP_LABEL + '」找板块标的（无独立热键），或 soft 回路径/' + SOFT_NEWS_CTA_LABEL + '/' + SOFT_CALENDAR_CTA_LABEL + '（' + SOFT_SCROLL_HIGHLIGHT + '）。Esc可收 soft（面板/说明优先）。';
export const SOFT_TIP_PATH_EXITS_HEAT_ESC_SHORT = '也可 soft「' + SOFT_DESK_HEATMAP_LABEL + '」找板块（无独立热键），或 soft 回路径/' + SOFT_NEWS_CTA_LABEL + '/' + SOFT_CALENDAR_CTA_LABEL + '（' + SOFT_SCROLL_HIGHLIGHT + '）。Esc可收 soft（面板/说明优先）。';
export const SOFT_TIP_HOME = '你当前在「自选首页」。点卡片进判断；收束请回「个股判断」（Shift+q）。Alt+点开图（跟上次页签）· Alt+Shift 强制价量；u 复制标题；也可 soft 回路径/' + SOFT_NEWS_CTA_LABEL + '/' + SOFT_CALENDAR_CTA_LABEL + '（' + SOFT_SCROLL_HIGHLIGHT + '）。Esc可收 soft（面板/说明优先）。';

export const SOFT_ALREADY_PRICE_LABEL = '已在价量';
export const SOFT_ALREADY_NEWS_LABEL = '已在舆情';
export const SOFT_ALREADY_CALENDAR_LABEL = '已在催化';
export const SOFT_ALREADY_FLOW_LABEL = '已在资金';
export const SOFT_ALREADY_MULTI_LABEL = '已在多周期';
export const SOFT_ALREADY_DEEP_LABEL = '已在深度';
export const SOFT_ALREADY_STRATEGY_LABEL = '已在策略';
export const SOFT_ALREADY_TV_LABEL = '已在TV';
export const SOFT_ALREADY_FIN_LABEL = '已在财务';
export const SOFT_ALREADY_TITLE_SUFFIX = '·' + SOFT_SCROLL_HIGHLIGHT + '（Shift强制价量；Alt点复制标签）';
export const SOFT_ALREADY_PRICE_TITLE = SOFT_ALREADY_PRICE_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_NEWS_TITLE = SOFT_ALREADY_NEWS_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_CALENDAR_TITLE = '已在催化日历' + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_FLOW_TITLE = SOFT_ALREADY_FLOW_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_MULTI_TITLE = SOFT_ALREADY_MULTI_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_DEEP_TITLE = SOFT_ALREADY_DEEP_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_STRATEGY_TITLE = SOFT_ALREADY_STRATEGY_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_TV_TITLE = SOFT_ALREADY_TV_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_FIN_TITLE = SOFT_ALREADY_FIN_LABEL + SOFT_ALREADY_TITLE_SUFFIX;
export const SOFT_ALREADY_DEFAULT_TITLE = '已在路径' + SOFT_ALREADY_TITLE_SUFFIX;


/** SoftChart 价量短标 ≡ SoftDesk 开K线（同文案；热键仍走 SoftChartPathBtn）。 */
export const SOFT_CHART_PRICE_LABEL = SOFT_DESK_CHART_LABEL;
export const SOFT_CHART_NEWS_LABEL = '回舆情';
export const SOFT_CHART_CALENDAR_LABEL = '回催化';
export const SOFT_CHART_FLOW_LABEL = '回资金';
export const SOFT_CHART_MULTI_LABEL = '回多周期';
export const SOFT_CHART_DEEP_LABEL = '回深度';
export const SOFT_CHART_STRATEGY_LABEL = '回策略';
export const SOFT_CHART_TV_LABEL = '回TV';
export const SOFT_CHART_FIN_LABEL = '回财务';
export const SOFT_CHART_DEFAULT_LABEL = '回路径';
export const SOFT_CHART_FLOW_RETURN_TITLE = '回到资金流向（' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_MULTI_RETURN_TITLE = '回到多周期（' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_DEEP_RETURN_TITLE = '回到深度解析（' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_STRATEGY_RETURN_TITLE = '回到策略回放（' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_TV_RETURN_TITLE = '回到TV对照（' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_FIN_RETURN_TITLE = '回到财务参考（' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_PRICE_RETURN_TITLE = '打开完整K线核对路径（Alt+2；' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_DEFAULT_RETURN_TITLE = '回到上次图页签（' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_NEWS_RETURN_TITLE = '回到当日舆情（热键 n；' + SOFT_CHART_RETURN_MID + '）';
export const SOFT_CHART_CALENDAR_RETURN_TITLE = '回到个股图·催化日历（热键 e；≠大事日历台 Alt+4；' + SOFT_CHART_RETURN_MID + '）';

export function SoftCalendarBtn({
  onClick,
  copyText = SOFT_CALENDAR_CTA_LABEL,
}: {
  onClick: () => void;
  copyText?: string;
}) {
  return (
    <>
      {' '}
      <button
        type="button"
        className="ghost"
        title={PATH_CHART_CALENDAR_TITLE}
        aria-keyshortcuts="e"
        onClick={async (e) => {
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(copyText);
            } catch {}
            return;
          }
          onClick();
        }}
      >
        {SOFT_CALENDAR_CTA_LABEL}
      </button>
    </>
  );
}

export function SoftSearchBtn() {
  return (
    <>
      {' '}
      <button
        type="button"
        className="ghost"
        title={SOFT_DESK_SEARCH_TITLE}
        aria-keyshortcuts="/"
        onClick={async (e) => {
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(SOFT_DESK_SEARCH_LABEL);
            } catch {}
            return;
          }
          document.querySelector<HTMLInputElement>('#main-field-1')?.focus();
        }}
      >
        {SOFT_DESK_SEARCH_LABEL}
      </button>
    </>
  );
}

export function SoftDismissBtn({onClick}: {onClick: () => void}) {
  return (
    <>
      {' '}
      <button
        type="button"
        className="ghost"
        title={SOFT_DISMISS_BTN_TITLE}
        aria-keyshortcuts="Escape"
        onClick={async (e) => {
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(SOFT_DISMISS_BTN_COPY);
            } catch {}
            return;
          }
          onClick();
        }}
      >
        不再提示
      </button>
    </>
  );
}

/** Soft chart/path CTA: Alt copies label; Shift forces price via onChart(true). */
export function SoftChartPathBtn({
  chartTab,
  label,
  title,
  onChart,
  mode = 'maybe-path',
  gatedOn = true,
  pressed,
  keyshortcuts,
  leadingSpace = true,
}: {
  chartTab: string | null | undefined;
  label: string;
  title: string;
  onChart: (forcePrice: boolean) => void;
  mode?: 'always-path' | 'maybe-path' | 'gated';
  gatedOn?: boolean;
  pressed?: boolean;
  keyshortcuts?: string;
  leadingSpace?: boolean;
}) {
  const keys =
    keyshortcuts || (chartTab === 'news' ? 'n' : chartTab === 'calendar' ? 'e' : 'Alt+2');
  return (
    <>
      {leadingSpace ? ' ' : null}
      <button
        type="button"
        className={softOnClass(chartTab, mode, gatedOn)}
        title={title}
        aria-keyshortcuts={keys}
        aria-pressed={pressed || undefined}
        onClick={async (e) => {
          if (e.altKey) {
            e.preventDefault();
            try {
              await navigator.clipboard.writeText(label);
            } catch {}
            return;
          }
          onChart(!!e.shiftKey);
        }}
      >
        {label}
      </button>
    </>
  );
}

/** Shared soft secondary exits after 回判断 (chart / news / calendar / search / dismiss). */
export default function SoftPathExits({
  chartTab,
  showPrev,
  prevDeskTab,
  prevDeskLabel,
  onJudgment,
  onPrevDesk,
  onChart,
  onNews,
  onCalendar,
  onDismiss,
  chartLabel,
  chartTitle,
  chartClassMode = 'maybe-path',
  chartGatedOn = true,
  chartPressed,
  chartKeyshortcuts,
  beforeNews,
  showNews = true,
  showCalendar = true,
  showSearch = false,
  newsCopyText,
  calendarCopyText,
}: {
  chartTab: string | null | undefined;
  showPrev?: boolean;
  prevDeskTab?: string;
  prevDeskLabel?: string;
  onJudgment: (e: MouseEvent) => void;
  onPrevDesk?: () => void;
  onChart: (forcePrice: boolean) => void;
  onNews: () => void;
  onCalendar: () => void;
  onDismiss: () => void;
  chartLabel: string;
  chartTitle: string;
  chartClassMode?: 'always-path' | 'maybe-path' | 'gated';
  chartGatedOn?: boolean;
  chartPressed?: boolean;
  chartKeyshortcuts?: string;
  /** Optional desk-specific CTA(s) inserted before 看舆情. */
  beforeNews?: ReactNode;
  showNews?: boolean;
  showCalendar?: boolean;
  showSearch?: boolean;
  newsCopyText?: string;
  calendarCopyText?: string;
}) {
  return (
    <>
      <SoftJudgmentBtn onClick={onJudgment} />
      {showPrev && prevDeskTab && onPrevDesk ? (
        <SoftPrevDeskBtn label={prevDeskLabel || SOFT_PREV_DESK_DEFAULT_LABEL} prevDeskTab={prevDeskTab} onClick={onPrevDesk} />
      ) : null}
      <SoftChartPathBtn
        chartTab={chartTab}
        label={chartLabel}
        title={chartTitle}
        onChart={onChart}
        mode={chartClassMode}
        gatedOn={chartGatedOn}
        pressed={chartPressed}
        keyshortcuts={chartKeyshortcuts}
      />
      {beforeNews}
      {showNews && chartTab !== 'news' ? <SoftNewsBtn onClick={onNews} copyText={newsCopyText} /> : null}
      {showCalendar && chartTab !== 'calendar' ? (
        <SoftCalendarBtn onClick={onCalendar} copyText={calendarCopyText} />
      ) : null}
      {showSearch ? <SoftSearchBtn /> : null}
      <SoftDismissBtn onClick={onDismiss} />
    </>
  );
}
export const SOFT_SHIFT_COPY_RELATED_STATS = ' · Shift+点击复制相关统计';
export const SOFT_SHIFT_COPY_NEWLINE = 'Shift+点击复制\n';
export const SOFT_SHIFT_COPY_ALPHA_Y = '点击循环α对照 · b/Shift+b · Shift+点击复制 · y 复制α';
