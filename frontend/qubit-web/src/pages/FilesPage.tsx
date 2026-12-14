import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type DragEvent as ReactDragEvent,
} from "react";
import {
  ArrowUp,
  Download,
  FileIcon,
  Folder,
  FolderOpen,
  FolderPlus,
  RefreshCw,
  Trash2,
  Upload,
} from "lucide-react";
import { Badge } from "@nous-research/ui/ui/components/badge";

import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@nous-research/ui/ui/components/dialog";

import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { Toast } from "@nous-research/ui/ui/components/toast";
import { useToast } from "@nous-research/ui/hooks/use-toast";
import { DeleteConfirmDialog } from "@/components/DeleteConfirmDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { usePageHeader } from "@/contexts/usePageHeader";
import {
  api,
  runMutationWithConfirm,
  ConfirmRequiredError,
} from "@/lib/api";
import type { ManagedFileEntry, ManagedFilesResponse } from "@/lib/api";
import { refusalOrError } from "@/lib/policy-refusal";
import { isAbortError } from "@/lib/api-error";
import { PluginSlot } from "@/plugins";
import { Button, FileField, HoverTooltip, Input, ListItem, SakugaLoading, emitFx } from "@/sakuga/ui";

const DATE_FORMAT = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

function joinPath(base: string, name: string): string {
  const cleanName = name.trim().replace(/^[\\/]+/, "");
  if (!cleanName) return base;
  const separator = base.includes("\\") && !base.includes("/") ? "\\" : "/";
  if (!base || base.endsWith("/") || base.endsWith("\\")) return `${base}${cleanName}`;
  return `${base}${separator}${cleanName}`;
}

