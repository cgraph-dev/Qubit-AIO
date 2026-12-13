// One reusable upstream visual per interaction. Native fields own values, focus,
// keyboard behavior and submission. No entered text is sent to the FX layer.
import { AuraClash } from './aura.js';
import './button/button.js';
import './select/select.js';

// The app owns sound preferences and playback.
AuraClash.muted = true;
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const topLayer = 'dialog[open],:popover-open';
const ignored = '.xterm,.qsk-notice button,.ui-toast button,[data-place],.town-terrain,[data-arcade-fx]';
const primary =
  '.q5t-primary,sakuga-button:not([variant=secondary]),.ui-btn-town,.ui-spawn__go,.ui-btn--primary,.ui-perm__btn--allow,button[type=submit],[data-variant=primary],[data-variant=default],button.bg-primary,button.primary,[data-primary=true]';
const fields =
  'textarea,input:not([type]),input:is([type=text],[type=search],[type=email],[type=url],[type=tel],[type=number]),[contenteditable=true]';
const cache = new Map();
const timers = new Map();
const common = `
 :host{pointer-events:none!important;display:block!important;position:fixed!important;z-index:2147483645!important;transform-origin:top left;margin:0!important;padding:0!important}
 .ac-body,.cell,.stage{width:100%!important;height:100%!important;min-height:0!important;min-width:0!important;margin:0!important;padding:0!important;background:none!important;border:none!important;box-shadow:none!important;overflow:visible!important}
 .line,.sr,.chip,.meter-chips,.tp-chips,.nm-send,.tp-cap,.nm .dim,.ki-combo,.all-clear-pill,.parry-row:not(:first-child),.parry-row .word{display:none!important}
 .unleash,.btn.alt,.ki input{opacity:0!important;min-width:0!important;width:100%!important;height:100%!important;padding:0!important}
 .ki,.tp-wrap,.tp-row,.parry-wrap,.parry-list,.parry-row,.nm-outer,.nm{min-width:0!important;width:100%!important;height:100%!important;padding:0!important;margin:0!important;background:none!important;border:0!important;box-shadow:none!important;overflow:visible!important}
 .tp-row,.parry-row{display:flex!important;align-items:center!important;justify-content:center!important}
 .parry-row .box{flex:none!important}
 .toast-slot{top:50%!important;left:50%!important;transform:translate(-50%,-50%)!important;width:100%!important}
 .nm .toast{visibility:hidden!important}
 #s-button .unleash{width:var(--trigger-w)!important;height:var(--trigger-h)!important;min-height:0!important}
`;
function canPlay(el) {
  return (
    !motion.matches &&
    el?.isConnected &&
    !el.closest(ignored) &&
    !el.closest('.town')?.querySelector('.town-reduce:checked')
  );
}
function release(tag) {
  clearTimeout(timers.get(tag));
  const node = cache.get(tag);
  if (!node?.isConnected) return;
  if (tag === 'aura-input') node.shadowRoot?.querySelector('input')?.dispatchEvent(new Event('blur'));
  node._trigger = undefined;
  node.remove();
}
function mount(tag, target, w, h, scale = 1, dy = 0, life = 720, box = target.getBoundingClientRect()) {
  if (!box.width || !box.height) return;
  let node = cache.get(tag);
  if (!node) {
    node = document.createElement(tag);
    node.inert = true;
    node.dataset.arcadeFx = '';
    node.setAttribute('aria-hidden', 'true');
    if (tag === 'sakuga-button') node.setAttribute('variant', 'secondary');
    cache.set(tag, node);
  }
  const host = target.closest(topLayer) || document.body;
  let x = box.left + (box.width - w * scale) / 2,
    y = box.top + (box.height - h * scale) / 2 + dy;
  if (tag === 'aura-button') {
    // The impact has a fixed radius in stage coordinates. Move the entire
    // stage in at screen edges, including the lettering above the hit.
    const pad = 40 * scale; // Canvas bleed plus the upstream shake.
    x = Math.max(pad, Math.min(x, innerWidth - w * scale - pad));
    y = Math.max(pad, Math.min(y, innerHeight - h * scale - pad));
  }
  const layout =
    'width:' + w + 'px;height:' + h + 'px;left:' + x + 'px;top:' + y + 'px;transform:scale(' + scale + ')';
  const moved = node.parentNode !== host || node._arcadeLayout !== layout || host !== document.body;
  if (moved) {
    node.style.cssText = layout;
    node._arcadeLayout = layout;
    if (node.parentNode !== host) host.append(node);
  }
  if (tag === 'aura-button') {
    node.style.setProperty('--trigger-w', Math.min(228, box.width / scale) + 'px');
    node.style.setProperty('--trigger-h', Math.min(72, box.height / scale) + 'px');
    node._trigger = target;
  }
  if (!node.shadowRoot) return;
  if (!node.shadowRoot.querySelector('[data-fit]')) {
    const style = document.createElement('style');
    style.dataset.fit = '';
    style.textContent = common;
    node.shadowRoot.append(style);
  }
  if (host !== document.body) {
    const b = node.getBoundingClientRect();
    node.style.left = 2 * x - b.left + 'px';
    node.style.top = 2 * y - b.top + 'px';
  }
  if (moved) node._layout?.();
  clearTimeout(timers.get(tag));
  if (life)
    timers.set(
      tag,
      setTimeout(() => release(tag), life),
    );
  return node;
}
function control(e) {
  const target = e.target;
  if (!(target instanceof Element) || !canPlay(target)) return;
  const el = target.closest(
    'sakuga-button,sakuga-checkbox,sakuga-toggle,button,[role=button],[role=switch],[role=checkbox],input[type=checkbox]',
  );
  if (!el || el.matches(':disabled,[disabled],[aria-disabled=true],sakuga-button[variant=secondary]')) return;
  const bounds = el.getBoundingClientRect();
  const { width: w, height: h } = bounds;
  if (
    el.matches('sakuga-checkbox,sakuga-toggle,[role=switch],.ui-switch,[role=checkbox],input[type=checkbox]')
  ) {
    const checked =
      el instanceof HTMLInputElement
        ? el.checked
        : el.localName.startsWith('sakuga-')
          ? !el.checked
          : el.getAttribute('aria-checked') !== 'true';
    const sw = el.matches('sakuga-toggle,[role=switch],.ui-switch');
    const node = sw
      ? mount('aura-toggle', el, 148, 68, Math.min(0.6, h / 68, w / 148), 0, 1000, bounds)
      : mount('aura-checkbox', el, 54, 54, 0.44, 0, 800, bounds);
    if (!node) return;
    if (sw) {
      node.checked = checked;
    } else {
      node.setRow(0, checked);
    }
  } else if (el.matches(primary)) {
    const scale = Math.min(0.58, Math.max(0.34, w / 210), innerWidth / 440, innerHeight / 440);
    mount('aura-button', el, 360, 360, scale, 0, 950, bounds)?.fire(1);
  } else {
    mount('sakuga-button', el, w, h, 1, 0, 720, bounds)?.shadowRoot.querySelector('button')?.click();
  }
}
document.addEventListener('click', control, true);
// A control may move inside a scrolling drawer while its effect is running.
// Never leave the old impact floating over a different control.
function clearTransientEffects(event) {
  for (const [tag, node] of cache) {
    // Opening the map can scroll an unrelated panel during the first hit.
    if (tag === 'aura-button' && event.type === 'scroll' && !event.target.contains(node._trigger)) continue;
    release(tag);
  }
}
window.addEventListener('resize', clearTransientEffects);
window.addEventListener('resize', alignMeter);
document.addEventListener('scroll', clearTransientEffects, { capture: true, passive: true });
function typing(e) {
  const field = e.target?.matches?.('sakuga-input') ? e.composedPath()[0] : e.target;
  if (
    !(field instanceof HTMLElement) ||
    !canPlay(field) ||
    !field.matches(fields) ||
    field.matches(':read-only:not([contenteditable=true])')
  )
    return;
  const box = field.getBoundingClientRect();
  const node = mount('aura-input', field, box.width, box.height, 1, 0, 1100, box);
  if (!node) return;
  const input = node.shadowRoot.querySelector('input');
  if (e.type === 'focusin' || !input.value) input.dispatchEvent(new Event('focus'));
  if (e.type === 'input') {
    // An anonymized caret proxy keeps private text out of gallery elements.
    input.value = 'x'.repeat(Math.min(96, Math.max(1, field.selectionStart ?? 1)));
    input.dispatchEvent(new Event('input'));
  }
}
document.addEventListener('focusin', typing, true);
document.addEventListener('input', typing, true);
document.addEventListener(
  'focusout',
  (e) => {
    if (e.target instanceof Element && (e.target.matches(fields) || e.target.matches('sakuga-input')))
      release('aura-input');
  },
  true,
);
// Keep the full gallery stage in flow. The native status stays accessible.
// Reuse the element because the upstream canvas runtime has its own frame loop.
const loaders =
  '.qsk-loading,[data-arcade-loading],.ui-city-loading:not([hidden]),.city-busy,.ui-lapse.is-loading .ui-lapse__track';
