// @vitest-environment jsdom
/**
 * /agent-workspace — read-only browse (agents.workspace.list), single-file
 * open (agents.workspace.get), run status (agent.wait). Unreadable rows render
 * disabled with their reason and never fire; create/edit/delete stays a gated
 * notice, never a dead control.
 */
import { MemoryRouter } from "react-router";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { typeIntoSakuga } from "@qubit/shared/sakuga";

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

const LIST = {
  files: [
    { path: "agent/main.py", size_bytes: 120, readable: true },
    {
      path: "agent/secret-store.bin",
      size_bytes: 88,
      readable: false,
      unreadable_reason: "Binary files cannot be opened from the dashboard.",
    },
  ],
  authority: "read-only agent workspace roster",
};

function jsonResponse(body: unknown) {
  return {
    ok: true,
    status: 200,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

const fetchCalls: string[] = [];
function stubFetch(
  impl: (url: string, init?: RequestInit) => unknown,
) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      fetchCalls.push(String(url));
      return impl(url, init);
    }),
  );
}

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) {
      throw new Error("waitFor: condition never became true");
    }
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

async function renderPage(ui: ReactNode) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(ui));
}

async function renderWorkspacePage() {
  const { default: AgentWorkspacePage } = await import("./AgentWorkspacePage");
  await renderPage(<MemoryRouter><AgentWorkspacePage /></MemoryRouter>);
  await waitFor(() =>
    Boolean(container.querySelector('[aria-label="Workspace files"]')),
  );
}

