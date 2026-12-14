/**
 * Reusable dialog focus management.
 *
 * A modal is only modal for keyboard and assistive-tech users when focus
 * cannot escape it. Radix-based dialogs get this from the primitive; the
 * dashboard also has hand-rolled dialogs (Profiles, Models, Webhooks, Cron,
 * MCP, Channels and the shared ConfirmDialog), so they share the same small
 * trap here instead of each re-implementing Tab handling.
 */

export const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled]):not([type=\"hidden\"])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex=\"-1\"])",
  "[contenteditable=\"true\"]",
].join(",");

// A Sakuga host participates in layout, but the tab stop is the native
// control inside it. Include the hosts in document order without giving
// them another tab stop or walking decorative canvases.
const CANDIDATES = [
  FOCUSABLE_SELECTOR,
  "sakuga-button", "sakuga-input", "sakuga-textarea", "sakuga-select",
  "sakuga-checkbox", "sakuga-toggle", "sakuga-slider", "sakuga-radio",
  "sakuga-tabs", "sakuga-rating", "sakuga-time", "sakuga-date",
].join(",");

function* tabStops(root: HTMLElement | ShadowRoot): Generator<HTMLElement> {
  for (const el of root.querySelectorAll<HTMLElement>(CANDIDATES)) {
    if (el.closest('[hidden],[inert],[aria-hidden="true"]') || el.matches(":disabled,[disabled]")) continue;
    if (el.shadowRoot) {
      yield* tabStops(el.shadowRoot);
    } else if (el.matches(FOCUSABLE_SELECTOR) && !el.matches('[tabindex^="-"]')) {
      yield el;
    }
  }
}

export function focusableElements(
  container: HTMLElement | null | undefined,
): HTMLElement[] {
  return container ? Array.from(tabStops(container)) : [];
}

export function focusedControl(host: HTMLElement | null): HTMLElement | null {
  let target = host;
  while (target?.shadowRoot?.activeElement instanceof HTMLElement) {
    target = target.shadowRoot.activeElement;
  }
  return target;
}

export function focusTarget(el: HTMLElement | null): HTMLElement | null {
  if (!el || el.closest('[hidden],[inert],[aria-hidden="true"]') || el.matches(":disabled,[disabled]")) return null;
  return el.shadowRoot ? tabStops(el.shadowRoot).next().value ?? null : el;
}

/** First tabbable element, or the container itself when it has none. */
export function firstFocusable(
  container: HTMLElement | null | undefined,
): HTMLElement | null {
  if (!container) return null;
  return tabStops(container).next().value ?? container;
}

/**
 * Wrap Tab / Shift+Tab inside `container`.
 *
 * Returns true when the event was handled. Focus that has already escaped the
 * container is pulled back to the first/last element instead of being allowed
 * to wander through the page behind the modal.
 */
export function trapTabKey(
  container: HTMLElement | null | undefined,
  event: Pick<KeyboardEvent, "key" | "shiftKey" | "preventDefault">,
  active: HTMLElement | null = typeof document === "undefined"
    ? null
    : (document.activeElement as HTMLElement | null),
): boolean {
  if (event.key !== "Tab" || !container) return false;

  const focusable = focusableElements(container);
  if (focusable.length === 0) {
    event.preventDefault();
    container.focus?.();
    return true;
  }

  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const current = focusedControl(active);
  const inside = current && (container.contains(active) || focusable.includes(current));

  if (!inside) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
    return true;
  }

  if (event.shiftKey && current === first) {
    event.preventDefault();
    last.focus();
    return true;
  }

  if (!event.shiftKey && current === last) {
    event.preventDefault();
    first.focus();
    return true;
  }

  return false;
}
