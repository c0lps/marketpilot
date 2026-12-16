// 日历时间线：按日期分组的横向可读列表。纯展示，只回调原始事件对象。
import {buildTimeline, zoneLabel, zoneShort, type TimelineGroup, type TimelineRow} from '../lib/calendarTimeline';
import {SOFT_SHIFT_COPY_TAIL} from './SoftPathExits';
import './calendarTimeline.css';

import PathCtas from './PathCtas';
type Props = {
  events: any[];
  symbol: string;
  zone: string;
  clock: number;
  compact?: boolean;
  onOpen: (event: any) => void;
  relatedSymbols?: string[];
};

function Row({row, zone, onOpen}: {row: TimelineRow; zone: string; onOpen: (event: any) => void}) {
  const aria = [row.stateLabel, row.title, row.timeText, row.precisionNote || zoneShort(zone), '打开详情'].filter(Boolean).join('，');
  return (
    <li className="calendar-timeline-item">
      <button type="button" className="calendar-timeline-row" aria-label={aria} title={"打开详情" + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
        if (e.shiftKey) {
          const line = `${row.title}${row.timeText ? ` · ${row.timeText}` : ''}${row.stateLabel ? ` · ${row.stateLabel}` : ''}`;
          try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
          return;
        }
        onOpen(row.event);
      }}>
        <span className="calendar-timeline-when">
          <span className="calendar-timeline-clock">{row.timeText}</span>
          <span className="calendar-timeline-precision">{row.precisionNote || zoneShort(zone)}</span>
        </span>
        <span className="calendar-timeline-main">
          <span className="calendar-timeline-title">{row.title}</span>
          <span className="calendar-timeline-scope">{row.scopeLabel}</span>
        </span>
        <span className="calendar-timeline-state">
          <span className={'calendar-timeline-chip is-' + row.stateKind}>{row.stateLabel}</span>
          <span className="calendar-timeline-chip is-confirm">{row.confirmLabel}</span>
          {row.sourceLabel ? <span className="calendar-timeline-chip is-source">{row.sourceLabel}</span> : null}
        </span>
        <span className="calendar-timeline-values">
          <span className="calendar-timeline-metric">
            <small>实际</small>
            {row.actualText}
          </span>
          <span className="calendar-timeline-metric">
            <small>预期</small>
            {row.consensusText}
          </span>
          <span className="calendar-timeline-metric">
            <small>前值</small>
            {row.previousText}
          </span>
          <span className="calendar-timeline-gap">{row.unitText || '单位未提供'}</span>
        </span>
      </button>
    </li>
  );
}

function Groups({groups, zone, onOpen}: {groups: TimelineGroup[]; zone: string; onOpen: (event: any) => void}) {
  return (
    <div className="calendar-timeline-groups">
      {groups.map((group) => (
        <div className="calendar-timeline-group" key={group.key}>
          <p className="calendar-timeline-day">{group.label}</p>
          <ul className="calendar-timeline-rows">
            {group.rows.map((row) => (
              <Row key={row.key} row={row} zone={zone} onOpen={onOpen} />
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

export default function CalendarTimeline({events, symbol, zone, clock, compact = false, onOpen, relatedSymbols}: Props) {
  const timeline = buildTimeline(events, {zone, clock, symbol, relatedSymbols});
  if (!timeline.upcomingCount && !timeline.historyCount) return null;
  const limit = compact ? 5 : 40;
  const primary: TimelineGroup[] = [];
  const extra: TimelineGroup[] = [];
  let used = 0;
  for (const group of timeline.upcoming) {
    const remain = limit - used;
    if (remain <= 0) {
      extra.push(group);
      continue;
    }
    if (group.rows.length <= remain) {
      primary.push(group);
      used += group.rows.length;
      continue;
    }
    primary.push({...group, rows: group.rows.slice(0, remain)});
    extra.push({...group, rows: group.rows.slice(remain)});
    used = limit;
  }
  const extraCount = extra.reduce((total, group) => total + group.rows.length, 0);
  return (
    <div className="calendar-timeline" role="region" aria-label={'按日期分组 · 时区 ' + zoneLabel(zone)}>
      {timeline.upcomingCount ? (
        <Groups groups={primary} zone={zone} onOpen={onOpen} />
      ) : (
        <p className="calendar-timeline-empty" role="status">当前窗口没有未来日程，可展开下方已发生的日程或来源。 <PathCtas hideChart chartPrimary="overview" />{timeline.historyCount ? <button type="button" className="cal-copy-scan" title="展开已发生的日程" onClick={()=>{const el=document.querySelector('.calendar-timeline-history') as HTMLDetailsElement|null;if(el)el.open=true}}>展开已发生</button> : null}</p>
      )}
      {extraCount ? (
        <details className="calendar-timeline-more">
          <summary title="展开更多日程">还有 {extraCount} 条日程</summary>
          <Groups groups={extra} zone={zone} onOpen={onOpen} />
        </details>
      ) : null}
      {timeline.historyCount ? (
        <details className="calendar-timeline-history">
          <summary title="展开已发生日程">已发生的日程（{timeline.historyCount}）</summary>
          <p className="calendar-timeline-note">这些日程已过原定时间，不是即将发生的事件；结果是否取得以每行状态为准。</p>
          <Groups groups={timeline.history} zone={zone} onOpen={onOpen} />
        </details>
      ) : null}
    </div>
  );
}
