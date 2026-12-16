'use strict';

const { chromium } = require('playwright');
const assert = require('node:assert/strict');

const BASE = 'http://127.0.0.1:8787';
const TARGET = `${BASE}/?symbol=TSLA`;
const WIDTHS = [1440, 1024, 768, 390];

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: WIDTHS[0], height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on('pageerror', (error) => pageErrors.push(error));
    // 页面脚本执行前初始化隔离存储，验证废弃 tab 的回退恢复；后续导航不覆盖应用状态。
    await context.addInitScript(() => {
      try {
        if (localStorage.getItem('marketpilot-tab') === null) localStorage.setItem('marketpilot-tab', 'retired-tab');
        if (localStorage.getItem('marketpilot-watchlist') === null) localStorage.setItem('marketpilot-watchlist', JSON.stringify(['MSFT', 'TSLA', 'NVDA', 'AAPL']));
      } catch {}
    });
    // 仅放行同源 GET；关注列表写请求固定成功，其余写请求和跨源请求阻断。
    await context.route('**/*', async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== BASE) return route.abort();
      // 固定 TSLA 的历史回退，避免只在加载占位符上测布局。MSFT 与基准为正常样本。
      const history = /^\/api\/history\/([A-Z]+)$/.exec(url.pathname);
      if (history && request.method() === 'GET') {
        const ticker = history[1];
        const bars = Array.from({length: 40}, (_, i) => ({close: 100 + i, high: 101 + i, low: 99 + i, volume: 1000}));
        return route.fulfill({json: {status: ticker === 'TSLA' ? 'stale' : 'ok', source: 'fixture',
          timestamp: '2026-01-02T01:00:00Z', retrieved_at: '2026-01-03T01:00:00Z', data: {ticker, bars}}});
      }
      if (request.method() === 'GET') return route.continue();
      if (request.method() === 'POST' && url.pathname === '/api/intelligence/watch') {
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true }) });
      }
      return route.abort();
    });
    await page.goto(TARGET, { waitUntil: 'domcontentloaded' });
    const heroTitle = page.locator('.sj-hero h1');
    await heroTitle.waitFor({ state: 'visible', timeout: 6000 });
    assert.ok(((await heroTitle.textContent()) || '').toUpperCase().includes('TSLA'), '废弃 tab 未恢复 TSLA');
    await page.waitForFunction(() => document.querySelectorAll('.sj-path .sj-cache').length === 2, null, {timeout:5000});
    assert.match(await page.locator('.sj-cache').first().innerText(), /源时间 01.02 09:00 · 原获取 01.03 09:00/);
    assert.equal(await page.locator('.sj-path .sj-spark').count(), 2);
    assert.equal(await page.locator('.sj-path .sj-spark-dual').count(), 0);
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: 900 });
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const m = await page.evaluate(() => {
        const hero = document.querySelector('.sj-hero');
        const price = document.querySelector('.sj-price');
        const path = document.querySelector('.sj-path');
        if (!hero || !price || !path) return null;
        const h = hero.getBoundingClientRect();
        const inside = (r) => r.top >= h.top - 2 && r.bottom <= h.bottom + 2 && r.left >= h.left - 2 && r.right <= h.right + 2;
        return {
          heroH: h.height, scrollH: hero.scrollHeight, heroW: hero.clientWidth, scrollW: hero.scrollWidth,
          priceIn: inside(price.getBoundingClientRect()), pathIn: inside(path.getBoundingClientRect()),
          docW: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), viewW: window.innerWidth,
        };
      });
      assert.ok(m, '缺少布局节点');
      assert.ok(m.heroH + 0.5 >= m.scrollH, `[${width}] .sj-hero 高度不足`);
      assert.ok(m.scrollW <= m.heroW + 2, `[${width}] 报价卡横向溢出`);
      assert.ok(m.priceIn, `[${width}] .sj-price 超出 .sj-hero`);
      assert.ok(m.pathIn, `[${width}] .sj-path 超出 .sj-hero`);
      assert.ok(m.docW <= m.viewW + 2, `[${width}] 文档存在横向溢出`);
      console.log(`[${width}] hero=${Math.round(m.heroH)}/${m.scrollH}px doc=${m.docW}/${m.viewW}px price=${m.priceIn ? 'in' : 'out'} path=${m.pathIn ? 'in' : 'out'}`);
    }
    await page.locator('.sj-watch-list button', { hasText: 'MSFT' }).first().click();
    await page.waitForFunction(() => {
      const title = document.querySelector('.sj-hero h1');
      return !!title && (title.textContent || '').toUpperCase().includes('MSFT')
        && (new URL(location.href).searchParams.get('symbol') || '').toUpperCase() === 'MSFT';
    }, null, { timeout: 5000 });
    assert.ok(((await heroTitle.textContent()) || '').toUpperCase().includes('MSFT'), '标题未同步到 MSFT');
    assert.ok((new URL(page.url()).searchParams.get('symbol') || '').toUpperCase() === 'MSFT', 'URL 未同步到 MSFT');
    await page.waitForFunction(() => document.querySelectorAll('.sj-path .sj-spark-dual').length === 2, null, {timeout:5000});
    assert.equal(await page.locator('.sj-path .sj-cache').count(), 0);
    console.log('TSLA stale → MSFT ok: title, symbol, history and benchmark switched');
    assert.equal(pageErrors.length, 0, '页面存在未捕获异常');
  } finally { await browser.close(); }
})().catch((error) => {
  console.error(`检查失败: ${error?.message || 'Error'}`);
  process.exitCode = 1;
});
