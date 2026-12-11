// @vitest-environment jsdom
/**
 * HarnessRouterPage — console IA: index dashboard, harness detail (submit
 * switch + cancel), kits and plugins views.
 *
 * Mocks the `/api/qubit/harness/*` family at the fetch boundary (no backend
 * needed): pins that the task submit carries the switched harness id and
 * that Cancel posts the task id to `task_cancel`. View navigation is driven
 * through the sidebar like the upstream console (dashboard row, harness
 * folders, Starter Kits, Plugins).
 */
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { typeIntoSakuga } from "@qubit/shared/sakuga";

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const HARNESSES = {
  result: {
    harnesses: [
      { id: "qubit-worker", kind: "agent", backend: "agent.session", state: "ready" },
      { id: "qubit-codex", kind: "agent", backend: "codex-runtime", state: "ready" },
    ],
  },
};
const KITS = { result: { harnesses: [{ id: "qubit-starter-docs", kind: "starter-kit" }] } };
const PLUGINS = { result: { harnesses: [{ id: "qubit-plugin-kanban", kind: "plugin", state: "ready" }] } };
const TASKS = {
  result: {
    tasks: [{ id: "task-1", harness: "qubit-worker", state: "running", title: "demo" }],
  },
};

const posted: Array<{ url: string; body: Record<string, unknown> }> = [];

function jsonResponse(payload: unknown) {
  return {
    ok: true,
    status: 200,
    json: async () => payload,
    text: async () => JSON.stringify(payload),
    clone: () => ({ json: async () => payload }),
  };
}

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor: condition never became true");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

function query(sel: string): HTMLElement {
  const el = container.querySelector(sel);
  if (!el) throw new Error(`missing element ${sel}`);
  return el as HTMLElement;
}

function queryButtonText(text: string): HTMLElement {
  const found = Array.from(container.querySelectorAll<HTMLElement>("button, sakuga-button")).find(
    (b) => (b.textContent ?? "").includes(text),
  );
  if (!found) throw new Error(`missing button ${text}`);
  return found as HTMLElement;
}

async function renderPage() {
  const { default: HarnessRouterPage } = await import("./HarnessRouterPage");
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(<HarnessRouterPage /> as ReactNode));
  await waitFor(() => Boolean(container.querySelector('[data-testid="harness-router-page"]')));
  await waitFor(() => Boolean(container.querySelector('[data-testid="harness-qubit-worker"]')));
}

async function openHarness(id: string) {
  await act(async () => {
    query(`[data-testid="harness-${id}"]`).click();
  });
  await waitFor(() => Boolean(container.querySelector('[data-testid="section-submit-task"]')));
}

beforeEach(() => {
  posted.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: unknown, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body ?? "{}")) as Record<string, unknown>;
        posted.push({ url, body });
        if (url.includes("/task_submit")) return jsonResponse({ session: "task-9", turn: { ok: true } });
        if (url.includes("/task_cancel")) return jsonResponse({ state: "cancelled", cancelled: true });
        return jsonResponse({ result: {} });
      }
      if (url.includes("/starter_kits")) return jsonResponse(KITS);
      if (url.includes("/harness/plugins")) return jsonResponse(PLUGINS);
      if (url.includes("/tasks")) return jsonResponse(TASKS);
      if (url.includes("/custom_list")) return jsonResponse({ harnesses: [] });
      return jsonResponse(HARNESSES);
    }),
  );
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("HarnessRouterPage", () => {
  it("lists agent harnesses, kits, and plugins", async () => {
    await renderPage();
    expect(container.querySelector('[data-testid="harness-qubit-worker"]')).toBeTruthy();
    expect(container.querySelector('[data-testid="harness-qubit-codex"]')).toBeTruthy();
    await act(async () => {
      queryButtonText("Starter Kits").click();
    });
    await waitFor(() => Boolean(container.querySelector('[data-testid="kit-qubit-starter-docs"]')));
    await act(async () => {
      queryButtonText("Plugins").click();
    });
    await waitFor(() => Boolean(container.querySelector('[data-testid="plugin-qubit-plugin-kanban"]')));
    await act(async () => {
      queryButtonText("Dashboard").click();
    });
    await waitFor(() => Boolean(container.querySelector('[data-testid="harness-qubit-worker"]')));
    await openHarness("qubit-worker");
    expect(container.querySelector('[data-testid="task-task-1"]')).toBeTruthy();
  });

  it("submits with the switched harness", async () => {
    await renderPage();
    await openHarness("qubit-worker");
    const prompt = query('[data-testid="harness-task-prompt"]') as HTMLInputElement;
    await act(async () => {
      prompt.focus();
    });
    await act(async () => {
      typeIntoSakuga(prompt, "summarize the inbox");
    });
    const selectWrap = query('[data-testid="harness-switch"]');
    const trigger = selectWrap.querySelector('button[role="combobox"]') as HTMLElement;
    await act(async () => trigger.click());
    const radio = selectWrap.querySelector("sakuga-radio");
    if (!radio) throw new Error("harness select radio missing");
    const choices = [...(radio.shadowRoot?.querySelectorAll<HTMLLabelElement>("label") ?? [])];
    const codex = choices.find((choice) => choice.textContent?.includes("qubit-codex"));
    if (!codex) throw new Error("Codex harness option missing");
    await act(async () => codex.click());
    await act(async () => {
      query('[data-testid="harness-submit"]').click();
    });
    await waitFor(() => posted.some((p) => p.url.includes("/task_submit")));
    const submit = posted.find((p) => p.url.includes("/task_submit"));
    expect(submit?.body.harness).toBe("qubit-codex");
    expect(String(submit?.body.prompt)).toContain("summarize the inbox");
    await waitFor(() => Boolean(container.querySelector('[data-testid="harness-notice"]')));
  });

  it("cancels a task by id", async () => {
    await renderPage();
    await openHarness("qubit-worker");
    await act(async () => {
      query('[data-testid="cancel-task-1"]').click();
    });
    await waitFor(() => posted.some((p) => p.url.includes("/task_cancel")));
    const cancel = posted.find((p) => p.url.includes("/task_cancel"));
    expect(cancel?.body.taskId).toBe("task-1");
    await waitFor(() => Boolean(container.querySelector('[data-testid="harness-notice"]')));
  });
});
