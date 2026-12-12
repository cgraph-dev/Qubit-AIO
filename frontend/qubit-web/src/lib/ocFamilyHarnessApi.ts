/**
 * Qubit harness-router family API.
 *
 * Qubit-owned client for the Harness Router page (`/qubit-harness-router`).
 *
 * The Unified Harness Protocol pattern: harness list across backends, task
 * submit with a per-task harness switch, sessions create/resume/inspect,
 * streaming snapshots, files/artifacts, cancellation, and structured
 * failures — Qubit-only, onto existing Qubit backends.
 *
 * Every path lives under `/api/qubit/harness/<action>` (see {@link ROUTES});
 * reads go through `fetchJSON`, mutations through the shared
 * staged-confirmation round-trip (`runMutationWithConfirm`). No new HTTP or
 * CDP clients are introduced here: streaming is a polling snapshot over
 * `fetchJSON` (the same transport as every other dashboard read), never a new
 * WebSocket/EventSource client.
 *
 * Port mapping (existing Qubit backends the bridge wires these to):
 * - harnesses/tasks onto `WorkerGuard` `agent.session` roster + the planner
 *   tool backends + the `codex-runtime` port.
 * - task_submit onto `harness.task_submit` (`family_bot_harness.py`):
 *   composes the canonical session create (`sessions.create`) with one
 *   real agent turn (`conversations.turn`). task_cancel onto the read-only
 *   task ledger (`voicebridge/task_ledger.py`: `list_tasks` / `show`) for
 *   history plus `voicebridge.actions.ActionStore.cancel` (by receipt) /
 *   `voicebridge.chat_transport.cancel` (by session) for live work.
 * - session_create/session_resume/session_inspect onto the canonical session
 *   store (the same store the Sessions page reads).
 * - files/artifact_get onto the brokered file ops (`local.files_*` —
 *   path-confined, confirm + audit + e-stop).
 * - starter_kits onto `harness.starter_kits` (`family_bot_harness.py`):
 *   the static curated kit list (every named skill/plugin exists
 *   locally); kit Launch submits the kit starter prompt through the real
 *   `task_submit` row. plugins onto the real plugin catalog (read-only
 *   rows; remote install stays operator-gated).
 * - custom_list/create onto `harness.custom_list` / `harness.create`
 *   (`family_bot_harness.py`): a durable custom-harness sidecar over a real
 *   runtime adapter.
 *
 * The reference harness is deliberately NOT wired: Qubit neither renders nor
 * routes it (no row, no path, no fallback).
 */

import { fetchJSON, runMutationWithConfirm } from "@/lib/api";
import { refusalOrError } from "@/lib/policy-refusal";

// ── ROUTES manifest ──────────────────────────────────────────────────────

export type HarnessFamilyAction =
  | "harnesses"
  | "starter_kits"
  | "plugins"
  | "tasks"
  | "task_submit"
  | "task_cancel"
  | "session_create"
  | "session_resume"
  | "session_inspect"
  | "stream"
  | "files"
  | "artifact_get"
  | "custom_list"
  | "create";
export type RouteMethod = "GET" | "POST";
/**
 * `LIVE` — the bridge exists and the route answers on this build.
 * `NEEDS-BRIDGE` — no backend route; the caller must disable the control with a
 *   visible reason rather than render a dead one.
 *
 * This used to be a single member (`NEEDS-BRIDGE`) applied to EVERY row, which
 * was true when the bridge did not exist. It stayed that way after the bridge
 * landed, so the console disabled working controls and told the operator
 * "X has no Qubit backend" while the route returned 200. Verified live: 7 of
 * these 14 responded 200 (the rest are param-validation 400s, not absence).
 * Re-probe with `scripts/probe_harness_routes.mjs` before flipping a status.
 */
export type RouteStatus = "LIVE" | "NEEDS-BRIDGE";

export interface HarnessFamilyRoute {
  family: "harness";
  action: HarnessFamilyAction;
  method: RouteMethod;
  path: string;
  status: RouteStatus;
  /** Existing Qubit backend the bridge wires this to. */
  counterpart: string;
}

/** A route is reachable when its status says so. */
export function routeIsLive(action: HarnessFamilyAction): boolean {
  return ROUTES.find((r) => r.action === action)?.status === "LIVE";
}

