import { buildQubitWebSocketUrl } from "@qubit/shared";

// Qubit serves the dashboard at the root of its host. The Python backend
// injects ``window.__QUBIT_BASE_PATH__ = ""`` into index.html (the reader
// stays so a deployment behind ``X-Forwarded-Prefix`` can still address its
// own ``/api/...`` and ``/dashboard-plugins/...`` URLs without a rebuild).
// Empty string means "served at root".
function readBasePath(): string {
  if (typeof window === "undefined") return "";
  const raw = window.__QUBIT_BASE_PATH__ ?? "";
  if (!raw) return "";
  // Normalise: ensure leading slash, strip trailing slash.
  const withLead = raw.startsWith("/") ? raw : `/${raw}`;
  return withLead.replace(/\/+$/, "");
}

export const QUBIT_BASE_PATH = readBasePath();
const BASE = QUBIT_BASE_PATH;

// Qubit-owned API namespace. The vendored SPA addresses its backend through
// ``/api/<x>``; Qubit mounts that same dispatcher under ``/agent/api/<x>``.
// The server injects ``window.__QUBIT_API_PREFIX__ = "/agent"`` into
// index.html. Rewriting here — the single seam every ``fetchJSON`` /
// ``authedFetch`` / ``buildWsUrl`` call (and the plugin SDK routed through
// them) passes through — keeps each literal ``/api/...`` call site unchanged
// while the wire path is Qubit-owned.
function readApiPrefix(): string {
  if (typeof window === "undefined") return "/agent";
  const raw = window.__QUBIT_API_PREFIX__;
  if (raw === undefined || raw === null) return "/agent";
  if (!raw) return "";
  const withLead = raw.startsWith("/") ? raw : `/${raw}`;
  return withLead.replace(/\/+$/, "");
}

export const QUBIT_API_PREFIX = readApiPrefix();

/** Prefix a vendored ``/api/<x>`` endpoint with the Qubit-owned API namespace
 *  (``/agent/api/<x>``). Non-``/api`` paths (auth redirects, plugin asset
 *  URLs) are returned unchanged. */
export function withApiPrefix(url: string): string {
  if (!QUBIT_API_PREFIX) return url;
  if (url === "/api" || url.startsWith("/api/")) {
    return `${QUBIT_API_PREFIX}${url}`;
  }
  return url;
}

import type { DashboardTheme } from "@/themes/types";
import {
  attemptDashboardTokenReloadOnce,
  clearDashboardTokenReloadAttempt,
} from "@/lib/dashboard-auth-reload";

// Ephemeral session token for protected endpoints.
// Injected into index.html by the server — never fetched via API.
declare global {
  interface Window {
    __QUBIT_SESSION_TOKEN__?: string;
    __QUBIT_BASE_PATH__?: string;
    /** Qubit-owned API namespace injected by the server (``"/agent"``).
     *  Rewrites the vendored ``/api/<x>`` paths via :func:`withApiPrefix`. */
    __QUBIT_API_PREFIX__?: string;
    /** Server-injected flag: ``true`` when the dashboard's OAuth gate is
     * engaged (public bind, no ``--insecure``). Toggles the SPA's
     * WS-upgrade path from legacy ``?token=`` to single-use ``?ticket=``
     * fetched via :func:`getWsTicket`. */
    __QUBIT_AUTH_REQUIRED__?: boolean;
    /** Server-injected active dashboard theme name + (for the overlay theme)
     *  its full definition, so the FIRST paint uses the saved theme instead of
     *  flipping to it after an async fetch. */
    __QUBIT_THEME__?: string;
    __QUBIT_THEME_DEF__?: unknown;
  }
}
const SESSION_HEADER = "X-Qubit-Session-Token";

function setSessionHeader(headers: Headers, token: string): void {
  if (!headers.has(SESSION_HEADER)) {
    headers.set(SESSION_HEADER, token);
  }
}

// ── Global management-profile scope ──────────────────────────────────
// The dashboard is a machine-level management surface: one header switcher
// (ProfileProvider in App.tsx) decides which profile the management pages
// read/write, and fetchJSON transparently appends ?profile=<name> to the
// profile-scoped endpoint families below. "" = the dashboard process's own
// profile (legacy behavior). Calls that already carry an explicit profile
// (e.g. ProfileBuilder writes) are left untouched — explicit beats global.
let _managementProfile = "";

export function setManagementProfile(name: string): void {
  _managementProfile = (name || "").trim();
}

export function getManagementProfile(): string {
  return _managementProfile;
}

// Endpoint families that honor ?profile= on the backend (web_server.py
// _profile_scope or explicit per-profile DB opens). Anything else — ops,
// cron (which has its own per-job profile params), profiles themselves — is
// machine-global or self-scoped and must NOT be rewritten.
const PROFILE_SCOPED_PREFIXES = [
  "/api/status",
  "/api/gateway",
  "/api/analytics",
  "/api/logs",
  "/api/skills",
  "/api/tools/toolsets",
  "/api/config",
  "/api/env",
  "/api/mcp",
  "/api/messaging/platforms",
  "/api/messaging/catalog",
  "/api/messaging/telegram/onboarding",
  "/api/messaging/whatsapp/onboarding",
  // OAuth/account state is profile-owned too: status, login sessions, polling,
  // cancellation, and disconnect must all follow the selected management
  // profile rather than silently targeting the dashboard process's profile.
  "/api/providers/oauth",
  "/api/model/info",
  "/api/model/set",
  "/api/model/auxiliary",
  "/api/model/moa",
  "/api/model/options",
  // A named profile keeps its own pairing whitelist, and its gateway only
  // consults that one — approving into the global store would grant access
  // the running gateway never sees.
  "/api/pairing",
  "/api/qubit/devices/",
  "/api/qubit/agents",
  "/api/qubit/agent-workspace/",
  "/api/plugins/qubit-achievements/",
  "/api/plugins/kanban/",
];

function withManagementProfile(url: string): string {
  if (!_managementProfile) return url;
  if (url.includes("profile=")) return url; // explicit param wins
  const path = url.split("?")[0];
  if (!PROFILE_SCOPED_PREFIXES.some((p) => path.startsWith(p))) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}profile=${encodeURIComponent(_managementProfile)}`;
}

// ── Staged-confirmation contract ─────────────────────────────────────
// Qubit's compat backend never fakes a 2xx for a gated mutation: it answers
// 409 with a typed `{state:"NEEDS_CONFIRMATION", code:"CONFIRM_REQUIRED",
// detail, confirmation_id}` envelope. A non-empty `confirmation_id` settles on
// the shared approval journal via `POST /api/ops/confirm`; the direct compat
// writes (skills/cron/toolset/config) settle by re-issuing the same request
// with `confirm: true`. Both paths live here so every caller shares one
// round-trip.
export interface ConfirmEnvelope {
  state?: string;
  code?: string;
  detail?: string;
  speech?: string;
  confirmation_id?: string;
  qubit_counterpart?: string;
}

function parseMutationEnvelope(input: string): ConfirmEnvelope | null {
  const at = input.indexOf("{");
  if (at < 0) return null;
  let body: unknown;
  try {
    body = JSON.parse(input.slice(at));
  } catch {
    return null;
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  return body as ConfirmEnvelope;
}

/** Parse a typed staged-confirmation envelope out of a response body (or the
 *  `"<status>: <body>"` string `fetchJSON` would have thrown). Null when the
 *  payload is not a confirm-gate. */
export function parseConfirmEnvelope(input: string): ConfirmEnvelope | null {
  const env = parseMutationEnvelope(input);
  if (!env) return null;
  const code = String(env.code || env.state || "");
  // Qubit's confirm-gates answer with several typed spellings: the compat
  // mutations use `CONFIRM_REQUIRED`/`CONFIRMATION_REQUIRED` +
  // `state:"NEEDS_CONFIRMATION"`; the gateway supervisor uses the namespaced
  // `GATEWAY_CONFIRM_REQUIRED` (and `_CONFIRM_DENIAL_CODES` variants) with
  // `state:"CONFIRM_REQUIRED"`. All are the same stage — settle by re-issuing
  // with `confirm: true`. Recognize the family rather than one literal.
  if (
    code === "CONFIRM_REQUIRED" ||
    code === "CONFIRMATION_REQUIRED" ||
    code.endsWith("CONFIRM_REQUIRED") ||
    env.state === "NEEDS_CONFIRMATION" ||
    env.state === "CONFIRM_REQUIRED"
  ) {
    return env;
  }
  return null;
}

/** Raised when the backend stages a mutation for confirmation instead of
 *  executing it. Call {@link ConfirmRequiredError.settle} to settle the stage
 *  (after a human confirms). */
export class ConfirmRequiredError extends Error {
  readonly detail: string;
  readonly confirmationId: string;
  private readonly settleFn: () => Promise<unknown>;

  constructor(
    detail: string,
    confirmationId: string,
    settle: () => Promise<unknown>,
  ) {
    super(`CONFIRM_REQUIRED: ${detail}`);
    this.name = "ConfirmRequiredError";
    this.detail = detail;
    this.confirmationId = confirmationId;
    this.settleFn = settle;
  }

  get hasConfirmationId(): boolean {
    return this.confirmationId.length > 0;
  }

  settle<T = unknown>(): Promise<T> {
    return this.settleFn() as Promise<T>;
  }
}

/** Re-issue the original mutation with the settle flag.
 *
 *  Qubit's compat mutations settle by re-issuing the SAME request carrying
 *  either the staged ``confirmation_id`` (consumed exactly once by
 *  ``_compat_confirm`` / the verified-skills mutation contract) or an explicit
 *  ``confirm: true``. ``POST /api/ops/confirm`` is NOT the settle path for
 *  these stages — the approval journal is consumed per-action. The flag rides
 *  on both the JSON body and the query string, because the compat layer only
 *  parses bodies for POST/PUT/PATCH (so a DELETE needs the query form). */
function reissueToSettle(
  url: string,
  init: RequestInit | undefined,
  confirmationId: string,
): { url: string; init: RequestInit } {
  let body = init?.body;
  const patch: Record<string, unknown> = confirmationId
    ? { confirmation_id: confirmationId }
    : { confirm: true };
  if (typeof body === "string" && body.trim()) {
    try {
      const parsed: unknown = JSON.parse(body);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        Object.assign(parsed as Record<string, unknown>, patch);
        body = JSON.stringify(parsed);
      }
    } catch {
      /* non-JSON body — leave it untouched */
    }
  }
  const query = confirmationId
    ? `confirmation_id=${encodeURIComponent(confirmationId)}`
    : "confirm=true";
  const sep = url.includes("?") ? "&" : "?";
  // A bodyless DELETE (or an unparseable body) still settles via the query.
  return { url: `${url}${sep}${query}`, init: { ...init, body } };
}

/** Result states that mean the settled operation did NOT succeed, even though
 *  the transport returned HTTP 200. The ops-confirm envelope fabricates
 *  `ok:true/state:executed` while carrying the real outcome under
 *  `receipt.result.state` (e.g. `MISSING`/`FAILED`/`REFUSED`). Treating that
 *  as success is the dishonest "confirm says done but nothing changed" path
 *  (AI8 D-5/D-9), so the settle helpers reject it with the real code+detail. */
const FAILED_RESULT_STATES = new Set([
  "FAILED",
  "REFUSED",
  "MISSING",
  "ERROR",
  "UNAVAILABLE",
  "DENIED",
  "CANCELLED",
]);

function rejectFabricatedSuccess(result: unknown): void {
  if (!result || typeof result !== "object") return;
  const env = result as Record<string, unknown>;
  const receipt =
    env.receipt && typeof env.receipt === "object"
      ? (env.receipt as Record<string, unknown>)
      : null;
  const inner =
    receipt?.result && typeof receipt.result === "object"
      ? (receipt.result as Record<string, unknown>)
      : null;
  const innerState =
    typeof inner?.state === "string" ? inner.state.toUpperCase() : "";
  if (innerState && FAILED_RESULT_STATES.has(innerState)) {
    const code = typeof inner?.code === "string" ? inner.code : innerState;
    const detail =
      typeof inner?.detail === "string"
        ? inner.detail
        : typeof env.detail === "string"
          ? env.detail
          : "operation failed";
    throw new Error(`${code}: ${detail}`);
  }
  // A 2xx body that still says `ok:false` is a failure, not a success.
  if (env.ok === false) {
    const code = typeof env.code === "string" ? env.code : "FAILED";
    const detail =
      typeof env.detail === "string" ? env.detail : "operation failed";
    throw new Error(`${code}: ${detail}`);
  }
}

async function settleStagedConfirm<T>(
  url: string,
  init: RequestInit | undefined,
  options: FetchJSONOptions | undefined,
  confirmationId: string,
): Promise<T> {
  // Three stage flavors exist behind the compat layer, keyed by how the stage
  // was minted:
  //   * action stages (``_compat_confirm``: cron/toolset/config/hooks, and
  //     ``verified_skills.mutations``: skill_create/update/hub) consume the
  //     SAME request re-issued with ``confirmation_id``.
  //   * ops-journal stages (``h_skills_toggle`` -> ``OPS.run_op``) consume
  //     ``POST /api/ops/confirm {confirmation_id}``.
  // Re-issue first: it settles the action stages directly, and an ops stage
  // simply re-stages (harmless, TTL-bounded) — after which the ORIGINAL id
  // still settles on the ops journal. The reverse order is unsafe:
  // ``POST /api/ops/confirm`` can consume a verified-skills stage and break
  // its own re-issue path.
  const retry = reissueToSettle(url, init, confirmationId);
  try {
    const result = await fetchJSON<T>(retry.url, retry.init, options);
    rejectFabricatedSuccess(result);
    return result;
  } catch (e) {
    if (!(e instanceof ConfirmRequiredError) || !confirmationId) throw e;
    // The re-issue re-staged: this was an ops-journal entry. Settle the
    // original stage on the shared journal instead.
    const result = await fetchJSON<T>("/api/ops/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirmation_id: confirmationId }),
    });
    rejectFabricatedSuccess(result);
    return result;
  }
}

function defaultConfirmPrompt(detail: string): boolean {
  if (typeof window === "undefined" || typeof window.confirm !== "function") {
    return false;
  }
  try {
    return window.confirm(detail);
  } catch {
    // jsdom/SSR: confirm() is present but unimplemented.
    return false;
  }
}

/** Lowercase a human name into a ``SkillManifest.skill_id`` that matches the
 *  backend's ``^[a-z][a-z0-9_.-]{2,63}$``. */
function skillIdFromName(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9_.-]+/g, "-")
    .replace(/^[-_.]+|[-_.]+$/g, "")
    .slice(0, 63);
  const prefixed = /^[a-z]/.test(slug) ? slug : `s-${slug}`;
  return prefixed.length >= 3 ? prefixed : `${prefixed}-skill`;
}

/** First non-empty line of the SKILL.md body with YAML frontmatter stripped —
 *  a truthful, non-fabricated description fallback. */
function skillDescriptionFromContent(content: string): string {
  const body = content.replace(/^---\n[\s\S]*?\n---\n?/, "");
  const line = body
    .split("\n")
    .map((l) => l.replace(/^#+\s*/, "").trim())
    .find((l) => l.length > 0);
  return (line ?? "").slice(0, 200);
}

/** sha256 hex of a UTF-8 string. Requires a secure context (the dashboard's
 *  loopback origin qualifies); refuses rather than fabricating a digest when
 *  WebCrypto is unavailable. */
async function sha256Hex(text: string): Promise<string> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) {
    throw new Error(
      "CRYPTO_UNAVAILABLE: sha256 is required to author a skill manifest; " +
        "open the dashboard from a secure context (loopback or https).",
    );
  }
  const digest = await subtle.digest(
    "SHA-256",
    new TextEncoder().encode(text),
  );
  return [...new Uint8Array(digest)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

/** Build the validated ``SkillManifest`` shape ``skill_create`` reads for a
 *  locally authored skill. All provenance fields are explicit and honest
 *  (source ``dashboard:local``), never guessed from upstream data. */
async function buildLocalSkillManifest(skill: {
  name: string;
  content: string;
  category?: string;
}): Promise<Record<string, unknown>> {
  const skillId = skillIdFromName(skill.name);
  return {
    skill_id: skillId,
    version: "1.0.0",
    name: skill.name.trim() || skillId,
    description:
      skillDescriptionFromContent(skill.content) || "Locally authored skill",
    source: "dashboard:local",
    revision: "1",
    license: "proprietary",
    content_hash: await sha256Hex(skill.content),
    capabilities: ["skill.local"],
    scopes: ["local"],
    tier: "reversible",
    sensitivity: "internal",
    approval_policy: "confirm",
    timeout_s: 30,
    resource_limits: {},
    audit_events: ["skill.install"],
    compatibility: "",
    rollback: "remove the skill",
    // The local editor handler writes these instructions into SKILL.md.
    instructions: skill.content,
    category: skill.category?.trim() || "qubit",
  };
}

/** Run a mutation, transparently completing the staged-confirmation
 *  round-trip. The supplied prompt (default `window.confirm`) is shown when
 *  the backend stages; declining rethrows the typed
 *  {@link ConfirmRequiredError} so the caller can surface it. */
export async function runMutationWithConfirm<T>(
  call: () => Promise<T>,
  confirmPrompt?: (detail: string) => boolean | Promise<boolean>,
  cancelOnDecline = false,
): Promise<T> {
  try {
    return await call();
  } catch (e) {
    if (!(e instanceof ConfirmRequiredError)) throw e;
    const ask = confirmPrompt ?? defaultConfirmPrompt;
    if (!(await ask(e.detail))) {
      if (cancelOnDecline && e.hasConfirmationId) {
        await cancelConfirmation(e.confirmationId);
      }
      throw e;
    }
    return e.settle<T>();
  }
}

/** Cancel the exact staged approval in the shared broker. */
export async function cancelConfirmation(confirmationId: string): Promise<void> {
  const result = await fetchJSON("/api/ops/cancel", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirmation_id: confirmationId }),
  });
  rejectFabricatedSuccess(result);
}

/** Settle a staged confirmation by id on the shared approval journal
 *  (`POST /api/ops/confirm`). This is the pending-approvals surface's settle
 *  call: unlike {@link runMutationWithConfirm} it does not re-issue an original
 *  request, so it is only correct for entries that endpoint itself consumes.
 *  A compat-staged mutation settles by re-issuing its own request with the id
 *  (handled transparently by {@link ConfirmRequiredError.settle}). */
export async function settleConfirmation<T = unknown>(
  confirmationId: string,
): Promise<T> {
  const result = await fetchJSON<T>("/api/ops/confirm", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirmation_id: confirmationId }),
  });
  rejectFabricatedSuccess(result);
  return result;
}

export async function fetchJSON<T>(
  url: string,
  init?: RequestInit,
  options?: FetchJSONOptions,
): Promise<T> {
  url = withManagementProfile(url);
  // Inject the session token into all /api/ requests.
  const headers = new Headers(init?.headers);
  const token = window.__QUBIT_SESSION_TOKEN__;
  if (token) {
    setSessionHeader(headers, token);
  }
  const res = await fetch(`${BASE}${withApiPrefix(url)}`, {
    ...init,
    headers,
    // ``credentials: 'include'`` so the cookie-auth path (gated mode) works
    // for any fetch routed through here. Loopback mode is unaffected — the
    // server doesn't read cookies and the legacy session-token header is
    // already attached above.
    credentials: init?.credentials ?? "include",
  });
  if (res.status === 401) {
    // Phase 6: the gated middleware emits a structured envelope so the
    // SPA can full-page-navigate to /login on session expiry. Parse it,
    // and only redirect on the known error codes — domain-level 401s
    // (e.g. "you don't have permission to read this monitor") bubble
    // up as regular errors so callers can handle them.
    let body: { error?: string; login_url?: string } = {};
    try {
      body = await res.clone().json();
    } catch {
      /* non-JSON 401 — let it fall through */
    }
    if (
      (body.error === "unauthenticated" || body.error === "session_expired") &&
      body.login_url
    ) {
      // Preserve where the user was so /auth/callback can land them back
      // after re-auth. The gate's login_url already carries a ``next=``
      // built from the request path, but the SPA may be deep inside a
      // SPA route the gate never saw — e.g. a hash route or a client-side
      // /sessions/<id> deep link. Save the current location as a
      // fallback the post-login handler can read.
      try {
        sessionStorage.setItem(
          "qubit.lastLocation",
          window.location.pathname + window.location.search,
        );
      } catch {
        /* SSR / privacy mode — ignore */
      }
      window.location.assign(body.login_url);
      // Never resolve — the page is about to unload.
      return new Promise<T>(() => {});
    }
    // Loopback mode: ``_SESSION_TOKEN`` rotates on every server restart
    // (``qubit update``, ``qubit gateway restart``, etc.). A tab kept
    // open across the restart holds the OLD token in
    // ``window.__QUBIT_SESSION_TOKEN__`` from the previous HTML render,
    // so every fetch returns 401. The HTML is served ``Cache-Control:
    // no-store`` so a reload picks up the freshly-injected token. Trigger
    // that reload once on the first stale-token 401 — gated mode is
    // handled above, so reaching here in gated mode means a real
    // middleware failure that should not reload-loop.
    if (!window.__QUBIT_AUTH_REQUIRED__ && !options?.allowUnauthorized) {
      if (attemptDashboardTokenReloadOnce()) {
        return new Promise<T>(() => {});
      }
    }
  }
  if (res.ok) {
    // Clear the stale-token reload guard: a successful 2xx proves the
    // current ``window.__QUBIT_SESSION_TOKEN__`` is valid, so the next
    // 401 — if any — should be allowed to trigger its own reload cycle.
    clearDashboardTokenReloadAttempt();
  }
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    // A typed confirm-gate is a normal stage, not a failure: surface it as a
    // ConfirmRequiredError carrying the settle path so callers can complete it.
    if (res.status === 409) {
      const conflict = parseMutationEnvelope(text);
      if ((conflict?.code === "SKILL_EDIT_CONFLICT" || conflict?.code === "ENV_EDIT_CONFLICT")
        && typeof conflict.detail === "string") {
        throw new Error(conflict.detail);
      }
      const envelope = parseConfirmEnvelope(text);
      if (envelope) {
        const confirmationId = String(envelope.confirmation_id || "");
        const detail = String(
          envelope.detail ||
            envelope.speech ||
            "This action needs confirmation.",
        );
        throw new ConfirmRequiredError(detail, confirmationId, () =>
          settleStagedConfirm(url, init, options, confirmationId),
        );
      }
    }
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json();
}

