#!/usr/bin/env node
// Deterministic checks for frontend/src/lib/llmBudget.ts, plus an isolated
// synthetic acceptance page that renders the *real* LLMBudget component.
//
//   node scripts/check_llm_budget_review.cjs            # pure helper checks only
//   node scripts/check_llm_budget_review.cjs --serve    # + synthetic page on 127.0.0.1:0
//
// --serve never touches production data, never calls a provider and rejects
// every POST; its bundle is written to os.tmpdir() only. Codex starts it for
// the desktop/390px screenshots; the default run is headless.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.resolve(__dirname, '..');

function loadHelper() {
  const ts = require(path.join(ROOT, 'frontend/node_modules/typescript'));
  const source = fs.readFileSync(path.join(ROOT, 'frontend/src/lib/llmBudget.ts'), 'utf8');
  const output = {};
  vm.runInNewContext(
    ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText,
    { exports: output, Intl, Date });
  return output;
}

function checkHelpers() {
  const { amountText, beijingTime, reasonText, statusText, pendingMeta, UNKNOWN } = loadHelper();
  const beijing = (iso) => Date.parse(iso + '+08:00') / 1000;

  // Amounts: real zero stays zero; missing/blank/bool/non-finite become —.
  for (const [input, expected] of [
    [0, '¥0.00'], ['0', '¥0.00'], ['0.000000', '¥0.00'], [2.5, '¥2.50'], ['12.5', '¥12.50'],
    ['1.234567', '¥1.234567'], ['1.2345678', '¥1.234568'],
  ]) assert.equal(amountText(input), expected, `amount ${JSON.stringify(input)}`);
  for (const input of ['', '   ', '\t\n', null, undefined, true, false, NaN, Infinity, -Infinity,
    'NaN', 'Infinity', '-Infinity', 'abc', '1,000', {}, [], ['1']]) {
    assert.equal(amountText(input), UNKNOWN, `amount ${JSON.stringify(input)}`);
  }

  // Beijing time from epoch seconds, crossing the Beijing midnight boundary.
  assert.equal(beijingTime(beijing('2026-10-25T00:00:00')), '2026-10-25 00:00:00 北京');
  assert.equal(beijingTime(beijing('2026-10-25T00:00:01')), '2026-10-25 00:00:01 北京');
  assert.equal(beijingTime(beijing('2026-10-24T23:59:59')), '2026-10-24 23:59:59 北京');
  assert.equal(beijingTime(beijing('2026-12-31T23:59:59')), '2026-12-31 23:59:59 北京');
  for (const input of [undefined, null, '', true, NaN, Infinity, 0, -5, Date.UTC(2026, 9, 24, 16, 0, 0)]) {
    assert.equal(beijingTime(input), UNKNOWN, `time ${JSON.stringify(input)}`);
  }

  // Reason codes: only the known enum is translated, everything else is unknown.
  const allowed = ['request_not_ok', 'usage_missing', 'usage_invalid', 'usage_inconsistent',
    'usage_incomplete_cache', 'unknown_model', 'exceeded_reservation'];
  for (const code of allowed) assert.notEqual(reasonText(code), '未知原因', code);
  for (const code of ['made_up_reason', 'unknown', '', null, undefined, 42, {}, []]) {
    assert.equal(reasonText(code), '未知原因', `reason ${JSON.stringify(code)}`);
  }
  assert.equal(statusText('over_reserved'), '超预留');
  assert.equal(statusText('uncertain'), '保守未知');
  assert.equal(statusText('made_up'), UNKNOWN);

  // Pending meta: global count wins over the returned rows; input is untouched.
  const fixture = {
    pending_unknown_charges: [{ id: 'a' }, { id: 'b' }],
    pending_unknown_count: 63,
    pending_unknown_truncated: true,
  };
  const before = JSON.stringify(fixture);
  const meta = pendingMeta(fixture);
  assert.equal(meta.shown, 2);
  assert.equal(meta.total, 63);
  assert.equal(meta.truncated, true);
  assert.equal(meta.label, '展示 2 / 共 63 条');
  assert.equal(JSON.stringify(fixture), before, 'pendingMeta must not mutate its input');
  assert.deepEqual({ ...pendingMeta(null), items: undefined }, { items: undefined, shown: 0, total: 0, totalKnown: false, truncated: false, label: '展示 0 / 总数未提供' });
  assert.equal(pendingMeta({pending_unknown_charges: [],pending_unknown_count: 0}).totalKnown,true);
  assert.equal(pendingMeta({pending_unknown_charges: [],pending_unknown_count: 1.5}).totalKnown,false);
  const consistent = pendingMeta({ pending_unknown_charges: [{ id: 'a' }], pending_unknown_count: 1, pending_unknown_truncated: true });
  assert.equal(consistent.total, 1);
  assert.equal(consistent.truncated, true);
  const underReported = pendingMeta({ pending_unknown_charges: [{ id: 'a' }], pending_unknown_count: 0 });
  assert.equal(underReported.total, 1, 'a count below the shown rows is never trusted downward');

  console.log('PASS: 金额（真0/空/空白/布尔/NaN/Infinity）、北京跨日时间、原因枚举回退、全局计数与截断、输入不可变');
}

