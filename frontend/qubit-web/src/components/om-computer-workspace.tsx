/**
 * Computer workspace — React + Tailwind port of the upstream mobile
 * `computer-workspace.tsx` + `computer.tsx` surfaces (MIT, structural port).
 *
 * Upstream files carried across:
 *   apps/mobile/src/computer-workspace.tsx  LinuxWorkspace, CommandReceipt,
 *                                           ComputerFiles
 *   apps/mobile/src/computer.tsx            ComputerEntry, BrowserThreadCard,
 *                                           ComputerSheet
 *   apps/mobile/src/browser-address.ts      URL normalization
 *
 * WIRING (real, probed — no new daemon):
 *   The upstream surface reads `/api/computer` (snapshot) + `/api/computer/*`
 *   (start/stop/commands/files/*). Qubit has NO such route family; probing
 *   confirms `GET /agent/api/computer` -> 404. The Qubit backends that DO
 *   exist are wired here instead:
 *     - console/actuator status   GET  /api/qubit/bot/computer-status    200
 *     - desktop ops + presentation GET /api/qubit/desktop/ops            200
 *                                      /api/qubit/desktop/presentation   200
 *                                      POST /desktop/{pip,present,launch} 409 (staged)
 *     - file roster + single read  GET  /api/qubit/agent-workspace/list   200
 *                                      /api/qubit/agent-workspace/get    200
 *
 * Capabilities the Qubit backend does NOT expose are rendered as complete
 * components with honest, stated empty states — never a dead button:
 *   - a persistent "computer" VM start/stop + `/commands` shell: the bridge
 *     has no computer process/command surface (the actuator is `none` on this
 *     host; `COMPUTER_USE_NO_DRIVER`). The Terminal tab states this plainly.
 *   - a working-directory file manager over `/api/computer/files`: not served.
 *     The Files tab browses the agent workspace roster instead (real 200s).
 */
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router";
import {
  ArrowLeft,
  FilePlus,
  FileText,
  Folder,
  FolderPlus,
  Monitor,
  Play,
  RefreshCw,
  Terminal,
} from "lucide-react";

import { ConfirmDialog } from "@nous-research/ui/ui/components/confirm-dialog";
import { cancelConfirmation, ConfirmRequiredError, settleConfirmation } from "@/lib/api";
import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { Button, Textarea } from "@/sakuga/ui";

import {
  asRecord,
  getBrowserConnectionStatus,
  getComputerStatus,
  getDesktopOps,
  getDesktopPresentation,
  runDesktopOp,
  type BrowserConnectionStatus,
  type ComputerStatus,
  type DesktopOps,
  type DesktopPresentation,
} from "@/lib/agentSurfaceApi";
import { getWorkspaceFile, listWorkspaceFiles } from "@/lib/ocFamilyAgentsApi";
import {
  listComputerFiles,
  mkdirComputer,
  readComputerFile,
  writeComputerFile,
  type ComputerEntry,
} from "@/lib/ocFamilyComputerApi";
import { useProfileScope } from "@/contexts/useProfileScope";
import { refusalOrError } from "@/lib/policy-refusal";
import { cn } from "@/lib/utils";

import {
  OmButton,
  OmCard,
  OmChip,
  OmEmpty,
  OmErrorNotice,
  OmField,
  OmIconBox,
} from "./om-ui";

/* ------------------------------------------------------ browser address */

/**
 * Upstream `browser-address.ts`: accept a bare host and normalize to https.
 * Returns null for input the backend would reject (no host / bad protocol).
 */
export function browserAddress(input: string): string | null {
  const trimmed = input.trim();
  if (!trimmed) return null;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  if (/^[a-z0-9.-]+\.[a-z]{2,}(\/.*)?$/i.test(trimmed)) {
    return `https://${trimmed}`;
  }
  return null;
}

/* ------------------------------------------------- ComputerEntry (pill) */

/**
 * Upstream `ComputerEntry`: a compact status pill. Qubit wires the "online"
 * signal to the real actuator status (`computer-status` control.state).
 */
export function ComputerEntry({
  status,
  onOpen,
}: {
  status?: ComputerStatus;
  onOpen: () => void;
}) {
  const available = status?.controlState === "AVAILABLE";
  const active = status?.atspiReachable === true && available;
  return (
    <Button variant="secondary"
      onClick={onOpen}
      aria-label="Agent computer — take control"
      className="inline-flex items-center gap-[6px] border border-border bg-secondary px-3 py-[7px] text-[12px] text-muted-foreground hover:opacity-90"
      style={{ borderRadius: 20 }}
    >
      <Monitor size={13} />
      <span>
        Computer
        {status === undefined
          ? " · checking"
          : !available
            ? " · offline"
            : active
              ? " · take control"
              : " · ready"}
      </span>
      <span
        aria-hidden="true"
        className={cn(
          "size-[5px] rounded-full",
          available ? "bg-[#57AD85]" : "bg-[#ACB0B5]",
        )}
      />
    </Button>
  );
}

