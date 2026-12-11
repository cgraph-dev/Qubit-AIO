/**
 * Kitchen (`/kitchen`).
 *
 * The intake surface for absorbing other agents/apps into Qubit
 * (`docs/IDENTITY.md`): an operator pastes a repo or points at a folder, and the
 * Kitchen decomposes the source, maps its features/capabilities, and drafts a
 * 1:1 plan for integrating them into Qubit — how people upgrade Qubit from
 * other people's work.
 *
 * WIRED (stages 1-2). "Analyze" calls `POST /api/qubit/kitchen/analyze`, whose
 * backend is `voicebridge/kitchen.py`. Stage 1 (decompose) returns a real file
 * inventory + entry points; stage 2 (map capabilities) runs REA — the
 * reverse-engineering engine, used ONLY here — over the source. Analysis is
 * local: a pasted repo is shallow-cloned to a confined runtime dir and removed
 * afterwards; nothing is uploaded.
 *
 * Stages 3 (draft a 1:1 plan) and 4 (absorb) are NOT implemented. The backend
 * says so explicitly and the UI renders that as a stated gap, never a dead
 * button or a fake result.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Boxes,
  ChefHat,
  FileCode2,
  FolderUp,
  GitBranch,
  ListChecks,
  Loader2,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Button, FileField, Input, emitFx } from "@/sakuga/ui";
import { Toast } from "@nous-research/ui/ui/components/toast";
import { useToast } from "@nous-research/ui/hooks/use-toast";
import { cn } from "@/lib/utils";
import { fetchJSON } from "@/lib/api";
import { refusalOrError } from "@/lib/policy-refusal";

type Mode = "repo" | "folder";

/** One inventory row from the decompose stage. */
interface ExtCount {
  ext: string;
  count: number;
}
interface EntryPoint {
  path: string;
  kind: string;
}
interface KitchenResult {
  ok: true;
  mode: Mode;
  source: string;
  root: string;
  cloned: boolean;
  stage1_decompose: {
    inventory: {
      file_count: number;
      total_bytes: number;
      by_extension: ExtCount[];
      sample_files: string[];
    };
    entry_points: EntryPoint[];
  };
  stage2_map_capabilities: {
    rea_javascript: { ok?: boolean; skipped?: string; error?: string };
    rea_environment: {
      ok?: boolean;
      available?: string[];
      unavailable?: { operation: string; code?: string }[];
    };
    note?: string;
  };
  stage3_plan: { implemented: boolean; detail: string };
  stage4_absorb: { implemented: boolean; detail: string };
}

function humanBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** A source staged in this session. UI-only: never leaves the page. */
interface StagedSource {
  id: string;
  kind: Mode;
  name: string;
  source: string;
  fileCount: number;
  files?: FolderEntry[];
  at: string;
}

const MODES: { key: Mode; label: string; icon: typeof GitBranch }[] = [
  { key: "repo", label: "Paste a repo", icon: GitBranch },
  { key: "folder", label: "Upload a folder", icon: FolderUp },
];

/** The intended pipeline, shown so the page states its own shape. */
const PIPELINE = [
  {
    icon: Boxes,
    title: "1 · Decompose",
    body: "Read the source and split it into modules, services, and entry points.",
  },
  {
    icon: FileCode2,
    title: "2 · Map capabilities",
    body: "List every feature the source offers and where it lives in the code.",
  },
  {
    icon: ListChecks,
    title: "3 · Draft a 1:1 plan",
    body: "Produce a file-by-file integration plan against Qubit's own source.",
  },
  {
    icon: Sparkles,
    title: "4 · Absorb",
    body: "Apply the plan so the capability becomes Qubit's own — rebranded, verified.",
  },
];

function id() {
  return Math.random().toString(36).slice(2, 10);
}

interface FolderEntry {
  path: string;
  file: File;
}

const MAX_FOLDER_FILES = 4000;
const MAX_FOLDER_BYTES = 2 * 1024 * 1024;

function encodeFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(new Error("Could not read the selected folder."));
    reader.readAsDataURL(file);
  });
}

