// Run against the dashboard preview with playwright-core available.
// No backend credentials or live notifications are required.
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');

async function check(browser, theme) {
  const page = await browser.newPage({ viewport: { width: 1480, height: 910 } });
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.addInitScript((name) => localStorage.setItem('qubit-dashboard-theme', name), theme);
  await page.goto(process.env.BASE_URL || 'http://127.0.0.1:5173/');
  const sessions = page.locator('a[data-stage-row="nav"][href="/sessions"]').first();
  await sessions.waitFor();
  await page.waitForFunction(() => window.AuraClash && document.documentElement.dataset.qubitManga === 'on');
  await page.evaluate(() => {
    window.strikes = [];
    const engine = AuraClash.VfxCanvas.prototype;
    const bolt = engine.bolt;
    engine.bolt = function (...args) {
      const channel = this.host.dataset.edge;
      if (channel) {
        window.strikes.push({ channel, color: args[4].midColor, width: this.host.offsetWidth });
      }
      return bolt.apply(this, args);
    };
  });
  const waitFor = async (channel, count = 1) =>
    page.waitForFunction(
      ([name, n]) => strikes.filter((s) => s.channel === name).length >= n,
      [channel, count],
    );
  await sessions.hover();
  await waitFor('tooltip');
  await sessions.click();
  await waitFor('control');
  await page.locator('a[href="/sessions"][aria-current="page"]').first().waitFor();
  await page.evaluate(() => {
    const fixture = document.createElement('div');
    fixture.style.cssText = 'position:fixed;left:540px;top:270px;z-index:200000';
    fixture.innerHTML =
      '<button id="primary" data-variant="primary">Save changes</button>' +
      '<button id="other">Other action</button><button id="disabled" disabled>Disabled</button>';
    document.body.append(fixture);
  });
  await page.locator('#primary').press('Enter');
  await waitFor('control', 2);
  await page.locator('#other').click();
  await waitFor('control', 3);
  const height = await page.evaluate(() => {
    const card = document.createElement('div');
    card.className = 'qsk-notice';
    card.dataset.position = 'bottom-left';
    card.innerHTML = '<span role="status">Saved changes</span><button>×</button>';
    document.body.append(card);
    return card.offsetHeight;
  });
  await waitFor('notice');
  await page.waitForFunction(() => document.querySelector('.qsk-notice aura-toast')?.open);
  assert.equal(await page.locator('.qsk-notice').evaluate((el) => el.offsetHeight), height);
  await page.evaluate(() => {
    const toast = document.createElement('div');
    toast.setAttribute('role', 'status');
    toast.setAttribute('aria-live', 'polite');
    toast.style.cssText = 'position:fixed;top:64px;right:16px;animation:toast-in 200ms ease-out forwards';
    toast.textContent = 'Settings saved';
    document.body.append(toast);
    document.querySelector('#disabled').dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
  await waitFor('notice', 2);
  const strikes = await page.evaluate(() => window.strikes);
  assert.deepEqual(
    strikes.map((s) => s.channel),
    ['tooltip', 'control', 'control', 'control', 'notice', 'notice'],
  );
  assert.ok(strikes.every((s) => s.color === '#e8b6ff' && s.width > 0));
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.locator('#other').click();
  await sessions.hover();
  await page.locator('[role="tooltip"]').first().waitFor();
  assert.equal(await page.locator('[data-arcade-fx="lightning"]').count(), 0);
  assert.equal(await page.evaluate(() => strikes.length), 6);
  await page.evaluate(() => {
    document.querySelector('.qsk-notice').remove();
    delete document.documentElement.dataset.qubitManga;
  });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.locator('#other').click();
  assert.equal(await page.evaluate(() => strikes.length), 6);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(theme, 'passed control, sidebar, tooltip, notification, motion and theme checks');
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try {
    for (const theme of ['g4', 'g4-l']) await check(browser, theme);
  } finally {
    await browser.close();
  }
})();