/**
 * Every path this family client addresses, with the backend each is wired to.
 *
 * The rows marked `NEEDS-BRIDGE` are genuinely unbacked; every other row was
 * verified against the running bridge (`GET` -> 200, confirm-gated `POST` ->
 * 409 CONFIRM_REQUIRED, which is a working mutation, not an absence).
 */
export const ROUTES: ReadonlyArray<HarnessFamilyRoute> = [
  {
    family: "harness",
    action: "harnesses",
    method: "GET",
    path: "/api/qubit/harness/harnesses",
    status: "LIVE",
    counterpart:
      "WorkerGuard agent.session roster + planner tool backends + codex-runtime port",
  },
  {
    family: "harness",
    action: "starter_kits",
    method: "GET",
    path: "/api/qubit/harness/starter_kits",
    status: "LIVE",
    counterpart: "local curated starter-kit list (read-only rows)",
  },
  {
    family: "harness",
    action: "plugins",
    method: "GET",
    path: "/api/qubit/harness/plugins",
    status: "LIVE",
    counterpart: "real plugin catalog (read-only rows; remote install operator-gated)",
  },
  {
    family: "harness",
    action: "tasks",
    method: "GET",
    path: "/api/qubit/harness/tasks",
    status: "LIVE",
    counterpart: "voicebridge.task_ledger.list_tasks (read-only ledger)",
  },
  {
    family: "harness",
    action: "task_submit",
    method: "POST",
    path: "/api/qubit/harness/task_submit",
    status: "LIVE",
    counterpart:
      "agent.session dispatch (WorkerGuard) + task_ledger record (confirm-gated)",
  },
  {
    family: "harness",
    action: "task_cancel",
    method: "POST",
    path: "/api/qubit/harness/task_cancel",
    status: "NEEDS-BRIDGE",
    counterpart:
      "voicebridge.actions.ActionStore.cancel (by receipt) / voicebridge.chat_transport.cancel (by session)",
  },
  {
    family: "harness",
    action: "session_create",
    method: "POST",
    path: "/api/qubit/harness/session_create",
    status: "LIVE",
    counterpart: "canonical session store create (confirm-gated)",
  },
  {
    family: "harness",
    action: "session_resume",
    method: "POST",
    path: "/api/qubit/harness/session_resume",
    status: "NEEDS-BRIDGE",
    counterpart: "canonical session store resume (confirm-gated)",
  },
  {
    family: "harness",
    action: "session_inspect",
    method: "GET",
    path: "/api/qubit/harness/session_inspect",
    status: "NEEDS-BRIDGE",
    counterpart: "canonical session store transcript read",
  },
  {
    family: "harness",
    action: "stream",
    method: "GET",
    path: "/api/qubit/harness/stream",
    status: "NEEDS-BRIDGE",
    counterpart:
      "polling snapshot over the session transcript (no new WS/SSE client)",
  },
  {
    family: "harness",
    action: "files",
    method: "GET",
    path: "/api/qubit/harness/files",
    status: "LIVE",
    counterpart: "canonical session draft list (read-only)",
  },
  {
    family: "harness",
    action: "artifact_get",
    method: "GET",
    path: "/api/qubit/harness/artifact_get",
    status: "LIVE",
    counterpart: "canonical session draft read (session-scoped)",
  },
  {
    family: "harness",
    action: "custom_list",
    method: "GET",
    path: "/api/qubit/harness/custom_list",
    status: "LIVE",
    counterpart: "durable custom-harness sidecar (user-created harnesses)",
  },
  {
    family: "harness",
    action: "create",
    method: "POST",
    path: "/api/qubit/harness/create",
    status: "NEEDS-BRIDGE",
    counterpart:
      "harness.create (durable sidecar) over a real runtime adapter (confirm-gated)",
  },
];

export function routePath(action: HarnessFamilyAction): HarnessFamilyRoute | undefined {
  return ROUTES.find((r) => r.action === action);
}

/**
 * Bridge gate codes the page treats as "honestly disabled-with-reason"
 * (verified against the `qubit_compat.py` harness manifest: both rows answer
 * 403 with these codes, never 2xx and never a payload).
 */
export const HARNESS_STARTER_KITS_GATE = "HARNESS_STARTER_KITS_UNWIRED";
export const HARNESS_TASK_SUBMIT_GATE = "HARNESS_TASK_SUBMIT_UNWIRED";

/**
 * Pull a `HARNESS_*_UNWIRED` gate code out of a caught bridge error, or null
 * when the failure is anything else (network, 409 staging, typed 4xx).
 * Reads the raw body first (`ApiError.body` carries the compat envelope),
 * then falls back to the human message.
 */