// ---------------------------------------------------------------- synthetic page
const FIXTURE_TIME = (iso) => Date.parse(iso + '+08:00') / 1000;

function fixturePayload() {
  const longId = 'synthetic-budget-request-identifier-01-req-0000000000000000001';
  const pending = [
    { id: longId, day: '2026-10-24', status: 'uncertain', model: 'deepseek-v4-pro', purpose: 'news_impact', reserved_cny: '1.500000', settled_cny: '1.500000', created: FIXTURE_TIME('2026-10-24T23:59:59'), reason_code: 'request_not_ok' },
    { id: 'over-reserved-1', day: '2026-10-25', status: 'over_reserved', model: 'deepseek-flash', purpose: 'research', reserved_cny: '0.100000', settled_cny: '0.000000', created: FIXTURE_TIME('2026-10-25T00:00:01'), reason_code: 'exceeded_reservation' },
    { id: 'missing-amount-1', day: '2026-10-25', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '', settled_cny: null, created: FIXTURE_TIME('2026-10-25T09:30:00'), reason_code: 'usage_missing' },
    { id: 'bad-detail-1', day: '2026-10-25', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_brief', reserved_cny: '0.250000', settled_cny: '0.250000', created: FIXTURE_TIME('2026-10-25T10:15:00'), reason_code: 'unknown' },
    { id: 'unknown-model-1', day: '2026-10-25', status: 'over_reserved', model: 'unknown-model', purpose: 'research', reserved_cny: '0.800000', settled_cny: '0.900000', created: FIXTURE_TIME('2026-10-25T11:00:00'), reason_code: 'unknown_model' },
    { id: 'usage-invalid-1', day: '2026-10-25', status: 'uncertain', model: 'deepseek-v4-pro', purpose: 'news_impact', reserved_cny: '2.000000', settled_cny: '2.000000', created: FIXTURE_TIME('2026-10-25T12:00:00'), reason_code: 'usage_invalid' },
    { id: 'inconsistent-1', day: '2026-10-25', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '0.300000', settled_cny: '0.300000', created: FIXTURE_TIME('2026-10-25T12:30:00'), reason_code: 'usage_inconsistent' },
    { id: 'incomplete-cache-1', day: '2026-10-25', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '0.400000', settled_cny: '0.400000', created: FIXTURE_TIME('2026-10-25T13:00:00'), reason_code: 'usage_incomplete_cache' },
    { id: 'no-day-1', day: null, status: 'uncertain', model: 'deepseek-flash', purpose: '', reserved_cny: '0.050000', settled_cny: '0.050000', created: FIXTURE_TIME('2026-10-25T13:30:00'), reason_code: 'usage_missing' },
    { id: 'no-time-1', day: '2026-10-25', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '0.060000', settled_cny: '0.060000', created: null, reason_code: 'usage_missing' },
    { id: 'synthetic-row-011', day: '2026-10-25', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '0.070000', settled_cny: '0.070000', created: FIXTURE_TIME('2026-10-25T13:45:00'), reason_code: 'usage_missing' },
    { id: 'synthetic-row-012', day: '2026-10-25', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '0.080000', settled_cny: '0.080000', created: FIXTURE_TIME('2026-10-25T13:50:00'), reason_code: 'usage_missing' },
  ];
  return {
    currency: 'CNY', day: '2026-10-25', day_boundary: 'Asia/Shanghai',
    configured: true, daily_limit: '50.000000',
    charged_today: '6.580000', committed: '7.230000', reserved_open: '0.650000',
    uncertain_today: '5.900000', remaining: '42.770000', paused: false, needs_review: true,
    max_request_output: 8192, pricing_basis: 'local_conservative_estimate_not_invoice',
    pending_unknown_charges: pending,
    pending_unknown_count: 63, pending_unknown_limit: 50, pending_unknown_truncated: true,
    recent: [
      { id: 'recent-1', status: 'settled', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '0.200000', settled_cny: '0.012000', created: FIXTURE_TIME('2026-10-25T13:55:00'), day: '2026-10-25' },
      { id: 'recent-2', status: 'uncertain', model: 'deepseek-flash', purpose: 'news_impact', reserved_cny: '0.200000', settled_cny: '0.200000', created: FIXTURE_TIME('2026-10-25T13:56:00'), day: '2026-10-25' },
      { id: 'recent-3', status: 'reserved', model: 'deepseek-v4-pro', purpose: 'research', reserved_cny: '0.650000', settled_cny: null, created: FIXTURE_TIME('2026-10-25T13:57:00'), day: '2026-10-25' },
    ],
    pricing: {
      'deepseek-v4-pro': { cache_hit: '0.30', cache_miss: '9', output: '27', max_output: '8192' },
      'deepseek-flash': { cache_hit: '0.04', cache_miss: '2', output: '8', max_output: '8192' },
    },
    pricing_checked_at: '2026-10-09',
    pricing_source: 'https://api-docs.deepseek.com/zh-cn/quick_start/pricing/',
    disclaimer: '本机保守预留控制，非平台账户硬上限；金额为本地估算，不是账单。',
    synthetic: true,
  };
}

function buildBundle() {
  const esbuild = require(path.join(ROOT, 'frontend/node_modules/esbuild'));
  const outdir = fs.mkdtempSync(path.join(os.tmpdir(), 'marketpilot-llm-budget-review-'));
  esbuild.buildSync({
    stdin: {contents: "import {createRoot} from 'react-dom/client'; import LLMBudget from './components/LLMBudget'; createRoot(document.getElementById('root')).render(<LLMBudget/>);",resolveDir:path.join(ROOT,'frontend/src'),sourcefile:'budget-fixture.tsx',loader:'tsx'},
    bundle: true, outfile:path.join(outdir,'LLMBudget.js'), format: 'iife', platform: 'browser', target: 'es2020',
    jsx: 'automatic', loader: { '.tsx': 'tsx', '.ts': 'ts' },
    define: { 'process.env.NODE_ENV': '"development"' },
    write: true, logLevel: 'silent',
  });
  const js = fs.readdirSync(outdir).find((name) => name.endsWith('.js'));
  const css = fs.readdirSync(outdir).find((name) => name.endsWith('.css'));
  assert.ok(js, 'esbuild produced no bundle');
  const dist = path.join(ROOT,'frontend/dist');
  const mainStyle = fs.readFileSync(path.join(dist,'index.html'),'utf8').match(/href="(\/assets\/[^"?]+\.css)"/);
  assert.ok(mainStyle,'先构建前端，合成页需要同版本的公共样式');
  const baseCss = fs.readFileSync(path.join(dist,mainStyle[1]),'utf8');
  return { outdir, js, css: css || null, baseCss };
}

