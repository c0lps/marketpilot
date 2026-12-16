"""Bar availability is the end of its interval, not its opening timestamp."""
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from functools import lru_cache
from .market_sessions import calendar

@lru_cache(maxsize=8192)
def bar_end(stamp,interval):
 if interval in ('1m','5m','15m','1h'):
  return int(stamp)+{'1m':60,'5m':300,'15m':900,'1h':3600}[interval], 'interval_end'
 day=datetime.fromtimestamp(stamp,timezone.utc).astimezone(ZoneInfo('America/New_York')).date()
 try:
  cal=calendar()
  if interval=='1d' and cal.is_session(day.isoformat()):return int(cal.session_close(day.isoformat()).timestamp()),'NYSE_session_close'
  if interval=='1wk':
   sessions=cal.sessions_in_range(day.isoformat(),(day+timedelta(days=6)).isoformat())
   if len(sessions):return int(cal.session_close(sessions[-1]).timestamp()),'NYSE_week_last_session_close'
 except (ValueError,IndexError):pass
 return int(stamp)+(7*86400 if interval=='1wk' else 86400),'conservative_interval_end_estimate'
