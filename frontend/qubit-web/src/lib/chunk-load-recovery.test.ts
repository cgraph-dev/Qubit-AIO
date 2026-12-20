import { describe, expect, it, vi } from "vitest";
import {
  type ChunkLoadRecoveryDeps,
  entryFromIndexHtml,
  reloadForChunkLoadError,
  startChunkLoadRecovery,
} from "./chunk-load-recovery";

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}

const staleChunk = () =>
  new Error("Failed to fetch dynamically imported module: http://127.0.0.1:8890/assets/ConfigPage-D09a41f-.js");

const entry = (build: string) => `http://127.0.0.1:8890/assets/index-${build}.js`;

function builds(running: string, published: string | null, extra: ChunkLoadRecoveryDeps = {}) {
  const reload = vi.fn();
  const deps = {
    storage: memoryStorage(),
    reload,
    online: () => true,
    runningEntry: () => entry(running),
    publishedEntry: vi.fn(async () => (published ? entry(published) : null)),
    ...extra,
  };
  return { deps, reload };
}

describe("reloadForChunkLoadError", () => {
  it("reloads once per running build and suppresses a repeat", async () => {
    const { deps, reload } = builds("A", "B");
    expect(await reloadForChunkLoadError(staleChunk(), deps)).toBe(true);
    expect(await reloadForChunkLoadError(staleChunk(), deps)).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("ignores plugin bundles, ordinary errors, and missing storage", async () => {
    const { deps, reload } = builds("A", "B");
    const plugin = new Error(
      "Failed to fetch dynamically imported module: http://127.0.0.1:8890/dashboard-plugins/kanban/dist/index.js",
    );
    expect(await reloadForChunkLoadError(plugin, { ...deps, storage: memoryStorage() })).toBe(false);
    expect(await reloadForChunkLoadError(new Error("boom"), { ...deps, storage: memoryStorage() })).toBe(false);
    expect(await reloadForChunkLoadError(staleChunk(), { ...deps, storage: null })).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });

  it("does not reload when the build did not change or is offline", async () => {
    const same = builds("A", "A");
    expect(await reloadForChunkLoadError(staleChunk(), same.deps)).toBe(false);
    const offline = builds("A", "B", { online: () => false });
    expect(await reloadForChunkLoadError(staleChunk(), offline.deps)).toBe(false);
    expect(offline.deps.publishedEntry).not.toHaveBeenCalled();
  });

  it("recovers again when a later build lands (A -> B -> C) without looping", async () => {
    const storage = memoryStorage();
    const onA = builds("A", "B", { storage });
    expect(await reloadForChunkLoadError(staleChunk(), onA.deps)).toBe(true);
    const onB = builds("B", "C", { storage });
    expect(await reloadForChunkLoadError(staleChunk(), onB.deps)).toBe(true);
    expect(await reloadForChunkLoadError(staleChunk(), onB.deps)).toBe(false);
    expect(onA.reload).toHaveBeenCalledTimes(1);
    expect(onB.reload).toHaveBeenCalledTimes(1);
  });

  it("does not loop when the reload lands on the same build again", async () => {
    const storage = memoryStorage();
    expect(await reloadForChunkLoadError(staleChunk(), builds("A", "B", { storage }).deps)).toBe(true);
    const again = builds("A", "B", { storage });
    expect(await reloadForChunkLoadError(staleChunk(), again.deps)).toBe(false);
    expect(again.reload).not.toHaveBeenCalled();
  });

  it("starts one reload for concurrent failures on the same build", async () => {
    const { deps, reload } = builds("A", "B");
    const results = await Promise.all([
      reloadForChunkLoadError(staleChunk(), deps),
      reloadForChunkLoadError(staleChunk(), deps),
    ]);
    expect(results.filter(Boolean)).toHaveLength(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });
});

describe("entryFromIndexHtml", () => {
  it("resolves the built module entry, base path included", () => {
    const html =
      '<script>window.__QUBIT_SESSION_TOKEN__="t";</script>' +
      '<script type="module" crossorigin src="/qubit/assets/index-Bx1.js"></script>';
    expect(entryFromIndexHtml(html, "https://host/qubit/sessions")).toBe(
      "https://host/qubit/assets/index-Bx1.js",
    );
    expect(entryFromIndexHtml("<p>gateway error</p>", "https://host/")).toBeNull();
  });
});

describe("startChunkLoadRecovery", () => {
  function preloadError(payload: unknown) {
    return Object.assign(new Event("vite:preloadError"), { payload });
  }

  it("turns vite:preloadError into one reload and covers CSS/Safari/Firefox", async () => {
    for (const message of [
      "Unable to preload CSS for /assets/ConfigPage-D09a41f-.css",
      "Importing a module script failed.",
      "error loading dynamically imported module: http://127.0.0.1:8890/assets/ConfigPage-D09a41f-.js",
    ]) {
      const target = new EventTarget();
      const { deps, reload } = builds("A", "B");
      startChunkLoadRecovery(target as unknown as Window, deps);
      target.dispatchEvent(preloadError(new Error(message)));
      await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    }
  });

  it("never reloads when session storage throws", async () => {
    const target = new EventTarget();
    const throwing = {
      getItem: () => {
        throw new DOMException("denied", "SecurityError");
      },
      setItem: () => {
        throw new DOMException("denied", "SecurityError");
      },
    };
    const { deps, reload } = builds("A", "B", { storage: throwing });
    startChunkLoadRecovery(target as unknown as Window, deps);
    target.dispatchEvent(preloadError(staleChunk()));
    await new Promise((r) => setTimeout(r, 0));
    expect(reload).not.toHaveBeenCalled();
  });
});
