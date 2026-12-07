// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";

const apiMocks = vi.hoisted(() => ({ fetchJSON: vi.fn() }));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, fetchJSON: apiMocks.fetchJSON };
});

import { ConfirmRequiredError } from "@/lib/api";

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor: condition never became true");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

function click(label: string) {
  const el = document.querySelector(`button[aria-label="${label}"], sakuga-button[aria-label="${label}"]`);
  if (!el) throw new Error(`button not rendered: ${label}`);
  el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
}

async function renderPage() {
  const { default: SessionOpsPage } = await import("./SessionOpsPage");
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<SessionOpsPage />);
  });
}

beforeEach(() => {
  apiMocks.fetchJSON.mockReset();
  apiMocks.fetchJSON.mockImplementation(async (url: string) => {
    if (url.startsWith("/api/sessions")) {
      return { sessions: [{ id: "s1", title: "First" }], total: 1 };
    }
    if (url === "/api/qubit/session-ops/groups") return { groups: [] };
    throw new Error(`unexpected GET: ${url}`);
  });
});

afterEach(async () => {
  await act(async () => {
    root?.unmount();
  });
  container?.remove();
  vi.resetModules();
});

describe("SessionOpsPage", () => {
  it("states the fork / branch-switch / verify-only distinction", async () => {
    await renderPage();
    await waitFor(() => document.querySelector('[data-testid="session-ops-page"]') !== null);
    const guidance = document
      .querySelector('[aria-label="fork-versus-branch-guidance"]')
      ?.textContent;
    expect(guidance).toMatch("into a NEW session");
    expect(guidance).toMatch("restores in place");
    expect(guidance).toMatch("verify-only");
  });

  it("stages fork behind confirm, then settles with the new session", async () => {
    apiMocks.fetchJSON.mockImplementation(async (url: string) => {
      if (url.startsWith("/api/sessions")) {
        return { sessions: [{ id: "s1", title: "First" }], total: 1 };
      }
      if (url === "/api/qubit/session-ops/groups") return { groups: [] };
      if (url === "/api/qubit/session-ops/fork") {
        throw new ConfirmRequiredError("confirm fork of s1", "stage-fork-1", async () => ({
          ok: true,
          new_session: "s2",
        }));
      }
      throw new Error(`unexpected: ${url}`);
    });
    await renderPage();
    await waitFor(() => document.querySelector('[aria-label="pick-session-s1"]') !== null);
    await act(async () => {
      click("pick-session-s1");
    });
    await act(async () => {
      click("session-op-fork");
    });
    // Staged: the confirm step appears before anything settles.
    await waitFor(() => document.querySelector('[aria-label="staged-op-confirm"]') !== null);
    expect(document.querySelector('[aria-label="op-result"]')).toBeNull();
    await act(async () => {
      click("confirm-staged-op");
    });
    await waitFor(() => document.querySelector('[aria-label="op-result"]') !== null);
    expect(document.querySelector('[aria-label="op-result"]')?.textContent).toMatch("s2");
    expect(
      apiMocks.fetchJSON.mock.calls.some((c) => String(c[0]) === "/api/qubit/session-ops/fork"),
    ).toBe(true);
  });

  it("cancel leaves the op unsettled", async () => {
    await renderPage();
    await waitFor(() => document.querySelector('[aria-label="pick-session-s1"]') !== null);
    await act(async () => {
      click("pick-session-s1");
    });
    await act(async () => {
      click("session-op-compact");
    });
    await waitFor(() => document.querySelector('[aria-label="staged-op-confirm"]') !== null);
    await act(async () => {
      click("cancel-staged-op");
    });
    await waitFor(() => document.querySelector('[aria-label="staged-op-confirm"]') === null);
    expect(
      apiMocks.fetchJSON.mock.calls.some((c) =>
        String(c[0]).startsWith("/api/qubit/session-ops/compact"),
      ),
    ).toBe(false);
  });

  it("clears the goal and rewind drafts only when the selected session changes", async () => {
    apiMocks.fetchJSON.mockImplementation(async (url: string) => {
      if (url.startsWith("/api/sessions")) {
        return { sessions: [{ id: "s1" }, { id: "s2" }], total: 2 };
      }
      if (url === "/api/qubit/session-ops/groups") return { groups: [] };
      throw new Error(`unexpected GET: ${url}`);
    });
    await renderPage();
    await act(async () => click("pick-session-s1"));

    const goal = container.querySelector('[aria-label="session-goals-input"]')
      ?.shadowRoot?.querySelector("input");
    const message = container.querySelector('[aria-label="rewind-message-id"]')
      ?.shadowRoot?.querySelector("input");
    if (!goal || !message) throw new Error("Session draft fields are missing");
    await act(async () => {
      goal.value = "Complete s1's task";
      message.value = "17";
      goal.dispatchEvent(new Event("input"));
      message.dispatchEvent(new Event("input"));
    });

    await act(async () => click("pick-session-s1"));
    expect(goal.value).toBe("Complete s1's task");
    expect(message.value).toBe("17");

    await act(async () => click("pick-session-s2"));
    expect(goal.value).toBe("");
    expect(message.value).toBe("");
    expect(container.querySelector('[aria-label="session-picker-selected"]')?.textContent).toBe("s2");
  });

  it("keeps the recent sessions on a failed refresh and ignores a superseded response", async () => {
    const sessions = (id: string) => ({ sessions: [{ id }], total: 1 });
    let publishStale!: (data: ReturnType<typeof sessions>) => void;
    const stale = new Promise<ReturnType<typeof sessions>>((resolve) => {
      publishStale = resolve;
    });
    const pickerRead = vi.fn()
      .mockResolvedValueOnce(sessions("first"))
      .mockRejectedValueOnce(new Error("Service unavailable"))
      .mockReturnValueOnce(stale)
      .mockResolvedValueOnce(sessions("latest"));
    apiMocks.fetchJSON.mockImplementation(async (url: string) => {
      if (url.startsWith("/api/sessions")) return pickerRead();
      if (url === "/api/qubit/session-ops/groups") return { groups: [] };
      throw new Error(`unexpected GET: ${url}`);
    });

    await renderPage();
    await act(async () => click("session-picker-refresh"));
    expect(container.querySelector('[role="alert"]')?.textContent).toBe("Could not load recent sessions.");
    expect(container.querySelector('[aria-label="pick-session-first"]')).not.toBeNull();

    await act(async () => click("session-picker-refresh"));
    await act(async () => click("session-picker-refresh"));
    await act(async () => publishStale(sessions("stale")));
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(container.querySelector('[aria-label="pick-session-latest"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="pick-session-stale"]')).toBeNull();
  });
});