/* ------------------------------------------------- BrowserThreadCard */

export interface BrowserSessionView {
  id: string;
  title: string;
  url: string;
  status: string;
  previewUrl?: string;
  updatedAt: string;
}

/**
 * Upstream `BrowserThreadCard`. The preview `<Image>` becomes a web `<img>`
 * with the same 1.6 aspect ratio + fallback behaviour. Qubit has no browser
 * session backend (probed `/api/browsers` -> 404 on the compat table), so
 * "Take control" is honest: with no live session it states that connection
 * is managed by the agent session, rather than opening a phantom window.
 */
export function BrowserThreadCard({
  browser,
  onTakeControl,
  onReconnect,
}: {
  browser: BrowserSessionView;
  onTakeControl: () => void;
  onReconnect: () => void;
}) {
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
  }, [browser.previewUrl, browser.updatedAt]);

  const showPreview =
    browser.previewUrl && browser.status === "active" && !failed;
  const action =
    browser.status === "closed"
      ? { label: "Reopen browser", fn: onReconnect }
      : browser.status === "error"
        ? { label: "Reconnect browser", fn: onReconnect }
        : { label: "Take control", fn: onTakeControl };

  return (
    <OmCard
      tone="raised"
      className="flex w-full max-w-[440px] flex-col gap-3"
      // upstream card style: padding 13
    >
      <div className="flex items-center gap-[10px]">
        <OmIconBox size={36}>
          <Monitor size={19} />
        </OmIconBox>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[14px] font-semibold">Browser</p>
          <p className="truncate text-[11px] text-muted-foreground">
            {browser.status === "closed"
              ? "Session saved"
              : browser.status === "error"
                ? "Needs attention"
                : browser.title}
          </p>
        </div>
      </div>
      {showPreview ? (
        <img
          alt={`Browser preview: ${browser.title}`}
          src={browser.previewUrl}
          onError={() => setFailed(true)}
          className="w-full rounded-[11px] bg-white object-contain"
          style={{ aspectRatio: "1.6" }}
        />
      ) : (
        <div
          className="flex flex-col items-center gap-[10px] bg-background p-6 text-center text-[12px] text-muted-foreground"
          style={{ borderRadius: 12 }}
        >
          <Monitor size={28} />
          <p className="line-clamp-2">
            {failed
              ? "Preview unavailable. Open the browser to reconnect."
              : browser.url}
          </p>
        </div>
      )}
      <OmButton onClick={action.fn}>{action.label}</OmButton>
    </OmCard>
  );
}

/* ------------------------------------------------- LinuxWorkspace tabs */

const setupAction = "setup-desktop-assistants";
type DesktopAction = typeof setupAction | "present" | "pip" | "deskdive" | "opensky";

type WorkspaceTab = "Terminal" | "Files";

/**
 * Upstream `LinuxWorkspace` + `ComputerFiles`. Terminal tab shows the REAL
 * actuator status and the desktop-op controls (the only mutating console
 * surface Qubit serves). Files tab browses the REAL agent workspace roster.
 */
