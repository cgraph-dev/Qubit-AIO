// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import OfficeLauncherPage from "./OfficeLauncherPage";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("aborts stalled checks and keeps the new target when an old response arrives late", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  let resolve!: (value: Response) => void;
  const pending = new Promise<Response>((done) => { resolve = done; });
  const result = (url: string) => Response.json({ state: "running", url });
  const fetcher = vi.fn().mockReturnValueOnce(pending)
    .mockResolvedValueOnce(result("https://example.org/"))
    .mockResolvedValueOnce(result("http://localhost:4747/"));
  vi.stubGlobal("fetch", fetcher);
  const el = document.body.appendChild(document.createElement("div"));
  const root = createRoot(el);
  try {
    await act(async () => root.render(<OfficeLauncherPage />));
    await act(async () => { vi.advanceTimersByTime(5000); });
    expect(fetcher.mock.calls[0][1].signal.aborted).toBe(true);
    for (let attempt = 0; attempt < 2; attempt++) {
      expect(el.querySelector("a[target=_blank]")).toBeNull();
      const retry = Array.from(el.querySelectorAll("button")).find(b => b.textContent === "Retry")!;
      retry.focus();
      await act(async () => retry.click());
    }
    await act(async () => resolve(result("http://localhost:1234/")));
    const link = el.querySelector("a[target=_blank]");
    expect(link?.getAttribute("href")).toBe("http://localhost:4747/");
    expect(document.activeElement).toBe(link);
  } finally {
    await act(async () => root.unmount());
    el.remove();
  }
});

it.each([true, false])("starts once and polls until healthy, popup allowed %s", async (allowed) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  const url = "http://127.0.0.1:4747/";
  const response = (state: string, busy = false) => Response.json({ url, state, busy });
  const fetcher = vi.fn().mockResolvedValueOnce(response("stopped"))
    .mockResolvedValueOnce(response("stopped", true)).mockResolvedValueOnce(response("running"));
  vi.stubGlobal("fetch", fetcher);
  const replace = vi.fn();
  vi.stubGlobal("open", () => allowed ? { document: { body: {} }, location: { replace } } : null);
  const el = document.body.appendChild(document.createElement("div"));
  const root = createRoot(el);
  try {
    await act(async () => root.render(<OfficeLauncherPage />));
    const btn = el.querySelector<HTMLButtonElement>("button.btn--primary")!;
    await act(async () => btn.click());
    expect(btn.disabled).toBe(true);
    expect(fetcher.mock.calls[1][1].method).toBe("POST");
    await act(async () => { vi.advanceTimersByTime(1200); });
    expect(fetcher.mock.calls[2][1].method).toBeUndefined();
    expect(el.querySelector("a")?.href).toBe(url);
    expect(replace).toHaveBeenCalledTimes(allowed ? 1 : 0);
  } finally {
    await act(async () => root.unmount());
    el.remove();
  }
});
