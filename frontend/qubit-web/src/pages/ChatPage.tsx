/**
 * Qubit Chat — the dashboard `/chat` surface.
 *
 * Qubit owns a single event path: SSE plus the native agent turn
 * at `POST /api/qubit/chat/stream` (the same `voicebridge.chat_transport`
 * module the non-streaming turn, CLI, and voice use). Raw shell/PTY
 * WebSockets are refused by Qubit policy (`PTY_NO_SHELL`), so this page never
 * opens `/api/pty`. The transcript is server-backed: it loads from the
 * persisted chat-session store (`GET /api/qubit/chat/sessions/<id>/messages`)
 * and streams deltas over SSE, so a reload restores the real conversation.
 * Includes loading/empty/error/retry states, optional browser voice input,
 * and the sessions switcher.
 */

import { Button, FileField, HoverTooltip, ListItem, Select, Textarea, emitFx } from "@/sakuga/ui";
import { ProfileChatApprovalBanner } from "./ProfileChatApprovalBanner";
import { Button as NativeButton } from "@nous-research/ui/ui/components/button";
import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { Typography } from "@nous-research/ui/ui/components/typography/index";
import {
  ArrowUpRight,
  Bug,
  Code,
  Copy,
  FileText,
  GitBranch,
  Globe,
  ImagePlus,
  Mic,
  PanelRightClose,
  PanelRightOpen,
  RotateCcw,
  Search,
  Send,
  SlidersHorizontal,
  Square,
  Terminal,
  Wrench,
} from "lucide-react";
import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type ClipboardEvent as ReactClipboardEvent,
} from "react";
import { useSearchParams } from "react-router";

import {
  ChatSessionList,
  FRESH_CHAT_SESSION_ID,
} from "@/components/ChatSessionList";
import { ChatSessionArtifacts } from "@/components/ChatSessionArtifacts";
import { MangaChatLoader } from "@/components/MangaChatLoader";
import { ChatToolsSummary } from "@/components/ChatToolsSummary";
import { Markdown } from "@/components/Markdown";
import { firstFileFromTransfer, firstImageFromClipboard } from "@/lib/chatImagePaste";
import { copyTextToClipboard } from "@/lib/clipboard";
import { formatLearnCommand, useLearnSeedHandoff } from "@/lib/learn-handoff";
import { readChatPanelCollapsed, writeChatPanelCollapsed } from "@/lib/chat-panel-collapsed";

// Lazily loaded so the informational dashboard event WebSocket (opened by
// ChatSidebar) is code-split out of the normal-chat chunk and never runs on a
// plain chat turn (the raw-PTY/code-1006 reconnect regression).
const ChatSidebar = lazy(() =>
  import("@/components/ChatSidebar").then((m) => ({ default: m.ChatSidebar })));
import { usePageHeader } from "@/contexts/usePageHeader";
import { useProfileScope } from "@/contexts/useProfileScope";
import { sessionResumeHref } from "@/lib/session-resume-href";
import { useI18n } from "@/i18n";
import {
  api,
  CHAT_REASONING_LEVELS,
  streamChatTurn,
  withBackoff,
  type ChatStoreMessage,
  type ChatStreamEvent,
  type PendingConfirmation,
} from "@/lib/api";
import {
  asSpeechRecognition,
  BROWSER_PRIVACY_NOTICE,
  joinTranscript,
  LOCAL_PRIVACY_NOTICE,
  terminalCaptureAvailable,
  type ActiveVoiceEngine as ControllerActiveEngine,
} from "@/lib/voice";
import { useTranscriptionController } from "@/hooks/useTranscriptionController";
import { useDesktopVoiceHelper } from "@/hooks/useDesktopVoiceHelper";
import { useChatActivity } from "@/hooks/useChatActivity";
import { useChatLiveEvents } from "@/hooks/useChatLiveEvents";
import { chatModelSelection, type ChatModelSelection, type ChatSessionFrame } from "@/lib/chatLiveEvents";
import { shouldRemountSessionList } from "@/components/chatLiveListPolicy";
import { ChatWorkPanel } from "@/components/ChatWorkPanel";
import { ContextRing } from "@/components/chat/ContextRing";
import { contextPercent } from "@/components/chat/contextRingMath";
import { PlateModuleHead } from "@/components/PlateModuleHead";
import { ReadAloudButton } from "@/components/ReadAloudButton";
import { CommandPalette } from "@/components/CommandPalette";
import { ReportList } from "@/components/ReportList";
import { cn } from "@/lib/utils";
import { type PaletteItem } from "@/lib/commandPalette";
import {
  atTokenAt,
  filterSlashCommands,
  mergeSlashCatalog,
  slashCompletionFor,
  slashCompletionText,
  slashTokenAt,
  SLASH_COMMANDS,
  type SlashCommandItem,
} from "@/lib/slashCommands";
import { voiceEdit, type VoiceSessionMode } from "@/lib/voiceEdit";
import { PluginSlot } from "@/plugins";
import "./ChatPage.css";
import "./ChatPage.studio.css";
import "./ChatPage.conversation.css";

interface ChatMessage {
  rowId?: number;
  reasoningTokens?: number;
  thought?: string;
  role: "user" | "assistant";
  text: string;
  /** Small render-time metadata line (model / elapsed). */
  meta?: string;
  /** A36: tool/system rows are rendered distinctly, not as assistant prose. */
  kind?: "message" | "tool";
  toolName?: string;
  /** Wave C/D1: a finished /chat-worker build report (markdown + sources). */
  report?: boolean;
  /** Full /chat-worker report body when `text` is the concise summary. */
  reportText?: string;
  /** Wave C web-branch source URLs, rendered under the reply. */
  sources?: string[];
  /** Wave C build-task key this message reports on. */
  taskKey?: string;
}

/** Wave C/D1: live /chat-worker build state from `progress` stream frames. */
interface TaskProgress {
  key: string;
  status: string;
  detail?: string;
}

/** A36: map a tool name to a bounded icon (no per-tool registry invented). */
function ToolIcon({ name }: { name?: string }) {
  const n = (name ?? "").toLowerCase();
  if (n.includes("terminal") || n.includes("shell") || n.includes("bash")) {
    return <Terminal className="h-3.5 w-3.5" />;
  }
  if (n.includes("file") || n.includes("read") || n.includes("write")) {
    return <FileText className="h-3.5 w-3.5" />;
  }
  if (n.includes("search") || n.includes("grep") || n.includes("find")) {
    return <Search className="h-3.5 w-3.5" />;
  }
  if (
    n.includes("browser") ||
    n.includes("http") ||
    n.includes("web") ||
    n.includes("fetch")
  ) {
    return <Globe className="h-3.5 w-3.5" />;
  }
  if (n.includes("code") || n.includes("python") || n.includes("edit")) {
    return <Code className="h-3.5 w-3.5" />;
  }
  return <Wrench className="h-3.5 w-3.5" />;
}

function lastUsage(rows: ChatStoreMessage[]) {
  const reply = [...rows].reverse().find(row => row.role === "assistant");
  const used = Number(reply?.meta?.context_tokens ?? reply?.meta?.prompt_tokens);
  return used > 0 && Number.isFinite(used) ? used : null;
}

function speedLabel(usage?: { completion_tokens?: number; decode_tps?: number; first_text_ms?: number }) {
  const count = usage?.completion_tokens;
  const decode = usage?.decode_tps;
  const first = usage?.first_text_ms;
  return [
    count && count > 0 && Number.isFinite(count) ? count + " output tokens" : "",
    decode && decode > 0 && Number.isFinite(decode) ? decode.toFixed(1) + " tok/s generation" : "",
    first != null && first >= 0 && Number.isFinite(first) ? (first / 1000).toFixed(2) + "s to first text" : "",
  ].filter(Boolean).join(" · ");
}

/** Map a persisted chat-store message to a render message. */
function toChatMessage(message: ChatStoreMessage): ChatMessage {
  const meta = (message.meta ?? {}) as {
    model?: string;
    elapsed_ms?: number;
    completion_tokens?: number;
    reasoning_tokens?: number;
    decode_tps?: number;
    first_text_ms?: number;
    tool_name?: string;
    tool_calls?: unknown;
    route?: string;
    task?: string;
    phase?: string;
    sources?: unknown;
  };
  const parts = [
    speedLabel(meta),
    meta.model ? `model=${meta.model}` : "",
    meta.elapsed_ms != null ? `elapsed=${meta.elapsed_ms}ms` : "",
  ].filter(Boolean);
  const isTool =
    message.role === "tool" ||
    message.role === "system" ||
    Boolean(meta.tool_name) ||
    Array.isArray(meta.tool_calls);
  // A persisted /chat-worker build turn carries meta.route="task" + meta.task;
  // keep it rendering as a report with its task key + /chat link after a
  // reload (the live stream sets these, but the reload path must too — the
  // store persists the envelope in the message sidecar). The transient
  // "Working on it in /chat (task …)" starter row shares the envelope
  // (phase "started") but is NOT the report: the report index lists only the
  // finished report and terminal states, never the placeholder.
  const isTask =
    meta.route === "task" && Boolean(meta.task) && meta.phase !== "started";
  const sources = Array.isArray(meta.sources)
    ? meta.sources.filter((s): s is string => typeof s === "string")
    : undefined;
  return {
    reasoningTokens: meta.reasoning_tokens,
    rowId: typeof message.meta?.id === "number" ? message.meta.id : undefined,
    role: message.role === "user" ? "user" : "assistant",
    text: message.content ?? "",
    meta: parts.join(" ") || undefined,
    kind: isTool ? "tool" : "message",
    toolName: meta.tool_name ? String(meta.tool_name) : undefined,
    report: isTask || undefined,
    taskKey: isTask ? String(meta.task) : undefined,
    sources: sources && sources.length > 0 ? sources : undefined,
  };
}

/** Build the small metadata line for a streamed assistant reply. */
function streamMeta(event: ChatStreamEvent): string | undefined {
  const applied = event.receipt?.reasoning_applied;
  const parts = [
    speedLabel(event.receipt?.usage),
    event.receipt?.model ? `model=${event.receipt.model}` : "",
    event.elapsed_ms != null ? `elapsed=${event.elapsed_ms}ms` : "",
    applied?.level
      ? `reasoning=${applied.level}` +
        (typeof applied.max_tokens === "number"
          ? `(${applied.max_tokens})`
          : "")
      : "",
  ].filter(Boolean);
  return parts.join(" ") || undefined;
}

/** Client-side guard mirroring the server's level set (server re-validates). */
function normalizeReasoning(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const key = value.trim().toLowerCase();
  return CHAT_REASONING_LEVELS.some((l) => l.id === key) ? key : null;
}

/**
 * Best-effort read of a bounded pending-confirmation signal from a turn event
 * or a session-load response. Returns null when the field is absent or empty,
 * so callers can both SET (truthy) and CLEAR (falsy) from the same helper.
 */
function extractPendingConfirm(source: {
  pending_confirmation?: PendingConfirmation | null;
}): PendingConfirmation | null {
  const pending = source?.pending_confirmation;
  if (!pending || typeof pending !== "object") return null;
  const action_summary =
    typeof pending.action_summary === "string" && pending.action_summary
      ? pending.action_summary
      : undefined;
  const staged_ms =
    typeof pending.staged_ms === "number" ? pending.staged_ms : undefined;
  if (action_summary === undefined && staged_ms === undefined) return null;
  return { action_summary, staged_ms };
}

const STORAGE_PREFIX = "qubit.chat.transcript.";
const SESSION_KEY = "qubit.chat.session";
const DEFAULT_SESSION = "dashboard-chat";
/** How often a followed voice session re-reads its persisted transcript. */
const VOICE_LIVE_POLL_MS = 2000;

/** True when a chat-session id belongs to the voice bridge (`voice-*`). The
 *  desktop helper routes Right-Ctrl / wake turns to a `voice-*` session
 *  (`voicebridge/desktop_helper.py` `_DEFAULT_VOICE_SESSION`), so the prefix is
 *  the stable contract for "this session receives voice turns". */
function isVoiceSessionId(id: string | null | undefined): boolean {
  return typeof id === "string" && id.startsWith("voice-");
}

/**
 * Newest `voice-*` session id from a chat-session list, or null. "Newest" is
 * the greatest last_active/started_at; a list with no timestamps falls back to
 * the first voice row. Pure and non-fabricating — an empty list yields null.
 */
function pickNewestVoiceSession(
  sessions:
    | Array<{ id?: string; last_active?: number; started_at?: number }>
    | null
    | undefined,
): string | null {
  const voices = (sessions ?? []).filter((s) => isVoiceSessionId(s?.id));
  if (voices.length === 0) return null;
  const ts = (s: { last_active?: number; started_at?: number }) =>
    s.last_active ?? s.started_at ?? 0;
  const newest = voices.reduce((best, s) => (ts(s) > ts(best) ? s : best));
  return newest.id ?? null;
}

/** Voice-session namespace + retention, read from the settings view. */
interface VoiceSessionInfo {
  mode: VoiceSessionMode;
  ttlS: number;
  maxMessages: number;
  maxSessions: number;
}

/** Compact retention summary for the live-voice control, e.g.
 *  "keep 50 · 24h TTL · 200 msgs". Pure and total. */
function formatVoiceRetention(info: VoiceSessionInfo): string {
  const ttl =
    info.ttlS % 86400 === 0
      ? `${info.ttlS / 86400}d`
      : info.ttlS % 3600 === 0
        ? `${info.ttlS / 3600}h`
        : info.ttlS % 60 === 0
          ? `${info.ttlS / 60}m`
          : `${info.ttlS}s`;
  return `keep ${info.maxSessions} · ${ttl} TTL · ${info.maxMessages} msgs`;
}


/**
 * Stable per-mount channel id for the A31 side panel. Qubit ties this to the
 * embedded TUI's PTY child; Qubit has no PTY child (PTY_NO_SHELL), so the
 * ChatSidebar event feed is informational and the id only needs to be unique
 * to this dashboard tab so sibling tabs never share a feed.
 */
function generateChatChannel(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `qubit-chat-${crypto.randomUUID()}`;
  }
  return `qubit-chat-${Math.random().toString(36).slice(2)}-${Date.now().toString(36)}`;
}

function storageGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function storageSet(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* private mode / quota — best-effort */
  }
}

type NextTurnOptions = { model?: string; provider?: string; reasoning?: string };
type PendingProfileTurn = { id: string; text: string; image?: true; options?: NextTurnOptions; retryOf?: string };

const NextTurnModelPicker = lazy(() => import("@/components/ModelPickerDialog")
  .then(({ ModelPickerDialog }) => ({ default: ModelPickerDialog })));

function savedProfileTurn(key: string): PendingProfileTurn | null {
  try {
    const turn = JSON.parse(window.sessionStorage.getItem(key) || "null");
    return turn && typeof turn.id === "string" && typeof turn.text === "string" ? turn : null;
  } catch {
    return null;
  }
}

/**
 * Read-through transcript cache. The server chat store
 * (`/api/qubit/chat/sessions/<id>/messages`) is authoritative and always
 * revalidated on session change; this cache only paints the last-known
 * transcript instantly (and covers an offline reload). It is never treated
 * as the source of truth for a turn.
 */
function loadTranscript(session: string): ChatMessage[] {
  const raw = storageGet(STORAGE_PREFIX + session);
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (m): m is ChatMessage =>
        !!m &&
        typeof m === "object" &&
        ((m as ChatMessage).role === "user" ||
          (m as ChatMessage).role === "assistant") &&
        typeof (m as ChatMessage).text === "string",
    );
  } catch {
    return [];
  }
}

function saveTranscript(session: string, messages: ChatMessage[]): void {
  storageSet(STORAGE_PREFIX + session, JSON.stringify(messages.slice(-200), (key, value) => key === "thought" ? undefined : value));
}


/** Extract a typed code/detail from a fetch Error("<status>: <body>"). */
function parseTurnError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err ?? "turn failed");
  const sep = raw.indexOf(":");
  const body = sep >= 0 ? raw.slice(sep + 1).trim() : raw;
  try {
    const parsed = JSON.parse(body) as {
      code?: string;
      error?: string;
      detail?: string;
    };
    const code = parsed.code ?? parsed.error ?? "";
    const detail = parsed.detail ?? "";
    if (code || detail) {
      return [code && `[${code}]`, detail].filter(Boolean).join(" ");
    }
  } catch {
    /* non-JSON body — return as-is */
  }
  return body || raw;
}

/**
 * Default ask submitted with a pasted/dropped image when the composer is empty.
 * Mirrors the server's `_vision_turn_text` default so the transcript's user
 * bubble matches what the agent was asked.
 */
const DEFAULT_IMAGE_ASK = "What is in this image, and what should I know about it?";

type VoiceEngine = "browser" | "local" | "terminal" | "auto";

const VOICE_ENGINES = ["auto", "browser", "local", "terminal"] as const;

/** Canonical `voice.input_engine` semantics; unknown/missing fails to `auto`. */
function normalizeVoiceEngine(value: unknown): VoiceEngine {
  const s = typeof value === "string" ? value.trim().toLowerCase() : "";
  return (VOICE_ENGINES as readonly string[]).includes(s)
    ? (s as VoiceEngine)
    : "auto";
}

function localCaptureAvailable(): boolean {
  if (typeof navigator === "undefined") return false;
  const md = navigator.mediaDevices as MediaDevices | undefined;
  return typeof md?.getUserMedia === "function";
}

const HTML_TAG_RE = /<\/?[a-z][\s\S]*>/i;

/**
 * A37 — sandboxed HTML preview. Assistant text that contains markup can be
 * previewed inside a maximally-restricted iframe (`sandbox=""`): scripts,
 * forms, popups, top-navigation and same-origin access are all disabled, so a
 * generated page cannot reach the dashboard session. Non-HTML text renders
 * nothing (the transcript's plain-text view is already the safe projection).
 */
function SandboxedHtmlPreview({ html }: { html: string }) {
  if (!HTML_TAG_RE.test(html)) return null;
  return (
    <details className="mt-2 border border-border/50 bg-background-base/40 px-2 py-1.5">
      <summary className="cursor-pointer text-xs text-text-secondary">
        HTML preview (sandboxed)
      </summary>
      <iframe
        title="Sandboxed HTML preview"
        srcDoc={html}
        sandbox=""
        referrerPolicy="no-referrer"
        className="mt-2 h-40 w-full rounded-sm border border-border bg-white"
      />
      <p className="mt-1 text-xs text-text-tertiary">
        Scripts, forms, popups and same-origin access are disabled by the
        sandbox.
      </p>
    </details>
  );
}

