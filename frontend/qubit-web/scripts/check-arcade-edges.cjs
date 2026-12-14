// Run against the dashboard preview with playwright-core available.
// No backend credentials or live notifications are required.
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');

async function check(browser, theme) {
  const page = await browser.newPage({ viewport: { width: 1480, height: 910 } });
  page.setDefaultTimeout(20000);
  const errors = [];
  const modules = new Map();
  page.on('response', (response) => {
    const path = new URL(response.url()).pathname;
    if (path.includes('/arcade/') && path.endsWith('.js'))
      modules.set(path.split('/arcade/').pop(), response.headers()['content-type']);
  });
  page.on('pageerror', (error) => errors.push(error.message));
  await page.addInitScript((name) => localStorage.setItem('qubit-dashboard-theme', name), theme);
  await page.goto(process.env.BASE_URL || 'http://127.0.0.1:5173/');
  const sessions = page.locator('a[data-stage-row="nav"][href="/sessions"]').first();
  await sessions.waitFor();
  // A dashboard fallback also returns 200, but Chromium refuses to execute it.
  for (const asset of ['controls.js', 'aura.js', 'button/button.js', 'select/select.js']) {
    assert.match(modules.get(asset) || '', /javascript/, asset + ' must be served as JavaScript');
  }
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
  const rail = page.locator('[data-rail-tooltip]').first();
  assert.equal(await rail.evaluate(el => getComputedStyle(el).backgroundColor), 'rgba(0, 0, 0, 0)');
  assert.match(await rail.evaluate(el => getComputedStyle(el).backgroundImage), /sidebar-menu-tooltip\.svg/);
  await sessions.click();
  await waitFor('control');
  await page.locator('a[href="/sessions"][aria-current="page"]').first().waitFor();
  await page.evaluate(() => {
    const fixture = document.createElement('div');
    fixture.style.cssText = 'position:fixed;left:540px;top:270px;z-index:200000';
    fixture.innerHTML =
      '<button id="primary" data-variant="primary">Save changes</button>' +
      '<button id="other">Other action</button><button id="disabled" disabled>Disabled</button>' +
      '<a class="btn btn--primary" id="office-link" href="#test">Launch</a>' +
      '<div role="tab" id="tab" tabindex="0">Details</div>';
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
  await page.evaluate(() => {
    const link = document.querySelector('#office-link');
    link.addEventListener('click', event => event.preventDefault(), { once: true });
    link.click();
    if (document.querySelector('aura-button[data-arcade-fx]')?._trigger !== link)
      throw Error('missing Aura on button link');
    document.querySelector('#tab').click();
  });
  await waitFor('control', 5);
  if (!await page.evaluate(() => !!customElements.get('sakuga-toggle'))) {
    await page.addScriptTag({ url: '/sakuga-vfx/toggle/toggle.js' });
  }
  await page.evaluate(() => {
    const form = document.createElement('form');
    form.style.cssText = 'position:fixed;left:440px;top:380px;z-index:200001';
    form.innerHTML = '<sakuga-toggle id="test-switch" name="test" label="Try Aura"></sakuga-toggle>' +
      '<input type="search" id="test-search" aria-label="Test search"><div role="menu">Menu</div>';
    window.switchChanges = 0;
    form.addEventListener('change', () => window.switchChanges++);
    document.body.append(form);
  });
  await waitFor('panel');
  await page.locator('#test-search').focus();
  await waitFor('field');
  const toggle = page.locator('#test-switch');
  const actual = toggle.locator('[part=switch]');
  await actual.press('Space');
  await toggle.locator('aura-toggle').waitFor();
  await toggle.locator('aura-toggle').waitFor({ state: 'detached' });
  assert.equal(await toggle.locator('.tp').getAttribute('aria-checked'), 'true');
  assert.equal(await toggle.locator('.tp').isVisible(), true);
  assert.equal(await toggle.locator('canvas').first().isVisible(), false);
  assert.equal(await page.evaluate(() => window.switchChanges), 1);
  assert.equal(await toggle.evaluate(el => new FormData(el.closest('form')).has('test')), true);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const count = await page.evaluate(() => strikes.length);
  await actual.click();
  assert.equal(await toggle.locator('.tp').getAttribute('aria-checked'), 'false');
  assert.equal(await toggle.locator('aura-toggle').count(), 0);
  assert.equal(await page.evaluate(() => window.switchChanges), 2);
  await toggle.evaluate(el => { el.disabled = true; el.checked = true; });
  assert.equal(await actual.isDisabled(), true);
  assert.equal(await toggle.locator('.tp').getAttribute('aria-checked'), 'true');
  await page.locator('#other').click();
  await sessions.hover();
  await page.locator('[role="tooltip"]').first().waitFor();
  assert.equal(await page.locator('[data-arcade-fx="lightning"]').count(), 0);
  assert.equal(await page.evaluate(() => strikes.length), count);
  await page.evaluate(() => {
    document.querySelector('.qsk-notice').remove();
    delete document.documentElement.dataset.qubitManga;
  });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.locator('#other').click();
  assert.equal(await page.evaluate(() => strikes.length), count);
  assert.equal(await toggle.locator('.tp').isVisible(), false);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(theme, 'passed control, sidebar, tooltip, switch, field, menu, notification, motion and theme checks');
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try {
    for (const theme of ['g4', 'g4-l']) await check(browser, theme);
  } finally {
    await browser.close();
  }
})();