export function LinuxWorkspace({ tab }: { tab: WorkspaceTab }) {
  const [status, setStatus] = useState<ComputerStatus>();
  const [ops, setOps] = useState<DesktopOps>();
  const [presentation, setPresentation] = useState<DesktopPresentation>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [statusError, setStatusError] = useState("");
  const [refreshing, setRefreshing] = useState(true);
  const [pending, setPending] = useState<{
    op: DesktopAction;
    id: string;
    detail: string;
  } | null>(null);
  const latestRefresh = useRef(0);

  const refresh = useCallback(async () => {
    const read = ++latestRefresh.current;
    setRefreshing(true);
    setStatusError("");
    try {
      const [nextStatus, nextOps, nextPresentation] = await Promise.all([
        getComputerStatus(),
        getDesktopOps(),
        getDesktopPresentation(),
      ]);
      if (read !== latestRefresh.current) return;
      setStatus(nextStatus);
      setOps(nextOps);
      setPresentation(nextPresentation);
    } catch (e) {
      if (read === latestRefresh.current) {
        setStatusError(refusalOrError(e, "Computer status failed."));
      }
    } finally {
      if (read === latestRefresh.current) setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => {
      latestRefresh.current += 1;
    };
  }, [refresh]);

  const setup = ops?.assistantSetup;
  const installing = setup?.state === "running";
  useEffect(() => {
    if (!installing) return;
    const timer = window.setInterval(() => void refresh(), 4000);
    return () => window.clearInterval(timer);
  }, [installing, refresh]);

  const actuatorUnavailable =
    status?.controlState === "UNAVAILABLE" || status?.actuator === "none";

  async function showDesktopOutcome(op: DesktopAction, value: unknown) {
    const desktop = asRecord(value);
    if (desktop.state !== "OK") {
      const details = [desktop.code, desktop.detail].filter(
        (item): item is string => typeof item === "string" && item.length > 0,
      );
      setError(details.join(" · ") || "The desktop action did not report success.");
      return;
    }
    setNotice(op === setupAction ? "" : op === "present" ? "Presentation settings saved." : op === "pip" ? "Picture-in-picture opened." : desktop.detail === "Launch requested" ? "Launch requested on the host. Check the desktop window." : "Check the desktop window.");
    await refresh();
  }

  async function requestDesktop(op: DesktopAction) {
    if (busy || pending) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = op === setupAction || op === "deskdive" || op === "opensky"
        ? await runDesktopOp("launch", { app: op })
        : await runDesktopOp(op, op === "present" ? { mode: "document" } : {});
      if (result.pending) {
        if (!result.confirmationId) throw new Error("Desktop approval did not return an ID.");
        setPending({ op, id: result.confirmationId, detail: result.detail });
      } else {
        await showDesktopOutcome(op, result.data.desktop);
      }
    } catch (e) {
      setError(refusalOrError(e, e instanceof Error ? e.message : "Desktop request failed."));
    } finally {
      setBusy(false);
    }
  }

  async function finishDesktop(approved: boolean) {
    if (!pending || busy) return;
    const { id, op } = pending;
    setPending(null);
    setBusy(true);
    try {
      if (approved) {
        const result = asRecord(await settleConfirmation(id));
        const receipt = asRecord(result.receipt);
        await showDesktopOutcome(op, asRecord(receipt.result).desktop);
      } else {
        await cancelConfirmation(id);
        setNotice("Desktop request cancelled.");
      }
    } catch (e) {
      setError(refusalOrError(e, e instanceof Error ? e.message : "Desktop request failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <OmCard tone="sky" className="flex flex-col gap-3">
        <div className="flex items-center gap-[12px]">
          <Terminal size={24} />
          <div className="flex-1">
            <p className="text-[15px] font-semibold">Your agent computer</p>
            <p className="text-[13px] text-muted-foreground">
              {status === undefined
                ? (refreshing ? "Checking computer status…" : "Computer status unavailable")
                : actuatorUnavailable
                  ? `Actuator offline · ${status.code || "no desktop control driver"}`
                  : `Control ${status.controlState.toLowerCase()} · session ${status.session}`}
            </p>
          </div>
          {(busy || refreshing) && <Spinner />}
        </div>
        {status?.detail ? (
          <p className="text-[11px] text-muted-foreground">
            {status.detail}
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <OmButton onClick={() => void requestDesktop("present")} busy={busy} disabled={pending !== null} icon={Play}>
            Present desktop
          </OmButton>
          <OmButton onClick={() => void requestDesktop("pip")} busy={busy} disabled={pending !== null} icon={Monitor}>
            Picture-in-picture
          </OmButton>
          <OmButton onClick={() => void refresh()} disabled={busy || refreshing || pending !== null} icon={RefreshCw}>
            Refresh
          </OmButton>
        </div>
      </OmCard>

      <OmErrorNotice error={error} />
      <OmErrorNotice error={statusError} />
      {notice ? (
        <p role="status" className="text-[12px] text-muted-foreground">{notice}</p>
      ) : null}

      {tab === "Terminal" ? (
        <div className="flex flex-col gap-4">
          <div
            className="flex flex-col gap-2 bg-secondary p-[18px]"
            style={{ borderRadius: 22 }}
          >
            <p className="font-mono text-[12px] uppercase tracking-wide text-muted-foreground">
              TERMINAL
            </p>
            <OmField
              label="Working directory"
              value={ops?.apps.length ? `/workspace (apps: ${ops.apps.length})` : ""}
              onChange={() => {}}
              mono
              disabled
              ariaLabel="Working directory (read-only)"
            />
            <OmField
              label="Command"
              value=""
              onChange={() => {}}
              placeholder="Shell execution is unavailable on this host"
              multiline
              mono
              disabled
              ariaLabel="Command (unavailable)"
            />
            <OmButton primary icon={Play} disabled>
              Run command
            </OmButton>
            <p className="text-[12px] leading-[18px] text-muted-foreground">
              Shell execution is deliberately out of scope. Qubit&apos;s computer
              surface is the audited desktop-control path:{" "}
              <span className="font-mono">computer_use</span> performs semantic,
              accessibility-API actions only (launch, present,
              picture-in-picture) under an emergency-stop kill switch and an
              audit trail —{" "}
              <code className="font-mono">control_actions()</code> returns
              &ldquo;semantic, accessibility-API actions only; no shell&rdquo;. No
              raw shell/PTY is exposed, and nothing here pretends a command ran.
            </p>
          </div>

          <OmCard className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-3">
              <p className="text-[15px] font-semibold">Desktop assistants</p>
              {setup?.available === true && (
                <OmButton disabled={busy || pending !== null || installing}
                  onClick={() => void requestDesktop(setupAction)}>
                  {installing ? "Setting up…" : `Set up for ${String(setup.os)}`}
                </OmButton>
              )}
            </div>
            <div role="status" className="space-y-1 text-sm">
              {installing && <p>Building desktop apps. This can take several minutes.</p>}
              {setup?.state === "failed" && <p>Setup failed. Check the build tools and <code>~/.local/share/qubit-desktop/setup.log</code>.</p>}
              {setup?.state === "finished" && <p>Setup finished. Launch an app to complete its connection and permission checks.</p>}
              {setup?.os === "Linux" && <p>Opensky local voice · {setup.voice ? "Whisper online" : "Whisper offline"}</p>}
              {Number(setup?.outputs) > 1 && <p>Hyprland has {String(setup?.outputs)} active displays. Opensky requires one for desktop control. DeskDive defaults to XWayland windows.</p>}
            </div>
            <details className="text-sm leading-relaxed">
              <summary className="cursor-pointer font-semibold">How to use Desktop assistants</summary>
              <p>Launch and confirm on a trusted computer. The app opens on the machine running Qubit. Close private windows before testing.</p>
              <p><strong>DeskDive</strong> opens a command window on Hyprland or the native interface elsewhere. Ready means it is waiting for text. Type a request and press Enter. Try “Describe the foreground window without clicking or typing.” Its local profile controls vision and speech.</p>
              <p><strong>Opensky</strong> opens a floating command bar. On Linux, choose “Type for now” during setup. In Settings → Connection choose Ollama and a vision model, then check Whisper and microphone access. Focus a long document and try “page down”. Configure shortcuts and microphone access in Opensky.</p>
              <p>Each app runs separately. Quit it in its own window. If unavailable, run <code>python -m voicebridge.cli computer-use assistants</code> from your Qubit environment.</p>
            </details>
            {(["deskdive", "opensky"] as const).map((id) => (
              <div key={id} className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <strong>{id === "deskdive" ? "DeskDive" : "Opensky"}</strong>
                  <p className="text-sm text-muted-foreground">
                    {id === "deskdive" ? "Interactive commands with optional voice configuration" : "Floating voice bar and shortcuts"}
                  </p>
                </div>
                <OmButton disabled={installing || !ops?.nativeApps?.[id] || busy || pending !== null}
                  onClick={() => void requestDesktop(id)} icon={Play}>
                  {ops?.nativeApps?.[id] ? "Launch" : refreshing ? "Checking…" : "Unavailable"}
                </OmButton>
              </div>
            ))}
            <p className="text-sm text-muted-foreground">
              Opens on the host. These apps can control your desktop and share screen or audio with their configured provider.
              Stop sharing in the app. For setup run <code>python scripts/setup_desktop.py</code> from the Qubit checkout.
            </p>
            <div className="flex items-center justify-between gap-3">
              <p className="text-[15px] font-semibold">Desktop apps</p>
              <OmChip tone="sky">{ops ? `${ops.apps.length} declared` : "Unavailable"}</OmChip>
            </div>
            {ops?.apps.length ? (
              <ul className="flex flex-wrap gap-2">
                {ops.apps.map((app) => (
                  <li key={app}>
                    <OmChip>{app}</OmChip>
                  </li>
                ))}
              </ul>
            ) : ops ? (
              <OmEmpty
                icon={Monitor}
                title="No apps declared"
                detail="The desktop-op catalog reported no launchable apps."
              />
            ) : null}
            <div className="flex items-center justify-between gap-3">
              <p className="text-[15px] font-semibold">Presentation</p>
              <OmChip tone={presentation?.presenting ? "green" : "neutral"}>
                {presentation?.presenting
                  ? `presenting · ${presentation.mode}`
                  : presentation ? "idle" : "unavailable"}
              </OmChip>
            </div>
            {presentation?.presenting ? (
              <p className="text-[12px] text-muted-foreground">
                Panes: {presentation.panes.join(", ") || "none"} ·{" "}
                {presentation.rollback || "no rollback recorded"}
              </p>
            ) : presentation ? (
              <p className="text-[12px] text-muted-foreground">
                Nothing is being presented. Use “Present desktop” to stage a
                presentation — the bridge will ask for confirmation first.
              </p>
            ) : null}
          </OmCard>
        </div>
      ) : (
        <ComputerFiles />
      )}
      <ConfirmDialog
        open={pending !== null}
        title={pending?.op === setupAction ? "Install desktop assistants on this computer?" : pending?.op === "pip" ? "Open picture-in-picture?" : pending?.op === "deskdive" || pending?.op === "opensky" ? `Launch ${pending.op} on this computer?` : "Present desktop?"}
        description={pending?.op === setupAction
          ? "Download and build pinned DeskDive and Opensky sources as your user. Linux with systemd also installs and starts local Whisper (about 148 MB of model data). Requires Git, Cargo, Node.js, npm and native build tools. No permissions are granted automatically."
          : pending?.detail}
        onCancel={() => void finishDesktop(false)}
        onConfirm={() => void finishDesktop(true)}
      />
    </div>
  );
}

/* ------------------------------------------------------- ComputerFiles */

interface WorkspaceRow {
  path: string;
  sizeBytes?: number;
  readable: boolean;
}

function normalizeRoster(payload: unknown): WorkspaceRow[] {
  const env = payload as Record<string, unknown>;
  const inner = (env.result ?? env) as Record<string, unknown>;
  const raw = Array.isArray(inner.entries)
    ? inner.entries
    : Array.isArray(inner.files)
      ? inner.files
      : [];
  return raw.map((item) => {
    const row = item as Record<string, unknown>;
    const kind = String(row.kind ?? "");
    const isDir = kind === "dir" || kind === "directory";
    return {
      path: String(row.path ?? row.name ?? ""),
      sizeBytes:
        typeof row.size === "number"
          ? row.size
          : typeof row.size_bytes === "number"
            ? row.size_bytes
            : undefined,
      readable: !isDir && row.readable !== false,
    };
  });
}

/**
 * Upstream `ComputerFiles`. Ported onto the REAL agent-workspace roster:
 *   GET  /api/qubit/agent-workspace/list   (roster)
 *   GET  /api/qubit/agent-workspace/get    (single-file read)
 * The separate computer file manager uses the confined canvas host.
 */
function AgentWorkspacePreview({ profile }: { profile: string }) {
  const [rows, setRows] = useState<WorkspaceRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [openPath, setOpenPath] = useState<string | null>(null);
  const [openContent, setOpenContent] = useState<string>("");
  const [opening, setOpening] = useState(false);
  const listRequest = useRef<AbortController | null>(null);
  const fileRequest = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    listRequest.current?.abort();
    const request = new AbortController();
    listRequest.current = request;
    setLoading(true);
    setError("");
    try {
      const result = await listWorkspaceFiles(profile, request.signal);
      if (!request.signal.aborted) setRows(normalizeRoster(result));
    } catch (e) {
      if (!request.signal.aborted) setError(refusalOrError(e, "Workspace list failed."));
    } finally {
      if (!request.signal.aborted) setLoading(false);
    }
  }, [profile]);

  useEffect(() => {
    void load();
    return () => {
      listRequest.current?.abort();
      fileRequest.current?.abort();
    };
  }, [load]);

  function read(path: string) {
    fileRequest.current?.abort();
    const request = new AbortController();
    fileRequest.current = request;
    setOpening(true);
    setOpenPath(path);
    setOpenContent("");
    setNotice("");
    getWorkspaceFile(path, request.signal, profile)
      .then((res) => {
        if (request.signal.aborted) return;
        setOpenContent(res.content);
        if (res.truncated) setNotice("Truncated by the backend read limit.");
      })
      .catch((e) => {
        if (!request.signal.aborted) setOpenContent(refusalOrError(e, "File open failed."));
      })
      .finally(() => {
        if (!request.signal.aborted) setOpening(false);
      });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[15px] font-semibold">Workspace files{profile ? ` · ${profile}` : ""}</p>
        <div className="flex items-center gap-2">
          {loading ? <Spinner /> : null}
          <OmButton small icon={RefreshCw} onClick={load} disabled={loading}>
            Refresh
          </OmButton>
        </div>
      </div>
      <OmErrorNotice error={error} />
      {notice ? (
        <p className="text-[12px] text-muted-foreground">{notice}</p>
      ) : null}

      {openPath ? (
        <OmCard className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-3">
            <p className="font-mono text-[12px]">{openPath}</p>
            <OmButton
              small
              icon={ArrowLeft}
              onClick={() => {
                fileRequest.current?.abort();
                setOpenPath(null);
                setOpening(false);
                setNotice("");
              }}
            >
              Back to files
            </OmButton>
          </div>
          {opening ? (
            <div className="flex items-center gap-2 text-[13px] text-muted-foreground">
              <Spinner /> Opening…
            </div>
          ) : (
            <pre className="max-h-[360px] overflow-auto whitespace-pre-wrap rounded-[10px] bg-background p-3 font-mono text-[12px]">
              {openContent || "Empty file."}
            </pre>
          )}
          <p className="text-[12px] text-muted-foreground">
            Read-only preview. Writing workspace files is owned by the agent
            session, not this dashboard.
          </p>
        </OmCard>
      ) : loading && !rows.length ? (
        <OmCard className="flex flex-col gap-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-[34px] animate-pulse rounded bg-secondary" />
          ))}
        </OmCard>
      ) : error && !rows.length ? null : rows.length === 0 ? (
        <OmEmpty
          icon={Folder}
          title="No workspace files reported"
          detail="The agent workspace roster is empty for the current worker."
        />
      ) : (
        <div className="flex flex-col">
          {rows.map((row) => (
            <div
              key={row.path}
              className="flex items-center gap-[14px] border-b border-border py-[13px]"
            >
              <OmIconBox>
                {row.readable ? <FileText size={19} /> : <Folder size={19} />}
              </OmIconBox>
              <div className="min-w-0 flex-1">
                <p className="truncate font-mono text-[13px]">{row.path}</p>
                {row.sizeBytes !== undefined ? (
                  <p className="text-[11px] text-muted-foreground">
                    {row.sizeBytes} bytes
                  </p>
                ) : null}
                {!row.readable ? (
                  <p className="text-[11px] text-muted-foreground">
                    Directories cannot be opened from the dashboard.
                  </p>
                ) : null}
              </div>
              {row.readable ? (
                <OmButton
                  small
                  onClick={() => read(row.path)}
                  disabled={opening && openPath === row.path}
                  ariaLabel={`Open file ${row.path}`}
                >
                  open
                </OmButton>
              ) : (
                <OmButton
                  small
                  disabled
                  title="Directories cannot be opened from the dashboard."
                  ariaLabel={`Open file ${row.path} unavailable`}
                >
                  open unavailable
                </OmButton>
              )}
            </div>
          ))}
        </div>
      )}

    </div>
  );
}