/** Recursively collect files from a drag-drop, preserving their paths. */
async function collectDroppedFiles(items: DataTransferItemList): Promise<FolderEntry[]> {
  const out: FolderEntry[] = [];
  const walk = async (entry: FileSystemEntry): Promise<void> => {
    if (entry.isFile) {
      const file = await new Promise<File>((resolve, reject) =>
        (entry as FileSystemFileEntry).file(resolve, reject),
      );
      out.push({ file, path: entry.fullPath.replace(/^\//, "") });
      return;
    }
    if (entry.isDirectory) {
      const reader = (entry as FileSystemDirectoryEntry).createReader();
      while (true) {
        const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
        if (batch.length === 0) break;
        for (const child of batch) await walk(child);
      }
    }
  };
  for (const item of Array.from(items)) {
    const entry = item.webkitGetAsEntry?.();
    if (entry) await walk(entry);
  }
  return out;
}

export default function KitchenPage() {
  const [mode, setMode] = useState<Mode>("repo");
  const [repoUrl, setRepoUrl] = useState("");
  const [repoName, setRepoName] = useState("");
  const [folderFiles, setFolderFiles] = useState<FolderEntry[]>([]);
  const [dragging, setDragging] = useState(false);
  const [staged, setStaged] = useState<StagedSource[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<{ id: string; busy?: boolean; result?: KitchenResult; error?: string }>();
  const request = useRef<AbortController | null>(null);
  const dirInputRef = useRef<HTMLInputElement>(null);
  const { toast, showToast } = useToast();

  useEffect(() => () => request.current?.abort(), []);

  const folderName = useMemo(() => {
    const first = folderFiles[0]?.path.split("/");
    if (first && first.length > 1 && folderFiles.every(({ path }) => path.startsWith(`${first[0]}/`))) return first[0];
    return "uploaded folder";
  }, [folderFiles]);

  const record = useCallback(
    (entry: Omit<StagedSource, "id" | "at">) => {
      const item: StagedSource = {
        ...entry,
        id: id(),
        at: new Date().toLocaleTimeString(),
      };
      setStaged((prev) => [item, ...prev].slice(0, 20));
      setSelected(item.id);
    },
    [],
  );

  function stageRepo() {
    const value = repoUrl.trim();
    if (!value) return;
    const name =
      repoName.trim() || value.replace(/\.git$/, "").split("/").filter(Boolean).pop() || value;
    record({ kind: "repo", name, source: value, fileCount: 0 });
    showToast("Repo staged for decomposition.", "success");
    emitFx("success");
    setRepoUrl("");
    setRepoName("");
  }

  function stageFolder() {
    if (folderFiles.length === 0) return;
    if (folderFiles.length > MAX_FOLDER_FILES || folderFiles.reduce((sum, { file }) => sum + file.size, 0) > MAX_FOLDER_BYTES) {
      showToast("Choose a folder with at most 4,000 files and 2 MiB.", "error");
      return;
    }
    const prefix = folderName === "uploaded folder" ? "" : `${folderName}/`;
    record({
      kind: "folder",
      name: folderName,
      source: folderName,
      fileCount: folderFiles.length,
      files: folderFiles.map(({ path, file }) => ({ path: path.slice(prefix.length), file })),
    });
    showToast(`Folder staged — ${folderFiles.length} files.`, "success");
    emitFx("success");
    setFolderFiles([]);
    if (dirInputRef.current) dirInputRef.current.value = "";
  }

  async function analyze(source: StagedSource) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setSelected(source.id);
    setAnalysis({ id: source.id, busy: true });
    try {
      const files = source.files && await Promise.all(source.files.map(async ({ path, file }) => ({
        path, content: await encodeFile(file),
      })));
      if (controller.signal.aborted) return;
      const result = await fetchJSON<KitchenResult>("/api/qubit/kitchen/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: source.kind, source: source.source, files }),
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      setAnalysis({ id: source.id, result });
      showToast(`Decomposed ${result.stage1_decompose.inventory.file_count} files.`, "success");
      emitFx("success");
    } catch (failure) {
      if (controller.signal.aborted) return;
      setAnalysis({ id: source.id, error: refusalOrError(failure, "Could not analyze the selected source.") });
      emitFx("error");
    }
  }

  async function onDrop(e: React.DragEvent) {
    e.preventDefault();
    setDragging(false);
    try {
      const files = await collectDroppedFiles(e.dataTransfer.items);
      if (files.length) {
        setMode("folder");
        setFolderFiles(files);
      }
    } catch {
      showToast("Could not read the dropped folder.", "error");
    }
  }

  const active = staged.find((s) => s.id === selected) ?? null;
  const activeAnalysis = analysis?.id === selected ? analysis : undefined;
  const { result, error } = activeAnalysis ?? {};

  return (
    <div className="qb-upstream kitchen-page settings-page settings-page--wide" data-testid="kitchen-page">
      <Toast toast={toast} />

      <header className="kitchen-intro">
        <div className="flex items-center gap-3">
          <ChefHat className="h-6 w-6 text-midground" aria-hidden />
          <h2 className="text-lg font-bold tracking-[0.04em] text-midground">Kitchen</h2>
        </div>
        <p className="mt-2 max-w-3xl text-sm text-text-secondary">
          Explore an app or project to learn what it can do. Add a GitHub link or
          choose a local folder, then run an analysis to see its files and capabilities.
        </p>
        <p className="kitchen-note mt-3" role="note">
          <strong>Available now:</strong> examine files and identify capabilities.
          Planning and importing those capabilities into Qubit are not available yet.
        </p>
      </header>

      <section className="kitchen-panel" aria-label="Add a source">
        <div className="kitchen-modes" role="tablist">
          {MODES.map((m) => (
            <Button
              key={m.key}
              type="button"
              role="tab"
              variant={mode === m.key ? "primary" : "secondary"}
              aria-selected={mode === m.key}
              onClick={() => setMode(m.key)}
              className={cn("kitchen-mode", mode === m.key && "is-active")}
            >
              <m.icon className="h-4 w-4" aria-hidden /> {m.label}
            </Button>
          ))}
        </div>

        {mode === "repo" ? (
          <form
            className="kitchen-form"
            onSubmit={(e) => {
              e.preventDefault();
              stageRepo();
            }}
          >
            <div className="kitchen-field">
              <Input
                label="Repository URL"
                value={repoUrl}
                onChange={(value) => setRepoUrl(value)}
                placeholder="https://github.com/owner/repo"
                className="font-courier"
              />
            </div>
            <div className="kitchen-field">
              <Input
                label="Source name"
                value={repoName}
                onChange={(value) => setRepoName(value)}
                placeholder="How it should appear in the Kitchen"
              />
            </div>
            <div className="kitchen-actions">
              <Button
                type="button"
                size="sm"
                className="uppercase"
                disabled={!repoUrl.trim()}
                onClick={stageRepo}
              >
                <GitBranch className="h-4 w-4" /> Stage repo
              </Button>
            </div>
          </form>
        ) : (
          <div className="kitchen-form">
            <div
              className={cn("kitchen-drop", dragging && "is-dragging")}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
            >
              <FolderUp className="h-7 w-7 text-midground" aria-hidden />
              <p className="mt-2 text-sm text-text-secondary">
                Drop a folder here, or pick one. Up to 4,000 files and 2 MiB.
              </p>
              <div className="mt-3">
                <FileField
                  ref={dirInputRef}
                  label=""
                  buttonLabel="Choose a folder"
                  multiple
                  directory
                  showList={false}
                  inputProps={{ "data-testid": "kitchen-folder-input" } as Record<string, unknown>}
                  onFiles={(files) => setFolderFiles(files.map((file) => ({
                    path: file.webkitRelativePath || file.name, file,
                  })))}
                >
                  <FolderUp className="h-4 w-4" /> Choose folder
                </FileField>
              </div>
              {folderFiles.length > 0 && (
                <p className="kitchen-drop__count" data-testid="kitchen-folder-count">
                  {folderName} — {folderFiles.length} files
                </p>
              )}
            </div>
            <div className="kitchen-actions">
              <Button
                type="button"
                size="sm"
                className="uppercase"
                disabled={folderFiles.length === 0}
                onClick={stageFolder}
              >
                <Sparkles className="h-4 w-4" /> Stage folder
              </Button>
            </div>
          </div>
        )}
      </section>

      <section className="kitchen-panel" aria-label="Staged sources">
        <div className="kitchen-panel__head">
          <h2 className="kitchen-panel__title">Staged sources</h2>
          <span className="kitchen-count">{staged.length}</span>
        </div>
        {staged.length === 0 ? (
          <p className="kitchen-empty">
            Nothing staged yet. Paste a repo or upload a folder to begin.
          </p>
        ) : (
          <ul className="kitchen-list" data-testid="kitchen-staged">
            {staged.map((s) => (
              <li key={s.id}>
                <Button
                  type="button"
                  variant="secondary"
                  className={cn("kitchen-item", s.id === selected && "is-selected")}
                  aria-pressed={s.id === selected}
                  onClick={() => setSelected(s.id)}
                >
                  {s.kind === "repo" ? (
                    <GitBranch className="h-4 w-4 shrink-0" aria-hidden />
                  ) : (
                    <FolderUp className="h-4 w-4 shrink-0" aria-hidden />
                  )}
                  <span className="kitchen-item__name">{s.name}</span>
                  <span className="kitchen-item__meta">
                    {s.kind === "repo" ? "repo" : `${s.fileCount} files`} · {s.at}
                  </span>
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="kitchen-item__analyze"
                  aria-label={`Analyze ${s.name}`}
                  disabled={analysis?.busy}
                  onClick={() => void analyze(s)}
                >
                  {analysis?.busy && analysis.id === s.id ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                  ) : (
                    <Boxes className="h-3.5 w-3.5" aria-hidden />
                  )}
                  Analyze
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="kitchen-item__remove"
                  aria-label={`Remove ${s.name}`}
                  onClick={() => {
                    emitFx("warning");
                    if (analysis?.id === s.id) {
                      request.current?.abort();
                      setAnalysis(undefined);
                    }
                    if (selected === s.id) setSelected(null);
                    setStaged((prev) => prev.filter((x) => x.id !== s.id));
                  }}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="kitchen-panel" aria-label="Integration plan">
        <div className="kitchen-panel__head">
          <h2 className="kitchen-panel__title">
            Integration plan{active ? ` — ${active.name}` : ""}
          </h2>
        </div>
        {active ? (
          <>
            {activeAnalysis?.busy && <p role="status">Analyzing {active.name}…</p>}
            {error && (
              <p className="kitchen-error" role="alert">
                Analysis failed: {error}
              </p>
            )}
            {result && (
              <>
                <p className="kitchen-empty">
                  Decomposed <strong>{result.stage1_decompose.inventory.file_count}</strong> files
                  ({humanBytes(result.stage1_decompose.inventory.total_bytes)})
                  {result.cloned ? " — cloned to a confined temp dir, removed after analysis" : ""}.
                </p>
                <table className="kitchen-table" data-testid="kitchen-inventory">
                  <thead>
                    <tr>
                      <th scope="col">Extension</th>
                      <th scope="col">Files</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.stage1_decompose.inventory.by_extension.map((e) => (
                      <tr key={e.ext}>
                        <td className="font-courier">{e.ext}</td>
                        <td>{e.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {result.stage1_decompose.entry_points.length > 0 && (
                  <ul className="kitchen-list" data-testid="kitchen-entry-points">
                    {result.stage1_decompose.entry_points.slice(0, 8).map((e) => (
                      <li key={e.path}>
                        <span className="font-courier">{e.path}</span>
                        <span className="kitchen-item__meta">{e.kind}</span>
                      </li>
                    ))}
                  </ul>
                )}
                <p className="kitchen-note" role="note">
                  {result.stage2_map_capabilities.rea_javascript.ok
                    ? "REA mapped the JavaScript/Electron surface."
                    : `REA JavaScript analysis: ${
                        result.stage2_map_capabilities.rea_javascript.skipped ??
                        result.stage2_map_capabilities.rea_javascript.error ??
                        "not run"
                      }`}
                  {typeof result.stage2_map_capabilities.rea_environment.available?.length === "number"
                    ? ` Engine: ${result.stage2_map_capabilities.rea_environment.available.length} operations available on this host.`
                    : ""}
                </p>
              </>
            )}
            <ol className="kitchen-pipeline" data-testid="kitchen-pipeline">
              {PIPELINE.map((step) => {
                // Stages 1-2 are live; 3-4 are stated gaps, not fake steps.
                const live = step.title.startsWith("1") || step.title.startsWith("2");
                return (
                  <li key={step.title} className="kitchen-step">
                    <step.icon className="h-4 w-4 shrink-0 text-midground" aria-hidden />
                    <div>
                      <p className="kitchen-step__title">
                        {step.title}
                        <span className="kitchen-item__meta">
                          {live ? (result ? " · done" : " · ready") : " · not implemented"}
                        </span>
                      </p>
                      <p className="kitchen-step__body">{step.body}</p>
                    </div>
                  </li>
                );
              })}
            </ol>
          </>
        ) : (
          <p className="kitchen-empty">
            Stage a source, then press <strong>Analyze</strong> to decompose it and
            map its capabilities. Stages 3-4 remain unimplemented.
          </p>
        )}
      </section>
    </div>
  );
}
