/**
 * Open Viking Studio page (`/open-viking`) — the REAL Volcengine studio,
 * embedded.
 *
 * WHY THIS EXISTS: the sibling Qubit pages (`/open-viking/retrieval`,
 * `/uploads`, `/agent-hub`, `/resources`) render our LOCAL context engine
 * (`voicebridge/context_store.py`, `engine: "qubit-local-context"`). The
 * OpenViking *server* (systemd unit `openviking.service`, 127.0.0.1:1933)
 * ships its own full SPA — Workspace / Activity / Settings / Resources with
 * 18 routes — which is the actual product UI and is actively developed
 * upstream. Reimplementing that menu here would drift and always lag, so this
 * page embeds the real thing instead.
 *
 * WHY AN IFRAME IS SAFE HERE (verified, not assumed):
 *   - `:1933/studio/*` sends NO `X-Frame-Options` and no `frame-ancestors`, so
 *     embedding is permitted (unlike OmniRoutePage, whose upstream is
 *     `DENY` and therefore has to open a new tab).
 *   - The studio is a Vite SPA: every deep route
 *     (`/studio/retrieval`, `/studio/filesystem`, …) serves the same shell, so
 *     the in-iframe navigation works without us mirroring its menu.
 *   - `auth_mode: "dev"` — no login to bridge, and the app calls `/api/v1/*`
 *     on its OWN origin, so no proxying or CORS work is required.
 *   - Bound to loopback only (`--host 127.0.0.1`).
 *
 * The embed is a progressive enhancement: if the server is down or the browser
 * refuses the frame, the status panel below still renders the wiring honestly
 * and offers an "open in new tab" escape. Nothing is faked.
 */

import { useEffect, useMemo, useState } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { Button } from "@/sakuga/ui";
import {
  SettingsPage,
  SettingsPageHeader,
  SettingsRow,
  SettingsSection,
  SettingsValue,
} from "@/components/console-ui";
import { fetchJSON } from "@/lib/api";
import { refusalOrError } from "@/lib/policy-refusal";

const STUDIO_HOME = "/studio/home";
const STUDIO_CHECK_TIMEOUT_MS = 5000;

/** The studio's own top-level groups, shown as a jump bar (its real routes). */
const STUDIO_GROUPS: Array<{ label: string; items: Array<{ label: string; path: string }> }> = [
  {
    label: "Workspace",
    items: [
      { label: "Home", path: "/studio/home" },
      { label: "Filesystem", path: "/studio/filesystem" },
      { label: "VikingBot", path: "/studio/vikingbot" },
      { label: "Retrieval", path: "/studio/retrieval" },
      { label: "Skills", path: "/studio/skills" },
      { label: "Compile", path: "/studio/compile" },
    ],
  },
  {
    label: "Activity",
    items: [
      { label: "Sessions", path: "/studio/sessions" },
      { label: "Agent Experience", path: "/studio/agent-experience" },
      { label: "Request Logs", path: "/studio/request-logs" },
      { label: "Task Center", path: "/studio/task-center" },
      { label: "Scheduled Sync", path: "/studio/scheduled-sync" },
      { label: "Monitoring", path: "/studio/monitoring" },
    ],
  },
  {
    label: "Settings",
    items: [
      { label: "Connection Settings", path: "/studio/settings/connection" },
      { label: "OAuth verify", path: "/studio/settings/oauth-verify" },
    ],
  },
  {
    label: "Resources",
    items: [
      { label: "Documentation", path: "/studio/resources/documentation" },
      { label: "SDK & API", path: "/studio/resources/sdk-api" },
      { label: "Agent Integrations", path: "/studio/resources/agent-integrations" },
    ],
  },
];

type Health = "checking" | "running" | "unreachable";

