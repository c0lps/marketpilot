"""Isolated Futu OpenD market-snapshot worker (read-only quotes for one batch).

One OpenQuoteContext + one get_market_snapshot call for the whole batch, so the
API process never spawns one SDK per symbol. No accounts, trades, unlock or
subscription calls. Only the four US equity/ETF snapshot columns are returned;
pre/after fields are kept as raw session anchors and are never used as current.

Asset type is classified from the official `get_stock_basicinfo` `stock_type`
column (read-only, same connection, no subscription). `equity_valid` is not an
ETF discriminator, so it is never used for classification. If a whole-batch
snapshot is rejected (e.g. an unsupported alias such as `BRK-B`), the worker
isolates per-symbol on the same connection so one bad code never poisons the
valid symbols in the batch."""
import argparse, contextlib, json, logging, math, os, socket


def clean(value):
    if isinstance(value, dict): return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list): return [clean(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value): return None
    return value


def error_kind(message):
    text = str(message).lower()
    if any(t in text for t in ('permission', '权限', 'entitlement', '购买', '行情卡')): return 'permission_denied'
    if any(t in text for t in ('login', '登录', '登陆')): return 'login_required'
    return 'provider_error'


def snapshot_rows(context, codes, RET_OK):
    """Batch snapshot. On whole-batch rejection, isolate per-symbol on the same
    connection so one unsupported alias never poisons the valid symbols.

    Returns ``(rows, reason)`` where ``reason`` is non-None only when the batch
    is wholly unusable; otherwise ``rows`` holds every successfully snapshotted
    symbol (a subset when the batch was rejected but some codes are valid)."""
    ret, data = context.get_market_snapshot(codes)
    if ret == RET_OK:
        return clean(json.loads(data.to_json(orient='records'))), None
    reason = error_kind(data)
    rows = []
    for code in codes:
        try:
            r2, d2 = context.get_market_snapshot([code])
            if r2 == RET_OK:
                rows.extend(clean(json.loads(d2.to_json(orient='records'))))
        except Exception:
            continue
    if rows:
        return rows, None
    return [], reason


def stock_types_map(context, codes, RET_OK, Market):
    """Official security-type evidence per code (read-only, no subscription)."""
    try:
        ret, basic = context.get_stock_basicinfo(Market.US, code_list=codes)
        if ret == RET_OK:
            out = {}
            for r in clean(json.loads(basic.to_json(orient='records'))):
                code = str(r.get('code', '')).upper()
                st = str(r.get('stock_type', '')).upper()
                out[code] = st
            return out
    except Exception:
        pass
    return {}


def run(symbols, port):
    symbols = [str(s).upper().strip() for s in symbols]
    symbols = [s for s in symbols if s and s.replace('.', '').replace('-', '').isalnum()]
    if not symbols:
        return {'status': 'unavailable', 'reason_code': 'invalid_symbol', 'rows': []}
    codes = ['US.' + s for s in symbols]
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=1):
            pass
    except OSError:
        return {'status': 'unavailable', 'reason_code': 'opend_not_running', 'rows': []}
    with open(os.devnull, 'w') as quiet, contextlib.redirect_stdout(quiet):
        from futu import OpenQuoteContext, RET_OK, Market
        logging.getLogger('FTFileLog').disabled = True
        logging.getLogger('FTConsoleLog').disabled = True
        context = OpenQuoteContext(host='127.0.0.1', port=port)
        context.set_sync_query_connect_timeout(5)
        try:
            rows, reason = snapshot_rows(context, codes, RET_OK)
            if reason is not None:
                return {'status': 'unavailable', 'reason_code': reason, 'rows': []}
            stock_types = stock_types_map(context, codes, RET_OK, Market)
            for r in rows:
                r['stock_type'] = stock_types.get(str(r.get('code', '')).upper())
            return {'status': 'ok', 'rows': rows}
        finally:
            context.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('symbols', nargs='+')
    parser.add_argument('--port', type=int, default=11111)
    args = parser.parse_args()
    try:
        payload = run(args.symbols, args.port)
    except Exception:
        payload = {'status': 'unavailable', 'reason_code': 'sdk_error', 'rows': []}
    print(json.dumps(payload, ensure_ascii=False, allow_nan=False))
