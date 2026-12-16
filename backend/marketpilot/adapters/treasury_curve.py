"""美国财政部官方日度平价收益率曲线（非盘中）。

只读官方日度序列：通常读取当年，必要时最多两个年度的官方 Atom XML feed，流式有界读取
（最多 2 MiB），不接受用户 URL，不建立独立 HTTP 客户端，不写快照、任务或回测。
本数据是财政部每日公布的平价收益率曲线（par yield curve），不是 Yahoo /
TradingView 的 ^TNX / ^IRX 盘中报价，也不是政策利率或利率决议。

时间口径：条目里的 NEW_DATE 只有日期（官方 feed 固定在午夜），因此
``published_at`` 恒为 null，不把午夜或 Atom ``updated`` 当作精确发布/成交时刻。
"""
import asyncio
import math
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET

import httpx

from ..models import envelope
from .http import SourceError

MAX_BODY = 2 * 1024 * 1024
FETCH_BUDGET = 9.0       # 整个读取（含 semaphore 排队、所有请求与解析）
HTTP_TIMEOUT = 4.0       # 单个 HTTP 请求
STALE_DAYS = 7
HOST = 'home.treasury.gov'
URL_TEMPLATE = ('https://home.treasury.gov/resource-center/data-chart-center/'
                'interest-rates/pages/xml?data=daily_treasury_yield_curve'
                '&field_tdr_date_value={year}')
SOURCE = 'U.S. Treasury official daily par yield curve'
DATASET = 'treasury_par_yield_curve'
OBSERVATION_BASIS = 'daily_treasury_par_yield_curve'
CACHE_KEY = 'treasury-par-curve-v1'
CACHE_TTL = 1800
SERVICE_BUDGET = 12.0
NY = ZoneInfo('America/New_York')

ATOM = 'http://www.w3.org/2005/Atom'
METADATA = 'http://schemas.microsoft.com/ado/2007/08/dataservices/metadata'
DATASERVICES = 'http://schemas.microsoft.com/ado/2007/08/dataservices'
NS = {'a': ATOM, 'm': METADATA, 'd': DATASERVICES}
_FEED_TAG = '{%s}feed' % ATOM

# 14 个期限的唯一契约：id / months / label / 官方字段名。BC_30YEARDISPLAY 与 Id
# 是同一数据的冗余展示列，必须忽略，不能变成第 15 个 30 年期限。
TENORS = (
    ('1m', 1, '1个月', 'BC_1MONTH'),
    ('1.5m', 1.5, '1.5个月', 'BC_1_5MONTH'),
    ('2m', 2, '2个月', 'BC_2MONTH'),
    ('3m', 3, '3个月', 'BC_3MONTH'),
    ('4m', 4, '4个月', 'BC_4MONTH'),
    ('6m', 6, '6个月', 'BC_6MONTH'),
    ('1y', 12, '1年', 'BC_1YEAR'),
    ('2y', 24, '2年', 'BC_2YEAR'),
    ('3y', 36, '3年', 'BC_3YEAR'),
    ('5y', 60, '5年', 'BC_5YEAR'),
    ('7y', 84, '7年', 'BC_7YEAR'),
    ('10y', 120, '10年', 'BC_10YEAR'),
    ('20y', 240, '20年', 'BC_20YEAR'),
    ('30y', 360, '30年', 'BC_30YEAR'),
)
TENOR_IDS = tuple(tenor[0] for tenor in TENORS)
_FIELDS = {tenor[3]: tenor[0] for tenor in TENORS}
_NULL_ATTR = '{%s}null' % METADATA

LIMITATIONS = [
    '官方每日平价收益率曲线（par yield curve），不是盘中实时报价，也不是 ^TNX / ^IRX 报价替代。',
    '不是政策利率、利率决议或可直接用于 DCF 的点时输入；只描述当日公布的平价收益率。',
    '来源只提供观测日（NEW_DATE 为午夜日期），精确发布时间未知，不用午夜或抓取时间推导。',
    '缺值保持空值，不补 0、不插值；点差与变化仅在同一观测日内对齐计算。',
    '缓存陈旧时以 status=stale 并保留原观测日与抓取时间，不伪装成新数据。',
]

