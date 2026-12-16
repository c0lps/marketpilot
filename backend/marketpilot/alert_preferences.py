from datetime import datetime
from zoneinfo import ZoneInfo
DEFAULTS={'enabled':True,'cooldown_seconds':300,'hysteresis_pct':0,'quiet_start':'','quiet_end':'','timezone':'America/New_York'}
def quiet(preferences,at):
 start=preferences.get('quiet_start');end=preferences.get('quiet_end')
 if not start or not end or start==end:return False
 local=datetime.fromisoformat(at.replace('Z','+00:00')).astimezone(ZoneInfo(preferences.get('timezone','America/New_York'))).strftime('%H:%M')
 return start<=local<end if start<end else local>=start or local<end