let loading;
let replayTimer;
const watchLoader = new MutationObserver(checkLoader);
const fitLoader = new ResizeObserver(alignMeter);
const slot = document.createElement('span');
slot.inert = true;
slot.dataset.arcadeFx = '';
slot.setAttribute('aria-hidden', 'true');
slot.style.cssText = 'display:block;position:relative;flex:none;pointer-events:none;overflow:visible;margin-inline:auto';
const meter = document.createElement('aura-meter');
slot.append(meter);
function stopLoading() {
  if (!loading) return;
  clearInterval(replayTimer);
  watchLoader.disconnect();
  fitLoader.disconnect();
  loading.classList.remove('arcade-charging');
  meter.set(0);
  slot.remove();
  loading = undefined;
}
function checkLoader() {
  if (loading && (!loading.matches(loaders) || !slot.isConnected || !loading.offsetWidth)) stopLoading();
}
function alignMeter() {
  if (!loading) return;
  const inline = loading.closest('.qchat__manga-loader-inline');
  const width = Math.min(inline ? 96 : 440, loading.clientWidth, innerWidth * 0.8);
  const scale = Math.min(width / 440, innerHeight / 480);
  slot.style.width = 440 * scale + 'px';
  slot.style.height = 245 * scale + 'px';
  meter.style.cssText = 'display:block;position:absolute;left:0;top:0;width:440px;transform-origin:top left;transform:scale(' + scale + ')';
  meter._layout?.();
}
function charge(target) {
  if (!canPlay(target) || !target.offsetWidth || !customElements.get('aura-meter')) return;
  stopLoading();
  loading = target;
  target.append(slot);
  alignMeter();
  target.classList.add('arcade-charging');
  fitLoader.observe(target);
  for (const owner of [target, target.parentElement, target.closest('.ui-splash,.ui-lapse')]) {
    if (owner) watchLoader.observe(owner, { attributes: true, attributeFilter: ['class', 'hidden', 'style'] });
  }
  meter.replay();
  replayTimer = setInterval(() => {
    checkLoader();
    if (loading && meter.value >= 99) meter.replay();
  }, 1000);
}
const notices = '.qsk-notice,.ui-toast,[data-sonner-toast],[data-radix-toast-root],[role=alert].toast';
// Gallery cut-ins keep their own animation callbacks. Reuse a stage once
// the previous arrival has landed, including after an early dismissal.
const freeCutIns = [];
const activeNotices = new Map();
function finishNotice(card) {
  const active = activeNotices.get(card);
  if (!active) return;
  clearTimeout(active.timer);
  active.band.remove();
  const recycle = () => {
    active.node.remove();
    freeCutIns.push(active.node);
  };
  if (active.node.open) recycle();
  else setTimeout(recycle, 700);
  card.style.paddingTop = active.padding;
  card.style.position = active.position;
  activeNotices.delete(card);
}
function announce(target) {
  if (!canPlay(target)) return;
  // The host can slide, resize or be displaced by a second notification.
  // Keep the upstream cut-in attached to the *moving* card, with its own
  // space above the live message. Nothing here duplicates the accessible text.
  const card = target;
  if (!card || !card.offsetWidth) return;
  finishNotice(card);
  const position = card.style.position, padding = card.style.paddingTop;
  const css = getComputedStyle(card);
  if (css.position === 'static') card.style.position = 'relative';
  card.style.paddingTop = (parseFloat(css.paddingTop) + 42) + 'px';
  const band = document.createElement('span');
  band.dataset.arcadeFx = '';
  band.setAttribute('aria-hidden', 'true');
  band.inert = true;
  band.style.cssText = 'position:absolute;inset:0 0 auto;height:42px;display:block;overflow:hidden;pointer-events:none;contain:strict;background:linear-gradient(105deg,#231737,#6b3564)';
  const node = freeCutIns.pop() ?? document.createElement('aura-toast');
  node.dataset.arcadeFx = '';
  band.append(node);
  card.append(band);
  activeNotices.set(card, { band, node, padding, position, timer: setTimeout(() => finishNotice(card), 1100) });
  if (!node.shadowRoot) return;
  if (node.shadowRoot.querySelector('[data-fit]')) {
    node._layout?.();
    node.arrive('');
    return;
  }
  const style = document.createElement('style');
  style.dataset.fit = '';
  style.textContent = common + `
    :host(aura-toast){position:absolute!important;inset:0!important;width:100%!important;height:100%!important;overflow:hidden!important}
    .nm .cutin{inset:0 -4%!important;height:100%!important;box-sizing:border-box;rotate:7deg}
    /* The upstream lettering has a 70px stage. Centre its origin even
       while its translation and squash keyframes are active. */
    .nm .sfx-pop{scale:.39;top:50%!important;left:74%!important;transform-origin:center!important}
    .nm .cutin svg{width:100%!important;height:100%!important}
    .nm .toast-slot{top:0!important;transform:translateX(-50%)!important}
  `;
  node.shadowRoot.append(style);
  node._layout?.();
  node.arrive('');
}
function scan(el) {
  if (!(el instanceof HTMLElement) || !el.isConnected || el.hasAttribute('data-arcade-fx')) return;
  // Text runs, icons and typing updates normally have no child elements.
  if (!el.firstElementChild && !el.matches(notices + ',' + loaders)) return;
  if (el.matches(notices)) announce(el);
  else el.querySelectorAll(notices).forEach(announce);
  const target = el.matches(loaders) ? el : el.querySelector(loaders);
  if (target && loading !== target) charge(target);
}
new MutationObserver((records) => {
  if (loading && !slot.isConnected) stopLoading();
  for (const item of records) {
    const nodes = item.addedNodes;
    for (let i = 0; i < nodes.length; i++) scan(nodes[i]);
  }
}).observe(document.body, { subtree: true, childList: true });
document.addEventListener(
  'animationstart',
  (e) => {
    if (e.animationName === 'hud-busy') scan(e.target);
  },
  true,
);
document.addEventListener(
  'qubit-notice',
  (e) => {
    if (e.target instanceof HTMLElement) announce(e.target);
  },
  true,
);
motion.addEventListener('change', () => {
  if (motion.matches) {
    for (const card of activeNotices.keys()) finishNotice(card);
    stopLoading();
    for (const key of cache.keys()) release(key);
  } else scan(document.body);
});
scan(document.body);

