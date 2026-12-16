// Isolated TradingView reference-history worker.
//
// One JSON request per stdin line, exactly one JSON response per stdout line:
//   in : {"id","symbol":"NASDAQ:AAPL","interval":"5m"}
//      | {"kind":"cancel","id":"<id of the active request>"}
//   out: {"id","status":"ok","symbol","interval","bars","symbol_info"}
//      | {"id","status":"error","symbol","interval","code"}
//
// A cancel aborts only the matching in-flight query; the query itself still
// receives its single, matching ABORTED reply and the shared client stays open.
// Unknown or stale cancel ids are ignored and never produce a frame.
//
// Anonymous websocket only: no credentials, cookies, account tokens or keys.
// Never prints raw provider errors/details, stacks or debug packets. The
// optional MARKETPILOT_TV_PROXY value is only handed to the library; it is not
// logged. This file is not a CLI and must only be started by the backend adapter.

import {createInterface} from 'node:readline';
import {createProxy, TradingViewClient, watchCandles} from '@mathieuc/tradingview';

const INTERVALS = new Map([
  ['1m', {timeframe: '1', count: 600}],
  ['5m', {timeframe: '5', count: 1500}],
  ['15m', {timeframe: '15', count: 1500}],
  ['1h', {timeframe: '60', count: 1500}],
  ['1d', {timeframe: 'D', count: 260}],
  ['1wk', {timeframe: 'W', count: 260}],
]);
const EXCHANGES = new Set(['NASDAQ', 'NYSE', 'AMEX', 'CBOE']);
const TICKER = /^[A-Z][A-Z0-9.-]{0,9}$/;
const REQUEST_ID = /^[A-Za-z0-9_-]{1,64}$/;
const PROVIDER_CODES = new Set([
  'PROTOCOL_ERROR', 'CONNECTION_ERROR', 'DISCONNECTED', 'AUTH_ERROR', 'SYMBOL_ERROR',
  'SERIES_ERROR', 'CRITICAL_ERROR', 'STUDY_ERROR', 'QUOTE_ERROR', 'PARSE_ERROR',
  'INVALID_STATE', 'INVALID_ARGUMENT', 'HTTP_ERROR', 'NOT_FOUND', 'NO_DATA',
  'TIMEOUT', 'ABORTED', 'CALLBACK_ERROR',
]);
const SYMBOL_INFO_FIELDS = [
  'name', 'full_name', 'pro_name', 'exchange', 'listed_exchange',
  'currency_code', 'timezone', 'session', 'subsession_id', 'type',
];

let client = null;
// At most one query job runs at a time; it is registered before any await so
// a cancel line arriving while the query starts can still abort it.
let activeJob = null;
const liveJobs = new Set();
let closing = false;
let shutdownPromise = null;

function safeCode(error) {
  const code = typeof error?.code === 'string' ? error.code : '';
  return PROVIDER_CODES.has(code) ? code : 'PROVIDER_ERROR';
}

function proxyAdapter() {
  const value = process.env.MARKETPILOT_TV_PROXY;
  if (!value) return {};
  let parsed;
  try {
    parsed = new URL(value);
  } catch {
    throw Object.assign(new Error('proxy'), {code: 'PROXY_UNSUPPORTED'});
  }
  // Only plain HTTP(S) tunnels are supported. Never fall back to a direct
  // connection when a proxy was configured.
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw Object.assign(new Error('proxy'), {code: 'PROXY_UNSUPPORTED'});
  }
  return createProxy(value);
}

function getClient() {
  if (client && client.isClosed) client = null;
  if (client) return client;
  client = new TradingViewClient({
    authToken: 'unauthorized_user_token',
    debug: false,
    connectTimeoutMs: 6000,
    inactivityTimeoutMs: 15000,
    ...proxyAdapter(),
  });
  return client;
}

function parseSymbol(raw) {
  if (typeof raw !== 'string') return null;
  const parts = raw.split(':');
  if (parts.length !== 2) return null;
  const [exchange, name] = parts;
  if (!EXCHANGES.has(exchange) || !TICKER.test(name)) return null;
  return `${exchange}:${name}`;
}

function pickSymbolInfo(info) {
  const source = info && typeof info === 'object' ? info : {};
  const picked = {};
  for (const field of SYMBOL_INFO_FIELDS) {
    const value = source[field];
    picked[field] = value === undefined ? null : value;
  }
  return picked;
}

function cleanBars(candles) {
  if (!Array.isArray(candles)) return [];
  return candles.map((candle) => {
    const volume = candle?.volume;
    return {
      time: candle?.time ?? null,
      open: candle?.open ?? null,
      high: candle?.high ?? null,
      low: candle?.low ?? null,
      close: candle?.close ?? null,
      volume: Number.isFinite(volume) ? volume : null,
    };
  });
}

