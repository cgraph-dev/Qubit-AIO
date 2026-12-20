// A tab opened before a rebuild still references the old hashed chunks; the
// rebuild deleted them, so the first lazy page it opens 404s and React
// unmounts the whole app (blank page). A reload picks up the new index.html.
//
// Reload only when a fresh index.html names a different entry than the one
// running. Each build reloads at most once per tab session: a reload that
// lands on the same build again keeps the error visible instead of looping.

const RELOADED_FROM_KEY = "qubit.chunkLoadReloadedFrom";

const CHUNK_LOAD_ERROR = new RegExp(
  "^(Unable to preload CSS for |Failed to fetch dynamically imported module|" +
    "error loading dynamically imported module|Importing a module script failed)",
);

const ENTRY_SCRIPT = /<script\b[^>]*\btype=["']module["'][^>]*\bsrc=["']([^"']+)["']/i;

type ReloadStorage = Pick<Storage, "getItem" | "setItem">;

export interface ChunkLoadRecoveryDeps {
  storage?: ReloadStorage | null;
  reload?: () => void;
  runningEntry?: () => string | null;
  publishedEntry?: () => Promise<string | null>;
  online?: () => boolean;
}

export function isChunkLoadError(error: unknown): boolean {
  if (!(error instanceof Error) || !CHUNK_LOAD_ERROR.test(error.message)) return false;
  const url = /https?:\/\/\S+|\/\S+/.exec(error.message)?.[0];
  return !url || url.includes("/assets/");
}

export function entryFromIndexHtml(html: string, base: string): string | null {
  const src = ENTRY_SCRIPT.exec(html)?.[1];
  return src ? new URL(src, base).href : null;
}

function sessionStore(): ReloadStorage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function documentEntry(): string | null {
  const script = document.querySelector<HTMLScriptElement>('script[type="module"][src*="/assets/"]');
  return script?.src || null;
}

async function freshIndexEntry(): Promise<string | null> {
  const url = window.location.href.split("#")[0];
  try {
    const res = await fetch(url, { cache: "no-store", credentials: "same-origin" });
    return res.ok ? entryFromIndexHtml(await res.text(), res.url || url) : null;
  } catch {
    return null;
  }
}

function reloadedFrom(storage: ReloadStorage): string | null | undefined {
  try {
    return storage.getItem(RELOADED_FROM_KEY);
  } catch {
    return undefined;
  }
}

function markReloadedFrom(storage: ReloadStorage, entry: string): boolean {
  try {
    storage.setItem(RELOADED_FROM_KEY, entry);
    return true;
  } catch {
    return false;
  }
}

export async function reloadForChunkLoadError(
  error: unknown,
  {
    storage = sessionStore(),
    reload = () => window.location.reload(),
    runningEntry = documentEntry,
    publishedEntry = freshIndexEntry,
    online = () => navigator.onLine !== false,
  }: ChunkLoadRecoveryDeps = {},
): Promise<boolean> {
  if (!storage || !isChunkLoadError(error) || !online()) return false;
  const running = runningEntry();
  if (!running) return false;
  const guard = reloadedFrom(storage);
  if (guard === undefined || guard === running) return false;
  const published = await publishedEntry();
  if (!published || published === running) return false;
  if (reloadedFrom(storage) === running || !markReloadedFrom(storage, running)) return false;
  reload();
  return true;
}

export function startChunkLoadRecovery(
  target: Pick<Window, "addEventListener"> = window,
  deps: ChunkLoadRecoveryDeps = {},
): void {
  target.addEventListener("vite:preloadError", (event) => {
    void reloadForChunkLoadError((event as Event & { payload?: unknown }).payload, deps);
  });
}