function ComputerFiles() {

  const [wsPath, setWsPath] = useState("");
  const [wsDir, setWsDir] = useState<ComputerEntry[]>([]);
  const [wsLoading, setWsLoading] = useState(false);
  const [wsError, setWsError] = useState("");
  const [wsNotice, setWsNotice] = useState("");
  const [wsBusy, setWsBusy] = useState(false);
  const [editPath, setEditPath] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [readOnly, setReadOnly] = useState(false);
  const [directoryTruncated, setDirectoryTruncated] = useState(false);
  const directoryRead = useRef(0);
  const [fileApproval, setFileApproval] = useState<{
    title: string;
    path: string;
    settle: (approved: boolean) => void;
  } | null>(null);
  const askFileApproval = (title: string, path: string) =>
    new Promise<boolean>((settle) => setFileApproval({ title, path, settle }));
  const settleFileApproval = (approved: boolean) => {
    fileApproval?.settle(approved);
    setFileApproval(null);
  };
  const [newName, setNewName] = useState("");
  const [newFolder, setNewFolder] = useState("");

  const loadWs = useCallback(() => {
    const read = ++directoryRead.current;
    setWsLoading(true);
    setWsError("");
    setWsDir([]);
    setDirectoryTruncated(false);
    listComputerFiles(wsPath)
      .then((res) => {
        if (read !== directoryRead.current) return;
        setWsDir(res.entries ?? []);
        setDirectoryTruncated(res.truncated === true);
      })
      .catch((e) => {
        if (read === directoryRead.current) {
          setWsError(refusalOrError(e, "Computer workspace list failed."));
        }
      })
      .finally(() => {
        if (read === directoryRead.current) setWsLoading(false);
      });
  }, [wsPath]);

  useEffect(() => {
    loadWs();
  }, [loadWs]);

  function openWs(path: string) {
    setWsBusy(true);
    setWsError("");
    setWsNotice("");
    readComputerFile(path)
      .then((res) => {
        setEditPath(res.path);
        setEditText(res.content);
        setReadOnly(res.truncated === true);
      })
      .catch((e) => setWsError(refusalOrError(e, "Computer file open failed.")))
      .finally(() => setWsBusy(false));
  }

  function saveWs() {
    if (editPath === null || readOnly || wsBusy) return;
    setWsBusy(true);
    setWsError("");
    setWsNotice("");
    writeComputerFile(editPath, editText, () => askFileApproval("Save this file?", editPath))
      .then(() => {
        setWsNotice(`Saved ${editPath}.`);
        loadWs();
      })
      .catch((e) => {
        if (e instanceof ConfirmRequiredError) setWsNotice("Save cancelled.");
        else setWsError(refusalOrError(e, "Computer file save failed."));
      })
      .finally(() => setWsBusy(false));
  }

  function mkdirWs() {
    const name = newFolder.trim();
    if (!name || wsBusy) return;
    const path = wsPath ? `${wsPath}/${name}` : name;
    setWsBusy(true);
    setWsError("");
    setWsNotice("");
    mkdirComputer(path, () => askFileApproval("Create this folder?", path))
      .then(({ created }) => {
        setNewFolder("");
        setWsNotice(created ? `Created folder ${path}.` : `Folder ${path} already exists.`);
        loadWs();
      })
      .catch((e) => {
        if (e instanceof ConfirmRequiredError) setWsNotice("Folder creation cancelled.");
        else setWsError(refusalOrError(e, "Computer folder create failed."));
      })
      .finally(() => setWsBusy(false));
  }

  function newFile() {
    const name = newName.trim();
    if (!name || wsBusy) return;
    const path = wsPath ? `${wsPath}/${name}` : name;
    setEditPath(path);
    setEditText("");
    setReadOnly(false);
    setNewName("");
    setWsNotice("");
    setWsError("");
  }

  const [query] = useSearchParams();
  const { profile: selectedProfile } = useProfileScope();
  const profile = query.get("profile") ?? selectedProfile;

  return (
    <div className="flex flex-col gap-3">
      <AgentWorkspacePreview key={profile} profile={profile} />
      <OmCard className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3">
          <p className="text-[14px] font-semibold">Computer files</p>
          <div className="flex items-center gap-2">
            {wsLoading ? <Spinner /> : null}
            <OmButton small icon={RefreshCw} onClick={loadWs} disabled={wsLoading}>
              Refresh
            </OmButton>
          </div>
        </div>
        <p className="text-[12px] text-muted-foreground">
          Confined to the Qubit canvas host (state-home <span className="font-mono">canvas/</span>).
          Creates and saves are confirmed first; traversal is refused.
        </p>
        <OmErrorNotice error={wsError} />
        {wsNotice ? (
          <p className="text-[12px]" role="status">
            {wsNotice}
          </p>
        ) : null}

        <div className="flex items-center gap-2">
          <OmButton
            small
            icon={ArrowLeft}
            disabled={!wsPath || wsBusy}
            onClick={() => setWsPath(wsPath.split("/").slice(0, -1).join("/"))}
            ariaLabel="Up one folder"
          >
            Up
          </OmButton>
          <p className="min-w-0 flex-1 truncate font-mono text-[12px]">
            /{wsPath || ""}
          </p>
        </div>

        {directoryTruncated ? <p role="status">Only part of this folder is shown.</p> : null}
        {wsLoading || (wsError && !wsDir.length) ? null : wsDir.length === 0 ? (
          <OmEmpty
            icon={Folder}
            title="Folder is empty"
            detail="Create a file or folder below."
          />
        ) : (
          <div className="flex flex-col">
            {wsDir.map((row) => (
              <div
                key={row.path}
                className="flex items-center gap-[14px] border-b border-border py-[10px]"
              >
                <OmIconBox>
                  {row.kind === "directory" ? (
                    <Folder size={18} />
                  ) : (
                    <FileText size={18} />
                  )}
                </OmIconBox>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-mono text-[12px]">{row.path}</p>
                  {typeof row.size === "number" ? (
                    <p className="text-[11px] text-muted-foreground">
                      {row.size} bytes
                    </p>
                  ) : null}
                </div>
                <OmButton
                  small
                  disabled={wsBusy}
                  onClick={() =>
                    row.kind === "directory" ? setWsPath(row.path) : openWs(row.path)
                  }
                  ariaLabel={`Open ${row.path}`}
                >
                  {row.kind === "directory" ? "open" : "edit"}
                </OmButton>
              </div>
            ))}
          </div>
        )}

        {editPath !== null ? (
          <div className="flex flex-col gap-2 border-t border-border pt-3">
            <p className="font-mono text-[12px]">{editPath}</p>
            {readOnly ? <p role="status">Preview shortened by the server. Editing is unavailable for this file.</p> : null}
            <Textarea
              label={`Contents of ${editPath}`}
              disabled={readOnly || wsBusy}
              rows={10}
              value={editText}
              onChange={(v) => setEditText(v)}
            />
            <div className="flex flex-wrap gap-2">
              <OmButton primary busy={wsBusy} disabled={readOnly || wsBusy} onClick={saveWs}>
                Save file
              </OmButton>
              <OmButton
                disabled={wsBusy}
                onClick={() => {
                  setEditPath(null);
                  setEditText("");
                }}
              >
                Close editor
              </OmButton>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-end gap-2 border-t border-border pt-3">
            <div className="min-w-[160px] flex-1">
              <OmField
                label="New file name"
                value={newName}
                onChange={setNewName}
                mono
                ariaLabel="New file name"
              />
            </div>
            <OmButton
              small
              disabled={!newName.trim() || wsBusy}
              onClick={newFile}
              icon={FilePlus}
            >
              New file
            </OmButton>
            <div className="min-w-[160px] flex-1">
              <OmField
                label="New folder name"
                value={newFolder}
                onChange={setNewFolder}
                mono
                ariaLabel="New folder name"
              />
            </div>
            <OmButton
              small
              disabled={!newFolder.trim() || wsBusy}
              onClick={mkdirWs}
              icon={FolderPlus}
            >
              New folder
            </OmButton>
          </div>
        )}
      </OmCard>
      <ConfirmDialog
        open={fileApproval !== null}
        title={fileApproval?.title ?? "Confirm file change"}
        description={fileApproval ? `/${fileApproval.path}` : undefined}
        onCancel={() => settleFileApproval(false)}
        onConfirm={() => settleFileApproval(true)}
      />
    </div>
  );
}