_MESSAGES = {
    'timeout': '官方国债曲线读取超时（含排队时间），稍后重试。',
    'source_backoff': '官方国债曲线来源正在限流退避中，稍后重试。',
    'rate_limited': '官方国债曲线来源限流，已按 Retry-After 退避。',
    'access_denied': '官方国债曲线来源拒绝访问。',
    'symbol_missing': '官方国债曲线来源未找到该年度数据。',
    'upstream_failure': '官方国债曲线来源返回服务端错误。',
    'connection_failed': '官方国债曲线来源连接失败。',
    'oversized': '官方国债曲线响应超过 2 MiB 上限，已停止读取。',
    'empty': '官方国债曲线没有可用的观测日。',
    'empty_response': '官方国债曲线响应为空。',
    'encoding': '官方国债曲线响应编码不是 UTF-8。',
    'bad_root': '官方国债曲线响应根元素不是 Atom feed。',
    'bad_xml': '官方国债曲线响应不是合法 XML。',
    'structure': '官方国债曲线条目缺少 entry/content/m:properties。',
    'duplicate_field': '官方国债曲线条目包含重复字段。',
    'date_invalid': '官方国债曲线观测日无效。',
    'date_year': '官方国债曲线观测日不属于所请求年度。',
    'date_future': '官方国债曲线观测日晚于纽约今天。',
    'date_conflict': '官方国债曲线同一观测日存在冲突值。',
    'value_invalid': '官方国债曲线包含无法解析的数值。',
    'forbidden_markup': '官方国债曲线响应包含 DOCTYPE/ENTITY，已拒绝。',
    'latest_empty': '官方国债曲线最新观测日没有可用值。',
}


class CurveParseError(ValueError):
    """官方 feed 内容无效；不构造可用数据。"""

    def __init__(self, code, message=None):
        self.code = code
        self.message = message or _MESSAGES.get(code, '官方国债曲线数据无效。')
        super().__init__(self.message)


def _tenor_contract():
    return [{'id': tenor_id, 'months': months, 'label': label, 'field': field}
            for tenor_id, months, label, field in TENORS]


def skeleton():
    """Unavailable/fallback 骨架：保留数据集与观测口径，其余字段为 unknown。"""
    return {
        'dataset': DATASET,
        'observation_basis': OBSERVATION_BASIS,
        'unit': 'percent',
        'spread_unit': 'basis_points',
        'as_of': None,
        'previous_as_of': None,
        'tenors': _tenor_contract(),
        'latest': None,
        'previous': None,
        'changes_bp': {},
        'spreads_bp': {'10y_2y': None, '10y_3m': None},
        'previous_spreads_bp': {'10y_2y': None, '10y_3m': None},
        'spread_changes_bp': {'10y_2y': None, '10y_3m': None},
        'history': [],
        'years_requested': [],
        'published_at': None,
        'observation_age_days': None,
        'source_urls': [],
        'quality': {'missing_cells': 0, 'issues': []},
        'limitations': list(LIMITATIONS),
    }


def _cell_text(element):
    if element.get(_NULL_ATTR) is not None and str(element.get(_NULL_ATTR)).strip().lower() == 'true':
        return None
    value = element.text
    if value is None:
        return None
    value = value.strip()
    if not value or value.upper() == 'N/A':
        return None
    try:
        number = float(value)
    except ValueError:
        raise CurveParseError('value_invalid') from None
    if not math.isfinite(number):
        return None
    return round(number, 6)


def _row_date(element):
    if str(element.get(_NULL_ATTR, '')).strip().lower() == 'true':
        raise CurveParseError('date_invalid')
    raw = element.text
    if raw is None or not raw.strip():
        raise CurveParseError('date_invalid')
    try:
        stamp = datetime.fromisoformat(raw.strip())
    except ValueError:
        raise CurveParseError('date_invalid') from None
    return stamp.date()


