"""Current US equity session is independent of the timestamp of the last quote."""
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from functools import lru_cache
import exchange_calendars as xcals
import pandas as pd

@lru_cache(maxsize=1)
def calendar():return xcals.get_calendar('XNYS')

def us_market_clock(at=None):
    instant=pd.Timestamp(at or datetime.now(timezone.utc))
    if instant.tzinfo is None:instant=instant.tz_localize('UTC')
    instant=instant.tz_convert('UTC');local=instant.tz_convert('America/New_York');day=local.date().isoformat();cal=calendar()
    session='closed';open_at=None;close_at=None
    if cal.is_session(day):
        open_at=cal.session_open(day);close_at=cal.session_close(day)
        if open_at<=instant<close_at:session='regular'
        elif local.hour>=4 and instant<open_at:session='pre'
        elif instant>=close_at and local.hour<20:session='post'
        next_day=cal.next_session(day) if instant>=close_at else pd.Timestamp(day)
    else:next_day=cal.date_to_session(day,direction='next')
    return {'session':session,'checked_at':instant.isoformat(),'date_et':day,
            'regular_open':open_at.isoformat() if open_at is not None else None,
            'regular_close':close_at.isoformat() if close_at is not None else None,
            'next_regular_open':cal.session_open(next_day).isoformat(),
            'basis':'NYSE calendar; extended display windows 04:00–09:30 / close–20:00 ET, not entitlement'}
