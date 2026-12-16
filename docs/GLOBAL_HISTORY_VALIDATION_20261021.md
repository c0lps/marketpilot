# Global history parser validation (2026-10-21)

Scope: `backend/marketpilot/adapters/global_markets.py` `parse_history` + small pure
helpers only. `PERIODS`, `GlobalMarketHistory.history`, network/cache/service paths
unchanged. Tests: `tests/test_global_history_validation.py` (new, synthetic offline
fixtures only; no live provider, store, model or server).

## Failure modes fixed

- Boolean OHLC values were accepted as prices (`True` is an `int`).
- One malformed volume (`'bad'`) raised `TypeError` and dropped the whole series.
- `timestamp: []` / non-list timestamps raised `TypeError`.
- Conflicting valid duplicate bars at one timestamp silently kept the last value.

## Contract

Structure (before any use): root `dict`; `chart` `dict`; `chart.error` falsy;
`chart.result` non-empty `list`; `result[0]` `dict`; `meta` optional, but when present
must be `dict`, and when it carries `symbol` it must equal the requested symbol;
`indicators` `dict`; `indicators.quote` non-empty `list`; `quote[0]` `dict`;
`timestamp` `list`. Violations raise `ValueError('invalid_market_history')` with no
input/raw provider text in the message.

Numeric helper: accepts only `int`/`float` that are not `bool` and are finite; huge
ints that overflow `math.isfinite` are rejected. Timestamps must additionally be
positive and convertible via timezone-aware
`datetime.fromtimestamp(ts, timezone.utc)` (so strings, bools, `NaN`/`inf`, zeros,
negatives and out-of-datetime-range values are skipped before hashing/sorting, without
coercion or wall-clock substitution).

Per row: OHLC columns are read at that row's own index. A missing/short/non-finite/
bool OHLC value, or a range-inconsistent bar
(`high < max(open, close, low)` or `low > min(open, close)`) skips only that bar.
Values are never rounded, rewritten, or synthesized; exact `0`, signed `-0.0` and
negative historical OHLC are preserved.

Volume is optional metadata: a missing volume array, short array, or `None` value
stays `None` and is not counted as invalid. A present value that is non-finite, bool,
negative, string, container or huge int becomes `None` and is counted as invalid;
valid `0` stays `0`. A supplied malformed whole volume column is also counted once
per otherwise valid OHLC row, rather than treated as expected missing data. No
synthetic volume is created.

Duplicates: sanitized rows are grouped by real timestamp. Identical sanitized
OHLCV rows at one timestamp collapse to one bar. If two distinct valid sanitized
OHLCV rows share a timestamp, that timestamp is excluded entirely (no first/last
pick) and every row there is dropped. Invalid rows are filtered before grouping, so
they can never overwrite an accepted row. Copies are sorted by timestamp; the input
payload is never mutated. If nothing unambiguous remains:
`ValueError('no_valid_market_bars')`.

## Counters (`data.history_validation`)

- `invalid_bar_rows`: rows dropped for an invalid timestamp or invalid/inconsistent
  OHLC.
- `invalid_volume_rows`: valid OHLC rows before duplicate resolution whose present
  volume value/column was malformed and replaced with `None` (expected
  `None`/missing arrays not counted).
- `conflicting_timestamps`: distinct timestamps excluded because valid sanitized
  rows disagreed.
- `duplicate_rows`: extra identical sanitized rows collapsed at a timestamp; not
  counted for conflicting timestamps.

`status` is `partial` iff `invalid_bar_rows`, `invalid_volume_rows` or
`conflicting_timestamps` is non-zero; identical duplicates alone keep `ok`.
Envelope/source/delay/adjustment/volume_note are unchanged. `timestamp` remains the
latest retained bar in UTC; `exchange_timezone` still comes from the validated
provider `meta`.

## DSH initial targeted tests

```
.venv/bin/python -m pytest tests/test_global_history_validation.py tests/test_global_markets.py -q
30 passed in 0.11s
```

Covers the four reproduced failures first, plus valid-neighbor retention, bool/
huge-int/non-finite values, bad timestamps, missing and malformed volume arrays,
exact zero/negative OHLC, valid-`0`/missing volume, conflicting and identical
duplicates, out-of-order input without mutation, malformed root/`chart.error`/
symbol mismatch, and the latest-retained source timestamp.

Not done here (out of scope): full suite, frontend build, live provider checks,
`service.py`/`app.py`/`tests/test_global_history_lifetime.py` (Codex-owned).

## Codex 独立验收与后续修正

独立检查进一步拒绝显式null/布尔/容器symbol，标记整列成交量格式错误为partial；重复记录判别使用集合，避免同一时点有大量不同记录时做二次方列表比较。输入缺省meta仍兼容旧fixture，合法数值与原时点不变。

前端新增源数据校验提示，只接受正整数计数，不把其他标的/周期的迟到回执附到当前图表。实机^IRX分时返回283条有效记录、1条被跳过记录，页面正确显示提示；日K128条、无异常计数，切回日K后提示消失。该样本不证明供应商始终完整或实时。

最终后端全量1082项通过（23条既有lxml提示），前端真实TSX交互检查与最终生产构建通过，真实1280/390px无页面横向溢出、控制台0错误。已托管重载。请求生命周期、性能对照、保护与费用见[联合验收](GLOBAL_HISTORY_LIFETIME_20261021.md)。