function pageHtml(css) {
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>合成验收 · 本机模型费用台账</title>
<style>
body{margin:0;padding:16px;background:#0b1420;color:#c1d0de;font-family:system-ui,-apple-system,"PingFang SC",sans-serif}
.synthetic-banner{padding:10px 12px;border:1px solid #7d6f45;background:#302d26;color:#e8cd8c;font-size:12px;line-height:1.7;border-radius:5px}
.synthetic-banner strong{color:#f2dfa8}
.synthetic-counts{margin:8px 0 14px;font-size:11px;color:#93aabd}
.synthetic-counts button{font-size:11px;margin-left:8px;padding:4px 8px;border:1px solid #314254;background:#142131;color:#a6b7c8;border-radius:3px}
</style><link rel="stylesheet" href="/fixture-base.css">${css ? `<link rel="stylesheet" href="/${css}">` : ''}</head><body>
<div class="synthetic-banner"><strong>合成验收，非生产账本。</strong> 页面数据全部为构造夹具；POST 一律被拒绝并计数；不会读取或修改真实 data/、日金额或 needs_review。真实 8787 页面另看。</div>
<p class="synthetic-counts"><span id="counts">合成请求计数读取中…</span><button type="button" onclick="refreshCounts()">刷新计数</button></p>
<div id="root"></div>
<script src="/${'LLMBudget.js'}"></script>
<script>
async function refreshCounts(){
  try{
    const r=await fetch('/__counts');const c=await r.json();
    document.getElementById('counts').textContent='合成请求计数：GET '+c.gets+' 次 · POST '+c.posts+' 次（POST 全部拒绝）';
  }catch(e){document.getElementById('counts').textContent='计数读取失败：'+e}
}
refreshCounts();setInterval(refreshCounts,2000);
</script>
</body></html>`;
}

function serve() {
  const bundle = buildBundle();
  const payload = JSON.stringify(fixturePayload());
  const counts = { gets: 0, posts: 0, started_at: new Date().toISOString(), synthetic: true };
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const send = (status, type, body) => {
      res.writeHead(status, { 'Content-Type': type, 'Cache-Control': 'no-store' });
      res.end(body);
    };
    if (req.method === 'GET' && url.pathname === '/') return send(200, 'text/html; charset=utf-8', pageHtml(bundle.css));
    if (req.method === 'GET' && url.pathname === '/fixture-base.css') return send(200,'text/css; charset=utf-8',bundle.baseCss);
    if (req.method === 'GET' && url.pathname === `/api/llm-budget`) {
      counts.gets += 1;
      return send(200, 'application/json; charset=utf-8', payload);
    }
    if (req.method === 'GET' && url.pathname === '/__counts') return send(200, 'application/json; charset=utf-8', JSON.stringify(counts));
    if (req.method === 'GET' && url.pathname === `/${bundle.js}`) {
      return send(200, 'text/javascript; charset=utf-8', fs.readFileSync(path.join(bundle.outdir, bundle.js)));
    }
    if (req.method === 'GET' && bundle.css && url.pathname === `/${bundle.css}`) {
      return send(200, 'text/css; charset=utf-8', fs.readFileSync(path.join(bundle.outdir, bundle.css)));
    }
    if (req.method === 'POST' && url.pathname === '/api/llm-budget') {
      counts.posts += 1;
      req.resume();
      return send(409, 'application/json; charset=utf-8',
        JSON.stringify({ detail: '合成验收页拒绝写入：不会修改任何日金额、台账或 needs_review。POST 已被计数。' }));
    }
    return send(404, 'text/plain; charset=utf-8', 'not found');
  });
  server.listen(0, '127.0.0.1', () => {
    const { port } = server.address();
    console.log(`合成验收页已启动（仅本机）：http://127.0.0.1:${port}/`);
    console.log(`临时 bundle：${bundle.outdir}（os.tmpdir，可随时删除）`);
    console.log('POST /api/llm-budget 一律拒绝并计数；GET /__counts 可读；Ctrl+C 结束。');
  });
  server.on('error', (error) => { console.error('合成页启动失败：', error.message); process.exit(1); });
}

checkHelpers();
if (process.argv.includes('--serve')) serve();
