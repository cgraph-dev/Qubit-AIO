// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { typeIntoSakuga, waitForSakuga } from "@qubit/shared/sakuga";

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

async function setInput(label: string, value: string) {
  const el = document.querySelector(`input[aria-label="${label}"], sakuga-input[aria-label="${label}"]`);
  if (!el) throw new Error(`input not rendered: ${label}`);
  await waitForSakuga(el);
  typeIntoSakuga(el, value);
}

async function renderPage() {
  const { default: WorktreesPage } = await import("./WorktreesPage");
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<WorktreesPage />);
  });
}

beforeEach(() => {
  apiMocks.fetchJSON.mockReset();
  apiMocks.fetchJSON.mockImplementation(async (url: string) => {
    if (url === "/api/git/worktrees") {
      return {
        root: "/repo",
        worktrees: [{ path: "/repo", branch: "main", isMain: true }, { path: "/repo/wt1", branch: "b1" }],
      };
    }
    // Branches come back as OBJECTS from /api/git/branches (verified live:
    // `{name, checkedOut, isDefault, isRemote, worktreePath}`), not bare
    // strings — the old `["main","b1"]` mock encoded the very mismatch that
    // made the page render an object as a React child (React #31).
    if (url === "/api/git/branches") {
      return {
        branches: [
          { name: "main", isDefault: true },
          { name: "b1", checkedOut: true, worktreePath: "/repo/wt1" },
        ],
      };
    }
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

describe("WorktreesPage", () => {
  it("labels restore and prune with their honest typed codes", async () => {
    await renderPage();
    await waitFor(() => document.querySelector('[data-testid="worktrees-page"]') !== null);
    const body = document.querySelector('[data-testid="worktrees-page"]')?.textContent ?? "";
    expect(body).toMatch("WORKTREES_RESTORE_LOCAL_READD");
    expect(body).toMatch("WORKTREES_GC_LOCAL_PRUNE");
    expect(body).toMatch("SAFE_EQUIVALENT");
    expect(body).toMatch("never presented as an upstream snapshot restore");
  });

  it("lists worktrees and branches from the reused read routes", async () => {
    await renderPage();
    await waitFor(() => document.querySelector('[aria-label="worktree-remove-/repo/wt1"]') !== null);
    const list = document.querySelector('[aria-label="worktree-list"]')?.textContent ?? "";
    expect(list).toMatch("/repo/wt1");
    const mainRemove = document.querySelector('[aria-label="worktree-remove-/repo"]');
    expect(mainRemove?.hasAttribute("disabled")).toBe(true);
    const branches = document.querySelector('[aria-label="worktree-branches"]')?.textContent ?? "";
    expect(branches).toMatch("main");
  });

  it.each(["result", "error"])("ignores an older worktree refresh %s", async (late) => {
    const snapshot = (name: string) => ({
      root: "/repo",
      worktrees: [{ path: `/repo/${name}`, branch: name }],
    });
    const reads: { resolve: (value: ReturnType<typeof snapshot>) => void; reject: (error: Error) => void }[] = [];
    apiMocks.fetchJSON.mockImplementation(async (url: string) => {
      if (url === "/api/git/worktrees") {
        return new Promise<ReturnType<typeof snapshot>>((resolve, reject) => reads.push({ resolve, reject }));
      }
      if (url === "/api/git/branches") return { branches: [{ name: `branch-${reads.length}` }] };
      throw new Error(`unexpected GET: ${url}`);
    });

    await renderPage();
    await act(async () => click("worktrees-refresh"));
    expect(reads).toHaveLength(2);
    await act(async () => reads[1].resolve(snapshot("latest")));
    await act(async () => {
      if (late === "result") reads[0].resolve(snapshot("stale"));
      else reads[0].reject(new Error("superseded worktree request failed"));
    });

    const list = document.querySelector('[aria-label="worktree-list"]')?.textContent;
    const branches = document.querySelector('[aria-label="worktree-branches"]')?.textContent;
    expect(list).toContain("/repo/latest");
    expect(list).not.toContain("/repo/stale");
    expect(branches).toContain("branch-2");
    expect(branches).not.toContain("branch-1");
    expect(document.querySelector('[aria-label="op-error"]')).toBeNull();
  });

  it("stages create behind confirm, then settles", async () => {
    apiMocks.fetchJSON.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/git/worktrees") {
        return { root: "/repo", worktrees: [] as unknown[] };
      }
      if (url === "/api/git/branches") return { branches: ["main"] };
      if (url === "/api/qubit/worktrees/create") {
        expect(init?.method).toBe("POST");
        expect(JSON.parse(String(init?.body))).toEqual({ name: "wt2", branch: "b2", repoRoot: "/repo" });
        throw new ConfirmRequiredError("confirm create", "stage-create-1", async () => ({
          ok: true,
          path: "/repo/wt2",
        }));
      }
      throw new Error(`unexpected: ${url}`);
    });
    await renderPage();
    await waitFor(() => document.querySelector('[aria-label="worktree-create-submit"]') !== null);
    await act(async () => {
      await setInput("worktree-new-name", "wt2");
      await setInput("worktree-new-branch", "b2");
    });
    await act(async () => {
      click("worktree-create-submit");
    });
    await waitFor(() => document.querySelector('[aria-label="staged-op-confirm"]') !== null);
    expect(document.querySelector('[aria-label="op-result"]')).toBeNull();
    await act(async () => {
      click("confirm-staged-op");
    });
    await waitFor(() => document.querySelector('[aria-label="op-result"]') !== null);
    expect(document.querySelector('[aria-label="op-result"]')?.textContent).toMatch("/repo/wt2");
  });

  it("re-adds a missing worktree by name on an existing branch only after confirmation", async () => {
    apiMocks.fetchJSON.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/git/worktrees") return { root: "/repo", worktrees: [] };
      if (url === "/api/git/branches") return { branches: [{ name: "existing" }] };
      if (url === "/api/qubit/worktrees/restore") {
        expect(JSON.parse(String(init?.body))).toEqual({
          name: "restored",
          branch: "existing",
          repoRoot: "/repo",
        });
        throw new ConfirmRequiredError("confirm restore", "stage-restore-1", async () => ({
          state: "OK",
          code: "WORKTREES_RESTORE_LOCAL_READD",
          path: "/repo/.worktrees/restored",
        }));
      }
      throw new Error(`unexpected GET: ${url}`);
    });
    await renderPage();
    await act(async () => {
      await setInput("worktree-new-name", "restored");
      await setInput("worktree-new-branch", "existing");
      click("worktree-restore-submit");
    });
    const stagedDialog = () => document.querySelector('[aria-label="staged-op-confirm"]');
    await waitFor(() => stagedDialog() !== null);
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
    });
    expect(stagedDialog()).toBeNull();
    expect(apiMocks.fetchJSON.mock.calls.some(([url]) => url === "/api/qubit/worktrees/restore")).toBe(false);
    await act(async () => { click("worktree-restore-submit"); });
    await act(async () => { click("confirm-staged-op"); });
    await waitFor(() => document.querySelector('[aria-label="op-result"]') !== null);
    expect(document.querySelector('[aria-label="op-result"]')?.textContent).toContain("WORKTREES_RESTORE_LOCAL_READD");
  });

  it("stages prune behind confirm, then settles", async () => {
    apiMocks.fetchJSON.mockImplementation(async (url: string) => {
      if (url === "/api/git/worktrees") {
        return { worktrees: [] as unknown[] };
      }
      if (url === "/api/git/branches") return { branches: ["main"] };
      if (url === "/api/qubit/worktrees/prune") {
        throw new ConfirmRequiredError("confirm prune", "stage-prune-1", async () => ({
          ok: true,
          pruned: 2,
        }));
      }
      throw new Error(`unexpected: ${url}`);
    });
    await renderPage();
    await waitFor(() => document.querySelector('[aria-label="worktree-prune-submit"]') !== null);
    await act(async () => {
      click("worktree-prune-submit");
    });
    await waitFor(() => document.querySelector('[aria-label="staged-op-confirm"]') !== null);
    await act(async () => {
      click("confirm-staged-op");
    });
    await waitFor(() => document.querySelector('[aria-label="op-result"]') !== null);
    expect(
      apiMocks.fetchJSON.mock.calls.some((c) => String(c[0]) === "/api/qubit/worktrees/prune"),
    ).toBe(true);
  });
});
