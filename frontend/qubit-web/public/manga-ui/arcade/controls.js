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
// VfxCanvas stays registered with the vendor's frame loop. Keep only one
// small surface per channel, so a tooltip can coexist with a click and alert.
const edges = new Map();
function clearEdge(edge) {
  clearTimeout(edge.timer);
  edge.fx.clear();
  edge.fx.host.remove();
  edge.target = null;
}
function strikeEdge(el, channel, bounds) {
  const root = document.documentElement.dataset;
  if (root.qubitManga !== 'on' || root.qmMotion === 'paused' || !canPlay(el)) return;
  const box = bounds ?? el.getBoundingClientRect();
  if (!box.width || !box.height || getComputedStyle(el).visibility !== 'visible') return;
  let edge = edges.get(channel);
  if (!edge) {
    const host = document.createElement('span');
    host.dataset.arcadeFx = 'lightning';
    host.dataset.edge = channel;
    host.inert = true;
    host.setAttribute('aria-hidden', 'true');
    host.style.cssText = 'position:fixed;display:block;pointer-events:none;z-index:2147483646;height:1px';
    edge = { fx: new AuraClash.VfxCanvas(host, { bleed: 20 }) };
    edges.set(channel, edge);
  }
  clearEdge(edge);
  edge.target = el;
  const parent = el.closest(topLayer) || document.body;
  const { host } = edge.fx;
  const top = box.top + (el.hasAttribute('data-rail-tooltip') ? 6 : 1);
  host.style.width = box.width + 'px';
  host.style.left = box.left + 'px';
  host.style.top = top + 'px';
  parent.append(host);
  if (parent !== document.body) {
    const actual = host.getBoundingClientRect();
    host.style.left = 2 * box.left - actual.left + 'px';
    host.style.top = 2 * top - actual.top + 'px';
  }
  const { boltMid, boltOut, boltDark } = AuraClash.ELEMENTS.arcane.hex;
  const span = Math.min(84, box.width * 0.9);
  const x = (box.width - span) / 2;
  edge.fx.bolt(x, 1, x + span, -3, {
    dur: 280, width: 1.5, jag: 0.25, anchorFlare: false,
    midColor: boltMid, outerColor: boltOut, outerColorDark: boltDark,
  });
  edge.timer = setTimeout(() => clearEdge(edge), 320);
}
function control(e) {
  const target = e.target;
  if (!(target instanceof Element) || !canPlay(target)) return;
  const el = target.closest(
    'a[data-stage-row="nav"],sakuga-button,sakuga-checkbox,sakuga-toggle,button,[role=button],[role=switch],[role=checkbox],input[type=checkbox]',
  );
  if (!el || el.matches(':disabled,[disabled],[aria-disabled=true]')) return;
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
    return;
  }
  const nav = el.matches('a[data-stage-row="nav"]');
  if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) strikeEdge(el, 'control', bounds);
  // The sidebar and secondary web component already own their press effects.
  if (nav || el.matches('sakuga-button[variant=secondary]')) return;
  if (el.matches(primary)) {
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
  for (const edge of edges.values()) {
    if (edge.target && (event.type !== 'scroll' || event.target.contains(edge.target))) clearEdge(edge);
  }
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
// The gallery owns the cut-in, lightning and idle sparks. Its animation
// callbacks survive disconnection, so reuse stages across notifications.
const freeCutIns = [];
let stageCount = 0;
const activeNotices = new Map();
function finishNotice(card) {
  const active = activeNotices.get(card);
  if (!active) return;
  active.band.remove();
  const recycle = () => {
    active.node.remove();
    freeCutIns.push(active.node);
  };
  if (active.node.open) recycle();
  else setTimeout(recycle, 700);
  card.style.position = active.position;
  activeNotices.delete(card);
}
function announce(card) {
  if (!canPlay(card) || !card.offsetWidth || !customElements.get('aura-toast')) return;
  strikeEdge(card, 'notice');
  const current = activeNotices.get(card);
  if (current) {
    if (current.node.open) current.node.arrive('');
    return;
  }
  // The upstream frame loop retains created instances even after removal.
  // Never accumulate stages during a flood of short-lived notifications.
  if (!freeCutIns.length && stageCount >= 8) return;
  if (!freeCutIns.length) stageCount++;
  const position = card.style.position;
  if (getComputedStyle(card).position === 'static') card.style.position = 'relative';
  const band = document.createElement('span');
  band.dataset.arcadeFx = '';
  band.setAttribute('aria-hidden', 'true');
  band.inert = true;
  band.style.cssText = 'position:absolute;inset:0;display:block;border-radius:inherit;overflow:clip;overflow-clip-margin:4px;pointer-events:none;z-index:0';
  const node = freeCutIns.pop() ?? document.createElement('aura-toast');
  node.dataset.arcadeFx = '';
  band.append(node);
  card.append(band);
  activeNotices.set(card, { band, node, position });
  if (!node.shadowRoot.querySelector('[data-fit]')) {
    // Leave room inside the FX canvas for bolts above the top edge.
    // The accessible card and its buttons retain their original bounds.
    const style = document.createElement('style');
    style.dataset.fit = '';
    style.textContent = common + `
      :host(aura-toast){position:absolute!important;inset:0!important;width:100%!important;height:100%!important}
      .nm{top:-10px;height:calc(100% + 10px)!important}
      /* The gallery flame bar paints a solid white seam on a compact card.
         Hide only its own layer. The separate bolt canvas stays live. */
      .nm > canvas:first-of-type{display:none!important}
      .nm .cutin{top:calc(50% - 33px)!important;border:0!important}
      /* The bolt anchors are 6px from opposite corners of the gallery slot.
         A 12px slot makes them meet along the card's upper edge. */
      .nm .toast-slot{top:12px!important;left:0!important;height:12px!important;transform:none!important}
      .nm .toast{box-sizing:border-box;width:100%;height:100%;min-height:0!important;padding:0!important;border:0!important}
    `;
    node.shadowRoot.append(style);
  }
  node._layout?.();
  node.arrive('');
}
const tooltip = '[role="tooltip"]';
const watched = notices + ',' + loaders + ',' + tooltip + ',#qubit-build-notice';
function scan(el) {
  if (!(el instanceof HTMLElement) || !el.isConnected || el.hasAttribute('data-arcade-fx')) return;
  // Text runs, icons and typing updates normally have no child elements.
  if (!el.firstElementChild && !el.matches(watched)) return;
  if (el.id === 'qubit-build-notice') strikeEdge(el, 'notice');
  const tip = el.matches(tooltip) ? el : el.querySelector(tooltip);
  if (tip) requestAnimationFrame(() => strikeEdge(tip, 'tooltip'));
  if (el.matches(notices)) announce(el);
  else el.querySelectorAll(notices).forEach(announce);
  const target = el.matches(loaders) ? el : el.querySelector(loaders);
  if (target && loading !== target) charge(target);
}
new MutationObserver((records) => {
  if (loading && !slot.isConnected) stopLoading();
  if ((edges.size || activeNotices.size) && records.some((item) => item.removedNodes.length)) {
    for (const edge of edges.values()) {
      if (edge.target && !edge.target.isConnected) clearEdge(edge);
    }
    for (const [card, { band }] of activeNotices) {
      if (!band.isConnected) finishNotice(card);
    }
  }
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
// The design system's Toast is a plain live region. Wait until its slide
// finishes before measuring it, and leave all other status updates alone.
document.addEventListener('animationend', (event) => {
  if (event.animationName === 'toast-in' && event.target.matches('[role="status"][aria-live="polite"]')) {
    strikeEdge(event.target, 'notice');
  }
});
document.addEventListener(
  'qubit-notice',
  (e) => {
    if (e.target instanceof HTMLElement) announce(e.target);
  },
  true,
);
motion.addEventListener('change', () => {
  if (motion.matches) {
    edges.forEach(clearEdge);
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
