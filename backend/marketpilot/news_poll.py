"""纯响应辅助：新闻轮询只传事件数组的变化。

full 视图约 340 KB，其中 120 条 events 占 97%，其余是每次读取都会变化的
metadata（source health/重试倒计时、served_at）。这里把「整份实际投影事件」
哈希成 events_revision，客户端带回来的修订相符时只序列化 metadata、省略
events 键；metadata 本身每次按本次真实结果返回。

事件数组在一次请求内只编码一次：同一段 JSON 文本既用于完整响应，也用于
events_revision 的哈希输入；哈希输入按 version/ticker/events 的固定顺序做
字符串拼接（事件对象内的键同样排序），与旧实现
`dumps({'version':...,'ticker':...,'events':...}, sort_keys=True)` 的字节完全
一致，因此修订值不变。完整响应里的 events 片段因此是键排序后的 JSON，语义
与 FastAPI 默认编码等价，只是对象键顺序不同（列表顺序保持原样）。

本模块不读存储、模型、时钟或网络，不修改输入，不持有全局状态。它只做
JSON 编码和 SHA256；编码语义与 FastAPI 的 JSONResponse（jsonable_encoder +
ensure_ascii=False、allow_nan=False、紧凑分隔符）保持一致，不新增依赖。
协议与验证方式见 docs/NEWS_POLL_20261027.md。
"""
import hashlib
import json
import re
from typing import Any

from fastapi.encoders import jsonable_encoder
from starlette.responses import Response

PROTOCOL_VERSION = 'news-poll:v1'
REVISION_HEADER = 'X-MarketPilot-News-Revision'
_REVISION = re.compile(r'[0-9a-f]{64}')
_JSON_SEPARATORS = (',', ':')


def valid_revision(value: Any) -> str | None:
    """只有完整的 64 位小写 hex 是有意义的修订；其它值（含缺失）视为无缓存。

    使用 fullmatch：`$` 允许字符串末尾多一个换行，会让
    `'a'*64 + '\\n'` 被误当成有效修订。
    """
    if isinstance(value, str) and _REVISION.fullmatch(value):
        return value
    return None


def _dumps(value: Any, *, sort_keys: bool = False) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=_JSON_SEPARATORS,
        default=jsonable_encoder,
        sort_keys=sort_keys,
    )


def _encode_events(events: list) -> str:
    """事件数组的唯一一次 JSON 编码；响应与修订哈希共用这段文本。"""
    return _dumps(events, sort_keys=True)


def _revision_from_events_json(ticker: str, events_json: str) -> str:
    """用已编码的事件片段计算修订，避免再次序列化事件数组。

    拼接结果与 `_dumps({'version': PROTOCOL_VERSION, 'ticker': ticker,
    'events': events}, sort_keys=True)` 逐字节相同（键顺序 events < ticker
    < version，事件对象内部同样排序），因此已有修订继续有效。
    """
    payload = (
        '{"events":' + events_json
        + ',"ticker":' + _dumps(ticker)
        + ',"version":' + _dumps(PROTOCOL_VERSION)
        + '}'
    ).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def events_revision(ticker: str, events: list) -> str:
    """绑定协议版本、ticker 与整个实际投影事件数组。

    events 的顺序、所有来源/时点/标签/收藏/备注都参与哈希；不使用
    event_id 或 content_hash 的单值摘要，也不跨股票共用修订。
    """
    if not isinstance(events, list):
        raise TypeError('events 必须是事件列表')
    return _revision_from_events_json(ticker, _encode_events(events))


def poll_response(result: dict, request_revision: Any) -> Response:
    """组装 poll 视图的 JSON 响应（200，metadata-only 时省略 events）。

    result 必须是 `NewsIntelligence.view(symbol)` 的完整结果（含 ticker 与
    events 列表）。events 只编码一次，同一片段同时用于 events_revision 和
    full 响应；metadata 另行编码后拼接，避免 FastAPI 对大数组重复
    jsonable_encoder。返回值不修改 result。
    """
    if not isinstance(result, dict):
        raise TypeError('poll 需要完整的新闻视图对象')
    ticker = result.get('ticker')
    if not isinstance(ticker, str) or not ticker:
        raise TypeError('poll 新闻视图缺少 ticker')
    events = result.get('events')
    if not isinstance(events, list):
        raise TypeError('poll 新闻视图缺少 events 列表')

    encoded_events = _encode_events(events)
    revision = _revision_from_events_json(ticker, encoded_events)
    unchanged = valid_revision(request_revision) == revision
    meta = {key: value for key, value in result.items() if key != 'events'}
    meta['_news_poll'] = {
        'version': PROTOCOL_VERSION,
        'events_revision': revision,
        'events_unchanged': unchanged,
        'events_count': len(events),
    }
    encoded_meta = _dumps(meta)
    if unchanged:
        body = encoded_meta
    else:
        # 事件数组放在最前，metadata 片段的 `{` 被替换掉；列表顺序保持原样。
        body = '{"events":' + encoded_events + ',' + encoded_meta[1:]
    return Response(
        content=body.encode('utf-8'),
        media_type='application/json',
        headers={'Cache-Control': 'no-store'},
    )