// Use the gallery listbox on single-choice desktop menus. Retain the
// platform picker for touch, complex lists, disabled choices and keyboard entry.
let dismiss;
document.addEventListener(
  'pointerdown',
  (e) => {
    if (e.composedPath().some((n) => n.localName === 'sakuga-select')) return;
    dismiss?.();
    const field = e.target;
    if (
      !(field instanceof HTMLSelectElement) ||
      !canPlay(field) ||
      e.button !== 0 ||
      e.pointerType !== 'mouse' ||
      field.multiple ||
      field.disabled ||
      field.size > 1 ||
      (field.options.length > 12 && !field.matches('.town-follow,.town-destinations')) ||
      !field.options.length ||
      field.querySelector('optgroup,option:disabled')
    )
      return;
    const rect = field.getBoundingClientRect();
    const menu = document.createElement('sakuga-select');
    menu.dataset.arcadeFx = '';
    if (typeof menu.openMenu !== 'function') return;
    const choices = Array.from(field.options);
    for (const option of choices) menu.append(new Option(option.text, String(option.index)));
    menu.setAttribute('value', String(field.selectedIndex));
    const up = rect.top > innerHeight - rect.bottom;
    const width = Math.min(innerWidth - 16, Math.max(rect.width, 190));
    menu.style.cssText =
      'display:block;position:fixed;z-index:2147483646;min-width:0;width:' +
      width +
      'px;left:' +
      Math.max(8, Math.min(innerWidth - width - 8, rect.left)) +
      'px;top:' +
      rect.top +
      'px;--sk-ink:#fff5da;--sk-card:#30233f;--sk-soft:#813357';
    const host = field.closest(topLayer) || document.body;
    host.append(menu);
    if (!menu.trig) {
      menu.remove();
      return;
    }
    const style = document.createElement('style');
    style.textContent =
      '.trig{height:' +
      rect.height +
      'px;padding:2px 9px;border-radius:4px;font-size:13px}.menu{position:absolute;width:100%;margin:0;' +
      (up ? 'bottom' : 'top') +
      ':100%;overflow-x:hidden;overflow-y:auto;scrollbar-width:none;overscroll-behavior:contain;max-height:' +
      Math.max(60, (up ? rect.top : innerHeight - rect.bottom) - 12) +
      'px}.menu::-webkit-scrollbar{display:none}.lbl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.opt{padding:9px;font-size:13px;overflow-wrap:anywhere;white-space:normal}';
    menu.shadowRoot.append(style);
    menu.trig.setAttribute(
      'aria-label',
      field.getAttribute('aria-label') || field.title || field.options[field.selectedIndex]?.text || '',
    );
    const clean = () => {
      menu.close(false);
      menu.remove();
      dismiss = undefined;
      window.removeEventListener('resize', clean);
      document.removeEventListener('keydown', key, true);
      if (field.isConnected) field.focus({ preventScroll: true });
    };
    const key = (e) => {
      if (e.key === 'Escape' || e.key === 'Tab') {
        if (e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
        }
        clean();
      }
    };
    menu.addEventListener('change', () => {
      // Agent membership can change while the menu is open.
      const option = choices[Number(menu.value)];
      if (!field.isConnected || option?.parentElement !== field) return clean();
      field.selectedIndex = option.index;
      clean();
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.dispatchEvent(new Event('change', { bubbles: true }));
    });
    menu.trig.addEventListener('click', clean);
    document.addEventListener('keydown', key, true);
    window.addEventListener('resize', clean);
    e.preventDefault();
    dismiss = clean;
    menu.trig.focus();
    menu.openMenu();
  },
  true,
);