/** Upper bound on assistant-report rows in the Ctrl-K catalog. */
const MAX_PALETTE_REPORTS = 50;

function ThoughtPanel({ text, live = false }: { text: string; live?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  useEffect(() => {
    const node = box.current;
    if (node && live && follow.current) node.scrollTop = node.scrollHeight;
  }, [text, live]);
  return <details className="qchat-thought" open={live}>
    <summary>{live ? "Thinking…" : "Thinking"}</summary>
    <div ref={box} tabIndex={0} onScroll={e => {
      const el = e.currentTarget;
      follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 32;
    }}>{text}</div>
  </details>;
}

export default function ChatPage({ isActive = true }: { isActive?: boolean }) {
  const { profile, currentProfile } = useProfileScope();
  const routed = Boolean(profile && profile !== "current" && profile !== currentProfile);
  return <ProfileChatPage key={profile} isActive={isActive} scopedProfile={profile} routed={routed} />;
}

function ProfileChatPage({ isActive, scopedProfile, routed }: {
  isActive: boolean;
  scopedProfile: string;
  routed: boolean;
}) {
  const { setTitle } = usePageHeader();
  const { t } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();

  const resumeParam = searchParams.get("resume");
  // Read the CURRENT URL target from async callbacks (a New-chat mint can
  // settle after the operator has already picked another session). Kept in a
  // ref updated every render so the mint compares against what is on screen
  // now, not the value captured when the request started.
  const resumeParamRef = useRef<string | null>(null);
  resumeParamRef.current = resumeParam;
  const scopePrefix = scopedProfile ? `${encodeURIComponent(scopedProfile)}/` : "";
  const pointerKey = SESSION_KEY + (scopePrefix ? `.${scopePrefix}` : "");
  const session = useMemo(
    () => (resumeParam || storageGet(pointerKey) || DEFAULT_SESSION).slice(0, 80),
    [pointerKey, resumeParam],
  );
  const transcriptKey = scopePrefix + session;
  const recoveryKey = `qubit.chat.pending.${transcriptKey}`;
  const pendingTurnRef = useRef<{ key: string; turn: PendingProfileTurn } | null>(null);
  const [pendingProfileTurn, setPendingProfileTurn] = useState(pendingTurnRef.current);
  const currentRecovery = pendingProfileTurn?.key === recoveryKey ? pendingProfileTurn.turn : null;
  const [recoveryNotice, setRecoveryNotice] = useState("");
  const [retrySubmission, setRetrySubmission] = useState("");
  const retryPermission = useRef("");
  const [recovering, setRecovering] = useState(false);
  const recoveryLock = useRef(false);
  const rememberTurn = useCallback((turn: PendingProfileTurn | null) => {
    const entry = turn ? { key: recoveryKey, turn } : null;
    pendingTurnRef.current = entry;
    setPendingProfileTurn(entry);
    try {
      if (turn) window.sessionStorage.setItem(recoveryKey, JSON.stringify(turn));
      else window.sessionStorage.removeItem(recoveryKey);
    } catch {
      // The pending ID remains in memory if storage is unavailable.
    }
  }, [recoveryKey]);
  useEffect(() => {
    if (routed) rememberTurn(savedProfileTurn(recoveryKey));
    setRecoveryNotice("");
    retryPermission.current = "";
    setRetrySubmission("");
  }, [recoveryKey, rememberTurn, routed]);
  const readMessages = useCallback((id: string, limit?: number) => {
    if (scopedProfile) return api.getChatSessionMessages(id, limit ?? 500, scopedProfile);
    return limit === undefined ? api.getChatSessionMessages(id) : api.getChatSessionMessages(id, limit);
  }, [scopedProfile]);
  // The transcription controller is created once; this ref lets the local/
  // terminal adapter read the *current* session id for the STT request without
  // recreating the controller on every session change.
  const sessionRef = useRef(session);
  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  // ── Live voice follow ────────────────────────────────────────────────
  // `voice-*` sessions receive the desktop helper's Right-Ctrl / wake turns.
  // While such a session is open (and the operator has not turned following
  // off), the transcript re-reads the SAME server store it already loads from
  // and appends only the new rows — no reload, no new backend route, no PTY.
  const isVoiceSession = isVoiceSessionId(session);
  const [followVoice, setFollowVoice] = useState(true);
  const [newestVoiceSession, setNewestVoiceSession] = useState<string | null>(
    null,
  );
  // Voice-session namespace + retention for the live control. Best-effort:
  // a failed/unavailable settings read shows the mode note only, never a
  // fabricated default presented as truth.
  const [voiceSessionInfo, setVoiceSessionInfo] = useState<VoiceSessionInfo | null>(
    null,
  );
  const [voiceSessionInfoError, setVoiceSessionInfoError] = useState(false);
  const followLiveVoice = isActive && isVoiceSession && followVoice;
  // The number of server rows already merged into `messages` for the open
  // session (index-based dedupe: a poll appends only `slice(known)`).
  const voiceSyncedRef = useRef(0);
  const voiceSyncBusyRef = useRef(false);
  // True only once the open session's transcript has settled, so a poll can
  // never race the initial load and duplicate its rows.
  const transcriptReadyRef = useRef(false);

  const [messages, setMessages] = useState<ChatMessage[]>(() =>
    loadTranscript(transcriptKey),
  );
  const [transcriptSession, setTranscriptSession] = useState(session);
  const [legacySession, setLegacySession] = useState<string | null>(null);
  const [copyingHistory, setCopyingHistory] = useState(false);
  const historyCopy = useRef<{ key: string; requestId: string; busy: boolean } | null>(null);
  const [transcriptState, setTranscriptState] = useState<
    "loading" | "ready" | "error"
  >("loading");
  const readOnlyHistory = routed && legacySession === session;
  const canCompose = !readOnlyHistory && (
    !routed || !resumeParam || (transcriptSession === session && transcriptState === "ready")
  );
  // A ?resume= id that is NOT a Qubit-chat session (e.g. a canonical /chat
  // worker id): don't hijack this page's conversation — offer to open it in
  // the /chat terminal instead. Null when the current session is ours.
  const [foreignSession, setForeignSession] = useState<string | null>(null);
  const [thoughtText, setThoughtText] = useState("");
  const [streamingText, setStreamingText] = useState("");
  const [input, setInput] = useState("");
  // Slash catalog: the static registry table merged over ONCE with the live
  // unified catalog (`GET /api/chat/slash-commands` — registry + /skill-*,
  // /plugin-*, /mcp-*, /toolset-*). Best-effort: a failed read keeps the
  // static table, so the popup never breaks when the backend is restarting.
  const [slashCatalog, setSlashCatalog] =
    useState<SlashCommandItem[]>(SLASH_COMMANDS);
  useEffect(() => {
    let alive = true;
    // Optional-chained: older cached bundles and unit mocks may not expose
    // the method; the static table is the fallback either way.
    const read = api.getChatSlashCommands?.();
    if (!read) return;
    read
      .then((res) => {
        if (!alive) return;
        setSlashCatalog(mergeSlashCatalog(res?.commands));
      })
      .catch(() => {
        /* offline fallback: the static registry table stays */
      });
    return () => {
      alive = false;
    };
  }, []);
  // Slash autocomplete selection + Esc-dismissal (single-token "/" prefix
  // only; see `slashVisible` below).
  const [slashIndex, setSlashIndex] = useState(0);
  const [slashDismissedFor, setSlashDismissedFor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [assistantActivity, setAssistantActivity] = useState<"thinking" | "summarizing" | "image">("thinking");
  // D1 Task 5: the live /chat-worker build card. Set from `progress` frames,
  // marked done from the task `done` receipt; cleared on the next send.
  const [taskProgress, setTaskProgress] = useState<TaskProgress | null>(null);
  // A bounded "awaiting confirmation" signal: the shared backend has a live
  // staged action that needs an explicit yes/no. Set from turn events (and
  // restored from session load); cleared when a turn resolves without the
  // signal or when the session changes. The Confirm/Cancel affordance reuses
  // the normal `send` path, so it settles through the same backend confirm.
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmation | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  const [retryText, setRetryText] = useState<string | null>(null);
  const [failedProfileTurn, setFailedProfileTurn] = useState<{ key: string; turn: PendingProfileTurn } | null>(null);
  // Live transcription (one controller for browser/local/terminal). The
  // snapshot drives the composer, status strip and Right-Ctrl/push-to-talk.
  const { controller, snapshot: voice } = useTranscriptionController({
    sessionId: () => sessionRef.current,
  });
  // True when the system-wide desktop helper is running and owns Right-Ctrl;
  // then this page yields the hotkey to it (still types into this composer).
  const desktopHelperLive = useDesktopVoiceHelper(isActive);
  // `voice.input_engine` (auto | browser | local | terminal) is the persisted
  // selection; it never changes the model, session, tools, policy, audit,
  // confirmation, or e-stop path.
  const [inputEngine, setInputEngine] = useState<VoiceEngine>("auto");
  // Informational (non-error) status, e.g. a backend-cancelled turn. Kept
  // separate from the transcription error so a cancellation is not styled as
  // a failure.
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [model, setModel] = useState<string | null>(null);
  // The ACTIVE SESSION's own stored model (``sessions.model``), distinct from
  // the global default ``model`` state above. ``/qubit-chat`` owns its model
  // per session — like ``/chat`` (which passes its PTY grant) — so the side
  // panel must show THIS session's model, not the config default. Read from
  // ``GET /api/qubit/chat/sessions/:id`` on session load and after a pick.
  const [sessionModel, setSessionModel] = useState<ChatModelSelection | null>(null);
  // Some OpenAI-compatible servers omit capabilities. Only explicit false rules effort out.
  const [routeInfo, setRouteInfo] = useState({ key: "", provider: "" });
  const [supportsReasoning, setSupportsReasoning] = useState(false);
  const [chatSettings, setChatSettings] = useState(false);
  const settingsTrigger = useRef<HTMLButtonElement>(null);
  //   `contextWindow` — the model's effective window from
  //     `GET /api/model/info` (`effective_context_length`); 0 = unknown.
  //   `lastPromptTokens` — the size of the LAST prompt from the turn's
  //     `done` receipt (`receipt.usage.prompt_tokens`); null = not measured.
  // The percentage is `lastPromptTokens / contextWindow`. It is deliberately
  // never derived from the session's cumulative `input_tokens`, which sum
  // across every turn and would report past 100% on any long conversation.
  const [contextWindow, setContextWindow] = useState(0);
  const [lastPromptTokens, setLastPromptTokens] = useState<number | null>(null);
  // Reasoning selector: null = model default. Persisted per session on the
  // canonical session store (PATCH) and sent with every turn; the server
  // re-validates and receipts the applied budget.
  const [reasoning, setReasoning] = useState<string | null>(null);
  const [nextModel, setNextModel] = useState<ChatModelSelection | null>(null);
  const [nextReasoning, setNextReasoning] = useState("");
  const [nextPickerOpen, setNextPickerOpen] = useState(false);
  const nextRouteLabel = nextModel
    ? [nextModel.provider, nextModel.model].filter(Boolean).join(" / ")
    : "";

  useEffect(() => {
    setNextModel(null);
    setNextReasoning("");
    setNextPickerOpen(false);
    setLastPromptTokens(null);
  }, [session]);

  const [copyState, setCopyState] = useState<"idle" | "last" | "selection" | number | "failed">("idle");
  // A26: the Qubit chat control family includes a side-panel toggle and a
  // terminal-input control. The side panel is collapsible; the terminal input
  // is a typed refusal because Qubit policy (PTY_NO_SHELL) refuses raw shells.
  const [sidePanelOpen, setSidePanelOpen] = useState(
    () => !readChatPanelCollapsed(),
  );
  // Bumped after a New-chat mint so `ChatSessionList` remounts and refetches,
  // surfacing the freshly created session immediately (its internal fetch only
  // runs on mount / manual Refresh).
  const [sessionListNonce, setSessionListNonce] = useState(0);
  // One New-chat mint at a time. A second press while the create request is in
  // flight used to fire another POST and mint a second empty session; the
  // last response also won the URL, so a rapid double press left an orphan
  // row and a highlight that could jump. The sequence number additionally
  // fences a response that settles after the operator has picked another
  // session (that pick must win; the unused fresh row is removed).
  const freshMintSeqRef = useRef(0);
  const freshMintPendingRef = useRef(false);
  // True while the surface sits on a DELIBERATE fresh chat (New chat pressed,
  // nothing resumed yet). Drives the session panel's `activeSessionId` so it
  // renders no highlight while the mint round-trips, instead of falling back to
  // the server's `is_active` row (several sessions are legitimately live at
  // once). Cleared once a real session id resolves.
  const [freshChat, setFreshChat] = useState(false);
  const [terminalNoticeOpen, setTerminalNoticeOpen] = useState(false);
  // A31: the side panel is one `role="complementary"` "Model & tools" wrapper
  // (the pinned Qubit structure) mounting the model box and session switcher.
  const [channel] = useState<string>(generateChatChannel);
  const { seed: learnSeed, clearSeed: clearLearnSeed } = useLearnSeedHandoff(
    isActive,
    `${scopedProfile}\u0000${session}`,
  );
  // A34: transcript selection projection.
  const [selectedMessages, setSelectedMessages] = useState<Set<number>>(
    () => new Set(),
  );
  // A43: debug overlay over the canonical runtime inventory + logs.
  const [debugOpen, setDebugOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [debugState, setDebugState] = useState<
    "idle" | "loading" | "ready" | "error"
  >("idle");
  const [debugError, setDebugError] = useState<string | null>(null);
  const [debugRuntime, setDebugRuntime] = useState<string | null>(null);
  const [debugInventory, setDebugInventory] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [debugLogs, setDebugLogs] = useState<string[]>([]);
  const [images, setImages] = useState<{url: string; size: number}[]>([]);
  const readingImages = useRef(false);
  const [attachState, setAttachState] = useState<
    "idle" | "describing" | "error"
  >("idle");
  const [attachError, setAttachError] = useState<string | null>(null);
  const attachInputRef = useRef<HTMLInputElement | null>(null);

  const rightCtrlHeldRef = useRef(false);
  // D1 Task 6: mirrored into state so the listener status line re-renders.
  // Same source as the push-to-talk gate below — no new backend route.
  const [rightCtrlHeld, setRightCtrlHeld] = useState(false);
  // Controller text projection: the last committed string already merged into
  // the composer, and the last browser final already auto-sent (Chrome keeps
  // its proven send-on-final behavior).
  const lastCommittedRef = useRef("");
  const browserSentRef = useRef("");
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const followTranscriptRef = useRef(true);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const loadReqRef = useRef(0);
  // Count of transcript rows appended LOCALLY (optimistic user sends, streamed
  // replies, image turns). A transcript read compares this against the value
  // it captured when it was issued, so a read that settles late can never
  // overwrite a row the operator added in the meantime.
  const localAppendRef = useRef(0);
  // Sessions already auto-resumed in this page load, so a surviving crash marker
  // can re-issue a turn exactly once (a crash loop must not spin here).
  const resumedRef = useRef<Set<string>>(new Set());
  // Late-bound sender: the load effect that detects an interrupted turn runs
  // before `send` is defined, so it reaches it through this ref.
  const sendRef = useRef<((raw: string, activity?: "thinking" | "summarizing") => void) | null>(null);
  // True while the in-flight turn is a build/task worker turn (its `progress`
  // frames set it). The report delta must not also accumulate into the
  // streaming bubble — it is written back once as the message's reportText.
  const taskTurnRef = useRef(false);

  // Keep the session pointer stable in storage so a reload lands back on the
  // same conversation even without a ?resume= param.
  useEffect(() => {
    if (resumeParam) storageSet(pointerKey, resumeParam);
  }, [pointerKey, resumeParam]);

  // A real resolved session id means we are no longer on a deliberate fresh
  // chat, so the panel may highlight it again. Keyed on `resumeParam` (not the
  // `session` memo, which already falls back to a stored/default id) so only an
  // actual URL resume clears the flag.
  useEffect(() => {
    if (resumeParam) setFreshChat(false);
  }, [resumeParam]);

  // Mirror the resolved session into the URL (like /chat?resume=<id>) so the
  // address bar is a faithful deep link: bare /qubit-chat gains
  // ?resume=<session> on load via replace (no history spam). Guarded on
  // !resumeParam so it never loops; the session memo recomputes to the
  // identical string, so the transcript-load effect below does not re-fire. The persistent chat
  // host must leave other pages' URLs alone.
  useEffect(() => {
    if (isActive && !resumeParam && session) {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.set("resume", session);
          return next;
        },
        { replace: true },
      );
    }
  }, [isActive, resumeParam, session, setSearchParams]);

  // Load the selected session's persisted transcript from the Qubit chat
  // store (`GET /api/qubit/chat/sessions/<id>/messages`). The server store is
  // authoritative; the session list is an AUXILIARY read (newest live voice
  // session, foreign-id detection) so a slow or failing list request can never
  // strand the transcript — the reported "reload shows a blank chat until I
  // click a session in the right rail" defect, which was the transcript load
  // being gated behind the list fetch.
  //
  // A read issued here may REPLACE the transcript, but it may never discard a
  // row the operator added after it was issued: `localAppendRef` counts the
  // local appends since this effect last started, and the 404 branch below
  // uses it to keep an optimistically-appended user turn. A 404 that settles
  // after a send is a stale observation about the server, not evidence that
  // the operator's message did not happen.
  useEffect(() => {
    const myReq = ++loadReqRef.current;
    abortRef.current?.abort();
    abortRef.current = null;
    setImages([]);
    readingImages.current = false;
    setAttachState("idle");
    setAttachError(null);
    setTaskProgress(null);
    // Rows appended locally from here on belong to the operator's own actions
    // and outrank this (older) read.
    const appendsAtStart = localAppendRef.current;
    // Instant paint from the cache; the server load below replaces it.
    setMessages(loadTranscript(transcriptKey));
    setTranscriptSession(session);
    setStreamingText("");
    setError(null);
    setRetryText(null);
    setPendingConfirm(null);
    // Clear the previous turn's busy flag on ANY session switch. A turn stream
    // whose signal is aborted (which a session switch does) skips its own
    // `setBusy(false)` — see `startFresh` — so a switch made mid/after a turn
    // would otherwise leave `busy` true and strand the fresh transcript pane
    // blank until a refresh.
    setBusy(false);
    setCopyState("idle");
    setSessionModel(null);
    setSelectedMessages(new Set());
    setTranscriptState("loading");
    // Re-baseline the live-voice merge counter for this session; it is set to
    // the settled server row count once the transcript load completes.
    voiceSyncedRef.current = 0;
    transcriptReadyRef.current = false;

    // Authoritative transcript read: probe the canonical session first so a
    // not-yet-created id (the unsaved default, a fresh id) never issues a
    // transcript request (which would 404 in the console) and an id that
    // belongs to the /chat terminal is flagged foreign. The probe is
    // independent of the LIST read, so a slow or failing list can no longer
    // strand the transcript — the reported "reload shows a blank chat until I
    // click a session in the right rail" defect.
    const loadMessages = withBackoff(() => scopedProfile ? api.getChatSession(session, scopedProfile) : api.getChatSession(session), {
      shouldStop: () => loadReqRef.current !== myReq,
    })
      .then((info) => {
        if (loadReqRef.current !== myReq) return;
        setReasoning(normalizeReasoning(info.meta?.reasoning));
        setSessionModel(chatModelSelection(info.session));
        setLegacySession(info.session?.source === "dashboard" ? session : null);
        setPendingConfirm(extractPendingConfirm(info));
        return withBackoff(() => readMessages(session), {
          shouldStop: () => loadReqRef.current !== myReq,
        }).then((res) => {
          if (loadReqRef.current !== myReq) return;
          const loaded = (res.messages ?? []).map(toChatMessage);
          setLastPromptTokens(lastUsage(res.messages ?? []));
          setMessages(loaded);
          setTranscriptSession(session);
          saveTranscript(transcriptKey, loaded);
          setTranscriptState("ready");
          // The loaded rows are what a live-voice poll diffs against.
          voiceSyncedRef.current = loaded.length;
          transcriptReadyRef.current = true;
          // A turn cut short by a backend restart: re-issue it so the
          // operator does not have to retype `continue`. Guarded to once per
          // session per page load, so a crash loop cannot spin here.
          const interrupted = info.interrupted_turn;
          if ((!routed || info.session?.source !== "dashboard")
              && interrupted?.prompt && !resumedRef.current.has(session)) {
            resumedRef.current.add(session);
            sendRef.current?.(interrupted.prompt, "thinking");
          }
        });
      })
      .catch((err: unknown) => {
        // The probe 404s for an id with no server record. The unsaved default
        // is simply a fresh Qubit chat (empty composer); any OTHER id is a
        // /chat worker id — flag it foreign so the UI offers to open it there
        // and keeps this page usable.
        if (loadReqRef.current !== myReq) return;
        const message = err instanceof Error ? err.message : String(err ?? "");
        if (/\b404\b/.test(message)) {
          setForeignSession(session === DEFAULT_SESSION ? null : session);
          setReasoning(null);
          // Keep any row this page appended AFTER the probe was issued. The
          // server answered "no such session" for a read that predates the
          // operator's own turn, so clearing the transcript here deleted the
          // message they just sent — the "my message vanished" defect. A
          // failed read is not evidence the message did not happen: the local
          // rows are ours and a later read (or the turn's `done`) reconciles
          // them with the store. Only a probe with no local appends still
          // clears, which is the fresh/empty default chat it was written for.
          if (localAppendRef.current === appendsAtStart) setMessages([]);
          setTranscriptState("ready");
          voiceSyncedRef.current = 0;
          transcriptReadyRef.current = true;
          return;
        }
        throw err;
      });

    // Auxiliary list read (never gates the transcript): the newest live voice
    // session for the one-click jump. Foreign-id detection is owned by the
    // probe above, so this read never sets it (two writers would race).
    const loadList = (scopedProfile
      ? api.listChatSessions(100, 0, "", scopedProfile)
      : api.listChatSessions(100, 0))
      .then((list) => {
        if (loadReqRef.current !== myReq) return;
        setNewestVoiceSession(pickNewestVoiceSession(list.sessions));
      })
      .catch(() => {
        /* best-effort: the transcript load above already decided the state */
      });

    Promise.allSettled([loadMessages, loadList]).then(([messagesResult]) => {
      if (loadReqRef.current !== myReq) return;
      // Only a failed TRANSCRIPT read degrades the page; a failed list read
      // does not. A not-yet-created id resolves via the probe's 404 branch
      // (empty state), so anything that rejects here is a real load failure.
      if (messagesResult.status !== "rejected") return;
      const reason = messagesResult.reason;
      setTranscriptState("error");
      setError(reason instanceof Error ? reason.message : String(reason ?? "load failed"));
    });
    return () => { loadReqRef.current += 1; };
  }, [readMessages, routed, scopedProfile, session, transcriptKey]);

  // Live voice follow: while the open session is a `voice-*` session (and
  // following has not been turned off), re-read the persisted transcript on a
  // short interval and on window focus, appending only the NEW rows. Dedupe is
  // index-based via `voiceSyncedRef`, so a repeated poll of the same rows can
  // never double-append and two genuinely identical utterances ("yes", "yes")
  // are both kept. Read-only against the same store the initial load uses — no
  // new backend route, no PTY; it stops the instant the session is not a voice
  // session. Best-effort: a failed poll is swallowed and heals on the next tick.
  useEffect(() => {
    if (!followLiveVoice) return;
    let alive = true;
    const sync = () => {
      if (voiceSyncBusyRef.current || !transcriptReadyRef.current) return;
      voiceSyncBusyRef.current = true;
      readMessages(session)
        .then((res) => {
          if (!alive) return;
          const mapped = (res.messages ?? []).map(toChatMessage);
          const known = voiceSyncedRef.current;
          if (mapped.length > known) {
            const additions = mapped.slice(known);
            voiceSyncedRef.current = mapped.length;
            setMessages((prev) => prev.concat(additions));
          } else if (mapped.length < known) {
            // The store shrank (e.g. a session reset). Re-baseline without
            // dropping anything already rendered; the next poll appends anew.
            voiceSyncedRef.current = mapped.length;
          }
        })
        .catch(() => {
          /* best-effort — the next tick retries */
        })
        .finally(() => {
          voiceSyncBusyRef.current = false;
        });
    };
    const interval = setInterval(sync, VOICE_LIVE_POLL_MS);
    window.addEventListener("focus", sync);
    return () => {
      alive = false;
      clearInterval(interval);
      window.removeEventListener("focus", sync);
    };
  }, [followLiveVoice, readMessages, session]);

  // Read the voice-session namespace + retention from the settings view so the
  // live control can show the real policy. Only fetched for a `voice-*`
  // session (a normal chat has no voice control), and best-effort: any failure
  // leaves the info null so the UI shows an honest unknown rather than a
  // fabricated default.
  useEffect(() => {
    if (!isVoiceSession) return;
    let alive = true;
    (async () => {
      try {
        const out = await voiceEdit.settings();
        if (!alive) return;
        const s = out.settings;
        setVoiceSessionInfo({
          mode:
            s.voice_session_mode === "per_command" ? "per_command" : "single",
          ttlS: Number(s.voice_session_ttl_s ?? 86400),
          maxMessages: Number(s.voice_session_max_messages ?? 200),
          maxSessions: Number(s.voice_session_max_sessions ?? 50),
        });
        setVoiceSessionInfoError(false);
      } catch {
        if (!alive) return;
        setVoiceSessionInfo(null);
        setVoiceSessionInfoError(true);
      }
    })();
    return () => {
      alive = false;
    };
  }, [isVoiceSession, session]);

  // Keep the read-through cache in step with the rendered transcript.
  useEffect(() => {
    if (transcriptSession === session) saveTranscript(transcriptKey, messages);
  }, [messages, session, transcriptKey, transcriptSession]);

  useEffect(() => {
    if (!isActive) return;
    setTitle(t.app.nav.chat);
    return () => setTitle(null);
  }, [isActive, setTitle, t.app.nav.chat]);

  const [contextNote, setContextNote] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [showThinking, setShowThinking] = useState(() => storageGet("qchat.showThinking") !== "off");
  const [modelRevision, setModelRevision] = useState(0);
  const refreshModelLive = useCallback(() => setModelRevision(n => n + 1), []);
  const selected = nextModel ?? sessionModel;
  const providerId = selected?.provider;
  const modelId = selected?.model;
  const modeKey = "qchat.mode." + transcriptKey;
  const [modeChoice, setModeChoice] = useState({ key: "", agent: false });
  const agentMode = modeChoice.key === modeKey ? modeChoice.agent : storageGet(modeKey) === "agent";
  const routeKey = JSON.stringify([scopedProfile, modelId, providerId]);
  const resolvedProvider = routeInfo.key === routeKey ? routeInfo.provider : "";
  const localStrata = !routed && (providerId || resolvedProvider).toLowerCase() === "strata";
  const quick = localStrata && !agentMode;
  useEffect(() => {
    let current = true;
    setContextWindow(0);
    setSupportsReasoning(false);
    api.getModelInfo(scopedProfile, modelId ? { model: modelId, provider: providerId } : undefined)
      .then(info => {
        if (!current) return;
        if (!modelId) setModel(info.model || "");
        setRouteInfo({ key: routeKey, provider: info.provider || "" });
        setSupportsReasoning(info.capabilities?.supports_reasoning !== false);
        setContextWindow(Number(info.effective_context_length) || Number(info.capabilities?.context_window) || 0);
      }).catch(() => { if (current && !modelId) setModel(""); });
    return () => { current = false; };
  }, [scopedProfile, modelId, providerId, modelRevision, routeKey]);

  const contextRequest = useRef(0);
  useEffect(() => {
    contextRequest.current++;
    setContextNote("");
    setRefreshing(false);
  }, [session, modelId, providerId, busy]);

  async function refreshContext() {
    const request = ++contextRequest.current;
    setRefreshing(true);
    setContextNote("Checking usage…");
    try {
      const [info, page] = await Promise.all([
        api.getModelInfo(scopedProfile, selected ?? undefined), readMessages(session),
      ]);
      const tail = page.total > page.messages.length
        ? await api.getChatSessionMessages(session, 50, scopedProfile, Math.max(0, page.total - 50))
        : page;
      if (request !== contextRequest.current) return;
      const used = lastUsage(tail.messages);
      const capacity = Number(info.effective_context_length) || Number(info.capabilities?.context_window) || 0;
      setContextWindow(capacity);
      setLastPromptTokens(used);
      setContextNote(used ? "Last prompt · " + used.toLocaleString() + (capacity ? " / " + capacity.toLocaleString() : "") + " tokens" : "No prompt usage reported yet");
    } catch {
      if (request === contextRequest.current) setContextNote("Usage unavailable. Try again after a reply.");
    } finally {
      if (request === contextRequest.current) setRefreshing(false);
    }
  }

  useChatLiveEvents(
    useCallback(
      (frame: ChatSessionFrame) => {
        if (frame.isSession) {
          // Only a membership/order change remounts the list. `ChatSessionList`
          // is keyed on the nonce, so bumping it discards the panel's search
          // text, scroll position and "See more" offset. A per-session MODEL
          // pick publishes `session.updated` for that row — if the row is a
          // background/voice session it changes neither membership nor order,
          // and remounting there churned the open list under the operator (the
          // reported "switch provider, list jumps" defect). See
          // chatLiveListPolicy for the rule.
          if (shouldRemountSessionList(frame, session)) {
            setSessionListNonce((n) => n + 1);
          }
          // The active session's own model follows whenever the updated row is
          // ours, regardless of whether a remount was warranted.
          if (frame.session && frame.sessionId === session) {
            const selection = chatModelSelection(frame.session);
            if (selection) setSessionModel(selection);
          }
          return;
        }
        if (frame.isModelChange) {
          refreshModelLive();
        }
      },
      [session, refreshModelLive],
    ),
    // The host stays mounted while the operator visits other routes; a
    // hidden page must not hold the whole event feed open.
    { enabled: isActive },
  );

  // Resolve the selected speech input engine once from the canonical config
  // (`voice.input_engine`). Read-only; the setting changes speech input only —
  // never the model, session, tools, policy, audit, confirmation, or e-stop.
  useEffect(() => {
    let alive = true;
    api
      .getConfig?.()
      .then((cfg) => {
        if (!alive) return;
        const voice = (cfg as { voice?: { input_engine?: unknown } } | undefined)
          ?.voice;
        setInputEngine(normalizeVoiceEngine(voice?.input_engine));
      })
      .catch(() => {
        /* config unavailable — keep the safe `auto` default */
      });
    return () => {
      alive = false;
    };
  }, []);

  // Follow new output only while the operator is already at the bottom.
  // Otherwise a small upward scroll is immediately undone on every stream
  // delta, making the scroll-up affordance appear to jump away.
  useEffect(() => {
    const el = scrollRef.current;
    if (el && followTranscriptRef.current) el.scrollTop = el.scrollHeight;
  }, [messages, busy, error]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const updateFollow = () => {
      followTranscriptRef.current =
        el.scrollHeight - el.scrollTop - el.clientHeight < 48;
    };
    el.addEventListener("scroll", updateFollow, { passive: true });
    updateFollow();
    return () => el.removeEventListener("scroll", updateFollow);
  }, [transcriptSession]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      // The transcription controller (and its adapter/capture) is disposed by
      // the hook's own unmount effect.
      abortRef.current?.abort();
      freshMintSeqRef.current += 1;
    };
  }, []);

  const send = useCallback(
    (raw: string, activity: "thinking" | "summarizing" = "thinking", retryId?: string,
      imageDataUrl?: string | string[], failedId?: string) => {
      if (readOnlyHistory || (routed && resumeParam && !transcriptReadyRef.current)) return;
      const text = (raw || "").trim();
      const previous = pendingTurnRef.current;
      if (!text || busy || (routed && previous?.key === recoveryKey && previous.turn.id !== retryId)) return;
      if (retryId && retryPermission.current !== retryId) return;
      retryPermission.current = "";
      const submissionId = routed ? (retryId ?? generateChatChannel()) : undefined;
      const retryOf = failedId ?? (retryId ? previous?.turn.retryOf : undefined);
      const options = retryOf ? undefined : routed
        ? retryId ? previous?.turn.options : {
          ...(nextModel ?? {}),
          ...(nextReasoning ? { reasoning: nextReasoning } : {}),
        }
        : reasoning ? { reasoning } : undefined;
      if (submissionId) {
        rememberTurn({
          id: submissionId,
          text,
          ...(imageDataUrl ? { image: true } : {}),
          ...(retryOf ? { retryOf } : {}),
          ...(options && Object.keys(options).length ? { options } : {}),
        });
        if (!retryOf) {
          setNextModel(null);
          setNextReasoning("");
        }
        setFailedProfileTurn(null);
        setRetrySubmission("");
        setRecoveryNotice("");
      }
      if (!window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) {
        composerRef.current?.animate?.(
          [{ boxShadow: "inset 0 -3px #ffd45a" }, { boxShadow: "inset 0 0 transparent" }],
          { duration: 420, easing: "ease-out" },
        );
      }
      if (!retryOf) setInput("");
      setError(null);
      setRetryText(null);
      setVoiceNotice(null);
      setBusy(true);
      setAssistantActivity(activity);
      let thought = "";
      let lastPaint = -Infinity;
      setThoughtText("");
      setStreamingText("");
      setTaskProgress(null);
      taskTurnRef.current = false;
      // This row is the operator's own message and outranks any transcript read
      // issued before it (see `localAppendRef` / the load effect's 404 branch).
      if (!retryOf) {
        localAppendRef.current += 1;
        setMessages((prev) => prev.concat([{ role: "user", text }]));
      }
      // A locally-driven turn in a followed voice session appends rows the
      // server will persist too; advance the merge counter so the next poll
      // does not re-append them as "new".
      if (followLiveVoice) voiceSyncedRef.current += 1;

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const stamp = loadReqRef.current;
      const refreshRetryTranscript = () => {
        const appended = localAppendRef.current;
        void readMessages(session).then((transcript) => {
          if (controller.signal.aborted || stamp !== loadReqRef.current || appended !== localAppendRef.current) return;
          const rows = (transcript.messages ?? []).map(toChatMessage);
          setMessages(rows);
          saveTranscript(transcriptKey, rows);
        }).catch(() => { /* Keep the rendered reply if the read is unavailable. */ });
      };

      // SSE turn on the shared chat transport: deltas render live, the final
      // reply is persisted server-side, and a typed error is surfaced as-is.
      // Wave C build turns also emit `progress` frames (task card) and finish
      // with a full-report delta + a `done` receipt carrying route/sources.
      // The reasoning selector rides along (null = session preference, which
      // the server resolves from the persisted session metadata).
      streamChatTurn(
        { text, session, ...options, ...(localStrata && showThinking ? { show_thinking: true } : {}), ...(quick && !routed ? { quick: true } : {}), ...(scopedProfile ? { profile: scopedProfile } : {}),
          ...(submissionId ? { submission_id: submissionId } : {}),
          ...(retryOf ? { retry_of: retryOf } : {}),
          ...(imageDataUrl ? { image_data_url: imageDataUrl } : {}) },
        {
          onThinking: (part) => {
            if (controller.signal.aborted) return;
            thought = (thought + part).slice(-64000);
            const now = performance.now();
            if (now - lastPaint >= 80) {
              setThoughtText(thought);
              lastPaint = now;
            }
          },
          onDelta: (delta, event) => {
            if (controller.signal.aborted) return;
            if (thought) setThoughtText(thought);
            // A build/task turn streams progress frames and THEN the whole
            // worker report as one delta; that same report is written back on
            // `done` as `reportText` (rendered in the "Full /chat report"
            // disclosure). Accumulating it into `streamingText` as well paints
            // the report twice — once in the streaming bubble, once in the
            // appended message — and the swap at `done` is the flicker. The
            // `progress` frame for this turn sets `taskTurnRef` before the
            // report delta arrives, so gate on it: a task turn's progress card
            // already shows liveness, and its report lands once, in the card.
            if (event?.route === "task" || taskTurnRef.current) return;
            setStreamingText((prev) =>
              prev + (typeof delta === "string" ? delta : ""),
            );
            const pending = extractPendingConfirm(event);
            if (pending) setPendingConfirm(pending);
          },
          onProgress: (event) => {
            if (controller.signal.aborted) return;
            // The FIRST progress frame of this turn also settles the fact that
            // the server persisted an extra assistant row the client never
            // renders: `_stream_task` writes "Working on it in /chat (task …)"
            // (voicebridge/chat_transport.py) before the report row. A live
            // voice session's poll diffs the persisted rows against
            // `voiceSyncedRef` (index-based), so without counting that row the
            // completed report is re-appended as "new" and renders twice. Only
            // the first frame counts — later keepalive `progress` frames (one
            // every ~5s while the worker runs) describe the SAME persisted row.
            if (!taskTurnRef.current && followLiveVoice) {
              voiceSyncedRef.current += 1;
            }
            taskTurnRef.current = true;
            const pending = extractPendingConfirm(event);
            if (pending) setPendingConfirm(pending);
            const key = event.task ?? "";
            if (!key) return;
            setTaskProgress({
              key,
              status: event.status ?? "working",
              detail: event.detail,
            });
          },
          onDone: (event) => {
            if (controller.signal.aborted) return;
            if (submissionId) rememberTurn(null);
            // Authoritative settle: a done frame that no longer carries the
            // signal clears the banner; one that still carries it keeps it.
            setPendingConfirm(extractPendingConfirm(event));
            // Context ring: the provider reports this prompt's real size on
            // the done receipt. Absent when the turn ran without provider
            // usage — then the ring keeps its honest no-measurement state
            // instead of showing a stale figure.
            const promptTokens = event.receipt?.usage?.context_tokens ?? event.receipt?.usage?.prompt_tokens;
            setLastPromptTokens(typeof promptTokens === "number" && promptTokens > 0 ? promptTokens : null);
            const route = event.receipt?.route ?? event.route;
            const sources = event.receipt?.sources ?? event.sources;
            const taskKey = event.receipt?.task ?? event.task;
            if (route === "task" && taskKey) {
              setTaskProgress((prev) =>
                prev && prev.key === taskKey
                  ? { ...prev, status: "done", detail: "worker finished" }
                  : { key: taskKey, status: "done", detail: "worker finished" },
              );
            }
            // The assistant row is a local append too: a transcript read
            // issued before this turn must not clear it.
            localAppendRef.current += 1;
            setMessages((prev) =>
              prev.concat([
                {
                  role: "assistant",
                  // Build turns: write back the CONCISE summary (what the
                  // voice layer speaks) and keep the full report behind a
                  // "Full /chat report" disclosure. Coerce every field to a
                  // string — a frame whose summary/reply is not text would
                  // otherwise reach <Markdown> and blank the page.
                  text:
                    route === "task" && event.summary
                      ? String(event.summary)
                      : typeof event.reply === "string"
                        ? event.reply
                        : "",
                  meta: streamMeta(event),
                  thought: thought || undefined,
                  reasoningTokens: event.receipt?.usage?.reasoning_tokens,
                  report: route === "task" && Boolean(taskKey),
                  reportText:
                    route === "task" && event.summary &&
                    String(event.summary) !== String(event.reply ?? "")
                      ? typeof event.reply === "string"
                        ? event.reply
                        : undefined
                      : undefined,
                  taskKey: taskKey,
                  sources:
                    Array.isArray(sources) && sources.length > 0
                      ? sources.filter((s): s is string => typeof s === "string")
                      : undefined,
                },
              ]),
            );
            setStreamingText("");
            // The turn persisted on the canonical session store (the reply and
            // session metadata), so remount/refetch the session list: a brand
            // new default row or an updated ordering surfaces without a manual
            // refresh.
            if (followLiveVoice) voiceSyncedRef.current += 1;
            setSessionListNonce((n) => n + 1);
            if (retryOf) refreshRetryTranscript();
          },
          onError: (event) => {
            if (controller.signal.aborted) return;
            const refusedBeforeSubmit = event.code === "CHAT_GATEWAY_REFUSED"
              || event.code === "CHAT_SESSION_MOVED" || event.code === "CHAT_SESSION_BUSY"
              || event.code === "CHAT_PROFILE_WORKER_UNAVAILABLE";
            if (submissionId && event.code === "CHAT_GATEWAY_TURN_FAILED") {
              setFailedProfileTurn({ key: recoveryKey, turn: { id: submissionId, text } });
              rememberTurn(null);
              if (retryOf) refreshRetryTranscript();
            } else if (event.code === "CHAT_RETRY_UNAVAILABLE" || (submissionId && !retryId && refusedBeforeSubmit)) {
              rememberTurn(null);
            }
            setPendingConfirm(extractPendingConfirm(event));
            setTaskProgress((prev) =>
              prev && prev.status === "working"
                ? {
                    ...prev,
                    status: "error",
                    detail: event.detail ?? event.code ?? "task failed",
                  }
                : prev,
            );
            setError(
              `[${event.code ?? "TURN_FAILED"}] ${event.detail ?? "turn failed"}`,
            );
            if (routed && refusedBeforeSubmit && !retryOf) {
              setInput(text);
              setMessages((rows) => rows.slice(0, -1));
            } else if (!routed) {
              if (imageDataUrl) {
                setInput(text === DEFAULT_IMAGE_ASK ? "" : text);
                setAttachError("Attach the image again to retry.");
              } else setRetryText(text);
            }
            setStreamingText("");
            // A failed turn may still have touched the session row (it was
            // created/persisted before the error), so re-sync the list.
            setSessionListNonce((n) => n + 1);
          },
          onCancelled: (event) => {
            if (controller.signal.aborted) return;
            if (submissionId) rememberTurn(null);
            setPendingConfirm(extractPendingConfirm(event));
            setTaskProgress((prev) =>
              prev && prev.status === "working"
                ? { ...prev, status: "cancelled", detail: "turn cancelled" }
                : prev,
            );
            setStreamingText("");
            setVoiceNotice("turn cancelled — the shared backend aborted it");
            setSessionListNonce((n) => n + 1);
            if (retryOf) refreshRetryTranscript();
          },
        },
        controller.signal,
      )
        .catch((err: unknown) => {
          if (controller.signal.aborted) return;
          const failure = parseTurnError(err);
          if (failure.startsWith("[CHAT_ADMISSION_UNCONFIRMED]")) {
            setError(routed ? "The connection dropped before the turn settled." : failure);
          } else if (routed) {
            if (/^\[(CHAT_PROFILE_WORKER_UNAVAILABLE|CHAT_SESSION_NOT_FOUND|CHAT_TURN_OPTIONS_INVALID|MALFORMED|EMERGENCY_STOP|BAD_IMAGE)\]/.test(failure)) {
              if (submissionId && !retryId) rememberTurn(null);
              if (!retryOf) {
                setInput(text);
                setMessages((rows) => rows.slice(0, -1));
              }
              setError(failure);
            } else {
              setError(failure);
            }
          } else {
            setError(failure);
            if (imageDataUrl) {
              setInput(text === DEFAULT_IMAGE_ASK ? "" : text);
              setAttachError("Attach the image again to retry.");
            } else setRetryText(text);
          }
          setStreamingText("");
        })
        .finally(() => {
          if (!controller.signal.aborted) setBusy(false);
        });
    },
    [busy, session, reasoning, quick, localStrata, showThinking, nextModel, nextReasoning, followLiveVoice, routed, scopedProfile, recoveryKey,
      rememberTurn, readMessages, transcriptKey, readOnlyHistory, resumeParam],
  );

  // Consume a one-shot Skills -> Chat `/learn` handoff once the transcript is
  // ready and the composer can accept a turn. The URL/state is cleared on
  // consumption so a reload never submits it again.
  useEffect(() => {
    if (!learnSeed || !isActive || !canCompose || busy || transcriptState !== "ready") return;
    const command = formatLearnCommand(learnSeed);
    clearLearnSeed();
    if (command) send(command, "thinking");
  }, [busy, canCompose, clearLearnSeed, isActive, learnSeed, send, transcriptState]);

  async function checkProfileTurn(cancel: boolean) {
    if (!currentRecovery || recoveryLock.current) return;
    const stamp = loadReqRef.current;
    recoveryLock.current = true;
    setRecovering(true);
    setError(null);
    setRecoveryNotice("");
    retryPermission.current = "";
    setRetrySubmission("");
    try {
      const receipt = await api.recoverProfileChatTurn(session, scopedProfile, currentRecovery.id, cancel);
      if (loadReqRef.current !== stamp) return;
      if (receipt.status === "missing" || receipt.status === "terminal") {
        const transcript = await readMessages(session);
        if (loadReqRef.current !== stamp) return;
        const rows = (transcript.messages ?? []).map(toChatMessage);
        setMessages(rows);
        saveTranscript(transcriptKey, rows);
        if (receipt.status === "missing") {
          retryPermission.current = currentRecovery.id;
          setRetrySubmission(currentRecovery.id);
          setRecoveryNotice(currentRecovery.image
            ? "The gateway has no receipt for this turn. Attach the original image to retry."
            : "The gateway has no receipt for this turn. You can retry the same message.");
        } else {
          rememberTurn(null);
          setSessionListNonce((nonce) => nonce + 1);
          if (receipt.outcome === "failed") {
            setFailedProfileTurn({ key: recoveryKey, turn: currentRecovery });
            setError("The gateway could not complete this turn.");
          }
          setVoiceNotice(receipt.outcome === "cancelled" || receipt.outcome === "interrupted"
            ? "The gateway stopped the turn."
            : "The turn has settled. The transcript is up to date.");
        }
      } else {
        setRecoveryNotice(receipt.status === "unknown"
          ? "The gateway could not establish the outcome. Check again before resending."
          : cancel ? "The stop request was sent. Check the turn again for its final status."
            : "The gateway still has this turn queued or running.");
      }
    } catch {
      if (loadReqRef.current === stamp) setRecoveryNotice("The gateway is unavailable. Check again to recover this turn.");
    } finally {
      recoveryLock.current = false;
      setRecovering(false);
    }
  }

  const stopProfileTurn = useCallback(() => {
    const controller = abortRef.current;
    void api.cancelProfileChatTurn(session, scopedProfile).catch((failure: unknown) => {
      if (controller !== abortRef.current || controller?.signal.aborted) return;
      setError(parseTurnError(failure));
    });
  }, [scopedProfile, session]);

  // Publish the sender for the load effect (which runs before `send` exists) so
  // an interrupted turn detected on load can be re-issued automatically.
  useEffect(() => {
    sendRef.current = send;
  }, [send]);

  // Persist the selector per session on the canonical store (validated
  // server-side; a not-yet-created session 404s harmlessly — the next turn
  // creates it and the following change persists).
  const handleReasoningChange = useCallback(
    (id: string) => {
      const level = id === "" ? null : id;
      setReasoning(level);
      const patch = { reasoning: level };
      (scopedProfile ? api.patchChatSession(session, patch, scopedProfile) : api.patchChatSession(session, patch))
        .catch(() => {
          /* session may not exist yet; per-turn send still applies */
        });
    },
    [scopedProfile, session],
  );

  // Persist the voice engine selection on the canonical config
  // (`voice.input_engine`). A minimal slice is PUT: `config_save` flattens it
  // to the `voice.input_engine` override, so sibling keys are never clobbered
  // (and an unrelated rejected key can never revert the selection). Optimistic,
  // reverted on failure.
  const handleEngineChange = useCallback(
    (next: VoiceEngine) => {
      if (next === inputEngine) return;
      const prev = inputEngine;
      setInputEngine(next);
      controller.setRequestedEngine(next);
      void api
        .saveConfig({ voice: { input_engine: next } }, scopedProfile)
        .catch(() => {
          setInputEngine(prev);
          controller.setRequestedEngine(prev);
        });
    },
    [controller, inputEngine, scopedProfile],
  );

  const voiceEngineTitle =
    "Voice engine. " +
    `browser — ${BROWSER_PRIVACY_NOTICE}. ` +
    `local — ${LOCAL_PRIVACY_NOTICE}. ` +
    "terminal — uses the local desktop audio path through the same local STT backend.";

  // Panel → composer affordance: clicking a skill name in the side panel's
  // registry summary inserts `@name` as plain composer text (exactly as if
  // typed). The turn/send path is untouched — the backend sees ordinary text.
  const insertToolMention = useCallback((name: string) => {
    const mention = `@${name} `;
    setInput((prev) =>
      prev
        ? /[\s\n]$/.test(prev)
          ? `${prev}${mention}`
          : `${prev} ${mention}`
        : mention,
    );
    requestAnimationFrame(() => composerRef.current?.focus());
  }, []);

  // Slash autocomplete (/chat parity): the popup shows while the whole
  // composer is one "/" token (`/`, `/mod`). Once the user types a space
  // (command args) or a newline, it hides and Enter sends again. Esc hides it
  // until the token changes. No gateway socket is opened for this; the static
  // `SLASH_COMMANDS` catalog (same registry the TUI completer reads) is
  // filtered client-side.
  // Slash autocomplete: the ACTIVE "/" token is the one under the caret, found
  // anywhere in the line (`slashTokenAt`), matching the /chat terminal
  // completer. The previous test anchored the token to the start of the whole
  // input, so "/" typed mid-sentence never opened the palette.
  const slashToken = slashTokenAt(input);
  const slashMatches = useMemo(
    () =>
      slashToken === null
        ? []
        : filterSlashCommands(slashToken.token, 12, slashCatalog),
    [slashToken, slashCatalog],
  );
  const slashVisible =
    slashToken !== null &&
    slashToken.token !== slashDismissedFor &&
    slashMatches.length > 0;
  const slashActive = slashMatches.length > 0 ? slashIndex % slashMatches.length : 0;
  // "@" mentions get a static hint row only (no filtering): skill/MCP names
  // resolve through the agent turn, so there is nothing to complete against.
  const atHint = !slashVisible ? atTokenAt(input)?.token ?? null : null;

  // C1: live agent/todo activity for this session, shown in ChatWorkPanel.
  // Fail-soft by contract — a dead feed yields an empty roster, never an error
  // that could disturb the transcript or composer.
  const activity = useChatActivity(session, isActive);

  // Reset the highlight whenever the token changes (new filter = new list).
  useEffect(() => {
    setSlashIndex(0);
  }, [slashToken]);

  const applySlash = useCallback((item: SlashCommandItem) => {
    setInput(slashCompletionText(item));
    setSlashIndex(0);
    setSlashDismissedFor(null);
    requestAnimationFrame(() => composerRef.current?.focus());
  }, []);

  const recoveryBlocked = currentRecovery && !(currentRecovery.image &&
    retrySubmission === currentRecovery.id && images.length > 0);
  const submitComposer = useCallback(async () => {
    if (busy || readingImages.current || attachState === "describing" || recoveryBlocked ||
        readOnlyHistory || (routed && resumeParam && !transcriptReadyRef.current)) return;
    if (!images.length) return send(input);
    const request = loadReqRef.current;
    const retry = routed ? currentRecovery : null;
    const urls = images.map(image => image.url);
    let dataUrl = urls[0];
    setAttachError(null);
    if (!quick && urls.length > 1) {
      // The agent vision and named gateway endpoints accept one image per turn.
      readingImages.current = true;
      setAttachState("describing");
      try {
        dataUrl = await joinChatImages(urls);
      } catch {
        if (request === loadReqRef.current) {
          setAttachState("error");
          setAttachError("Could not combine these images. Try fewer or smaller pictures.");
        }
        return;
      } finally {
        if (request === loadReqRef.current) readingImages.current = false;
      }
      if (request !== loadReqRef.current) return;
    }
    setImages([]);
    setAttachState("describing");
    const prompt = input.trim();
    const userText = prompt || DEFAULT_IMAGE_ASK;
    if (routed || quick) {
      setAttachState("idle");
      send(retry?.text ?? userText, "thinking", retry?.id, quick && urls.length > 1 ? urls : dataUrl);
      return;
    }
    setInput("");
    setError(null);
    setRetryText(null);
    setStreamingText("");
    setTaskProgress(null);
    setPendingConfirm(null);
    setAssistantActivity("image");
    setBusy(true);
    setMessages((prev) => prev.concat([{ role: "user", text: userText }]));
    // The server persists these rows too; advance the merge counter so a
    // live-voice poll does not re-append them as "new".
    if (followLiveVoice) voiceSyncedRef.current += 1;
    (scopedProfile
      ? api.submitChatImage(dataUrl, session, prompt, scopedProfile)
      : api.submitChatImage(dataUrl, session, prompt))
      .then((res) => {
        if (loadReqRef.current !== request) return;
        const reply = (res.reply ?? "").trim();
        if (!reply) {
          setError(
            "[VISION_NO_REPLY] the agent returned no reply for the image",
          );
          setInput(prompt);
          setAttachError("Attach the image again to retry.");
          return;
        }
        localAppendRef.current += 1;
        setMessages((prev) =>
          prev.concat([
            {
              role: "assistant",
              text: reply,
              meta: res.receipt?.model
                ? `model=${res.receipt.model}`
                : undefined,
            },
          ]),
        );
        if (followLiveVoice) voiceSyncedRef.current += 1;
      })
      .catch((err: unknown) => {
        if (loadReqRef.current !== request) return;
        setError(parseTurnError(err));
        setInput(prompt);
        setAttachError("Attach the image again to retry.");
      })
      .finally(() => {
        if (loadReqRef.current !== request) return;
        setAttachState("idle");
        setBusy(false);
        setSessionListNonce((n) => n + 1);
      });
  }, [busy, attachState, recoveryBlocked, readOnlyHistory, routed, resumeParam, images, send,
      input, currentRecovery, quick, followLiveVoice, scopedProfile, session]);

  const onSubmit = useCallback(
    (event: FormEvent) => {
      event.preventDefault();
      void submitComposer();
    },
    [submitComposer],
  );

  const handleKeyDown = useCallback(
    (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
      if (event.nativeEvent.isComposing) return;
      if (slashVisible) {
        if (event.key === "ArrowDown") {
          event.preventDefault();
          setSlashIndex((i) => (i + 1) % slashMatches.length);
          return;
        }
        if (event.key === "ArrowUp") {
          event.preventDefault();
          setSlashIndex(
            (i) => (i - 1 + slashMatches.length) % slashMatches.length,
          );
          return;
        }
        if (event.key === "Tab") {
          event.preventDefault();
          const match = slashMatches[slashActive];
          if (match) applySlash(match);
          return;
        }
        if (event.key === "Escape") {
          event.preventDefault();
          setSlashDismissedFor(slashToken.token);
          return;
        }
        if (event.key === "Enter" && !event.shiftKey) {
          const match = slashMatches[slashActive];
          // A fully-typed token falls through and sends; a partial token is
          // completed first and a second Enter sends it.
          if (match && match.name.toLowerCase() !== input.toLowerCase()) {
            event.preventDefault();
            applySlash(match);
            return;
          }
        }
      }
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        void submitComposer();
      }
    },
    [submitComposer, slashVisible, slashMatches, slashActive, slashToken, applySlash],
  );

  // "New chat" mints a genuinely NEW session on the canonical store (the same
  // store the sessions list and transcript read) and points the surface at it,
  // so a fresh chat never re-opens the fixed canonical default
  // (`dashboard-chat`). The implicit first load (no `?resume=`) still converges
  // on the canonical default for continuity. A failed mint surfaces a typed
  // error and leaves the current session untouched.
  const startFresh = useCallback(() => {
    // Rapid repeats (a double click) must mint ONE session. While the create
    // request is in flight a second press is ignored instead of firing a
    // second POST and stranding an empty `dashboard-*` row in the store.
    if (freshMintPendingRef.current) return;
    freshMintPendingRef.current = true;
    const mintSeq = ++freshMintSeqRef.current;
    // The URL target at press time: if the operator picks another session
    // while this request is in flight, the pick wins.
    const resumeAtStart = resumeParamRef.current;
    void emitFx("pop");
    setMessages([]);
    setError(null);
    setRetryText(null);
    // A switch/new-chat must clear the PREVIOUS turn's busy state. The turn
    // stream only clears `busy` in its own `.finally` when its signal is NOT
    // aborted; switching session aborts that stream and structurally skips the
    // reset, leaving `busy` stuck true. The transcript then evaluates
    // `!hasMessages && !busy` as false on the fresh (empty) session and renders
    // the message-list branch with zero rows — a blank/black transcript pane
    // until a page refresh remounts the component. Clear it here and on the
    // session-change effect below so the empty state paints immediately.
    setBusy(false);
    setStreamingText("");
    setTaskProgress(null);
    setPendingConfirm(null);
    // Enter the deliberate-fresh state immediately, before the async mint and
    // its `?resume=` write land. Without this the panel keeps reading the old
    // `session` (or `DEFAULT_SESSION` -> null) and falls back to the server's
    // `is_active` row for the whole round-trip, so the previous conversation
    // stays highlighted right after pressing New chat.
    setFreshChat(true);
    const removeUnused = (id: string) => {
      const result = scopedProfile ? api.deleteChatSession(id, true, scopedProfile) : api.deleteChatSession(id);
      void result.catch(() => {});
    };
    const mint = scopedProfile ? api.createChatSession("", scopedProfile) : api.createChatSession();
    mint.then((res) => {
        const newId = res?.session?.id;
        if (mintSeq !== freshMintSeqRef.current) {
          // Superseded by a newer mint: discard the row it created so a
          // double press cannot leave an orphan conversation behind.
          if (newId) removeUnused(newId);
          return;
        }
        if (!newId) {
          // No id to point at: stay fresh rather than snapping the highlight
          // back to an unrelated live session.
          return;
        }
        if (resumeParamRef.current !== resumeAtStart) {
          // A session row was picked while this mint was in flight. Keep the
          // operator's selection on screen (a stale create response must
          // never yank the URL back) and remove the now-unused fresh row.
          removeUnused(newId);
          return;
        }
        // Persist first so a reload lands on the fresh session even before the
        // URL effect runs; the `?resume=` param then drives the session memo.
        storageSet(pointerKey, newId);
        // Seed THIS session's model from the create response so the side panel
        // shows the fresh session's model immediately (the transcript effect
        // also reads it, but that is async — this avoids a one-frame stale
        // card).
        setSessionModel(chatModelSelection(res?.session));
        setSearchParams(
          (prev) => {
            const next = new URLSearchParams(prev);
            next.set("resume", newId);
            return next;
          },
          { replace: false },
        );
        setSessionListNonce((n) => n + 1);
      })
      .catch((err: unknown) => {
        setError(
          `[CHAT_SESSION_CREATE] ${
            err instanceof Error ? err.message : String(err)
          }`,
        );
      })
      .finally(() => {
        if (mintSeq === freshMintSeqRef.current) {
          freshMintPendingRef.current = false;
        }
      });
  }, [pointerKey, scopedProfile, setSearchParams]);

  async function continueHistory() {
    if (historyCopy.current?.busy || legacySession !== session || busy) return;
    const key = `qubit-chat-history-copy.${transcriptKey}`;
    const requestId = storageGet(key)
      || (historyCopy.current?.key === key ? historyCopy.current.requestId : generateChatChannel());
    const resumeAtStart = resumeParamRef.current;
    historyCopy.current = { key, requestId, busy: true };
    storageSet(key, requestId);
    setCopyingHistory(true);
    setError(null);
    try {
      const { session: child } = await api.continueChatHistory(session, scopedProfile, requestId);
      storageSet(key, "");
      historyCopy.current = null;
      setSessionListNonce((nonce) => nonce + 1);
      if (resumeParamRef.current !== resumeAtStart) return;
      storageSet(pointerKey, child.id);
      setSearchParams((current) => {
        const next = new URLSearchParams(current);
        next.set("resume", child.id);
        return next;
      });
    } catch (err) {
      historyCopy.current = { key, requestId, busy: false };
      if (resumeParamRef.current === resumeAtStart) {
        setError(err instanceof Error ? err.message : "The history copy could not be confirmed.");
      }
    } finally {
      setCopyingHistory(false);
    }
  }

  // One-click "follow the live voice session": point the surface at the newest
  // `voice-*` row the chat store exposed, so the live poll above starts. Uses
  // the same `?resume=`/storage path as New chat — no new backend call.
  const openVoiceSession = useCallback(
    (id: string) => {
      storageSet(pointerKey, id);
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.set("resume", id);
          return next;
        },
        { replace: false },
      );
    },
    [pointerKey, setSearchParams],
  );

  const copyMessageText = useCallback(async (text: string, source: "last" | "selection" | number) => {
    try {
      const copied = await copyTextToClipboard(text);
      setCopyState(copied ? source : "failed");
    } catch {
      setCopyState("failed");
    }
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    copyTimerRef.current = setTimeout(() => setCopyState("idle"), 2000);
  }, []);

  const copyLast = useCallback(() => {
    const last = [...messages].reverse().find(m => m.role === "assistant" && m.kind !== "tool");
    if (last) void copyMessageText(last.text, "last");
  }, [messages, copyMessageText]);

  // Route-to-/chat + read-and-report: the local brain reads this session's
  // canonical transcript (which includes /chat terminal turns — one shared
  // store) and reports back here. Composed client-side over the same
  // backend endpoints the transcript view uses; the summary turn itself runs
  // on the local brain through the shared chat transport like any turn.
  const summarizeSession = useCallback(() => {
    if (busy) return;
    setError(null);
    readMessages(session, 100)
      .then((res) => {
        const rows = Array.isArray(res?.messages) ? res.messages : [];
        const lines = rows
          .map((m: { role?: string; content?: unknown; text?: unknown }) => {
            const body = String(m.content ?? m.text ?? "").trim();
            if (!body) return "";
            return `${m.role === "user" ? "USER" : "ASSISTANT"}: ${body}`;
          })
          .filter(Boolean)
          .slice(-40);
        if (!lines.length) {
          setError("[SUMMARIZE] no transcript rows to report on");
          return;
        }
        send(
          `Report on this chat session (${session}): read the transcript below and summarize what happened, what was decided, and what is still open. Transcript:\n${lines.join("\n")}`,
          "summarizing",
        );
      })
      .catch((err: unknown) => {
        setError(
          `[SUMMARIZE] ${err instanceof Error ? err.message : String(err)}`,
        );
      });
  }, [busy, readMessages, send, session]);

  // A43: load the canonical runtime inventory + agent logs for the overlay.
  const loadDebug = useCallback(() => {
    setDebugState("loading");
    setDebugError(null);
    Promise.all([
      api.getStatus().catch((err: unknown) => {
        throw err instanceof Error ? err : new Error(String(err));
      }),
      api.getRuntime().catch(() => null),
      api
        .getLogs({ file: "agent", lines: 50 })
        .catch(() => ({ file: "agent", lines: [] as string[] })),
    ])
      .then(([status, inventory, logs]) => {
        setDebugRuntime(
          status.gateway_state ??
            (status.gateway_running ? "running" : "stopped"),
        );
        setDebugInventory(inventory);
        setDebugLogs(logs.lines ?? []);
        setDebugState("ready");
      })
      .catch((err: unknown) => {
        setDebugError(err instanceof Error ? err.message : String(err));
        setDebugState("error");
      });
  }, []);

  useEffect(() => {
    if (debugOpen && debugState === "idle") loadDebug();
  }, [debugOpen, debugState, loadDebug]);

  // A36: documents keep the review-before-send contract — extract and hand the
  // text to the COMPOSER; nothing is auto-sent.
  const extractDocumentToComposer = useCallback((file: File) => {
    setAttachState("describing");
    setAttachError(null);
    const reader = new FileReader();
    reader.onerror = () => {
      setAttachError("file read failed");
      setAttachState("error");
    };
    reader.onload = () => {
      const dataUrl = typeof reader.result === "string" ? reader.result : "";
      if (!dataUrl) {
        setAttachError("file read failed");
        setAttachState("error");
        return;
      }
      api
        .extractChatFile(dataUrl, file.name)
        .then((res) => {
          const text = (res.text ?? "").trim();
          if (text) setInput((prev) => (prev ? `${prev}\n${text}` : text));
          setAttachState("idle");
        })
        .catch((err: unknown) => {
          setAttachError(err instanceof Error ? err.message : String(err));
          setAttachState("error");
        });
    };
    reader.readAsDataURL(file);
  }, []);

  const attachFiles = useCallback(async (files: File[]) => {
    if (!files.length || busy || readingImages.current || attachState === "describing") return;
    if (files.length === 1 && !files[0].type.startsWith("image/")) {
      extractDocumentToComposer(files[0]);
      return;
    }
    if (images.length + files.length > 6 ||
        [...images, ...files].reduce((sum, file) => sum + file.size, 0) > 10 * 1024 * 1024 ||
        files.some(file => !["image/png", "image/jpeg", "image/gif", "image/webp"].includes(file.type))) {
      setAttachError("Choose up to 6 PNG, JPEG, GIF or WebP images totaling 10 MiB, or one document.");
      return;
    }
    const request = loadReqRef.current;
    readingImages.current = true;
    setAttachError(null);
    setAttachState("describing");
    try {
      const batch = await Promise.all(files.map(file => new Promise<{url: string; size: number}>((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = reader.onabort = () => reject();
        reader.onload = () => typeof reader.result === "string" && reader.result
          ? resolve({url: reader.result, size: file.size}) : reject();
        reader.readAsDataURL(file);
      })));
      if (request !== loadReqRef.current) return;
      setImages(prev => prev.concat(batch));
      setAttachState("idle");
      composerRef.current?.focus();
    } catch {
      if (request !== loadReqRef.current) return;
      setAttachError("Could not read the image.");
      setAttachState("error");
    } finally {
      if (request === loadReqRef.current) readingImages.current = false;
    }
  }, [busy, attachState, images, extractDocumentToComposer]);

  const onPasteImage = useCallback(
    (event: ReactClipboardEvent<HTMLTextAreaElement>) => {
      const files = Array.from(event.clipboardData.files ?? []).filter(file => file.type.startsWith("image/"));
      if (!files.length) {
        const file = firstImageFromClipboard(event.clipboardData);
        if (file) files.push(file);
      }
      if (files.length) {
        event.preventDefault();
        void attachFiles(files);
      }
    },
    [attachFiles],
  );

  // A36b: a drag-drop from the file manager hands over a PATH (not bytes), and
  // the OS path is what the operator sees. Route it to the path extractor so a
  // dropped PDF behaves like a picked one instead of being typed as text (a
  // bare path in the composer used to be sent literally and answered "Unknown
  // slash command").
  const onDropPath = useCallback((event: React.DragEvent<HTMLElement>) => {
    const dt = event.dataTransfer;
    if (!dt) return;
    // A dropped FILE (a real browser drop) wins: use its bytes directly. This
    // accepts ANY file kind, not just images — `attachFiles` routes an image
    // to the vision backend and a doc (PDF/text) to the extraction backend, so
    // a dropped PDF behaves like a picked one instead of being silently ignored.
    const dropped = firstFileFromTransfer(dt);
    if (dropped) {
      event.preventDefault();
      void attachFiles(dt.files?.length ? Array.from(dt.files) : [dropped]);
      return;
    }
    const text = dt.getData("text/uri-list") || dt.getData("text/plain") || "";
    const first = text
      .split(/\r?\n/)
      .map((line) => line.trim())
      .find((line) => line && !line.startsWith("#"));
    if (!first) return;
    const raw = first.startsWith("file://")
      ? decodeURIComponent(first.replace(/^file:\/\//, ""))
      : first;
    event.preventDefault();
    setAttachState("describing");
    setAttachError(null);
    api
      .extractChatFilePath(raw)
      .then((res) => {
        const body = (res.text ?? "").trim();
        if (body) setInput((prev) => (prev ? `${prev}\n${body}` : body));
        setAttachState("idle");
      })
      .catch((err: unknown) => {
        setAttachError(err instanceof Error ? err.message : String(err));
        setAttachState("error");
      });
  }, [attachFiles]);

  const toggleSelected = useCallback((index: number) => {
    setSelectedMessages((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  }, []);

  const copySelected = useCallback(() => {
    const text = messages
      .filter((_, index) => selectedMessages.has(index))
      .map((m) => `${m.role === "user" ? "You" : "Qubit"}: ${m.text}`)
      .join("\n\n");
    if (text) void copyMessageText(text, "selection");
  }, [messages, selectedMessages, copyMessageText]);

  // ── Ctrl-K command palette: a keyboard twin of the page's own affordances.
  // It runs nothing itself — every row routes back into a handler the page
  // already owns (send, session switch, panel toggles), so there is no second
  // chat surface and no new backend route.
  const paletteItems = useMemo<PaletteItem[]>(() => {
    const rows: PaletteItem[] = [
      {
        id: "action:clear-selection",
        kind: "action",
        label: "Clear message selection",
        keywords: "deselect reset",
        disabled: selectedMessages.size === 0,
      },
      {
        id: "action:copy-selected",
        kind: "action",
        label: "Copy selected messages",
        keywords: "clipboard",
        disabled: selectedMessages.size === 0,
      },
      {
        id: "action:debug",
        kind: "action",
        label: debugOpen ? "Hide debug overlay" : "Show debug overlay",
        keywords: "logs runtime inspect",
      },
    ];
    // Slash commands the surface already resolves (the merged live catalog
    // the composer's `/` popover uses, so the palette never invents a
    // command and never sends a token the backend cannot dispatch).
    for (const cmd of slashCatalog) {
      rows.push({
        id: `command:${cmd.name}`,
        kind: "command",
        label: cmd.name,
        detail: cmd.description,
        keywords: "slash",
      });
    }
    // Cap the report rows so a long session cannot build a thousands-row
    // palette on every Ctrl-K; the newest replies are the useful ones. The id
    // includes the message index because `taskKey` is optional and identical
    // text from two replies previously produced duplicate React keys.
    let reportCount = 0;
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      if (reportCount >= MAX_PALETTE_REPORTS) break;
      const m = messages[index];
      if (m.role !== "assistant" || !m.text) continue;
      rows.push({
        id: `report:${index}:${m.taskKey || m.text.slice(0, 24)}`,
        kind: "report",
        label: m.text.slice(0, 80),
        detail: "Read aloud",
        keywords: "report speak voice",
      });
      reportCount += 1;
    }
    return rows;
  }, [debugOpen, messages, selectedMessages.size, slashCatalog]);

  const runPaletteItem = useCallback(
    (item: PaletteItem) => {
      setPaletteOpen(false);
      if (item.kind === "action") {
        if (item.id === "action:clear-selection") {
          setSelectedMessages(new Set());
          return;
        }
        if (item.id === "action:copy-selected") {
          copySelected();
          return;
        }
        if (item.id === "action:debug") {
          setDebugOpen((v) => !v);
          return;
        }
      }
      if (item.kind === "command") {
        // Send the canonical completion text (aliases like `/compact` resolve
        // to `/compress`), so a palette pick executes exactly like accepting
        // the composer's autocomplete — never a raw alias the turn path
        // would not dispatch.
        sendRef.current?.(slashCompletionFor(item.label));
        return;
      }
      if (item.kind === "report") {
        setPaletteOpen(false);
      }
    },
    [copySelected],
  );

  useEffect(() => {
    // Only the visible chat surface owns the global shortcut. The persistent
    // host is mounted but hidden on other routes, so an un-gated listener there
    // would intercept Ctrl-K on every dashboard page.
    if (!isActive) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isActive]);

  // Leaving the route closes a palette opened while the page was active.
  useEffect(() => {
    if (!isActive) setPaletteOpen(false);
  }, [isActive]);

  // The controller owns the committed text; the composer keeps what was typed
  // before the utterance. On each new final we append only the delta.
  useEffect(() => {
    controller.setRequestedEngine(inputEngine);
  }, [controller, inputEngine]);

  useEffect(() => {
    const committed = voice.committedText;
    if (committed !== lastCommittedRef.current) {
      const delta = committed.slice(lastCommittedRef.current.length);
      lastCommittedRef.current = committed;
      if (delta.trim()) {
        setInput((prev) => joinTranscript(prev, delta));
      }
    }
  }, [voice.committedText]);

  // Chrome's proven behavior is preserved: the `browser` engine still sends the
  // final utterance automatically. local/terminal finalize into the composer and
  // stay editable (no auto-send).
  useEffect(() => {
    if (voice.engine !== "browser" || voice.state !== "idle" || busy) return;
    const text = voice.committedText.trim();
    if (!text || browserSentRef.current === text) return;
    browserSentRef.current = text;
    lastCommittedRef.current = "";
    controller.setCommittedText("");
    setInput("");
    send(text);
  }, [busy, controller, send, voice.committedText, voice.engine, voice.state]);

  const startVoice = useCallback(() => {
    if (!canCompose || busy || controller.active) return;
    setVoiceNotice(null);
    lastCommittedRef.current = "";
    browserSentRef.current = "";
    controller.setCommittedText("");
    void controller.start(inputEngine);
  }, [busy, canCompose, controller, inputEngine]);

  const stopVoice = useCallback(() => {
    void controller.stop();
  }, [controller]);

  const cancelVoice = useCallback(() => {
    void controller.cancel();
    setVoiceNotice("recognition cancelled — interim text discarded");
  }, [controller]);
  const voiceActive =
    voice.state === "starting" ||
    voice.state === "listening" ||
    voice.state === "stopping";

  const toggleVoice = useCallback(() => {
    if (voiceActive) stopVoice();
    else startVoice();
  }, [startVoice, stopVoice, voiceActive]);

  // Right-Ctrl is a first-class push-to-talk control for this same `/qubit-chat`
  // surface. Press starts the selected input engine; hold shows the live interim
  // text; release finalizes; Escape cancels the active recognition. It drives the
  // SAME transcription controller as the Voice button and the SAME canonical
  // turn path as typed input — never a private runtime/session/broker path.
  // The listener is gated on `isActive`: the ChatPage host is mounted
  // persistently by the SPA shell, so without the gate Right-Ctrl would hijack
  // the key on every other dashboard route.
  useEffect(() => {
    // When the system-wide desktop helper is live it owns Right-Ctrl, so this
    // page must not also react (double handling). It still types into this
    // composer because the helper pastes at the focused cursor.
    if (!isActive || desktopHelperLive) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.code === "Escape") {
        if (controller.active) cancelVoice();
        return;
      }
      if (!canCompose || event.code !== "ControlRight" || event.repeat) return;
      if (rightCtrlHeldRef.current) return;
      rightCtrlHeldRef.current = true;
      setRightCtrlHeld(true);
      startVoice();
    };
    const onKeyUp = (event: KeyboardEvent) => {
      if (event.code !== "ControlRight") return;
      if (!rightCtrlHeldRef.current) return;
      rightCtrlHeldRef.current = false;
      setRightCtrlHeld(false);
      stopVoice();
    };
    window.addEventListener("keydown", onKeyDown, true);
    window.addEventListener("keyup", onKeyUp, true);
    return () => {
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("keyup", onKeyUp, true);
    };
  }, [canCompose, cancelVoice, controller, desktopHelperLive, isActive, startVoice, stopVoice]);

  const voiceState: "idle" | "listening" | "unsupported" | "error" =
    voice.state === "starting" || voice.state === "listening"
      ? "listening"
      : voice.state === "error"
        ? "error"
        : "idle";
  const activeEngine = voice.engine;
  const voiceError = voice.error;
  const voiceFallback = voice.fallbackReason;
  const browserSrAvailable = asSpeechRecognition() !== null;
  const localAvailable = localCaptureAvailable();
  const terminalAvailable = terminalCaptureAvailable();
  const voiceAvailable = browserSrAvailable || localAvailable || terminalAvailable;
  const rightCtrlState =
    (inputEngine === "browser" && !browserSrAvailable) ||
    (inputEngine === "local" && !localAvailable) ||
    // `terminal` falls back to local capture, so it is only unavailable when
    // there is no desktop bridge AND no local capture either.
    (inputEngine === "terminal" && !terminalAvailable && !localAvailable) ||
    !voiceAvailable
      ? "unavailable"
      : "ready";
  // The engine a press would actually use (mirrors the controller's resolver):
  // the live engine while listening, otherwise the selected engine resolved
  // against availability. Surfaced so the operator can see browser vs local STT
  // and the privacy/network consequence, not just the config value.
  const effectiveEngine: ControllerActiveEngine | null =
    activeEngine ??
    (inputEngine === "browser" && browserSrAvailable
      ? "browser"
      : inputEngine === "local" && localAvailable
        ? "local"
        : inputEngine === "terminal"
          ? terminalAvailable
            ? "terminal"
            : localAvailable
              ? "local"
              : null
          : inputEngine === "auto"
            ? browserSrAvailable
              ? "browser"
              : localAvailable
                ? "local"
                : terminalAvailable
                  ? "terminal"
                  : null
            : null);
  const voicePrivacy =
    effectiveEngine === "browser"
      ? "network: browser speech recognition may use the browser vendor's service"
      : effectiveEngine === "local"
        ? "privacy: local STT — audio is transcribed on this machine"
        : effectiveEngine === "terminal"
          ? "privacy: terminal capture — audio stays on this machine via the local desktop path"
          : "unavailable: no speech input engine";
  const rightCtrlReason =
    rightCtrlState === "unavailable"
      ? inputEngine === "browser" && !browserSrAvailable
        ? "browser speech recognition unavailable"
        : inputEngine === "local" && !localAvailable
          ? "microphone capture unavailable"
          : inputEngine === "terminal" && !terminalAvailable && !localAvailable
            ? "desktop/terminal audio bridge unavailable"
            : "no speech input engine available"
      : null;

  const hasMessages = messages.length > 0 || streamingText.length > 0;
  // The full-pane transcript loader is on screen: do not render a second
  // activity animation in the model-controls slot at the same time.
  const chatPaneLoading = transcriptState === "loading" && !hasMessages;
  const activeTranscript = transcriptSession === session ? messages : [];
  const transcriptUserTurns = activeTranscript.filter(
    (message) => message.role === "user" && message.kind !== "tool",
  ).length;
  const transcriptToolRuns = activeTranscript.filter((message) => message.kind === "tool").length;
  const displayModel = sessionModel?.model || model;
  const strataQwen4 = (providerId || resolvedProvider).toLowerCase() === "strata"
    && /^qwen4-/i.test(modelId || model || "");
  const effortChoices = strataQwen4
    ? CHAT_REASONING_LEVELS.filter(({ id }) => id !== "minimal" && id !== "medium")
    : CHAT_REASONING_LEVELS;
  const effortValue = (level: string) => strataQwen4
    ? level === "minimal" ? "low" : level === "medium" ? "high" : level
    : level;
  const effortLabel = (id: string) => strataQwen4 && id === "max" ? "X-High" : id;
  const [actions, setActions] = useState<number | null>(null);
  const [answerEdit, setAnswerEdit] = useState<string | null>(null);
  const regenerate = useRef<{ session: string; prompt: string } | null>(null);
  useEffect(() => {
    const intent = regenerate.current;
    if (!intent || intent.session !== session || transcriptSession !== session || transcriptState !== "ready") return;
    regenerate.current = null;
    if (!busy && canCompose && !input) send(intent.prompt);
    else draftMessage(intent.prompt);
  }, [session, transcriptSession, transcriptState, send, busy, canCompose, input]);
  useEffect(() => { setAnswerEdit(null); }, [actions]);
  const [branching, setBranching] = useState(false);
  const actionGroup = useRef<HTMLDivElement>(null);
  useEffect(() => { setActions(null); }, [session]);
  useEffect(() => {
    if (actions !== null) actionGroup.current?.scrollIntoView?.({ block: "nearest" });
  }, [actions]);
  function draftMessage(text: string) {
    setInput(previous => previous ? previous + "\n\n" + text : text);
    setActions(null);
    requestAnimationFrame(() => document.getElementById("qubit-chat-input")?.focus());
  }
  async function branchAt(index: number, edit: boolean, mode?: "editAnswer" | "regenerate") {
    if (busy || branching || !canCompose || routed || input) return;
    setBranching(true);
    try {
      const target = messages[index];
      let id = target.rowId;
      if (id == null) {
        // Fresh SSE rows do not have a database id yet. Do not guess the
        // boundary when another tab has appended or the page is truncated.
        const { messages: rows, total } = await readMessages(session);
        const row = rows[index];
        if (total !== messages.length || typeof row?.meta?.id !== "number" ||
            row.role !== target.role || row.content !== target.text)
          throw new Error("The transcript changed. Reload before branching.");
        id = row.meta.id;
      }
      if (sessionRef.current !== session) return;
      const result = await api.createChatSession("", undefined, {
        branch_from: session, message_id: id, before: edit,
        ...(mode === "editAnswer" && answerEdit != null ? { edited_answer: answerEdit } : {}),
      });
      const next = result.session?.id;
      if (!next || sessionRef.current !== session) return;
      storageSet(pointerKey, next);
      setSearchParams(previous => {
        const params = new URLSearchParams(previous);
        params.set("resume", next);
        return params;
      });
      setSessionListNonce(n => n + 1);
      if (mode === "regenerate") regenerate.current = { session: next, prompt: target.text };
      else if (edit) draftMessage(target.text);
      if (!window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) void emitFx("pop");
    } catch (error) {
      if (sessionRef.current === session) setError(error instanceof Error ? error.message : "Branch unavailable");
    } finally {
      setBranching(false);
    }
  }
  const loadMission = useCallback((prompt: string) => {
    setInput((current) => current.trim() ? `${current}\n\n${prompt}` : prompt);
  }, []);
  const modelToolsLabel = `${t.app.modelToolsSheetTitle} ${t.app.modelToolsSheetSubtitle}`;
  const toolsModuleLabel =
    t.common?.tools || t.app.modelToolsSheetSubtitle.replace(/^&\s*/, "");

  return (
    <div className="qchat qplate flex min-h-0 flex-1 flex-col gap-2" data-manga-agent="">
      <PluginSlot name="chat:top" />

      <div className="qchat__workspace flex min-h-0 flex-1 flex-col">
        <section
          aria-label="Qubit Chat transcript"
          className={cn(
            "qchat__conversation relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-lg",
            "border border-current/15 bg-background-base/60 p-2 sm:p-3",
          )}
        >
          <div className="qchat__header flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-current/10 pb-2">
            <div className="flex min-w-0 items-center gap-2">
              <Typography
                mondwest
                className="qchat__title text-sm tracking-[0.08em] text-text-secondary"
              >
                Qubit Chat
              </Typography>
              <span
                className="text-xs text-text-tertiary"
                data-testid="chat-model" title={[sessionModel?.provider, displayModel].filter(Boolean).join(" / ") || undefined}
              >
                {displayModel ? `model ${displayModel}` : model === null ? "Loading model…" : "Model unavailable"}
              </span>
              {isVoiceSession ? (
                <label className="inline-flex items-center gap-1">
                  <input type="checkbox" className="qchat-select-message"
                    data-testid="voice-follow-toggle" checked={followVoice}
                    onChange={event => setFollowVoice(event.currentTarget.checked)} />
                  Follow
                </label>
              ) : null}
              {followLiveVoice ? (
                <span
                  data-testid="voice-live"
                  data-state="live"
                  role="status"
                  aria-label="Live voice session active — voice turns appear automatically"
                  title="Live voice session — new Right-Ctrl / wake turns appear here without a reload"
                  className="inline-flex items-center gap-1 rounded border border-accent/40 bg-accent/10 px-1.5 py-0.5 text-xs text-midground"
                >
                  <span
                    className="h-1.5 w-1.5 rounded-full bg-accent"
                    aria-hidden="true"
                  />
                  live voice
                  <span data-testid="voice-live-count" className="font-mono">
                    {messages.length}
                  </span>
                </span>
              ) : null}
              {newestVoiceSession && newestVoiceSession !== session ? (
                <Button
                  variant="secondary"
                  data-testid="open-voice-session"
                  onClick={() => {
                    if (newestVoiceSession) openVoiceSession(newestVoiceSession);
                  }}
                  title={`Open the live voice session ${newestVoiceSession}`}
                  className="rounded border border-accent/40 px-1.5 py-0.5 text-xs text-midground hover:bg-midground/10"
                >
                  Open live voice session
                </Button>
              ) : null}
              {isVoiceSession ? (
                <div
                  data-testid="voice-session-controls"
                  className="flex min-w-0 flex-wrap items-center gap-1 text-xs text-text-tertiary"
                  title="Voice turns are isolated in the voice-* namespace; retention is edited in Voice settings."
                >
                  <span className="font-mono">{session}</span>
                  {voiceSessionInfo ? (
                    <span data-testid="voice-session-policy">
                      {voiceSessionInfo.mode === "per_command"
                        ? "per-command sessions"
                        : "single shared session"}
                      {" · "}
                      {formatVoiceRetention(voiceSessionInfo)}
                    </span>
                  ) : voiceSessionInfoError ? (
                    <span data-testid="voice-session-policy">
                      retention unavailable
                    </span>
                  ) : (
                    <span data-testid="voice-session-policy">
                      loading retention…
                    </span>
                  )}
                  <a
                    href="/voice-edit"
                    className="rounded px-1 py-0.5 text-midground hover:bg-midground/10"
                    aria-label="Open voice session retention settings"
                  >
                    retention settings
                  </a>
                  <span>old voice sessions prune automatically</span>
                </div>
              ) : null}
            </div>

            <div className="flex items-center gap-1">
              <HoverTooltip floating content="Terminal input (Qubit policy)">
                <Button fx={false}
                  variant="secondary"
                  onClick={() => setTerminalNoticeOpen((open) => !open)}
                  {...{ "aria-expanded": String(terminalNoticeOpen) }}
                  aria-label="Terminal input"
                >
                  <Terminal className="h-4 w-4" />
                </Button>
              </HoverTooltip>
              <HoverTooltip floating content="Debug overlay (runtime + logs)">
                <Button fx={false}
                  variant="secondary"
                  onClick={() => setDebugOpen((open) => !open)}
                  {...{ "aria-expanded": String(debugOpen) }}
                  aria-label={debugOpen ? "Hide debug overlay" : "Show debug overlay"}
                >
                  <Bug className="h-4 w-4" />
                </Button>
              </HoverTooltip>
              <HoverTooltip floating
                content={sidePanelOpen ? "Collapse chat side panel" : "Show chat side panel"}
              >
                <Button fx={false}
                  variant="secondary"
                  onClick={() =>
                    setSidePanelOpen((open) => {
                      const next = !open;
                      writeChatPanelCollapsed(!next);
                      return next;
                    })
                  }
                  {...{ "aria-expanded": String(sidePanelOpen), "aria-controls": "chat-side-panel" }}
                  aria-label={
                    sidePanelOpen
                      ? "Collapse chat side panel"
                      : "Show chat side panel"
                  }
                  title={
                    sidePanelOpen
                      ? "Collapse chat side panel"
                      : "Show chat side panel"
                  }
                >
                  {sidePanelOpen ? (
                    <PanelRightClose className="h-4 w-4" />
                  ) : (
                    <PanelRightOpen className="h-4 w-4" />
                  )}
                </Button>
              </HoverTooltip>
            </div>
          </div>

          {foreignSession ? (
            <div
              data-testid="foreign-session-banner"
              className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-accent/40 bg-accent/5 px-3 py-2 text-xs"
            >
              <Terminal className="h-3.5 w-3.5 shrink-0 text-midground" />
              <span className="text-text-secondary">
                <span className="font-mono">{foreignSession}</span> is a
                {" "}/chat session, not a Qubit Chat session.
              </span>
              <a
                href={sessionResumeHref(foreignSession, scopedProfile)}
                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-midground hover:bg-midground/10"
              >
                open in /chat
              </a>
              <Button
                variant="secondary"
                onClick={startFresh}
                className="ml-auto rounded px-1.5 py-0.5 text-text-tertiary hover:bg-midground/10 hover:text-foreground"
              >
                start a new Qubit chat
              </Button>
            </div>
          ) : null}

          <div className="qchat-session">
            <span aria-label="Conversation counts">
              {transcriptUserTurns} {transcriptUserTurns === 1 ? "prompt" : "prompts"}
              {transcriptToolRuns > 0 && ` · ${transcriptToolRuns} tool messages`}
            </span>
          <details className="qchat__voice-details">
            <summary>Voice details <span className="sr-only">(engine, microphone and connection diagnostics)</span></summary>
            <div
            role="status"
            data-testid="voice-status"
            data-state={voiceState}
            className="qchat__voice-status mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 border border-current/10 px-2 py-1 text-xs text-text-tertiary"
          >
            <span>
              engine: <span className="font-mono">{inputEngine}</span>
            </span>
            <span>
              active: <span className="font-mono">{activeEngine ?? "—"}</span>
            </span>
            <span>
              mic: <span className="font-mono">{voiceState}</span>
            </span>
            <span data-testid="voice-engine-label">
              stt: <span className="font-mono">{voice.engineLabel || "—"}</span>
            </span>
            <span data-testid="voice-latency">
              ttfp:{" "}
              <span className="font-mono">
                {voice.metrics.timeToFirstPartialMs == null
                  ? "—"
                  : `${Math.round(voice.metrics.timeToFirstPartialMs)}ms`}
              </span>
            </span>
            <span data-testid="voice-connected">
              link:{" "}
              <span className="font-mono">
                {voice.connected ? "connected" : "—"}
              </span>
            </span>
            <span
              data-testid="right-ctrl-status"
              data-state={rightCtrlState}
              title={
                rightCtrlReason
                  ? `Right-Ctrl unavailable: ${rightCtrlReason}`
                  : "Right-Ctrl push-to-talk is ready"
              }
            >
              Right-Ctrl:{" "}
              <span className="font-mono">
                {desktopHelperLive ? "desktop helper" : rightCtrlState}
              </span>
              {desktopHelperLive
                ? " (system-wide)"
                : rightCtrlReason
                  ? ` (${rightCtrlReason})`
                  : ""}
            </span>
            <span data-testid="voice-privacy">{voicePrivacy}</span>
            {voiceFallback ? (
              <span data-testid="voice-fallback" className="text-warning">
                fallback: {voiceFallback}
              </span>
            ) : null}
            {/* D1 Task 6: listener state bound to the existing voice-state
                source (held key + controller snapshot + config engine +
                availability reason). No new backend route. */}
            <span
              data-testid="listener-state"
              data-listening={
                desktopHelperLive || rightCtrlHeld || voiceActive
                  ? "listening"
                  : "idle"
              }
              title={
                rightCtrlReason ?? voiceFallback ?? "voice listener state"
              }
            >
              Right-Ctrl:{" "}
              <span className="font-mono">
                {desktopHelperLive
                  ? "desktop helper"
                  : rightCtrlHeld || voiceActive
                    ? "listening"
                    : "idle"}
              </span>
              {" | "}engine:{" "}
              <span className="font-mono">{inputEngine}</span>
              {rightCtrlReason ?? voiceFallback
                ? ` (${rightCtrlReason ?? voiceFallback})`
                : ""}
            </span>
            {voiceNotice ? (
              <span data-testid="voice-notice">{voiceNotice}</span>
            ) : null}
            </div>
          </details>
          </div>

          {terminalNoticeOpen && (
            <div
              role="note"
              data-state="refused"
              className="mt-2 border border-warning/50 bg-warning/10 px-3 py-2 text-xs text-warning"
            >
              <span className="font-mono font-semibold">[PTY_NO_SHELL]</span>{" "}
              Qubit policy refuses a raw terminal/PTY in the dashboard. Use the
              message composer below (the canonical shared chat turn) or the CLI
              `qubit` for shell work. Nothing was executed.
            </div>
          )}

          {debugOpen && (
            <div
              data-state={debugState}
              role="region"
              aria-label="Debug overlay"
              className="mt-2 border border-border bg-background-base/80 px-3 py-2 text-xs"
            >
              <div className="mb-1 flex items-center justify-between gap-2">
                <span className="font-mondwest tracking-[0.08em] text-text-secondary">
                  Debug · runtime
                </span>
                <Button
                  variant="secondary"
                  onClick={loadDebug}
                  disabled={debugState === "loading"}
                  aria-label="Refresh debug overlay"
                >
                  {debugState === "loading" ? <span>…</span> : "refresh"}
                </Button>
              </div>
              {debugState === "loading" ? (
                <div role="status" aria-busy="true" className="flex flex-col items-start gap-1 text-text-tertiary">
                  <MangaChatLoader label="Loading runtime + logs…" />
                </div>
              ) : debugState === "error" ? (
                <p role="alert" className="text-destructive">
                  {debugError}
                </p>
              ) : (
                <>
                  <p className="text-text-secondary">
                    gateway: <span className="font-mono">{debugRuntime}</span>
                  </p>
                  {debugInventory ? (
                    <p className="text-text-secondary">
                      runtime:{" "}
                      <span className="font-mono">
                        {JSON.stringify({
                          agent:
                            (debugInventory.agent as { state?: string })
                              ?.state ?? null,
                          broker:
                            (debugInventory.broker as { state?: string })
                              ?.state ?? null,
                          approvals:
                            (debugInventory.approvals as { pending?: number })
                              ?.pending ?? null,
                          provider:
                            (
                              debugInventory.providers as {
                                resident_alias?: string;
                              }
                            )?.resident_alias ?? null,
                        })}
                      </span>
                    </p>
                  ) : null}
                  <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[0.6875rem] leading-tight text-text-tertiary">
                    {debugLogs.length > 0
                      ? debugLogs.join("\n")
                      : "No log lines found."}
                  </pre>
                </>
              )}
            </div>
          )}

          <div
            ref={scrollRef}
            onScroll={(event) => {
              const el = event.currentTarget;
              followTranscriptRef.current =
                el.scrollHeight - el.scrollTop - el.clientHeight < 48;
            }}
            role="log"
            aria-live="polite"
            aria-relevant="additions text"
            aria-busy={busy}
            className="qchat__transcript min-h-0 flex-1 overflow-y-auto overflow-x-hidden py-3"
          >
            {chatPaneLoading ? (
              <div
                data-state="loading"
                className="qchat__transcript-loading"
              >
                <MangaChatLoader label="Loading conversation…" />
              </div>
            ) : !hasMessages && !busy ? (
              <div
                data-state="empty"
                className="qchat__empty flex h-full min-h-[8rem] flex-col items-center justify-center gap-2 text-center text-sm text-text-tertiary"
              >
                <p>Start a new run.</p>
                <p>
                  Choose a mission to prepare a prompt, or write your own below.
                </p>
                <div className="qchat__qubit-probe" aria-hidden="true">
                  <span className="qchat__qubit-ket">|0⟩</span>
                  <span className="qchat__qubit-wire"><i /></span>
                  <span className="qchat__qubit-symbol">ψ</span>
                  <span className="qchat__qubit-wire"><i /></span>
                  <span className="qchat__qubit-ket">|1⟩</span>
                  <span className="qchat__qubit-equation">α|0⟩ + β|1⟩</span>
                </div>
                <div className="qchat__mission-picker" aria-label="Mission presets">
                  <h2 className="qchat__mission-caption">Choose a mission</h2>
                  <div className="qchat__mission-list">
                    <Button
                      variant="secondary"
                      className="qchat__mission-card qchat__mission-card--violet"
                      onClick={() => loadMission("Help me trace a bug. Inspect the available context, list three plausible causes, then suggest the safest next check before changing anything.")}
                      aria-label="Load the Trace a bug mission into the composer"
                    >
                      <Bug className="qchat__mission-icon" aria-hidden="true" />
                      <span>TRACE A BUG</span>
                      <span className="qchat__mission-detail">Find the cause and safest next check</span>
                      <ArrowUpRight className="qchat__mission-arrow" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="secondary"
                      className="qchat__mission-card qchat__mission-card--cyan"
                      onClick={() => loadMission("Map this system for me. Explain its key components, how data moves between them, and where a new feature should be added.")}
                      aria-label="Load the Map this system mission into the composer"
                    >
                      <GitBranch className="qchat__mission-icon" aria-hidden="true" />
                      <span>MAP THE SYSTEM</span>
                      <span className="qchat__mission-detail">See the components and data flow</span>
                      <ArrowUpRight className="qchat__mission-arrow" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="secondary"
                      className="qchat__mission-card qchat__mission-card--amber"
                      onClick={() => loadMission("Pressure-test this plan. Find hidden assumptions, failure modes, and the smallest experiment that would prove or disprove it.")}
                      aria-label="Load the Pressure-test a plan mission into the composer"
                    >
                      <Code className="qchat__mission-icon" aria-hidden="true" />
                      <span>PRESSURE-TEST A PLAN</span>
                      <span className="qchat__mission-detail">Expose assumptions and smallest test</span>
                      <ArrowUpRight className="qchat__mission-arrow" aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              </div>
            ) : (
              <>
                {selectedMessages.size > 0 && (
                  <div
                    data-state="selection"
                    className="mb-2 flex flex-wrap items-center gap-2 border border-border bg-muted/20 px-3 py-2 text-xs"
                  >
                    <span className="text-text-secondary">
                      {selectedMessages.size} selected
                    </span>
                    <Button
                      variant="secondary"
                      onClick={copySelected}
                      aria-label="Copy selected messages"
                    >
                      <Copy className="h-3.5 w-3.5" />
                      {copyState === "selection" ? "copied" : "copy selected"}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => setSelectedMessages(new Set())}
                      aria-label="Clear message selection"
                    >
                      clear
                    </Button>
                  </div>
                )}
                <ul className="qchat__messages flex list-none flex-col gap-3">
                {messages.map((message, index) => (
                  <li
                    key={`${message.role}-${index}`}
                    data-message-index={index}
                    className={cn(
                      "qchat__message rounded-lg border px-3 py-2 text-sm",
                      message.kind === "tool"
                        ? "qchat__message--tool"
                        : message.role === "user"
                          ? "qchat__message--user"
                          : "qchat__message--assistant",
                      message.kind === "tool"
                        ? "mr-6 border-dashed border-current/15 bg-background-base/40"
                        : message.role === "user"
                          ? "ml-6 border-accent/40 bg-accent/10"
                          : "mr-6 border-current/15 bg-background-base/70",
                    )}
                  >
                    {message.kind === "tool" ? (
                      <div className="mb-1 flex items-center gap-2 text-xs font-semibold tracking-wide text-text-tertiary">
                        <ToolIcon name={message.toolName} />
                        <span>
                          {message.toolName
                            ? `tool: ${message.toolName}`
                            : "tool"}
                        </span>
                      </div>
                    ) : (
                      <div className="mb-1 flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold tracking-wide text-text-secondary">
                          {message.role === "user" ? "You" : "Qubit"}
                        </span>
                        <button className="qchat-copy" type="button" aria-label={`Copy message ${index + 1}`}
                          onClick={() => void copyMessageText(message.text, index)}>
                          {copyState === index ? "Copied" : <Copy size={14} />}
                        </button>
                        <button type="button" className="qchat-more"
                          aria-label={`Message actions ${index + 1}`} aria-expanded={actions === index}
                          onClick={() => setActions(actions === index ? null : index)}>•••</button>
                        <input type="checkbox"
                          checked={selectedMessages.has(index)}
                          onChange={() => toggleSelected(index)}
                          aria-label={`Select message ${index + 1} from ${message.role === "user" ? "You" : "Qubit"}`}
                          className="qchat-select-message"
                        />
                      </div>
                    )}
                    {actions === index && message.kind !== "tool" && (
                      <div ref={actionGroup} className="qchat-tools" role="group" aria-label="Message actions"
                        onKeyDown={e => { if (e.key === "Escape") setActions(null); }}>
                        {canCompose && <Button variant="secondary" disabled={busy}
                          onClick={() => draftMessage(message.text.replace(/^/gm, "> ") + "\n")}>Quote</Button>}
                        {canCompose && message.role === "user" && <Button variant="secondary" disabled={busy}
                          onClick={() => draftMessage(message.text)}>Reuse prompt</Button>}
                        <Button variant="secondary" onClick={() => {
                          const link = document.createElement("a");
                          link.href = URL.createObjectURL(new Blob([message.text], {type:"text/markdown"}));
                          link.download = `qubit-message-${index + 1}.md`;
                          link.click();
                          setTimeout(() => URL.revokeObjectURL(link.href), 1000);
                        }}>Save .md</Button>
                        {!routed && canCompose && !isVoiceSession && <>
                          <Button variant="primary" disabled={busy || branching || Boolean(input)}
                            onClick={() => void branchAt(index, message.role === "user")}>
                            {branching ? "Branching…" : message.role === "user" ? "Edit in new chat" : "Branch here"}
                          </Button>
                          {message.role === "assistant" && messages[index - 1]?.role === "user" &&
                            <Button variant="secondary" disabled={busy || branching || Boolean(input)}
                              onClick={() => void branchAt(index - 1, true)}>Retry in new chat</Button>}
                          {message.role === "assistant" && messages[index - 1]?.role === "user" &&
                            <Button variant="primary" disabled={busy || branching || Boolean(input)}
                              onClick={() => void branchAt(index - 1, true, "regenerate")}>Regenerate</Button>}
                          <Button variant="secondary" disabled={busy || branching || Boolean(input)}
                            onClick={() => void branchAt(index, false)}>Rewind to here</Button>
                          {message.role === "assistant" && <Button variant="secondary" disabled={busy || branching || Boolean(input)}
                            onClick={() => setAnswerEdit(answerEdit === null ? message.text : null)}>
                            {answerEdit === null ? "Edit answer" : "Cancel edit"}</Button>}
                          {answerEdit !== null && <div className="qchat-edit-answer">
                            <textarea aria-label="Edited answer" autoFocus maxLength={100000} rows={5}
                              value={answerEdit} onChange={event => setAnswerEdit(event.target.value)} />
                            <Button variant="primary" disabled={!answerEdit.trim() || busy || branching || Boolean(input)}
                              onClick={() => void branchAt(index, false, "editAnswer")}>Save in new chat</Button>
                          </div>}
                          <small>{input ? "Clear the composer to branch." : "Edits and rewinds preserve the original chat. Regenerate sends the prompt again in a new chat."}</small>
                        </>}
                      </div>
                    )}
                    {showThinking && message.thought && <ThoughtPanel text={message.thought} />}
                    {showThinking && !message.thought && !!message.reasoningTokens && (
                      <details className="qchat-thought"><summary>Thinking · {message.reasoningTokens} tokens</summary>
                        Model-reported reasoning tokens included in output usage.
                      </details>
                    )}
                    <div className="whitespace-pre-wrap break-words">
                      {message.report ? (
                        <Markdown content={message.text} />
                      ) : (
                        message.text
                      )}
                    </div>
                    {message.role === "assistant" && message.text ? (
                      <div className="mt-1 flex items-center gap-2">
                        <ReadAloudButton
                          messageId={message.taskKey || `m${index}`}
                          text={message.text}
                        />
                      </div>
                    ) : null}
                    {message.reportText ? (
                      <details
                        data-testid="message-report-full"
                        className="mt-1 text-xs"
                      >
                        <summary className="cursor-pointer text-text-tertiary hover:text-foreground">
                          Full /chat report
                        </summary>
                        <div className="mt-1 whitespace-pre-wrap break-words text-text-secondary">
                          <Markdown content={message.reportText} />
                        </div>
                      </details>
                    ) : null}
                    {message.taskKey ? (
                      <div
                        data-testid="message-task-key"
                        className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-text-tertiary"
                      >
                        <span>
                          task <span className="font-mono">{message.taskKey}</span>
                          {message.report ? " · Spark report" : ""}
                        </span>
                        <a
                          href={`/chat?resume=${encodeURIComponent(message.taskKey)}`}
                          aria-label={`Open /chat session ${message.taskKey}`}
                          className="inline-flex items-center gap-1 rounded px-1 py-0.5 text-midground hover:bg-midground/10"
                        >
                          <Terminal className="h-3 w-3" />
                          open in /chat
                        </a>
                      </div>
                    ) : null}
                    {message.sources && message.sources.length > 0 ? (
                      <div
                        data-testid="message-sources"
                        className="mt-1 text-xs text-text-tertiary"
                      >
                        <span className="font-semibold">Sources:</span>{" "}
                        {message.sources.map((src, i) => (
                          <span key={`${i}-${src}`}>
                            {i > 0 ? ", " : ""}
                            {/^https?:\/\//i.test(src) ? (
                              <a
                                href={src}
                                target="_blank"
                                rel="noreferrer"
                                className="underline underline-offset-2"
                              >
                                {src}
                              </a>
                            ) : (
                              <span className="font-mono">{src}</span>
                            )}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {message.kind !== "tool" && message.role === "assistant" ? (
                      <SandboxedHtmlPreview html={message.text} />
                    ) : null}
                    {message.meta ? (
                      <div className="mt-1 text-xs text-text-tertiary">
                        {message.meta}
                      </div>
                    ) : null}
                  </li>
                ))}
                {taskProgress ? (
                  <li
                    data-testid="task-progress"
                    data-status={taskProgress.status}
                    className="qchat__message qchat__message--progress mr-6 rounded-lg border border-accent/40 bg-accent/5 px-3 py-2 text-sm"
                    aria-live="polite"
                  >
                    <div className="mb-1 flex items-center gap-2 text-xs font-semibold tracking-wide text-text-secondary">
                      {taskProgress.status === "working" ? (
                        <Spinner className="shrink-0" />
                      ) : null}
                      <span>
                        {taskProgress.status === "working"
                          ? "Working in /chat"
                          : taskProgress.status === "done"
                            ? "Build finished — Spark report below"
                            : taskProgress.status === "cancelled"
                              ? "Build cancelled"
                              : "Build failed"}
                      </span>
                      <span className="font-mono font-normal text-text-tertiary">
                        {taskProgress.key}
                      </span>
                    </div>
                    {taskProgress.detail ? (
                      <div className="whitespace-pre-wrap break-words text-xs text-text-tertiary">
                        {taskProgress.detail}
                      </div>
                    ) : null}
                    <a
                      href={`/chat?resume=${encodeURIComponent(taskProgress.key)}`}
                      data-testid="task-open-chat"
                      aria-label={`Open the /chat session ${taskProgress.key} in the terminal`}
                      className="mt-1 inline-flex items-center gap-1.5 rounded px-1 py-0.5 text-xs text-midground hover:bg-midground/10"
                    >
                      <Terminal className="h-3.5 w-3.5" />
                      open in /chat
                    </a>
                  </li>
                ) : null}
                {busy && showThinking && thoughtText && (
                  <li><ThoughtPanel text={thoughtText} live={!streamingText} /></li>
                )}
                {busy && streamingText ? (
                  <li
                    data-state="streaming"
                    className="qchat__message qchat__message--assistant qchat__message--streaming mr-6 rounded-lg border border-current/15 bg-background-base/70 px-3 py-2 text-sm"
                    aria-live="polite"
                  >
                    <div className="mb-1 text-xs font-semibold tracking-wide text-text-secondary">
                      Qubit
                    </div>
                    <div className="whitespace-pre-wrap break-words">
                      {streamingText}
                    </div>
                  </li>
                ) : busy ? (
                  <li
                    data-state="loading"
                    data-activity={assistantActivity}
                    className="qchat__activity"
                    aria-live="polite"
                  >
                    <MangaChatLoader size="inline" />
                    <span>
                      {assistantActivity === "summarizing"
                        ? "Summarizing this session…"
                        : showThinking && thoughtText ? "Writing…" : showThinking ? "Qubit is thinking…" : "Generating…"}
                    </span>
                  </li>
                ) : null}
                </ul>
              </>
            )}
          </div>

          {error ? (
            <div
              role="alert"
              data-state="degraded"
              className="mt-2 flex flex-wrap items-center gap-2 border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              <span className="min-w-0 flex-1 break-words">{error}</span>
              {routed && failedProfileTurn?.key === recoveryKey && !currentRecovery ? (
                <NativeButton type="button" outlined disabled={busy}
                  onClick={() => send(failedProfileTurn.turn.text, "thinking", undefined, undefined, failedProfileTurn.turn.id)}
                  aria-label="Retry the last failed turn">
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retry
                </NativeButton>
              ) : retryText ? (
                <Button
                  variant="secondary"
                  onClick={() => send(retryText)}
                  aria-label="Retry the last message"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retry
                </Button>
              ) : null}
            </div>
          ) : null}

          {voiceError ? (
            <div
              role="alert"
              data-state="degraded"
              className="mt-2 border border-warning/50 bg-warning/10 px-3 py-2 text-xs text-warning"
            >
              {voiceError}
            </div>
          ) : null}

          {attachError ? (
            <div
              role="alert"
              data-testid="attach-error"
              data-state="degraded"
              className="mt-2 border border-warning/50 bg-warning/10 px-3 py-2 text-xs text-warning"
            >
              Attach failed: {attachError}
            </div>
          ) : null}

          {routed && currentRecovery && !busy ? (
            <div className="mt-2 flex flex-col items-start gap-2 rounded-md border border-border px-3 py-2">
              <p role="status" className="text-sm text-text-secondary">
                {recoveryNotice || "Check your last turn before sending another message."}
              </p>
              <div className="flex flex-wrap gap-2">
                <NativeButton type="button" className="min-h-[44px]" disabled={recovering}
                  onClick={() => void checkProfileTurn(false)}>
                  Check turn
                </NativeButton>
                {retrySubmission === currentRecovery.id && !currentRecovery.image ? (
                  <NativeButton type="button" className="min-h-[44px]" disabled={recovering}
                    onClick={() => send(currentRecovery.text, "thinking", currentRecovery.id)}>
                    Retry same message
                  </NativeButton>
                ) : null}
                {retrySubmission !== currentRecovery.id ? (
                  <NativeButton type="button" outlined className="min-h-[44px]" disabled={recovering}
                    onClick={() => void checkProfileTurn(true)}>
                    Stop turn
                  </NativeButton>
                ) : null}
              </div>
            </div>
          ) : null}

          {readOnlyHistory && transcriptState === "ready" ? (
            <div className="mt-2 flex flex-col items-start gap-2 rounded-md border border-border px-3 py-2 sm:flex-row sm:items-center">
              <p className="min-w-0 flex-1 text-sm text-text-secondary">
                Copy this read-only history into a new chat.
              </p>
              <NativeButton
                type="button"
                className="min-h-[44px]"
                disabled={copyingHistory || busy}
                aria-busy={copyingHistory}
                onClick={() => void continueHistory()}
              >
                {copyingHistory ? "Copying history…" : "Continue in new chat"}
              </NativeButton>
            </div>
          ) : null}

          {routed && isActive && session !== DEFAULT_SESSION && (busy || transcriptState === "ready") ? (
            <ProfileChatApprovalBanner key={transcriptKey} session={session} profile={scopedProfile} />
          ) : null}

          {canCompose && pendingConfirm ? (
            <div
              role="status"
              data-testid="pending-confirmation"
              aria-live="polite"
              aria-label="Awaiting confirmation"
              className="mt-2 flex flex-wrap items-center gap-2 rounded-md border border-accent/50 bg-accent/10 px-3 py-2 text-xs text-text-primary"
            >
              <div className="min-w-0 flex-1">
                <span className="font-semibold">Awaiting confirmation</span>
                <span className="ml-1 text-text-secondary">
                  {pendingConfirm.action_summary
                    ? pendingConfirm.action_summary
                    : "a staged action needs your yes/no"}
                </span>
              </div>
              <Button
                onClick={() => send("yes")}
                disabled={busy}
                aria-label="Confirm the staged action"
              >
                Confirm
              </Button>
              <Button
                variant="secondary"
                onClick={() => send("no")}
                disabled={busy}
                aria-label="Cancel the staged action"
              >
                Cancel
              </Button>
            </div>
          ) : null}

          {canCompose && routed && nextPickerOpen ? (
            <Suspense>
              <NextTurnModelPicker
                title="Model for next turn"
                turnOnly
                loader={(options) => api.getModelOptions({ profile: scopedProfile, ...options })}
                currentOverride={nextModel ?? sessionModel}
                currentOverrideLabel={nextModel ? "next turn" : "this chat"}
                onClose={() => setNextPickerOpen(false)}
                onApply={({ provider, model }) => {
                  setNextModel({ provider, model });
                  setNextReasoning("");
                }}
              />
            </Suspense>
          ) : null}

          {canCompose && <form
            onSubmit={onSubmit}
            className="qchat__composer mt-2 flex shrink-0 flex-wrap items-end gap-2 border-t border-current/10 pt-2"
          >
            <div className="qchat-write relative min-w-full flex-1 sm:min-w-0">
              {slashVisible ? (
                <div
                  role="listbox"
                  aria-label="Slash commands"
                  className="absolute bottom-full left-0 right-0 z-10 mb-2 max-h-64 overflow-y-auto rounded-md border border-border bg-popover text-sm shadow-xl"
                >
                  {slashMatches.map((match, i) => (
                    <ListItem
                      key={match.name}
                      role="option"
                      active={i === slashActive}
                      aria-selected={i === slashActive}
                      onMouseEnter={() => setSlashIndex(i)}
                      {...({
                        onMouseDown: (e: React.MouseEvent<HTMLElement>) => {
                          // Apply before the textarea loses focus (click would
                          // blur first); the composer is refocused in applySlash.
                          e.preventDefault();
                          applySlash(match);
                        },
                      } as Record<string, unknown>)}
                      className={cn(
                        "flex w-full items-center gap-2 px-3 py-1.5 text-left",
                        i === slashActive && "bg-accent/10",
                      )}
                    >
                      <span className="shrink-0 truncate font-mono text-xs">
                        {match.name}
                      </span>
                      <span className="ml-auto truncate text-xs text-text-tertiary">
                        {match.description}
                      </span>
                    </ListItem>
                  ))}
                </div>
              ) : null}
              {!slashVisible && atHint ? (
                <div className="absolute bottom-full left-0 right-0 z-10 mb-2 rounded-md border border-border bg-popover px-3 py-1.5 text-xs text-text-tertiary shadow-xl">
                  Mention a skill or MCP server by name — @skills and @mcp
                  resolve through the agent turn.
                </div>
              ) : null}
              {images.length > 0 && (
                <div className="flex flex-wrap gap-2 py-2" aria-label="Attached images">
                  {images.map((image, index) => (
                    <div className="relative" key={index}>
                      <img src={image.url} alt={`Attachment ${index + 1}`}
                        className="size-16 rounded-lg border border-accent bg-black/30 object-contain" />
                      <button type="button" aria-label={`Remove image ${index + 1}`}
                        disabled={attachState === "describing"}
                        className="absolute right-0 top-0 size-6 rounded-full bg-black text-white"
                        onClick={() => {
                          setImages(prev => prev.filter((_, n) => n !== index));
                          setAttachError(null);
                        }}>×</button>
                    </div>
                  ))}
                  {!quick && images.length > 1 && <small>Agent mode sends these as one image grid.</small>}
                </div>
              )}
              <Textarea
                id="qubit-chat-input"
                ref={composerRef}
                label="Message Qubit"
                value={input}
                disabled={busy}
                rows={2}
                autoResize
                onChange={(value) => setInput(value)}
                onKeyDown={handleKeyDown}
                onPaste={onPasteImage}
                onDrop={onDropPath}
                onDragOver={(event) => event.preventDefault()}
                placeholder="Message Qubit… (Enter to send, Shift+Enter for newline)"
                aria-label="Message Qubit"
                className={cn(
                  "w-full rounded-md",
                  "disabled:opacity-60",
                )}
                style={{ maxHeight: 260, overflowY: "auto" }}
              />
            </div>
            <button ref={settingsTrigger} type="button" className="qchat-meter qchat-preferences" aria-controls="qchat-settings"
              onKeyDown={event => {
                if (chatSettings && event.key === "Escape") {
                  event.stopPropagation();
                  setChatSettings(false);
                }
              }}
              aria-expanded={chatSettings} aria-label="Chat settings" onClick={() => setChatSettings(open => !open)}>
              <SlidersHorizontal size={16} /><span>Chat settings</span>
              {(nextReasoning || reasoning) && <strong>{nextReasoning || reasoning}</strong>}
            </button>
            <div id="qchat-settings" hidden={!chatSettings} onKeyDown={event => {
              if (event.key === "Escape" && !event.defaultPrevented && event.currentTarget.contains(event.target as Node)) {
                event.stopPropagation();
                setChatSettings(false);
                settingsTrigger.current?.focus();
              }
            }}>
            <label
              className="flex shrink-0 items-center gap-1 text-xs text-text-tertiary"
              title={voiceEngineTitle}
            >
              <span className="sr-only">Voice engine</span>
              <Select
                label="Voice engine"
                data-testid="voice-engine-picker"
                className="text-xs text-text-secondary"
                value={inputEngine}
                onChange={(value) =>
                  handleEngineChange(normalizeVoiceEngine(value))
                }
                options={[
                  { value: "auto", label: "Voice: auto" },
                  { value: "browser", label: "Voice: browser" },
                  { value: "local", label: "Voice: local STT" },
                  { value: "terminal", label: "Voice: terminal" },
                ]}
              />
            </label>
            {routed && !currentRecovery ? (
              <div className="flex min-w-0 flex-wrap items-center gap-1">
                <NativeButton type="button" outlined className="min-h-[44px] max-w-full truncate"
                  aria-label={nextRouteLabel ? `Model for next turn ${nextRouteLabel}` : "Model for next turn"}
                  title={nextRouteLabel || undefined}
                  disabled={busy}
                  onClick={() => setNextPickerOpen(true)}>
                  {nextRouteLabel || "Next turn model"}
                </NativeButton>
                {nextModel ? (
                  <NativeButton type="button" ghost className="min-h-[44px]" disabled={busy}
                    onClick={() => { setNextModel(null); setNextReasoning(""); }}>
                    Clear model
                  </NativeButton>
                ) : null}
              </div>
            ) : null}
            {routed && !currentRecovery ? (
              <select
                aria-label="Reasoning for next turn"
                className="min-h-[44px]! max-w-full rounded-md border border-border bg-background px-2 text-sm text-text-primary"
                value={effortValue(nextReasoning)}
                onChange={(event) => setNextReasoning(event.target.value)}
                disabled={busy}
              >
                <option value="">Next turn reasoning</option>
                {effortChoices.map(({ id }) => (
                  <option key={id} value={id}>{id === "none" ? "Thinking off" : effortLabel(id)}</option>
                ))}
              </select>
            ) : null}
            {localStrata && (
              <div className="flex items-center gap-2 text-xs">
                <Select label="Chat mode" value={quick ? "quick" : "agent"}
                  disabled={busy} onChange={(value) => {
                    storageSet(modeKey, value);
                    setModeChoice({ key: modeKey, agent: value === "agent" });
                  }}
                  options={[
                    { value: "quick", label: "Quick · recent text" },
                    { value: "agent", label: "Agent · full tools" },
                  ]} />
              </div>
            )}
            {!routed && supportsReasoning ? (
              <label className="flex shrink-0 items-center gap-1 text-xs text-text-tertiary">
                <span className="sr-only">Reasoning effort</span>
                <Select
                  label="Reasoning effort"
                  data-testid="chat-reasoning-picker"
                  className="text-xs text-text-secondary"
                  value={effortValue(reasoning ?? "")}
                  onChange={handleReasoningChange}
                  options={[
                    { value: "", label: strataQwen4 ? "Thinking · profile default" : "Reasoning: default" },
                    ...effortChoices.map((l) => ({
                      value: l.id,
                      label: l.id === "none" ? "Thinking off" : "Thinking · " + effortLabel(l.id),
                    })),
                  ]}
                />
              </label>
            ) : null}
            <HoverTooltip floating content="Show thinking returned by Strata or reported token counts. Effort support varies by model.">
              <button type="button" className="qchat-meter" aria-pressed={showThinking} aria-label="Show thinking details"
                onClick={() => {
                  storageSet("qchat.showThinking", showThinking ? "off" : "on");
                  setShowThinking(!showThinking);
                }}>{showThinking ? "Hide thinking" : "Show thinking"}</button>
            </HoverTooltip>
              <small>Effort is a request to the model. Hide thinking changes only what you see.</small>
            </div>
            <HoverTooltip floating content="Refresh the last reported prompt size and model context limit">
              <button type="button" className="qchat-meter" disabled={refreshing || busy} aria-label="Refresh context usage"
                onClick={() => void refreshContext()}>
                <ContextRing percent={contextPercent(lastPromptTokens, contextWindow || null)}
                  usedTokens={lastPromptTokens} windowTokens={contextWindow || null} />
                <RotateCcw size={14} className={refreshing ? "motion-safe:animate-spin" : ""} />
              </button>
            </HoverTooltip>
            {contextNote && <button className="qchat-note" type="button" onClick={() => setContextNote("")}>
              <span role="status">{contextNote}</span> ×
            </button>}
            {voice.interimText ? (
              <div
                data-testid="voice-interim"
                aria-live="polite"
                title="Live interim transcription — replaced as you speak, not yet committed"
                className="min-w-full rounded-md border border-dashed border-accent/40 bg-accent/5 px-3 py-1.5 text-sm italic text-text-secondary"
              >
                {voice.interimText}
              </div>
            ) : null}
            {Boolean(activity.subagents?.length || activity.todos?.length) && <ChatWorkPanel
              activity={activity}
              busy={busy}
            />}
            {messages.some(message => message.report) && <ReportList
              messages={messages}
              onOpen={(index) => {
                setPaletteOpen(false);
                document
                  .querySelector(`[data-message-index="${index}"]`)
                  ?.scrollIntoView({ behavior: "smooth", block: "center" });
              }}
            />}
            <HoverTooltip floating content="Attach an image or import text from a PDF or file">
              <FileField
                ref={attachInputRef}
                label=""
                buttonLabel="Attach image, PDF or file"
                multiple
                accept="image/png,image/jpeg,image/gif,image/webp,.pdf,.txt,.text,.md,.markdown,.mdown,.log,.transcript,.trans,.vtt,.srt"
                showList={false}
                disabled={busy || attachState === "describing"}
                inputProps={{ "data-testid": "chat-attach-input" } as Record<string, unknown>}
                onFiles={(files) => {
                  void attachFiles(Array.from(files));
                  if (attachInputRef.current) attachInputRef.current.value = "";
                }}
              >
                <ImagePlus className="h-4 w-4" />
                {attachState === "describing" ? "Reading…" : "Attach"}
              </FileField>
            </HoverTooltip>
            <HoverTooltip floating content="Speak instead of typing (same backend turn)">
              <Button fx={false}
                type="button"
                variant="secondary"
                onClick={toggleVoice}
                {...{ "aria-pressed": voiceActive }}
                disabled={voice.state === "stopping" || (busy && !voiceActive)}
                aria-label={
                  voiceActive ? "Stop voice input" : "Voice input"
                }
                title="Speak instead of typing (same backend turn)"
              >
                {voiceActive ? (
                  <Square className="h-4 w-4" />
                ) : (
                  <Mic className="h-4 w-4" />
                )}
                {voiceActive ? "Stop" : "Voice"}
              </Button>
            </HoverTooltip>
            <div className="qchat-submit" data-running={busy}>
            {busy && assistantActivity !== "image" ? (
              <Button fx={false} type="button" onClick={stopProfileTurn} aria-label="Stop turn">
                <Square size={14} fill="currentColor" />
                Stop
              </Button>
            ) : (
            <Button fx={false}
              type="button"
              disabled={busy || chatPaneLoading || Boolean(recoveryBlocked) || attachState === "describing" || (!input.trim() && !images.length)}
              aria-label="Send"
              onClick={() => void submitComposer()}
            >
              <Send className="h-4 w-4" />
              Send
            </Button>
            )}
            </div>
          </form>}

          {copyState === "failed" && <span role="alert">Clipboard unavailable. Select the text to copy it manually.</span>}
          <div className="qchat__session-actions mt-2 flex items-center justify-between gap-2">
            <Button
              variant="secondary"
              onClick={startFresh}
              aria-label="Start a new chat session"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              New chat
            </Button>
            <Button
              variant="secondary"
              onClick={copyLast}
              disabled={!messages.some((m) => m.role === "assistant" && m.kind !== "tool")}
              aria-label="Copy last assistant response"
            >
              <Copy className="h-3.5 w-3.5" />
              {copyState === "last" ? "copied" : "copy last response"}
            </Button>
            <Button
              variant="secondary"
              onClick={summarizeSession}
              disabled={!canCompose || busy || messages.length === 0}
              aria-label="Ask the local brain to report on this session"
            >
              <FileText className="h-3.5 w-3.5" />
              summarize
            </Button>
            {!readOnlyHistory && <a
              href={sessionResumeHref(session, scopedProfile)}
              aria-label="Continue this session in the /chat terminal"
              className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-midground hover:bg-midground/10"
            >
              <Terminal className="h-3.5 w-3.5" />
              open in /chat
            </a>}
          </div>
        </section>

        {sidePanelOpen && (
          <div
            id="chat-side-panel"
            data-chat-inspector=""
            role="complementary"
            aria-label={modelToolsLabel}
            className="qchat__side flex min-h-0 shrink-0 flex-col overflow-hidden lg:h-full lg:w-60"
          >
            {/* Module heads use the shared plate primitive so this panel and
                the nav rail read as one system, not two skins. */}
            <section
              aria-labelledby="qchat-module-model"
              className="qchat__model-panel shrink-0"
            >
              <PlateModuleHead
                id="qchat-module-model"
                index="01"
                label={t.app.modelToolsSheetTitle}
              />
              <Suspense fallback={
                chatPaneLoading ? null : (
                  <div className="qchat__model-skeleton">
                    <MangaChatLoader label="Loading model controls…" />
                  </div>
                )
              }>
                <ChatSidebar
                  channel={channel}
                  profile={scopedProfile}
                  onDashboardNewSessionRequest={startFresh}
                  // The session's OWN stored model, exactly the shape /chat
                  // passes (its PTY grant). Passing it makes the panel show
                  // THIS session's model instead of the global default — the
                  // "independent panels" requirement — and selects the
                  // per-session write when the operator picks a model.
                  terminalModel={sessionModel?.model && !sessionModel.provider && resolvedProvider && !nextModel
                    ? { ...sessionModel, provider: resolvedProvider } : sessionModel}
                  sessionId={session}
                  onSessionModelChange={setSessionModel}
                />
              </Suspense>
            </section>
            <section
              aria-labelledby="qchat-module-tools"
              className="qchat__tools shrink-0"
            >
              <PlateModuleHead
                id="qchat-module-tools"
                index="02"
                label={toolsModuleLabel}
              />
              <ChatToolsSummary
                profile={scopedProfile}
                onMention={insertToolMention}
              />
            </section>
            <section className="qchat__artifacts shrink-0">
              <ChatSessionArtifacts key={session} sessionId={session} profile={scopedProfile} />
            </section>
            <section
              aria-labelledby="qchat-module-sessions"
              className="qchat__sessions"
            >
              <PlateModuleHead
                id="qchat-module-sessions"
                index="03"
                label={t.app.nav.sessions}
                className="px-3 pt-2"
              />
              <ChatSessionList
                key={sessionListNonce}
                // The panel lists the store this page's transcript actually
                // resumes: `GET /api/qubit/chat/sessions/<id>` (the default
                // `chat` source), the SAME ChatSessionStore the canonical
                // `/api/sessions` route reads first. The canonical route is a
                // merged SUPERSET — it appends receipt rows and, unlike the
                // chat route, does NOT filter the picker-noise rows (0-message
                // `dashboard-*` probes). Listing it put ~18% blank rows in the
                // panel (measured live: 55/300 canonical rows had 0 messages vs
                // 0/324 chat rows); clicking one resolves 200 with no messages
                // and renders the empty-state pane. `source="canonical"` was
                // wrong for a /chat host; the default store is the one whose
                // every row opens with a real transcript (upstream parity: one
                // store == the transcript store).
                activeSessionId={
                  freshChat
                    ? FRESH_CHAT_SESSION_ID
                    : session === DEFAULT_SESSION
                      ? null
                      : session
                }
                profile={scopedProfile}
                onNewChat={startFresh}
              />
            </section>
          </div>
        )}
      </div>

      <PluginSlot name="chat:bottom" />
      <CommandPalette
        open={paletteOpen}
        items={paletteItems}
        onClose={() => setPaletteOpen(false)}
        onSelect={runPaletteItem}
      />
    </div>
  );
}

// Bound the composite to six 1024px tiles and decode one file at a time.
async function joinChatImages(urls: string[]): Promise<string> {
  const tile = 1024;
  const canvas = document.createElement("canvas");
  canvas.width = tile * 2;
  canvas.height = tile * Math.ceil(urls.length / 2);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas unavailable");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  for (const [i, url] of urls.entries()) {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = (tile - 8) / Math.max(img.naturalWidth, img.naturalHeight);
    const w = img.naturalWidth * scale, h = img.naturalHeight * scale;
    ctx.drawImage(img, (i % 2) * tile + (tile - w) / 2,
      Math.floor(i / 2) * tile + (tile - h) / 2, w, h);
  }
  const result = canvas.toDataURL("image/jpeg", 0.92);
  if (!result.startsWith("data:image/jpeg;") || result.length > 13981039) throw new Error("Invalid grid");
  return result;
}
