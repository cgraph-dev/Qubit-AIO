// @vitest-environment jsdom
/**
 * /files drift — the empty-root reason must be surfaced (never a perpetual
 * "Loading"), and the listing response `detail` is the actionable operator
 * message ("register a project folder").
 */
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { typeIntoSakuga } from "@qubit/shared/sakuga";

const apiMocks = vi.hoisted(() => ({
  listFiles: vi.fn(),
  readFile: vi.fn(),
  uploadFile: vi.fn(),
  createDirectory: vi.fn(),
  deleteFile: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: apiMocks };
});
vi.mock("@/plugins", () => ({ PluginSlot: () => null }));
vi.mock("@/contexts/usePageHeader", () => ({
  usePageHeader: () => ({ setAfterTitle: vi.fn(), setEnd: vi.fn() }),
}));

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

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

async function renderFiles() {
  const [{ default: FilesPage }, { I18nProvider }] = await Promise.all([
    import("./FilesPage"),
    import("@/i18n"),
  ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  const ui: ReactNode = (
    <I18nProvider>
      <MemoryRouter initialEntries={["/files"]}>
        <FilesPage />
      </MemoryRouter>
    </I18nProvider>
  );
  await act(async () => root.render(ui));
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.listFiles.mockResolvedValue({
    ok: true,
    root: null,
    path: "",
    locked_root: null,
    can_change_path: false,
    entries: [],
    detail:
      "no active project folder; register one with `qubit project add-folder`",
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("FilesPage empty-root reason", () => {
  it("surfaces the actionable API detail instead of a perpetual Loading", async () => {
    await renderFiles();
    await waitFor(() => container.textContent?.includes("project") === true);
    expect(container.textContent).toContain("no active project folder");
    expect(container.textContent).not.toContain("Loading");
  });
});

describe("FilesPage folder confirmation", () => {
  it("closes the editor while confirmation is pending and restores the draft on decline", async () => {
    const { ConfirmRequiredError } = await import("@/lib/api");
    const settle = vi.fn();
    const cancel = vi.fn(async () => Response.json({ state: "CANCELLED", ok: true }));
    vi.stubGlobal("fetch", cancel);
    apiMocks.listFiles.mockResolvedValue({
      ok: true, root: "/repo", path: "/repo", locked_root: "/repo", entries: [],
    });
    apiMocks.createDirectory.mockRejectedValueOnce(
      new ConfirmRequiredError("Confirm the folder creation.", "folder-stage", settle),
    );
    await renderFiles();
    const create = [...container.querySelectorAll<HTMLElement>("sakuga-button, button")].find(
      (button) => button.textContent?.trim() === "Create",
    );
    expect(create).toBeDefined();
    await act(async () => { create?.click(); });
    const input = () => document.querySelector<HTMLElement>('sakuga-input[aria-label="Folder name"]');
    await waitFor(() => input() !== null);
    await act(async () => { typeIntoSakuga(input(), "audit-folder"); });
    const edit = input()?.closest('[role="dialog"]');
    const submit = [...(edit?.querySelectorAll<HTMLElement>("sakuga-button, button") ?? [])].find(
      (button) => button.textContent?.trim() === "Create",
    );
    expect(submit).toBeDefined();
    await act(async () => { submit?.click(); });
    const confirmation = () => document.querySelector("[data-confirm-backdrop]");
    await waitFor(() => confirmation() !== null);
    await waitFor(() => input() === null);
    const decline = confirmation()?.querySelector<HTMLElement>(".qm-confirm-dialog__cancel");
    await act(async () => { decline?.click(); });
    await waitFor(() => input()?.getAttribute("value") === "audit-folder");
    expect(confirmation()).toBeNull();
    expect(settle).not.toHaveBeenCalled();
    expect(cancel).toHaveBeenCalledExactlyOnceWith(
      expect.stringContaining("/api/ops/cancel"),
      expect.objectContaining({ body: JSON.stringify({ confirmation_id: "folder-stage" }) }),
    );
    expect(apiMocks.createDirectory).toHaveBeenCalledExactlyOnceWith("/repo/audit-folder");
  });
});

describe("FilesPage root-level download path resolution", () => {
  it("resolves an entry with an empty path from the listing directory + name", async () => {
    apiMocks.listFiles.mockResolvedValue({
      ok: true,
      root: "/repo",
      path: "/repo",
      locked_root: "/repo",
      can_change_path: false,
      entries: [
        {
          name: "AGENTS.md",
          path: "",
          is_directory: false,
          size: 10,
          mtime: 0,
          mime_type: null,
        },
      ],
    });
    apiMocks.readFile.mockResolvedValue({
      name: "AGENTS.md",
      data_url: "data:text/plain;base64,QQ==",
    });

    await renderFiles();
    await waitFor(() => container.textContent?.includes("AGENTS.md") === true);

    const download = container.querySelector<HTMLElement>(
      '[aria-label="Download AGENTS.md"]',
    );
    expect(download).not.toBeNull();
    await act(async () => {
      download?.click();
      await new Promise((resolve) => setTimeout(resolve, 20));
    });

    await waitFor(() => apiMocks.readFile.mock.calls.length > 0);
    expect(apiMocks.readFile).toHaveBeenCalledWith("/repo/AGENTS.md");
  });
});

describe("FilesPage batch upload", () => {
  it("refreshes saved files when the next upload is declined", async () => {
    const { ConfirmRequiredError } = await import("@/lib/api");
    const settle = vi.fn();
    const cancel = vi.fn(async () => Response.json({ state: "CANCELLED", ok: true }));
    vi.stubGlobal("fetch", cancel);
    const listing = { ok: true, root: "/repo", path: "/repo", entries: [] };
    const saved = {
      name: "first.bin", path: "/repo/first.bin", is_directory: false, size: 1, mtime: 0,
    };
    apiMocks.listFiles.mockResolvedValue(listing);
    apiMocks.uploadFile
      .mockImplementationOnce(async () => {
        apiMocks.listFiles.mockResolvedValue({ ...listing, entries: [saved] });
      })
      .mockRejectedValueOnce(new ConfirmRequiredError("Confirm second upload", "second", settle));
    await renderFiles();
    await waitFor(() => container.textContent?.includes("Drop files here") === true);
    const dropZone = container.querySelector('[aria-label="Upload files"]')!.parentElement!;
    const drop = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(drop, "dataTransfer", {
      value: { files: [new File(["a"], "first.bin"), new File(["b"], "second.bin")] },
    });
    await act(async () => { dropZone.dispatchEvent(drop); });
    const decline = () => document.querySelector<HTMLElement>(".qm-confirm-dialog__cancel");
    await waitFor(() => decline() !== null);
    await act(async () => { decline()?.click(); });

    await waitFor(() => container.querySelector('[aria-label="Download first.bin"]') !== null);
    expect(container.querySelector('[aria-label="Download second.bin"]')).toBeNull();
    expect(document.body.textContent).toContain("1 of 2 files uploaded. Upload cancelled");
    expect(settle).not.toHaveBeenCalled();
    expect(cancel).toHaveBeenCalledExactlyOnceWith(
      expect.stringContaining("/api/ops/cancel"),
      expect.objectContaining({ body: JSON.stringify({ confirmation_id: "second" }) }),
    );
  });
});

describe("FilesPage path navigation", () => {
  it("shows the editable path + Go even when the listing is locked to a project", async () => {
    apiMocks.listFiles.mockResolvedValue({
      ok: true,
      root: "/repo",
      path: "/repo",
      locked_root: "/repo",
      can_change_path: false,
      entries: [],
    });

    await renderFiles();
    await waitFor(() => container.querySelector('sakuga-input[aria-label="Path"]') !== null);

    const input = container.querySelector<HTMLElement>(
      'sakuga-input[aria-label="Path"]',
    )!;
    const form = input.closest("form")!;
    await act(async () => typeIntoSakuga(input, "/repo/docs"));
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });

    await waitFor(() =>
      apiMocks.listFiles.mock.calls.some((call) => call[0] === "/repo/docs"),
    );
    expect(
      Array.from(container.querySelectorAll("button, sakuga-button")).some(
        (button) => button.textContent?.trim().includes("Go"),
      ),
    ).toBe(true);
  });
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("FilesPage request ordering", () => {
  it("aborts the previous listing and ignores its late response", async () => {
    const initial = deferred<Record<string, unknown>>();
    const firstNav = deferred<Record<string, unknown>>();
    const secondNav = deferred<Record<string, unknown>>();
    const secondPayload = {
      ok: true,
      root: "/repo",
      path: "/repo/other",
      locked_root: "/repo",
      can_change_path: false,
      entries: [
        {
          name: "second.txt",
          path: "/repo/other/second.txt",
          is_directory: false,
          size: 1,
          mtime: 0,
          mime_type: null,
        },
      ],
    };
    apiMocks.listFiles
      .mockImplementationOnce(() => initial.promise)
      .mockImplementationOnce(() => firstNav.promise)
      .mockImplementationOnce(() => secondNav.promise)
      // The listing's own `setCurrentPath` schedules a refresh effect; keep
      // it on the same view so the assertion measures the stale-response
      // guard rather than that follow-up.
      .mockResolvedValue(secondPayload);

    await renderFiles();
    const input = container.querySelector<HTMLElement>(
      'sakuga-input[aria-label="Path"]',
    )!;
    const form = input.closest("form")!;
    const setPath = async (path: string) => {
      await act(async () => typeIntoSakuga(input, path));
      await act(async () => {
        form.dispatchEvent(
          new Event("submit", { bubbles: true, cancelable: true }),
        );
      });
    };

    await setPath("/repo/docs");
    await waitFor(() => apiMocks.listFiles.mock.calls.length >= 2);
    const firstSignal = apiMocks.listFiles.mock.calls[1][1] as AbortSignal;

    await setPath("/repo/other");
    await waitFor(() => apiMocks.listFiles.mock.calls.length >= 3);
    expect(firstSignal.aborted).toBe(true);

    await act(async () => {
      secondNav.resolve(secondPayload);
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    await waitFor(() => container.textContent?.includes("second.txt") === true);

    // The stale response arrives last; it must not replace the newer view.
    await act(async () => {
      firstNav.resolve({
        ok: true,
        root: "/repo",
        path: "/repo/docs",
        locked_root: "/repo",
        can_change_path: false,
        entries: [
          {
            name: "first.txt",
            path: "/repo/docs/first.txt",
            is_directory: false,
            size: 1,
            mtime: 0,
            mime_type: null,
          },
        ],
      });
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(container.textContent).toContain("second.txt");
    expect(container.textContent).not.toContain("first.txt");
  });

  it("announces a listing failure in a live alert region", async () => {
    apiMocks.listFiles.mockRejectedValue(new Error("permission denied"));
    await renderFiles();
    await waitFor(() => container.querySelector('[role="alert"]') !== null);
    const alert = container.querySelector('[role="alert"]')!;
    expect(alert.getAttribute("aria-live")).toBe("assertive");
    expect(alert.textContent?.trim().length).toBeGreaterThan(0);
  });
});