beforeEach(() => {
  fetchCalls.length = 0;
  stubFetch((url) => {
    if (url.includes("/agent-workspace/get")) {
      return jsonResponse({ file: { path: "agent/main.py", content: "print('ok')\n" } });
    }
    if (url.includes("/agent-workspace/run-status")) {
      return jsonResponse({ runId: "run-1", state: "OK", task: { state: "done", detail: "exit 0" } });
    }
    return jsonResponse(LIST);
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("AgentWorkspacePage browse (agents.workspace.list/get)", () => {
  it("renders the workspace roster", async () => {
    await renderWorkspacePage();
    expect(container.textContent).toContain("agent/main.py");
    expect(container.textContent).toContain("agent/secret-store.bin");
    expect(container.querySelectorAll('[aria-label="Workspace files"] li').length).toBe(2);
  });

  it("renders unreadable rows disabled with their reason and never fires", async () => {
    await renderWorkspacePage();
    const refused = container.querySelector('[data-state="refused"]');
    expect(refused).not.toBeNull();
    expect(refused?.getAttribute("aria-disabled")).toBe("true");
    expect(refused?.getAttribute("title")).toContain("Binary files");
    expect(container.textContent).toContain("Binary files cannot be opened");
    const before = fetchCalls.filter((u) => u.includes("/agent-workspace/get")).length;
    await act(async () => {
      (refused as HTMLButtonElement).click();
    });
    expect(fetchCalls.filter((u) => u.includes("/agent-workspace/get")).length).toBe(before);
  });

  it("opens a readable file and shows its content", async () => {
    await renderWorkspacePage();
    const open = container.querySelector(
      '[aria-label="Open file agent/main.py"]',
    ) as HTMLButtonElement;
    await act(async () => open.click());
    await waitFor(() => (container.textContent ?? "").includes("print('ok')"));
  });

  it("keeps the selected file when an earlier read finishes late", async () => {
    let finishFirst!: (response: ReturnType<typeof jsonResponse>) => void;
    const first = new Promise<ReturnType<typeof jsonResponse>>((resolve) => {
      finishFirst = resolve;
    });
    let firstSignal: AbortSignal | undefined;
    stubFetch((url, init) => {
      if (url.includes("/agent-workspace/get")) {
        if (url.includes("main.py")) {
          firstSignal = init?.signal ?? undefined;
          return first;
        }
        return jsonResponse({ file: { path: "agent/notes.md", content: "Current preview" } });
      }
      return jsonResponse({ ...LIST, files: [...LIST.files, { path: "agent/notes.md", readable: true }] });
    });
    await renderWorkspacePage();
    const open = async (path: string) => {
      await act(async () => container.querySelector<HTMLButtonElement>(`[aria-label="Open file ${path}"]`)!.click());
    };
    await open("agent/main.py");
    await open("agent/notes.md");
    await waitFor(() => container.querySelector("pre")?.textContent === "Current preview");
    await act(async () => finishFirst(jsonResponse({ path: "agent/main.py", content: "Stale preview", truncated: true })));
    expect(container.querySelector("pre")?.textContent).toBe("Current preview");
    expect(container.textContent).not.toContain("Truncated by the backend");
    expect(firstSignal?.aborted).toBe(true);
  });

  it("discards an in-flight preview when the refreshed roster removes its file", async () => {
    let finishPreview!: (response: ReturnType<typeof jsonResponse>) => void;
    const preview = new Promise<ReturnType<typeof jsonResponse>>((resolve) => {
      finishPreview = resolve;
    });
    let refreshed = false;
    let previewSignal: AbortSignal | undefined;
    stubFetch((url, init) => {
      if (url.includes("/agent-workspace/get")) {
        previewSignal = init?.signal ?? undefined;
        return preview;
      }
      return jsonResponse(refreshed ? { ...LIST, files: [] } : LIST);
    });
    await renderWorkspacePage();
    const open = container.querySelector<HTMLButtonElement>('[aria-label="Open file agent/main.py"]')!;
    await act(async () => open.click());
    refreshed = true;
    const refresh = container.querySelector<HTMLButtonElement>('[aria-label="Refresh workspace"]')!;
    await act(async () => refresh.click());
    await waitFor(() => container.textContent?.includes("No workspace files reported.") === true);
    await act(async () => finishPreview(jsonResponse({ path: "agent/main.py", content: "Removed preview" })));
    expect(container.querySelector("pre")).toBeNull();
    expect(previewSignal?.aborted).toBe(true);
  });

  it("checks run status (agent.wait)", async () => {
    await renderWorkspacePage();
    const runTab = container.querySelector(
      '[aria-label="Show run status panel"]',
    ) as HTMLButtonElement;
    await act(async () => runTab.click());
    const input = container.querySelector('[aria-label="Run id"]');
    await act(async () => {
      typeIntoSakuga(input, "run-1");
    });
    const check = container.querySelector(
      '[aria-label="Check run status"]',
    ) as HTMLButtonElement;
    await act(async () => check.click());
    await waitFor(() => (container.textContent ?? "").includes("run-1: done"));
  });

  it("allows a new run lookup while ignoring a delayed result for the old input", async () => {
    let finishFirst!: (response: ReturnType<typeof jsonResponse>) => void;
    const first = new Promise<ReturnType<typeof jsonResponse>>((resolve) => {
      finishFirst = resolve;
    });
    let firstSignal: AbortSignal | undefined;
    stubFetch((url, init) => {
      if (url.includes("/agent-workspace/run-status")) {
        if (url.includes("run-1")) {
          firstSignal = init?.signal ?? undefined;
          return first;
        }
        return jsonResponse({ runId: "run-2", state: "OK", task: { state: "running" } });
      }
      return jsonResponse(LIST);
    });
    await renderWorkspacePage();
    const tab = container.querySelector<HTMLButtonElement>('[aria-label="Show run status panel"]')!;
    await act(async () => tab.click());
    const input = container.querySelector('[aria-label="Run id"]');
    const check = container.querySelector<HTMLButtonElement>('[aria-label="Check run status"]')!;
    await act(async () => typeIntoSakuga(input, "run-1"));
    await act(async () => check.click());
    await act(async () => typeIntoSakuga(input, "run-2"));
    expect(check.disabled).toBe(false);
    await act(async () => check.click());
    await waitFor(() => container.textContent?.includes("run-2: running") === true);
    await act(async () => finishFirst(jsonResponse({ runId: "run-1", state: "OK", task: { state: "done" } })));
    expect(container.textContent).toContain("run-2: running");
    expect(container.textContent).not.toContain("run-1: done");
    expect(firstSignal?.aborted).toBe(true);
  });

  it("honestly gates workspace create/edit/delete", async () => {
    await renderWorkspacePage();
    const gated = container.querySelector('[data-state="gated"]');
    expect(gated).not.toBeNull();
    expect(gated?.textContent).toContain("read-only browse");
  });

  it("switches visible panels and keeps only the selected tab in the tab order", async () => {
    await renderWorkspacePage();
    const filesPanel = container.querySelector<HTMLElement>("#workspace-files-panel")!;
    const runPanel = container.querySelector<HTMLElement>("#workspace-run-panel")!;
    const filesTab = container.querySelector<HTMLElement>('[aria-label="Show workspace files panel"]')!;
    const runTab = container.querySelector<HTMLElement>('[aria-label="Show run status panel"]')!;
    const tabIndex = (host: HTMLElement) => host.shadowRoot?.querySelector("button")?.tabIndex;

    expect(filesPanel.hidden).toBe(false);
    expect(runPanel.hidden).toBe(true);
    expect(tabIndex(filesTab)).toBe(0);
    expect(tabIndex(runTab)).toBe(-1);
    await act(async () => {
      filesTab.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    });
    expect(filesPanel.hidden).toBe(true);
    expect(runPanel.hidden).toBe(false);
    expect(tabIndex(filesTab)).toBe(-1);
    expect(tabIndex(runTab)).toBe(0);
    await act(async () => filesTab.click());
    expect(filesPanel.hidden).toBe(false);
    expect(runPanel.hidden).toBe(true);
  });
});
