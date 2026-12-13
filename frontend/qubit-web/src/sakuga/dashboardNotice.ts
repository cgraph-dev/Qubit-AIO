import { showSakugaToast as fallback } from '@qubit/shared/sakuga';

let dismissCurrent: (() => void) | undefined;

// Keep the shared one-message contract. The arcade observer attaches the Aura
// animation inside this card. A second fixed overlay would cover wrapped text.
export function showSakugaToast(message: string, options: NonNullable<Parameters<typeof fallback>[1]> = {}) {
  dismissCurrent?.();
  if (typeof document === 'undefined' || !globalThis.customElements?.get('aura-toast')) {
    return fallback(message, options);
  }
  const card = document.createElement('div');
  card.className = 'qsk-notice';
  card.dataset.position = options.position ?? 'bottom-left';
  const text = document.createElement('span');
  text.setAttribute('role', 'status');
  text.textContent = message;
  const close = document.createElement('button');
  close.type = 'button';
  close.setAttribute('aria-label', 'Dismiss notification');
  close.textContent = '×';
  card.append(text, close);

  let timer: number;
  const pause = () => window.clearTimeout(timer);
  const dismiss = () => {
    pause();
    card.remove();
    if (dismissCurrent === dismiss) dismissCurrent = undefined;
  };
  const resume = () => {
    pause();
    if (!card.matches(':hover, :focus-within')) {
      // The upstream toast duration option is in seconds.
      timer = window.setTimeout(dismiss, (options.duration || 5) * 1000);
    }
  };
  close.onclick = dismiss;
  card.onmouseenter = close.onfocus = pause;
  card.onmouseleave = close.onblur = resume;
  dismissCurrent = dismiss;
  document.body.append(card);
  resume();
}
