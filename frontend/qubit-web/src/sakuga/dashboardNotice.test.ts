// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { showSakugaToast } from './dashboardNotice';

customElements.define('aura-toast', class extends HTMLElement {});
afterEach(() => {
  document.querySelector<HTMLButtonElement>('.qsk-notice > button')?.click();
  vi.useRealTimers();
});

it('keeps only the latest message, renders it literally and moves to its requested corner', () => {
  showSakugaToast('one');
  showSakugaToast('<b>two</b>', { position: 'top-right' });
  const cards = document.querySelectorAll<HTMLElement>('.qsk-notice');
  expect(cards.length).toBe(1);
  expect(cards[0].dataset.position).toBe('top-right');
  expect(cards[0].querySelector('[role=status]')?.textContent).toBe('<b>two</b>');
  cards[0].querySelector('button')!.click();
  expect(cards[0].isConnected).toBe(false);
});

it('preserves duration in seconds and pauses while dismiss has focus', () => {
  vi.useFakeTimers();
  showSakugaToast('two seconds', { duration: 2 });
  const button = document.querySelector<HTMLButtonElement>('.qsk-notice > button')!;
  button.focus();
  vi.advanceTimersByTime(3100);
  expect(button.isConnected).toBe(true);
  button.blur();
  vi.advanceTimersByTime(1999);
  expect(button.isConnected).toBe(true);
  vi.advanceTimersByTime(1);
  expect(button.isConnected).toBe(false);
});
