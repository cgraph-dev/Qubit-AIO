/**
 * Agent workspace browser (route /agent-workspace). Read-only file roster from
 * `GET /api/qubit/agent-workspace/list` (agents.workspace.list), single-file
 * read via `GET /api/qubit/agent-workspace/get` (agents.workspace.get), and
 * run status via `GET /api/qubit/agent-workspace/run-status` (agent.wait).
 * Workspace create/edit/delete is a gated capability, disclosed honestly below.
 *
 * Backend shape reality (verified live): `list` answers
 * `{ state, agentId, path, entries: [{ path, name, kind, size }] }` — the
 * canonical entry roster — while the family client historically typed a
 * `files: [{ path, size_bytes, readable }]` shape. `normalizeWorkspaceFiles`
 * accepts BOTH so the roster renders against the live backend and against the
 * typed family contract, without dropping a row.
 *
 * Layout carries the shipped upstream console vocabulary: a `settings-page`
 * root, a `settings-section` files panel and run panel switched by a tab bar,
 * `settings-group`/`settings-row` rows, and `settings-row__control` emitted
 * ONLY when a control exists.
 */
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router";
import { useProfileScope } from "@/contexts/useProfileScope";

import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { RefreshCw } from "lucide-react";

import { Button, Input, emitFx } from "@/sakuga/ui";

import {
  getAgentRunStatus,
  getWorkspaceFile,
  listWorkspaceFiles,
  type AgentRunStatus,
  type WorkspaceFile,
} from "@/lib/ocFamilyAgentsApi";
import { refusalOrError } from "@/lib/policy-refusal";
import { cn } from "@/lib/utils";

type WorkspaceTab = "files" | "run";

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

/**
 * Normalize the workspace list envelope into the typed roster.
 *
 * Accepts the live backend roster (`entries: [{ path, name, kind, size }]`)
 * as well as the typed family contract (`files: [{ path, size_bytes, readable }]`).
 * `readable` defaults to true; only an explicit `readable: false` (or a
 * directory entry) marks a row unreadable, with its stated reason.
 */
export function normalizeWorkspaceFiles(payload: unknown): WorkspaceFile[] {
  const env = asRecord(payload);
  const inner = asRecord(env.result ?? env);
  const raw = Array.isArray(inner.entries)
    ? inner.entries
    : Array.isArray(inner.files)
      ? inner.files
      : [];
  return raw.map((item) => {
    const row = asRecord(item);
    const kind = typeof row.kind === "string" ? row.kind : "";
    const isDir = kind === "dir" || kind === "directory";
    const path =
      typeof row.path === "string" && row.path.length > 0
        ? row.path
        : typeof row.name === "string"
          ? row.name
          : "";
    const size =
      typeof row.size_bytes === "number"
        ? row.size_bytes
        : typeof row.size === "number"
          ? row.size
          : undefined;
    const readable = isDir ? false : row.readable === false ? false : true;
    const reason =
      typeof row.unreadable_reason === "string" && row.unreadable_reason.length > 0
        ? row.unreadable_reason
        : isDir
          ? "Directories cannot be opened from the dashboard."
          : undefined;
    return { path, size_bytes: size, readable, unreadable_reason: reason };
  });
}

export default function AgentWorkspacePage() {
  const [query] = useSearchParams();
  const { profile: selectedProfile } = useProfileScope();
  const profile = query.get("profile") ?? selectedProfile;
  return <WorkspacePanels key={profile} profile={profile} />;
}