function ComputerBrowser() {
  const [connection, setConnection] = useState<BrowserConnectionStatus>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const request = useRef<AbortController | null>(null);
  const refresh = useCallback(async () => {
    request.current?.abort();
    const current = new AbortController();
    request.current = current;
    setLoading(true);
    setError("");
    try {
      const status = await getBrowserConnectionStatus(current.signal);
      if (!current.signal.aborted) setConnection(status);
    } catch (e) {
      if (!current.signal.aborted) {
        setConnection(undefined);
        setError(refusalOrError(e, "Could not check the browser connection."));
      }
    } finally {
      if (!current.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => request.current?.abort();
  }, [refresh]);

  const [query] = useSearchParams();
  const { profile: selectedProfile } = useProfileScope();
  const profile = query.get("profile") ?? selectedProfile;
  const chatTarget = profile
    ? `/qubit-chat?${new URLSearchParams({ profile })}`
    : "/qubit-chat";

  return (
    <div className="flex flex-col gap-4">
      <OmCard tone="sky" className="flex flex-wrap items-center gap-3 p-[18px]">
        <Monitor size={28} />
        <div className="min-w-0 flex-1">
          <p role="status" className="text-[15px] font-semibold">
            {loading ? "Checking browser connection…" : error ? "Browser status unavailable"
              : connection?.connected ? "Browser connected" : "Browser disconnected"}
          </p>
          {!loading && connection?.code ? (
            <p className="text-[13px] text-muted-foreground">{connection.code}</p>
          ) : null}
        </div>
        <OmButton small icon={RefreshCw} busy={loading} onClick={() => void refresh()}>
          Refresh browser
        </OmButton>
      </OmCard>
      <OmErrorNotice error={error} />
      <OmCard className="flex flex-col gap-3">
        <p className="text-sm text-muted-foreground">
          To ask Qubit to open a website, start a conversation in Chat.
        </p>
        <Link className="self-start text-sm underline" to={chatTarget}>Open Qubit Chat</Link>
      </OmCard>
    </div>
  );
}

/* --------------------------------------------------------- ComputerShell */

const COMPUTER_TABS = [
  { id: "browser", label: "Browser" },
  { id: "terminal", label: "Terminal" },
  { id: "files", label: "Files" },
];

/**
 * The full computer surface body (upstream `ComputerSheet`): a tab bar across
 * Browser / Terminal / Files. Browser tab reports the real connection status
 * and is honest that Qubit exposes no browser-session create backend.
 */
export function ComputerWorkspace() {
  const [query, setQuery] = useSearchParams();
  const selectedTab = Math.max(0, COMPUTER_TABS.findIndex((tab) => tab.id === query.get("panel")));
  const selectTab = (next: number) => {
    if (next === selectedTab) return;
    const updated = new URLSearchParams(query);
    if (next === 0) updated.delete("panel");
    else updated.set("panel", COMPUTER_TABS[next].id);
    setQuery(updated);
  };
  const handleTabKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const total = COMPUTER_TABS.length;
    let next: number;
    switch (event.key) {
      case "ArrowLeft":
        next = (selectedTab + total - 1) % total;
        break;
      case "ArrowRight":
        next = (selectedTab + 1) % total;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = total - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
    selectTab(next);
  };
  const [status, setStatus] = useState<ComputerStatus>();
  const [statusError, setStatusError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const loadStatus = useCallback(async () => {
    setRefreshing(true);
    try {
      const s = await getComputerStatus();
      setStatus(s);
      setStatusError("");
    } catch (e) {
      setStatusError(refusalOrError(e, "Computer status failed."));
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const available = status?.controlState === "AVAILABLE";

  return (
    <div className="flex flex-col gap-5">
      <div
        role="tablist"
        aria-label="Computer panels"
        onKeyDown={handleTabKey}
        className="settings-section__actions min-w-0 flex-wrap"
        data-testid="computer-panels"
      >
        {COMPUTER_TABS.map((tab, index) => (
          <button
            key={tab.id}
            id={`computer-tab-${tab.id}`}
            role="tab"
            type="button"
            aria-selected={index === selectedTab}
            aria-controls="computer-panel"
            tabIndex={index === selectedTab ? 0 : -1}
            onClick={() => selectTab(index)}
            className={cn("btn btn--ghost btn--sm", index === selectedTab && "active")}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <OmErrorNotice error={statusError} />

      <div id="computer-panel" role="tabpanel" aria-labelledby={`computer-tab-${COMPUTER_TABS[selectedTab].id}`}>
        {selectedTab === 0 ? (
          <ComputerBrowser />
        ) : (
          <LinuxWorkspace tab={selectedTab === 2 ? "Files" : "Terminal"} />
        )}
      </div>

      <div className="flex items-center gap-3">
        <OmButton
          small
          icon={RefreshCw}
          busy={refreshing}
          onClick={() => void loadStatus()}
          ariaLabel="Refresh computer status"
        >
          Refresh computer
        </OmButton>
        <OmChip tone={available ? "green" : "neutral"}>
          {refreshing ? "Checking desktop control…" : statusError ? "Desktop status unavailable"
            : available ? "Desktop control available" : "Desktop control unavailable"}
        </OmChip>
      </div>
    </div>
  );
}
