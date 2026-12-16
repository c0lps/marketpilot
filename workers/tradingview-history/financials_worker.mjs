// Isolated TradingView standardized-financials worker.
//
// One request per process: the whole stdin is one JSON object, and stdout gets
// exactly one JSON line:
//   in : {"id","symbol":"NASDAQ:AAPL"}                     (stdin <= 4 KiB)
//   out: {"id","symbol","status":"ok","quote":{...whitelist}}
//      | {"id","symbol","status":"error","code"}
//
// The field list is generated once from financial_fields.json, so both this
// worker and the Python adapter share a single fixed contract. Only the fields
// derived from that contract plus the stable identity/currency fields are ever
// written out: never raw provider packets, keys, tokens, lp, stacks or values.
//
// Anonymous websocket only. The optional MARKETPILOT_TV_PROXY value is handed to
// the library and never logged. This is not a CLI; the backend adapter starts it
// as a short-lived one-shot child and closes it explicitly before exiting.

import {readFileSync} from 'node:fs';
import {createProxy, TradingViewClient, getQuotes} from '@mathieuc/tradingview';

const CONTRACT_URL = new URL('./financial_fields.json', import.meta.url);
const EXCHANGES = new Set(['NASDAQ', 'NYSE', 'AMEX', 'CBOE']);
const TICKER = /^[A-Z][A-Z0-9.-]{0,9}$/;
const REQUEST_ID = /^[A-Za-z0-9_-]{1,64}$/;
const MAX_INPUT = 4 * 1024;
const CONNECT_TIMEOUT_MS = 6000;
const QUOTE_TIMEOUT_MS = 6000;
const PROVIDER_CODES = new Set([
  'PROTOCOL_ERROR', 'CONNECTION_ERROR', 'DISCONNECTED', 'AUTH_ERROR', 'SYMBOL_ERROR',
  'SERIES_ERROR', 'CRITICAL_ERROR', 'STUDY_ERROR', 'QUOTE_ERROR', 'PARSE_ERROR',
  'INVALID_STATE', 'INVALID_ARGUMENT', 'HTTP_ERROR', 'NOT_FOUND', 'NO_DATA',
  'TIMEOUT', 'ABORTED', 'CALLBACK_ERROR',
]);

function safeCode(error) {
  const code = typeof error?.code === 'string' ? error.code : '';
  return PROVIDER_CODES.has(code) ? code : 'PROVIDER_ERROR';
}

function readContract() {
  const raw = readFileSync(CONTRACT_URL, 'utf8');
  const contract = JSON.parse(raw);
  if (!contract || typeof contract !== 'object') throw new Error('contract');
  if (contract.schema_version !== 'financial-reference-v1') throw new Error('contract');
  if (!Array.isArray(contract.metrics) || contract.metrics.length !== 9) throw new Error('contract');
  if (!Array.isArray(contract.periods) || contract.periods.length !== 2) throw new Error('contract');
  return contract;
}

function contractFields(contract) {
  const fields = [...contract.quote_fields];
  for (const period of contract.periods) {
    fields.push(contract.label_field_template.replace('{period}', period));
    fields.push(contract.anchor_field_template.replace('{period}', period));
  }
  for (const metric of contract.metrics) {
    for (const period of contract.periods) {
      fields.push(contract.metric_field_template
        .replace('{stem}', metric.stem)
        .replace('{period}', period));
    }
  }
  return [...new Set(fields)];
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
  // Only plain HTTP(S) tunnels are supported; never fall back to a direct
  // connection when a proxy was configured.
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw Object.assign(new Error('proxy'), {code: 'PROXY_UNSUPPORTED'});
  }
  return createProxy(value);
}

function parseRequest(raw) {
  if (raw.length > MAX_INPUT) return null;
  let request;
  try {
    request = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!request || typeof request !== 'object' || Array.isArray(request)) return null;
  const id = request.id;
  if (typeof id !== 'string' || !REQUEST_ID.test(id)) return null;
  const symbol = request.symbol;
  if (typeof symbol !== 'string') return null;
  const parts = symbol.split(':');
  if (parts.length !== 2) return null;
  const [exchange, name] = parts;
  if (!EXCHANGES.has(exchange) || !TICKER.test(name)) return null;
  return {id, symbol};
}

function pick(quote, fields) {
  const source = quote && typeof quote === 'object' ? quote : {};
  const picked = {};
  for (const field of fields) {
    const value = source[field];
    picked[field] = value === undefined ? null : value;
  }
  return picked;
}

// A pipe is asynchronous: wait for its callback before process.exit, including
// when a valid response exceeds the OS pipe buffer and the consumer is slow.
process.stdout.on('error', () => {});
async function write(payload) {
  try {
    await new Promise((resolve, reject) => {
      process.stdout.write(`${JSON.stringify(payload)}\n`, (error) => error ? reject(error) : resolve());
    });
  } catch {
    // A closed stdout must never surface a stack trace.
  }
}

async function main() {
  let input;
  try {
    input = readFileSync(0, 'utf8');
  } catch {
    await write({id: null, symbol: null, status: 'error', code: 'INVALID_ARGUMENT'});
    return 0;
  }
  const request = parseRequest(input);
  if (!request) {
    await write({id: null, symbol: null, status: 'error', code: 'INVALID_ARGUMENT'});
    return 0;
  }
  const base = {id: request.id, symbol: request.symbol};
  let contract;
  let fields;
  try {
    contract = readContract();
    fields = contractFields(contract);
  } catch {
    await write({...base, status: 'error', code: 'PARSE_ERROR'});
    return 0;
  }
  let client = null;
  let payload;
  try {
    client = new TradingViewClient({
      authToken: 'unauthorized_user_token',
      debug: false,
      connectTimeoutMs: CONNECT_TIMEOUT_MS,
      ...proxyAdapter(),
    });
    const quotes = await getQuotes({
      symbols: [request.symbol],
      fields,
      client,
      timeoutMs: QUOTE_TIMEOUT_MS,
    });
    const row = quotes && typeof quotes === 'object' ? quotes[request.symbol] : null;
    if (!row || typeof row !== 'object') {
      payload = {...base, status: 'error', code: 'NO_DATA'};
    } else {
      payload = {...base, status: 'ok', quote: pick(row, fields)};
    }
  } catch (error) {
    payload = {...base, status: 'error', code: safeCode(error)};
  }
  // A worker that cannot close its client must not report success: the parent
  // would otherwise trust a connection that may still be open.
  try {
    if (client) await client.close();
  } catch {
    payload = {...base, status: 'error', code: 'CLOSE_FAILED'};
  }
  await write(payload);
  return 0;
}

main().then((code) => process.exit(code)).catch(() => {
  process.exit(1);
});