export default function OpenVikingStudioPage() {
  const [health, setHealth] = useState<Health>("checking");
  const [detail, setDetail] = useState<string>("");
  const [attempt, setAttempt] = useState(0);
  const [studioBase, setStudioBase] = useState("");
  const [route, setRoute] = useState<string>(STUDIO_HOME);
  const [nonce, setNonce] = useState<number>(0);
  const [wiring, setWiring] = useState<string>("");
  const studioUrl = studioBase ? `${studioBase}${route}` : "";

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let healthPending = true;
    let wiringPending = true;
    const timeout = window.setTimeout(() => {
      controller.abort();
      if (healthPending) {
        setHealth("unreachable");
        setDetail("Studio health check timed out.");
      }
      if (wiringPending) setWiring("Configuration check timed out");
    }, STUDIO_CHECK_TIMEOUT_MS);

    // Probe through Qubit so the browser only contacts Studio for the frame.
    const checkHealth = fetchJSON<{
      result?: {
        ok?: boolean;
        version?: string;
        auth_mode?: string;
        studio_base?: string;
        error?: string;
      };
    }>("/api/qubit/viking/studio-health", { signal }).then(({ result }) => {
      if (signal.aborted) return;
      const base = result?.studio_base || "";
      setStudioBase(base && new URL(base).origin !== window.location.origin ? base : "");
      setHealth(result?.ok ? "running" : "unreachable");
      setDetail(result?.ok
        ? [result.version && `v${result.version}`, result.auth_mode && `auth: ${result.auth_mode}`].filter(Boolean).join(" · ")
        : result?.error || "Could not read Studio health.");
    }).catch((error: unknown) => {
      if (signal.aborted) return;
      setHealth("unreachable");
      setDetail(refusalOrError(error, "Could not read Studio health."));
    }).finally(() => { healthPending = false; });

    // This reports the configured provider, independently of Studio health.
    const checkWiring = fetchJSON<{
      result?: { memory?: { provider?: string }; error?: string };
      memory?: { provider?: string };
    }>("/api/qubit/viking/studio-wiring", { signal }).then((config) => {
      if (signal.aborted) return;
      const provider = config.result?.memory?.provider ?? config.memory?.provider;
      setWiring(config.result?.error ? "Configuration unavailable" : provider || "Not configured");
    }).catch(() => {
      if (!signal.aborted) setWiring("Configuration unavailable");
    }).finally(() => { wiringPending = false; });

    void Promise.allSettled([checkHealth, checkWiring]).then(() => window.clearTimeout(timeout));
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [attempt]);

  function recheck() {
    setHealth("checking");
    setDetail("");
    setAttempt((previous) => previous + 1);
  }

  const statusBadge = useMemo(() => {
    if (health === "checking") return <Badge tone="secondary">checking…</Badge>;
    if (health === "running") return <Badge tone="success">running</Badge>;
    return <Badge tone="destructive">unreachable</Badge>;
  }, [health]);

  return (
    <SettingsPage>
      {/* No h1 here: the layout owns the page title via ROUTE_TITLES
          (see lib/resolve-page-title.ts), matching the sibling
          OpenViking*Page convention. */}
      <SettingsPageHeader
        description="Browse and manage the knowledge, memory, and skills stored in OpenViking."
      />

      <SettingsSection title="Server">
        <SettingsRow
          title="Status"
          control={
            <div className="flex items-center gap-2" role="status">
              {statusBadge}
              {detail ? <span className="text-xs opacity-70">{detail}</span> : null}
            </div>
          }
        />
        <SettingsRow
          title="Endpoint"
          control={<SettingsValue>{studioBase || "—"}</SettingsValue>}
        />
        <SettingsRow
          title="Qubit memory provider"
          control={<SettingsValue>{wiring || "—"}</SettingsValue>}
        />
        <SettingsRow
          title="Service"
          control={<SettingsValue>openviking.service (user)</SettingsValue>}
        />
        <SettingsRow
          title="Actions"
          control={
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={recheck} disabled={health === "checking"}>
                <RefreshCw className="mr-1 h-3.5 w-3.5" aria-hidden /> Recheck
              </Button>
              {/* A plain anchor, not a Button: ButtonProps has no `asChild`
                  (see button.d.ts), and the repo idiom for a link action is a
                  styled <a> (OmniRoutePage.tsx:83-90). */}
              {studioUrl && (
                <a
                  href={studioUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn--outlined btn--sm inline-flex items-center"
                >
                  <ExternalLink className="mr-1 h-3.5 w-3.5" /> Open in new tab
                </a>
              )}
            </div>
          }
        />
      </SettingsSection>

      {/* Jump bar: the studio's own groups, as real deep links into the embed. */}
      <SettingsSection title="Studio">
        <div className="flex flex-wrap gap-x-6 gap-y-2 px-1 pb-2">
          {STUDIO_GROUPS.map((group) => (
            <div key={group.label} className="min-w-[10rem]">
              <div className="mb-1 text-[11px] uppercase tracking-wide opacity-60">
                {group.label}
              </div>
              <div className="flex flex-col gap-1">
                {group.items.map((item) => {
                  const active = route === item.path;
                  return (
                    <Button
                      key={item.path}
                      variant="secondary"
                      onClick={() => setRoute(item.path)}
                      disabled={health !== "running" || !studioUrl}
                      aria-pressed={active}
                      className={"text-left text-xs " + (active ? "font-semibold" : "opacity-80")}
                    >
                      {item.label}
                    </Button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </SettingsSection>

      <SettingsSection title="Embed">
        {health === "unreachable" ? (
          <div className="px-1 py-3 text-sm opacity-80">
            OpenViking is unavailable. Check the configured server, then select Recheck.
          </div>
        ) : health === "running" && !studioUrl ? (
          <div className="px-1 py-3 text-sm opacity-80">
            Studio requires an OpenViking server on a separate loopback origin.
          </div>
        ) : studioUrl && (
          <div className="overflow-hidden rounded-md border border-[var(--border)]">
            <iframe
              key={nonce}
              title="OpenViking Studio"
              src={studioUrl}
              className="h-[75vh] w-full bg-white"
              // The studio is our own loopback service; it needs no elevated
              // privileges. No allow-same-origin coupling to THIS origin.
              sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-downloads"
              referrerPolicy="no-referrer"
            />
          </div>
        )}
        {health === "running" && studioUrl ? (
          <div className="flex items-center justify-between px-1 pt-2">
            <span className="text-xs opacity-60">
              Showing {route}
            </span>
            <Button variant="secondary" onClick={() => setNonce((n) => n + 1)}>
              <RefreshCw className="mr-1 h-3.5 w-3.5" aria-hidden /> Reload frame
            </Button>
          </div>
        ) : null}
      </SettingsSection>
    </SettingsPage>
  );
}
