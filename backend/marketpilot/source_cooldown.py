"""Pure helper: remaining source cooldown from stored health metadata.

只做一次可复现的算术：读取采集器已保存的 `last_attempt`（带时区的 ISO 字符串）
与 `backoff_seconds`（秒数），算出距离本次退避结束还剩多少秒。函数不读时钟以外
的外部状态、不发网络、不写 health、不改任何策略，也不使用 `retry_after_seconds`
重新启动退避；剩余时间始终夹在 [0, backoff_seconds] 内，因此异常的未来时间戳
不会把一次退避的显示时长扩大到完整 backoff 之外。
"""
import math, time
from datetime import datetime

COOLDOWN_ERRORS = ('access_denied', 'rate_limited', 'source_backoff')


def _cooldown_delay(value):
    """有限且为正的 int/float 秒数；bool、NaN、inf、0、负数一律视为无效。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        if not math.isfinite(value) or value <= 0:
            return None
        return float(value)
    except (OverflowError, ValueError):
        return None


def _attempt_epoch(value):
    """带时区的 ISO 时间字符串转 UTC epoch；无时区、非字符串或解析失败返回 None。"""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    try:
        return parsed.timestamp()
    except (OverflowError, OSError, ValueError):
        return None


def source_retry_remaining(health, *, at=None):
    """返回来源退避剩余秒数，无法判定时返回 0.0。

    `health` 需为 dict，且 `status == 'unavailable'`、`error` 属于
    access_denied / rate_limited / source_backoff，`backoff_seconds` 是有限正数，
    `last_attempt` 是带时区的 ISO 字符串。`at` 默认 time.time()，显式传入时
    必须是有限 int/float（拒绝 bool）。剩余为
    max(0, min(backoff, last_attempt + backoff - at))。
    """
    delay = None
    attempt = None
    if isinstance(health, dict):
        if health.get('status') != 'unavailable':
            return 0.0
        if health.get('error') not in COOLDOWN_ERRORS:
            return 0.0
        delay = _cooldown_delay(health.get('backoff_seconds'))
        attempt = _attempt_epoch(health.get('last_attempt'))
    if delay is None or attempt is None:
        return 0.0
    if at is None:
        at = time.time()
    elif isinstance(at, bool) or not isinstance(at, (int, float)):
        return 0.0
    else:
        try:
            if not math.isfinite(at):
                return 0.0
        except (OverflowError, ValueError):
            return 0.0
    remaining = attempt + delay - at
    return float(max(0.0, min(delay, remaining)))