function WorkspacePanels({ profile }: { profile: string }) {
  const [query, setQuery] = useSearchParams();
  const tab = query.get("panel") === "run" ? "run" : "files";
  const setTab = (next: WorkspaceTab) => {
    if (next === tab) return;
    const updated = new URLSearchParams(query);
    if (next === "run") updated.set("panel", "run");
    else updated.delete("panel");
    setQuery(updated);
  };
  const filesTab = useRef<HTMLElement>(null);
  const runTab = useRef<HTMLElement>(null);
  const navigateTabs = (event: KeyboardEvent<HTMLElement>) => {
    let next: WorkspaceTab;
    switch (event.key) {
      case "Home": next = "files"; break;
      case "End": next = "run"; break;
      case "ArrowLeft":
      case "ArrowRight": next = tab === "files" ? "run" : "files"; break;
      default: return;
    }
    event.preventDefault();
    setTab(next);
    (next === "files" ? filesTab : runTab).current?.focus();
  };
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<WorkspaceFile[]>([]);
  const [authority, setAuthority] = useState<string>("");
  const [openPath, setOpenPath] = useState<string | null>(null);
  const [openContent, setOpenContent] = useState<string | null>(null);
  const [openTruncated, setOpenTruncated] = useState(false);
  const [opening, setOpening] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const listRequest = useRef<AbortController | null>(null);
  const fileRequest = useRef<AbortController | null>(null);
  const previewOpener = useRef<HTMLElement>(null);
  const previewClose = useRef<HTMLElement>(null);
  const [runId, setRunId] = useState("");
  const [runStatus, setRunStatus] = useState<AgentRunStatus | null>(null);
  const [runState, setRunState] = useState<"idle" | "loading" | "error">("idle");
  const [runError, setRunError] = useState<string | null>(null);
  const runRequest = useRef<AbortController | null>(null);

  const closePreview = useCallback(() => {
    fileRequest.current?.abort();
    setOpenPath(null);
    setOpenContent(null);
    setOpenTruncated(false);
    setOpening(false);
    setPreviewError("");
  }, []);

  const dismissPreview = () => {
    closePreview();
    previewOpener.current?.focus();
  };

  useEffect(() => {
    if (opening) previewClose.current?.focus();
  }, [opening, openPath]);

  const load = useCallback(() => {
    closePreview();
    listRequest.current?.abort();
    const request = new AbortController();
    listRequest.current = request;
    setState("loading");
    setError(null);
    listWorkspaceFiles(profile, request.signal)
      .then((res) => {
        if (request.signal.aborted) return;
        const env = res as unknown as Record<string, unknown>;
        setFiles(normalizeWorkspaceFiles(env));
        setAuthority(typeof env.authority === "string" ? env.authority : "");
        setState("ready");
      })
      .catch((err: unknown) => {
        if (request.signal.aborted) return;
        setError(refusalOrError(err, "Workspace list failed."));
        setState("error");
        emitFx("error");
      });
  }, [closePreview, profile]);

  useEffect(() => {
    load();
    return () => listRequest.current?.abort();
  }, [load]);

  useEffect(() => () => {
    fileRequest.current?.abort();
    runRequest.current?.abort();
  }, []);

  const openFile = useCallback((path: string, opener: HTMLElement) => {
    previewOpener.current = opener;
    fileRequest.current?.abort();
    const request = new AbortController();
    fileRequest.current = request;
    setOpening(true);
    setOpenPath(path);
    setOpenContent(null);
    setOpenTruncated(false);
    setPreviewError("");
    getWorkspaceFile(path, request.signal, profile)
      .then((res) => {
        if (request.signal.aborted) return;
        setOpenContent(res.content);
        setOpenTruncated(res.truncated === true);
        emitFx("success");
      })
      .catch((err: unknown) => {
        if (request.signal.aborted) return;
        setPreviewError(refusalOrError(err, "File open failed."));
        emitFx("error");
      })
      .finally(() => {
        if (!request.signal.aborted) setOpening(false);
      });
  }, [profile]);

  const changeRunId = useCallback((value: string) => {
    runRequest.current?.abort();
    setRunId(value);
    setRunState("idle");
    setRunStatus(null);
    setRunError(null);
  }, []);

  const checkRun = useCallback(() => {
    const id = runId.trim();
    if (!id) return;
    runRequest.current?.abort();
    const request = new AbortController();
    runRequest.current = request;
    setRunState("loading");
    setRunError(null);
    setRunStatus(null);
    getAgentRunStatus(id, request.signal, profile)
      .then((res) => {
        if (request.signal.aborted) return;
        setRunStatus(res);
        setRunState("idle");
      })
      .catch((err: unknown) => {
        if (request.signal.aborted) return;
        setRunError(refusalOrError(err, "Run status failed."));
        setRunState("error");
        emitFx("error");
      });
  }, [profile, runId]);

  return (
    <main className="qb-upstream settings-page settings-page--wide" aria-label="Agent workspace">
      <section aria-label="Workspace toolbar" className="settings-section">
        <div className="settings-section__header">
          <div className="settings-section__copy">
            <h2 className="settings-section__heading">Agent workspace</h2>
            <p className="settings-section__desc">
              Browse the agent workspace files and check run status.
            </p>
          </div>
          <div className="settings-section__actions">
            <Button
              type="button"
              variant="secondary"
              className="btn btn--ghost btn--sm"
              onClick={load}
              disabled={state === "loading"}
              aria-label="Refresh workspace"
              aria-busy={state === "loading"}
            >
              <RefreshCw aria-hidden="true" className={cn("qm-refresh-icon", state === "loading" && "qm-refresh-icon--spinning")} />
              <span>Refresh</span>
            </Button>
          </div>
        </div>
        <div className="settings-section__actions" role="tablist" aria-label="Workspace panels" onKeyDown={navigateTabs}>
          <Button
            ref={filesTab}
            type="button"
            role="tab"
            tabIndex={tab === "files" ? 0 : -1}
            variant={tab === "files" ? "primary" : "secondary"}
            aria-selected={tab === "files"}
            aria-controls="workspace-files-panel"
            aria-label="Show workspace files panel"
            onClick={() => setTab("files")}
            className={cn("btn btn--ghost btn--sm", tab === "files" && "active")}
          >
            Files{state === "ready" ? ` (${files.length})` : ""}
          </Button>
          <Button
            ref={runTab}
            type="button"
            role="tab"
            tabIndex={tab === "run" ? 0 : -1}
            variant={tab === "run" ? "primary" : "secondary"}
            aria-selected={tab === "run"}
            aria-controls="workspace-run-panel"
            aria-label="Show run status panel"
            onClick={() => setTab("run")}
            className={cn("btn btn--ghost btn--sm", tab === "run" && "active")}
          >
            Run status
          </Button>
        </div>
      </section>

      <section
        id="workspace-files-panel"
        role="tabpanel"
        aria-label="Workspace files panel"
        className={tab === "files" ? "settings-section" : undefined}
        hidden={tab !== "files"}
      >
        <div className="settings-section__header">
          <div className="settings-section__copy">
            <h2 className="settings-section__heading">
              Workspace files
              {state === "ready" ? <span className="settings-count">{files.length}</span> : null}
            </h2>
            <p className="settings-section__desc">
              {authority || "Read-only file roster for this agent workspace."}
            </p>
          </div>
        </div>
        <div className="settings-group" role="group">
          {state === "loading" ? (
            <div className="settings-loading-skeleton" aria-hidden="true">
              <div className="settings-loading-skeleton__rows">
                {[0, 1, 2].map((i) => (
                  <div className="settings-loading-skeleton__row" key={i}>
                    <div className="settings-loading-skeleton__title" />
                    <div className="settings-loading-skeleton__description" />
                  </div>
                ))}
              </div>
            </div>
          ) : state === "error" ? (
            <div role="alert" className="callout danger">
              {error}
            </div>
          ) : files.length === 0 ? (
            <div className="settings-empty" aria-label="Workspace files">
              No workspace files reported.
            </div>
          ) : (
            <ul className="settings-subrows" aria-label="Workspace files">
              {files.map((f) => (
                <li key={f.path} className="settings-row">
                  <div className="settings-row__text">
                    <span className="settings-row__title">
                      <span className="settings-row__value settings-row__value--mono">{f.path}</span>
                    </span>
                    {typeof f.size_bytes === "number" ? (
                      <span className="settings-row__desc">{f.size_bytes} bytes</span>
                    ) : null}
                    {f.readable ? null : (
                      <span className="settings-row__desc">
                        {f.unreadable_reason ?? "This file cannot be opened from the dashboard."}
                      </span>
                    )}
                  </div>
                  <div className="settings-row__control">
                    {f.readable ? (
                      <Button
                        type="button"
                        variant="secondary"
                        className="btn btn--ghost btn--sm"
                        onClick={(event) => {
                          if (!opening || openPath !== f.path) openFile(f.path, event.currentTarget);
                        }}
                        aria-busy={opening && openPath === f.path}
                        aria-label={`Open file ${f.path}`}
                      >
                        {opening && openPath === f.path ? <Spinner /> : "open"}
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="secondary"
                        disabled
                        data-state="refused"
                        title={f.unreadable_reason ?? "This file cannot be opened from the dashboard."}
                        aria-label={`Open file ${f.path} unavailable`}
                        aria-disabled="true"
                        className="btn btn--ghost btn--sm"
                      >
                        open unavailable
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        {openPath ? (
          <div className="settings-group" onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            event.preventDefault();
            dismissPreview();
          }}>
            <div className="settings-row settings-row--stacked">
              <div className="settings-row__text">
                <span className="settings-row__title settings-row__value--mono">{openPath}</span>
                {opening && openPath ? (
                  <span className="settings-row__desc flex items-center gap-2">
                    <Spinner className="shrink-0" /> Opening…
                  </span>
                ) : (
                  <span className="settings-row__desc">
                    {openTruncated ? "Truncated by the backend read limit." : "Read-only preview."}
                  </span>
                )}
              </div>
              <div className="settings-row__control">
                <Button ref={previewClose} type="button" variant="secondary" onClick={dismissPreview}>Close preview</Button>
                {previewError ? (
                  <div role="alert" className="callout danger">{previewError}</div>
                ) : !opening ? (
                  <pre className="settings-kv w-full whitespace-pre-wrap">{openContent || "Empty file."}</pre>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}
      </section>
      <section
        id="workspace-run-panel"
        role="tabpanel"
        aria-label="Agent run status"
        className={tab === "run" ? "settings-section" : undefined}
        hidden={tab !== "run"}
      >
        <div className="settings-section__header">
          <div className="settings-section__copy">
            <h2 className="settings-section__heading">Run status</h2>
            <p className="settings-section__desc">Look up a single agent run by id.</p>
          </div>
        </div>
        <div className="settings-group">
          <div className="settings-row settings-row--stacked">
            <div className="settings-row__text">
              <span className="settings-row__title">Run id</span>
              <span className="settings-row__desc">Query the backend for one run's state.</span>
            </div>
            <div className="settings-row__control">
              <div className="qsk-field">
                <Input
                  type="text"
                  value={runId}
                  onChange={changeRunId}
                  placeholder="run id"
                  label="Run id"
                  className="settings-input"
                />
              </div>
              <Button
                type="button"
                variant="secondary"
                className="btn btn--ghost btn--sm"
                onClick={checkRun}
                disabled={runState === "loading" || !runId.trim()}
                aria-label="Check run status"
              >
                {runState === "loading" ? <Spinner /> : "check"}
              </Button>
            </div>
          </div>
          {runState === "error" ? (
            <div role="alert" className="callout danger">
              {runError}
            </div>
          ) : runStatus ? (
            <div className="settings-row">
              <div className="settings-row__text">
                <span className="settings-row__title">
                  <span className="settings-row__value settings-row__value--mono">
                    {runStatus.run_id}
                  </span>
                  {`: ${runStatus.state}`}
                </span>
                {runStatus.detail ? (
                  <span className="settings-row__desc">{runStatus.detail}</span>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
      </section>

      {/* Workspace create / edit / delete is a gated capability: the dashboard
          owns no workspace-mutation API, so this is disclosed honestly rather
          than shown as dead controls. */}
      <section data-state="gated" aria-label="Workspace mutations" className="settings-section">
        <div className="settings-group">
          <div className="settings-row">
            <div className="settings-row__text">
              <span className="settings-row__title">Workspace mutations</span>
              <span className="settings-row__desc">
                Creating, editing, and deleting workspace files is managed through the Qubit
                agent session that owns the workspace. This dashboard exposes read-only browse
                and run status above.
              </span>
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}
