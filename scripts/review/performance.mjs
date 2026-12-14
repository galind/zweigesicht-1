/** Compare production previews on the same host. Viewport emulation shares the host GPU. */
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE
  ? pathToFileURL(process.env.PLAYWRIGHT_MODULE).href : 'playwright');
const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH,
  args: ['--enable-gpu'],
});
const candidate = process.argv[2] || 'http://127.0.0.1:4176/';
const baseline = process.argv[3];
try {
  for (const [width, height, dpr, cpu] of [
    [1440, 900, 2, 1], [390, 844, 3, 4], [820, 1180, 2, 2], [1366, 768, 1, 1],
  ]) {
    // A second URL selects paired startup measurements. Warm both servers,
    // then alternate the order to distribute browser and shader cache effects.
    const runs = baseline
      ? [baseline, candidate, baseline, candidate, candidate, baseline,
         baseline, candidate, candidate, baseline]
      : [candidate];
    for (const [index, url] of runs.entries()) {
      await measure({ width, height, dpr, cpu, url, index });
    }
  }
} finally {
  await browser.close();
}

async function measure({ width, height, dpr, cpu, url, index }) {
  const page = await browser.newPage({
    viewport: { width, height }, deviceScaleFactor: dpr, hasTouch: width < 1000,
  });
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  const session = await page.context().newCDPSession(page);
  await session.send('Network.enable');
  await session.send('Network.emulateNetworkConditions', {
    offline: false, latency: 80, downloadThroughput: -1, uploadThroughput: -1,
  });
  await session.send('Emulation.setCPUThrottlingRate', { rate: cpu });
  await session.send('Performance.enable');
  await page.addInitScript(() => {
    const observer = new MutationObserver(() => {
      if (document.querySelector('.stage[aria-busy="false"] canvas')) {
        performance.mark('explorer-ready');
        observer.disconnect();
      }
    });
    observer.observe(document, {
      subtree: true, childList: true, attributeFilter: ['aria-busy'],
    });
  });
  await page.goto(url);
  await page.locator('.stage[aria-busy="false"] canvas').waitFor({ timeout: 60000 });
  const load = await page.evaluate(() => {
    const models = performance.getEntriesByType('resource').filter(e => e.name.includes('/models/'));
    return {
      readyMs: Math.round(performance.getEntriesByName('explorer-ready')[0].startTime),
      modelSpanMs: Math.round(Math.max(...models.map(e => e.responseEnd)) - Math.min(...models.map(e => e.startTime))),
      modelBytes: models.reduce((sum, e) => sum + e.encodedBodySize, 0),
      overflow: document.documentElement.scrollWidth - innerWidth,
    };
  });
  assert.equal(load.overflow, 0);
  assert.ok(load.modelBytes > 0);
  if (baseline) {
    if (index >= 2) console.log(JSON.stringify({ url, width, height, dpr, cpu, ...load }));
    assert.deepEqual(errors, []);
    await page.close();
    return;
  }
  await page.waitForTimeout(1000);
  const taskTime = async () => (await session.send('Performance.getMetrics')).metrics
    .find(metric => metric.name === 'TaskDuration').value;
  for (const drag of [false, true]) {
    if (drag) {
      await page.mouse.move(width / 2, height / 2);
      await page.mouse.down();
    }
    const start = await taskTime();
    await page.evaluate(() => {
      window.intervals = [];
      let previous;
      function sample(now) {
        if (previous) window.intervals.push(now - previous);
        previous = now;
        window.sampleId = requestAnimationFrame(sample);
      }
      sample(performance.now());
    });
    if (drag) {
      for (let i = 0; i < 90; i++) {
        await page.mouse.move(width / 2 + Math.sin(i / 15) * 110, height / 2);
        await page.waitForTimeout(20);
      }
      await page.mouse.up();
    } else await page.waitForTimeout(3000);
    const taskMs = Math.round(((await taskTime()) - start) * 1000);
    const frames = await page.evaluate(() => {
      cancelAnimationFrame(window.sampleId);
      const times = window.intervals.slice(1).sort((a, b) => a - b);
      return {
        samples: times.length,
        meanMs: times.reduce((a, b) => a + b, 0) / times.length,
        p95Ms: times[Math.ceil(times.length * 0.95) - 1],
        canvasWidth: document.querySelector('.stage canvas').width,
      };
    });
    assert.ok(frames.samples > 0);
    console.log(JSON.stringify({ width, height, dpr, cpu, drag, ...load, taskMs, ...frames }));
  }
  assert.deepEqual(errors, []);
  await page.close();
}