export function bridgeGateOf(err: unknown): string | null {
  const texts: string[] = [];
  if (err && typeof err === "object") {
    const rec = err as Record<string, unknown>;
    if (typeof rec.body === "string") texts.push(rec.body);
    if (err instanceof Error && err.message) texts.push(err.message);
  } else if (typeof err === "string") {
    texts.push(err);
  }
  for (const text of texts) {
    const hit = /HARNESS_[A-Z0-9]+_UNWIRED/.exec(text);
    if (hit) return hit[0];
  }
  return null;
}

function getUrl(action: Extract<HarnessFamilyAction, "harnesses" | "starter_kits" | "plugins" | "tasks" | "custom_list" | "create">): string;
function getUrl(
  action: "session_inspect" | "stream" | "files" | "artifact_get",
  query: Record<string, string>,
): string;
function getUrl(action: HarnessFamilyAction, query?: Record<string, string>): string {
  const route = routePath(action);
  if (!route || !route.path) throw new Error(`unknown harness route ${action}`);
  if (!query) return route.path;
  const qs = new URLSearchParams(query).toString();
  return qs ? `${route.path}?${qs}` : route.path;
}

function post(
  action: "task_submit" | "task_cancel" | "session_create" | "session_resume",
  body: Record<string, unknown>,
): Promise<unknown> {
  const route = routePath(action);
  if (!route || !route.path) throw new Error(`unknown harness route ${action}`);
  return fetchJSON<unknown>(route.path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// ── shapes (defensive: the page normalizes both envelope shapes) ────────

export type QubitHarnessKind = "agent" | "starter-kit" | "plugin";

export interface QubitHarness {
  id: string;
  kind: QubitHarnessKind;
  backend?: string;
  state?: string;
  description?: string;
  prompt?: string;
}

export interface QubitHarnessFailure {
  code: string;
  detail: string;
  retryable: boolean;
}

export interface QubitHarnessTask {
  id: string;
  harness?: string;
  state?: string;
  title?: string;
  failure?: QubitHarnessFailure | null;
}

export interface QubitHarnessSession {
  id: string;
  harness?: string;
  state?: string;
  title?: string;
  transcript?: string;
  failure?: QubitHarnessFailure | null;
}

export interface QubitHarnessFile {
  path: string;
  sizeBytes?: number;
}

function asArray(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? (value as Array<Record<string, unknown>>) : [];
}

function str(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function num(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function bool(value: unknown): boolean {
  return value === true;
}

/** Normalize one harness row (UHP `harness` / Qubit roster shapes). */
export function normalizeHarness(row: Record<string, unknown>): QubitHarness {
  const rawKind = str(row.kind ?? row.type).toLowerCase();
  const kind: QubitHarnessKind =
    rawKind === "starter-kit" || rawKind === "starter_kit" || rawKind === "kit"
      ? "starter-kit"
      : rawKind === "plugin"
        ? "plugin"
        : "agent";
  return {
    id: str(row.id ?? row.harness_id ?? row.harnessId ?? row.name),
    kind,
    backend: str(row.backend ?? row.runtime ?? row.provider ?? row.route) || undefined,
    state: str(row.state ?? row.status) || undefined,
    description: str(row.description ?? row.summary ?? row.title) || undefined,
    prompt: str(row.prompt) || undefined,
  };
}

export function normalizeHarnesses(payload: unknown): QubitHarness[] {
  if (!payload || typeof payload !== "object") return [];
  const env = payload as Record<string, unknown>;
  const inner = (env.result ?? env) as Record<string, unknown>;
  return asArray(inner.harnesses ?? inner.items ?? inner.rows ?? inner.kits ?? inner.agents ?? inner.plugins)
    .map(normalizeHarness)
    .filter((h) => h.id !== "");
}

/** Normalize a structured failure (UHP `errors` shape: code + detail). */
export function normalizeFailure(value: unknown): QubitHarnessFailure | null {
  if (!value || typeof value !== "object") return null;
  const row = value as Record<string, unknown>;
  const code = str(row.code ?? row.error ?? row.error_code);
  if (!code) return null;
  return {
    code,
    detail: str(row.detail ?? row.message ?? row.terminal_summary) || code,
    retryable: bool(row.retryable ?? row.can_retry),
  };
}

export function normalizeHarnessTask(row: Record<string, unknown>): QubitHarnessTask {
  return {
    id: str(row.id ?? row.task_id ?? row.taskId),
    harness: str(row.harness ?? row.harness_id ?? row.harnessId) || undefined,
    state: str(row.state ?? row.status) || undefined,
    title: str(row.title ?? row.prompt ?? row.summary) || undefined,
    failure: normalizeFailure(row.failure ?? row.error),
  };
}

export function normalizeHarnessTasks(payload: unknown): QubitHarnessTask[] {
  if (!payload || typeof payload !== "object") return [];
  const env = payload as Record<string, unknown>;
  const inner = (env.result ?? env) as Record<string, unknown>;
  return asArray(inner.tasks ?? inner.history ?? inner.items)
    .map(normalizeHarnessTask)
    .filter((t) => t.id !== "");
}

export function normalizeHarnessSession(payload: unknown): QubitHarnessSession | null {
  if (!payload || typeof payload !== "object") return null;
  const env = payload as Record<string, unknown>;
  const inner = (env.result ?? env) as Record<string, unknown>;
  const row = (inner.session ?? inner) as Record<string, unknown>;
  if (!row || typeof row !== "object") return null;
  const id = str(row.id ?? row.session_id ?? row.sessionId ?? row.key);
  if (!id) return null;
  const transcript = row.transcript ?? row.messages_text ?? row.text;
  const messages = asArray(inner.messages).flatMap((message) =>
    typeof message.content === "string" && message.content
      ? [`${str(message.role) || "message"}: ${message.content}`]
      : [],
  );
  return {
    id,
    harness: str(row.harness ?? row.harness_id ?? row.harnessId) || undefined,
    state: str(row.state ?? row.status) || undefined,
    title: str(row.title ?? row.label) || undefined,
    transcript: typeof transcript === "string" ? transcript : messages.join("\n\n") || undefined,
    failure: normalizeFailure(row.failure ?? row.error),
  };
}

export function normalizeHarnessFiles(payload: unknown): QubitHarnessFile[] {
  if (!payload || typeof payload !== "object") return [];
  const env = payload as Record<string, unknown>;
  const inner = (env.result ?? env) as Record<string, unknown>;
  return asArray(inner.drafts ?? inner.files ?? inner.artifacts ?? inner.items)
    .map((row) => ({
      path: str(row.path ?? row.name ?? row.id),
      sizeBytes: num(row.bytes ?? row.size_bytes ?? row.sizeBytes ?? row.size),
    }))
    .filter((f) => f.path !== "");
}

// ── confirm plumbing ─────────────────────────────────────────────────────

export type ConfirmPrompt = (detail: string) => boolean | Promise<boolean>;

function mutate(
  action: "task_submit" | "task_cancel" | "session_create" | "session_resume",
  body: Record<string, unknown>,
  confirm?: ConfirmPrompt,
): Promise<unknown> {
  return runMutationWithConfirm(() => post(action, body), confirm, true);
}

// ── harness family ───────────────────────────────────────────────────────

/** Port of the console harness list (agent harnesses across Qubit backends). */
export async function listHarnesses(): Promise<unknown> {
  return fetchJSON<unknown>(getUrl("harnesses"));
}

/** Console Starter Kits section (local curated rows, read-only). */
export async function listStarterKits(): Promise<unknown> {
  return fetchJSON<unknown>(getUrl("starter_kits"));
}

/** Console Plugins section (real catalog rows, read-only). */
export async function listHarnessPlugins(): Promise<unknown> {
  return fetchJSON<unknown>(getUrl("plugins"));
}

/** Task history for the console task list. */
export async function listHarnessTasks(): Promise<unknown> {
  return fetchJSON<unknown>(getUrl("tasks"));
}

export interface HarnessTaskSubmit {
  prompt: string;
  harness: string;
  project?: string;
}

interface HarnessTaskResult {
  session: string;
  harness: string;
  turn: { ok: true; reply?: string };
}

export class HarnessTaskFailedError extends Error {
  readonly session: string;

  constructor(session: string, detail: string) {
    super(detail);
    this.name = "HarnessTaskFailedError";
    this.session = session;
  }
}

/** Submit an approved turn in a new session and verify its reported outcome. */
export async function submitHarnessTask(
  submit: HarnessTaskSubmit,
  confirm?: ConfirmPrompt,
): Promise<HarnessTaskResult | { receiptId: string }> {
  const result = await runMutationWithConfirm(
    () => post("task_submit", { ...submit }),
    confirm,
    true,
  ) as Partial<Omit<HarnessTaskResult, "turn">> & {
    turn?: { ok?: boolean; detail?: string; reply?: string };
    runtime?: string;
    state?: string;
    receipt_id?: string;
    detail?: string;
  };
  if (result?.runtime === "adapter:coding") {
    if (result.state === "OK" && result.receipt_id) return { receiptId: result.receipt_id };
    const detail = result.detail || "OpenCode did not complete the run.";
    throw new Error(result.receipt_id ? `${detail} Receipt ${result.receipt_id}.` : detail);
  }
  if (!result?.session) throw new Error("Delegation did not return a session. Check Sessions before submitting again.");
  if (result.turn?.ok !== true) {
    throw new HarnessTaskFailedError(
      result.session,
      result.turn?.detail || "The session was created, but the turn did not report success.",
    );
  }
  return { session: result.session, harness: result.harness || submit.harness, turn: { ...result.turn, ok: true } };
}

/** Cancel a live task by receipt/task id or session (confirm-gated). */
export async function cancelHarnessTask(
  target: { taskId?: string; receiptId?: string; session?: string },
  confirm?: ConfirmPrompt,
): Promise<unknown> {
  return mutate(
    "task_cancel",
    {
      taskId: target.taskId || undefined,
      receiptId: target.receiptId || undefined,
      session: target.session || undefined,
    },
    confirm,
  );
}

/** Create a session on the selected harness (confirm-gated). */
export async function createHarnessSession(
  init: { harness: string; title?: string },
  confirm?: ConfirmPrompt,
): Promise<unknown> {
  return mutate(
    "session_create",
    { harness: init.harness, title: init.title || undefined },
    confirm,
  );
}

/** Resume an existing session (confirm-gated). */
export async function resumeHarnessSession(
  session: string,
  confirm?: ConfirmPrompt,
): Promise<unknown> {
  return mutate("session_resume", { session }, confirm);
}

/** Inspect a session transcript (read-only). */
export async function inspectHarnessSession(session: string): Promise<unknown> {
  return fetchJSON<unknown>(getUrl("session_inspect", { session }));
}

/**
 * Streaming snapshot for a session (polling read over the transcript —
 * deliberately not a new WS/SSE client).
 */
export async function streamHarnessSession(
  session: string,
  cursor?: string,
): Promise<unknown> {
  const query: Record<string, string> = { session };
  if (cursor) query.cursor = cursor;
  return fetchJSON<unknown>(getUrl("stream", query), { signal: AbortSignal.timeout(10000) });
}

/** Files/artifacts for a session or task (read-only, path-confined). */
export async function listHarnessFiles(scope: { session?: string; task?: string }): Promise<unknown> {
  const query: Record<string, string> = {};
  if (scope.session) query.session = scope.session;
  if (scope.task) query.task = scope.task;
  return fetchJSON<unknown>(getUrl("files", query));
}

/** Read one artifact (read-only, path-confined). */
export async function getHarnessArtifact(session: string, path: string): Promise<string> {
  const payload = await fetchJSON<{ state?: string; detail?: string; draft?: { content?: string } }>(
    getUrl("artifact_get", { session, path }),
  );
  if (payload.state !== "OK" || typeof payload.draft?.content !== "string") {
    throw new Error(payload.detail || "Could not read the selected draft.");
  }
  return payload.draft.content;
}

/** User-created harnesses from the durable custom-harness sidecar. */
export async function listCustomHarnesses(): Promise<unknown> {
  return fetchJSON<unknown>(getUrl("custom_list"));
}

export interface HarnessCreate {
  name: string;
  /** Base runtime adapter id (from the runtime roster); optional. */
  base?: string;
  /** Default prompt/instructions for the harness; optional. */
  prompt?: string;
}

/**
 * Create a named harness over a real runtime adapter (confirm-gated). The
 * created record persists in the durable custom-harness sidecar and appears
 * beside the runtime agent roster on the next list.
 */
export async function createHarness(
  init: HarnessCreate,
  confirm?: ConfirmPrompt,
): Promise<unknown> {
  return runMutationWithConfirm(
    () =>
      fetchJSON<unknown>(getUrl("create"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: init.name,
          base: init.base || undefined,
          prompt: init.prompt || undefined,
        }),
      }),
    confirm,
    true,
  );
}

export { refusalOrError };
