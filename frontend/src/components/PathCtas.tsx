import type {MouseEvent, ReactNode} from 'react';
import {SOFT_DESK_CHART_LABEL, SOFT_DESK_SEARCH_LABEL, SOFT_DESK_SEARCH_TITLE, SOFT_DESK_TRENDS_LABEL, SOFT_JUDGMENT_TITLE, SOFT_NEWS_BTN_TITLE, SOFT_NEWS_CTA_LABEL, SOFT_CHART_OPEN_ALT_TITLE, SOFT_CALENDAR_CTA_LABEL, PATH_CHART_CALENDAR_TITLE, SOFT_DESK_INBOX_LABEL, SOFT_MACRO_NE_STOCK, SOFT_SHIFT_COPY_TAIL} from './SoftPathExits';

export type PathCtaExtra = 'trends' | 'search' | 'inbox';


/** Open overview chart tab (price/news/calendar/…). Soft bars may wrap with setTab/scroll. */
export function goPathChart(tab: string) {
  try {
    sessionStorage.setItem('mp.pendingChartTab', tab);
    sessionStorage.setItem('mp.lastChartTab', tab);
    localStorage.setItem('mp.lastChartTab', tab);
    window.dispatchEvent(new CustomEvent('mp.chart.lastTab', {detail: tab}));
    window.dispatchEvent(new CustomEvent('mp.desk.tab', {detail: 'overview'}));
    window.dispatchEvent(new CustomEvent('mp.desk.chartTab', {detail: tab}));
  } catch {}
}


/** Expand market strip and return to judgment (MTF goChart / reconnect — not PathCtas openChart). */
export function goExpandJudgment() {
  try {
    window.dispatchEvent(new CustomEvent('mp.desk.expandMarket', {detail: {}}));
    window.dispatchEvent(new CustomEvent('mp.desk.tab', {detail: 'judgment'}));
  } catch {}
}

export function goPathNews(){goPathChart('news')}
export function goPathCalendar(){goPathChart('calendar')}

/** 图·催化题注：权威定义在 SoftPathExits；此处再导出供既有 `from PathCtas` 导入。 */
export {PATH_CHART_CALENDAR_TITLE};

/** PathCtas extras「开趋势」题注（含核对隔夜；≠ SoftDesk TRENDS_TITLE 短版）。 */
export const PATH_TRENDS_TITLE = '打开全球市场趋势核对隔夜/指数/板块（热键 Alt+3；判断页亦可用 m）· ' + SOFT_MACRO_NE_STOCK + SOFT_SHIFT_COPY_TAIL;
/** PathCtas extras「开收件箱」题注（≠ SoftDesk INBOX_TITLE）。 */
export const PATH_INBOX_TITLE = '打开舆情收件箱（热键 n）' + SOFT_SHIFT_COPY_TAIL;