function formatBytes(size: number | null): string {
  if (size === null) return "-";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  if (size < 1024 * 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(1)} MB`;
  return `${(size / (1024 * 1024 * 1024)).toFixed(1)} GB`;
}

function downloadDataUrl(dataUrl: string, name: string) {
  const link = document.createElement("a");
  link.href = dataUrl;
  link.download = name || "download";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

function displayPath(path: string | null | undefined): string {
  return path?.trim() || "Files";
}

function transferHasFiles(event: ReactDragEvent<HTMLElement>): boolean {
  return Array.from(event.dataTransfer.types).includes("Files");
}

export default function FilesPage() {
  const { toast, showToast } = useToast();
  const { setAfterTitle, setEnd } = usePageHeader();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const dragDepthRef = useRef(0);
  const [currentPath, setCurrentPath] = useState<string | undefined>(undefined);
  const [pathInput, setPathInput] = useState("");
  const [listing, setListing] = useState<ManagedFilesResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [draggingFiles, setDraggingFiles] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createDialogOpen, setCreateDialogOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [folderName, setFolderName] = useState("");
  const [pendingDelete, setPendingDelete] = useState<ManagedFileEntry | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [emptyDetail, setEmptyDetail] = useState<string | null>(null);
  // Broker-confirmation dialog state. The backend stages every confined file
  // mutation (upload/mkdir) as a 409 carrying a confirmation_id; the shared
  // runMutationWithConfirm round-trip re-issues with the id only after the
  // operator confirms here.
  const [brokerConfirm, setBrokerConfirm] = useState<{
    title: string;
    description: string;
  } | null>(null);
  const confirmResolverRef = useRef<((ok: boolean) => void) | null>(null);

  const askBrokerConfirm = useCallback(
    (title: string, description: string) =>
      new Promise<boolean>((resolve) => {
        confirmResolverRef.current = resolve;
        setBrokerConfirm({ title, description });
      }),
    [],
  );

  const settleBrokerConfirm = useCallback((ok: boolean) => {
    const resolve = confirmResolverRef.current;
    confirmResolverRef.current = null;
    setBrokerConfirm(null);
    resolve?.(ok);
  }, []);

  const activePath = listing?.path ?? currentPath ?? "";
  const canChangePath = listing?.can_change_path ?? false;
  const canUpload = Boolean(activePath) && !uploading;
  const headerPath = displayPath(listing?.locked_root ?? listing?.path ?? currentPath);
  const noRootReason = listing?.detail ?? null;
  const emptyReason =
    emptyDetail ?? noRootReason ?? (loading ? "Loading…" : "No files");

  // Folder clicks and the Go form can lap each other (slow disk, quick
  // double-click). Each request owns an AbortController + monotonic id, so a
  // stale response can never overwrite a newer listing or clear its spinner.
  const loadSeqRef = useRef(0);
  const loadAbortRef = useRef<AbortController | null>(null);

  const load = useCallback(
    async (path = currentPath) => {
      const seq = ++loadSeqRef.current;
      loadAbortRef.current?.abort();
      const controller = new AbortController();
      loadAbortRef.current = controller;

      setLoading(true);
      setError(null);
      try {
        const result = await api.listFiles(path, controller.signal);
        if (seq !== loadSeqRef.current || controller.signal.aborted) return;
        setListing(result);
        setCurrentPath(result.path);
        setPathInput(result.path);
        // The backend answers ok:true with an empty listing plus an actionable
        // `detail` (e.g. "no active project folder"). Surface it instead of a
        // perpetual "Loading".
        setEmptyDetail(result.detail ?? null);
      } catch (e) {
        if (
          seq !== loadSeqRef.current ||
          controller.signal.aborted ||
          isAbortError(e)
        ) {
          return;
        }
        setError(refusalOrError(e, "Could not list this folder."));
        setEmptyDetail(null);
      } finally {
        if (seq === loadSeqRef.current) setLoading(false);
      }
    },
    [currentPath],
  );

  useEffect(() => {
    // Existing dashboard data pages fetch from effects; keep this local and explicit
    // until the shared lint profile is updated for async page loaders.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(currentPath);
    return () => {
      // The route (or folder) changed: the in-flight listing is no longer
      // relevant, and its rejection must not paint an error on the new view.
      loadAbortRef.current?.abort();
    };
  }, [currentPath]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setAfterTitle(
      <Badge
        tone="outline"
        className="qm-header-chip qm-header-chip--path max-w-[22rem] truncate text-xs"
        title={headerPath}
      >
        {headerPath}
      </Badge>,
    );
    setEnd(
      <div className="flex items-center gap-2">
        <HoverTooltip content="Refresh files">
          <Button
            variant="secondary"
            type="button"
            onClick={() => void load()}
            disabled={loading}
            aria-label="Refresh files"
          >
            {loading ? <Spinner /> : <RefreshCw />}
          </Button>
        </HoverTooltip>
      </div>,
    );
    return () => {
      setAfterTitle(null);
      setEnd(null);
    };
  }, [headerPath, load, loading, setAfterTitle, setEnd]);

  const openDirectory = (entry: ManagedFileEntry) => {
    if (entry.is_directory) {
      setCurrentPath(entry.path);
    }
  };

  const goToPath = async () => {
    const nextPath = pathInput.trim();
    if (!nextPath) {
      showToast("Path required", "error");
      return;
    }
    await load(nextPath);
  };

  const createDirectory = async () => {
    const name = folderName.trim();
    if (!activePath) {
      showToast(emptyDetail ?? "No project folder registered", "error");
      return;
    }
    if (!name) {
      showToast("Folder name required", "error");
      return;
    }
    const target = joinPath(activePath, name);
    setCreating(true);
    try {
      await runMutationWithConfirm(
        () => api.createDirectory(target),
        (detail) =>
          askBrokerConfirm(
            "Create folder",
            `${detail}\n\nCreate ${target}?`,
          ),
        true,
      );
      setFolderName("");
      setCreateDialogOpen(false);
      showToast("Folder created", "success");
      emitFx("success");
      await load();
    } catch (e) {
      if (e instanceof ConfirmRequiredError) {
        showToast("Folder creation cancelled", "error");
      } else {
        emitFx("error");
        showToast(
          `Create failed: ${refusalOrError(e, "Could not create the folder.")}`,
          "error",
        );
      }
    } finally {
      setCreating(false);
    }
  };

  const uploadFiles = async (files: FileList | File[] | null) => {
    const picked = Array.from(files ?? []);
    if (!picked.length) return;
    let uploaded = 0;
    setUploading(true);
    try {
      for (const file of picked) {
        const target = joinPath(activePath, file.name);
        await runMutationWithConfirm(
          () => api.uploadFile(target, file, true),
          (detail) =>
            askBrokerConfirm(
              "Upload file",
              `${detail}\n\nWrite ${target}?`,
            ),
          true,
        );
        uploaded += 1;
      }
      showToast(`${picked.length} file${picked.length === 1 ? "" : "s"} uploaded`, "success");
      emitFx("success");
    } catch (e) {
      const progress = uploaded > 0 ? `${uploaded} of ${picked.length} files uploaded. ` : "";
      if (e instanceof ConfirmRequiredError) {
        showToast(`${progress}Upload cancelled`, "error");
      } else {
        emitFx("error");
        showToast(
          `${progress}Upload failed: ${refusalOrError(e, "Could not upload the file.")}`,
          "error",
        );
      }
    } finally {
      if (uploaded > 0) await load();
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleDragEnter = (event: ReactDragEvent<HTMLElement>) => {
    if (!canUpload || !transferHasFiles(event)) return;
    event.preventDefault();
    dragDepthRef.current += 1;
    setDraggingFiles(true);
  };

  const handleDragOver = (event: ReactDragEvent<HTMLElement>) => {
    if (!canUpload || !transferHasFiles(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  };

  const handleDragLeave = (event: ReactDragEvent<HTMLElement>) => {
    if (!canUpload || !transferHasFiles(event)) return;
    event.preventDefault();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) {
      setDraggingFiles(false);
    }
  };

  const handleDrop = (event: ReactDragEvent<HTMLElement>) => {
    if (!canUpload) return;
    event.preventDefault();
    dragDepthRef.current = 0;
    setDraggingFiles(false);
    void uploadFiles(event.dataTransfer.files);
  };

  const downloadFile = async (entry: ManagedFileEntry) => {
    if (entry.is_directory) return;
    // The listing carries only `name` for the active folder's entries — the
    // backend's managed-files adapter maps the helper's `rel` field onto
    // `path`, so a top-level file arrives with an empty `path`. Sending that
    // verbatim produced `path=` and a 400 FILES_BAD_INPUT, leaving every
    // root-level Download unusable. Resolve the real target from the listing
    // directory + name (the read route accepts an absolute path inside the
    // approved root).
    const base = listing?.path ?? currentPath ?? "";
    const target =
      entry.path?.trim() || (base ? joinPath(base, entry.name) : entry.name);
    try {
      const file = await api.readFile(target);
      downloadDataUrl(file.data_url, file.name);
    } catch (e) {
      showToast(
        `Download failed: ${refusalOrError(e, "Could not read this file.")}`,
        "error",
      );
    }
  };

  const confirmDelete = async () => {
    if (!pendingDelete) return;
    setDeleting(true);
    try {
      // The broker stages the delete as a 409 + confirmation_id (reversible
      // archive under the state store). The DeleteConfirmDialog the operator
      // already accepted IS the human confirmation, so settle the stage
      // immediately rather than prompting a second time.
      await runMutationWithConfirm(
        () => api.deleteFile(pendingDelete.path, pendingDelete.is_directory),
        () => true,
      );
      showToast("Deleted", "success");
      emitFx("warning");
      setPendingDelete(null);
      await load();
    } catch (e) {
      emitFx("error");
      showToast(
        `Delete failed: ${refusalOrError(e, "Could not delete this entry.")}`,
        "error",
      );
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="flex min-w-0 max-w-full flex-col gap-4">
      <Toast toast={toast} />
      <PluginSlot name="files:top" />
      <div className="flex min-w-0 flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
        {/* The reference dashboard always exposes an editable path + Go. Qubit
            keeps its approved-root policy in the backend (an outside path
            answers a typed FILES_OUTSIDE_ROOT), so the navigation control must
            not disappear just because this listing is rooted at a project. */}
        <form
          className="flex min-w-0 flex-1 items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void goToPath();
          }}
          title={
            canChangePath
              ? undefined
              : "Only approved project folders can be listed; register another with `qubit project add-folder`."
          }
        >
          <div className="qsk-field min-w-0 flex-1">
            <Input
              label="Path"
              value={pathInput}
              onChange={(value) => setPathInput(value)}
              onEnter={() => void goToPath()}
              placeholder="Path"
            />
          </div>
          <Button
            type="button"
            variant="secondary"
            className="uppercase"
            onClick={() => void goToPath()}
          >
            Go
          </Button>
        </form>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <HoverTooltip
            content={!activePath ? (emptyReason ?? "No project folder") : "Upload files into the current folder"}
          >
            <FileField
              ref={fileInputRef}
              label=""
              buttonLabel="Upload"
              multiple
              showList={false}
              disabled={!canUpload}
              inputProps={{ "data-testid": "files-upload-input" } as Record<string, unknown>}
              onFiles={(files) => void uploadFiles(files)}
            >
              {uploading ? <Spinner /> : <Upload />} Upload
            </FileField>
          </HoverTooltip>
          <Button
            type="button"
            variant="secondary"
            onClick={() => setCreateDialogOpen(true)}
            disabled={!activePath}
            className="uppercase"
            title={!activePath ? (emptyReason ?? "No project folder") : undefined}
          >
            <FolderPlus /> Create
          </Button>
        </div>
      </div>

      <div
        onDragEnter={handleDragEnter}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <ListItem
          onClick={() => canUpload && fileInputRef.current?.click()}
          active={false}
          disabled={!canUpload}
          aria-label="Upload files"
          className={`qsk-file-drop flex min-h-20 w-full min-w-0 items-center gap-4 border border-dashed px-4 py-3 text-left transition ${
            draggingFiles
              ? "border-primary bg-primary/10 text-foreground"
              : "border-border bg-background/20 text-text-secondary hover:border-text-tertiary hover:bg-background/35"
          } disabled:cursor-not-allowed disabled:opacity-60`}
        >
          <span className="flex min-w-0 items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center border border-border bg-background/45 text-text-tertiary">
              {uploading ? <Spinner /> : <Upload className="h-4 w-4" />}
            </span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold uppercase tracking-[0.08em] text-foreground">
                {uploading ? "Uploading" : draggingFiles ? "Release to upload" : "Drop files here"}
              </span>
              <span className="block truncate font-mono text-xs text-text-secondary" title={activePath || emptyReason}>
                {activePath || emptyReason}
              </span>
            </span>
          </span>
          <span className="hidden shrink-0 text-xs font-semibold uppercase tracking-[0.08em] text-text-tertiary sm:block">
            Choose files
          </span>
        </ListItem>
      </div>

      <Card data-qm-zip-asset="file-grid" className="min-w-0 max-w-full overflow-hidden">
        <CardContent className="overflow-x-auto p-0">
          {error && (
            <div
              role="alert"
              aria-live="assertive"
              className="border-b border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive"
            >
              {error}
            </div>
          )}

          <div className="grid min-w-[42rem] grid-cols-[minmax(12rem,1fr)_7rem_10rem_5.5rem] items-center gap-3 border-b border-border px-4 py-2 text-xs font-semibold uppercase tracking-[0.08em] text-text-tertiary">
            <span>Name</span>
            <span>Size</span>
            <span>Modified</span>
            <span className="text-right">Actions</span>
          </div>

          {listing?.parent && (
            <Button
              variant="secondary"
              onClick={() => setCurrentPath(listing.parent ?? undefined)}
              className="grid w-full min-w-[42rem] grid-cols-[minmax(12rem,1fr)_7rem_10rem_5.5rem] items-center gap-3 border-b border-border/60 px-4 py-2 text-left text-sm transition hover:bg-background/40"
            >
              <span className="flex min-w-0 items-center gap-2 font-mono text-text-secondary">
                <ArrowUp className="h-4 w-4 shrink-0 text-text-tertiary" />
                ..
              </span>
              <span />
              <span />
              <span />
            </Button>
          )}

          {loading && !listing ? (
            <div role="status" aria-busy="true" className="flex flex-col items-center justify-center gap-1 py-12 text-sm text-muted-foreground">
              <SakugaLoading label="Loading files..." />
            </div>
          ) : listing && (listing.entries ?? []).length === 0 ? (
            <div className="flex flex-col items-center gap-1 py-12 text-center text-sm text-muted-foreground">
              <span>No files</span>
              {emptyReason && emptyReason !== "No files" && (
                <span className="max-w-lg text-xs text-text-tertiary [overflow-wrap:anywhere]">
                  {emptyReason}
                </span>
              )}
            </div>
          ) : (
            listing?.entries.map((entry) => (
              <div
                key={entry.path}
                className="grid min-w-[42rem] grid-cols-[minmax(12rem,1fr)_7rem_10rem_5.5rem] items-center gap-3 border-b border-border/60 px-4 py-2 text-sm last:border-b-0 hover:bg-background/35"
              >
                <Button
                  variant="secondary"
                  onClick={() => (entry.is_directory ? openDirectory(entry) : void downloadFile(entry))}
                  className="qm-file-entry flex min-w-0 items-center gap-2 text-left font-mono text-foreground"
                >
                  {entry.is_directory ? (
                    <Folder className="h-4 w-4 shrink-0 text-warning" />
                  ) : (
                    <FileIcon className="h-4 w-4 shrink-0 text-text-tertiary" />
                  )}
                  <span className="truncate">{entry.name}</span>
                </Button>
                <span className="text-xs tabular-nums text-text-secondary">{formatBytes(entry.size)}</span>
                <span className="truncate text-xs text-text-secondary">
                  {Number.isFinite(entry.mtime) ? DATE_FORMAT.format(entry.mtime * 1000) : "-"}
                </span>
                <span className="flex justify-end gap-1">
                  {entry.is_directory ? (
                    <Button
                      variant="secondary"
                      type="button"
                      onClick={() => openDirectory(entry)}
                      aria-label={`Open ${entry.name}`}
                    >
                      <FolderOpen />
                    </Button>
                  ) : (
                    <HoverTooltip content={`Download ${entry.name}`}>
                      <Button
                        variant="secondary"
                        type="button"
                        onClick={() => void downloadFile(entry)}
                        aria-label={`Download ${entry.name}`}
                      >
                        <Download />
                      </Button>
                    </HoverTooltip>
                  )}
                  <HoverTooltip content={`Delete ${entry.name}`}>
                    <Button
                      variant="secondary"
                      type="button"
                      onClick={() => setPendingDelete(entry)}
                      aria-label={`Delete ${entry.name}`}
                      className="text-destructive hover:text-destructive"
                    >
                      <Trash2 />
                    </Button>
                  </HoverTooltip>
                </span>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <PluginSlot name="files:bottom" />

      <Dialog
        open={createDialogOpen && !brokerConfirm}
        onOpenChange={(open) => {
          if (creating) return;
          setCreateDialogOpen(open);
          if (!open) setFolderName("");
        }}
      >
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Create folder</DialogTitle>
            <DialogDescription>
              Target: {activePath || emptyReason || "No project folder"}
            </DialogDescription>
          </DialogHeader>
          <div className="p-4">
            <Input
              label="Folder name"
              value={folderName}
              onChange={(value) => setFolderName(value)}
              onEnter={() => void createDirectory()}
              placeholder="Folder name"
              disabled={creating}
            />
          </div>
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setCreateDialogOpen(false);
                setFolderName("");
              }}
              disabled={creating}
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={() => void createDirectory()}
              disabled={creating}
            >
              {creating ? <Spinner /> : <FolderPlus />} Create
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <DeleteConfirmDialog
        open={Boolean(pendingDelete)}
        loading={deleting}
        onCancel={() => setPendingDelete(null)}
        onConfirm={() => void confirmDelete()}
        title={pendingDelete ? `Delete ${pendingDelete.name}?` : "Delete item?"}
        description={
          pendingDelete?.is_directory
            ? "This removes the folder and everything inside it."
            : "This removes the file."
        }
      />

      <ConfirmDialog
        open={Boolean(brokerConfirm)}
        title={brokerConfirm?.title ?? "Confirm"}
        description={brokerConfirm?.description}
        confirmLabel="Confirm"
        onCancel={() => settleBrokerConfirm(false)}
        onConfirm={() => settleBrokerConfirm(true)}
      />
    </div>
  );
}