/** Encode a plugin registry key for URL paths (preserves `/` segment separators). */
function pluginPath(name: string): string {
  return name.split("/").map(encodeURIComponent).join("/");
}

/**
 * Fetch a single-use ticket for a WebSocket upgrade in gated mode.
 *
 * The dashboard's gated-mode WS auth (``qubit_cli.web_server._ws_auth_ok``)
 * rejects the legacy ``?token=<_SESSION_TOKEN>`` path and only accepts
 * ``?ticket=<minted>`` consumed against the in-memory ticket store. Browsers
 * can't set ``Authorization`` on a WS upgrade, so this round-trip via the
 * authenticated REST endpoint is the bridge from cookie auth to WS auth.
 *
 * Tickets are single-use and TTL=30s — every WS connect attempt must
 * fetch a fresh ticket.
 */
export async function getWsTicket(
  scope = "pty",
  session = "",
): Promise<{ ticket: string; ttl_seconds: number }> {
  const res = await fetch(`${BASE}${withApiPrefix("/api/auth/ws-ticket")}`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(session ? { scope, session } : { scope }),
  });
  if (!res.ok) {
    throw new Error(`/api/auth/ws-ticket: HTTP ${res.status}`);
  }
  return res.json();
}

/**
 * Resolve the auth query-param pair (``[name, value]``) for a WebSocket
 * connect. In gated mode mints a fresh single-use ticket; in loopback
 * mode returns the injected session token.
 */
export async function buildWsAuthParam(
  session = "",
): Promise<[string, string]> {
  if (window.__QUBIT_AUTH_REQUIRED__) {
    const { ticket } = await getWsTicket("pty", session);
    return ["ticket", ticket];
  }
  const token = window.__QUBIT_SESSION_TOKEN__ ?? "";
  return ["token", token];
}

/**
 * Authenticated ``fetch`` for dashboard ``/api/...`` requests that aren't
 * plain JSON — file uploads (``FormData``), binary downloads (blobs), etc.
 * Mirrors ``fetchJSON``'s auth handling but returns the raw ``Response`` so
 * the caller can read ``.blob()`` / ``.formData()`` / stream it.
 *
 * Auth, in both modes, exactly as ``fetchJSON`` does it:
 *  - loopback / ``--insecure``: attach the ``X-Qubit-Session-Token`` header.
 *  - gated OAuth: no token header (it's absent by design); the
 *    the session cookie rides along via ``credentials: 'include'``.
 *
 * Unlike ``fetchJSON`` this does NOT parse the body, does NOT throw on
 * non-2xx (the caller decides — a 404 on a download is meaningful), and
 * does NOT run the global 401 → /login redirect (binary endpoints aren't
 * navigation targets). Callers that want the redirect behaviour should use
 * ``fetchJSON``.
 */
export async function authedFetch(
  url: string,
  init?: RequestInit,
): Promise<Response> {
  const headers = new Headers(init?.headers);
  const token = window.__QUBIT_SESSION_TOKEN__;
  if (token) {
    setSessionHeader(headers, token);
  }
  return fetch(`${BASE}${withApiPrefix(url)}`, {
    ...init,
    headers,
    credentials: init?.credentials ?? "include",
  });
}

/**
 * Build an absolute ``ws(s)://`` URL for a dashboard WebSocket endpoint,
 * with the correct auth query param appended for the active mode (fresh
 * single-use ``ticket`` in gated mode, ``token`` in loopback). Plugins and
 * the SPA should use this instead of hand-assembling a WS URL + reading
 * ``window.__QUBIT_SESSION_TOKEN__`` directly, so the gated-mode ticket
 * path can never be forgotten.
 *
 * ``path`` is the dashboard-relative path (e.g.
 * ``"/api/plugins/kanban/events"``); the base-path prefix and host are
 * applied here. Extra query params can be supplied via ``params`` and are
 * merged before the auth param.
 */
export async function buildWsUrl(
  path: string,
  params?: Record<string, string>,
): Promise<string> {
  return buildQubitWebSocketUrl({
    authParam: await buildWsAuthParam(),
    basePath: BASE,
    params,
    path: withApiPrefix(path),
  });
}

/** Build a ``?profile=<name>`` query suffix, or "" when unset.
 *
 * Used by the skills/toolsets endpoints so the dashboard can manage a
 * profile other than the one the server process runs under. */
function profileQuery(profile?: string): string {
  return profile ? `?profile=${encodeURIComponent(profile)}` : "";
}

function appendProfileParam(url: string, profile?: string): string {
  if (!profile || url.includes("profile=")) return url;
  return `${url}${url.includes("?") ? "&" : "?"}profile=${encodeURIComponent(profile)}`;
}

function appendQueryParam(url: string, key: string, value?: string): string {
  if (!value) return url;
  return `${url}${url.includes("?") ? "&" : "?"}${key}=${encodeURIComponent(value)}`;
}

export interface SessionQueryOptions {
  profile?: string;
  order?: "created" | "recent";
  archived?: "only";
  source?: string | null;
  sources?: string[];
  excludeSources?: string[];
}

function normalizeSessionQueryOptions(
  profileOrOptions?: string | SessionQueryOptions,
  order: "created" | "recent" = "created",
): SessionQueryOptions {
  if (typeof profileOrOptions === "string") {
    return { profile: profileOrOptions, order };
  }
  return {
    profile: getManagementProfile(),
    order,
    ...(profileOrOptions ?? {}),
  };
}

function appendSessionFilters(url: string, options: SessionQueryOptions): string {
  let next = url;
  next = appendQueryParam(next, "source", options.source ?? undefined);
  if (options.sources && options.sources.length > 0) {
    next = appendQueryParam(next, "sources", options.sources.join(","));
  }
  if (options.excludeSources && options.excludeSources.length > 0) {
    next = appendQueryParam(next, "exclude_sources", options.excludeSources.join(","));
  }
  next = appendQueryParam(next, "archived", options.archived);
  return appendProfileParam(next, options.profile);
}

export interface WsTicketGrant {
  ticket: string;
  expires_in: number;
  scope: string;
  profile_id?: string;
  provider?: string;
  model?: string;
  context_tokens?: number;
  min_context_tokens?: number;
  /** Cross-check provenance for the declared context window (non-secret). */
  context_verification?: "when_available" | "required" | "declared";
  context_window_source?: string;
  context_verified?: boolean;
  real_context_tokens?: number;
}

/** One model profile as the `/chat` picker sees it (non-secret). */
export interface TerminalProfileInfo {
  id: string;
  kind: string;
  provider: string;
  model: string;
  locality: string;
  enabled: boolean;
  default: boolean;
  context_tokens: number;
  min_context_tokens: number;
  meets_floor: boolean;
  code: string;
  has_credential: boolean;
}

/** Typed `/chat` terminal refusal (e.g. context floor / unverified window). */
export class WsTicketError extends Error {
  readonly code: string;
  readonly detail: string;
  constructor(code: string, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "WsTicketError";
    this.code = code;
    this.detail = detail;
  }
}

/** True for a failure that means "the backend is unreachable", not "the request
 *  was refused". A restart (`voicebridge run` bouncing) surfaces here as a
 *  `TypeError: Failed to fetch` / NetworkError, and those are the only errors
 *  worth retrying — a typed refusal would fail identically on every attempt. */
export function isTransientNetworkError(err: unknown): boolean {
  if (typeof navigator !== "undefined" && navigator.onLine === false) return true;
  const name = err instanceof Error ? err.name : "";
  const message = err instanceof Error ? err.message : String(err ?? "");
  if (name === "AbortError") return false;
  return (
    name === "TypeError" ||
    /networkerror|failed to fetch|load failed|network request failed|connection (refused|reset)|econnrefused|socket hang up/i.test(
      message,
    )
  );
}

/** Bounded exponential backoff for the "backend is restarting" window.
 *  Attempts ~5 times over ~7s total, so a normal service bounce is ridden out
 *  without the user refreshing, while a backend that is genuinely down stops
 *  being hammered. `shouldStop` lets a component cancel a cycle on unmount. */
export async function withBackoff<T>(
  fn: () => Promise<T>,
  opts: { attempts?: number; baseMs?: number; maxMs?: number; shouldStop?: () => boolean } = {},
): Promise<T> {
  const attempts = Math.max(1, opts.attempts ?? 5);
  const baseMs = Math.max(1, opts.baseMs ?? 400);
  const maxMs = Math.max(baseMs, opts.maxMs ?? 4000);
  let lastErr: unknown;
  for (let i = 0; i < attempts; i += 1) {
    if (opts.shouldStop?.()) throw lastErr ?? new Error("aborted");
    try {
      return await fn();
    } catch (err) {
      lastErr = err;
      if (!isTransientNetworkError(err) || i === attempts - 1) throw err;
      const delay = Math.min(maxMs, baseMs * 2 ** i);
      await new Promise((resolve) => setTimeout(resolve, delay));
    }
  }
  throw lastErr ?? new Error("withBackoff failed");
}

/** Typed model-assignment failure. Qubit routes the "main model" through the
 *  real model-profile registry (`GET /api/terminal/profiles` +
 *  `PUT /api/terminal/profile`); a provider/model pair with no registered
 *  profile is a typed refusal, never a fabricated success. Auxiliary task
 *  pins persist into the runtime config's `auxiliary` section. */
export class ModelAssignmentError extends Error {
  readonly code: string;
  readonly detail: string;
  constructor(code: string, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "ModelAssignmentError";
    this.code = code;
    this.detail = detail;
  }
}

/** Match a provider/model pair against the real model-profile registry. The
 *  provider is optional (a model-only match is accepted); an empty model never
 *  matches. Kept pure so the resolution is unit-testable. */
export function resolveModelProfile(
  profiles: TerminalProfileInfo[],
  provider: string,
  model: string,
): TerminalProfileInfo | undefined {
  const wantedModel = (model || "").trim();
  if (!wantedModel) return undefined;
  const wantedProvider = (provider || "").trim().toLowerCase();
  return profiles.find(
    (profile) =>
      profile.model === wantedModel &&
      (wantedProvider === "" ||
        profile.provider.trim().toLowerCase() === wantedProvider),
  );
}

