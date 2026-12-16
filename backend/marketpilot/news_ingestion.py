"""Small shared ingestion contract; never infer an absent publication timezone."""
import math
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse


class NewsBatch(list):
    """List-compatible adapter output with per-entry schema rejection count."""
    def __init__(self):
        super().__init__()
        self.invalid_count = 0


def article_valid(item):
    if not isinstance(item, dict):
        return False
    if any(not isinstance(item.get(k), str) or not item[k].strip() for k in ('title', 'url')):
        return False
    if any(item.get(k) is not None and not isinstance(item[k], str) for k in ('excerpt', 'source')):
        return False
    try:
        url = urlparse(item['url'])
        return bool(url.scheme in ('http', 'https') and url.hostname and not url.username and not url.password)
    except ValueError:
        return False


def publication_raw(value):
    # Keep inspectable source values, never arbitrary objects or non-JSON floats.
    if isinstance(value, str):
        return value[:500]
    if type(value) is int and -10**15 <= value <= 10**15:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    return None


def publication_time(value, *, epoch=False):
    try:
        if epoch:
            if type(value) not in (int, float) or not math.isfinite(value):
                return None
            dt = datetime.fromtimestamp(value, timezone.utc)
        else:
            if not isinstance(value, str) or not value.strip():
                return None
            try:
                dt = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
            except ValueError:
                dt = parsedate_to_datetime(value.strip())
            if dt.tzinfo is None or dt.utcoffset() is None:
                return None
        dt = dt.astimezone(timezone.utc)
        if dt > datetime.now(timezone.utc) + timedelta(minutes=5):
            return None
        return dt.isoformat()
    except (ValueError, TypeError, OverflowError, OSError):
        return None
