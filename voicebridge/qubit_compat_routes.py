"""Route declarations and family mappings for the dashboard compatibility dispatcher."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Route table: (method, regex, handler, disposition)
# disposition is implemented|gated; gated rows carry code+reason+counterpart.
# ---------------------------------------------------------------------------

Route = Tuple[str, str, str]

ROUTES: List[Dict[str, Any]] = []

BOT_TASK_CONTROLS = frozenset(("tasks-pause", "tasks-resume", "tasks-cancel", "tasks-retry"))
HARNESS_WORKSPACE_MUTATIONS = frozenset(("task_submit", "task_cancel", "session_create", "session_resume", "create"))

def _r(method: str, pattern: str, handler: str, disp: str = "implemented",
       gate: Optional[Dict[str, str]] = None) -> None:
    ROUTES.append({"method": method, "pattern": pattern, "handler": handler,
                   "disposition": disp, "gate": gate or {}})


def _g(code: str, detail: str, counterpart: str,
       owner: str = "qubit-policy",
       rollback: str = "read-only; nothing to roll back") -> Dict[str, str]:
    return {"code": code, "detail": detail, "counterpart": counterpart,
            "owner": owner, "rollback": rollback}


_NO_PTY = _g("PTY_NO_SHELL",
             "Qubit forbids raw shell/PTY spawn; the xterm mirror cannot attach. "
             "Use Qubit Chat (streaming agent turns) or the TUI live board.",
             "overlay Qubit Chat tab (POST /api/qubit/chat) + CLI `qubit tui`")
# The Qubit listener does not mount the curated console WebSocket (it runs one
# brokered event path). The refusal is accurate for /api/console: it points at
# the real Qubit safe consoles instead of claiming a raw PTY is being denied.
_NO_CONSOLE = _g("PTY_NO_SHELL",
                 "This listener serves Qubit Chat and the Qubit Operations "
                 "console; the curated console WebSocket is not mounted here. "
                 "No raw shell/PTY is exposed.",
                 "overlay Operations tab (/operations) + CLI `qubit console`")
_NO_HOST_TERMINAL = _g(
    "PTY_NO_SHELL",
    "Qubit forbids raw host shell/PTY spawn; the Webapp host terminal is not "
    "served on this listener. Use Qubit Chat (streaming agent turns) or the "
    "Qubit Operations console.",
    "overlay Qubit Chat tab (POST /api/qubit/chat) + CLI `qubit tui`")
_NO_WRITE = _g("WRITE_BROKERED",
               "Direct file writes are refused; writes run only as brokered, "
               "confirmed argv actions with audit receipts.",
               "CLI `qubit opencode` / projects + dashboard /ops + approvals")
_NO_SECRET = _g("SECRET_NEVER_SERVED",
                "Secret values never leave the vault; only references are listed.",
                "CLI `qubit auth status` (names only)")
_NO_SUPERVISION = _g("GATEWAY_NO_SUPERVISION",
                     "Qubit keeps a single event path; process supervision stays "
                     "with the operator.",
                     "operator systemd units + `qubit gateway` records")
# Multiplex migration folds per-profile gateways into one multiplexer and
# rewrites service units; it is operator-owned, so the dashboard POST is a
# typed refusal. The read-only plan (GET /api/gateway/migrate/plan) IS served.
_GATE_GATEWAY_MIGRATE = _g("GATEWAY_MIGRATE_OPERATOR_OWNED",
                           "Gateway multiplex migration rewrites service units "
                           "and live gateway processes; it is operator-owned. "
                           "Preflight is read-only (GET /api/gateway/migrate/plan).",
                           "CLI `qubit gateway migrate` (operator-run)")
_NO_REMOTE = _g("BLOCKED_REMOTE_SOURCE",
                "Remote fetch is refused; only local reviewed manifests install "
                "with explicit confirmation.",
                "CLI `qubit skills install <local-manifest>` + 7E validation")
# The desktop-plugin READ routes are served from the host tree (see
# ``qubit_desktop_plugins``); reconcile is the one write in that family. Native
# Desktop owns the copy pass on its own disk, and the vendored Webapp surface
# owns the browser-hosted variant. The Qubit dashboard surface is read-only.
_GATE_DESKTOP_RECONCILE = _g(
    "DESKTOP_PLUGINS_RECONCILE_UNAVAILABLE",
    "The Qubit dashboard surface serves the desktop-plugin tree read-only; it "
    "does not copy unified packages' desktop halves. Native Desktop reconciles "
    "on its own disk and the Webapp surface owns the browser-hosted variant.",
    "native Desktop plugin loader, or the Webapp surface's "
    "POST /api/desktop-plugins/reconcile")
_NO_OAUTH = _g("OAUTH_MANUAL_HANDOFF",
               "No live OAuth token dance is performed; enrollment is a manual "
               "handoff in the user's own browser.",
               "CLI `qubit auth login` (manual-handoff guided enrollment)")
_NO_UPDATE = _g("UPDATE_OPERATOR_OWNED",
                "In-place self-update from the dashboard is refused; upgrades are "
                "versioned, staged, and reversible.",
                "CLI `qubit product_*` / package + dashboard Setup page")
_NO_GIT_READ = _g("GIT_READ_SCOPED",
                  "Qubit git is a scoped read surface (status/log/diff/show); "
                  "this review verb has no dedicated backend here.",
                  "CLI `qubit git status|log|diff|show` + `qubit project`")
_NO_GH_AUTH = _g("GH_AUTH_OPERATOR",
                 "GitHub CLI auth status is never probed from the dashboard: "
                 "`gh auth status` shells out to a credentialed CLI and can "
                 "hang on a prompt. Qubit performs no network auth probe and "
                 "serves no token.",
                 "operator-run `gh auth status` + CLI `qubit auth status` "
                 "(names only)")
_NO_GIT_SHIP = _g("GIT_SHIP_GH_EXTERNAL",
                  "PR ship info needs the GitHub CLI (credentialed network); "
                  "Qubit never shells out to `gh` from the dashboard. Shipping "
                  "runs through the operator's own authenticated gh session.",
                  "operator `gh pr view` + CLI `qubit opencode` worktree flow")
_NO_CRON_FIRE = _g("CRON_FIRE_EXTERNAL",
                   "Managed-cron fire is an external NAS→agent webhook and is "
                   "not exposed through the dashboard; Qubit schedules run on "
                   "an estop-checked, audited tick.",
                   "CLI `qubit schedules run-due` + dashboard /ops "
                   "schedules_run_due",
                   owner="qubit-policy",
                   rollback="nothing fired; nothing to roll back")
_NO_PROFILE_PR = _g("GH_PR_EXTERNAL",
                    "Session PR association needs the GitHub CLI (credentialed "
                    "network); Qubit never shells out to `gh` from the "
                    "dashboard and serves no PR cache.",
                    "operator `gh pr list/view` + CLI `qubit sessions`",
                    owner="qubit-policy",
                    rollback="read-only; nothing to roll back")
_NO_GIT_WRITE = _g("GIT_WRITE_BROKERED",
                   "Qubit git is read-only; staging, commits, pushes, "
                   "worktrees, and branch switches run through the brokered "
                   "opencode worktree flow with confirmation.",
                   "CLI `qubit opencode` / `qubit project` + approvals")
_NO_MEDIA = _g("MEDIA_NOT_SERVED",
               "Gateway-local binary media data URLs are not served through "
               "the JSON compat API; Qubit file reads return bounded, redacted "
               "text only.",
               "CLI `qubit files read` + Qubit Chat attachment vision")
_NO_BINARY = _g("FILES_BINARY_STREAM",
                "Binary file download/stream responses are not served through "
                "the JSON compat dispatcher; managed files are read as bounded "
                "text or data URLs.",
                "GET /api/files/read + GET /api/fs/read-text")
_NO_AUDIO_RELAY = _g("AUDIO_RELAY_ONLY",
                     "Client-direct STT/TTS provider keys are never exported; "
                     "voice audio relays through the local Qubit pipeline.",
                     "classic /api/audio/status + Qubit Chat voice")
_NO_AUDIO_EXTERNAL = _g("PROVIDER_EXTERNAL",
                        "External voice catalogs (ElevenLabs) are not fetched; "
                        "TTS runs through the local provider chain.",
                        "local TTS providers (piper/edge/kokoro)")
_NO_AUDIO_ACTION = _g("AUDIO_ACTION_LOCAL",
                      "Audio synthesis/transcription runs only through the "
                      "local voice pipeline, never as a raw compat action.",
                      "Qubit Chat voice + CLI `qubit voice`")
_NO_AUDIO_LEASE = _g("AUDIO_LEASE_DESKTOP",
                     "TTS engine warm-up/release leases are desktop-only; the "
                     "local pipeline manages model residency itself.",
                     "Qubit voice pipeline (lazy model load)")
_NO_AUDIO_STREAM = _g("AUDIO_STREAM_LOCAL",
                      "Streaming PCM TTS is served by the local voice "
                      "pipeline, not as a compat WebSocket.",
                      "classic Qubit voice playback + Qubit Chat")
# ``/api/display/ws`` streams raw RFB from a profile's Xvnc to the Qubit
# Desktop viewer, gated by a single-use ``display.observe`` ticket + the
# bot-desktop lease (vendored ``web_routers/display.py``). This listener runs
# no tui_gateway dialect (so no ``display.observe`` mints a ticket) and hosts
# no Xvnc/RFB socket, so the honest answer is a typed refusal — the viewer is a
# Qubit Desktop client surface, and a fabricated byte stream is never served.
_NO_DISPLAY_WS = _g(
    "WS_DESKTOP_CLIENT_ONLY",
    "The raw RFB display stream is a Qubit Desktop client surface: it needs a "
    "single-use `display.observe` ticket and a live Xvnc host bridge, neither "
    "of which this web listener runs. View a bot's screen in Qubit Desktop.",
    "Qubit Desktop Bot-screen viewer (display.observe + bot-desktop lease)",
    owner="qubit-policy",
    rollback="nothing started; nothing to roll back")
# GPT-Live session creation is the one reference audio route that performs a
# DIRECT vendor call (POST https://api.openai.com/v1/live/sessions) with a
# project key. Qubit forbids direct vendor calls from the dashboard and never
# exports the key, so the POST is a typed refusal; the non-secret readiness
# read (GET /api/audio/voice-live/status) IS served.
_GATE_VOICE_LIVE_SESSION = _g(
    "VOICE_LIVE_VENDOR_DIRECT",
    "GPT-Live session creation exchanges an SDP offer with the vendor's "
    "/v1/live/sessions using a direct project key; Qubit makes no direct "
    "vendor call from the dashboard and never exports the key.",
    "GET /api/audio/voice-live/status (read-only readiness) + the chained "
    "local voice pipeline (classic /api/audio/* relay + Qubit Chat voice)")
# Backend retirement is a process-owned admission fence. Qubit never
# prepares/commits retirement for its own backend from the dashboard; the
# module is ported (used by the idle probe) but the route stays operator-owned.
_GATE_HEALTH_RETIREMENT = _g(
    "RETIREMENT_OPERATOR_OWNED",
    "Backend retirement freezes process admission and permanently closes "
    "admission on commit; it is operator-owned and never driven from the "
    "dashboard. GET /api/health/idle stays a read-only diagnostic.",
    "operator-run `qubit gateway stop --confirm` (supervisor e-stop -> "
    "confirmation -> audit)",
    rollback="nothing changed; no admission fence opened")
_NO_NETWORK_PROBE = _g("NETWORK_PROBE_BLOCKED",
                       "Live endpoint/credential probes open outbound sockets "
                       "from the dashboard; Qubit verifies providers through "
                       "the local governed gateway instead.",
                       "CLI `qubit auth status` + Qubit provider gateway "
                       "(audited, budgeted)")
_GATE_PROFILE_IMPORT = _g("PROFILE_IMPORT_REVIEW",
                          "Profile archives enter quarantine for review; a "
                          "reviewed archive imports via the Qubit principal "
                          "registry, never straight from the dashboard.",
                          "CLI `qubit import-state inspect` + `qubit brain "
                          "principal-add`")
_GATE_DESKTOP_OVERLAY = _g("DESKTOP_OVERLAY_ONLY",
                           "Desktop appearance overlays are a desktop-client "
                           "feature; the Qubit dashboard ships one theme and "
                           "serves no per-profile overlay.",
                           "Qubit theme (GET /api/dashboard/themes)")
_GATE_SESSIONS_RECEIPT = {
    **_g("SESSIONS_RECEIPT_STORE",
         "Qubit sessions are append-only audit receipts; owner back-fill is "
         "not offered. Memory tombstones/corrections own forgetting.",
         "CLI/voice memory_forget/correct (same stores)"),
    "http": 501,
}
# Typed gates for upstream dashboard plugin / MCP / checkpoint / import /
# provider-OAuth mutations. These were previously bare-string GATED entries,
# which the ledger generator rendered as misleading "STUB_" pseudo-codes; each
# is a genuine operator-only Qubit-safe refusal with a real code, reason, and
# counterpart (never an unfinished stub).
_GATE_SKILL_MANIFEST = _g(
    "SKILL_MANIFEST_REQUIRED",
    "Direct dashboard plugin installs are refused; install a validated local "
    "manifest staged disabled instead.",
    "CLI `qubit skills install <manifest>` + 7E validation")
_GATE_CKPT_PRUNE = _g(
    "CHECKPOINT_CONFIRM_REQUIRED",
    "Checkpoint prune is metadata-destructive: confirm in the Qubit operations "
    "console with explicit scope.",
    "dashboard /ops checkpoints + CLI")
_GATE_IMPORT_REVIEW = _g(
    "IMPORT_REVIEW_REQUIRED",
    "Uploads enter quarantine for review; reviewed artifacts install via "
    "skills install. Nothing executes on upload.",
    "CLI `qubit import-agent inspect`")
_GATE_KANBAN_WRITE = _g(
    "KANBAN_WRITE_BROKERED",
    "This kanban mutation has no Qubit-native equivalent: the vendored "
    "sub-columns, links, runs, attachments and board transfer are not part of "
    "the Qubit board schema. Board/task create, edit, move, complete, archive, "
    "comment and bulk update are native and confirmed on the one board store.",
    "CLI `qubit kanban` + dashboard /qubit-boards + pending-approvals banner")

_r("GET", r"/api/status", "h_status")
_r("GET", r"/api/runtime", "h_runtime")
_r("GET", r"/api/health", "h_health")
# Token-gated diagnostic work snapshot (reference status.py:139); the mutating
# retirement route is an operator-owned typed refusal in the GATED table.
_r("GET", r"/api/health/idle", "h_health_idle")
_r("GET", r"/api/auth/me", "h_auth_me")
_r("GET", r"/api/events", "h_events")
_r("GET", r"/api/sessions", "h_sessions_list")
_r("GET", r"/api/sessions/stats", "h_sessions_stats")
_r("GET", r"/api/sessions/search", "h_sessions_list")
_r("GET", r"/api/sessions/(?P<id>[^/]+)/export", "h_session_export")
_r("GET", r"/api/sessions/(?P<id>[^/]+)/mutation-snapshot", "h_session_mutation_snapshot")
_r("GET", r"/api/sessions/(?P<id>[^/]+)/latest-descendant", "h_session_latest_descendant")
_r("GET", r"/api/sessions/(?P<id>[^/]+)/messages", "h_session_messages")
_r("GET", r"/api/sessions/(?P<id>[^/]+)/messages/(?P<message_id>[0-9]+)",
   "h_session_message_show")
# Durable timeline jump surface (reference sessions.py:619/641), served over
# the canonical Qubit session DB by the W9 slice-0 ``qubit_state_timeline``.
_r("GET", r"/api/sessions/(?P<id>[^/]+)/timeline", "h_session_timeline")
_r("GET", r"/api/sessions/(?P<id>[^/]+)/messages/around",
   "h_session_messages_around")
# Negative lookahead keeps the dedicated /api/sessions/shares collection from
# being captured as a session id by the generic show route below. The specific
# ``/api/sessions/empty[*]`` read (pinned bulk empty-session listing) must
# precede the generic id pattern or a bare ``/api/sessions/empty`` is misread
# as a session named ``empty``.
_r("GET", r"/api/sessions/empty.*", "sess_empty")
_r("GET", r"/api/sessions/(?!shares$)(?P<id>[^/]+)", "h_session_show")
# Bulk session maintenance (reference parity: import/prune/bulk-delete/empty).
# Registered ahead of the generic id patterns and the GATED table so the real
# handlers own them; each mutating route is e-stop + confirmation gated and
# writes only the one canonical ``state.db``.
_r("POST", r"/api/sessions/import", "sessions_import")
_r("POST", r"/api/sessions/prune", "sessions_prune")
_r("POST", r"/api/sessions/bulk-delete", "sessions_bulk_delete")
_r("DELETE", r"/api/sessions/empty", "sessions_empty_delete")
_r("GET", r"/api/config", "h_config")
_r("GET", r"/api/config/issues", "h_config_issues")
_r("GET", r"/api/shared-metrics/consent", "h_shared_metrics_consent_get")
_r("PUT", r"/api/shared-metrics/consent", "h_shared_metrics_consent_put")
# Saved gateway connections (local registry, OAuth sign-in and SSH reach).
# The exact collection/action rows precede the parameterized id routes.
_r("GET", r"/api/gateway-connections", "h_gateway_connections_list")
_r("POST", r"/api/gateway-connections", "h_gateway_connections_save")
_r("POST", r"/api/gateway-connections/last-used",
   "h_gateway_connections_last_used")
_r("POST", r"/api/gateway-connections/launch-mode",
   "h_gateway_connections_launch_mode")
_r("DELETE", r"/api/gateway-connections/(?P<connection_id>[^/]+)",
   "h_gateway_connections_delete")
_r("POST", r"/api/gateway-connections/(?P<connection_id>[^/]+)/primary",
   "h_gateway_connections_primary")
_r("POST", r"/api/gateway-connections/(?P<connection_id>[^/]+)/test",
   "h_gateway_connections_test")
_r("GET", r"/api/gateway-connections/(?P<connection_id>[^/]+)/oauth",
   "h_gateway_connections_oauth_status")
_r("DELETE", r"/api/gateway-connections/(?P<connection_id>[^/]+)/oauth",
   "h_gateway_connections_oauth_signout")
_r("POST", r"/api/gateway-connections/(?P<connection_id>[^/]+)/oauth/start",
   "h_gateway_connections_oauth_start")
_r("POST", r"/api/gateway-connections/(?P<connection_id>[^/]+)/oauth/complete",
   "h_gateway_connections_oauth_complete")
_r("GET", r"/api/gateway-connections/(?P<connection_id>[^/]+)/ssh",
   "h_gateway_connections_ssh_status")
_r("POST", r"/api/gateway-connections/(?P<connection_id>[^/]+)/ssh",
   "h_gateway_connections_ssh_connect")
_r("DELETE", r"/api/gateway-connections/(?P<connection_id>[^/]+)/ssh",
   "h_gateway_connections_ssh_disconnect")
_r("GET", r"/api/config/schema", "h_config_schema")
_r("GET", r"/api/config/defaults", "h_config_defaults")
_r("GET", r"/api/config/effective", "h_config_effective")
_r("GET", r"/api/delegation/routing", "h_delegation_routing")
_r("PUT", r"/api/delegation/(?P<block>backend)", "h_delegation_write")
_r("PUT", r"/api/delegation/backends/(?P<block>model_map|profile_routes)", "h_delegation_write")
# Profile-local UI preferences (Hermes reference shape, Qubit profile scope).
_r("GET", r"/api/ui-preferences", "h_ui_preferences")
_r("PUT", r"/api/ui-preferences", "h_ui_preferences_write")
_r("PATCH", r"/api/ui-preferences", "h_ui_preferences_write")
# Latest upstream Webapp/Web Access surface: runtime config status/control,
# one-use window/socket handoff tickets, credential-free launch/window pages
# and the experiments endpoint (typed refusal: no external portal call).
_r("GET", r"/api/webapp-access/status", "h_webapp_access_status")
_r("POST", r"/api/webapp-access/start", "h_webapp_access_start")
_r("POST", r"/api/webapp-access/stop", "h_webapp_access_stop")
_r("POST", r"/api/webapp-access/restart", "h_webapp_access_restart")
_r("POST", r"/api/webapp/window-ticket", "h_webapp_window_ticket")
_r("POST", r"/api/webapp/socket-ticket", "h_webapp_socket_ticket")
_r("POST", r"/api/webapp/experiments/evaluate", "h_webapp_experiments_evaluate")
_r("GET", r"/webapp/launch", "h_webapp_launch_page")
_r("GET", r"/webapp/window", "h_webapp_window_page")
_r("POST", r"/webapp/window-session", "h_webapp_window_session")
_r("GET", r"/api/host-terminal", "__gate__", "gated", _NO_HOST_TERMINAL)
# Desktop-plugin READ surface (the browser loader's three reads). The vendored
# routes exist but the dashboard surface's policy keeps them off, so the fork
# proxy answers 404; these handlers call the same audited vendored helpers over
# the host tree. Reconcile (the one write) stays a typed refusal.
_r("GET", r"/api/desktop-plugins/root", "h_desktop_plugins_root")
_r("GET", r"/api/desktop-plugins/list", "h_desktop_plugins_list")
_r("GET", r"/api/desktop-plugins/read", "h_desktop_plugins_read")
_r("POST", r"/api/desktop-plugins/reconcile", "__gate__", "gated",
   _GATE_DESKTOP_RECONCILE)
_r("POST", r"/api/browser/open", "h_browser_open")
_r("GET", r"/api/egress/status", "h_egress_status")
_r("GET", r"/api/model/info", "h_model_info")
_r("GET", r"/api/model/recommended-default", "h_model_recommended_default")
_r("GET", r"/api/model/options", "h_model_options")
_r("GET", r"/api/model/moa", "h_model_moa")
_r("PUT", r"/api/model/moa", "moa_put")
_r("GET", r"/api/model/auxiliary", "h_model_auxiliary")
_r("POST", r"/api/model/set", "h_model_set")
_r("GET", r"/api/profiles", "h_profiles")
_r("GET", r"/api/profiles/active", "h_profiles_active")
_r("POST", r"/api/profiles/active", "profiles_active_set")
_r("GET", r"/api/profiles/(?P<name>[^/]+)/setup-command", "h_profile_setup_command")
_r("GET", r"/api/profiles/(?P<name>[^/]+)/soul", "h_profile_soul")
_r("PUT", r"/api/profiles/(?P<name>[^/]+)/soul", "profile_soul_set")
_r("PUT", r"/api/profiles/(?P<name>[^/]+)/description", "profile_desc")
_r("POST", r"/api/profiles/(?P<name>[^/]+)/describe-auto", "profile_describe_auto")
_r("PUT", r"/api/profiles/(?P<name>[^/]+)/model", "profile_model")
_r("PATCH", r"/api/profiles/(?P<name>[^/]+)", "profile_rename")
_r("DELETE", r"/api/profiles/(?P<name>[^/]+)", "profile_delete")
_r("GET", r"/api/skills", "h_skills")
_r("GET", r"/api/skills/content", "h_skill_content")
_r("POST", r"/api/skills", "skill_create")
_r("PUT", r"/api/skills/content", "skill_update")
_r("DELETE", r"/api/skills", "skill_delete")
_r("PUT", r"/api/skills/toggle", "h_skills_toggle")
_r("PUT", r"/api/skills/lock", "h_skills_lock")
_r("GET", r"/api/terminal/profiles", "h_terminal_profiles")
_r("PUT", r"/api/terminal/profile", "terminal_profile_set")
_r("GET", r"/api/tools/toolsets", "h_toolsets")
# Bare toolset toggle (SPA ``PUT /api/tools/toolsets/{name}`` with {enabled})
# must precede the ``.*`` config-write row so the persisted enable/disable
# contract owns it; sub-resource writes (/model, /provider, /env, /post-setup)
# keep the config-grant handler.
_r("PUT", r"/api/tools/toolsets/(?P<id>[^/]+)", "h_toolset_toggle")
# One power/e-stop authority for both the classic page and the SPA alias.
_r("GET", r"/api/power", "h_power")
_r("POST", r"/api/power", "power_action")
_r("GET", r"/api/cron/jobs", "h_cron_jobs")
_r("POST", r"/api/cron/jobs", "cron_create")
_r("PUT", r"/api/cron/jobs/(?P<id>[^/]+)", "cron_update")
_r("DELETE", r"/api/cron/jobs/(?P<id>[^/]+)", "cron_delete")
_r("GET", r"/api/cron/jobs/(?P<id>[^/]+)/runs", "h_cron_job_runs")
_r("GET", r"/api/cron/jobs/(?P<id>[^/]+)", "h_cron_job_show")
_r("POST", r"/api/cron/jobs/(?P<id>[^/]+)/pause", "cron_pause")
_r("POST", r"/api/cron/jobs/(?P<id>[^/]+)/resume", "cron_resume")
_r("POST", r"/api/cron/jobs/(?P<id>[^/]+)/trigger", "cron_trigger")
_r("GET", r"/api/logs", "h_logs")
_r("GET", r"/api/system/stats", "h_system_stats")
_r("GET", r"/api/mcp", "h_mcp")
_r("GET", r"/api/mcp/servers", "h_mcp_servers")
_r("POST", r"/api/mcp/servers", "mcp_create")
_r("PUT", r"/api/mcp/servers", "mcp_update")
_r("DELETE", r"/api/mcp/servers/(?P<id>[^/]+)", "mcp_delete")
# B-H1: MCP server CRUD/test/auth are real operations on the canonical Qubit
# MCP registry (:mod:`voicebridge.mcp_servers`). They persist config and
# reference-only credentials and never open a network mount. Registered ahead
# of the retired MCP_NO_MOUNT blanket gate.
_r("POST", r"/api/mcp/servers/(?P<id>[^/]+)/enabled", "mcp_set_enabled")
_r("PUT", r"/api/mcp/servers/(?P<id>[^/]+)/enabled", "mcp_set_enabled")
_r("PUT", r"/api/mcp/servers/(?P<name>[^/]+)/tools", "mcp_set_tools")
_r("GET", r"/api/mcp/servers/(?P<id>[^/]+)/auth", "mcp_auth_status")
_r("POST", r"/api/mcp/servers/(?P<id>[^/]+)/auth", "mcp_auth")
# Qubit MCP OAuth family (dashboard login, parity with the reference
# dashboard OAuth). The provider callback is served publicly by webui
# (no dashboard token by design) and never reaches this table.
_r("GET", r"/api/mcp/oauth/flows", "mcp_oauth_flows_list")
_r("GET", r"/api/mcp/oauth/flows/(?P<id>[^/]+)", "mcp_oauth_flow_status")
_r("DELETE", r"/api/mcp/oauth/flows/(?P<id>[^/]+)", "mcp_oauth_flow_cancel")
_r("GET", r"/api/mcp/oauth/callback/(?P<server_name>.+)", "mcp_oauth_callback")
_r("GET", r"/api/mcp/catalog", "h_mcp_catalog_live")
# Catalog install registers the reviewed entry's transport + declared
# credentials (closed schema, secrets to the runtime .env only) — no code is
# fetched, so the remote-source blanket gate does not apply here.
_r("POST", r"/api/mcp/catalog/install", "h_mcp_catalog_install")
# Read-only capability reads (resources/prompts/resource-templates). The
# vendored router serves them over the fork's MCP config registry; the
# dashboard ``/agent/api/mcp/servers`` prefix is quarantined to this table, so
# the canonical Qubit registry + brokered client must own them here.
_r("GET", r"/api/mcp/servers/(?P<name>[^/]+)/resources", "h_mcp_server_resources")
_r("GET", r"/api/mcp/servers/(?P<name>[^/]+)/prompts", "h_mcp_server_prompts")
_r("GET", r"/api/mcp/servers/(?P<name>[^/]+)/resource-templates",
   "h_mcp_server_resource_templates")
# Real, confirm-gated tool invocation from the dashboard (the same canonical
# entry point the CLI/voice use). Placed with the other MCP sub-routes so it is
# never shadowed by a generic server pattern.
_r("POST", r"/api/mcp/servers/(?P<name>[^/]+)/invoke", "mcp_invoke")
_r("POST", r"/api/pub", "h_pub")
_r("WEBSOCKET", r"/api/pub", "h_pub")
_r("GET", r"/api/pairing", "h_pairing_list")
_r("POST", r"/api/pairing", "pairing_create")
_r("POST", r"/api/pairing/approve", "pairing_approve")
_r("POST", r"/api/pairing/revoke", "pairing_revoke")
_r("POST", r"/api/pairing/clear-pending", "pairing_clear_pending")
_r("GET", r"/api/webhooks", "h_webhooks_list")
_r("POST", r"/api/webhooks", "webhooks_add")
_r("POST", r"/api/webhooks/enable", "webhooks_enable")
_r("PUT", r"/api/webhooks/(?P<id>[^/]+)/enabled", "webhooks_enabled")
# Delivery maintenance (reference store carries the per-route signing secret;
# Qubit realizes rotate/test/deliveries/retry against its own reference-only
# store). Registered before the generic id routes so they own their suffixes.
_r("POST", r"/api/webhooks/(?P<id>[^/]+)/rotate", "webhooks_rotate")
_r("POST", r"/api/webhooks/(?P<id>[^/]+)/test", "webhooks_test")
_r("GET", r"/api/webhooks/(?P<id>[^/]+)/deliveries", "webhooks_deliveries")
_r("POST", r"/api/webhooks/(?P<id>[^/]+)/retry", "webhooks_retry")
_r("DELETE", r"/api/webhooks/(?P<id>[^/]+)", "webhooks_delete")
_r("PATCH", r"/api/webhooks/(?P<id>[^/]+)", "webhooks_update")
_r("GET", r"/api/webhooks/(?P<id>[^/]+)", "webhooks_show")
_r("POST", r"/api/webhooks/(?P<id>[^/]+)", "webhooks_mutate")
_r("GET", r"/api/messaging/platforms", "h_platforms")
_r("GET", r"/api/messaging/platforms/signature", "h_platforms_signature")
_r("GET", r"/api/messaging/catalog", "h_messaging_catalog_list")
_r("POST", r"/api/messaging/catalog/(?P<name>[^/]+)/install",
   "h_messaging_catalog_install")
# Team Gateway shared-bot account linking: the dashboard asks the running
# gateway's relay-link control verb (the per-gateway secret lives only there).
_r("GET", r"/api/messaging/relay", "h_messaging_relay_status")
_r("POST", r"/api/messaging/relay/(?P<platform>[^/]+)/link",
   "h_messaging_relay_request")
_r("GET", r"/api/messaging/relay/link/(?P<code>[^/]+)",
   "h_messaging_relay_state")
_r("DELETE",
   r"/api/messaging/relay/(?P<platform>[^/]+)/accounts/(?P<platform_user_id>[^/]+)",
   "h_messaging_relay_unlink")
_r("PUT", r"/api/messaging/platforms/(?P<id>[^/]+)", "msg_update")
_r("POST", r"/api/messaging/whatsapp/onboarding/start", "h_wa_ob_start")
_r("GET", r"/api/messaging/whatsapp/onboarding/(?P<pairing_id>[^/]+)", "h_wa_ob_status")
_r("POST", r"/api/messaging/whatsapp/onboarding/(?P<pairing_id>[^/]+)/apply", "h_wa_ob_apply")
_r("DELETE", r"/api/messaging/whatsapp/onboarding/(?P<pairing_id>[^/]+)", "h_wa_ob_cancel")
_r("POST", r"/api/messaging/telegram/onboarding/start", "h_tg_ob_start")
_r("GET", r"/api/messaging/telegram/onboarding/(?P<pairing_id>[^/]+)", "h_tg_ob_status")
_r("POST", r"/api/messaging/telegram/onboarding/(?P<pairing_id>[^/]+)/apply", "h_tg_ob_apply")
_r("DELETE", r"/api/messaging/telegram/onboarding/(?P<pairing_id>[^/]+)", "h_tg_ob_cancel")
_r("GET", r"/api/memory", "h_memory")
_r("GET", r"/api/memory/provider", "h_memory")
_r("GET", r"/api/analytics", "h_analytics")
_r("GET", r"/openapi.json", "h_openapi")
_r("GET", r"/api/analytics/usage", "h_analytics")
_r("GET", r"/api/analytics/models", "h_analytics_models")
_r("GET", r"/api/files", "h_files")
_r("GET", r"/api/files/read", "h_files_read")
# Reference ``GET /api/media/proxy`` (#74564): an allowlisted, bounded image
# fetch for a client that cannot reach the generated-media CDN itself. Not an
# open proxy — see ``h_media_proxy``. ``GET /api/media`` (local file read)
# remains a typed gate above.
_r("GET", r"/api/media/proxy", "h_media_proxy")
_r("DELETE", r"/api/files", "files_delete")
_r("GET", r"/api/gateway", "h_gateway")
# Read-only method-symmetric alias: the SPA reads ``/api/gateway``; a
# ``/api/gateway/status`` GET returns the same gateway/process status body so
# the surface is symmetric with the mutating ``POST /api/gateway/*`` family.
_r("GET", r"/api/gateway/status", "h_gateway")
_r("GET", r"/api/gateway/rpc", "h_gateway_rpc_methods")
_r("POST", r"/api/gateway/rpc", "h_gateway_rpc")
_r("POST", r"/api/gateway/drain", "h_gateway_drain")
# W13 P0 route parity (no vendor sync required). ``GET /api/gateway/migrate/plan``
# is the read-only multiplex preflight the reference SPA's
# ``api.getGatewayMigratePlan`` calls (reference web_routers/actions.py:147); it
# returns the real vendored ``MigrationPlan.to_dict()``. The companion
# ``POST /api/gateway/migrate`` stays an operator-owned typed refusal (GATED
# below), so a read never fabricates a migration.
_r("GET", r"/api/gateway/migrate/plan", "h_gateway_migrate_plan")
# Upstream backend migration (legacy Hermes dashboard -> gateway Webapp). Qubit
# has no legacy Hermes backend source; plan/status are honest read-only no-op
# answers and apply/restore are typed operator-owned refusals.
_r("GET", r"/api/gateway/migrate/backends/plan",
   "h_gateway_migrate_backends_plan")
_r("POST", r"/api/gateway/migrate/backends/apply",
   "h_gateway_migrate_backends_apply")
_r("POST", r"/api/gateway/migrate/backends/restore",
   "h_gateway_migrate_backends_restore")
_r("GET", r"/api/gateway/migrate/backends/status",
   "h_gateway_migrate_backends_status")
# Reference ``GET /api/host/identity`` (web_routers/status.py:122): proves WHO
# owns this port. Served on the session-token-gated ``/agent`` compat surface
# (``webui._qubit_api`` enforces ``X-Qubit-Session-Token`` before dispatch), so
# the reference's per-route ``_require_token`` is the same one gate.
_r("GET", r"/api/host/identity", "h_host_identity")
# The redacted OAuth provider catalog is registered in the GATED authority table
# below (as a real handler, like ``blueprints``/``delivery``) so the proxy-first
# read path cannot serve the fork's raw record (legacy portal host + token
# fragment). See the GET /api/providers/oauth row there.
# Live OAuth login family (owner decision: port the device-code dance 1:1 from
# the vendored router instead of the OAUTH_MANUAL_HANDOFF refusal). Start is a
# non-destructive login initiation (no confirm gate, like the reference);
# disconnect clears credentials and stages through the one confirm path.
_r("GET", r"/api/providers/oauth/(?P<provider_id>[^/]+)/accounts",
   "h_oauth_accounts")
_r("DELETE", r"/api/providers/oauth/(?P<provider_id>[^/]+)/accounts/(?P<entry_id>[^/]+)",
   "h_oauth_account_delete")
_r("DELETE", r"/api/providers/oauth/(?P<provider_id>[^/]+)/accounts",
   "h_oauth_account_delete")
_r("POST", r"/api/providers/oauth/(?P<provider_id>[^/]+)/start", "h_oauth_start")
_r("POST", r"/api/providers/oauth/(?P<provider_id>[^/]+)/submit", "h_oauth_submit")
_r("GET", r"/api/providers/oauth/(?P<provider_id>[^/]+)/poll/(?P<session_id>[^/]+)",
   "h_oauth_poll")
_r("DELETE", r"/api/providers/oauth/sessions/(?P<id>[^/]+)", "h_oauth_cancel")
_r("DELETE", r"/api/providers/oauth/(?P<id>[^/]+)", "h_oauth_disconnect")
_r("GET", r"/api/curator", "h_curator")
# M4: the tower. Read-only; the plugin renders it and nothing else.
_r("GET", r"/api/office/tower", "h_office_tower")
# The deterministic 100-floor/5-wing static world projection. Read-only; it
# reads the shipped templates, opens no store and writes nothing. Registered
# before any office catch-all so `/world/tower` is never read as a seat id.
_r("GET", r"/api/office/world/tower-plan", "h_office_world_tower")
# --- Business OS (War Room / roles / agent controls) -----------------------
# The owner-only Business UI bridge. Reads project the durable Business OS
# rows; mutations require the explicit owner intent and never publish, spend,
# contact or call an external platform. The same routes are reachable from the
# Office shell through its `/agent/api` prefix. Registered before any catch-all
# office route so a business path is never read as an office seat id.
# P3-05 command center: a read-only projection over the real tower, roster,
# tasks, sessions and approvals. Search is bounded; counts are derived from
# rows, and each source degrades to a typed unavailable state.
_r("GET", r"/api/office/business/command-center", "h_business_command_center")
_r("GET", r"/api/office/business/panel-inventory", "h_business_panel_inventory")
# P4-07 operator timeline: a read-only causal projection of the durable
# events/jobs/checkpoints/approvals/artifacts/ledger/tool rows. Status
# derives from the job row; completed requires an artifact/receipt and
# an unverified claim stays unknown. replay=1 is a labelled simulation
# with effects stubbed; the route never writes or resumes anything.
_r("GET", r"/api/office/business/operator/timeline",
   "h_business_operator_timeline")
_r("GET", r"/api/office/business/overview", "h_business_overview")
# Owner-gated, idempotent: creates the local Personal scope and imports the
# office seat roster as Business OS control records on first use. The Office
# Agent Controls drawer calls this when a clicked seat has no linked agent.
_r("POST", r"/api/office/business/bootstrap", "h_business_bootstrap")
_r("GET", r"/api/office/business/directory", "h_business_directory")
_r("GET", r"/api/office/business/roles", "h_business_roles")
_r("GET", r"/api/office/business/org/floors", "h_business_floors")
# The 100-floor tower as room scenes: a read-only projection over the shipped
# floor/room templates (fixed 16x12 cells, six desk slots per cell). It is
# explicitly unstaffed, so the Office scene can render empty desks rather than
# inventing agents.
_r("GET", r"/api/office/world/tower", "h_world_tower")
_r("GET", r"/api/office/world/outside", "h_world_outside")
_r("GET", r"/api/office/business/warroom/sessions", "h_business_warroom_list")
_r("POST", r"/api/office/business/warroom/sessions", "h_business_warroom_create")
# Owner-gated bootstrap of the Etsy digital-shop pilot. Idempotent: one
# pending War Room session; it never approves, creates tasks, publishes or
# spends. Registered before the parameterized session routes.
_r("POST", r"/api/office/business/warroom/etsy-pilot",
   "h_business_warroom_etsy_pilot")
# Etsy OAuth connection (connection only; never a listing, publish or spend).
# The status read is safe and non-mutating; authorize/complete/disconnect are
# owner-gated in the handler and never echo a code, verifier or token.
_r("GET", r"/api/office/business/etsy/status", "h_business_etsy_status")
_r("POST", r"/api/office/business/etsy/authorize", "h_business_etsy_authorize")
_r("POST", r"/api/office/business/etsy/complete", "h_business_etsy_complete")
_r("POST", r"/api/office/business/etsy/disconnect",
   "h_business_etsy_disconnect")
_r("GET", r"/api/office/business/warroom/sessions/(?P<id>[^/]+)",
   "h_business_warroom_get")
_r("POST", r"/api/office/business/warroom/sessions/(?P<id>[^/]+)/sources",
   "h_business_warroom_source_add")
_r("POST", r"/api/office/business/warroom/sessions/(?P<id>[^/]+)/evidence",
   "h_business_warroom_evidence_add")
# Owner-gated, idempotent research run. Appends the provider's source URLs and
# labelled claims only; no decision, task, approval, publish, spend or contact.
_r("POST", r"/api/office/business/warroom/sessions/(?P<id>[^/]+)/research",
   "h_business_warroom_research")
_r("POST", r"/api/office/business/warroom/sessions/(?P<id>[^/]+)/arguments",
   "h_business_warroom_argument_add")
_r("POST", r"/api/office/business/warroom/sessions/(?P<id>[^/]+)/decisions",
   "h_business_warroom_decide")
_r("POST", r"/api/office/business/warroom/sessions/(?P<id>[^/]+)/tasks",
   "h_business_warroom_tasks_create")
_r("POST", r"/api/office/business/agents/world-assign",
   "h_business_agents_assign_world")
_r("GET", r"/api/office/business/agents", "h_business_agents_list")
_r("GET", r"/api/office/business/agents/(?P<id>[^/]+)/audit",
   "h_business_agent_audit")
# Effective-state projection (P2-07): read-only, tenant-gated. It composes the
# real agent/identity/lease/budget/approval/audit stores; it never writes and
# never serves a value the stores do not carry.
_r("GET", r"/api/office/business/agents/(?P<id>[^/]+)/effective",
   "h_business_agent_effective")
_r("GET", r"/api/office/business/agents/(?P<id>[^/]+)", "h_business_agent_get")
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/update",
   "h_business_agent_update")
# Read-only turn preview: owner-gated, validates the control plane and returns
# the plan. It never starts a turn, spends, writes usage/audit or calls a model.
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/preview",
   "h_business_agent_preview")
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/pause",
   "h_business_agent_pause")
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/resume",
   "h_business_agent_resume")
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/stop",
   "h_business_agent_stop")
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/takeover",
   "h_business_agent_takeover")
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/revoke",
   "h_business_agent_revoke")
_r("POST", r"/api/office/business/agents/(?P<id>[^/]+)/archive",
   "h_business_agent_archive")
# The office theme payload (tokens, slice descriptors, local asset base). A
# read: it never serves the atlas bytes (those come from the pack root through
# the static handler) and never writes.
_r("GET", r"/api/office/theme", "h_office_theme")
# --- Habblaud office-client compat surface (see handlers above) ------------
# The vendored office client requests these paths through the api-bridge, which
# rewrites them onto /agent/api/office/habblaud/<path>. Every sub-path the
# bundle can reach is bound here so a request never lands on the bare "no
# compat route" 404. Reads answer real Qubit state; unsupported actions are
# typed refusals. Specific patterns precede any wildcard catch-all.
_r("GET", r"/api/office/habblaud/access", "h_office_habblaud_access")
# Connection/store status, a one-shot JSON snapshot, and the list reads. These
# are exact paths, so they cannot be swallowed by the ``<id>`` patterns below.
_r("GET", r"/api/office/habblaud/status", "h_office_habblaud_status")
_r("GET", r"/api/office/habblaud/snapshot", "h_office_habblaud_snapshot")
_r("GET", r"/api/office/habblaud/rooms", "h_office_habblaud_rooms")
_r("GET", r"/api/office/habblaud/agents", "h_office_habblaud_agents")
# The agents panel (seats grouped by division, from agency_org). Registered
# BEFORE the ``agents/<id>`` read below, which would otherwise resolve
# ``panel`` as an agent id and 404 it as a missing seat.
_r("GET", r"/api/office/habblaud/agents/panel",
   "h_office_habblaud_agents_panel")
_r("GET", r"/api/office/habblaud/permissions", "h_office_habblaud_permissions")
_r("GET", r"/api/office/habblaud/messages", "h_office_habblaud_messages")
_r("POST", r"/api/office/habblaud/spawn", "h_office_habblaud_spawn")
# Per-seat model routing. Registered BEFORE the ``agents/<id>`` read and the
# ``agents/<id>/<sub>`` catch-all below, because both would otherwise swallow
# this path (a regex alternation matches the first pattern that fits, and
# ``model`` also satisfies the generic ``<sub>`` slot).
_r("GET", r"/api/office/habblaud/agents/(?P<id>[^/]+)/model",
   "h_office_habblaud_agent_model")
_r("POST", r"/api/office/habblaud/agents/(?P<id>[^/]+)/model",
   "h_office_habblaud_agent_model_set")
_r("GET", r"/api/office/habblaud/agents/(?P<id>[^/]+)", "h_office_habblaud_agent")
_r("GET", r"/api/office/habblaud/sessions/recent",
   "h_office_habblaud_sessions_recent")
_r("GET", r"/api/office/habblaud/timeline/days",
   "h_office_habblaud_timeline_days")
_r("GET", r"/api/office/habblaud/timeline/(?P<day>[^/]+)",
   "h_office_habblaud_timeline_day")
_r("GET", r"/api/office/habblaud/stats/days", "h_office_habblaud_stats_days")
_r("GET", r"/api/office/habblaud/stats", "h_office_habblaud_stats_day")
_r("GET", r"/api/office/habblaud/spawn/folders",
   "h_office_habblaud_spawn_folders")
# After the exact `folders` route so it cannot be read as a task id.
_r("GET", r"/api/office/habblaud/spawn/(?P<id>[^/]+)",
   "h_office_habblaud_spawn_status")
_r("GET", r"/api/office/habblaud/dictation", "h_office_habblaud_dictation")
_r("GET", r"/api/office/habblaud/dictation/(?P<id>[^/]+)",
   "h_office_habblaud_refuse")
_r("GET", r"/api/office/habblaud/permissions/(?P<id>[^/]+)",
   "h_office_habblaud_permission")
_r("GET", r"/api/office/habblaud/messages/(?P<id>[^/]+)",
   "h_office_habblaud_message")
_r("POST", r"/api/office/habblaud/updates/check",
   "h_office_habblaud_updates_check")
_r("POST", r"/api/office/habblaud/demo", "h_office_habblaud_demo")
_r("POST", r"/api/office/habblaud/rooms/rename",
   "h_office_habblaud_rooms_rename")
_r("POST", r"/api/office/habblaud/remote/logout", "h_office_habblaud_logout")
# The deliveries registry exists in Habblaud but not in Qubit: a typed empty
# refusal (not a 404), so the client reports "no deliveries" honestly.
_r("GET", r"/api/office/habblaud/deliveries", "h_office_habblaud_deliveries")
_r("GET", r"/api/office/habblaud/deliveries/file/(?P<id>[^/]+)",
   "h_office_habblaud_refuse", "implemented")
# Everything else the client can reach: PTY/terminal control, takeover, stop,
# character edit, sessions terminal, spawn + attachments, permission decision,
# message send, dictation write. All are typed refusals (or C4-staged for the
# org mutations), matched last so the specific reads above win.
_r("PUT", r"/api/office/habblaud/agents/(?P<id>[^/]+)/character",
   "h_office_habblaud_character")
_r("DELETE", r"/api/office/habblaud/agents/(?P<id>[^/]+)/character",
   "h_office_habblaud_character_reset")
_r("POST", r"/api/office/habblaud/agents/(?P<id>[^/]+)/(?P<sub>[^/]+)",
   "h_office_habblaud_refuse")
_r("POST", r"/api/office/habblaud/sessions/(?P<a>[^/]+)/(?P<b>[^/]+)/terminal",
   "h_office_habblaud_refuse")
_r("POST", r"/api/office/habblaud/permissions/(?P<id>[^/]+)/decision",
   "h_office_habblaud_permission_decision")
_r("GET", r"/api/office/habblaud/permissions/(?P<id>[^/]+)/decision",
   "h_office_habblaud_refuse")
_r("POST", r"/api/office/habblaud/messages", "h_office_habblaud_message_send")
_r("POST", r"/api/office/habblaud/dictation/(?P<id>[^/]+)",
   "h_office_habblaud_refuse")
_r("POST", r"/api/office/habblaud/dictation", "h_office_habblaud_refuse")
_r("POST", r"/api/office/habblaud/spawn/attachments",
   "h_office_habblaud_refuse")
# (POST /api/office/habblaud/spawn is a real queued-task route, registered
# above; it is intentionally not part of this typed-refusal block.)
_r("POST", r"/api/office/habblaud/pty/(?P<id>[^/]+)/(?P<sub>[^/]+)",
   "h_office_habblaud_refuse")
_r("POST", r"/api/office/habblaud/pty", "h_office_habblaud_refuse")
_r("GET", r"/api/office/habblaud/pty/(?P<id>[^/]+)/stream",
   "h_office_habblaud_refuse")
_r("POST", r"/api/office/habblaud/(?P<sub>.+)", "h_office_habblaud_refuse")
# Real on-demand curator control (persisted pause flag + explicit pass). The
# routes are implemented here, ahead of the GATED table, so the operator
# controls are real rather than the old CURATOR_ON_DEMAND refusal.
_r("PUT", r"/api/curator/paused", "h_curator_paused")
_r("POST", r"/api/curator/run", "h_curator_run")
_r("GET", r"/api/env", "h_env")
_r("GET", r"/api/ops/hooks", "h_hooks")
_r("POST", r"/api/ops/hooks", "h_hooks_create")
_r("PUT", r"/api/ops/hooks", "h_hooks_update")
_r("GET", r"/api/ops/checkpoints", "h_ckpt")
_r("GET", r"/api/ops", "h_ops_catalog")
_r("GET", r"/api/ops/approvals", "h_approvals_list")
_r("POST", r"/api/ops/run", "h_ops_run")
_r("POST", r"/api/ops/confirm", "h_ops_confirm")
_r("POST", r"/api/ops/cancel", "h_ops_cancel")
# Specific ops mutations must precede the generic `/api/ops/<name>` dispatch,
# otherwise they are swallowed by h_ops and answer OPS_UNKNOWN instead of their
# real operation / typed gate.
_r("POST", r"/api/ops/debug-share", "debug_share")
_r("POST", r"/api/ops/import-upload", "__gate__", "gated", _GATE_IMPORT_REVIEW)
# BE-TRANSFER: backup chunk + transfer upload/profile/restore routes (real
# confined Qubit portable/profile stores; typed refusals and confirm gates).
_r("GET", r"/api/ops/backup/chunk", "h_backup_chunk")
_r("POST", r"/api/ops/transfer/chunk", "h_transfer_chunk")
_r("POST", r"/api/ops/transfer/pack", "h_transfer_pack")
_r("POST", r"/api/ops/transfer/pack/discard", "h_transfer_pack_discard")
_r("GET", r"/api/ops/transfer/profiles", "h_transfer_profiles")
_r("POST", r"/api/ops/transfer/profiles", "h_transfer_profiles_receive")
_r("GET", r"/api/ops/transfer/profiles/status", "h_transfer_profiles_status")
_r("POST", r"/api/ops/transfer/profiles/undo", "h_transfer_profiles_undo")
_r("POST", r"/api/ops/transfer/restore", "h_transfer_restore")
_r("GET", r"/api/ops/(?P<name>[a-z-]+)", "h_ops")
_r("POST", r"/api/ops/(?P<name>[a-z-]+)", "h_ops")
_r("DELETE", r"/api/ops/hooks", "hooks_delete")
_r("GET", r"/api/plugins/kanban/events", "h_plugin_kanban_events")
# Vendored dashboard plugin fleet (qubit-achievements + kanban). Real
# backends live in voicebridge/qubit_plugins.py and read the same local
# session history / kanban DB the Qubit-owned Qubit runtime uses. Read routes
# precede the GATED kanban write wildcard below so they are never shadowed.
_r("GET", r"/api/plugins/qubit-achievements/achievements",
   "h_plugin_achievements")
_r("GET", r"/api/plugins/qubit-achievements/scan-status",
   "h_plugin_achievements_scan_status")
_r("GET", r"/api/plugins/qubit-achievements/recent-unlocks",
   "h_plugin_achievements_recent_unlocks")
_r("GET", r"/api/plugins/qubit-achievements/sessions/(?P<session_id>[^/]+)/badges",
   "h_plugin_achievements_session_badges")
_r("POST", r"/api/plugins/qubit-achievements/rescan",
   "h_plugin_achievements_rescan")
_r("POST", r"/api/plugins/qubit-achievements/reset-state",
   "h_plugin_achievements_reset_state")
_r("GET", r"/api/plugins/kanban/board", "h_plugin_kanban_board")
# memory-wiki READ surface (installed user dashboard plugin): the plugin's
# own core against a read-only Qubit state.db. Same shapes as its API.
_r("GET", r"/api/plugins/memory-wiki/overview", "h_memwiki_overview")
_r("GET", r"/api/plugins/memory-wiki/subjects", "h_memwiki_subjects")
_r("GET", r"/api/plugins/memory-wiki/subjects/(?P<slug>[^/]+)",
   "h_memwiki_subject")
_r("GET", r"/api/plugins/memory-wiki/days", "h_memwiki_days")
_r("GET", r"/api/plugins/memory-wiki/days/(?P<date>[^/]+)", "h_memwiki_day")
_r("GET", r"/api/plugins/kanban/tasks/(?P<task_id>[^/]+)", "h_plugin_kanban_task")
_r("GET", r"/api/plugins/kanban/stats", "h_plugin_kanban_stats")
_r("GET", r"/api/plugins/kanban/assignees", "h_plugin_kanban_assignees")
_r("GET", r"/api/plugins/kanban/boards", "h_plugin_kanban_boards")
_r("GET", r"/api/plugins/kanban/config", "h_plugin_kanban_config")
_r("GET", r"/api/plugins/kanban/projects", "h_plugin_kanban_projects")
_r("GET", r"/api/plugins/kanban/workers/active", "h_plugin_kanban_workers")
_r("GET", r"/api/plugins/kanban/diagnostics", "h_plugin_kanban_diagnostics")
_r("GET", r"/api/plugins/kanban/model-options", "h_plugin_kanban_model_options")
_r("GET", r"/api/plugins/kanban/home-channels", "h_plugin_kanban_home_channels")
_r("GET", r"/api/plugins/kanban/tasks/(?P<task_id>[^/]+)/log",
   "h_plugin_kanban_task_log")
_r("GET", r"/api/plugins/kanban/tasks/(?P<task_id>[^/]+)/attachments",
   "h_plugin_kanban_task_attachments")
_r("GET", r"/api/plugins/kanban/runs/(?P<run_id>[^/]+)/inspect",
   "h_plugin_kanban_run_inspect")
_r("GET", r"/api/plugins/kanban/runs/(?P<run_id>[^/]+)",
   "h_plugin_kanban_run")
_r("GET", r"/api/plugins/kanban/profiles", "h_plugin_kanban_profiles")
_r("GET", r"/api/plugins/kanban/orchestration",
   "h_plugin_kanban_orchestration")
# Board columns + manual-move allow-list. The vendored plugin's one real
# WORKFLOW read was not mirrored here, so the dashboard's board settings tab
# got a bare no-compat-route 404 even though the same module owns the data.
_r("GET", r"/api/plugins/kanban/workflow", "h_plugin_kanban_workflow")
# Binary-capable attachment download. The vendored dashboard calls
# GET /api/plugins/kanban/attachments/{id} and downloads the bytes; the compat
# dispatcher is a JSON surface, so the handler serves the SAME vendored kanban
# store as the attachments listing, base64-encoded with real filename/type.
# No dead 404: a missing attachment is a typed PLUGIN_HTTP 404.
_r("GET", r"/api/plugins/kanban/attachments/(?P<attachment_id>[^/]+)",
   "h_plugin_kanban_attachment_download")
# Kanban WRITE surface -> the SAME authoritative native board store the read
# routes above synthesize from. Registered BEFORE the blanket
# ``_GATE_KANBAN_WRITE`` block so the real board/task controls dispatch to a
# native-backed handler through the shared confirm/audit/e-stop path instead of
# a dead 403. Routes with no native-schema equivalent remain gated (and name
# the CLI/voice/overlay counterpart) rather than silently no-op.
_r("POST", r"/api/plugins/kanban/boards", "h_plugin_kanban_boards_create")
_r("POST", r"/api/plugins/kanban/tasks", "h_plugin_kanban_tasks_create")
_r("PATCH", r"/api/plugins/kanban/tasks/(?P<task_id>[^/]+)",
   "h_plugin_kanban_tasks_patch")
_r("DELETE", r"/api/plugins/kanban/tasks/(?P<task_id>[^/]+)",
   "h_plugin_kanban_tasks_delete")
_r("POST", r"/api/plugins/kanban/tasks/bulk", "h_plugin_kanban_tasks_bulk")
_r("POST", r"/api/plugins/kanban/tasks/(?P<task_id>[^/]+)/comments",
   "h_plugin_kanban_tasks_comment")
_r("POST", r"/api/plugins/kanban/links", "h_plugin_kanban_link")
_r("DELETE", r"/api/plugins/kanban/links", "h_plugin_kanban_unlink")
# Installed user dashboard plugin ``obsidian-memory``: its GET reads proxy
# straight to the vendored plugin router (non-gated, fork-declared), so only the
# WRITE/explicit-action rows are declared here. PUT drives the plugin's own
# ``update_note`` (and creates a new note when the name is unknown); POST
# ``/refresh`` forces its vault rescans. Both reuse the in-process fork router
# the reads already hit — no plugin cache split, no second authority.
_r("PUT", r"/api/plugins/obsidian-memory/notes/(?P<name>.+)",
   "h_plugin_obsidian_note_put")
# Nested-path READ. The plugin declares its read route as
# ``/notes/{name:path}`` (api.py:206) and keys notes by vault-relative path
# (api.py:127), so it natively serves a note inside a subfolder. Its OpenAPI
# schema, however, renders that parameter as a plain ``{name}`` string, so
# ``qubit_asgi._template_re`` (qubit_asgi.py:145) compiles ``[^/]+`` -- which
# cannot match ``AI_Brain/YouTube/x.md``. ``known_route`` therefore reports the
# nested path as unserved, the GET is never proxied, and it fell through to a
# bare "no compat route" 404. This row drives the SAME in-process plugin router
# the flat read proxies to, so a nested note is read by the plugin's own
# ``get_note`` -- never reimplemented -- and a flat note still proxies first
# (this handler only runs once ``known_route`` already rejected the path).
_r("GET", r"/api/plugins/obsidian-memory/notes/(?P<name>.+)",
   "h_plugin_obsidian_note_get")
_r("GET", r"/api/plugins/obsidian-memory/(?P<view>vaults|notes|graph|folders|tags)",
   "h_plugin_obsidian_view")
_r("POST", r"/api/plugins/obsidian-memory/refresh", "h_plugin_obsidian_refresh")
_r("POST", r"/api/plugins/obsidian-memory/trash", "h_plugin_obsidian_note_trash")
# Discovery for the vendored plugin fleet. The existing
# /api/dashboard/plugins response stays fixed to the Qubit overlay set; this
# additive view reports the vendored manifests without changing that contract.
_r("GET", r"/api/dashboard/plugins/fleet", "h_plugin_fleet")
_r("POST", r"/api/qubit/chat", "h_chat_turn")
# Qubit-safe streaming chat. ``stream`` disposition: the handler yields SSE
# frames (``h_chat_stream``) rather than a JSON envelope, so webui's dispatcher
# owns the socket while THIS table stays the single route authority.
_r("POST", r"/api/qubit/chat/stream", "h_chat_stream", "stream")
# Qubit-safe chat transport: persisted sessions + a PTY-shaped, agent-backed
# terminal frame. Literal rows precede the parameterized session id so
# /sessions/import and /sessions/<id> never collide. No shell/PTY is spawned.
_r("GET", r"/api/qubit/chat/sessions", "h_chat_sessions_list")
_r("POST", r"/api/qubit/chat/sessions/import", "h_chat_session_import")
_r("POST", r"/api/qubit/chat/sessions", "h_chat_session_create")
_r("POST", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/continue", "h_chat_continue_history")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/approval", "h_chat_approval")
_r("POST", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/approval", "h_chat_approval_respond")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/messages",
   "h_chat_session_messages")
# S5 projection reads: specific subpaths precede the bare session-id row.
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/activity",
   "h_chat_session_activity")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/drafts",
   "h_chat_session_drafts")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/draft",
   "h_chat_session_draft_content")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/comments",
   "h_chat_session_comments")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/ci",
   "h_chat_session_ci")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/export",
   "h_chat_session_export")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)", "h_chat_session_show")
_r("PATCH", r"/api/qubit/chat/sessions/(?P<id>[^/]+)", "h_chat_session_patch")
_r("GET", r"/api/qubit/chat/sessions/(?P<id>[^/]+)/terminal-model", "h_chat_terminal_model_status")
_r("DELETE", r"/api/qubit/chat/sessions/(?P<id>[^/]+)",
   "h_chat_session_delete")
_r("POST", r"/api/qubit/chat/cancel", "h_chat_cancel")
_r("POST", r"/api/qubit/chat/recover", "h_chat_recover")
_r("POST", r"/api/qubit/chat/retry", "h_chat_retry")
_r("POST", r"/api/qubit/chat/vision", "h_chat_vision")
_r("POST", r"/api/qubit/chat/image", "h_chat_image")
_r("POST", r"/api/qubit/chat/file", "h_chat_file")
_r("POST", r"/api/qubit/chat/pty", "h_chat_pty")
_r("GET", r"/api/dashboard/plugins", "h_plugins")
# Real local plugin catalog (D-1): every entry has a real manifest + loader +
# provenance. The upstream remote curated index is a typed BLOCKED_REMOTE_PLUGIN
# refusal, never fetched. The detail route adds validation + dependency checks.
_r("GET", r"/api/dashboard/plugins/catalog", "plugins_catalog")
_r("GET", r"/api/dashboard/plugins/catalog/(?P<id>.+)", "plugin_catalog_detail")
_r("POST", r"/api/dashboard/plugins/reload", "plugins_reload")
# Plugin auto-update state (plugins.auto_apply + gateway check cadence). Real
# persisted settings read/write; the update-all action itself stays under the
# remote-source gate because it fetches plugin code.
_r("GET", r"/api/dashboard/plugins/auto-update", "h_plugins_auto_update_get")
_r("PUT", r"/api/dashboard/plugins/auto-update", "h_plugins_auto_update_set")
_r("GET", r"/api/dashboard/themes", "h_themes")
_r("GET", r"/api/dashboard/theme", "h_theme_get")
_r("PUT", r"/api/dashboard/theme", "h_theme_set")

# Packet 8U read surfaces: scoped Git / Files / Audio (audit §1 absent reads)
_r("GET", r"/api/git/status", "h_git_status")
_r("GET", r"/api/git/log", "h_git_log")
_r("GET", r"/api/git/diff", "h_git_diff")
_r("GET", r"/api/git/show", "h_git_show")
_r("GET", r"/api/git/review/diff", "h_git_file_diff")
_r("GET", r"/api/git/file-diff", "h_git_file_diff")
_r("GET", r"/api/git/worktrees", "h_git_worktrees")
_r("GET", r"/api/git/branches", "h_git_branches")
_r("GET", r"/api/git/base-branches", "h_git_base_branches")
_r("GET", r"/api/git/review/list", "h_git_review_list")
_r("GET", r"/api/git/review/commit-context", "h_git_review_commit_context")
_r("GET", r"/api/git/review/rev-parse", "h_git_review_rev_parse")
_r("GET", r"/api/fs/list", "h_fs_list")
_r("GET", r"/api/fs/tree", "h_fs_tree")
_r("GET", r"/api/fs/stat", "h_fs_stat")
_r("GET", r"/api/fs/read", "h_fs_read_text")
_r("GET", r"/api/fs/read-text", "h_fs_read_text")
_r("GET", r"/api/fs/read-data-url", "h_fs_read_data_url")
_r("GET", r"/api/fs/git-root", "h_fs_git_root")
_r("GET", r"/api/fs/default-cwd", "h_fs_default_cwd")
_r("GET", r"/api/audio/status", "h_audio_status")
_r("GET", r"/api/audio/list", "h_audio_devices")
_r("GET", r"/api/audio/devices", "h_audio_devices")
_r("GET", r"/api/audio/voice-config", "h_audio_voice_config")
# Non-secret GPT-Live readiness (reference audio.py:167); the session-creation
# POST stays a typed vendor-direct refusal in the GATED table.
_r("GET", r"/api/audio/voice-live/status", "h_audio_voice_live_status")
_r("POST", r"/api/audio/transcribe", "h_audio_transcribe")
_r("GET", r"/api/audio/stt/status", "h_audio_stt_status")
_r("POST", r"/api/audio/speak", "h_audio_speak")

# Packet 8U closure: local-models reads, custom endpoints, profile reads,
# tools/learning reads, auth providers (audit §1A absent reads).
_r("GET", r"/api/local-models/status", "h_local_models_status")
_r("GET", r"/api/local-models/hardware", "h_local_models_hardware")
_r("GET", r"/api/local-models/catalog", "h_local_models_catalog")
_r("GET", r"/api/local-models/jobs/(?P<id>[^/]+)", "h_local_models_job_show")
_r("GET", r"/api/local-models/jobs", "h_local_models_jobs")
_r("POST", r"/api/local-models/runtime/install", "h_local_models_runtime_install")
_r("POST", r"/api/local-models/download", "h_local_models_download")
_r("POST", r"/api/local-models/download/pause",
   "h_local_models_download_pause")
_r("POST", r"/api/local-models/download/resume",
   "h_local_models_download_resume")
_r("DELETE", r"/api/local-models/models/(?P<model_id>[^/]+)",
   "h_local_models_delete")
_r("POST", r"/api/local-models/quickstart", "h_local_models_quickstart")
_r("POST", r"/api/local-models/server", "h_local_models_server")
_r("POST", r"/api/local-models/eject", "h_local_models_eject")
_r("POST", r"/api/local-models/activate", "h_local_models_activate")
_r("POST", r"/api/local-models/sideload", "h_local_models_sideload")
_r("GET", r"/api/local-models/search/files", "h_local_models_search_files")
_r("GET", r"/api/local-models/search", "h_local_models_search")
_r("POST", r"/api/local-models/download-browsed",
   "h_local_models_download_browsed")
_r("GET", r"/api/providers/custom-endpoints", "h_custom_endpoints")
_r("GET", r"/api/profiles/sessions/sidebar", "h_profiles_sessions_sidebar")
_r("GET", r"/api/profiles/sessions", "h_profiles_sessions")
_r("GET", r"/api/profiles/projects/tree", "h_profiles_projects_tree")
# v0.21.5 chat workspace picker backend: real read over the canonical Qubit
# project registry (the vendored router read per-profile projects.db; Qubit's
# one registry is the same authority). Read-only, never a fabricated list.
_r("GET", r"/api/chat/workspaces", "h_chat_workspaces")
# Unified slash catalog for /qubit-chat (parity with the /chat terminal
# palette): read-only aggregation over the canonical slash registry plus the
# skills/plugins/mcp/toolset list authorities. Never fork-proxied (see
# webui.QUBIT_READ_AUTHORITY).
_r("GET", r"/api/chat/slash-commands", "h_chat_slash_commands")
_r("POST", r"/api/profiles", "h_profile_create")
_r("GET", r"/api/tools/terminal/backends", "h_terminal_backends")
_r("GET", r"/api/tools/computer-use/status", "h_computer_use_status")
_r("GET", r"/api/learning/graph", "h_learning_graph")
_r("GET", r"/api/learning/node", "h_learning_node")
_r("PUT", r"/api/learning/node", "h_learning_node_update")
_r("DELETE", r"/api/learning/node", "h_learning_node_delete")
_r("GET", r"/api/auth/providers", "h_auth_providers")
# Qubit-owned dashboard auth flow (loopback identity + native handshake).
_r("GET", r"/login", "h_login_page")
_r("GET", r"/auth/login", "h_auth_login")
_r("GET", r"/auth/native/authorize", "h_auth_native_authorize")
_r("GET", r"/auth/callback", "h_auth_callback")
_r("POST", r"/auth/password-login", "h_auth_password_login")
_r("POST", r"/auth/logout", "h_auth_logout")
_r("POST", r"/api/auth/logout", "h_auth_logout")
_r("POST", r"/auth/native/token", "h_auth_native_token")
_r("POST", r"/auth/native/refresh", "h_auth_native_refresh")

# Qubit delta Wave 3 (D3/D4/D20/D21/D24): file transfer, active recall,
# document extraction, question prompts, and session sharing. Specific paths
# precede parameterized rows so re.fullmatch resolves deterministically.
_r("GET", r"/api/transfers/status", "h_transfers_status")
_r("GET", r"/api/transfers/list", "h_transfers_list")
_r("POST", r"/api/transfers/fetch", "h_transfers_fetch")
_r("POST", r"/api/transfers/plan", "h_transfers_plan")
_r("GET", r"/api/transfers/resume", "h_transfers_resume")
_r("GET", r"/api/recall/status", "h_recall_status")
_r("GET", r"/api/recall/policy", "h_recall_policy_get")
_r("POST", r"/api/recall/policy", "h_recall_policy_set")
_r("GET", r"/api/recall/resolve", "h_recall_resolve")
_r("GET", r"/api/recall", "h_recall_query")
_r("POST", r"/api/recall/update", "h_recall_update")
_r("POST", r"/api/recall/escalate", "h_recall_escalate")
_r("GET", r"/api/documents/status", "h_documents_status")
_r("GET", r"/api/documents/kinds", "h_documents_kinds")
_r("POST", r"/api/documents/extract", "h_documents_extract")
_r("GET", r"/api/ask/status", "h_ask_status")
_r("GET", r"/api/ask/pending", "h_ask_pending")
_r("POST", r"/api/ask/answer", "h_ask_answer")
_r("POST", r"/api/ask", "h_ask_create")
_r("GET", r"/api/shares/status", "h_session_share_status")
_r("GET", r"/api/sessions/shares", "h_session_shares_list")
_r("POST", r"/api/sessions/shares/purge", "h_session_shares_purge")
_r("DELETE", r"/api/sessions/shares/(?P<share_id>[^/]+)",
   "h_session_share_revoke")
_r("POST", r"/api/sessions/(?P<session_id>[^/]+)/share",
   "h_session_share_publish")
# Public, locally-served share view: authenticated by the SHARE token in the
# query (constant-time checked in the module), NOT the dashboard token.
_r("GET", r"/share/(?P<share_id>[^/]+)", "h_share_resolve")

# Agent 5-10 capabilities served at the Qubit-owned /api/qubit/* front door.
# These are NEVER proxied to the fork (qubit_asgi.QUBIT_OWNED_PREFIXES) and
# every handler calls the SAME module the CLI (`qubit gateway`, `qubit
# runtime`, `qubit egress`, `qubit policy`, `qubit usage`, `qubit receipts`,
# `qubit logbook`, `qubit browser`, `qubit local-models`) and voice surfaces
# call: same stores, same redaction, same read-only authority.
_r("GET", r"/api/qubit/gateway/discovery", "h_qubit_gateway_discovery")
_r("GET", r"/api/qubit/agents", "h_agents")
_r("GET", r"/api/qubit/credentials/pool", "h_credentials_pool")
_r("POST", r"/api/qubit/credentials/pool", "h_credentials_pool_add")
_r("DELETE", r"/api/qubit/credentials/pool/(?P<provider>[^/]+)/(?P<index>[0-9]+)",
   "h_credentials_pool_remove")
_r("GET", r"/api/qubit/runtime/discovery", "h_qubit_runtime_discovery")
_r("GET", r"/api/qubit/runtime/marketplace", "h_qubit_runtime_marketplace")
_r("GET", r"/api/qubit/runtime/history", "h_qubit_runtime_history")
_r("GET", r"/api/qubit/runtime/update-report", "h_qubit_runtime_update_report")
_r("GET", r"/api/qubit/runtime/status", "h_qubit_runtime_status")
_r("GET", r"/api/qubit/runtime/images", "h_qubit_runtime_images")
_r("GET", r"/api/qubit/runtime/doctor", "h_qubit_runtime_doctor")
_r("GET", r"/api/qubit/egress/status", "h_qubit_egress_status")
_r("GET", r"/api/qubit/egress/providers", "h_qubit_egress_providers")
_r("GET", r"/api/qubit/egress/check", "h_qubit_egress_check")
_r("GET", r"/api/qubit/policy/conformance", "h_qubit_policy_conformance")
_r("GET", r"/api/qubit/policy/attest", "h_qubit_policy_attest")
_r("GET", r"/api/qubit/hooks/doctor", "h_qubit_hooks_doctor")
_r("GET", r"/api/qubit/usage", "h_qubit_usage")
_r("GET", r"/api/qubit/receipts", "h_qubit_receipts")
_r("GET", r"/api/qubit/logbook", "h_qubit_logbook")
_r("GET", r"/api/qubit/browser/profiles", "h_qubit_browser_profiles")
# S8 — desktop/browser operation routes. Specific paths are literal so they
# precede any broader parameterized row; every handler forwards to the one
# operation-catalog id (shared broker/confirm/e-stop/audit).
_r("GET", r"/api/qubit/desktop/ops", "h_op_computer_ops")
_r("GET", r"/api/qubit/desktop/presentation", "h_op_computer_presentation_status")
_r("POST", r"/api/qubit/desktop/launch", "h_op_computer_launch")
_r("POST", r"/api/qubit/desktop/pip", "h_op_computer_pip")
_r("POST", r"/api/qubit/desktop/present", "h_op_computer_present")
_r("GET", r"/api/qubit/browser/status", "h_op_browser_status")
_r("GET", r"/api/qubit/browser/favicon-cache", "h_op_browser_favicon_cache")
_r("GET", r"/api/qubit/browser/favicon", "h_op_browser_favicon")
_r("POST", r"/api/qubit/browser/download", "h_op_browser_download")
_r("GET", r"/api/qubit/local-models/fallback", "h_qubit_local_models_fallback")
# Update CHECK is a real read-only version probe (the SPA System page calls it
# on mount); it answers the UpdateCheckResponse wire shape, not a blanket
# refusal. The mutating `POST /api/qubit/update` is now a real, confirmed,
# non-destructive handler (git pull --ff-only; dirty worktree refused). Both
# precede the remaining GATED `GET /api/qubit/update.*` alias so the specific
# rows win (audit A29 + objective C).
_r("GET", r"/api/qubit/update/check", "h_qubit_update_check")
_r("GET", r"/api/qubit/update/receipt", "h_qubit_update_receipt")
_r("POST", r"/api/qubit/update/rollback", "h_qubit_update_rollback")
_r("POST", r"/api/qubit/update", "h_qubit_update_apply")

# Wave 2 conversions: previously-blanket mutating refusals now run the real
# Qubit permission/confirmation/audit operation (same module/store as CLI and
# voice). These precede the GATED table so the implemented handler matches.
_r("POST", r"/api/gateway/start", "h_gateway_start")
_r("POST", r"/api/gateway/stop", "h_gateway_stop")
_r("POST", r"/api/gateway/restart", "h_gateway_restart")
_r("POST", r"/api/providers/custom-endpoints", "h_custom_endpoints_write")
_r("POST", r"/api/providers/custom-endpoints/(?P<id>[^/]+)/activate",
   "h_custom_endpoints_activate")
_r("DELETE", r"/api/providers/custom-endpoints/(?P<id>[^/]+)",
   "h_custom_endpoints_delete")
_r("PUT", r"/api/tools/terminal/backend", "h_terminal_backend_set")
_r("POST", r"/api/tools/computer-use/permissions/grant", "h_computer_use_grant")
_r("POST", r"/api/profiles/(?P<name>[^/]+)/export/download",
   "h_profile_export_download")
_r("POST", r"/api/profiles/(?P<name>[^/]+)/export", "h_profile_export")

# Wave 4 genuine gaps: the vendored portal read (de-branded at the Qubit
# boundary) and the dashboard plugin asset route. `GET /api/portal` is added to
# webui.QUBIT_READ_AUTHORITY so this compat handler answers instead of the fork
# proxy (whose payload would carry the upstream portal host verbatim).
_r("GET", r"/api/portal", "h_portal")
# Qubit Cloud machines/agents (latest-Hermes cloud_routes parity, BE-CLOUD).
# The routes delegate to qubit_cli.cloud_agents under the default profile's
# install login and the shared gateway-connections store.
_r("GET", r"/api/cloud/machines", "h_cloud_machines")
_r("POST", r"/api/cloud/machines/refresh", "h_cloud_machines_refresh")
_r("GET", r"/api/cloud/agents", "h_cloud_agents")
_r("POST", r"/api/cloud/agents/(?P<agent_id>[^/]+)/start", "h_cloud_agent_start")
_r("POST", r"/api/cloud/agents/(?P<agent_id>[^/]+)/connect", "h_cloud_agent_connect")
_r("POST", r"/api/cloud/agents/(?P<agent_id>[^/]+)/token", "h_cloud_agent_token")
_r("GET", r"/dashboard-plugins/(?P<plugin_name>[^/]+)/(?P<file_path>.+)",
   "h_plugin_asset")

# Wave 3: skills hub served from the Qubit-reviewed LOCAL catalog (remote
# fetches refused). Specific routes precede the GATED hub wildcard so unknown
# subpaths still fall through to the typed remote refusal.
_r("GET", r"/api/skills/hub/official", "h_skills_hub_official")
_r("GET", r"/api/skills/hub/sources", "h_skills_hub_sources")
_r("GET", r"/api/skills/hub/search", "h_skills_hub_search")
_r("GET", r"/api/skills/hub/preview", "h_skills_hub_preview")
_r("GET", r"/api/skills/hub/scan", "h_skills_hub_scan")
_r("POST", r"/api/skills/hub/install", "h_skills_hub_install")
_r("POST", r"/api/skills/hub/uninstall", "h_skills_hub_uninstall")
_r("POST", r"/api/skills/hub/update", "h_skills_hub_update")

# Wave 3 real reads that must precede the parameterized GATED wildcards:
# provider config (the memory-provider wildcard would otherwise shadow it) and
# the toolset config/model matrix.
# Provider LIST (the reference selector's options URL). Declared here as an
# exact route so it is never swallowed by the parameterized provider wildcard;
# when the vendored fork also declares it, the proxy serves that richer
# discovery, and this stays the compat fallback (one provider, never a 404).
_r("GET", r"/api/memory/providers", "h_memory_providers")
_r("GET", r"/api/memory/providers/(?P<id>[^/]+)/config", "mem_config")
_r("GET", r"/api/tools/toolsets/(?P<id>[^/]+)/config", "toolset_config")
_r("GET", r"/api/tools/toolsets/(?P<id>[^/]+)/models", "toolset_models")
# B-08D: the SPA's toolset env drawer (``{env, profile}``) and the Plugins page
# context-engine control (``{context_engine}``) must reach a handler that
# PERSISTS what they send. Without these rows the generic ``toolset_write``
# wildcard below silently granted a generic permission and dropped the value.
_r("PUT", r"/api/tools/toolsets/(?P<id>[^/]+)/env", "toolset_env_write")
_r("PUT", r"/api/dashboard/plugin-providers", "plugin_providers_write")

# Wave 4 real brokered writes (staged -> confirm -> apply): confined file
# patches, brokered git-write authorizations, and blueprint instantiation.
_r("POST", r"/api/fs/write-text", "h_fs_write_text")
_r("POST", r"/api/fs/rename", "h_fs_rename")
_r("POST", r"/api/files/upload", "h_files_upload")
_r("POST", r"/api/files/upload-stream", "h_files_upload")
_r("POST", r"/api/files/mkdir", "h_files_mkdir")
_r("POST", r"/api/files/ticket", "h_files_ticket")
# Browser clipboard image paste (dashboard -> embedded chat). Hermes serves
# this as a real handler with no gate; the compat surface owns POSTs, so the
# port lives here and writes to QUBIT_HOME/images/ for the TUI's /image.
_r("POST", r"/api/chat/image-upload", "h_chat_image_upload")
_r("POST", r"/api/chat/file-upload", "h_chat_file_upload")
_r("POST", r"/api/chat/media-upload", "h_chat_media_upload")
_r("GET", r"/api/fs/export-report/preflight", "h_export_report_preflight")
_r("POST", r"/api/fs/export-report", "h_export_report")
_r("GET", r"/api/linear/issue", "h_linear_issue")
_r("POST", r"/api/git/review/stage", "h_git_stage")
_r("POST", r"/api/git/review/unstage", "h_git_unstage")
_r("POST", r"/api/git/review/revert", "h_git_revert")
_r("POST", r"/api/git/review/commit", "h_git_commit")
_r("POST", r"/api/git/worktree/add", "h_git_worktree_add")
_r("POST", r"/api/git/worktree/remove", "h_git_worktree_remove")
_r("POST", r"/api/git/branch/switch", "h_git_branch_switch")
_r("GET", r"/api/cron/jobs/paused/(?P<draft_id>[^/]+)",
   "h_cron_paused_target")
_r("POST", r"/api/cron/jobs/paused/(?P<draft_id>[^/]+)",
   "cron_create_paused")
_r("POST", r"/api/cron/jobs/(?P<id>[^/]+)/cancel", "cron_cancel")
_r("POST", r"/api/cron/blueprints/instantiate", "h_blueprint_instantiate")

# Dashboard agent-plugin mutations: the specific typed routes precede the
# blanket `/api/dashboard/agent-plugins/.*` remote gate below. INSTALL runs the
# canonical `plugin_runtime.install` op (reviewed local manifests only; shared
# confirmation journal + e-stop), and enable/disable run the real permission
# toggle. `{name:path}` upstream ids are multi-segment, hence `.+`.
_r("POST", r"/api/dashboard/agent-plugins/install", "h_agent_plugin_install")
_r("POST", r"/api/dashboard/agent-plugins/(?P<id>.+)/enable", "agent_enable")
_r("POST", r"/api/dashboard/agent-plugins/(?P<id>.+)/disable", "agent_disable")
_r("POST", r"/api/dashboard/agent-plugins/(?P<id>.+)/update", "agent_update")

GATED: List[Dict[str, Any]] = [
    ("GET", r"/api/pty", _NO_PTY), ("POST", r"/api/pty", _NO_PTY),
    ("GET", r"/api/ws", _g("WS_SINGLE_PATH",
                           "The upstream tui_gateway WS dialect is not served; Qubit keeps "
                           "one event path (SSE feed + ops). Chat uses Qubit Chat.",
                           "GET /api/events (SSE) + POST /api/qubit/chat")),
    ("POST", r"/api/auth/ws-ticket", _g("WS_SINGLE_PATH",
                           "No WS tickets are minted; Qubit serves no WS gateway dialect. "
                           "Loopback clients use the session token directly.",
                           "GET /api/events (SSE) + POST /api/qubit/chat")),
    ("GET", r"/api/console", _NO_CONSOLE),
    ("POST", r"/api/gateway/migrate", _GATE_GATEWAY_MIGRATE),
    ("GET", r"/api/config/raw", _NO_SECRET),
    ("PUT", r"/api/config/raw", _NO_SECRET),
    ("GET", r"/api/env/reveal", _NO_SECRET),
    ("POST", r"/api/env/reveal", _NO_SECRET),
    # The vendored credential-pool response carries token_preview fragments, so
    # Qubit gates the GET as well as every mutation: secret material never
    # reaches the browser. Operators manage credentials via `qubit auth`.
    ("GET", r"/api/credentials/pool.*", _NO_SECRET),
    ("POST", r"/api/credentials/pool.*", _NO_SECRET),
    ("PUT", r"/api/credentials/pool.*", _NO_SECRET),
    ("DELETE", r"/api/credentials/pool.*", _NO_SECRET),
    # ``POST /api/chat/image-upload`` is a REAL handler, not a typed gate. The
    # vendored fork serves it (``qubit_cli/web_routers/files.py``
    # ``upload_chat_image``): it validates the MIME, caps size, sniffs magic
    # bytes and writes into ``QUBIT_HOME/images/`` so the embedded TUI can read
    # the path. The dashboard's paste handler (``ChatPage`` -> ``uploadChatImage``)
    # calls it directly, so a gate here only broke browser clipboard paste.
    # Gate retired (owner call): browser-held image bytes are exactly the input
    # the real handler exists to accept, and it opens no shell/secret surface.
    # Public Qubit update surface. The specific canonical routes
    # (``GET /api/qubit/update/check``, ``POST /api/qubit/update``,
    # ``POST /api/qubit/update/rollback``) are real handlers registered above;
    # only unknown GET/POST subpaths fall through to this typed gate, so an
    # unrecognized update subpath is never a bare 404. The legacy
    # ``/api/hermes/update.*`` alias was removed entirely (owner directive:
    # no publicly reachable Hermes-named route). The vendored runtime no
    # longer declares it either, so an old client path is an explicit 404 on
    # the Qubit compat path and can never be fork-proxied.
    ("GET", r"/api/qubit/update.*", _NO_UPDATE),
    ("POST", r"/api/qubit/update.*", _NO_UPDATE),

    ("GET", r"/api/ssh/ownership", _g("SSH_OWNERSHIP_OPERATOR",
        "Qubit owns the host shell surface; no remote SSH ownership nonce is "
        "minted or served to the dashboard. Host control stays with the operator.",
        "CLI `qubit setup health` + `qubit doctor` (local, operator-run)")),
    # GET provider/OAuth metadata is served (redacted) by the Qubit compat
    # handler. Registered in this authority table (as a real handler, the same
    # pattern as ``/api/cron/blueprints``) so ``qubit_asgi.gated_path`` keeps
    # the read on the Qubit path: the proxy-first path would return the fork's
    # raw record (legacy portal host + a token fragment).
    ("GET", r"/api/providers/oauth", "h_providers_oauth"),
    # The live login family (start/submit/poll/cancel/disconnect) is
    # implemented above (owner decision: port the device-code dance 1:1), so
    # no blanket POST/poll gate remains here. The memory-provider OAuth
    # status stays manual-handoff (separate surface); the MCP OAuth family
    # is implemented above (Qubit OAuth family) with its own routes.
    # Curator pause/run are real implemented routes above; they are no longer
    # gated here.
    ("GET", r"/api/ops/backup/download", _g("BACKUP_PASSPHRASE",
        "Backup bundles are passphrase-encrypted on creation and never stored "
        "server-side; there is no archive to download. Create one with a "
        "passphrase resupply at confirmation time.",
        "dashboard /ops backup_create + CLI backup (passphrase resupply)")),
    ("POST", r"/api/skills/hub/.*", _NO_REMOTE),
    ("GET", r"/api/skills/hub/.*", _NO_REMOTE),
    ("POST", r"/api/dashboard/agent-plugins/.*", _NO_REMOTE),
    ("GET", r"/api/dashboard/plugin-providers", _g("PLUGIN_PROVIDERS_QUBIT",
        "Plugin providers resolve through the Qubit skill manifest registry.",
        "GET /api/skills + CLI `qubit skills list`")),
    ("GET", r"/api/cron/blueprints", "blueprints"),
    ("GET", r"/api/cron/delivery-targets", "delivery"),
    # ``POST /api/sessions/import|prune|bulk-delete`` and ``DELETE
    # /api/sessions/empty`` are real, confirmation-gated handlers registered
    # in the implemented table ahead of this GATED pass (the earlier
    # ``_GATE_SESSIONS_RECEIPT`` refusals had a false "append-only" rationale
    # and contradicted the single-session rename/archive/delete surface).
    ("DELETE", r"/api/sessions/(?P<id>[^/]+)", "h_session_delete"),
    ("PATCH", r"/api/sessions/(?P<id>[^/]+)", "h_session_patch"),
    ("POST", r"/api/sessions/(?P<id>[^/]+)/resume", "h_session_resume"),
    ("GET", r"/api/memory/reset", "mem_reset_status"),
    ("POST", r"/api/memory/reset", "mem_reset"),
    # Provider OAuth status is a credential surface (the fork polls a live
    # OAuth flow). Qubit performs no live token dance, so it is a typed
    # manual-handoff gate, not the local memory-provider stub. Specific route
    # must precede the memory-providers wildcard so it is not captured by
    # ``mem_prov``.
    ("GET", r"/api/memory/providers/[^/]+/oauth/status", _NO_OAUTH),
    ("GET", r"/api/memory/providers/.*", "mem_prov"),
    ("POST", r"/api/messaging/platforms/(?P<id>[^/]+)/test", "h_msg_test_live"),
    ("POST", r"/api/mcp/servers/(?P<name>[^/]+)/test", "h_mcp_test_local"),
    ("PUT", r"/api/tools/toolsets/[^/]+/.+", "toolset_write"),
    ("POST", r"/api/tools/toolsets/.*/post-setup", "toolset_write"),
    ("PUT", r"/api/config", "config_save"),
    # Agent-plugin install/enable/disable/update are registered above (ahead of
    # the blanket remote gate) so the precise typed operation answers; only the
    # DELETE remove route stays here (it is unshadowed and real).
    ("DELETE", r"/api/dashboard/agent-plugins/(?P<id>.+)", "agent_remove"),
    ("GET", r"/api/dashboard/plugins/hub", "plugins_hub"),
    # OAuth cancel/disconnect are implemented above (live family); the old
    # OAUTH_MANUAL_HANDOFF DELETE gates are gone with them.
    ("PUT", r"/api/env", "env_write"),
    ("DELETE", r"/api/env", "env_delete"),
    ("PUT", r"/api/memory/provider", "mem_provider_set"),
    ("PUT", r"/api/memory/providers/(?P<id>[^/]+)/config", "mem_config_write"),
    ("POST", r"/api/memory/providers/(?P<id>[^/]+)/setup", "mem_config_write"),
    ("GET", r"/api/dashboard/plugins/rescan", "plugins_rescan"),
    ("POST", r"/api/dashboard/plugins/(?P<id>.+)/visibility", "h_plugin_visibility_set"),
    # debug-share and import-upload are registered above (ahead of the generic
    # /api/ops/<name> dispatch) so their real op / typed gate answers.
    ("POST", r"/api/ops/checkpoints/prune", "h_checkpoints_prune"),
    ("GET", r"/api/ops/checkpoints.*", "ckpt"),
    ("GET", r"/api/actions/(?P<name>[^/]+)/status", "action_status"),
    ("GET", r"/api/actions/.*", "actions_read"),
    ("GET", r"/api/dashboard/font", "font"),
    ("PUT", r"/api/dashboard/font", "font_set"),
    # --- Packet 8U: Git writes + credentialed gh surfaces stay typed.
    # Local review writes (stage/unstage/revert/commit/worktree/branch-switch)
    # were converted to real brokered grants (Wave 4) and precede this table;
    # network/gh verbs stay typed here.
    ("GET", r"/api/git/gh-auth", _NO_GH_AUTH),
    ("GET", r"/api/git/review/ship-info", _NO_GIT_SHIP),
    ("POST", r"/api/git/review/pr-list", _NO_GIT_WRITE),
    ("POST", r"/api/git/review/push", _NO_GIT_WRITE),
    ("POST", r"/api/git/review/create-pr", _NO_GIT_WRITE),
    # --- Packet 8U: Files/FS binary + writes stay typed ---
    ("GET", r"/api/media", _NO_MEDIA),
    # D5: binary download/stream is now real (brokered, confined read ->
    # base64 envelope); the read path is served by /api/files/read too.
    ("GET", r"/api/files/download", "h_files_download"),
    ("GET", r"/api/files/stream", "h_files_download"),
    ("HEAD", r"/api/files/stream", "h_files_download"),
    ("GET", r"/api/fs/download", "h_files_download"),
    # --- Packet 8U: external catalog / desktop lease / WS stay typed ---
    ("GET", r"/api/audio/elevenlabs/voices", _NO_AUDIO_EXTERNAL),
    ("POST", r"/api/audio/tts-lease", _NO_AUDIO_LEASE),
    ("GET", r"/api/audio/speak-stream", _NO_AUDIO_STREAM),
    ("POST", r"/api/audio/speak-stream", _NO_AUDIO_STREAM),
    # Raw RFB Bot Desktop viewer: the webui.py WS gate enforces the typed 426
    # ``WS_DESKTOP_CLIENT_ONLY``; this row keeps the route declared on the ONE
    # authority table (no fabricated RFB stream, no second WS server).
    ("WEBSOCKET", r"/api/display/ws", _NO_DISPLAY_WS),
    # GPT-Live session creation is direct-vendor-key only; typed refusal. The
    # read-only readiness route is implemented above.
    ("POST", r"/api/audio/voice-live/session", _GATE_VOICE_LIVE_SESSION),
    # Backend retirement: operator-owned admission fence, never dashboard-driven.
    ("POST", r"/api/health/retirement", _GATE_HEALTH_RETIREMENT),
    # --- Packet 8U closure: provider/profile/tool/learning writes + the
    # remaining wrong-verb gates (audit §1B). Specific paths precede any
    # parameterized row so re.fullmatch resolves deterministically.
    # custom-endpoints POST/activate/DELETE, terminal/backend, computer-use
    # grant, and profile export were converted to real Qubit
    # confirmation/audit operations (Wave 2) and now precede the GATED table.
    ("POST", r"/api/providers/custom-endpoints/validate", _NO_NETWORK_PROBE),
    ("POST", r"/api/providers/validate", _NO_NETWORK_PROBE),
    ("POST", r"/api/profiles/import", _GATE_PROFILE_IMPORT),
    ("POST", r"/api/profiles/[^/]+/open-terminal", _NO_PTY),
    ("GET", r"/api/profiles/[^/]+/desktop-overlay", _GATE_DESKTOP_OVERLAY),
    ("POST", r"/api/sessions/owner-backfill", _GATE_SESSIONS_RECEIPT),
    ("POST", r"/api/cron/fire", _NO_CRON_FIRE),
    ("POST", r"/api/profiles/sessions/pull-requests", _NO_PROFILE_PR),
    ("POST", r"/api/memory/providers/[^/]+/oauth/start", _NO_OAUTH),
    # Vendored kanban dashboard plugin: reads are served by
    # voicebridge/qubit_plugins.py; task mutations stay on the shared Qubit
    # confirmation/broker path (`qubit kanban` + approvals) rather than the
    # plugin's direct server-side writes.
    ("POST", r"/api/plugins/kanban/.*", _GATE_KANBAN_WRITE),
    ("PATCH", r"/api/plugins/kanban/.*", _GATE_KANBAN_WRITE),
    ("DELETE", r"/api/plugins/kanban/.*", _GATE_KANBAN_WRITE),
    # ``PUT /api/plugins/kanban/orchestration`` writes orchestration knobs to
    # config.yaml (pinned plugin_api.py). It was previously unrouted and the
    # active backend answered a bare 404; the dashboard plugin ``saveSettings``
    # calls it. Same shared broker gate as every other kanban write.
    ("PUT", r"/api/plugins/kanban/.*", _GATE_KANBAN_WRITE),
]

for _m, _p, _ginfo in GATED:
    if isinstance(_ginfo, dict):
        _r(_m, _p, "__gate__", "gated", _ginfo)
    else:
        _r(_m, _p, _ginfo, "implemented")


# One row per manifest path. "action" is the path remainder under
# /api/qubit/<family>/; "{id}" matches exactly one non-empty segment (its
# value is passed through as "id"). "aliases" renames caller keys to the
# gateway method's parameter names (applied simultaneously from the original
# body, so two renames can never collide); the gateway backend stays
# authoritative and validates everything.
_QUBIT_FAMILY_BRIDGE: List[Dict[str, Any]] = [
    # -- agent-workspace (ocFamilyAgentsApi) --
    {"family": "agent-workspace", "action": "list", "methods": ["GET"],
     "gateway": "agents.workspace.list", "kind": "read"},
    {"family": "agent-workspace", "action": "get", "methods": ["GET"],
     "gateway": "agents.workspace.get", "kind": "read"},
    {"family": "agent-workspace", "action": "run-status", "methods": ["GET"],
     "gateway": "agent.wait", "kind": "read"},
    # -- computer (upstream ComputerFiles /api/computer/files/*) --
    # Backed by the ONE confined canvas host (voicebridge/files/canvas_host.py,
    # state-home canvas/ root) — no parallel filesystem store. list/read are
    # reads; write/mkdir are confirm-gated mutations (409 -> confirm:true) like
    # every other mutation in this table. Traversal is refused by the host.
    {"family": "computer", "action": "files/list", "methods": ["GET"],
     "gateway": "computer.files.list", "kind": "read",
     "aliases": {"path": "path"}},
    {"family": "computer", "action": "files/read", "methods": ["POST"],
     "gateway": "computer.files.read", "kind": "read"},
    {"family": "computer", "action": "files/write", "methods": ["POST"],
     "gateway": "computer.files.write", "kind": "mutation"},
    {"family": "computer", "action": "files/mkdir", "methods": ["POST"],
     "gateway": "computer.files.mkdir", "kind": "mutation"},
    # -- nodes (ocFamilyAgentsApi) --
    {"family": "nodes", "action": "list", "methods": ["GET"],
     "gateway": "node.list", "kind": "read"},
    {"family": "nodes", "action": "describe", "methods": ["GET"],
     "gateway": "node.describe", "kind": "read"},
    {"family": "nodes", "action": "enroll", "methods": ["POST"],
     "gateway": "node.pair.approve", "kind": "mutation",
     "aliases": {"node_id": "name", "label": "name"}},
    {"family": "nodes", "action": "approve", "methods": ["POST"],
     "gateway": "node.pair.approve", "kind": "mutation",
     "aliases": {"node_id": "name"}},
    {"family": "nodes", "action": "revoke", "methods": ["POST"],
     "gateway": "node.pair.reject", "kind": "mutation"},
    {"family": "nodes", "action": "remove", "methods": ["POST"],
     "gateway": "node.pair.remove", "kind": "mutation"},
    {"family": "nodes", "action": "capabilities", "methods": ["GET"],
     "gateway": "node.pluginSurface.refresh", "kind": "read"},
    {"family": "nodes", "action": "dispatch", "methods": ["POST"],
     "gateway": "node.invoke", "kind": "mutation",
     "aliases": {"task": "capability"}},
    {"family": "nodes", "action": "rename", "methods": ["POST"],
     "gateway": "node.rename", "kind": "mutation"},
    # -- devices (ocFamilyAgentsApi) --
    {"family": "devices", "action": "setup-status", "methods": ["GET"],
     "gateway": "device.pair.setupStatus", "kind": "read"},
    {"family": "devices", "action": "setup-code-mint", "methods": ["POST"],
     "gateway": "device.pair.setupCode", "kind": "mutation",
     "aliases": {"ttl_seconds": "ttl_s"}},
    {"family": "devices", "action": "pairings", "methods": ["GET"],
     "gateway": "device.pair.list", "kind": "read"},
    {"family": "devices", "action": "approve", "methods": ["POST"],
     "gateway": "device.pair.approve", "kind": "mutation",
     "aliases": {"pairing_id": "code"}},
    {"family": "devices", "action": "reject", "methods": ["POST"],
     "gateway": "device.pair.reject", "kind": "mutation",
     "aliases": {"pairing_id": "code_id"}},
    {"family": "devices", "action": "remove", "methods": ["POST"],
     "gateway": "device.pair.remove", "kind": "mutation",
     "aliases": {"pairing_id": "code_id"}},
    {"family": "devices", "action": "token-rotate", "methods": ["POST"],
     "gateway": "device.token.rotate", "kind": "mutation",
     "aliases": {"pairing_id": "id"}},
    {"family": "devices", "action": "token-revoke", "methods": ["POST"],
     "gateway": "device.token.revoke", "kind": "mutation",
     "aliases": {"pairing_id": "id"}},
    {"family": "devices", "action": "enroll", "methods": ["POST"],
     "gateway": "device.pair.approve", "kind": "mutation",
     "aliases": {"setup_code_id": "code"}},
    {"family": "devices", "action": "identity", "methods": ["GET"],
     "gateway": "device.identity", "kind": "read"},
    # -- session-ops (ocFamilySessionsApi) --
    {"family": "session-ops", "action": "reset", "methods": ["POST"],
     "gateway": "sessions.reset", "kind": "mutation"},
    {"family": "session-ops", "action": "rewind", "methods": ["POST"],
     "gateway": "sessions.rewind", "kind": "mutation"},
    {"family": "session-ops", "action": "compact", "methods": ["POST"],
     "gateway": "sessions.compact", "kind": "mutation"},
    {"family": "session-ops", "action": "fork", "methods": ["POST"],
     "gateway": "sessions.fork", "kind": "mutation"},
    {"family": "session-ops", "action": "branch-switch", "methods": ["POST"],
     "gateway": "sessions.branches.switch", "kind": "mutation",
     "aliases": {"target": "branch_id"}},
    {"family": "session-ops", "action": "compaction-branch",
     "methods": ["POST"], "gateway": "sessions.compaction.branch",
     "kind": "mutation"},
    {"family": "session-ops", "action": "compaction-restore",
     "methods": ["POST"], "gateway": "sessions.compaction.restore",
     "kind": "mutation"},
    {"family": "session-ops", "action": "cleanup-empty", "methods": ["POST"],
     "gateway": "sessions.cleanup", "kind": "mutation"},
    {"family": "session-ops", "action": "goals-set", "methods": ["POST"],
     "gateway": "sessions.goal.update", "kind": "mutation",
     "aliases": {"goals": "goal"}},
    {"family": "session-ops", "action": "goals-clear", "methods": ["POST"],
     "gateway": "sessions.goal.clear", "kind": "mutation"},
    {"family": "session-ops", "action": "suggestions", "methods": ["GET"],
     "gateway": "session.suggestions.list", "kind": "read"},
    {"family": "session-ops", "action": "suggestions-add",
     "methods": ["POST"], "gateway": "session.suggestions.add",
     "kind": "mutation"},
    {"family": "session-ops", "action": "suggestions-resolve",
     "methods": ["POST"], "gateway": "session.suggestions.resolve",
     "kind": "mutation"},
    {"family": "session-ops", "action": "groups", "methods": ["GET"],
     "gateway": "sessions.groups.list", "kind": "read"},
    {"family": "session-ops", "action": "groups-create", "methods": ["POST"],
     "gateway": "sessions.groups.put", "kind": "mutation"},
    {"family": "session-ops", "action": "groups-rename", "methods": ["POST"],
     "gateway": "sessions.groups.rename", "kind": "mutation",
     "aliases": {"group_id": "name", "name": "to"}},
    {"family": "session-ops", "action": "groups-delete", "methods": ["POST"],
     "gateway": "sessions.groups.delete", "kind": "mutation",
     "aliases": {"group_id": "name"}},
    {"family": "session-ops", "action": "companion-ask", "methods": ["POST"],
     "gateway": "sessions.companion.ask", "kind": "read"},
    {"family": "session-ops", "action": "companion-state", "methods": ["GET"],
     "gateway": "sessions.companion.state", "kind": "read"},
    {"family": "session-ops", "action": "companion-reset",
     "methods": ["POST"], "gateway": "sessions.companion.reset",
     "kind": "mutation"},
    # -- worktrees (ocFamilySessionsApi; roster reads reuse /api/git/*) --
    {"family": "worktrees", "action": "create", "methods": ["POST"],
     "gateway": "worktrees.create", "kind": "mutation",
     "name_from_path": True},
    {"family": "worktrees", "action": "remove", "methods": ["POST"],
     "gateway": "worktrees.remove", "kind": "mutation"},
    {"family": "worktrees", "action": "restore", "methods": ["POST"],
     "gateway": "worktrees.restore", "kind": "mutation",
     "name_from_path": True},
    {"family": "worktrees", "action": "prune", "methods": ["POST"],
     "gateway": "worktrees.gc", "kind": "mutation"},
    # -- checkpoints (ocFamilySessionsApi; journal reads reuse /api/ops/*) --
    # Qubit-native integrity checkpoints (``family_checkpoints``): create
    # records transcript + workspace hashes into the same shadow store the
    # journal reads; verify recomputes every hash (OK / DRIFT verdict).
    {"family": "checkpoints", "action": "create", "methods": ["POST"],
     "gateway": "checkpoints.create", "kind": "mutation"},
    {"family": "checkpoints", "action": "verify", "methods": ["GET"],
     "gateway": "checkpoints.verify", "kind": "read"},
    # -- board (ocFamilyBoardApi; tab mutations fold into board.update) --
    {"family": "board", "action": "tabs", "methods": ["GET"],
     "gateway": "board.get", "kind": "read"},
    {"family": "board", "action": "tab_create", "methods": ["POST"],
     "gateway": "board.update", "kind": "mutation",
     "board_op": "tab_create"},
    {"family": "board", "action": "tab_rename", "methods": ["POST"],
     "gateway": "board.update", "kind": "mutation",
     "board_op": "tab_update_title"},
    {"family": "board", "action": "tab_move", "methods": ["POST"],
     "gateway": "board.update", "kind": "mutation",
     "board_op": "tab_update_position"},
    {"family": "board", "action": "tab_delete", "methods": ["POST"],
     "gateway": "board.update", "kind": "mutation",
     "board_op": "tab_delete"},
    {"family": "board", "action": "widgets", "methods": ["GET"],
     "gateway": "board.get", "kind": "read"},
    {"family": "board", "action": "widget_add", "methods": ["POST"],
     "gateway": "board.widget.put", "kind": "mutation"},
    {"family": "board", "action": "widget_remove", "methods": ["POST"],
     "gateway": "board.update", "kind": "mutation",
     "board_op": "widget_remove"},
    {"family": "board", "action": "roster", "methods": ["GET"],
     "gateway": "board.widget.grant", "kind": "read"},
    {"family": "board", "action": "role_grant", "methods": ["POST"],
     "gateway": "board.widget.grant", "kind": "mutation"},
    {"family": "board", "action": "log", "methods": ["GET"],
     "gateway": "board.event", "kind": "read"},
    # -- task (ocFamilyBoardApi) --
    {"family": "task", "action": "ledger", "methods": ["GET"],
     "gateway": "task.history", "kind": "read"},
    {"family": "task", "action": "suggestions", "methods": ["GET"],
     "gateway": "task.suggestions", "kind": "read"},
    {"family": "task", "action": "cancel", "methods": ["POST"],
     "gateway": "tasks.cancel", "kind": "mutation"},
    {"family": "task", "action": "retry", "methods": ["POST"],
     "gateway": "tasks.retry", "kind": "mutation"},
    # -- talk (ocFamilyTalkApi; realtime rows are never called) --
    {"family": "talk", "action": "mode", "methods": ["GET"],
     "gateway": "talk.mode", "kind": "read"},
    {"family": "talk", "action": "catalog", "methods": ["GET"],
     "gateway": "talk.catalog", "kind": "read"},
    {"family": "talk", "action": "config", "methods": ["GET"],
     "gateway": "talk.config", "kind": "read"},
    {"family": "talk", "action": "voicewake", "methods": ["GET"],
     "gateway": "voicewake.get", "kind": "read"},
    {"family": "talk", "action": "client-steer", "methods": ["POST"],
     "gateway": "talk.client.steer", "kind": "mutation"},
    {"family": "talk", "action": "client-transcript", "methods": ["POST"],
     "gateway": "talk.client.transcript", "kind": "mutation"},
    {"family": "talk", "action": "client-tool-call", "methods": ["POST"],
     "gateway": "talk.client.toolCall", "kind": "mutation"},
    {"family": "talk", "action": "speak", "methods": ["POST"],
     "gateway": "talk.speak", "kind": "mutation"},
    # -- scheduler (ocFamilyTalkApi) --
    {"family": "scheduler", "action": "cron-update", "methods": ["POST"],
     "gateway": "cron.update", "kind": "mutation"},
    {"family": "scheduler", "action": "tts-set-provider", "methods": ["POST"],
     "gateway": "tts.setProvider", "kind": "mutation"},
    {"family": "scheduler", "action": "tts-enable", "methods": ["POST"],
     "gateway": "tts.enable", "kind": "mutation"},
    {"family": "scheduler", "action": "tts-disable", "methods": ["POST"],
     "gateway": "tts.disable", "kind": "mutation"},
    {"family": "scheduler", "action": "tts-set-persona", "methods": ["POST"],
     "gateway": "tts.setPersona", "kind": "mutation"},
    {"family": "scheduler", "action": "suspend-prepare", "methods": ["GET"],
     "gateway": "gateway.suspend.prepare", "kind": "read"},
    {"family": "scheduler", "action": "suspend-resume", "methods": ["GET"],
     "gateway": "gateway.suspend.resume", "kind": "read"},
    {"family": "scheduler", "action": "tasks-cancel", "methods": ["POST"],
     "gateway": "tasks.cancel", "kind": "mutation"},
    {"family": "scheduler", "action": "tasks-retry", "methods": ["POST"],
     "gateway": "tasks.retry", "kind": "mutation"},
    # -- skills-review (ocFamilyAdminApi) --
    {"family": "skills-review", "action": "proposals", "methods": ["GET"],
     "gateway": "skills.proposals.list", "kind": "read"},
    {"family": "skills-review", "action": "proposals", "methods": ["POST"],
     "gateway": "skills.proposals.create", "kind": "mutation"},
    {"family": "skills-review", "action": "proposals/{id}",
     "methods": ["GET"], "gateway": "skills.proposals.inspect",
     "kind": "read"},
    {"family": "skills-review", "action": "history-status",
     "methods": ["GET"], "gateway": "skills.proposals.historyStatus",
     "kind": "read"},
    {"family": "skills-review", "action": "proposals/{id}/apply",
     "methods": ["POST"], "gateway": "skills.proposals.apply",
     "kind": "mutation"},
    {"family": "skills-review", "action": "proposals/{id}/reject",
     "methods": ["POST"], "gateway": "skills.proposals.reject",
     "kind": "mutation"},
    {"family": "skills-review", "action": "proposals/{id}/quarantine",
     "methods": ["POST"], "gateway": "skills.proposals.quarantine",
     "kind": "mutation"},
    {"family": "skills-review", "action": "proposals/{id}/revise",
     "methods": ["POST"], "gateway": "skills.proposals.revise",
     "kind": "mutation"},
    {"family": "skills-review", "action": "proposals/{id}/update",
     "methods": ["POST"], "gateway": "skills.proposals.update",
     "kind": "mutation"},
    {"family": "skills-review", "action": "proposals/{id}/request-revision",
     "methods": ["POST"], "gateway": "skills.proposals.requestRevision",
     "kind": "mutation"},
    {"family": "skills-review", "action": "events", "methods": ["GET"],
     "gateway": "skills.proposals.events.list", "kind": "read",
     "aliases": {"after": "after_sequence"}},
    {"family": "skills-review", "action": "curator/pin", "methods": ["POST"],
     "gateway": "skills.curator.pin", "kind": "mutation"},
    {"family": "skills-review", "action": "curator/unpin",
     "methods": ["POST"], "gateway": "skills.curator.unpin",
     "kind": "mutation"},
    {"family": "skills-review", "action": "curator/restore",
     "methods": ["POST"], "gateway": "skills.curator.restore",
     "kind": "mutation"},
    # -- mcp-calls (ocFamilyAdminApi) --
    {"family": "mcp-calls", "action": "call-tool", "methods": ["POST"],
     "gateway": "mcp.app.callTool", "kind": "mutation"},
    {"family": "mcp-calls", "action": "resources", "methods": ["GET"],
     "gateway": "mcp.app.listResources", "kind": "read"},
    {"family": "mcp-calls", "action": "resources/read", "methods": ["GET"],
     "gateway": "mcp.app.readResource", "kind": "read"},
    # -- users (ocFamilyAdminApi; single-operator adapter) --
    {"family": "users", "action": "list", "methods": ["GET"],
     "gateway": "users.list", "kind": "read"},
    {"family": "users", "action": "self", "methods": ["GET"],
     "gateway": "users.self", "kind": "read"},
    {"family": "users", "action": "mentionable", "methods": ["GET"],
     "gateway": "users.mentionable", "kind": "read"},
    {"family": "users", "action": "prefs", "methods": ["GET"],
     "gateway": "users.prefs.get", "kind": "read"},
    {"family": "users", "action": "prefs", "methods": ["PUT"],
     "gateway": "users.prefs.set", "kind": "write"},
    {"family": "users", "action": "auth-links", "methods": ["GET"],
     "gateway": "users.listAuthLinks", "kind": "read"},
    {"family": "users", "action": "model-accounts", "methods": ["GET"],
     "gateway": "users.listModelAccounts", "kind": "read"},
    {"family": "users", "action": "select-model-account",
     "methods": ["POST"], "gateway": "users.selectModelAccount",
     "kind": "mutation"},
    {"family": "users", "action": "link-auth-profile", "methods": ["POST"],
     "gateway": "users.linkAuthProfile", "kind": "mutation"},
    {"family": "users", "action": "unlink-auth-profile", "methods": ["POST"],
     "gateway": "users.unlinkAuthProfile", "kind": "mutation"},
    {"family": "users", "action": "auth-connect-catalog", "methods": ["GET"],
     "gateway": "users.authConnect.catalog", "kind": "read"},
    # -- canvas (ocFamilyCanvasApi; 9 rows verbatim) --
    # Served by the confined canvas file host
    # (``voicebridge/files/canvas_host.py`` — Qubit-owned state-home
    # ``canvas/`` root, ``resolve().is_relative_to()`` confinement reusing the
    # plugin-asset precedent). Reads execute immediately; the six POST rows are
    # confirm-gated mutations through the shared journal (409 before any
    # confirm is staged, exactly-once execute after).
    {"family": "canvas", "action": "list", "methods": ["GET"],
     "gateway": "canvas.list", "kind": "read"},
    {"family": "canvas", "action": "get", "methods": ["GET"],
     "gateway": "canvas.get", "kind": "read"},
    {"family": "canvas", "action": "live", "methods": ["GET"],
     "gateway": "canvas.live", "kind": "read"},
    {"family": "canvas", "action": "add", "methods": ["POST"],
     "gateway": "canvas.add", "kind": "mutation"},
    {"family": "canvas", "action": "remove", "methods": ["POST"],
     "gateway": "canvas.remove", "kind": "mutation"},
    {"family": "canvas", "action": "present", "methods": ["POST"],
     "gateway": "canvas.present", "kind": "mutation",
     "aliases": {"nodeId": "node_id"}},
    {"family": "canvas", "action": "hide", "methods": ["POST"],
     "gateway": "canvas.hide", "kind": "mutation",
     "aliases": {"nodeId": "node_id"}},
    {"family": "canvas", "action": "navigate", "methods": ["POST"],
     "gateway": "canvas.navigate", "kind": "mutation",
     "aliases": {"nodeId": "node_id"}},
    {"family": "canvas", "action": "snapshot", "methods": ["POST"],
     "gateway": "canvas.snapshot", "kind": "mutation",
     "aliases": {"nodeId": "node_id"}},
    # -- tasks (ocFamilyTasksApi; 4 rows with paths verbatim) --
    # Delegates to the already-registered tasks.* gateway methods, which run
    # the shared ledger (task_ledger.list_tasks/show) and the live run
    # primitives (actions.ActionStore.cancel/retry, chat_transport by
    # session). `dismiss` has no path by design (REFUSED-NEVER-WIRED) and
    # gets no bridge row — the page renders TASKS_DISMISS_REFUSAL verbatim.
    {"family": "tasks", "action": "list", "methods": ["GET"],
     "gateway": "tasks.list", "kind": "read"},
    {"family": "tasks", "action": "get", "methods": ["GET"],
     "gateway": "tasks.get", "kind": "read",
     "aliases": {"lookup": "taskId"}},
    {"family": "tasks", "action": "cancel", "methods": ["POST"],
     "gateway": "tasks.cancel", "kind": "mutation"},
    {"family": "tasks", "action": "retry", "methods": ["POST"],
     "gateway": "tasks.retry", "kind": "mutation"},
    # -- flows (ocFamilyFlowsApi; the 5 needs-bridge rows verbatim) --
    # The 11 cron rows reuse the existing /api/cron/* routes (no bridge rows
    # needed). `hooks` reads the five bundled flow hooks with their stored
    # guard flips (flows.hooks); enable / disable flip the schedules
    # hooks-guard table (hooks.enable/disable);
    # programs reads recurring schedules as standing orders (flows.programs).
    # `cancel` has no sticky taskflow-cancel backend and keeps its honest gate
    # (counterpart: DELETE /api/cron/jobs/{id} or pause).
    {"family": "flows", "action": "hooks", "methods": ["GET"],
     "gateway": "flows.hooks", "kind": "read"},
    {"family": "flows", "action": "list", "methods": ["GET"],
     "gateway": "flows.list", "kind": "read"},
    {"family": "flows", "action": "runs/{id}", "methods": ["GET"],
     "gateway": "flows.runs", "kind": "read"},
    {"family": "flows", "action": "blueprints", "methods": ["GET"],
     "gateway": "flows.blueprints", "kind": "read"},
    {"family": "flows", "action": "hook_enable", "methods": ["POST"],
     "gateway": "hooks.enable", "kind": "mutation"},
    {"family": "flows", "action": "hook_disable", "methods": ["POST"],
     "gateway": "hooks.disable", "kind": "mutation"},
    {"family": "flows", "action": "cancel", "methods": ["POST"],
     "gateway": "flows.cancel", "kind": "mutation"},
    {"family": "flows", "action": "programs", "methods": ["GET"],
     "gateway": "flows.programs", "kind": "read"},
    # -- memory (ocFamilyMemoryApi; 5 rows verbatim) --
    # Qubit-native reality: the /api/qubit/memory/* namespace is served by
    # ``voicebridge/family_memory.py`` as an alias over the canonical local
    # surface (GET /api/memory and friends). qubit-local is the only
    # provider; provider-set persists qubit-local only.
    {"family": "memory", "action": "status", "methods": ["GET"],
     "gateway": "memory.status", "kind": "read"},
    {"family": "memory", "action": "provider", "methods": ["GET"],
     "gateway": "memory.provider", "kind": "read"},
    {"family": "memory", "action": "provider-config", "methods": ["GET"],
     "gateway": "memory.provider_config", "kind": "read"},
    {"family": "memory", "action": "provider-set", "methods": ["POST"],
     "gateway": "memory.provider_set", "kind": "mutation"},
    {"family": "memory", "action": "probe", "methods": ["GET"],
     "gateway": "memory.probe", "kind": "read"},
    # -- viking (ocFamilyVikingApi; 9 rows with paths verbatim) --
    # Served by the LOCAL context engine (``voicebridge/context_store.py`` —
    # Qubit-owned state-home ``context/`` root: user/agent/resources/skills
    # groups with L0/L1 tier files; no external server, no network, no new
    # DBs — flat files plus read-only queries against the existing runtime
    # state.db). Reads execute immediately; the two POST rows are
    # confirm-gated mutations through the shared journal (409 before any
    # confirm is staged, exactly-once execute after). ``viking://`` URIs are
    # local scheme identifiers (user-facing only, never leave this host).
    {"family": "viking", "action": "status", "methods": ["GET"],
     "gateway": "viking.status", "kind": "read"},
    {"family": "viking", "action": "context-tree", "methods": ["GET"],
     "gateway": "viking.tree", "kind": "read"},
    {"family": "viking", "action": "file", "methods": ["GET"],
     "gateway": "viking.file", "kind": "read"},
    {"family": "viking", "action": "retrieval-search", "methods": ["GET"],
     "gateway": "viking.search", "kind": "read"},
    {"family": "viking", "action": "resource-add", "methods": ["POST"],
     "gateway": "viking.resource_add", "kind": "mutation"},
    {"family": "viking", "action": "memory-add", "methods": ["POST"],
     "gateway": "viking.memory_add", "kind": "mutation"},
    {"family": "viking", "action": "related-find", "methods": ["GET"],
     "gateway": "viking.related", "kind": "read"},
    {"family": "viking", "action": "bot-sessions", "methods": ["GET"],
     "gateway": "viking.bot_sessions", "kind": "read"},
    {"family": "viking", "action": "skills", "methods": ["GET"],
     "gateway": "viking.skills", "kind": "read"},
    # -- bot (ocFamilyBotApi; 24 rows with paths verbatim) --
    # Thread list/get read the canonical chat-session store (pinned
    # sessions.list/get); turns run/cancel through the one conversation turn
    # path (conversations.turn/turn.cancel); task rows delegate to the shared
    # ledger (tasks.list/get, task.history) and the live run primitives
    # (tasks.cancel/retry). Ideas list reads the ledger-derived suggestion
    # inbox (task.suggestions); goals list reads the schedule store
    # (cron.list); alerts read run history (cron.runs); the computer console
    # is a read-only status probe (computer.status). The rest have no
    # registered backend: everything is server-backed. The rest is wired
    # through ``family_bot_harness``: launch/pause/resume on the durable worker path (pause flags the worker
    # box, resume relaunches the kept prompt), follow-ups and per-thread
    # drafts on the durable console sidecar (the open page mirrors them
    # locally), ideas list/edit/dismiss on a durable overlay over the
    # read-only ledger derivation, goals list/set on a durable goal sidecar
    # beside the cron store, and card lookup on the session file artifacts
    # (direct <session>/<name> or bounded scan).
    {"family": "bot", "action": "thread-list", "methods": ["GET"],
     "gateway": "sessions.list", "kind": "read"},
    {"family": "bot", "action": "thread-get", "methods": ["GET"],
     "gateway": "sessions.get", "kind": "read",
     "aliases": {"thread": "session_id"}},
    {"family": "bot", "action": "turn-send", "methods": ["POST"],
     "gateway": "conversations.turn", "kind": "mutation",
     "aliases": {"thread": "session"}},
    {"family": "bot", "action": "turn-stop", "methods": ["POST"],
     "gateway": "conversations.turn.cancel", "kind": "mutation",
     "aliases": {"thread": "session"}},
    {"family": "bot", "action": "followups-queue", "methods": ["POST"],
     "gateway": "bot.followups_queue", "kind": "mutation"},
    {"family": "bot", "action": "drafts-save", "methods": ["POST"],
     "gateway": "bot.drafts_save", "kind": "mutation"},
    {"family": "bot", "action": "tasks-list", "methods": ["GET"],
     "gateway": "tasks.list", "kind": "read"},
    {"family": "bot", "action": "tasks-get", "methods": ["GET"],
     "gateway": "tasks.get", "kind": "read",
     "aliases": {"lookup": "taskId"}},
    {"family": "bot", "action": "tasks-launch", "methods": ["POST"],
     "gateway": "bot.tasks_launch", "kind": "mutation"},
    {"family": "bot", "action": "tasks-pause", "methods": ["POST"],
     "gateway": "bot.tasks_pause", "kind": "mutation"},
    {"family": "bot", "action": "tasks-resume", "methods": ["POST"],
     "gateway": "bot.tasks_resume", "kind": "mutation"},
    {"family": "bot", "action": "tasks-cancel", "methods": ["POST"],
     "gateway": "tasks.cancel", "kind": "mutation"},
    {"family": "bot", "action": "tasks-retry", "methods": ["POST"],
     "gateway": "tasks.retry", "kind": "mutation"},
    {"family": "bot", "action": "tasks-receipts", "methods": ["GET"],
     "gateway": "task.history", "kind": "read", "aliases": {"task": "taskId"}},
    {"family": "bot", "action": "ideas-list", "methods": ["GET"],
     "gateway": "bot.ideas_list", "kind": "read"},
    {"family": "bot", "action": "ideas-accept", "methods": ["POST"],
     "gateway": "bot.ideas_accept", "kind": "mutation"},
    {"family": "bot", "action": "ideas-edit", "methods": ["POST"],
     "gateway": "bot.ideas_edit", "kind": "mutation"},
    {"family": "bot", "action": "ideas-dismiss", "methods": ["POST"],
     "gateway": "bot.ideas_dismiss", "kind": "mutation"},
    {"family": "bot", "action": "goals-list", "methods": ["GET"],
     "gateway": "bot.goals_list", "kind": "read"},
    {"family": "bot", "action": "goals-set", "methods": ["POST"],
     "gateway": "bot.goals_set", "kind": "mutation"},
    {"family": "bot", "action": "goals-update", "methods": ["POST"],
     "gateway": "bot.goals_update", "kind": "mutation"},
    {"family": "bot", "action": "watches-set", "methods": ["POST"],
     "gateway": "bot.watches_set", "kind": "mutation"},
    {"family": "bot", "action": "alerts-list", "methods": ["GET"],
     "gateway": "bot.alerts_list", "kind": "read"},
    {"family": "bot", "action": "computer-status", "methods": ["GET"],
     "gateway": "computer.status", "kind": "read"},
    {"family": "bot", "action": "cards-get", "methods": ["GET"],
     "gateway": "bot.cards_get", "kind": "read"},
    # -- harness (ocFamilyHarnessApi; 12 rows with paths verbatim) --
    # The harness roster reads the canonical worker roster (pinned
    # agents.list); plugins read the managed catalog (pinned plugins.list);
    # tasks read/cancel through the shared ledger primitives (tasks.list,
    # tasks.cancel); sessions create/resume/inspect through the canonical
    # session store (sessions.create, sessions.catalog.continue,
    # sessions.get — the polling stream snapshot is the same session read);
    # session files list through the per-session draft store
    # (sessions.files.list); single artifacts read through the confined
    # workspace file host (workspace.files, default inspect action). Starter
    # kits are the static curated list (``family_bot_harness`` — every named
    # skill/plugin exists locally); task submit composes session_create +
    # turn on the canonical session authority.
    {"family": "harness", "action": "harnesses", "methods": ["GET"],
     "gateway": "agents.list", "kind": "read"},
    {"family": "harness", "action": "starter_kits", "methods": ["GET"],
     "gateway": "harness.starter_kits", "kind": "read"},
    {"family": "harness", "action": "plugins", "methods": ["GET"],
     "gateway": "plugins.list", "kind": "read"},
    {"family": "harness", "action": "tasks", "methods": ["GET"],
     "gateway": "tasks.list", "kind": "read"},
    {"family": "harness", "action": "task_submit", "methods": ["POST"],
     "gateway": "harness.task_submit", "kind": "mutation"},
    {"family": "harness", "action": "task_cancel", "methods": ["POST"],
     "gateway": "tasks.cancel", "kind": "mutation"},
    {"family": "harness", "action": "session_create", "methods": ["POST"],
     "gateway": "sessions.create", "kind": "mutation",
     "aliases": {"title": "name"}},
    {"family": "harness", "action": "session_resume", "methods": ["POST"],
     "gateway": "sessions.get", "kind": "mutation",
     "aliases": {"session": "session_id"}},
    {"family": "harness", "action": "session_inspect", "methods": ["GET"],
     "gateway": "sessions.get", "kind": "read",
     "aliases": {"session": "session_id"}},
    {"family": "harness", "action": "stream", "methods": ["GET"],
     "gateway": "sessions.get", "kind": "read",
     "aliases": {"session": "session_id"}},
    {"family": "harness", "action": "files", "methods": ["GET"],
     "gateway": "sessions.files.list", "kind": "read"},
    {"family": "harness", "action": "artifact_get", "methods": ["GET"],
     "gateway": "sessions.files.get", "kind": "read"},
    # custom harnesses: a named harness over a real runtime adapter, persisted
    # in the durable custom-harness sidecar (family_bot_harness). create is a
    # confirm-gated mutation; custom_list reads the sidecar alongside the
    # runtime agent roster.
    {"family": "harness", "action": "custom_list", "methods": ["GET"],
     "gateway": "harness.custom_list", "kind": "read"},
    {"family": "harness", "action": "create", "methods": ["POST"],
     "gateway": "harness.create", "kind": "mutation"},
    # -- webchat (ocFamilyWebchatApi; reuse-only — no bridge rows) --
    # Every webchat capability reuses an existing chat endpoint (sessions
    # list/create/history, POST /api/qubit/chat + /stream); NEEDS_BRIDGE is
    # empty by design, so no allowlist rows are added here.
]