/** Shared secondary exits for loading / empty / source-note rows. */
export default function PathCtas({
  extras,
  hideChart,
  afterJudgment,
  extrasOnly,
  stopProp,
  onAfterJudgment,
  chartPrimary = 'openChart',
  btnClass = 'ghost',
}: {
  /** Optional desk-specific exits kept outside the core four. */
  extras?: PathCtaExtra[];
  /** Skip 开K线 when the caller already renders a chart-path button. */
  hideChart?: boolean;
  /** Optional control inserted right after 回判断 (e.g. SW priceChart). */
  afterJudgment?: ReactNode;
  /** Render only extras (search/trends/inbox)—do not inject 回判断/开K线/看舆情/去日历. */
  extrasOnly?: boolean;
  /** Call stopPropagation first (overlay / chart-empty rows). */
  stopProp?: boolean;
  /** After navigating to judgment (not Shift+copy)—e.g. close a settings panel. */
  onAfterJudgment?: () => void;
  /** Primary 开K线 click: desk openChart event, or overview tab (research desks). */
  chartPrimary?: 'openChart' | 'overview';
  /** Button class for all PathCtas exits (default ghost; e.g. qh-hint-hit / home-mover-link). */
  btnClass?: string;
} = {}) {
  const want = (x: PathCtaExtra) => !!extras?.includes(x);
  const guard = (e: MouseEvent) => {
    if (stopProp) e.stopPropagation();
  };
  const extrasNodes = (
    <>
      {want('trends') && (
        <>
          {' '}
          <button
            type="button"
            className={btnClass}
            title={PATH_TRENDS_TITLE}
            aria-keyshortcuts="Alt+3"
            onClick={async (e) => {
              guard(e);
              if (e.shiftKey) {
                try {
                  await navigator.clipboard.writeText(SOFT_DESK_TRENDS_LABEL);
                } catch {}
                return;
              }
              try {
                window.dispatchEvent(new CustomEvent('mp.desk.tab', {detail: 'trends'}));
              } catch {}
            }}
          >
            {SOFT_DESK_TRENDS_LABEL}
          </button>
        </>
      )}
      {want('search') && (
        <>
          {' '}
          <button
            type="button"
            className={btnClass}
            title={SOFT_DESK_SEARCH_TITLE}
            aria-keyshortcuts="/"
            onClick={async (e) => {
              guard(e);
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
      )}
      {want('inbox') && (
        <>
          {' '}
          <button
            type="button"
            className={btnClass}
            title={PATH_INBOX_TITLE}
            aria-keyshortcuts="n"
            onClick={async (e) => {
              guard(e);
              if (e.shiftKey) {
                try {
                  await navigator.clipboard.writeText(SOFT_DESK_INBOX_LABEL);
                } catch {}
                return;
              }
              try {
                window.dispatchEvent(new CustomEvent('mp.desk.tab', {detail: 'inbox'}));
              } catch {}
            }}
          >
            {SOFT_DESK_INBOX_LABEL}
          </button>
        </>
      )}
    </>
  );

  if (extrasOnly) {
    return extrasNodes;
  }

  return (
    <>
      {' '}
      <button
        type="button"
        className={btnClass}
        title={SOFT_JUDGMENT_TITLE}
        aria-keyshortcuts="Shift+q"
        onClick={async (e) => {
          guard(e);
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText('回判断');
            } catch {}
            return;
          }
          try {
            window.dispatchEvent(new CustomEvent('mp.desk.tab', {detail: 'judgment'}));
          } catch {}
          try {
            onAfterJudgment?.();
          } catch {}
        }}
      >
        回判断
      </button>
      {afterJudgment}
      {!hideChart && (
        <>
          {' '}
          <button
            type="button"
            className={btnClass}
            title={SOFT_CHART_OPEN_ALT_TITLE}
            aria-keyshortcuts="Alt+2"
            onClick={async (e) => {
              guard(e);
              if (e.altKey) {
                e.preventDefault();
                try {
                  window.dispatchEvent(new CustomEvent(e.shiftKey ? 'mp.desk.openPrice' : 'mp.desk.openChart'));
                } catch {}
                return;
              }
              if (e.shiftKey) {
                try {
                  await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL);
                } catch {}
                return;
              }
              try {
                if (chartPrimary === 'overview') {
                  window.dispatchEvent(new CustomEvent('mp.desk.tab', {detail: 'overview'}));
                } else {
                  window.dispatchEvent(new CustomEvent('mp.desk.openChart'));
                }
              } catch {}
            }}
          >
            {SOFT_DESK_CHART_LABEL}
          </button>
        </>
      )}
      {' '}
      <button
        type="button"
        className={btnClass}
        title={SOFT_NEWS_BTN_TITLE}
        aria-keyshortcuts="n"
        onClick={async (e) => {
          guard(e);
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL);
            } catch {}
            return;
          }
          goPathNews();
        }}
      >
        {SOFT_NEWS_CTA_LABEL}
      </button>
      {' '}
      <button
        type="button"
        className={btnClass}
        title={PATH_CHART_CALENDAR_TITLE}
        aria-keyshortcuts="e"
        onClick={async (e) => {
          guard(e);
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL);
            } catch {}
            return;
          }
          goPathCalendar();
        }}
      >
        {SOFT_CALENDAR_CTA_LABEL}
      </button>
      {extrasNodes}
    </>
  );
}