export const api = {
  buildWsUrl,
  /**
   * Mint a short-lived, single-use, scoped PTY ticket for the `/chat`
   * terminal WebSocket. The long-lived session token is never placed on the
   * WebSocket URL; the browser presents this ticket once. The response also
   * carries the non-secret active Qubit model profile so a model switch is
   * visible in the terminal chrome.
   */
  wsTicket: async (
    profileId?: string,
    scope?: "pty" | "rpc" | "stt",
    resume?: string,
    managementProfile?: string,
  ): Promise<WsTicketGrant> => {
    const res = await authedFetch("/api/auth/ws-ticket", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...(profileId ? { profile: profileId } : {}),
        ...(managementProfile ? { management_profile: managementProfile } : {}),
        ...(scope ? { scope } : {}),
        // A resumed /chat must report the STORED session model in its grant
        // (the server overlays `sessions.model`), not the config default —
        // otherwise the MODEL card / picker show one model while the terminal
        // runs another (live 2026-10-05: card said deepseek, session ran
        // qubit-brain4).
        ...(resume ? { resume } : {}),
      }),
    });
    let body: Record<string, unknown> = {};
    try {
      body = (await res.json()) as Record<string, unknown>;
    } catch {
      body = {};
    }
    if (!res.ok) {
      // The server returns a typed context-floor refusal (409) / policy gate;
      // surface its code+detail so the terminal chrome can explain WHY it
      // refused (never a bare HTTP status).
      const code = String(body.code ?? `HTTP_${res.status}`);
      const detail = String(
        body.detail ?? body.error ?? `ws-ticket refused (${res.status})`,
      );
      throw new WsTicketError(code, detail);
    }
    if (typeof body.ticket !== "string" || !body.ticket) {
      throw new WsTicketError("WS_TICKET_MISSING", "ws-ticket response had no ticket");
    }
    return body as unknown as WsTicketGrant;
  },
  /**
   * WebSocket URL for the authenticated streaming-STT socket
   * (`/api/audio/stt/ws`). Mints a short-lived, single-use, scoped (`stt`)
   * ticket over the authenticated HTTP route — the long-lived session token is
   * never placed on the WebSocket URL. Used by the local/terminal voice engine
   * for live interim transcription.
   */
  sttWsUrl: async (): Promise<string> => {
    const grant = await api.wsTicket(undefined, "stt");
    return buildQubitWebSocketUrl({
      authParam: ["ticket", grant.ticket],
      basePath: BASE,
      path: withApiPrefix("/api/audio/stt/ws"),
    });
  },
  /**
   * Model profiles eligible for the `/chat` terminal, with the per-profile
   * context-guard verdict (non-secret; no credential values). Powers the
   * terminal profile picker (`GET /api/terminal/profiles`).
   */
  getTerminalProfiles: async (): Promise<TerminalProfileInfo[]> =>
    fetchJSON<TerminalProfileInfo[]>("/api/terminal/profiles"),
  /**
   * Persist the `/chat` model profile (`PUT /api/terminal/profile`). The
   * shared confirm round-trip settles the staged 409 the same way every
   * other compat mutation does.
   */
  setTerminalProfile: (
    profileId: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(() =>
      fetchJSON<{ ok: boolean; profile_id: string; meets_floor: boolean }>(
        "/api/terminal/profile",
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ profile_id: profileId }),
        },
      ),
    confirm,
    ),
  /**
   * The active model profile from the real registry (the one the `/chat`
   * terminal spawns). Derived from `GET /api/terminal/profiles` `default`;
   * `null` when the registry has no default. This is the honest "main model"
   * the Models page shows and switches.
   */
  getActiveTerminalProfile: async (): Promise<TerminalProfileInfo | null> => {
    const profiles = await api.getTerminalProfiles();
    return profiles.find((profile) => profile.default) ?? null;
  },
  /**
   * Transcribe a browser audio recording through the canonical local ASR
   * adapter (`POST /api/audio/transcribe`). Used by the `/qubit-chat` voice
   * input when the selected engine is `local` (or `auto` fell back to local).
   * Returns the real transcript; a missing model is a typed refusal.
   */
  transcribeAudio: async (
    dataUrl: string,
    mimeType?: string,
  ): Promise<{ ok?: boolean; transcript?: string; provider?: string; detail?: string }> =>
    fetchJSON<{ ok?: boolean; transcript?: string; provider?: string; detail?: string }>(
      "/api/audio/transcribe",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          data_url: dataUrl,
          ...(mimeType ? { mime_type: mimeType } : {}),
        }),
      },
    ),
  getStatus: () => fetchJSON<StatusResponse>("/api/status"),
  /**
   * Canonical runtime inventory (A43): the backend-authoritative view of
   * product/agent/voice/broker/approvals/providers. Read-only; typed leaves.
   */
  getRuntime: () =>
    fetchJSON<Record<string, unknown>>("/api/runtime"),
  /** A41: canonical agent/worker roster (read-only). */
  getAgents: (profile = getManagementProfile(), signal?: AbortSignal) =>
    fetchJSON<{
      agents?: Array<{
        id: string;
        kind?: string;
        route?: string;
        state?: string;
        enabled?: boolean;
        model?: string | null;
        provider?: string | null;
      }>;
      worker?: Record<string, unknown>;
      authority?: string;
    }>(`/api/qubit/agents?profile=${encodeURIComponent(profile)}`, { signal }),
  /**
   * Identity probe for the dashboard auth gate (Phase 7).
   *
   * Returns the verified Session as JSON when gated mode is active and a
   * valid cookie is attached. Loopback mode is unaffected — the endpoint
   * still exists but is never useful there (no Session, no cookie). The
   * AuthWidget component swallows 401s from this call: if the gate isn't
   * engaged, /api/auth/me returns 401 and the widget renders nothing.
   *
   * ``allowUnauthorized`` is load-bearing: in loopback mode this endpoint
   * 401s by design, and fetchJSON's default loopback behaviour treats a
   * 401 as a rotated session token and full-page-reloads to pick up a
   * fresh one. Because every *other* dashboard request succeeds (and so
   * clears the one-shot reload guard), that turns this expected 401 into
   * an infinite reload loop. Opting out keeps the 401 a plain throw the
   * widget can catch.
   */
  getAuthMe: () =>
    fetchJSON<AuthMeResponse>("/api/auth/me", undefined, {
      allowUnauthorized: true,
    }),
  logout: () =>
    fetch(withApiPrefix("/api/auth/logout"), {
      method: "POST",
      credentials: "include",
    }).then((r) => {
      // /api/auth/logout returns 302 → /login. Follow that with a full-page
      // navigation rather than letting fetch() opaquely consume the
      // redirect — the SPA needs to leave the protected area.
      window.location.assign("/login");
      return r;
    }),
  getSessions: (
    limit = 20,
    offset = 0,
    profileOrOptions: string | SessionQueryOptions = getManagementProfile(),
    // Last-worked-on first: the History list must keep the sessions the
    // operator touched most recently on top, not bury them under
    // newer-but-idle automation rows (server default is the same).
    order: "created" | "recent" = "recent",
  ) => {
    const options = normalizeSessionQueryOptions(profileOrOptions, order);
    return fetchJSON<PaginatedSessions>(
      appendSessionFilters(
        `/api/sessions?limit=${limit}&offset=${offset}&order=${options.order ?? order}`,
        options,
      ),
    );
  },
  getSessionMessages: async (id: string, profile = getManagementProfile()) => {
    const res = await fetchJSON<SessionMessagesResponse>(
      appendProfileParam(
        `/api/sessions/${encodeURIComponent(id)}/messages?limit=500&order=latest`,
        profile,
      ),
    );
    return {
      ...res,
      messages: (res.messages ?? []).map(normalizeSessionMessage),
    };
  },
  getSessionDetail: (id: string, profile = getManagementProfile()) =>
    fetchJSON<SessionInfo>(
      appendProfileParam(`/api/sessions/${encodeURIComponent(id)}`, profile),
    ),
  /**
   * Directories a FRESH dashboard chat may start in: the profile's explicit
   * projects plus discovered git repos (session-derived + scanned). ``scan``
   * asks the host to rescan its discovery roots first (headless installs have
   * no Desktop to populate the cache).
   */
  getChatWorkspaces: (profile = getManagementProfile(), scan = false) =>
    fetchJSON<ChatWorkspacesResponse>(
      appendQueryParam(
        appendProfileParam("/api/chat/workspaces", profile),
        "scan",
        scan ? "1" : undefined,
      ),
    ),
  getSessionLatestDescendant: (id: string, profile = getManagementProfile()) =>
    fetchJSON<SessionLatestDescendantResponse>(
      appendProfileParam(
        `/api/sessions/${encodeURIComponent(id)}/latest-descendant`,
        profile,
      ),
    ),
  deleteSession: (id: string, profile = getManagementProfile()) =>
    fetchJSON<{ ok: boolean }>(
      appendProfileParam(`/api/sessions/${encodeURIComponent(id)}`, profile),
      { method: "DELETE" },
    ),
  restoreSession: (id: string, profile = getManagementProfile()) =>
    fetchJSON<{ ok: boolean }>(
      appendProfileParam(`/api/sessions/${encodeURIComponent(id)}/resume`, profile),
      { method: "POST" },
    ),
  getEmptySessionsCount: (profile = getManagementProfile()) =>
    fetchJSON<{ count: number }>(
      appendProfileParam("/api/sessions/empty/count", profile),
    ),
  deleteEmptySessions: (profile = getManagementProfile()) =>
    fetchJSON<{ ok: boolean; deleted: number }>(
      appendProfileParam("/api/sessions/empty", profile),
      {
        method: "DELETE",
      },
    ),
  bulkDeleteSessions: (ids: string[], profile = getManagementProfile()) =>
    fetchJSON<{ ok: boolean; deleted: number }>(appendProfileParam("/api/sessions/bulk-delete", profile), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids, profile: profile || undefined }),
    }),
  renameSession: (id: string, title: string, profile = getManagementProfile()) =>
    fetchJSON<{ ok: boolean; title: string }>(
      appendProfileParam(`/api/sessions/${encodeURIComponent(id)}`, profile),
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        // The backend patch handler reads `name`; `title` was silently
        // dropped and returned 400 MALFORMED.
        body: JSON.stringify({ name: title, profile: profile || undefined }),
      },
    ),
  getSessionStats: (profile = getManagementProfile()) =>
    fetchJSON<SessionStoreStats>(appendProfileParam("/api/sessions/stats", profile)),
  exportSessionUrl: (id: string, profile = getManagementProfile()) =>
    withApiPrefix(
      appendProfileParam(`/api/sessions/${encodeURIComponent(id)}/export`, profile),
    ),
  importSessions: (
    sessions: Array<Record<string, unknown>>,
    profile = getManagementProfile(),
  ) =>
    fetchJSON<SessionImportResponse>(appendProfileParam("/api/sessions/import", profile), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sessions, profile: profile || undefined }),
    }),
  pruneSessions: (
    older_than_days: number,
    source?: string,
    profile = getManagementProfile(),
  ) =>
    fetchJSON<{ ok: boolean; removed: number; skipped_open: number }>(
      appendProfileParam("/api/sessions/prune", profile),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          older_than_days,
          source,
          profile: profile || undefined,
        }),
      },
    ),
  /**
   * Qubit-native chat-session store (`/chat` authority). Distinct from the
   * receipts `getSessions` store above; the Chat sidebar and transcript use
   * these so a reload restores the real server transcript.
   */
  listChatSessions: (limit = 50, offset = 0, query = "", profile?: string) => {
    const q = query ? `&q=${encodeURIComponent(query)}` : "";
    return fetchJSON<ChatStoreSessionsResponse>(
      appendProfileParam(`/api/qubit/chat/sessions?limit=${limit}&offset=${offset}${q}`, profile),
    );
  },
  getChatSession: (id: string, profile?: string) =>
    fetchJSON<ChatStoreSessionResponse>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}`, profile),
    ),
  getChatSessionMessages: (id: string, limit = 500, profile?: string, offset = 0) =>
    fetchJSON<ChatStoreMessagesResponse>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}/messages?limit=${limit}&offset=${offset}`, profile),
    ),
  /**
   * Unified slash catalog for the `/qubit-chat` composer
   * (`GET /api/chat/slash-commands`): the CLI registry + gateway verbs plus
   * the skill (`/skill-*`), plugin (`/plugin-*`), MCP (`/mcp-*`) and toolset
   * (`/toolset-*`) namespaces — the "hundreds of commands". Read-only and
   * fail-soft per source; the composer merges these with its static catalog
   * and falls back to the static catalog alone when this read fails.
   */
  getChatSlashCommands: () =>
    fetchJSON<ChatSlashCommandsResponse>("/api/chat/slash-commands"),
  /**
   * Persist a per-session preference (`reasoning`, `name`, `archived`) on
   * the canonical session store (`PATCH /api/qubit/chat/sessions/:id`).
   * The preference is reloaded with the session, so it survives refresh.
   */
  patchChatSession: (id: string, patch: Record<string, unknown>, profile?: string) =>
    fetchJSON<ChatTerminalModelResponse>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}`, profile),
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      },
    ),
  getChatTerminalModel: (id: string, profile?: string, signal?: AbortSignal) =>
    fetchJSON<ChatTerminalModelResponse>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}/terminal-model`, profile),
      { signal },
    ),
  createChatSession: (name = "", profile?: string, branch?: {branch_from: string; message_id: number; before: boolean; edited_answer?: string}) =>
    fetchJSON<ChatStoreCreateResponse>(appendProfileParam("/api/qubit/chat/sessions", profile), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, ...branch }),
    }),
  continueChatHistory: (session: string, profile: string, requestId: string) =>
    fetchJSON<{ session: ChatStoreSession }>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(session)}/continue`, profile),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request_id: requestId }),
      },
    ),
  getProfileChatApproval: (session: string, profile: string, signal?: AbortSignal) =>
    fetchJSON<{ approval: ProfileChatApproval | null }>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(session)}/approval`, profile),
      { signal },
    ),
  respondToProfileChatApproval: (
    session: string,
    profile: string,
    approval: ProfileChatApproval,
    choice: ProfileChatApprovalChoice,
  ) => fetchJSON<{ status: "resolved" }>(
    appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(session)}/approval`, profile),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt_id: approval.prompt_id,
        execution_generation: approval.execution_generation,
        choice,
      }),
    },
  ),
  recoverProfileChatTurn: (session: string, profile: string, submissionId: string, cancel: boolean) =>
    fetchJSON<{ status: "queued" | "started" | "missing" | "unknown" | "terminal"; outcome?: string }>(
      appendProfileParam("/api/qubit/chat/recover", profile),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session, submission_id: submissionId, cancel }),
      },
    ),
  cancelProfileChatTurn: (session: string, profile: string) =>
    fetchJSON<{ ok: boolean }>(appendProfileParam("/api/qubit/chat/cancel", profile), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session }),
    }),
  deleteChatSession: (id: string, confirm = true, profile?: string) =>
    fetchJSON<{ ok: boolean; session?: ChatStoreSession }>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}?confirm=${confirm ? "true" : "false"}`, profile),
      { method: "DELETE" },
    ),
  /**
   * A33/A36: per-session chat artifacts. The backend `chat_stores` routes are
   * the same store the CLI uses; these surface drafts, operator comments, and
   * structured CI details for the active session (read-only).
   */
  getChatSessionDrafts: (id: string, limit = 100, profile?: string) =>
    fetchJSON<ChatDraftsResponse>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}/drafts?limit=${limit}`, profile),
    ),
  getChatSessionComments: (id: string, limit = 100, profile?: string) =>
    fetchJSON<ChatCommentsResponse>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}/comments?limit=${limit}`, profile),
    ),
  getChatSessionCi: (id: string, limit = 100, profile?: string) =>
    fetchJSON<ChatCiResponse>(
      appendProfileParam(`/api/qubit/chat/sessions/${encodeURIComponent(id)}/ci?limit=${limit}`, profile),
    ),
  /** A35: describe a pasted chat image through the canonical vision backend. */
  describeChatImage: (dataUrl: string, prompt = "") =>
    fetchJSON<{ description?: string; model?: string }>(
      "/api/qubit/chat/vision",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ data_url: dataUrl, prompt, confirm: true }),
      },
    ),
  /**
   * A35 fix (owner intent): attach a pasted/dropped/picked image to a chat
   * session and route the turn through the AGENT.
   *
   * `POST /api/qubit/chat/image` (`h_chat_image`) describes the image through
   * the canonical vision model, then submits ONE agent turn on the session with
   * that description in context. This replaces the old describe-only path that
   * injected the description TEXT into the composer, so the text-only local
   * brain answered without ever seeing the image. The agent (with its vision
   * tool) does the work; its reply is returned and persisted server-side, so a
   * transcript reload restores it.
   */
  submitChatImage: (dataUrl: string, session: string, prompt = "", profile?: string) =>
    fetchJSON<ChatImageTurnResponse>(appendProfileParam("/api/qubit/chat/image", profile), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        data_url: dataUrl,
        session,
        prompt,
        confirm: true,
        submit: true,
      }),
    }),
  /**
   * A36: extract a pasted file (pdf/txt/md/log/transcript) and hand the text
   * back for the COMPOSER — never submitted as a turn. The operator reviews
   * and sends, so a large PDF cannot reach the model unread.
   */
  extractChatFile: (dataUrl: string, filename: string) =>
    fetchJSON<{
      text?: string;
      kind?: string;
      char_count?: number;
      truncated?: boolean;
    }>("/api/qubit/chat/file", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ data_url: dataUrl, filename }),
    }),
  /**
   * A36b: the same extraction for a PATH handed over by the OS — a drag-drop
   * from the file manager delivers a path, never bytes. Confinement is
   * enforced server-side (the approved-roots boundary), so an out-of-root path
   * answers a typed 403 rather than being read.
   */
  extractChatFilePath: (path: string) =>
    fetchJSON<{
      text?: string;
      kind?: string;
      char_count?: number;
      truncated?: boolean;
    }>("/api/qubit/chat/file", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    }),
  listFiles: (path?: string, signal?: AbortSignal) => {
    const query = path ? `?path=${encodeURIComponent(path)}` : "";
    return fetchJSON<ManagedFilesResponse>(`/api/files${query}`, { signal });
  },
  readFile: (path: string) =>
    fetchJSON<ManagedFileReadResponse>(
      `/api/files/read?path=${encodeURIComponent(path)}`,
    ),
  uploadFile: (path: string, file: File, overwrite = true) => {
    // Ported from the upstream dashboard (web/src/lib/api.ts:543-557): stream
    // the raw bytes as multipart/form-data to /api/files/upload-stream. Do NOT
    // set Content-Type — the browser adds the multipart boundary. The previous
    // path read the file as UTF-8 text (`File.text()`, lossy) and POSTed it as
    // JSON, so a genuinely-binary upload was silently mangled and reported as
    // success. Qubit's compat dispatcher parses the multipart body
    // (voicebridge/webui.py parse_multipart_form), and the handler
    // (qubit_compat.h_files_upload) serves bounded UTF-8 *text* writes through
    // the confined file broker; bytes that do not decode as UTF-8 answer a
    // typed 403 FILES_BINARY refusal, which the caller surfaces honestly. The
    // mutation is confirmation-staged by the broker (409 + confirmation_id):
    // callers wrap this in runMutationWithConfirm so the request is re-issued
    // with the id after human confirmation.
    const form = new FormData();
    form.append("path", path);
    form.append("overwrite", String(overwrite));
    form.append("file", file, file.name);
    return fetchJSON<ManagedFileWriteResponse>("/api/files/upload-stream", {
      method: "POST",
      body: form,
    });
  },
  createDirectory: (path: string) =>
    fetchJSON<ManagedFileWriteResponse>("/api/files/mkdir", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    }),
  deleteFile: (path: string, recursive = false) =>
    fetchJSON<{ ok: boolean; path: string }>("/api/files", {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, recursive }),
    }),
  getLogs: (params: {
    file?: string;
    lines?: number;
    level?: string;
    component?: string;
    search?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params.file) qs.set("file", params.file);
    if (params.lines) qs.set("lines", String(params.lines));
    if (params.level && params.level !== "ALL") qs.set("level", params.level);
    if (params.component && params.component !== "all") qs.set("component", params.component);
    // The vendored status router post-filters on a case-insensitive needle
    // (`qubit_cli/web_routers/status.py` get_logs). Only send it when set so
    // the unfiltered tail path is unchanged.
    if (params.search && params.search.trim()) qs.set("search", params.search.trim());
    return fetchJSON<LogsResponse>(`/api/logs?${qs.toString()}`);
  },
  getAnalytics: (days: number, profile = getManagementProfile(), signal?: AbortSignal) =>
    fetchJSON<AnalyticsResponse>(
      appendProfileParam(`/api/analytics/usage?days=${days}`, profile),
      { signal },
    ),
  getModelsAnalytics: (days: number, profile = getManagementProfile()) =>
    fetchJSON<ModelsAnalyticsResponse>(
      appendProfileParam(`/api/analytics/models?days=${days}`, profile),
    ),
  getConfig: (profile = getManagementProfile(), signal?: AbortSignal) =>
    fetchJSON<Record<string, unknown>>(appendProfileParam("/api/config", profile), signal ? { signal } : undefined),
  getConfigDraft: (profile: string) =>
    fetchJSON<ConfigDraft>(appendProfileParam("/api/config?draft=1", profile)),
  getConfigIssues: (profile = getManagementProfile()) =>
    fetchJSON<ConfigIssuesResponse>(appendProfileParam("/api/config/issues", profile)),
  getBrowserDetected: (profile = getManagementProfile()) =>
    fetchJSON<{
      browsers: Array<{
        id: string;
        name: string;
        executable: string;
        profile_root: string;
        active_profile: string;
        profiles: Array<{ name: string; path: string }>;
      }>;
      current: {
        cdp_url: string;
        profile_dir: string;
        use_real_profile: boolean;
        backend: string;
      };
      cdp: { port: number; ready: boolean; version: string };
    }>(appendProfileParam("/api/browser/detected", profile)),
  openBrowser: (payload: {
    browser: string;
    profile_dir: string;
    port?: number;
    url?: string;
  }) =>
    fetchJSON<{ ok: boolean; message: string; port: number; profile_dir: string }>(
      "/api/browser/open",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    ),
  getDefaults: (profile?: string) =>
    fetchJSON<Record<string, unknown>>(appendProfileParam("/api/config/defaults", profile)),
  getSchema: (profile?: string) =>
    fetchJSON<{ fields: Record<string, unknown>; category_order: string[] }>(
      appendProfileParam("/api/config/schema?editable=1", profile),
    ),
  getModelInfo: (
    profile = getManagementProfile(),
    model?: { provider?: string; model?: string },
  ) => {
    let url = appendProfileParam("/api/model/info", profile);
    if (model?.model) {
      const sep = url.includes("?") ? "&" : "?";
      url += `${sep}model=${encodeURIComponent(model.model)}`;
      if (model.provider) {
        url += `&provider=${encodeURIComponent(model.provider)}`;
      }
    }
    return fetchJSON<ModelInfoResponse>(url);
  },
  getModelOptions: (
    profileOrOptions?: string | { profile?: string; refresh?: boolean },
  ) => {
    const profile =
      typeof profileOrOptions === "string"
        ? profileOrOptions
        : profileOrOptions?.profile;
    const refresh =
      typeof profileOrOptions === "object" && !!profileOrOptions.refresh;
    const qs = new URLSearchParams();
    if (profile) qs.set("profile", profile);
    if (refresh) qs.set("refresh", "1");
    // Dashboard surfaces (Models page, profile builder, cron) are
    // management/setup UIs: keep the full provider universe with setup
    // affordances. The endpoint now defaults to the configured subset for
    // desktop chat pickers (#56974), so opt in explicitly here.
    qs.set("include_unconfigured", "1");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return fetchJSON<ModelOptionsResponse>(`/api/model/options${suffix}`);
  },
  getAuxiliaryModels: (profile = getManagementProfile()) =>
    fetchJSON<AuxiliaryModelsResponse>(
      appendProfileParam("/api/model/auxiliary", profile),
    ),
  getMoaModels: (profile = getManagementProfile()) =>
    fetchJSON<MoaConfigResponse>(appendProfileParam("/api/model/moa", profile)),
  saveMoaModels: (body: MoaConfigResponse) =>
    fetchJSON<MoaConfigResponse & { ok: boolean }>("/api/model/moa", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  /**
   * Assign the "main" model. Posts the provider/model straight to the canonical
   * `POST /api/model/set` (the reference's route: `web/src/lib/api.ts:623`),
   * which resolves the pair into the real runtime model — registering and
   * activating a model profile and mirroring the runtime `config.yaml` model.
   *
   * The previous implementation resolved the pair against
   * `GET /api/terminal/profiles`, whose registry held only the single local
   * default, so every one of the ~54 catalog providers threw
   * `UNKNOWN_MODEL_PROFILE` and could never be selected.
   *
   * Auxiliary task pins write through the same route (scope:"auxiliary" +
   * task): the compat layer persists them into the runtime config's
   * `auxiliary` section like the reference, and returns the upstream
   * `confirm_required` envelope for expensive picks.
   */
  setModelAssignment: async (
    body: ModelAssignmentRequest,
    profile = getManagementProfile(),
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ): Promise<ModelAssignmentResponse> => {
    void confirm;
    const scope = (body.scope || "main").toLowerCase();
    const res = await fetchJSON<
      ModelAssignmentResponse & { code?: string; detail?: string }
    >(appendProfileParam("/api/model/set", profile), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...body, scope }),
    }).catch((err: unknown) => {
      // fetchJSON throws a plain `"<status>: <json>"` Error on a typed 4xx.
      // Re-surface the backend's typed code so callers can discriminate a
      // real refusal from a network failure.
      const message = err instanceof Error ? err.message : String(err);
      const match = message.match(/^\d+:\s*(\{[\s\S]*\})$/);
      if (match) {
        try {
          const envelope = JSON.parse(match[1]) as {
            code?: string;
            detail?: string;
          };
          if (envelope.code) {
            throw new ModelAssignmentError(
              envelope.code,
              envelope.detail || message,
            );
          }
        } catch (parseErr) {
          if (parseErr instanceof ModelAssignmentError) throw parseErr;
        }
      }
      throw err;
    });
    // The expensive-model prompt is a 200 confirm_required envelope (upstream
    // shape); pass it through so the picker shows it and re-calls with
    // confirm_expensive_model=true.
    if (res.confirm_required) return res;
    if (!res.ok) {
      throw new ModelAssignmentError(
        res.code || "MODEL_SET_FAILED",
        res.detail || `could not set ${body.provider}/${body.model}`,
      );
    }
    return res;
  },
  getSharedMetricsConsent: (profile = getManagementProfile()) =>
    fetchJSON<SharedMetricsConsent>(appendProfileParam("/api/shared-metrics/consent", profile)),
  saveSharedMetricsConsent: (
    answer: { enabled: boolean; send: boolean },
    profile = getManagementProfile(),
  ) =>
    fetchJSON<SharedMetricsConsent>(appendProfileParam("/api/shared-metrics/consent", profile), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(answer),
    }),
  saveConfig: (
    config: Record<string, unknown>,
    profile = getManagementProfile(),
    confirm = false,
    onConfirm?: (detail: string) => boolean | Promise<boolean>,
    fieldVersions?: Record<string, string>,
  ) => {
    // ``terminal.*`` is read-only by contract: the server refuses a PUT carrying
    // it with READ_ONLY_SECTION ("switch the /chat model from /chat or the Models
    // page"). GET serves that block for display, so a whole-tree Save round-trips
    // it straight back and the Save button 403s every time -- measured live by
    // scripts/controls_e2e_audit.py as
    //   [E2E_FAIL] /config config_save_confirm :: client error 403 READ_ONLY_SECTION
    // Drop it here, at the one place every caller funnels through, so the UI keeps
    // showing the slot without trying to own it.
    const { terminal: _terminalSlot, ...writable } = config;
    void _terminalSlot;
    return (
    // ``config_save`` stages a typed 409 without ``confirm``; the shared
    // round-trip re-issues with it (an explicit ``confirm=true`` call goes
    // straight through, preserving the legacy signature).
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; applied_to_home?: boolean }>(appendProfileParam("/api/config", profile), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ config: writable, confirm: confirm || undefined, field_versions: fieldVersions }),
        }),
      onConfirm,
      true,
    )
    );
  },
  // Raw YAML config read/write (`/api/config/raw`) is refused by Qubit policy
  // (SECRET_NEVER_SERVED): the reference endpoint serves full plaintext secrets,
  // so no wrapper is offered. The structured ConfigPage form (`PUT /api/config`)
  // is the supported editor; secret values go through the Keys reference store.
  getEnvVars: (profile?: string, includeRevisions = false) =>
    fetchJSON<Record<string, EnvVarInfo>>(appendProfileParam(includeRevisions ? "/api/env?revisions=1" : "/api/env", profile)),
  setEnvVar: (key: string, value: string, profile?: string, expectedRevision?: string) =>
    fetchJSON<{ ok: boolean }>(appendProfileParam("/api/env", profile), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      // B-08: env writes are confirm-gated. A pasted raw secret is written to
      // the canonical runtime `.env` (secrets only, never echoed); a
      // `env:`/`vault:`/`file:` reference is stored in the reference registry.
      body: JSON.stringify({ key, value, confirm: true, expected_revision: expectedRevision }),
    }),
  deleteEnvVar: (key: string, profile?: string, expectedRevision?: string) =>
    fetchJSON<{ ok: boolean }>(appendProfileParam("/api/env", profile), {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key, confirm: true, expected_revision: expectedRevision }),
    }),
  revealEnvVar: (key: string) =>
    fetchJSON<{ key: string; value: string }>("/api/env/reveal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key }),
    }),

  // Cron jobs
  getCronJobs: (profile = "all") =>
    fetchJSON<CronJob[]>(`/api/cron/jobs?profile=${encodeURIComponent(profile)}`),
  getCronDeliveryTargets: (profile?: string) =>
    fetchJSON<{ targets: CronDeliveryTarget[] }>(
      profile ? `/api/cron/delivery-targets?profile=${encodeURIComponent(profile)}`
        : "/api/cron/delivery-targets",
    ),
  // ``cron_create`` reads the schedule as ``when`` (or ``schedule.expr``);
  // the editor models it as a display string, so map it and let the shared
  // confirm round-trip replay the exact staged request.
  createCronJob: (
    job: CronJobMutation,
    profile = "default",
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<CronJob>(
          `/api/cron/jobs?profile=${encodeURIComponent(profile)}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              ...job,
              when: job.when ?? job.schedule,
            }),
          },
        ),
      confirm,
      true,
    ),
  pauseCronJob: (id: string, profile = "default", confirm?: (detail: string) => boolean | Promise<boolean>) =>
    runMutationWithConfirm(() =>
      fetchJSON<CronJob>(
        `/api/cron/jobs/${encodeURIComponent(id)}/pause?profile=${encodeURIComponent(profile)}`,
        { method: "POST" },
      ),
      confirm,
      true,
    ),
  updateCronJob: (
    id: string,
    updates: CronJobMutation,
    profile = "default",
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<CronJob>(
          `/api/cron/jobs/${encodeURIComponent(id)}?profile=${encodeURIComponent(profile)}`,
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            // ``cron_update`` reads the mutation fields at the body root.
            body: JSON.stringify({ ...updates, when: updates.when ?? updates.schedule }),
          },
        ),
      confirm,
      true,
    ),
  resumeCronJob: (id: string, profile = "default", confirm?: (detail: string) => boolean | Promise<boolean>) =>
    runMutationWithConfirm(() =>
      fetchJSON<CronJob>(
        `/api/cron/jobs/${encodeURIComponent(id)}/resume?profile=${encodeURIComponent(profile)}`,
        { method: "POST" },
      ),
      confirm,
      true,
    ),
  triggerCronJob: (id: string, profile = "default") =>
    fetchJSON<CronJob>(`/api/cron/jobs/${encodeURIComponent(id)}/trigger?profile=${encodeURIComponent(profile)}`, { method: "POST" }),
  // The DELETE approval ID travels in the query when the request has no body.
  deleteCronJob: (
    id: string,
    profile = "default",
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean }>(
          `/api/cron/jobs/${encodeURIComponent(id)}?profile=${encodeURIComponent(profile)}`,
          { method: "DELETE" },
        ),
      confirm,
      true,
    ),

  // Automation Blueprints — parameterized automation blueprints
  getAutomationBlueprints: (profile?: string) =>
    fetchJSON<{ blueprints: AutomationBlueprint[] }>(
      profile ? `/api/cron/blueprints?profile=${encodeURIComponent(profile)}`
        : "/api/cron/blueprints",
    ),
  instantiateAutomationBlueprint: (
    body: { blueprint: string; values: Record<string, string> },
    profile = "default",
  ) =>
    runMutationWithConfirm(() =>
      fetchJSON<CronJob>(`/api/cron/blueprints/instantiate?profile=${encodeURIComponent(profile)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
      undefined,
      true,
    ),

  // Profiles
  getProfiles: () =>
    fetchJSON<ProfilesResponse>("/api/profiles"),
  getActiveProfile: () =>
    fetchJSON<ActiveProfileInfo>("/api/profiles/active"),
  setActiveProfile: (name: string) =>
    fetchJSON<{ ok: boolean; active: string }>("/api/profiles/active", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  createProfile: (
    body: {
      name: string;
      clone_from?: string | null;
      clone_from_default?: boolean;
      clone_all?: boolean;
      no_skills?: boolean;
      description?: string;
      clone_channels?: boolean;
      provider?: string;
      model?: string;
      mcp_servers?: McpServerCreate[];
      keep_skills?: string[];
      hub_skills?: string[];
    },
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    // ``h_profile_create`` stages a typed 409 on the shared journal (real
    // ``confirmation_id``); the shared round-trip re-issues with ``confirm``
    // to execute the principal registration.
    runMutationWithConfirm(
      () =>
        fetchJSON<{
          ok: boolean;
          name: string;
          path: string;
          model_set?: boolean;
          model_error?: string;
          warnings?: string[];
          mcp_written?: number;
          skills_disabled?: number;
          hub_installs?: Array<{ identifier: string; pid: number | null }>;
        }>("/api/profiles", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
      confirm,
      true,
    ),
  downloadProfileExport: (name: string, extraFiles?: Record<string, string>) =>
    fetchJSON<ProfileExportDownloadResponse>(
      `/api/profiles/${encodeURIComponent(name)}/export/download`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(extraFiles ? { extra_files: extraFiles } : {}),
      },
    ),
  // ``profile_desc`` (``_profile_field``) is confirm-gated: without ``confirm``
  // it stages a typed 409; the shared round-trip re-issues with it. The handler
  // echoes the stored field (``{ok, field:{key,value}}``), not a fabricated
  // description shape.
  updateProfileDescription: (
    name: string,
    description: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<ProfileFieldResponse>(
          `/api/profiles/${encodeURIComponent(name)}/description`,
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ description }),
          },
        ),
      confirm,
    ),
  describeProfileAuto: (name: string, overwrite = true) =>
    fetchJSON<ProfileDescribeAutoResult>(
      `/api/profiles/${encodeURIComponent(name)}/describe-auto`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ overwrite }),
      },
    ),
  // ``profile_model`` is confirm-gated and persists into the principal's
  // profile (``B.profile_set``); the round-trip re-issues with ``confirm``.
  setProfileModel: (
    name: string,
    provider: string,
    model: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(async () => {
      const res = await fetchJSON<{
        ok: boolean;
        provider: string;
        model: string;
      }>(`/api/profiles/${encodeURIComponent(name)}/model`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider, model }),
      });
      // Never claim success when the server reports a different provider than
      // the one that was applied (the old hardcoded ``ollama-local`` bug).
      if (res && res.provider && res.provider !== provider) {
        throw new Error(
          `PROFILE_MODEL_NOT_APPLIED: requested ${provider}/${model}, ` +
            `server reported ${res.provider}/${res.model}`,
        );
      }
      return res;
    }, confirm),
  // ``profile_rename`` is confirm-gated and renames the principal in the SAME
  // registry the list reads; a collision is a typed 400, never a false success.
  renameProfile: (
    name: string,
    newName: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; name: string; path: string }>(
          `/api/profiles/${encodeURIComponent(name)}`,
          {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ new_name: newName }),
          },
        ),
      confirm,
    ),
  // ``profile_delete`` is confirm-gated; the round-trip re-issues the DELETE
  // with the settle flag on the query string.
  deleteProfile: (
    name: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; removed?: boolean }>(
          `/api/profiles/${encodeURIComponent(name)}`,
          { method: "DELETE" },
        ),
      confirm,
    ),
  getProfileSetupCommand: (name: string) =>
    fetchJSON<{ command: string }>(
      `/api/profiles/${encodeURIComponent(name)}/setup-command`,
    ),
  getProfileSoul: (name: string) =>
    fetchJSON<{ content: string; exists: boolean }>(
      `/api/profiles/${encodeURIComponent(name)}/soul`,
    ),
  // ``profile_soul_set`` is confirm-gated like the other profile fields.
  updateProfileSoul: (
    name: string,
    content: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<ProfileFieldResponse>(
          `/api/profiles/${encodeURIComponent(name)}/soul`,
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ content }),
          },
        ),
      confirm,
    ),

  // Skills & Toolsets
  //
  // All calls accept an optional ``profile`` so the Skills page can manage
  // any profile's skills/toolsets — not just the one the dashboard process
  // runs under. Omitted/empty profile = the dashboard's own profile.
  getSkills: (profile?: string) =>
    fetchJSON<SkillInfo[]>(`/api/skills${profileQuery(profile)}`),
  // ``h_skills_toggle`` settles on the shared approval journal: the staged 409
  // carries a real confirmation_id, so the round-trip runs through
  // POST /api/ops/confirm (handled by runMutationWithConfirm).
  toggleSkill: (
    name: string,
    enabled: boolean,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean }>("/api/skills/toggle", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            enabled,
            profile: profile || undefined,
          }),
        }),
      confirm,
    ),
  lockSkill: (
    name: string,
    locked: boolean,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; name: string; locked: boolean }>(
          "/api/skills/lock",
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              name,
              locked,
              profile: profile || undefined,
            }),
          },
        ),
      confirm,
    ),
  getSkillContent: (name: string, profile?: string) =>
    fetchJSON<SkillContent>(
      `/api/skills/content?name=${encodeURIComponent(name)}${profile ? `&profile=${encodeURIComponent(profile)}` : ""}`,
    ),
  // The local editor sends a manifest-shaped payload and confirms the write.
  createSkill: async (
    skill: { name: string; content: string; category?: string },
    profile = getManagementProfile() || "current",
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) => {
    const manifest = await buildLocalSkillManifest(skill);
    return runMutationWithConfirm(
      () =>
        fetchJSON<SkillWriteResult>(appendProfileParam("/api/skills", profile || "current"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            manifest,
            profile: profile || "current",
          }),
        }),
      confirm,
      true,
    );
  },
  updateSkillContent: (
    name: string,
    content: string,
    profile = getManagementProfile() || "current",
    confirm?: (detail: string) => boolean | Promise<boolean>,
    expectedRevision?: string,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<SkillWriteResult>(appendProfileParam("/api/skills/content", profile || "current"), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            content,
            profile: profile || "current",
            expected_revision: expectedRevision,
          }),
        }),
      confirm,
      true,
    ),
  getToolsets: (profile?: string) =>
    fetchJSON<ToolsetInfo[]>(`/api/tools/toolsets${profileQuery(profile)}`),
  toggleToolset: (
    name: string,
    enabled: boolean,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{
          ok: boolean;
          name: string;
          platform: string;
          enabled: boolean;
        }>(`/api/tools/toolsets/${encodeURIComponent(name)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled, profile: profile || undefined }),
        }),
      confirm,
    ),
  getToolsetConfig: (name: string, profile?: string) =>
    fetchJSON<ToolsetConfig>(
      `/api/tools/toolsets/${encodeURIComponent(name)}/config${profileQuery(profile)}`,
    ),
  selectToolsetProvider: (
    name: string,
    provider: string,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; name: string; provider: string }>(
          `/api/tools/toolsets/${encodeURIComponent(name)}/provider`,
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ provider, profile: profile || undefined }),
          },
        ),
      confirm,
    ),
  saveToolsetEnv: (
    name: string,
    env: Record<string, string>,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<ToolsetEnvResult>(
          `/api/tools/toolsets/${encodeURIComponent(name)}/env`,
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ env, profile: profile || undefined }),
          },
        ),
      confirm,
    ),
  runToolsetPostSetup: (name: string, key: string, profile?: string) =>
    fetchJSON<ActionResponse & { key: string }>(
      `/api/tools/toolsets/${encodeURIComponent(name)}/post-setup`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key, profile: profile || undefined }),
      },
    ),

  // Session search (FTS5)
  searchSessions: (
    q: string,
    profileOrOptions: string | SessionQueryOptions = getManagementProfile(),
  ) => {
    const options = normalizeSessionQueryOptions(profileOrOptions);
    return fetchJSON<SessionSearchResponse>(
      appendSessionFilters(
        `/api/sessions/search?q=${encodeURIComponent(q)}`,
        options,
      ),
    );
  },

  // OAuth provider management
  getOAuthProviders: () =>
    fetchJSON<OAuthProvidersResponse>("/api/providers/oauth"),
  disconnectOAuthProvider: (
    providerId: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    // Disconnect clears stored credentials, so the backend stages a typed
    // 409 CONFIRM_REQUIRED first; the shared round-trip re-issues with the
    // staged id once the caller confirms (the card already asked in-app).
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; provider: string }>(
          `/api/providers/oauth/${encodeURIComponent(providerId)}`,
          {
            method: "DELETE",
          },
        ),
      confirm,
    ),
  startOAuthLogin: (providerId: string) =>
    fetchJSON<OAuthStartResponse>(
      `/api/providers/oauth/${encodeURIComponent(providerId)}/start`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      },
    ),
  submitOAuthCode: (providerId: string, sessionId: string, code: string) =>
    fetchJSON<OAuthSubmitResponse>(
      `/api/providers/oauth/${encodeURIComponent(providerId)}/submit`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, code }),
      },
    ),
  pollOAuthSession: (providerId: string, sessionId: string) =>
    fetchJSON<OAuthPollResponse>(
      `/api/providers/oauth/${encodeURIComponent(providerId)}/poll/${encodeURIComponent(sessionId)}`,
    ),
  cancelOAuthSession: (sessionId: string) =>
    fetchJSON<{ ok: boolean }>(
      `/api/providers/oauth/sessions/${encodeURIComponent(sessionId)}`,
      {
        method: "DELETE",
      },
    ),
  getOAuthAccounts: (providerId: string, profile = getManagementProfile()) =>
    fetchJSON<OAuthAccountsResponse>(
      appendProfileParam(
        `/api/providers/oauth/${encodeURIComponent(providerId)}/accounts`,
        profile,
      ),
    ),
  deleteOAuthAccount: (
    providerId: string,
    entryId: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<OAuthAccountDeleteResponse>(
          `/api/providers/oauth/${encodeURIComponent(providerId)}/accounts/${encodeURIComponent(entryId)}`,
          { method: "DELETE" },
        ),
      confirm,
    ),

  // Messaging platforms (gateway channels)
  getMessagingPlatforms: () =>
    fetchJSON<MessagingPlatformsResponse>("/api/messaging/platforms"),
  // Stat-cheap digest of the list above, polled to notice installs made outside this page.
  getMessagingPlatformsSignature: () =>
    fetchJSON<{ signature: string }>("/api/messaging/platforms/signature"),
  // Catalog platform install: can take minutes; a refusal is `ok: false` with the command to run.
  installMessagingCatalogPlatform: (name: string) =>
    fetchJSON<MessagingCatalogInstallResult>(
      `/api/messaging/catalog/${encodeURIComponent(name)}/install`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // The user pressed this row's Install control; the backend still checks e-stop,
        // shared confirmation journal, kill list, pin and OS compatibility.
        body: JSON.stringify({ confirm: true }),
      },
    ),
  // `msg_update` stages a typed 409 CONFIRM_REQUIRED (shared approval journal)
  // without an explicit confirm. The shared round-trip re-issues the SAME PUT
  // with the staged `confirmation_id` (or settles it on the journal) once the
  // human confirms — so Enable/Disable/Save actually complete instead of
  // toasting a dead 409. `hot_served` is optional (the reference backend
  // reports it; Qubit's compat layer does not).
  updateMessagingPlatform: (
    id: string,
    body: MessagingPlatformUpdate,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; platform: string; hot_served?: boolean }>(
          `/api/messaging/platforms/${encodeURIComponent(id)}`,
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          },
        ),
      confirm,
      Boolean(confirm),
    ),
  testMessagingPlatform: (id: string) =>
    fetchJSON<MessagingPlatformTestResult>(
      `/api/messaging/platforms/${encodeURIComponent(id)}/test`,
      { method: "POST" },
    ),
  startTelegramOnboarding: (body: { bot_name?: string }) =>
    fetchJSON<TelegramOnboardingStartResponse>(
      "/api/messaging/telegram/onboarding/start",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    ),
  getTelegramOnboardingStatus: (pairingId: string) =>
    fetchJSON<TelegramOnboardingStatusResponse>(
      `/api/messaging/telegram/onboarding/${encodeURIComponent(pairingId)}`,
    ),
  applyTelegramOnboarding: (
    pairingId: string,
    body: { allowed_user_ids: string[]; profile?: string },
  ) =>
    fetchJSON<TelegramOnboardingApplyResponse>(
      `/api/messaging/telegram/onboarding/${encodeURIComponent(pairingId)}/apply`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    ),
  cancelTelegramOnboarding: (pairingId: string) =>
    fetchJSON<{ ok: boolean }>(
      `/api/messaging/telegram/onboarding/${encodeURIComponent(pairingId)}`,
      { method: "DELETE" },
    ),
  startWhatsAppOnboarding: (body: {
    mode?: "bot" | "self-chat";
    allowed_users?: string;
  }) =>
    fetchJSON<WhatsAppOnboardingStartResponse>(
      "/api/messaging/whatsapp/onboarding/start",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    ),
  getWhatsAppOnboardingStatus: (pairingId: string) =>
    fetchJSON<WhatsAppOnboardingStatusResponse>(
      `/api/messaging/whatsapp/onboarding/${encodeURIComponent(pairingId)}`,
    ),
  applyWhatsAppOnboarding: (
    pairingId: string,
    body: { mode?: "bot" | "self-chat"; allowed_users?: string; profile?: string },
  ) =>
    fetchJSON<WhatsAppOnboardingApplyResponse>(
      `/api/messaging/whatsapp/onboarding/${encodeURIComponent(pairingId)}/apply`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    ),
  cancelWhatsAppOnboarding: (pairingId: string) =>
    fetchJSON<{ ok: boolean }>(
      `/api/messaging/whatsapp/onboarding/${encodeURIComponent(pairingId)}`,
      { method: "DELETE" },
    ),

  // Gateway / update actions
  getGatewayStatus: (profile?: string) =>
    fetchJSON<GatewayStatusResponse>(appendProfileParam("/api/gateway", profile)),
  // Qubit's gateway supervisor confirms-gates every lifecycle transition
  // (start/stop/restart), so a bare POST stages a typed 409
  // GATEWAY_CONFIRM_REQUIRED instead of executing. The shared round-trip
  // re-issues the SAME request with `confirm: true` once the human has
  // confirmed through the caller's ConfirmDialog. The supervisor reads
  // `confirm` from the JSON body (not the query), so the request MUST carry a
  // JSON body for the re-issue to settle — an empty `{}` stages the refusal,
  // then `reissueToSettle` injects `confirm: true`. The optional `confirm`
  // callback defers the human decision; without it the same refuse-on-409
  // behavior is preserved for non-UI callers.
  restartGateway: (confirm?: (detail: string) => boolean | Promise<boolean>, profile?: string) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<ActionResponse>(appendProfileParam("/api/gateway/restart", profile), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        }),
      confirm,
    ),
  getConfigEffective: () =>
    fetchJSON<ConfigEffectiveResponse>("/api/config/effective"),
  updateQubit: () =>
    // The System page gates this behind its own confirm dialog, so the user
    // consent already happened: send confirm=true (the backend refuses with
    // 409 CONFIRM_REQUIRED otherwise) and never run a real update from a
    // test process (the backend test guard returns a typed 503).
    fetchJSON<ActionResponse>("/api/qubit/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true }),
    }),
  checkQubitUpdate: (force = false) =>
    fetchJSON<UpdateCheckResponse>(
      `/api/qubit/update/check${force ? "?force=true" : ""}`,
    ),
  getActionStatus: (name: string, lines = 200, profile?: string) =>
    fetchJSON<ActionStatusResponse>(
      appendProfileParam(`/api/actions/${encodeURIComponent(name)}/status?lines=${lines}`, profile),
    ),

  // Dashboard plugins
  getPlugins: () =>
    fetchJSON<PluginManifestResponse[]>("/api/dashboard/plugins"),
  rescanPlugins: () =>
    fetchJSON<{ ok: boolean; count: number }>("/api/dashboard/plugins/rescan"),

  getPluginsHub: (profile?: string) =>
    fetchJSON<PluginsHubResponse>(appendProfileParam("/api/dashboard/plugins/hub", profile)),

  // Real local plugin catalog (loadable bundled/dashboard/overlay/user rows
  // with provenance). The upstream remote index is a typed refusal the backend
  // reports; the page renders that refusal rather than a fabricated catalog.
  getPluginCatalog: (params?: {
    q?: string;
    source?: string;
    installed?: boolean;
    enabled?: boolean;
    all?: boolean;
    profile?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.source) qs.set("source", params.source);
    if (params?.installed) qs.set("installed", "1");
    if (params?.enabled) qs.set("enabled", "1");
    if (params?.all) qs.set("all", "1");
    if (params?.profile) qs.set("profile", params.profile);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return fetchJSON<PluginCatalogResponse>(
      `/api/dashboard/plugins/catalog${suffix}`,
    );
  },

  getPluginCatalogDetail: (id: string, profile?: string) =>
    fetchJSON<PluginCatalogDetailResponse>(
      appendProfileParam(`/api/dashboard/plugins/catalog/${pluginPath(id)}`, profile),
    ),

  reloadPlugins: () =>
    fetchJSON<PluginReloadResponse>("/api/dashboard/plugins/reload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true }),
    }),

  installAgentPlugin: (body: AgentPluginInstallRequest) =>
    fetchJSON<AgentPluginInstallResponse>("/api/dashboard/agent-plugins/install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // B-08: the backend stages without an explicit confirm; the user already
      // pressed the install control, so confirm the real state change instead
      // of leaving the control unable to complete.
      body: JSON.stringify({ confirm: true, ...body }),
    }),

  // Curated, pinned index install. Sends the entry's curated `pinned_ref` so
  // the backend verifies the pin; a pinned/verified request still goes through
  // the canonical e-stop -> confirmation -> audit path.
  installAgentPluginFromIndex: (catalogName: string, ref: string, profile?: string) =>
    fetchJSON<AgentPluginInstallResponse>(appendProfileParam("/api/dashboard/agent-plugins/install", profile), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true, catalog_name: catalogName, ref }),
    }),

  enableAgentPlugin: (name: string, profile?: string) =>
    fetchJSON<{ ok: boolean; name: string; unchanged?: boolean }>(
      appendProfileParam(`/api/dashboard/agent-plugins/${pluginPath(name)}/enable`, profile),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      },
    ),

  disableAgentPlugin: (name: string, profile?: string) =>
    fetchJSON<{ ok: boolean; name: string; unchanged?: boolean }>(
      appendProfileParam(`/api/dashboard/agent-plugins/${pluginPath(name)}/disable`, profile),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      },
    ),

  updateAgentPlugin: (name: string, profile?: string) =>
    fetchJSON<AgentPluginUpdateResponse>(
      appendProfileParam(`/api/dashboard/agent-plugins/${pluginPath(name)}/update`, profile),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      },
    ),

  getPluginAutoUpdate: (profile?: string) =>
    fetchJSON<PluginAutoUpdateState>(
      appendProfileParam("/api/dashboard/plugins/auto-update", profile),
    ),

  setPluginAutoUpdate: (
    enabled: boolean,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<PluginAutoUpdateState>(
          appendProfileParam("/api/dashboard/plugins/auto-update", profile),
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled }),
          },
        ),
      confirm,
    ),

  removeAgentPlugin: (name: string, profile?: string) =>
    fetchJSON<{ ok: boolean; name: string }>(
      appendProfileParam(`/api/dashboard/agent-plugins/${pluginPath(name)}`, profile),
      {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      },
    ),

  savePluginProviders: (body: PluginProvidersPutRequest) =>
    fetchJSON<{ ok: boolean }>("/api/dashboard/plugin-providers", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      // B-08: the handler resolves the toolset from `name`; the context-engine
      // control must identify itself or the write is MALFORMED.
      body: JSON.stringify({ name: "context_engine", confirm: true, ...body }),
    }),

  setPluginVisibility: (name: string, hidden: boolean) =>
    fetchJSON<{ ok: boolean; name: string; hidden: boolean }>(
      `/api/dashboard/plugins/${pluginPath(name)}/visibility`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ hidden }),
      },
    ),

  // Dashboard themes
  getThemes: () =>
    fetchJSON<DashboardThemesResponse>("/api/dashboard/themes"),
  setTheme: (name: string) =>
    fetchJSON<{ ok: boolean; theme: string }>("/api/dashboard/theme", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme: name }),
    }),
  getFontPref: () =>
    fetchJSON<DashboardFontResponse>("/api/dashboard/font"),
  setFontPref: (font: string) =>
    fetchJSON<{ ok: boolean; font: string }>("/api/dashboard/font", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ font }),
    }),

  // ── Admin: MCP servers ──────────────────────────────────────────────
  getMcpServers: (profile?: string) =>
    fetchJSON<{ servers: McpServer[] }>(appendProfileParam("/api/mcp/servers", profile)),
  // ``mcp_create`` stages a typed 409 with a real ``confirmation_id`` without
  // ``confirm``; the shared round-trip re-issues the same request to settle it.
  addMcpServer: (
    body: McpServerCreate,
    confirm?: (detail: string) => boolean | Promise<boolean>,
    profile?: string,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<McpServer>(appendProfileParam("/api/mcp/servers", profile), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
      confirm,
    ),
  authMcpServer: (name: string, profile?: string) =>
    fetchJSON<McpOAuthFlow>(
      appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/auth`, profile),
      { method: "POST" },
    ),
  getMcpOAuthFlow: (flowId: string, profile?: string) =>
    fetchJSON<McpOAuthFlow>(
      appendProfileParam(`/api/mcp/oauth/flows/${encodeURIComponent(flowId)}`, profile),
    ),
  removeMcpServer: (
    name: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
    profile?: string,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean }>(
          appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}`, profile),
          { method: "DELETE" },
        ),
      confirm,
    ),
  testMcpServer: async (name: string, profile?: string): Promise<McpTestResult> => {
    const result = await fetchJSON<Omit<McpTestResult, "tools"> & {
      tools: Array<string | McpTestResult["tools"][number]>;
    }>(
      appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/test`, profile),
      { method: "POST" },
    );
    return {
      ...result,
      tools: result.tools.map((tool) => typeof tool === "string" ? { name: tool, description: "" } : tool),
    };
  },
  setMcpServerEnabled: (
    name: string,
    enabled: boolean,
    confirm?: (detail: string) => boolean | Promise<boolean>,
    profile?: string,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; name: string; enabled: boolean }>(
          appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/enabled`, profile),
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled }),
          },
        ),
      confirm,
    ),
  setMcpServerTools: (
    name: string,
    filter: McpToolsFilter,
    confirm?: (detail: string) => boolean | Promise<boolean>,
    profile?: string,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; name: string; tools: McpToolsFilter | null }>(
          appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/tools`, profile),
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(filter),
          },
        ),
      confirm,
    ),
  getMcpCatalog: (profile?: string) =>
    fetchJSON<{ entries: McpCatalogEntry[]; diagnostics: McpCatalogDiagnostic[] }>(
      appendProfileParam("/api/mcp/catalog", profile),
    ),
  installMcpCatalogEntry: (
    name: string,
    env: Record<string, string> = {},
    enable = true,
    profile?: string,
  ) =>
    fetchJSON<{ ok: boolean; name: string; background: boolean; action?: string }>(
      appendProfileParam("/api/mcp/catalog/install", profile),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // The user pressed this entry's Install control, so confirm the
        // registry write directly (same pattern as plugin installs); the
        // backend still stages a typed 409 for callers without confirm.
        body: JSON.stringify({ name, env, enable, confirm: true }),
      },
    ),
  // ``mcp_invoke`` is confirm-gated: without ``confirm`` it stages a real
  // single-use approval (409); the shared round-trip re-issues with it. The
  // same canonical entry point the CLI (`qubit mcp invoke`) and voice use, so
  // the dashboard, CLI, and voice share one broker/policy/audit path.
  invokeMcpTool: (
    name: string,
    tool: string,
    args: Record<string, unknown> = {},
    confirm?: (detail: string) => boolean | Promise<boolean>,
    profile?: string,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<McpInvokeResult>(
          appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/invoke`, profile),
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ tool, args }),
          },
        ),
      confirm,
    ),
  // Read-only MCP capability drains over the canonical `voicebridge.mcp_servers`
  // registry (compat `GET /api/mcp/servers/{name}/resources|prompts|
  // resource-templates`). No confirmation: the shared e-stop + method gate
  // still apply server-side. A real drained list resolves verbatim; an
  // inventory-only / gated / unknown / transport-failed server resolves to a
  // typed `{ok:false, code, detail}` disposition — never a fabricated list.
  getMcpServerResources: (name: string, profile?: string) =>
    fetchJSON<McpCapabilityResult>(
      appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/resources`, profile),
    ),
  getMcpServerPrompts: (name: string, profile?: string) =>
    fetchJSON<McpCapabilityResult>(
      appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/prompts`, profile),
    ),
  getMcpServerResourceTemplates: (name: string, profile?: string) =>
    fetchJSON<McpCapabilityResult>(
      appendProfileParam(`/api/mcp/servers/${encodeURIComponent(name)}/resource-templates`, profile),
    ),

  // ── Admin: Pairing ──────────────────────────────────────────────────
  // The mutating endpoints read the profile off the BODY, so the query-param
  // rewrite in withManagementProfile doesn't reach them — send it explicitly
  // or an approval lands in the wrong profile's whitelist.
  getPairing: () => fetchJSON<PairingResponse>("/api/pairing"),
  // approve/revoke/clear are staged 409 confirm-gated on the backend; settle
  // through the shared round-trip so the badges are working controls rather
  // than dead ends (the button press is the explicit user confirmation).
  approvePairing: (
    platform: string,
    request_id: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; user: PairingUser }>("/api/pairing/approve", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            platform,
            request_id,
            profile: getManagementProfile() || undefined,
          }),
        }),
      confirm,
    ),
  revokePairing: (
    platform: string,
    user_id: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean }>("/api/pairing/revoke", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            platform,
            user_id,
            profile: getManagementProfile() || undefined,
          }),
        }),
      confirm,
    ),
  clearPendingPairing: (
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; cleared: number }>(
          "/api/pairing/clear-pending",
          { method: "POST" },
        ),
      confirm,
    ),

  // ── Admin: Webhooks ─────────────────────────────────────────────────
  getWebhooks: () => fetchJSON<WebhooksResponse>("/api/webhooks"),
  // Store-wide enable is staged 409 confirm-gated; settle via the shared
  // round-trip (the toggle press is the explicit user confirmation).
  enableWebhooks: (
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<WebhookEnableResponse>("/api/webhooks/enable", {
          method: "POST",
        }),
      confirm,
    ),
  // The canonical store keys subscriptions by ``id`` and validates a real
  // delivery ``url`` + ``secret_ref``; send exactly that shape so the create
  // lands in the same store the CLI/voice use (no proxy/store split-brain).
  createWebhook: (
    body: WebhookCreate,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<WebhookRoute & { secret: string }>("/api/webhooks", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            id: body.name,
            url: body.url,
            events: body.events,
            secret_ref: body.secret_ref,
            ...(body.signature ? { signature: body.signature } : {}),
          }),
        }),
      confirm,
    ),
  updateWebhook: (
    name: string,
    changes: Partial<Omit<WebhookCreate, "name">>,
    expectedCreatedAt: WebhookRoute["created_at"],
  ) =>
    runMutationWithConfirm(
      () => fetchJSON<{ subscription: WebhookRoute }>(`/api/webhooks/${encodeURIComponent(name)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...changes, expected_created_at: expectedCreatedAt }),
      }),
      () => true,
    ),
  deleteWebhook: (
    name: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean }>(
          `/api/webhooks/${encodeURIComponent(name)}`,
          { method: "DELETE" },
        ),
      confirm,
    ),
  setWebhookEnabled: (
    name: string,
    enabled: boolean,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<{ ok: boolean; name: string; enabled: boolean }>(
          `/api/webhooks/${encodeURIComponent(name)}/enabled`,
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled }),
          },
        ),
      confirm,
    ),
  // The four per-subscription operations the reference has no UI for but the
  // canonical store exposes: rotate the signing secret, send a real signed
  // test, read redacted delivery receipts, and retry the last failure. The
  // three mutations are confirm-gated; the round-trip re-issues with it.
  rotateWebhookSecret: (
    name: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<WebhookRotateResponse>(
          `/api/webhooks/${encodeURIComponent(name)}/rotate`,
          { method: "POST" },
        ),
      confirm,
    ),
  testWebhook: (
    name: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<WebhookDeliveryResult>(
          `/api/webhooks/${encodeURIComponent(name)}/test`,
          { method: "POST" },
        ),
      confirm,
    ),
  getWebhookDeliveries: (name: string, limit = 50) =>
    fetchJSON<WebhookDeliveriesResponse>(
      `/api/webhooks/${encodeURIComponent(name)}/deliveries?limit=${limit}`,
    ),
  retryWebhook: (
    name: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<WebhookDeliveryResult>(
          `/api/webhooks/${encodeURIComponent(name)}/retry`,
          { method: "POST" },
        ),
      confirm,
    ),

  // ── Admin: Credential pool ──────────────────────────────────────────
  // A32: served by the Qubit-owned redacted inventory/removal routes (the
  // upstream /api/credentials/pool stays gated because it carries token
  // previews). Names/labels only; removal is confirmed + audited.
  getCredentialPool: () =>
    fetchJSON<{ providers: CredentialPoolProvider[] }>(
      "/api/qubit/credentials/pool",
    ),
  addCredentialPoolEntry: (
    provider: string,
    key_ref: string,
    label?: string,
  ) =>
    // B-08: the upstream pool route is gated and never serves secrets. This
    // is the Qubit-native add path: the caller supplies an env:/file:
    // *reference* (never a raw key) and the server resolves it.
    fetchJSON<{ ok: boolean; provider: string; entry?: unknown }>(
      "/api/qubit/credentials/pool",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider, key_ref, label, confirm: true }),
      },
    ),
  removeCredentialPoolEntry: (provider: string, index: number) =>
    fetchJSON<{ ok: boolean; provider?: string; removed?: unknown }>(
      `/api/qubit/credentials/pool/${encodeURIComponent(provider)}/${index}`,
      {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      },
    ),

  // ── Admin: Memory provider ──────────────────────────────────────────
  getMemory: () => fetchJSON<MemoryStatus>("/api/memory"),
  getMemoryProviderConfig: (provider: string) =>
    fetchJSON<MemoryProviderConfig>(
      `/api/memory/providers/${encodeURIComponent(provider)}/config`,
    ),
  updateMemoryProviderConfig: (provider: string, values: Record<string, unknown>) =>
    fetchJSON<{ ok: boolean; active: string }>(
      `/api/memory/providers/${encodeURIComponent(provider)}/config`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        // B-08: confirm-gated; the explicit user action settles the operation.
        body: JSON.stringify({ values, confirm: true }),
      },
    ),
  setupMemoryProvider: (provider: string, values: Record<string, unknown> = {}) =>
    fetchJSON<MemoryProviderSetupResponse>(
      `/api/memory/providers/${encodeURIComponent(provider)}/setup`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ values, confirm: true }),
      },
    ),
  setMemoryProvider: (provider: string) =>
    fetchJSON<{ ok: boolean; active: string }>("/api/memory/provider", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider }),
    }),
  resetMemory: (target: "all" | "memory" | "user") =>
    fetchJSON<{ ok: boolean; deleted: string[] }>("/api/memory/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // B-08: destructive and confirm-gated; carry target + explicit confirm.
      body: JSON.stringify({ target, confirm: true }),
    }),

  // ── Admin: Gateway lifecycle ────────────────────────────────────────
  // Confirm-gated exactly like restartGateway (the supervisor refuses an
  // unconfirmed transition with 409 GATEWAY_CONFIRM_REQUIRED); the shared
  // round-trip re-issues the same JSON body with `confirm: true`.
  startGateway: (confirm?: (detail: string) => boolean | Promise<boolean>, profile?: string) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<ActionResponse>(appendProfileParam("/api/gateway/start", profile), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        }),
      confirm,
    ),
  stopGateway: (confirm?: (detail: string) => boolean | Promise<boolean>, profile?: string) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<ActionResponse>(appendProfileParam("/api/gateway/stop", profile), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        }),
      confirm,
    ),

  // ── Admin: Power / emergency stop ───────────────────────────────────
  // One shared latch (`voicebridge.power`): the compat route mounts the same
  // handler the classic dashboard's /api/power uses, so CLI/voice/dashboard
  // all observe one emergency-stop state. Reads are immediate; mutations are
  // explicitly confirmed here (the backend also refuses an unconfirmed action).
  getPowerStatus: () => fetchJSON<PowerStatusResponse>("/api/power"),
  powerAction: (action: PowerAction, note?: string) =>
    fetchJSON<PowerActionResponse>("/api/power", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, confirmed: true, note }),
    }),

  // ── Admin: Operations ───────────────────────────────────────────────
  runDoctor: () =>
    fetchJSON<ActionResponse>("/api/ops/doctor", { method: "POST" }),
  runSecurityAudit: () =>
    fetchJSON<ActionResponse>("/api/ops/security-audit", { method: "POST" }),
  runBackup: (passphrase: string, output?: string) =>
    fetchJSON<ActionResponse>("/api/ops/backup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // B-08: backup_create requires an operator passphrase + confirm; the UI
      // would otherwise hit BAD_ARGS. The passphrase is a secret arg and is
      // never journaled.
      body: JSON.stringify({ output, passphrase, confirm: true }),
    }),
  downloadBackup: (archive: string) =>
    authedFetch(
      `/api/ops/backup/download?archive=${encodeURIComponent(archive)}`,
    ),
  runImport: (archive: string, force = false, passphrase = "") =>
    fetchJSON<ActionResponse>("/api/ops/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ archive, force, passphrase, confirm: true }),
    }),
  runImportUpload: (file: File, force = false) => {
    const form = new FormData();
    form.append("force", String(force));
    form.append("file", file, file.name);
    return fetchJSON<ActionResponse>("/api/ops/import-upload", {
      method: "POST",
      body: form,
    });
  },
  getHooks: () => fetchJSON<HooksResponse>("/api/ops/hooks"),
  createHook: (body: HookCreate) =>
    fetchJSON<{ ok: boolean; event: string; command: string; approved: boolean }>(
      "/api/ops/hooks",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    ),
  deleteHook: (event: string, command: string) =>
    fetchJSON<{ ok: boolean }>("/api/ops/hooks", {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      // B-08: confirm-gated deletion; the ConfirmDialog already asked.
      body: JSON.stringify({ event, command, confirm: true }),
    }),
  getSystemStats: () => fetchJSON<SystemStats>("/api/system/stats"),

  // ── Admin: Curator ──────────────────────────────────────────────────
  getCurator: () => fetchJSON<CuratorStatus>("/api/curator"),
  setCuratorPaused: (paused: boolean) =>
    fetchJSON<{ ok: boolean; paused: boolean }>("/api/curator/paused", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paused }),
    }),
  runCurator: () =>
    fetchJSON<ActionResponse>("/api/curator/run", { method: "POST" }),

  // ── Admin: Portal ───────────────────────────────────────────────────
  getPortal: (profile = getManagementProfile(), signal?: AbortSignal) =>
    fetchJSON<PortalStatus>(appendProfileParam("/api/portal", profile), signal ? { signal } : undefined),

  // ── Admin: Diagnostics (backgrounded) ───────────────────────────────
  runPromptSize: () =>
    fetchJSON<ActionResponse>("/api/ops/prompt-size", { method: "POST" }),
  runDump: () => fetchJSON<ActionResponse>("/api/ops/dump", { method: "POST" }),
  runConfigMigrate: () =>
    fetchJSON<ActionResponse>("/api/ops/config-migrate", { method: "POST" }),
  runDebugShare: (opts?: { redact?: boolean; lines?: number }) =>
    fetchJSON<DebugShareResponse>("/api/ops/debug-share", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        redact: opts?.redact ?? true,
        lines: opts?.lines ?? 200,
      }),
    }),


  getCheckpoints: () => fetchJSON<CheckpointsResponse>("/api/ops/checkpoints"),
  pruneCheckpoints: () =>
    fetchJSON<ActionResponse>("/api/ops/checkpoints/prune", { method: "POST" }),

  // ── Admin: Skills hub ───────────────────────────────────────────────
  // ``profile`` scopes install/uninstall/update and the installed-state
  // annotations to that profile (omitted = the dashboard's own profile).
  installSkillFromHub: (
    identifier: string,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<SkillHubMutationResponse>("/api/skills/hub/install", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ identifier, profile: profile || undefined }),
        }),
      confirm,
    ),
  uninstallSkillFromHub: (
    name: string,
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<SkillHubMutationResponse>("/api/skills/hub/uninstall", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, profile: profile || undefined }),
        }),
      confirm,
    ),
  updateSkillsFromHub: (
    profile?: string,
    confirm?: (detail: string) => boolean | Promise<boolean>,
  ) =>
    runMutationWithConfirm(
      () =>
        fetchJSON<SkillHubMutationResponse>("/api/skills/hub/update", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ profile: profile || undefined }),
        }),
      confirm,
    ),
  searchSkillsHub: (q: string, source = "all", limit = 20, profile?: string, signal?: AbortSignal) =>
    fetchJSON<SkillHubSearchResponse>(
      `/api/skills/hub/search?q=${encodeURIComponent(q)}&source=${encodeURIComponent(source)}&limit=${limit}${profile ? `&profile=${encodeURIComponent(profile)}` : ""}`,
      signal ? { signal } : undefined,
    ),
  getSkillHubSources: (profile?: string) =>
    fetchJSON<SkillHubSourcesResponse>(
      `/api/skills/hub/sources${profileQuery(profile)}`,
    ),
  previewSkillFromHub: (identifier: string) =>
    fetchJSON<SkillHubPreview>(
      `/api/skills/hub/preview?identifier=${encodeURIComponent(identifier)}`,
    ),
  scanSkillFromHub: (identifier: string) =>
    fetchJSON<SkillHubScan>(
      `/api/skills/hub/scan?identifier=${encodeURIComponent(identifier)}`,
    ),
};

/** Identity payload returned by ``GET /api/auth/me`` (Phase 7).
 *
 * Returned by the dashboard's gated middleware when a valid session cookie
 * is attached. ``email`` and ``display_name`` are empty strings under the
 * Qubit Labs contract V1 (the access token has no email/name claims —
 * see Contract Anchor C4 in the plan). The AuthWidget surfaces a
 * truncated ``user_id`` instead.
 */
export interface AuthMeResponse {
  user_id: string;
  email: string;
  display_name: string;
  org_id: string;
  provider: string;
  expires_at: number;
}

export interface ActionResponse {
  archive?: string;
  name: string;
  ok: boolean;
  pid: number | null;
  error?: string;
  message?: string;
  uploaded_bytes?: number;
  update_command?: string;
  /** Op-specific payload (e.g. backup_create returns {path, bytes}). */
  result?: Record<string, unknown>;
  code?: string;
  detail?: string;
  state?: string;
}

/** GET /api/power — the shared power-control/policy status (classic dashboard
 *  and compat route read the same ``voicebridge.power`` latch). `control`
 *  carries the durable emergency-stop / global-disable state the SPA renders
 *  and mutates. */
export interface PowerControlStatus {
  state?: string;
  emergency_stop: boolean;
  global_disable: boolean;
  persisted?: boolean;
  max_concurrency?: number;
  active?: number;
  circuits?: Record<string, unknown>;
}

export interface PowerStatusResponse {
  state?: string;
  profile?: unknown;
  grant?: Record<string, unknown> | null;
  grant_health?: Record<string, unknown>;
  control?: PowerControlStatus;
  mcp?: Record<string, unknown>;
  detail?: string;
  code?: string;
}

export type PowerAction =
  | "emergency-stop"
  | "reset"
  | "disable"
  | "enable"
  | "reset-grant";

export interface PowerActionResponse {
  state?: string;
  health?: string;
  detail?: string;
  code?: string;
}

/** Gateway status for the selected profile and any service-control refusal. */
export interface GatewayStatusResponse {
  ok?: boolean;
  gateway?: { state?: string; gateways?: unknown[] };
  state?: string;
  supervision?: string;
  process?: {
    running?: boolean;
    pid?: number | null;
    state?: string;
    daemon_state?: string;
    service_unit?: string;
    detail?: string;
    shared?: boolean;
  };
}

export interface DebugShareResponse {
  ok: boolean;
  // label -> paste URL, e.g. { Report: "https://paste.rs/abc", "agent.log": "..." }
  urls: Record<string, string>;
  // "label: error" strings for optional full-log uploads that failed.
  failures: string[];
  redacted: boolean;
  auto_delete_seconds: number;
}

export interface SessionStoreStats {
  total: number;
  active_store: number;
  archived: number;
  messages: number;
  by_source: Record<string, number>;
}

export interface SessionImportResponse {
  ok: boolean;
  imported: number;
  skipped: number;
  detached: number;
  imported_ids: string[];
  skipped_ids: string[];
  errors: Array<Record<string, unknown>>;
}

export interface SkillHubResult {
  name: string;
  description: string;
  source: string;
  identifier: string;
  trust_level: string;
  repo: string | null;
  tags: string[];
}

/** Lock-entry summary for an already-installed hub skill (keyed by identifier). */
/** Result of a confirm-gated skills-hub install/uninstall/update. The compat
 *  handlers settle on the shared approval journal (staged 409 with a real
 *  ``confirmation_id``, then ``POST /api/ops/confirm``), so the resolved
 *  envelope is journal-shaped rather than an ``ActionResponse``. */
export interface SkillHubMutationResponse {
  ok?: boolean;
  state?: string;
  code?: string;
  detail?: string;
  /** Spawned background action name, when the backend ran one. Absent for the
   *  journal-settled local install path. */
  name?: string;
  receipt?: unknown;
  /** Local update-all result rows + human action log. */
  results?: Array<{
    name: string;
    status: string;
    detail?: string;
    installed_status?: string;
  }>;
  updated?: Array<Record<string, unknown>>;
  skipped?: Array<{ name: string; reason?: string; detail?: string }>;
  current?: number;
  action_log?: string[];
}

export interface SkillHubInstalledEntry {
  name: string | null;
  trust_level: string | null;
  scan_verdict: string | null;
}

export interface SkillHubSearchResponse {
  results: SkillHubResult[];
  /** source_id -> number of results returned by that source. */
  source_counts: Record<string, number>;
  /** source ids that didn't return within the parallel-search timeout. */
  timed_out: string[];
  /** identifier -> installed lock entry (for "already installed" badges). */
  installed: Record<string, SkillHubInstalledEntry>;
}

export interface SkillHubSource {
  id: string;
  label: string;
  /** GitHub only: whether the API is currently rate-limited. */
  rate_limited?: boolean;
  /** Centralized-index source only: whether the index loaded. */
  available?: boolean;
}

export interface SkillHubSourcesResponse {
  sources: SkillHubSource[];
  index_available: boolean;
  /** Featured/popular skills from the centralized index (zero extra API calls). */
  featured: SkillHubResult[];
  installed: Record<string, SkillHubInstalledEntry>;
}

export interface SkillHubPreview {
  name: string;
  description: string;
  source: string;
  identifier: string;
  trust_level: string;
  repo: string | null;
  tags: string[];
  /** Rendered SKILL.md content (the actual skill text). */
  skill_md: string;
  /** Relative paths of every file in the bundle. */
  files: string[];
}

export interface SkillHubScanFinding {
  severity: string;
  category: string;
  file: string;
  line: number;
  description: string;
}

export interface SkillHubScan {
  name: string;
  identifier: string;
  source: string;
  trust_level: string;
  /** "safe" | "caution" | "dangerous". */
  verdict: string;
  summary: string;
  /** Install-policy decision for this trust+verdict combo. */
  policy: "allow" | "ask" | "block";
  policy_reason: string;
  findings: SkillHubScanFinding[];
  severity_counts: Record<string, number>;
}

// ── Admin types ───────────────────────────────────────────────────────

export interface McpToolsFilter {
  include?: string[];
  exclude?: string[];
}

export interface McpServer {
  name: string;
  transport: "http" | "stdio" | "unknown";
  url: string | null;
  command: string | null;
  args: string[];
  env: Record<string, string>;
  auth: "header" | "oauth" | null;
  enabled: boolean;
  tools: McpToolsFilter | string[] | null;
  /** Live transport state. A configured server is not necessarily connected;
   *  `connected` is the honest runtime truth the TUI banner counts. */
  connected?: boolean;
  /** Backend status label (e.g. `configured-not-connected`). */
  status?: string;
  /** The server's declared tool allowlist (`MS.list_servers`). An empty list is
   *  honest — the record declares no tools. */
  capabilities?: string[];
  /** Whether the canonical store permits a client invocation right now. */
  invocable?: boolean;
  /** Typed reason when `invocable` is false (e.g. operator-required). */
  invocation_code?: string | null;
  /** Which store the row was read from (`qubit-registry`). */
  source?: string;
  /** Whether the registration can be changed through dashboard controls. */
  editable?: boolean;
  error?: string | null;
  /** The mount policy attached to the row (Qubit never auto-mounts). */
  policy?: string;
}

export interface McpCatalogEntry {
  name: string;
  description: string;
  source: string;
  transport: "http" | "stdio";
  auth_type: "api_key" | "oauth" | "none";
  required_env: Array<{ name: string; prompt: string; required: boolean }>;
  // Transport details — what actually connects (http) or runs (stdio).
  command: string | null;
  args: string[];
  url: string | null;
  // Git bootstrap (only set for entries that clone + build locally).
  install_url: string | null;
  install_ref: string | null;
  bootstrap: string[];
  // Default tool pre-selection (null = all tools pre-checked) + guidance text.
  default_enabled: string[] | null;
  post_install: string;
  needs_install: boolean;
  installed: boolean;
  enabled: boolean;
}

export interface McpCatalogDiagnostic {
  name: string;
  kind: string;
  message: string;
}


export type McpHttpAuth = "none" | "header" | "oauth";

export interface McpServerCreate {
  name: string;
  /** Canonical registry transport; omitted -> backend defaults to stdio. */
  transport?: "http" | "stdio";
  url?: string;
  command?: string;
  args?: string[];
  env?: Record<string, string>;
  auth?: McpHttpAuth;
  bearer_token?: string;
  env_values?: Record<string, string>;
}

export interface McpTestResult {
  ok: boolean;
  error?: string;
  tools: Array<{ name: string; description: string }>;
}

/** Result of a real, confirm-gated `POST /api/mcp/servers/{name}/invoke`.
 *  `state` is the canonical store's verdict (`OK`/`INVOCABLE` = success); the
 *  output is redacted by the client transport. */
export interface McpInvokeResult {
  ok: boolean;
  state?: string;
  code?: string;
  detail?: string;
  server?: string;
  tool?: string;
  result?: unknown;
  duration_ms?: number;
}

/** One drained MCP capability list (`GET /api/mcp/servers/{name}/resources|
 *  prompts|resource-templates`). Served verbatim from the canonical
 *  `voicebridge.mcp_servers` registry over the brokered client transport.
 *  `ok:false` is the honest typed disposition (unknown / gated / disabled /
 *  transport-failed server) — never a fabricated empty list. The list key
 *  varies by capability (`resources` | `prompts` | `resource_templates`, with
 *  `resourceTemplates` accepted as the wire alias); `result` carries the raw
 *  drained payload and `names` the server-reported names. */
export interface McpCapabilityResult {
  ok: boolean;
  server: string;
  capability: string;
  state?: string;
  connected?: boolean;
  invocable?: boolean;
  code?: string;
  detail?: string;
  operator_prerequisite?: string;
  qubit_counterpart?: string;
  authority?: string;
  count?: number;
  names?: string[] | null;
  resources?: Array<Record<string, unknown>>;
  prompts?: Array<Record<string, unknown>>;
  resource_templates?: Array<Record<string, unknown>>;
  /** Wire alias for `resource_templates` (accepted defensively). */
  resourceTemplates?: Array<Record<string, unknown>>;
  result?: Record<string, unknown> | null;
}

export interface McpOAuthFlow {
  flow_id: string;
  server_name: string;
  status: "starting" | "authorization_required" | "approved" | "error";
  authorization_url: string | null;
  error: string | null;
  tools?: Array<{ name: string; description: string }>;
}

export interface MessagingPlatformEnvVar {
  key: string;
  required: boolean;
  is_set: boolean;
  redacted_value: string | null;
  description: string;
  prompt: string;
  help: string;
  url: string | null;
  is_password: boolean;
  /** Comma-separated allowlist rendered one entry per ID (absent on older backends). */
  is_list?: boolean;
  /** Plain saved value, sent only for allowlists (they are IDs, not secrets). */
  value?: string | null;
  advanced: boolean;
}

export interface MessagingPlatform {
  id: string;
  name: string;
  description: string;
  docs_url: string;
  enabled: boolean;
  configured: boolean;
  gateway_running: boolean;
  /**
   * "connected" | "disabled" | "not_configured" | "pending_restart" |
   * "gateway_stopped" | "startup_failed" | "disconnected" | "fatal" | string
   */
  state: string;
  error_code: string | null;
  error_message: string | null;
  updated_at: string | null;
  home_channel: { platform: string; chat_id: string; name: string; thread_id?: string } | null;
  whatsapp_setup?: {
    mode?: string;
    allowed_users_set?: boolean;
    allowed_users?: string;
    home_channel_set?: boolean;
  } | null;
  env_vars: MessagingPlatformEnvVar[];
}

/** A curated-catalog messaging platform the profile does not have yet. */
export interface CatalogMessagingPlatform {
  name: string;
  title: string;
  badge: "official" | "verified";
  summary: string;
  /** The catalog's "Disclosure" sentence, "" when it has none. */
  disclosure: string;
  /** "" when a pick can install it, else a reason code ("lazy_installs_off"). */
  blocked: string;
  /** English sentence for ``blocked``, "" when not blocked. */
  blocked_reason: string;
  /** The one command that installs it into this profile. */
  install_command: string;
}

export interface MessagingPlatformsResponse {
  /** Digest of what this list shows; `GET /api/messaging/platforms/signature` moves with it. Absent on older backends. */
  signature?: string;
  env_path: string;
  gateway_start_command: string;
  platforms: MessagingPlatform[];
  /** Absent on older backends. */
  available?: CatalogMessagingPlatform[];
}

export type MessagingCatalogInstallResult =
  | { ok: true; plugin_name: string; platforms: string[]; warnings: string[] }
  | { ok: false; error: string; install_command: string };

export interface ConfigDraft {
  config: Record<string, unknown>;
  field_versions: Record<string, string>;
  missing_version: string;
}

export interface ConfigIssue {
  severity: string;
  message: string;
  hint: string;
}

export interface ConfigIssuesResponse {
  issues: ConfigIssue[];
}

export interface ConfigEffectiveResponse {
  ok: boolean;
  verdict: "active" | "stale" | "unknown";
  newest_config_write: string | null;
  services: Record<
    string,
    { state: string; running: boolean | null; boot: string | null }
  >;
  detail: string;
}

export interface MessagingPlatformUpdate {
  enabled?: boolean;
  env?: Record<string, string>;
  clear_env?: string[];
}

export interface MessagingPlatformTestResult {
  ok: boolean;
  state: string;
  message: string;
}

export interface PairingUser {
  platform: string;
  user_id: string;
  user_name?: string;
  request_id?: string;
  age_minutes?: number;
}

export interface PairingResponse {
  pending: PairingUser[];
  approved: PairingUser[];
}

export type WebhookSignature = "generic" | "github" | "gitlab" | "linear";

export interface WebhookRoute {
  name: string;
  description: string;
  events: string[];
  deliver: string;
  deliver_only: boolean;
  prompt: string;
  skills: string[];
  created_at: number | null;
  url: string;
  secret_set: boolean;
  enabled: boolean;
  /** Signature scheme the route accepts; null on legacy unpinned records. */
  signature?: WebhookSignature | null;
}

export interface WebhooksResponse {
  enabled: boolean;
  base_url: string;
  subscriptions: WebhookRoute[];
}

export interface WebhookEnableResponse {
  ok: boolean;
  platform: "webhook";
  enabled: true;
  needs_restart: boolean;
  restart_started?: boolean;
  restart_action?: string;
  restart_pid?: number | null;
  restart_error?: string;
}

export interface WebhookCreate {
  /** Subscription id — must match ``^[a-z0-9][a-z0-9_.-]{0,63}$``. */
  name: string;
  /** Outbound delivery URL (loopback http(s) or an allowlisted https host). */
  url: string;
  /** Event names; at least one is required by the canonical store. */
  events: string[];
  /** Signing-secret reference: ``env:VAR`` or ``file:PATH`` (never a value). */
  secret_ref: string;
  /** Signature scheme pin (new routes default to timestamp-bound generic). */
  signature?: WebhookSignature;
}

/** Redacted delivery receipt (``webhooks.deliveries``). The payload is never
 *  retained; only the verdict/status/error are. */
export interface WebhookDelivery {
  subscription?: string;
  event?: string;
  verdict?: string;
  status?: number | null;
  error?: string | null;
  ts?: string;
  [key: string]: unknown;
}

export interface WebhookDeliveriesResponse {
  ok: boolean;
  state?: string;
  deliveries: WebhookDelivery[];
  count: number;
  subscription: string | null;
}

/** Result of a real signed test/retry delivery (``webhooks.test_delivery`` /
 *  ``retry_delivery``). `verdict` is the honest outcome — `DELIVERED` or
 *  `FAILED` — never fabricated. */
export interface WebhookDeliveryResult {
  ok: boolean;
  state?: string;
  mode?: string;
  delivered?: boolean;
  verdict?: string;
  http_status?: number | null;
  error?: string | null;
  subscription?: string;
  event?: string;
  timestamp?: string;
  note?: string;
  retried_after_ts?: string;
}

/** Result of a confirmed signing-secret rotation. The new value is written to a
 *  Qubit-owned ``file:`` reference and never returned — only the kind. */
export interface WebhookRotateResponse {
  ok: boolean;
  state?: string;
  subscription?: WebhookRoute;
  reference_kind?: string;
  rotated_at?: string;
  note?: string;
}

export interface CredentialPoolEntry {
  index: number;
  id: string | null;
  label: string | null;
  auth_type: string | null;
  source: string | null;
  priority: number;
  last_status: string | null;
  request_count: number;
  token_preview: string;
  has_refresh: boolean;
}

export interface CredentialPoolProvider {
  provider: string;
  entries: CredentialPoolEntry[];
}

export interface MemoryProviderInfo {
  name: string;
  description: string;
  available: boolean;
  configured: boolean;
  status: "ready" | "needs_config" | "unavailable" | "missing";
  setup?: MemoryProviderSetupInfo;
}

export interface MemoryStatus {
  active: string;
  providers: MemoryProviderInfo[];
  builtin_files: { memory: number; user: number };
}

export interface MemoryProviderExternalDependency {
  name: string;
  install: string;
  check: string;
}

export interface MemoryProviderSetupInfo {
  pip_dependencies: string[];
  python_dependencies_declared?: boolean;
  external_dependencies: MemoryProviderExternalDependency[];
  required_env: string[];
  dependencies_installed: boolean;
}

export interface MemoryProviderSetupResult {
  kind: string;
  name: string;
  status: string;
  command: string;
  returncode: number | null;
  stdout: string;
  stderr: string;
}

export interface MemoryProviderSetupResponse {
  ok: boolean;
  provider: string;
  results: MemoryProviderSetupResult[];
  status?: MemoryProviderInfo | null;
}

export interface MemoryProviderFieldOption {
  value: string;
  label: string;
  description?: string;
}

export interface MemoryProviderField {
  key: string;
  label: string;
  kind: "text" | "secret" | "select" | "boolean" | "integer" | "number";
  description: string;
  placeholder: string;
  required: boolean;
  value: string | boolean | number;
  is_set: boolean;
  options: MemoryProviderFieldOption[];
  url: string;
  minimum?: number | null;
  maximum?: number | null;
  step?: number | null;
  when?: Record<string, string | boolean | number> | null;
}

export interface MemoryProviderConfig {
  name: string;
  label: string;
  fields: MemoryProviderField[];
  setup?: MemoryProviderSetupInfo;
}

export interface HookEntry {
  event: string;
  matcher: string | null;
  command: string | null;
  timeout: number | null;
  allowed: boolean;
  approved_at?: string | null;
  executable?: boolean;
}

export interface HooksResponse {
  hooks: HookEntry[];
  valid_events: string[];
}

export interface HookCreate {
  event: string;
  command: string;
  matcher?: string;
  timeout?: number;
  approve?: boolean;
}

export interface UpdateCheckResponse {
  state?: string;
  code?: string;
  detail?: string;
  install_method: string;
  current_version: string;
  // commits behind: >=1 known count, 0 up to date, -1 behind by unknown
  // count (nix/pypi), or null when the check could not run.
  behind: number | null;
  update_available: boolean;
  can_apply: boolean;
  update_command: string;
  message: string | null;
  remote?: string | null;
  branch?: string | null;
  remote_branch_found?: boolean | null;
}

export interface SystemStats {
  os: string;
  os_release: string;
  os_version: string;
  platform: string;
  arch: string;
  hostname: string;
  python_version: string;
  python_impl: string;
  qubit_version: string;
  cpu_count: number | null;
  psutil: boolean;
  cpu_percent?: number;
  load_avg?: number[];
  uptime_seconds?: number;
  memory?: { total: number; available: number; used: number; percent: number };
  disk?: { total: number; used: number; free: number; percent: number };
  process?: { pid: number; rss: number; create_time: number; num_threads: number };
}

export interface CuratorStatus {
  enabled: boolean;
  paused: boolean;
  interval_hours: number | null;
  last_run_at: number | string | null;
  min_idle_hours: number | null;
  stale_after_days: number | null;
  archive_after_days: number | null;
}

export interface PortalFeature {
  label: string;
  state: string;
}

export interface PortalStatus {
  logged_in: boolean;
  portal_url: string | null;
  inference_url: string | null;
  provider: string;
  subscription_url: string;
  features: PortalFeature[];
}

export interface CheckpointSession {
  session: string;
  files: number;
  bytes: number;
}

export interface CheckpointsResponse {
  sessions: CheckpointSession[];
  total_bytes: number;
}

/** Per-call overrides for {@link fetchJSON}. */
interface FetchJSONOptions {
  /** When true, a 401 response is surfaced as a normal thrown error rather
   *  than triggering the loopback stale-token page reload. Use for probes
   *  whose 401 is an expected signal (e.g. /api/auth/me in non-gated mode)
   *  rather than evidence of a rotated session token. */
  allowUnauthorized?: boolean;
}

export interface ActionStatusResponse {
  exit_code: number | null;
  lines: string[];
  name: string;
  pid: number | null;
  running: boolean;
}

export interface PlatformStatus {
  error_code?: string;
  error_message?: string;
  state: string;
  updated_at: string;
}

export interface SharedMetricsConsent {
  enabled: boolean;
  send: boolean;
  decided: boolean;
  managed: boolean;
}

export interface StatusResponse {
  active_sessions: number;
  /** Phase 7: ``true`` when the dashboard's OAuth gate is engaged
   * (public bind, no ``--insecure``). Read alongside ``auth_providers``
   * to render a "gated / loopback" badge. */
  auth_required?: boolean;
  /** Phase 7: registered ``DashboardAuthProvider`` names (e.g. ``["nous"]``).
   * Empty in loopback mode; empty + ``auth_required=true`` is a
   * fail-closed state (the dashboard will refuse to bind). */
  auth_providers?: string[];
  /** Supported dashboard auth flows for the client to choose from. In gated
   * mode always includes ``"cookie"``; includes ``"native_pkce"`` when any
   * interactive session provider is registered (OAuth providers broker the
   * IDP redirect; password providers complete at /login in the system
   * browser), signalling that the desktop can use the RFC 8252
   * system-browser + loopback + PKCE flow (no embedded webview, no session
   * cookies). Absent / missing ``"native_pkce"`` ⇒ an older gateway ⇒ the
   * desktop falls back to the embedded-webview flow. */
  auth_flows?: string[];
  /** False when the dashboard is running in a hosted/managed layout where
   * updates are handled by the outer launcher instead of ``qubit update``. */
  can_update_qubit?: boolean;
  config_path: string;
  config_version: number;
  env_path: string;
  gateway_exit_reason: string | null;
  gateway_health_url: string | null;
  gateway_pid: number | null;
  gateway_platforms: Record<string, PlatformStatus>;
  gateway_running: boolean;
  /** Every profile the gateway process serves when the managed profile is carried by the
   * shared multiplexer (e.g. ["default", "alpha", "beta"]); null/absent for a standalone
   * gateway or an older backend. Ported from the pinned upstream `StatusResponse`. */
  gateway_shared_with?: string[] | null;
  /** Set when the gateway came up standalone on a boot guard (the configured
   * ``gateway.multiplex_profiles`` refused): the other profiles' bots are silent until
   * ``qubit gateway migrate --multiplex`` runs. null/absent when it multiplexes or only one
   * profile is installed. Ported from the pinned upstream `StatusResponse`. */
  multiplex_standalone_reason?: string | null;
  /** Every profile installed on this host (multiplex or not). */
  profiles?: string[];
  gateway_state: string | null;
  gateway_updated_at: string | null;
  qubit_home: string;
  latest_config_version: number;
  /** NS-656: memory-pressure rollup from the gateway heartbeat +
   * lifecycle ledger. Absent on older gateways. */
  memory?: MemoryPressureStatus;
  /** NS-656: disk-usage rollup for the QUBIT_HOME volume. Absent on
   * older gateways. */
  disk?: DiskPressureStatus;
  release_date: string;
  version: string;
}

/** NS-656: coarse memory telemetry served by /api/status. */
export interface MemoryPressureStatus {
  pressure: "ok" | "elevated" | "critical" | "unknown";
  gateway_rss_mb?: number | null;
  system_total_mb?: number | null;
  system_available_mb?: number | null;
  swap_used_mb?: number | null;
  sampled_at?: string | null;
  /** Previous gateway life died without running any exit path. */
  last_boot_unclean?: boolean;
  /** ...and its final heartbeat showed near-exhausted memory. Heuristic —
   * strong evidence of an OOM kill, not proof the kernel OOM killer acted. */
  last_boot_suspected_oom?: boolean;
  /** Identity of the current gateway life (sentinel started_at). Changes on
   * every restart; keys per-incident banner dismissal. */
  boot_id?: string | null;
}

/** NS-656: coarse disk telemetry served by /api/status. Live statvfs
 * sample of the QUBIT_HOME volume — no staleness dimension, so no
 * sampled_at. */
export interface DiskPressureStatus {
  pressure: "ok" | "elevated" | "critical" | "unknown";
  total_mb?: number | null;
  free_mb?: number | null;
  used_percent?: number | null;
}

export interface ChatWorkspaceProject {
  id: string;
  slug: string;
  name: string;
  primary_path: string | null;
  archived: boolean;
  folders: Array<{ path: string; label: string | null; is_primary: boolean }>;
}

export interface ChatWorkspaceRepo {
  root: string;
  label: string;
  sessions: number;
  last_active: number;
}

export interface ChatWorkspacesResponse {
  projects: ChatWorkspaceProject[];
  repos: ChatWorkspaceRepo[];
  /** Where a fresh chat lands when no workspace is picked. */
  default_cwd: string;
  home: string;
  scan_enabled: boolean;
}

export interface SessionInfo {
  id: string;
  source: string | null;
  model: string | null;
  title: string | null;
  started_at: number;
  ended_at: number | null;
  last_active: number;
  is_active: boolean;
  message_count: number;
  tool_call_count: number;
  input_tokens: number;
  output_tokens: number;
  preview: string | null;
  parent_session_id?: string | null;
  /** Archived rows still appear in the list (the store keeps them); the UI
   *  renders a Restore control via the native chat-session store. */
  archived?: boolean;
  /** Owning profile stamped by the list/detail endpoints (the store the row
   * was read from). Absent on search-endpoint rows, which carry no stamp. */
  profile?: string;
}

export interface SessionLatestDescendantResponse {
  requested_session_id: string;
  session_id: string;
  path: string[];
  changed: boolean;
}

export interface PaginatedSessions {
  sessions: SessionInfo[];
  total: number;
  limit: number;
  offset: number;
}

/**
 * One row of the Qubit-native chat-session store
 * (`GET /api/qubit/chat/sessions`, `voicebridge.chat_transport`). This is the
 * authority for `/chat` — distinct from the receipts `GET /api/sessions`
 * store used by the Sessions page.
 */
export interface ChatTerminalModelResponse {
  ok: boolean;
  session?: ChatStoreSession;
  confirm_required?: boolean;
  confirm_message?: string;
  terminal_model_request?: {
    id: string;
    model: string;
    provider: string;
    state: "queued" | "applied" | "failed" | "confirmation_required" | "context_refused";
  } | null;
}

export interface ChatStoreSession {
  id: string;
  source?: string | null;
  model?: string | null;
  provider?: string;
  title?: string | null;
  name?: string | null;
  archived?: boolean;
  started_at?: number;
  ended_at?: number | null;
  last_active?: number;
  is_active?: boolean;
  message_count?: number;
  preview?: string | null;
}

export interface ChatStoreSessionsResponse {
  sessions: ChatStoreSession[];
  total: number;
  limit: number;
  offset: number;
  state?: string;
  code?: string | null;
  source?: string;
}

export interface ChatStoreMessage {
  role: string;
  content: string;
  timestamp?: number;
  meta?: Record<string, unknown>;
}

export interface ChatSlashCommand {
  name: string;
  description: string;
  source: string;
}

export interface ChatSlashCommandsResponse {
  ok?: boolean;
  commands: ChatSlashCommand[];
  total: number;
  sources: Record<string, string>;
}

export interface ChatStoreMessagesResponse {
  session_id: string;
  messages: ChatStoreMessage[];
  total: number;
}

export interface InterruptedTurn {
  prompt: string;
  attempts: number;
  started_at: number;
  auto_continue?: boolean;
}

/**
 * Bounded "awaiting confirmation" signal: the session has a live staged action
 * that needs an explicit yes/no. Emitted on turn events (`done`/`progress`/…)
 * and, when the backend exposes it, on session load so the banner can be
 * restored after a reload. Shape is intentionally small; never carries the
 * staged payload itself.
 */
export interface PendingConfirmation {
  action_summary?: string;
  staged_ms?: number;
}

export type ProfileChatApprovalChoice = "once" | "deny";

export interface ProfileChatApproval {
  prompt_id: string;
  execution_generation: number;
  command: string;
  description: string;
  choices: ProfileChatApprovalChoice[];
}

export interface ChatStoreSessionResponse {
  session: ChatStoreSession;
  messages: ChatStoreMessage[];
  message_count?: number;
  /** Per-session preferences from the session `model_config` metadata
   * (e.g. `reasoning`). */
  meta?: Record<string, unknown>;
  /** A turn cut short by a process death (backend restart). Present only while
   * the marker survives, so the client can offer to resume it. */
  interrupted_turn?: InterruptedTurn | null;
  /** A live staged action awaiting the operator's yes/no. Best-effort: absent
   * when the backend has no staged confirmation for this session. */
  pending_confirmation?: PendingConfirmation | null;
}

export interface ChatStoreCreateResponse {
  session: ChatStoreSession;
  messages?: ChatStoreMessage[];
}

export interface ChatDraftEntry {
  id?: string | number;
  session_id: string;
  path: string;
  bytes: number;
  sha256?: string;
  base_sha256?: string;
  actor?: string;
  created_at?: number;
  updated_at?: number;
  content?: string;
}

export interface ChatDraftsResponse {
  state?: string;
  session_id?: string;
  drafts?: ChatDraftEntry[];
  total?: number;
}

export interface ChatCommentEntry {
  id?: string | number;
  session_id: string;
  body: string;
  author?: string;
  target?: string;
  at?: number;
  meta?: Record<string, unknown>;
}

export interface ChatCommentsResponse {
  state?: string;
  session_id?: string;
  comments?: ChatCommentEntry[];
  total?: number;
}

export interface ChatCiEntry {
  id?: string | number;
  session_id: string;
  check: string;
  status: string;
  detail?: string;
  url?: string;
  ref?: string;
  at?: number;
  meta?: Record<string, unknown>;
}

export interface ChatCiResponse {
  state?: string;
  session_id?: string;
  ci?: ChatCiEntry[];
  total?: number;
}

/**
 * Outcome of `POST /api/qubit/chat/image` (`h_chat_image`): the canonical
 * vision description plus the agent turn it submitted on the session. `reply`
 * is the agent's answer (what the transcript shows); the user message and reply
 * are persisted server-side.
 */
export interface ChatImageTurnResponse {
  ok?: boolean;
  reply?: string;
  description?: string;
  vision_model?: string;
  session?: string;
  session_id?: string;
  elapsed_ms?: number;
  message?: ChatStoreMessage;
  message_count?: number;
  receipt?: { model?: string; runtime?: string; path?: string; route?: string };
  authority?: string;
}

/** Parsed SSE frame from `POST /api/qubit/chat/stream`. */
export interface ChatStreamEvent {
  event: string;
  text?: string;
  reply?: string;
  code?: string;
  detail?: string;
  /** Wave C build-task key (`progress` frames + task `done` receipts). */
  task?: string;
  /** Wave C build-task status (`working` | `done`). */
  status?: string;
  /** Wave C branch route (`web` | `local` | `registry` | `task` | …). */
  route?: string;
  /** Wave C web-branch source URLs (done receipt). */
  sources?: string[];
  /** Concise spoken/summary form of a build-task report (done frame). */
  summary?: string;
  session_id?: string;
  session?: string;
  elapsed_ms?: number;
  message?: ChatStoreMessage;
  message_count?: number;
  /** Bounded signal that the session has a live staged action awaiting an
   * explicit yes/no. Present on turn events while it is staged. */
  pending_confirmation?: PendingConfirmation;
  receipt?: {
    model?: string;
    runtime?: string;
    path?: string;
    route?: string;
    task?: string;
    sources?: string[];
    reasoning_applied?: { level?: string; max_tokens?: number | null };
    /**
     * The turn's provider usage. The backend attaches this on the `done`
     * frame (`voicebridge/chat_transport.py:4294-4302`, `:5307-5315`).
     * `prompt_tokens` is THIS prompt's size — the only honest input to a
     * context-window percentage (see `components/chat/ContextRing`).
     */
    usage?: {
      provider?: string;
      model?: string;
      identity?: string;
      prompt_tokens?: number;
      context_tokens?: number;
      completion_tokens?: number;
      reasoning_tokens?: number;
      decode_tps?: number;
      first_text_ms?: number;
      latency_ms?: number;
      cost_usd_est?: number;
      fallback?: boolean;
      fallback_reason?: string | null;
    };
  };
}

export interface ChatStreamHandlers {
  onStart?: (event: ChatStreamEvent) => void;
  onThinking?: (text: string) => void;
  onDelta?: (text: string, event: ChatStreamEvent) => void;
  /** Wave C build-task progress (`progress` frames share the SSE reader). */
  onProgress?: (event: ChatStreamEvent) => void;
  onDone?: (event: ChatStreamEvent) => void;
  onError?: (event: ChatStreamEvent) => void;
  onCancelled?: (event: ChatStreamEvent) => void;
}

function parseSseFrame(frame: string): ChatStreamEvent | null {
  const dataLines: string[] = [];
  for (const rawLine of frame.split("\n")) {
    const line = rawLine.trimEnd();
    if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }
  if (!dataLines.length) return null;
  try {
    return JSON.parse(dataLines.join("\n")) as ChatStreamEvent;
  } catch {
    return null;
  }
}

/**
 * Stream one persisted agent turn over the Qubit SSE transport
 * (`POST /api/qubit/chat/stream`). The same `voicebridge.chat_transport`
 * module backs the non-streaming turn and CLI/voice; it persists the user
 * message and the final reply into the chat-session store, so a reload
 * restores the transcript. Nothing is fabricated on model failure — a typed
 * `error` event is surfaced instead.
 */
/** Reasoning levels the `/qubit-chat` selector offers (budgets in tokens). */
export const CHAT_REASONING_LEVELS = [
  { id: "none", budget: 64 },
  { id: "minimal", budget: 128 },
  { id: "low", budget: 256 },
  { id: "medium", budget: 512 },
  { id: "high", budget: 1024 },
  { id: "max", budget: 2048 },
] as const;

export async function streamChatTurn(
  body: {
    quick?: boolean;
    show_thinking?: boolean;
    text: string;
    session?: string;
    model?: string;
    reasoning?: string;
    profile?: string;
    submission_id?: string;
    retry_of?: string;
    image_data_url?: string | string[];
    provider?: string;
  },
  handlers: ChatStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const res = await authedFetch("/api/qubit/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`${res.status}: ${text}`);
  }
  const reader = res.body?.getReader();
  if (!reader) throw new Error("STREAM_UNSUPPORTED: no response body");
  const decoder = new TextDecoder();
  const interrupted = "[CHAT_ADMISSION_UNCONFIRMED] Reload the chat before sending again.";
  let settled = false;
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read().catch((cause: unknown) => {
      if (signal?.aborted) throw cause;
      if (settled) return { done: true, value: undefined } as const;
      throw new Error(interrupted, { cause });
    });
    if (done) {
      if (!settled && !signal?.aborted) throw new Error(interrupted);
      return;
    }
    buffer += decoder.decode(value, { stream: true });
    let idx = buffer.indexOf("\n\n");
    while (idx >= 0) {
      const frame = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const event = parseSseFrame(frame);
      if (event) {
        switch (event.event) {
          case "start":
            handlers.onStart?.(event);
            break;
          case "thinking":
            handlers.onThinking?.(event.text ?? "");
            break;
          case "delta":
            handlers.onDelta?.(event.text ?? "", event);
            break;
          case "progress":
            handlers.onProgress?.(event);
            break;
          case "done":
            settled = true;
            handlers.onDone?.(event);
            break;
          case "cancelled":
            settled = true;
            handlers.onCancelled?.(event);
            break;
          case "error":
            settled = true;
            handlers.onError?.(event);
            break;
          default:
            break;
        }
      }
      idx = buffer.indexOf("\n\n");
    }
  }
}

export interface EnvVarInfo {
  revision?: string;
  is_set: boolean;
  redacted_value: string | null;
  description: string;
  url: string | null;
  category: string;
  is_password: boolean;
  tools: string[];
  advanced: boolean;
  /** True when this var is a messaging-platform credential owned by the Channels page. */
  channel_managed?: boolean;
  /** True when this key is set in .env but not in any catalog (user-added custom key). */
  custom?: boolean;
}

export interface TelegramOnboardingStartResponse {
  pairing_id: string;
  suggested_username: string;
  deep_link: string;
  qr_payload: string;
  expires_at: string;
}

export type TelegramOnboardingStatusResponse =
  | { status: "waiting"; expires_at: string }
  | {
      status: "ready";
      bot_username: string;
      owner_user_id?: string;
      expires_at: string;
    };

export interface TelegramOnboardingApplyResponse {
  ok: boolean;
  platform: "telegram";
  bot_username?: string;
  needs_restart: boolean;
  restart_started?: boolean;
  restart_action?: string;
  restart_pid?: number | null;
  restart_error?: string;
}

export interface WhatsAppOnboardingStartResponse {
  pairing_id: string;
  status:
    | "starting"
    | "installing"
    | "waiting"
    | "connected"
    | "error"
    | "expired"
    | "cancelled";
  qr_payload?: string | null;
  expires_at: string;
  mode: "bot" | "self-chat";
  allowed_users: string;
  account_id?: string | null;
  account_name?: string | null;
  account_phone?: string | null;
  error?: string | null;
}

export type WhatsAppOnboardingStatusResponse = WhatsAppOnboardingStartResponse;

export interface WhatsAppOnboardingApplyResponse {
  ok: boolean;
  platform: "whatsapp";
  needs_restart: boolean;
  restart_started?: boolean;
  restart_action?: string;
  restart_pid?: number | null;
  restart_error?: string;
}

export interface SessionMessageToolCall {
  id: string;
  function: { name: string; arguments: string };
}

/**
 * Extra per-message fields the Qubit chat-session store nests under ``meta``
 * (``voicebridge/qubit_session_store._msg``): the assistant tool calls, the
 * tool-row name/id, and the assistant chain-of-thought. The compat
 * ``/api/sessions/{id}/messages`` endpoint serves them unchanged, so the
 * dashboard maps them to the top-level shape it renders (never drops them).
 */
export interface SessionMessageMeta {
  tool_calls?: SessionMessageToolCall[];
  tool_name?: string;
  tool_call_id?: string;
  reasoning?: string | null;
  reasoning_content?: string | null;
  [key: string]: unknown;
}

export interface SessionMessage {
  role: "user" | "assistant" | "system" | "tool";
  content: string | null;
  tool_calls?: SessionMessageToolCall[];
  tool_name?: string;
  tool_call_id?: string;
  timestamp?: number;
  meta?: SessionMessageMeta | null;
  /** Assistant reasoning mapped from ``meta.reasoning``/``reasoning_content``. */
  reasoning?: string | null;
}

/**
 * Flatten the Qubit-nested ``meta`` fields onto the top-level message shape
 * the transcript renders. The backend stores ``tool_calls``/``tool_name``/
 * ``reasoning`` under ``meta`` (a wire-shape mismatch with the reference, which
 * carries them at top level); mapping here keeps both shapes working.
 */
export function normalizeSessionMessage(msg: SessionMessage): SessionMessage {
  const meta =
    msg.meta && typeof msg.meta === "object"
      ? (msg.meta as SessionMessageMeta)
      : null;
  if (!meta) return msg;
  const toolCalls =
    msg.tool_calls ??
    (Array.isArray(meta.tool_calls) ? meta.tool_calls : undefined);
  const toolName =
    msg.tool_name ??
    (typeof meta.tool_name === "string" ? meta.tool_name : undefined);
  const toolCallId =
    msg.tool_call_id ??
    (typeof meta.tool_call_id === "string" ? meta.tool_call_id : undefined);
  const rawReasoning =
    msg.reasoning ?? meta.reasoning ?? meta.reasoning_content ?? null;
  const reasoning =
    typeof rawReasoning === "string" && rawReasoning.trim().length > 0
      ? rawReasoning
      : (msg.reasoning ?? null);
  return {
    ...msg,
    tool_calls: toolCalls,
    tool_name: toolName,
    tool_call_id: toolCallId,
    reasoning,
  };
}

export interface SessionMessagesResponse {
  session_id: string;
  messages: SessionMessage[];
  pagination?: {
    limit: number;
    offset: number;
    order: "latest" | "oldest";
    returned: number;
  };
}

export interface LogsResponse {
  file: string;
  lines: string[];
}

export interface ManagedFileEntry {
  name: string;
  path: string;
  is_directory: boolean;
  size: number | null;
  mtime: number;
  mime_type: string | null;
}

export interface ManagedFilesResponse {
  root: string | null;
  path: string;
  parent: string | null;
  locked_root: string | null;
  can_change_path: boolean;
  entries: ManagedFileEntry[];
  /** Honest reason the listing is empty (e.g. no approved project folder). */
  detail?: string;
}

export interface ManagedFileReadResponse {
  name: string;
  path: string;
  size: number;
  mime_type: string;
  data_url: string;
  root: string | null;
  locked_root: string | null;
  can_change_path: boolean;
}

export interface ManagedFileWriteResponse {
  ok: boolean;
  path: string;
  entry?: ManagedFileEntry;
  root?: string | null;
  locked_root?: string | null;
  can_change_path?: boolean;
  /** Present on a broker-confirmed write (state/receipt). */
  state?: string;
  receipt?: Record<string, unknown>;
  qubit_counterpart?: string;
}

export interface AnalyticsDailyEntry {
  day: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  reasoning_tokens: number;
  estimated_cost: number;
  actual_cost: number;
  sessions: number;
  api_calls: number;
}

export interface AnalyticsModelEntry {
  model: string;
  input_tokens: number;
  output_tokens: number;
  estimated_cost: number;
  sessions: number;
  api_calls: number;
}

export interface AnalyticsSkillEntry {
  skill: string;
  view_count: number;
  manage_count: number;
  total_count: number;
  percentage: number;
  last_used_at: number | null;
}

export interface AnalyticsSkillsSummary {
  total_skill_loads: number;
  total_skill_edits: number;
  total_skill_actions: number;
  distinct_skills_used: number;
}

export interface AnalyticsResponse {
  daily: AnalyticsDailyEntry[];
  by_model: AnalyticsModelEntry[];
  totals: {
    total_input: number;
    total_output: number;
    total_cache_read: number;
    total_reasoning: number;
    total_estimated_cost: number;
    total_actual_cost: number;
    total_sessions: number;
    total_api_calls: number;
  };
  skills: {
    summary: AnalyticsSkillsSummary;
    top_skills: AnalyticsSkillEntry[];
  };
}

export interface ActiveProfileInfo {
  active: string;
  current: string;
}

/** A profile whose delete did not finish: hidden from the list, files remain. */
export interface UnfinishedProfileDelete {
  message: string;
  name: string;
  path?: string;
}

export interface ProfilesResponse {
  profiles: ProfileInfo[];
  unfinished_deletes?: UnfinishedProfileDelete[];
}

export interface ProfileExportDownloadResponse {
  ok: boolean;
  filename: string;
  media_type: string;
  size: number;
  sha256: string;
  content_base64: string;
}

export interface ProfileDescribeAutoResult {
  ok: boolean;
  reason: string;
  description: string | null;
  description_auto: boolean;
}

/** ``_profile_field`` (description/SOUL) response: the stored field record,
 *  never a fabricated description shape. */
export interface ProfileFieldResponse {
  ok: boolean;
  field?: {
    key?: string;
    value?: string;
    trust?: string;
    updated_at?: string;
  };
}

export interface ProfileInfo {
  name: string;
  path: string;
  is_default: boolean;
  model: string | null;
  provider: string | null;
  has_env: boolean;
  skill_count: number;
  gateway_running: boolean;
  description: string;
  description_auto: boolean;
  display_name?: string;
  distribution_name: string | null;
  distribution_version: string | null;
  distribution_source: string | null;
  has_alias: boolean;
}

export interface ModelsAnalyticsModelEntry {
  model: string;
  provider: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  reasoning_tokens: number;
  estimated_cost: number;
  actual_cost: number;
  sessions: number;
  api_calls: number;
  tool_calls: number;
  last_used_at: number;
  avg_tokens_per_session: number;
  capabilities: {
    supports_tools?: boolean;
    supports_vision?: boolean;
    supports_reasoning?: boolean;
    context_window?: number;
    max_output_tokens?: number;
    model_family?: string;
  };
}

export interface ModelsAnalyticsResponse {
  models: ModelsAnalyticsModelEntry[];
  totals: {
    distinct_models: number;
    total_input: number;
    total_output: number;
    total_cache_read: number;
    total_reasoning: number;
    total_estimated_cost: number;
    total_actual_cost: number;
    total_sessions: number;
    total_api_calls: number;
  };
  period_days: number;
}

export interface CronJobRepeat {
  times: number | null;
  completed?: number;
}

export interface CronJobMutation {
  name?: string;
  prompt?: string;
  schedule?: string;
  /** Qubit compat schedule expression (``cron_create``/``cron_update`` read
   *  ``when``); the editor's display string is mapped onto it in api.ts. */
  when?: string;
  deliver?: string;
  skills?: string[];
  provider?: string | null;
  model?: string | null;
  base_url?: string | null;
  script?: string | null;
  no_agent?: boolean;
  context_from?: string[] | null;
  enabled_toolsets?: string[] | null;
  workdir?: string | null;
  /** Finite repeat count (runs N times then completes; null = unlimited).
   *  Accepted as a scalar int or the user-facing strings the CLI takes
   *  ('forever'/'once'/'3'); normalized server-side in cron.jobs. */
  repeat?: number | string | null;
}

export interface CronJob {
  id: string;
  profile?: string | null;
  profile_name?: string | null;
  qubit_home?: string | null;
  is_default_profile?: boolean;
  name?: string | null;
  prompt?: string | null;
  script?: string | null;
  skills?: string[] | null;
  schedule?: { kind?: string; expr?: string; run_at?: string; display?: string };
  schedule_display?: string | null;
  repeat?: CronJobRepeat | null;
  enabled: boolean;
  state?: string | null;
  deliver?: string | null;
  model?: string | null;
  provider?: string | null;
  base_url?: string | null;
  no_agent?: boolean | null;
  context_from?: string[] | string | null;
  enabled_toolsets?: string[] | null;
  workdir?: string | null;
  /** Epoch seconds (Qubit `_cron_shape`), epoch ms, or ISO — normalize with
   *  `formatCronTime` (never `new Date(value)` directly). */
  last_run_at?: number | string | null;
  next_run_at?: number | string | null;
  last_status?: string | null;
  last_error?: string | null;
  last_delivery_error?: string | null;
  last_fire_error?: { at?: string | null; detail?: string | null } | null;
}

export interface CronDeliveryTarget {
  id: string;
  name: string;
  home_target_set: boolean;
  home_env_var: string | null;
}

export interface AutomationBlueprintField {
  name: string;
  type: "time" | "enum" | "text" | "weekdays";
  label: string;
  default: string | null;
  options: string[];
  optional: boolean;
  /** When false, options are suggestions — any value is accepted. */
  strict?: boolean;
  help: string;
}

export interface AutomationBlueprint {
  key: string;
  title: string;
  description: string;
  category: string;
  tags: string[];
  fields: AutomationBlueprintField[];
  command: string;
  appUrl: string;
}

export interface SkillInfo {
  name: string;
  description: string;
  category: string;
  enabled: boolean;
  locked?: boolean;
}

export interface SkillContent {
  name: string;
  content: string;
  path: string;
  revision?: string;
}

export interface SkillWriteResult {
  success: boolean;
  message?: string;
  path?: string;
  error?: string;
}

export interface ToolsetInfo {
  name: string;
  label: string;
  description: string;
  platform: string;
  platform_label: string;
  enabled: boolean;
  configured: boolean;
  tools: string[];
}

export interface ToolsetProviderEnvVar {
  key: string;
  prompt: string;
  url: string | null;
  default: string | null;
  is_set: boolean;
}

export interface ToolsetProvider {
  name: string;
  badge: string;
  tag: string;
  env_vars: ToolsetProviderEnvVar[];
  post_setup: string | null;
  requires_nous_auth: boolean;
  is_active: boolean;
}

export interface ToolsetConfig {
  name: string;
  has_category: boolean;
  providers: ToolsetProvider[];
  active_provider: string | null;
}

export interface ToolsetEnvResult {
  ok: boolean;
  name: string;
  saved: string[];
  skipped: string[];
  is_set: Record<string, boolean>;
}

export interface SessionSearchResult extends SessionInfo {
  session_id: string;
  snippet: string;
  role: string | null;
  session_started: number | null;
  lineage_root?: string;
}

export interface SessionSearchResponse {
  results: SessionSearchResult[];
  // The compat search route reuses the sessions list handler, which also
  // emits `sessions`; tolerate either envelope so the page never goes blank.
  sessions?: SessionSearchResult[];
}

// ── Model info types ──────────────────────────────────────────────────

export interface ModelInfoResponse {
  model: string;
  provider: string;
  auto_context_length: number;
  config_context_length: number;
  effective_context_length: number;
  capabilities: {
    supports_tools?: boolean;
    supports_vision?: boolean;
    supports_reasoning?: boolean;
    context_window?: number;
    max_output_tokens?: number;
    model_family?: string;
  };
}

// ── Model options / assignment types ──────────────────────────────────

export interface ModelOptionProvider {
  name: string;
  slug: string;
  models?: string[];
  total_models?: number;
  is_current?: boolean;
  is_user_defined?: boolean;
  source?: string;
  warning?: string;
  authenticated?: boolean;
  // Reference picker shape: the backend forwards these verbatim when the
  // vendored builder exposes them. They are optional because most providers
  // report no account-usage snapshot; the client never fabricates a value.
  auth_type?: string | null;
  aliases?: string[] | null;
  api_url?: string | null;
  capabilities?: Record<string, unknown> | null;
  pricing?: Record<string, unknown> | null;
  pricing_pending?: boolean | null;
  free_tier?: boolean | null;
  plan_usage?: Record<string, unknown> | null;
  usage_levels?: Record<string, string> | null;
  limit?: Record<string, unknown> | null;
  usage?: { windows?: unknown[]; accounts?: unknown[] } | null;
}

export interface ModelOptionsResponse {
  model?: string;
  provider?: string;
  providers?: ModelOptionProvider[];
}

export interface AuxiliaryTaskAssignment {
  task: string;
  provider: string;
  model: string;
  base_url: string;
}

export interface AuxiliaryModelsResponse {
  tasks: AuxiliaryTaskAssignment[];
  main: { provider: string; model: string };
}

export interface MoaModelSlot {
  provider: string;
  model: string;
  /** Optional per-slot reasoning effort — round-tripped, not edited here. */
  reasoning_effort?: string;
  enabled?: boolean;
}

export interface MoaConfigResponse {
  default_preset: string;
  active_preset: string;
  presets: Record<string, {
    reference_models: MoaModelSlot[];
    aggregator: MoaModelSlot;
    reference_temperature: number;
    aggregator_temperature: number;
    reference_timeout: number | null;
    degraded_reference_policy: "loud" | "silent";

    /** Fan-out cadence (user_turn default | per_iteration | every_n:N) — round-tripped. */
    fanout?: string;
    enabled: boolean;
  }>;
  reference_models: MoaModelSlot[];
  aggregator: MoaModelSlot;
  reference_temperature: number;
  aggregator_temperature: number;
  reference_timeout: number | null;
  degraded_reference_policy: "loud" | "silent";

  enabled: boolean;
  /**
   * True when the backend serves this state read-only (Qubit executes MoA, but
   * preset writes go through `qubit moa configure` / config.yaml, not a PUT).
   */
  read_only?: boolean;
  /** Backend note when the surface is present but not shipped/configured. */
  detail?: string;
}

export interface ModelAssignmentRequest {
  confirm_expensive_model?: boolean;
  scope: "main" | "auxiliary";
  provider: string;
  model: string;
  /** Optional OpenAI-compatible endpoint URL for custom/local main providers. */
  base_url?: string;
  /** For auxiliary: task slot name, "" for all, "__reset__" to reset all. */
  task?: string;
}

/** An auxiliary task still pinned to a provider that differs from the
 *  newly-selected main provider after a main-model switch. */
export interface StaleAuxAssignment {
  task: string;
  provider: string;
  model: string;
}

export interface ModelAssignmentResponse {
  confirm_message?: string;
  confirm_required?: boolean;
  ok: boolean;
  scope?: string;
  provider?: string;
  model?: string;
  tasks?: string[];
  reset?: boolean;
  /** Auxiliary slots still pinned to a different provider than the new main.
   *  Switching main never clears aux pins; this lets the UI warn the user
   *  their helper tasks aren't following the switch. Only set on scope:'main'. */
  stale_aux?: StaleAuxAssignment[];
  /** /chat terminal profile after a scope:'main' switch: its id, whether it
   *  now boots the picked model, and the honest reason when it kept the old
   *  one (e.g. the pick is below /chat's context floor). */
  terminal_profile_id?: string;
  terminal_follows?: boolean;
  terminal_detail?: string;
}

// ── OAuth provider types ────────────────────────────────────────────────

export interface OAuthProviderStatus {
  logged_in: boolean;
  source?: string | null;
  source_label?: string | null;
  token_preview?: string | null;
  expires_at?: string | null;
  has_refresh_token?: boolean;
  last_refresh?: string | null;
  error?: string;
}

export interface OAuthProvider {
  id: string;
  name: string;
  /** "pkce" (browser redirect + paste code), "device_code" (show code + URL),
   *  or "external" (delegated to a separate CLI like Claude Code or Qwen). */
  flow: "pkce" | "device_code" | "external";
  cli_command: string;
  docs_url: string;
  status: OAuthProviderStatus;
}

export interface OAuthProvidersResponse {
  providers: OAuthProvider[];
}

/** Non-secret pooled-account metadata (no tokens or credential paths). */
export interface OAuthAccount {
  id: string;
  label: string;
  state: string;
  reset_at: number | null;
  can_sign_in: boolean;
}

export interface OAuthAccountsResponse {
  ok?: boolean;
  provider: string;
  accounts: OAuthAccount[];
}

export interface OAuthAccountDeleteResponse {
  ok: boolean;
  provider: string;
  entry_id: string;
  removed: boolean;
  cleaned?: string[];
  hints?: string[];
}

/** Discriminated union — the shape of /start depends on the flow. */
export type OAuthStartResponse =
  | {
      session_id: string;
      flow: "pkce";
      auth_url: string;
      expires_in: number;
    }
  | {
      session_id: string;
      flow: "device_code";
      user_code: string;
      verification_url: string;
      expires_in: number;
      poll_interval: number;
    };

export interface OAuthSubmitResponse {
  ok: boolean;
  status: "approved" | "error";
  message?: string;
}

export interface OAuthPollResponse {
  session_id: string;
  status: "pending" | "approved" | "denied" | "expired" | "error";
  error_message?: string | null;
  expires_at?: number | null;
}

// ── Dashboard theme types ──────────────────────────────────────────────

export interface DashboardThemeSummary {
  description: string;
  label: string;
  name: string;
  /** Full theme definition for user themes; undefined for built-ins
   *  (which the frontend already has locally). */
  definition?: DashboardTheme;
}

export interface DashboardThemesResponse {
  active: string;
  themes: DashboardThemeSummary[];
}

export interface DashboardFontResponse {
  /** Active font-override id, or "theme" when no override is set. */
  font: string;
}

// ── Dashboard plugin types ─────────────────────────────────────────────

export interface PluginManifestResponse {
  name: string;
  label: string;
  description: string;
  icon: string;
  version: string;
  tab: {
    path: string;
    position?: string;
    override?: string;
    hidden?: boolean;
  };
  slots?: string[];
  entry: string;
  css?: string | null;
  has_api: boolean;
  source: string;
}

export interface HubAgentPluginRow {
  name: string;
  key?: string;
  version: string;
  description: string;
  source: string;
  runtime_status: "disabled" | "enabled" | "inactive";
  has_dashboard_manifest: boolean;
  dashboard_manifest: PluginManifestResponse | null;
  path: string;
  can_remove: boolean;
  can_update_git: boolean;
  can_update_catalog?: boolean;
  auth_required: boolean;
  auth_command: string;
  user_hidden: boolean;
}

export interface PluginsHubProviders {
  memory_provider: string;
  memory_options: MemoryProviderInfo[];
  context_engine: string;
  context_options: Array<{ name: string; description: string }>;
}

export interface PluginsHubResponse {
  plugins: HubAgentPluginRow[];
  orphan_dashboard_plugins: PluginManifestResponse[];
  providers: PluginsHubProviders;
  catalog_index?: PluginPinnedIndex;
}

// ── Real local plugin catalog ──────────────────────────────────────────

export interface PluginCatalogProvides {
  tools: string[];
  hooks: string[];
  skills: string[];
  web_providers: string[];
  browser_providers: string[];
  requires_env: string[];
  optional_env: string[];
}

export interface PluginCatalogDashboard {
  name: string;
  label: string;
  description: string;
  icon: string;
  version: string;
  tab: { path: string; position?: string; override?: string; hidden?: boolean };
  entry?: string;
  css?: string | null;
  has_api: boolean;
  source: string;
}

export interface PluginCatalogEntry {
  id: string;
  name: string;
  label: string;
  description: string;
  version: string;
  source: string;
  kind: string;
  path: string;
  manifest_path: string;
  installed: boolean;
  enabled: boolean;
  runtime_status: "enabled" | "disabled" | "inactive";
  loadable: boolean;
  load_state: string;
  has_dashboard_manifest: boolean;
  dashboard: PluginCatalogDashboard | null;
  provides: PluginCatalogProvides;
  provenance: Record<string, string>;
  can_enable: boolean;
  can_disable: boolean;
  can_remove: boolean;
  can_update: boolean;
  can_hide: boolean;
  can_install: boolean;
  user_hidden: boolean;
  declared_dependencies: string[];
  install_capability: string;
  error: string | null;
}

export interface PluginCatalogRemote {
  state: string;
  code: string;
  detail: string;
  prerequisite: string;
}

// ── Curated, pinned remote plugin index (Owner Decision #1) ────────────

export interface PluginPinnedIndexEntry {
  id: string;
  name: string;
  label: string;
  description: string;
  repo: string;
  subdir: string;
  pinned_ref: string;
  pinned_ref_short: string;
  homepage: string;
  maintainer: string;
  license: string;
  tier: string;
  category: string;
  capabilities: string[];
  api_version?: number | null;
  tags: string[];
  curated: boolean;
  pinned: boolean;
  review?: string;
  install_state: string;
  install_note?: string;
  installed?: boolean;
  installed_plugin?: string;
  install_code: string;
  install_capability: string;
  provenance: Record<string, string>;
}

export interface PluginPinnedIndexInstall {
  state: string;
  code: string;
  detail: string;
  prerequisite: string;
  endpoint: string;
}

export interface PluginPinnedIndex {
  ok: boolean;
  state: string;
  schema: string;
  curated: boolean;
  pinned: boolean;
  source: string;
  curation: string;
  license_note: string;
  install_policy: string;
  query: string;
  count: number;
  install_capability: string;
  entries: PluginPinnedIndexEntry[];
  install: PluginPinnedIndexInstall;
  raw_remote_fetch: PluginCatalogRemote;
}

export interface PluginCatalogResponse {
  ok: boolean;
  state: string;
  schema: string;
  generated_at: string;
  query: string;
  source: string;
  count: number;
  counts: Record<string, number>;
  estop: boolean;
  remote: PluginCatalogRemote;
  pinned_index?: PluginPinnedIndex;
  install_capability: string;
  entries: PluginCatalogEntry[];
}

export interface PluginCatalogValidationCheck {
  name: string;
  ok: boolean;
  detail: string;
}

export interface PluginCatalogDependencies {
  ok: boolean;
  missing_dependencies: string[];
  missing_plugins: string[];
  incompatible: string[];
  warnings: string[];
  install_hint: string;
}

export interface PluginCatalogConfiguration {
  declared_env: string[];
  optional_env: string[];
  python_dependencies: string[];
  config_surface: string;
  writable_via: string;
}

export interface PluginCatalogDetail extends PluginCatalogEntry {
  validation: { ok: boolean; checks: PluginCatalogValidationCheck[] };
  dependencies: PluginCatalogDependencies;
  configuration: PluginCatalogConfiguration;
  manifest: Record<string, unknown>;
}

export interface PluginCatalogDetailResponse {
  ok: boolean;
  state: string;
  schema: string;
  estop: boolean;
  plugin: PluginCatalogDetail;
}

export interface PluginReloadResponse {
  ok: boolean;
  code?: string;
  reloaded?: boolean;
  changed?: boolean;
  first_reload?: boolean;
  plugin_count?: number;
  catalog_count?: number;
  reloaded_plugins?: string[];
  errors?: Array<{ id: string; code: string; detail: string }>;
  digest?: string;
}

export interface AgentPluginInstallRequest {
  identifier?: string;
  catalog_name?: string;
  ref?: string;
  force?: boolean;
  enable?: boolean;
}

export interface AgentPluginInstallResponse {
  ok: boolean;
  plugin_name?: string;
  warnings?: string[];
  warning?: string;
  review?: string;
  missing_env?: string[];
  after_install_path?: string | null;
  enabled?: boolean;
  error?: string;
}

export interface AgentPluginUpdateResponse {
  ok: boolean;
  name?: string;
  output?: string;
  unchanged?: boolean;
  error?: string;
  consent_required?: boolean;
  sha?: string;
  delta_lines?: string[];
  scan_blocked?: boolean;
  scan_verdict?: string;
  scan_findings?: Array<Record<string, unknown>>;
}

export interface PluginAutoUpdateState {
  ok?: boolean;
  auto_apply: boolean;
  check_hours: number;
}

export interface PluginProvidersPutRequest {
  memory_provider?: string;
  context_engine?: string;
}
