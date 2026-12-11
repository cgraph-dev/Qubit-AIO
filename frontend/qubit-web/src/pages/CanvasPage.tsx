/**
 * Canvas page (route /canvas). Qubit-branded canvas surface: canvas-root file
 * list, open/preview through the mirrored entry-URL shape, confirm-gated
 * add/remove (brokered, path-confined), node presentation over capability URLs,
 * and a live-reload indicator. Reads go through `fetchJSON`; every mutation
 * settles through the shared staged-confirmation round-trip
 * (`runMutationWithConfirm`). Traversal names are refused client-side before
 * anything is sent.
 *
 * Backend handlers (registered in `voicebridge/files/canvas_host.py`, verified
 * live): GET /api/qubit/canvas/list · get · live, and the confirm-gated POSTs
 * add · remove · present · hide · navigate · snapshot. `list` answers
 * `{ files: [], root, live_reload, authority }`; a missing file is a typed
 * `CANVAS_NOT_FOUND`, never a fake page.
 *
 * Built on the shared console-ui render-helper contract
 * (`@/components/console-ui`): a `SettingsPage` root holding a
 * `SettingsPageHeader`, a summary tile strip, and `SettingsSection` groups.
 * `.settings-row__control` is emitted by the helper ONLY when a control is
 * passed — a control-free row never renders an empty wrapper.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { Spinner } from "@nous-research/ui/ui/components/spinner";

import { Button, Input, Select, Textarea, emitFx } from "@/sakuga/ui";
import { ConfirmDialog } from "@/components/ConfirmDialog";

import {
  CANVAS_ROOT_LABEL,
  addCanvasFile,
  canvasEntryPath,
  canvasNameRefusal,
  getCanvasFile,
  isCanvasNameSafe,
  listCanvasFiles,
  navigateCanvas,
  normalizeCanvasList,
  presentCanvas,
  removeCanvasFile,
  sanitizeCanvasEntryUrl,
  snapshotCanvas,
  refusalOrError,
  type CanvasFile,
  type ConfirmPrompt,
} from "@/lib/ocFamilyCanvasApi";
import { listNodes, type NodeRow } from "@/lib/ocFamilyAgentsApi";
import {
  SettingsEmpty,
  SettingsLoadingSkeleton,
  SettingsPage,
  SettingsPageHeader,
  SettingsRow,
  SettingsSection,
  SettingsStatus,
  SettingsSummary,
  SettingsValue,
} from "@/components/console-ui";

interface PendingConfirm {
  detail: string;
  resolve: (value: boolean) => void;
}

const CANVAS_PREVIEW_POLICY = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; form-action 'none'; base-uri 'none'">`;

const CANVAS_READ_FALLBACK =
  "Canvas list unavailable: the backend canvas route refused the read. Nothing was changed.";

export default function CanvasPage() {
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<CanvasFile[]>([]);
  const [root, setRoot] = useState<string>(CANVAS_ROOT_LABEL);
  const [liveReload, setLiveReload] = useState<boolean | null>(null);
  const [authority, setAuthority] = useState<string>("");

  const [nodes, setNodes] = useState<NodeRow[]>([]);
  const [nodeId, setNodeId] = useState<string>("");

  const [selectedPath, setSelectedPath] = useState<string | null>(null);
  const [previewContent, setPreviewContent] = useState<string | null>(null);
  const [htmlPreview, setHtmlPreview] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const [addName, setAddName] = useState<string>("");
  const [addContent, setAddContent] = useState<string>("");
  const [formError, setFormError] = useState<string | null>(null);

  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(null);
  const listRequest = useRef(0);

  const confirmPrompt = useCallback(
    (detailText: string) =>
      new Promise<boolean>((resolve) => {
        emitFx("approval");
        setPendingConfirm({ detail: detailText, resolve });
      }),
    [],
  );

  const confirm: ConfirmPrompt = confirmPrompt;

  const refresh = useCallback(async () => {
    const request = ++listRequest.current;
    setState("loading");
    setError(null);
    try {
      const payload = await listCanvasFiles();
      if (request !== listRequest.current) return;
      const normalized = normalizeCanvasList(payload);
      setFiles(normalized.files);
      setRoot(normalized.root || CANVAS_ROOT_LABEL);
      setLiveReload(normalized.live_reload ?? null);
      setAuthority(normalized.authority || "");
      setState("ready");
    } catch (e) {
      if (request !== listRequest.current) return;
      setError(refusalOrError(e, CANVAS_READ_FALLBACK));
      setState("error");
      emitFx("error");
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => { listRequest.current += 1; };
  }, [refresh]);

  useEffect(() => {
    // Node identity reuses the EXISTING node roster surface (no new client).
    // Best-effort: a roster failure leaves presentation target-less, never fatal.
    listNodes()
      .then((res) => {
        const rows = Array.isArray(res.nodes) ? res.nodes : [];
        setNodes(rows);
        if (rows.length > 0) setNodeId((prev) => prev || rows[0].id);
      })
      .catch(() => {
        setNodes([]);
      });
  }, []);

  async function openPreview(path: string) {
    setSelectedPath(path);
    setPreviewContent(null);
    setHtmlPreview(false);
    setPreviewError(null);
    setBusy(`open:${path}`);
    try {
      const payload = await getCanvasFile(path);
      const env = (payload ?? {}) as Record<string, unknown>;
      const inner = (env.result ?? env) as Record<string, unknown>;
      const content = typeof inner.content === "string" ? inner.content : "";
      setPreviewContent(content);
      setHtmlPreview(inner.mime === "text/html" && inner.truncated !== true);
    } catch (e) {
      setPreviewError(refusalOrError(e, "Canvas open refused: this file is not served."));
    } finally {
      setBusy(null);
    }
  }

  async function handleAdd() {
    setFormError(null);
    setNotice(null);
    const name = addName.trim();
    if (!isCanvasNameSafe(name)) {
      setFormError(canvasNameRefusal(addName));
      return;
    }
    setBusy("add");
    try {
      await addCanvasFile({ path: name, content: addContent }, confirm);
      setNotice("Add completed.");
      setAddName("");
      setAddContent("");
      emitFx("success");
      await refresh();
    } catch (e) {
      setFormError(refusalOrError(e, "Add failed."));
      emitFx("error");
    } finally {
      setBusy(null);
    }
  }

  async function handleRemove(path: string) {
    if (!isCanvasNameSafe(path)) {
      setNotice(canvasNameRefusal(path));
      return;
    }
    setBusy(`remove:${path}`);
    setNotice(null);
    try {
      await removeCanvasFile(path, confirm);
      setNotice("Remove completed.");
      emitFx("warning");
      if (selectedPath === path) {
        setSelectedPath(null);
        setPreviewContent(null);
      }
      await refresh();
    } catch (e) {
      setNotice(refusalOrError(e, "Remove failed."));
      emitFx("error");
    } finally {
      setBusy(null);
    }
  }

  async function handlePresent() {
    if (!nodeId) {
      setNotice("Pick a node first: no presentation target.");
      return;
    }
    if (!selectedPath) {
      setNotice("Open a file first: nothing to present.");
      return;
    }
    setBusy("present");
    setNotice(null);
    try {
      const prepared = await presentCanvas(
        {
          node_id: nodeId,
          entry: canvasEntryPath(selectedPath),
        },
        confirm,
      );
      setNotice(`Presentation entry validated: ${prepared.entry}`);
      emitFx("success");
    } catch (e) {
      setNotice(refusalOrError(e, "Present failed."));
      emitFx("error");
    } finally {
      setBusy(null);
    }
  }

  async function handleSnapshot() {
    if (!nodeId) {
      setNotice("Pick a node first: no snapshot target.");
      return;
    }
    setBusy("snapshot");
    setNotice(null);
    try {
      const proof = await snapshotCanvas(nodeId, confirm);
      setNotice(`Canvas metadata captured for ${proof.count} files.`);
      emitFx("success");
    } catch (e) {
      setNotice(refusalOrError(e, "Snapshot failed."));
      emitFx("error");
    } finally {
      setBusy(null);
    }
  }

  async function handleNavigate(entry: string) {
    if (!nodeId) {
      setNotice("Pick a node first: no navigate target.");
      return;
    }
    const safe = sanitizeCanvasEntryUrl(entry.trim());
    if (!safe) {
      setNotice(`Refused client-side: "${entry}" is not a canvas entry URL.`);
      return;
    }
    setBusy("navigate");
    setNotice(null);
    try {
      const result = await navigateCanvas(nodeId, safe, confirm);
      setNotice(result.exists ? `Canvas entry found: ${result.entry}` : "Canvas entry is missing.");
      emitFx(result.exists ? "success" : "error");
    } catch (e) {
      setNotice(refusalOrError(e, "Navigate failed."));
      emitFx("error");
    } finally {
      setBusy(null);
    }
  }

  const settleConfirm = (accepted: boolean) => {
    setPendingConfirm(null);
    pendingConfirm?.resolve(accepted);
  };

  return (
    <SettingsPage wide>
      <div className="contents" aria-label="Canvas">
        <SettingsPageHeader
          description={
            <>
              Canvas folder: {root}. Changes require confirmation and stay within this folder.
              {authority ? ` Authority: ${authority}` : ""}
            </>
          }
          actions={
            <>
              <span
                aria-label="Live reload state"
                title={
                  liveReload === null
                    ? "live-reload unknown (not reported by the host)"
                    : `live reload ${liveReload ? "on" : "off"} (server-reported)`
                }
                className={`settings-status ${
                  liveReload ? "settings-status--ok" : "settings-status--warn"
                }`}
              >
                <span aria-hidden="true" className="settings-status__dot" />
                {liveReload === null
                  ? "live reload unknown"
                  : liveReload
                    ? "live reload on"
                    : "live reload off"}
              </span>
              <Button
                type="button"
                variant="secondary"
                className="btn btn--ghost btn--sm"
                onClick={() => void refresh()}
                disabled={state === "loading" || busy !== null}
                aria-label="Refresh canvas files"
              >
                Refresh
              </Button>
            </>
          }
        />

        <SettingsSummary
          items={[
            { label: "Files", value: state === "ready" ? files.length : "…" },
            { label: "Root", value: root },
            { label: "Live reload", value: liveReload === null ? "unknown" : liveReload ? "on" : "off" },
            { label: "Nodes", value: nodes.length },
          ]}
        />

        <SettingsSection title="Files" count={state === "ready" ? files.length : undefined}>
          {state === "loading" ? (
            <SettingsLoadingSkeleton rows={2} />
          ) : state === "error" ? (
            <SettingsRow role="alert" title="Canvas list unavailable" description={error} />
          ) : files.length === 0 ? (
            <SettingsEmpty title="No canvas files yet" >
              Add one in the form below — files are served from the canvas root.
            </SettingsEmpty>
          ) : (
            <div className="settings-subrows" role="group" aria-label="Canvas file roster">
              {files.map((f) => (
                <SettingsRow
                  key={f.path || f.name}
                  title={
                    <SettingsValue mono>{f.name || f.path}</SettingsValue>
                  }
                  description={
                    typeof f.size_bytes === "number" ? `${f.size_bytes} B` : undefined
                  }
                  control={
                    <>
                      <Button
                        type="button"
                        variant="secondary"
                        className="btn btn--ghost btn--sm"
                        aria-label={`Open canvas file ${f.name || f.path}`}
                        disabled={busy !== null}
                        onClick={() => void openPreview(f.path || f.name)}
                      >
                        {busy === `open:${f.path}` ? <Spinner /> : "Open"}
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        className="btn btn--ghost btn--sm"
                        aria-label={`Remove canvas file ${f.name || f.path}`}
                        disabled={busy !== null}
                        onClick={() => void handleRemove(f.path || f.name)}
                      >
                        {busy === `remove:${f.path}` ? <Spinner /> : "Remove"}
                      </Button>
                    </>
                  }
                />
              ))}
            </div>
          )}
        </SettingsSection>

        <SettingsSection
          title="Add file"
          description="Canvas-root-relative name (no traversal) and content."
        >
          <SettingsRow
            stacked
            title="Name"
            description="Canvas-root relative, no traversal."
            control={
              <div className="qsk-field">
                <Input
                  label="New canvas file name"
                  className="settings-input"
                  value={addName}
                  placeholder="index.html"
                  onChange={(value) => setAddName(value)}
                />
              </div>
            }
          />
          <SettingsRow
            stacked
            title="Content"
            description="The file body to write."
            control={
              <Textarea
                label="Content"
                rows={4}
                value={addContent}
                placeholder="<!doctype html>…"
                onChange={(v) => setAddContent(v)}
              />
            }
          />
          {formError ? (
            <SettingsRow role="alert" title="Write refused" description={formError} />
          ) : null}
          <SettingsRow
            title="Write file"
            description="The write is confirm-gated."
            control={
              <Button
                type="button"
                variant="secondary"
                className="btn btn--ghost btn--sm"
                aria-label="Add canvas file"
                disabled={busy !== null}
                onClick={() => void handleAdd()}
              >
                {busy === "add" ? <Spinner /> : "Add (confirm)"}
              </Button>
            }
          />
        </SettingsSection>

        {selectedPath ? (
          <SettingsSection
            title="Preview"
            description={<SettingsValue mono>{selectedPath}</SettingsValue>}
          >
            <SettingsRow
              stacked
              title="Entry"
              description={
                previewError ? (
                  <span role="alert">{previewError}</span>
                ) : (
                  "Preview of the stored file."
                )
              }
              control={
                <>
                  {htmlPreview && previewContent !== null ? (
                    <iframe
                      aria-label="Canvas preview"
                      title={`Canvas preview of ${selectedPath}`}
                      srcDoc={CANVAS_PREVIEW_POLICY + previewContent}
                      sandbox=""
                      referrerPolicy="no-referrer"
                      className="w-full"
                    />
                  ) : null}
                  {htmlPreview && previewContent !== null ? (
                    <details className="settings-row__desc">
                      <summary>Stored content</summary>
                      <pre className="settings-kv w-full whitespace-pre-wrap">{previewContent}</pre>
                    </details>
                  ) : previewContent !== null ? (
                    <pre className="settings-kv w-full whitespace-pre-wrap">{previewContent}</pre>
                  ) : null}
                </>
              }
            />
          </SettingsSection>
        ) : null}

        <SettingsSection
          title="Show on node"
          description="Validate a presentation entry, check its availability, or capture file metadata. Remote presentation requires a connected Canvas."
        >
          <SettingsRow
            stacked
            title="Target node"
            description="Node identity comes from the existing node roster."
            control={
              <>
                <Select
                  label="Presentation node"
                  className="settings-select"
                  value={nodeId}
                  options={[
                    { value: "", label: "— pick a node —" },
                    ...nodes.map((n) => ({
                      value: n.id,
                      label: n.name ? `${n.name} (${n.id})` : n.id,
                    })),
                  ]}
                  onChange={(value) => setNodeId(value)}
                />
              </>
            }
          />
          <SettingsRow
            title="Canvas actions"
            description={
              selectedPath
                ? `Open file: ${selectedPath}`
                : "Open a file to enable present/navigate."
            }
            control={
              <>
                <Button
                  type="button"
                  variant="secondary"
                  className="btn btn--ghost btn--sm"
                  aria-label="Validate presentation entry"
                  disabled={busy !== null || !nodeId || !selectedPath}
                  onClick={() => void handlePresent()}
                >
                  {busy === "present" ? <Spinner /> : "Validate entry"}
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="btn btn--ghost btn--sm"
                  aria-label="Hide node canvas"
                  disabled
                  title="Requires a connected remote Canvas."
                >
                  Hide
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="btn btn--ghost btn--sm"
                  aria-label="Capture Canvas metadata"
                  disabled={busy !== null || !nodeId}
                  onClick={() => void handleSnapshot()}
                >
                  {busy === "snapshot" ? <Spinner /> : "Capture metadata"}
                </Button>
                {selectedPath ? (
                  <Button
                    type="button"
                    variant="secondary"
                    className="btn btn--ghost btn--sm"
                    aria-label="Check open Canvas entry"
                    disabled={busy !== null || !nodeId}
                    onClick={() => void handleNavigate(canvasEntryPath(selectedPath))}
                  >
                    {busy === "navigate" ? <Spinner /> : "Check entry"}
                  </Button>
                ) : null}
              </>
            }
          />
        </SettingsSection>

        {notice ? (
          <p role="status" className="settings-status settings-status--accent">
            {notice}
          </p>
        ) : null}

        <ConfirmDialog
          open={pendingConfirm !== null}
          title="Confirm canvas action"
          description={pendingConfirm?.detail}
          destructive={busy?.startsWith("remove:")}
          onCancel={() => settleConfirm(false)}
          onConfirm={() => settleConfirm(true)}
        />

        <SettingsSection title="Host notes">
          <SettingsRow
            title="Canvas host"
            description="Canvas files live in the state-home canvas folder. HTML previews use a sandbox with scripts and external resources disabled."
            control={
              <SettingsStatus tone={liveReload ? "ok" : "warn"}>
                {liveReload === null ? "live reload unknown" : liveReload ? "live" : "static"}
              </SettingsStatus>
            }
          />
        </SettingsSection>
      </div>
    </SettingsPage>
  );
}