function send(payload) {
  try {
    process.stdout.write(`${JSON.stringify(payload)}\n`);
  } catch {
    // A closed stdout must never surface a stack trace or reject a job.
  }
}

// Cancel commands carry their own id and never get a reply. Only the query
// whose id still owns the active slot is aborted.
function handleCancel(request) {
  const id = request.id;
  if (typeof id !== 'string' || !REQUEST_ID.test(id)) return;
  if (!activeJob || activeJob.id !== id) return;
  if (!activeJob.controller.signal.aborted) activeJob.controller.abort();
}

async function runQuery(job, symbol, interval, base) {
  const {timeframe, count} = INTERVALS.get(interval);
  let watcher;
  let payload;
  try {
    watcher = await watchCandles({
      symbol,
      timeframe,
      count,
      session: 'extended',
      adjustment: 'splits',
      timezone: 'America/New_York',
      timeoutMs: 6000,
      signal: job.controller.signal,
      client: getClient(),
    }, {onData() {}, onError() {}});
    job.watcher = watcher;
    if (job.controller.signal.aborted) {
      payload = {...base, status: 'error', code: 'ABORTED'};
    } else {
      payload = {
        id: job.id,
        status: 'ok',
        symbol,
        interval,
        bars: cleanBars(watcher.latest),
        symbol_info: pickSymbolInfo(watcher.symbolInfo),
      };
    }
  } catch (error) {
    payload = {
      ...base,
      status: 'error',
      code: job.controller.signal.aborted ? 'ABORTED' : safeCode(error),
    };
  }
  // The watcher/session goes away and the slot is free before the single
  // reply is written, so the parent never races a new request against BUSY.
  try {
    if (watcher) await watcher.stop();
  } catch {
    // Cleanup was not confirmed. Do not acknowledge OK/ABORTED and let the
    // parent reuse a client that may still own an orphan chart session.
    payload = {...base, status: 'error', code: 'PROTOCOL_ERROR'};
  }
  if (activeJob === job) activeJob = null;
  send(payload);
}

function startQuery(request) {
  const id = request.id;
  if (typeof id !== 'string' || !REQUEST_ID.test(id)) return;
  const symbol = parseSymbol(request.symbol);
  const interval = typeof request.interval === 'string' && INTERVALS.has(request.interval)
    ? request.interval
    : null;
  const base = {id, symbol: symbol ?? String(request.symbol ?? '').slice(0, 24), interval};
  if (!symbol || !interval) {
    send({...base, status: 'error', code: 'INVALID_ARGUMENT'});
    return;
  }
  // Serialise queries: overlapping ones are refused with a safe code instead
  // of opening a second chart or disturbing the active job.
  if (activeJob) {
    send({...base, status: 'error', code: 'INVALID_STATE'});
    return;
  }
  const job = {id, controller: new AbortController(), watcher: null};
  activeJob = job;
  const running = runQuery(job, symbol, interval, base).catch(() => {
    // runQuery settles its own payload; this only guards unexpected throws.
  }).finally(() => {
    liveJobs.delete(running);
    if (activeJob === job) activeJob = null;
  });
  liveJobs.add(running);
}

function dispatch(line) {
  if (closing) return;
  let request;
  try {
    request = JSON.parse(line);
  } catch {
    return; // A line without a trustworthy id has no safe response shape.
  }
  if (!request || typeof request !== 'object') return;
  if (request.kind === 'cancel') {
    handleCancel(request);
    return;
  }
  startQuery(request);
}

async function shutdown() {
  if (shutdownPromise) return shutdownPromise;
  closing = true;
  shutdownPromise = (async () => {
    const job = activeJob;
    if (job && !job.controller.signal.aborted) {
      try {
        job.controller.abort();
      } catch {
        // ignore: shutdown is best effort
      }
    }
    await Promise.allSettled([...liveJobs]);
    if (client) {
      try {
        await client.close();
      } catch {
        // ignore: shutdown is best effort
      }
      client = null;
    }
  })();
  return shutdownPromise;
}

process.on('SIGTERM', () => {
  void shutdown().then(() => process.exit(0));
});
process.on('SIGINT', () => {
  void shutdown().then(() => process.exit(0));
});

const rl = createInterface({input: process.stdin, crlfDelay: Infinity});
try {
  // Reading continues while a query runs; dispatch only starts work and never
  // awaits it, so a cancel line is observed mid-query.
  for await (const line of rl) {
    dispatch(line);
  }
} finally {
  await shutdown();
}