def parse_year_xml(body, year, today):
    """解析官方年度 feed；纯函数，只接受 bytes，最多 2 MiB。

    返回按观测日升序排列、已去重的行：``[{'as_of': 'YYYY-MM-DD', 'values': {...}}]``。
    合法但为空的 feed 返回 ``[]``；坏 XML / 错误根 / 越界日期 / 同日冲突会抛
    :class:`CurveParseError`，绝不会把无效文档当成空 feed。
    """
    if not isinstance(body, (bytes, bytearray)):
        raise CurveParseError('encoding')
    if len(body) > MAX_BODY:
        raise CurveParseError('oversized')
    if not body:
        raise CurveParseError('empty_response')
    head = bytes(body[:MAX_BODY]).upper()
    if b'<!DOCTYPE' in head or b'<!ENTITY' in head:
        raise CurveParseError('forbidden_markup')
    try:
        text = bytes(body).decode('utf-8-sig')
    except UnicodeDecodeError:
        raise CurveParseError('encoding') from None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise CurveParseError('bad_xml') from None
    if root.tag != _FEED_TAG:
        raise CurveParseError('bad_root')

    rows = {}
    for entry in root.findall('a:entry', NS):
        properties = entry.find('a:content/m:properties', NS)
        if properties is None:
            raise CurveParseError('structure')
        date_elements = properties.findall('d:NEW_DATE', NS)
        if len(date_elements) != 1:
            raise CurveParseError('duplicate_field' if date_elements else 'date_invalid')
        published = _row_date(date_elements[0])
        if published.year != year:
            raise CurveParseError('date_year')
        if published > today:
            raise CurveParseError('date_future')
        values = {}
        for field, tenor_id in _FIELDS.items():
            cells = properties.findall('d:' + field, NS)
            if len(cells) > 1:
                raise CurveParseError('duplicate_field')
            values[tenor_id] = _cell_text(cells[0]) if cells else None
        key = published.isoformat()
        if key in rows:
            if rows[key]['values'] != values:
                raise CurveParseError('date_conflict')
            continue  # 完全相同的重复条目可去重
        rows[key] = {'as_of': key, 'values': values}
    return [rows[key] for key in sorted(rows)]


def _retry_after(raw):
    try:
        wait = int(str(raw).strip())
    except (TypeError, ValueError):
        wait = 60
    return max(1, min(300, wait))


def _bp(current, previous):
    if current is None or previous is None:
        return None
    result = (current - previous) * 100
    if not math.isfinite(result):
        raise CurveParseError('value_invalid')
    return round(result, 6)


def _spread(values, short):
    if not values:
        return None
    long_rate = values.get('10y')
    short_rate = values.get(short)
    if long_rate is None or short_rate is None:
        return None
    return _bp(long_rate, short_rate)


class TreasuryCurveAdapter:
    """官方日度平价收益率曲线（只读、按需、有界）。

    使用注入的共享 ``Http``（复用其 semaphore/cooldowns/client）；不新建客户端，
    不启动后台任务，不关闭共享 client。
    """

    def __init__(self, http, today_factory=None):
        self.http = http
        self.today_factory = today_factory or (lambda: datetime.now(NY).date())

    # --------------------------------------------------------------- public
    async def fetch(self):
        """在 9s 总预算内读取；超时/来源错误转 unavailable，取消原样传播。"""
        try:
            return await asyncio.wait_for(self._read(), FETCH_BUDGET)
        except asyncio.TimeoutError:
            return self._unavailable('timeout')
        except SourceError as exc:
            return self._unavailable(getattr(exc, 'code', None) or 'upstream_failure')
        except CurveParseError as exc:
            return self._unavailable(exc.code, exc.message)

    # ------------------------------------------------------------ internals
    async def _read(self):
        today = self.today_factory()
        year = today.year
        issues = []
        years = [year]
        try:
            rows = await self._read_year(year, today)
        except SourceError as exc:
            # 只有在纽约 1 月、当年还没有任何有效 feed / 404 时才允许回看上一年。
            if not (today.month == 1 and exc.code == 'symbol_missing'):
                raise
            rows = []
        rows = sorted(rows, key=lambda row: row['as_of'])
        if (today.month == 1 and not rows) or len(rows) == 1:
            years.append(year - 1)
            try:
                prior = await self._read_year(year - 1, today)
                rows = sorted(rows + prior, key=lambda row: row['as_of'])
            except (SourceError, CurveParseError) as exc:
                code = getattr(exc, 'code', None) or 'upstream_failure'
                issues.append({'code': 'previous_year_unavailable',
                               'message': '上一年度官方数据不可用（' + code + '），上一观测日保持未知。'})
        return self._envelope(today, rows, years, issues)

    def _guard_cooldown(self):
        until = self.http.cooldowns.get(HOST, 0)
        if time.monotonic() < until:
            raise SourceError('source_backoff', int(math.ceil(until - time.monotonic())))

    async def _read_year(self, year, today):
        url = URL_TEMPLATE.format(year=year)
        self._guard_cooldown()
        async with self.http.semaphore:
            self._guard_cooldown()
            try:
                async with self.http.client.stream('GET', url, timeout=HTTP_TIMEOUT) as response:
                    status = response.status_code
                    if status == 429:
                        wait = _retry_after(response.headers.get('Retry-After'))
                        self.http.cooldowns[HOST] = time.monotonic() + wait
                        raise SourceError('rate_limited', wait)
                    if status == 404:
                        raise SourceError('symbol_missing')
                    if status in (401, 403):
                        raise SourceError('access_denied')
                    if status >= 400:
                        raise SourceError('upstream_failure')
                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        total += len(chunk)
                        if total > MAX_BODY:
                            # 立刻停止读取并让 stream 上下文关闭响应。
                            raise SourceError('oversized')
                        chunks.append(chunk)
                    return await asyncio.to_thread(parse_year_xml, b''.join(chunks), year, today)
            except httpx.TimeoutException:
                raise SourceError('timeout') from None
            except httpx.HTTPError:
                raise SourceError('connection_failed') from None

    def _envelope(self, today, rows, years, issues):
        if not rows:
            return self._unavailable('empty', years=years)
        latest = rows[-1]
        previous = rows[-2] if len(rows) > 1 else None
        latest_values = dict(latest['values'])
        missing = sum(1 for value in latest_values.values() if value is None)
        if missing == len(TENOR_IDS):
            return self._unavailable('latest_empty', years=years)
        age = (today - date.fromisoformat(latest['as_of'])).days

        changes = {}
        for tenor_id in TENOR_IDS:
            changes[tenor_id] = (_bp(latest_values.get(tenor_id), previous['values'].get(tenor_id))
                                 if previous is not None else None)
        spreads = {'10y_2y': _spread(latest_values, '2y'), '10y_3m': _spread(latest_values, '3m')}
        previous_spreads = ({'10y_2y': _spread(previous['values'], '2y'),
                             '10y_3m': _spread(previous['values'], '3m')} if previous else
                            {'10y_2y': None, '10y_3m': None})
        spread_changes = {key: (round(spreads[key] - previous_spreads[key], 6)
                                if spreads[key] is not None and previous_spreads[key] is not None
                                else None) for key in spreads}
        if any(value is not None and not math.isfinite(value) for value in spread_changes.values()):
            raise CurveParseError('value_invalid')
        if missing:
            issues = list(issues) + [{'code': 'missing_cells',
                                      'message': f'最新观测日有 {missing} 个期限缺值，保持空值。'}]
        if previous is None:
            issues = list(issues) + [{'code': 'previous_unavailable',
                                      'message': '没有更早的观测日可用于比较，变化与点差变化保持未知。'}]
        partial = bool(issues) or missing > 0
        status = 'stale' if age > STALE_DAYS else ('partial' if partial else 'ok')

        data = skeleton()
        data.update({
            'as_of': latest['as_of'],
            'previous_as_of': previous['as_of'] if previous else None,
            'latest': {'as_of': latest['as_of'], 'values': latest_values},
            'previous': ({'as_of': previous['as_of'], 'values': dict(previous['values'])}
                         if previous else None),
            'changes_bp': changes,
            'spreads_bp': spreads,
            'previous_spreads_bp': previous_spreads,
            'spread_changes_bp': spread_changes,
            'history': [{'as_of': row['as_of'], 'values': dict(row['values'])}
                        for row in rows[-60:]],
            'years_requested': list(dict.fromkeys(years)),
            'observation_age_days': age,
            'source_urls': [URL_TEMPLATE.format(year=year) for year in dict.fromkeys(years)],
            'quality': {'missing_cells': missing, 'issues': issues},
        })
        result = envelope(data, SOURCE, 'unknown', status)
        result['timestamp'] = None
        return result

    def _unavailable(self, code, message=None, years=None):
        reason = message or _MESSAGES.get(code, '官方国债曲线暂不可用。')
        data = skeleton()
        data['years_requested'] = list(years or [])
        data['source_urls'] = [URL_TEMPLATE.format(year=year) for year in years or []]
        data['reason'] = reason
        result = envelope(data, SOURCE, 'unknown', 'unavailable')
        result['timestamp'] = None
        result['diagnostics'] = [{'provider': SOURCE, 'code': code, 'message': reason}]
        return result
