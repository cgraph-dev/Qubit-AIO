/**
 * Open Viking resources (`/open-viking/resources`).
 *
 * Qubit-owned resource index for the local context engine: orientation
 * sections plus a live engine status read from the bridge
 * (`/api/qubit/viking/status`). Every action navigates to a real console
 * view; nothing is faked. Static orientation copy is written for this
 * console — no upstream text is reproduced here.
 *
 * Structure follows the shared settings contract
 * (`.settings-page` > `.settings-section` > `.settings-group` > `.settings-row`)
 * with the layout owning the page title (see ROUTE_TITLES) — no `h1` here.
 */

import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { Blocks, BookOpen, ChevronRight, Code, Info } from "lucide-react";
import { Button } from "@/sakuga/ui";
import {
  SettingsEmpty,
  SettingsPageIntro,
  SettingsRow,
  SettingsSection,
  SettingsStatus,
} from "@/components/viking-settings";
import {
  getVikingStatus,
  isBridgeRowMissing,
  normalizeVikingStatus,
  refusalOrError,
} from "@/lib/ocFamilyVikingApi";

interface ResourceSection {
  key: string;
  label: string;
  icon: typeof BookOpen;
  body: string;
  to: string;
  cta: string;
}

const SECTIONS: ResourceSection[] = [
  {
    key: "documentation",
    label: "Documentation",
    icon: BookOpen,
    body: "Open the Context Store to browse local files, preview a file, or find related context.",
    to: "/open-viking/context-store",
    cta: "Open Context Store",
  },
  {
    key: "about",
    label: "About",
    icon: Info,
    body: "Retrieval searches the local context store and saved session history.",
    to: "/open-viking/retrieval",
    cta: "Search the engine",
  },
  {
    key: "sdk-api",
    label: "SDK & API",
    icon: Code,
    body: "Uploads saves a resource reference or a memory note in the local context store after confirmation.",
    to: "/open-viking/uploads",
    cta: "Ingest a resource",
  },
  {
    key: "agent-integrations",
    label: "Agent Integrations",
    icon: Blocks,
    body: "Agent Hub lists saved bot sessions and locally installed skills.",
    to: "/open-viking/agent-hub",
    cta: "Open Agent Hub",
  },
];

const CONSOLE_LINKS = [
  { label: "Context Store", desc: "Browse the local context tree and preview files.", to: "/open-viking/context-store" },
  { label: "Studio", desc: "Open the separate OpenViking Studio.", to: "/open-viking" },
  { label: "Retrieval", desc: "Search the context store and saved session history.", to: "/open-viking/retrieval" },
  { label: "Uploads", desc: "Save a resource reference or memory note.", to: "/open-viking/uploads" },
  { label: "Agent Hub", desc: "Browse bot sessions and installed skills.", to: "/open-viking/agent-hub" },
];

const ENGINE_STATUS_TIMEOUT_MS = 10000;
type EngineStatus = {
  connection: "connected" | "unknown" | "checking" | "unavailable";
  detail?: string;
};

export default function OpenVikingResourcesPage() {
  const navigate = useNavigate();
  const [engine, setEngine] = useState<EngineStatus>({ connection: "checking" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => {
      controller.abort();
      setEngine({ connection: "unavailable", detail: "The local engine status check timed out." });
    }, ENGINE_STATUS_TIMEOUT_MS);

    void getVikingStatus(controller.signal).then((payload) => {
      if (!controller.signal.aborted) setEngine(normalizeVikingStatus(payload));
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      const fallback = "Could not read the local engine status.";
      setEngine({
        connection: "unavailable",
        detail: isBridgeRowMissing(error) ? "Status endpoint unavailable." : refusalOrError(error, fallback),
      });
    }).finally(() => window.clearTimeout(timeout));

    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [attempt]);

  function retryStatus() {
    setEngine({ connection: "checking" });
    setAttempt((previous) => previous + 1);
  }

  return (
    <div className="qb-upstream viking-settings settings-page settings-page--wide" data-testid="open-viking-resources-page">
      <SettingsPageIntro currentPath="/open-viking/resources" showSubnav>
        Open the local context views or the separate OpenViking Studio.
      </SettingsPageIntro>

      <SettingsSection
        title="Console map"
        count={CONSOLE_LINKS.length}
        ariaLabel="Console map"
      >
        {CONSOLE_LINKS.map((link) => (
          <SettingsRow
            key={link.label}
            as="button"
            title={link.label}
            description={link.desc}
            onClick={() => void navigate(link.to)}
            ariaLabel={`Open ${link.label}`}
            testId={`viking-console-link-${link.label.toLowerCase().replace(/\s+/g, "-")}`}
          />
        ))}
      </SettingsSection>

      {SECTIONS.map((section) => (
        <SettingsSection
          key={section.key}
          title={section.label}
          ariaLabel={section.label}
        >
          <SettingsRow
            title={
              <span className="flex items-center gap-2">
                <section.icon className="h-4 w-4" aria-hidden /> {section.label}
              </span>
            }
            description={section.body}
            control={
              <Button variant="secondary" onClick={() => void navigate(section.to)}>
                {section.cta} <ChevronRight className="h-4 w-4" aria-hidden />
              </Button>
            }
            testId={`viking-resource-${section.key}`}
          />
        </SettingsSection>
      ))}

      <SettingsSection
        title="Engine"
        description="Live status of the local context engine backing this console."
        ariaLabel="Engine status"
      >
        {engine.connection === "checking" ? (
          <SettingsEmpty><span role="status">Checking the local engine…</span></SettingsEmpty>
        ) : (
          <SettingsRow
            title="Local context engine"
            description={
              engine.connection === "connected"
                ? "The local engine is responding."
                : <span role={engine.connection === "unavailable" ? "alert" : "status"}>
                    {engine.detail || "The local engine reported an unknown state."}
                  </span>
            }
            control={
              <div className="flex flex-wrap items-center gap-2">
                <SettingsStatus tone={
                  engine.connection === "connected" ? "ok" : engine.connection === "unavailable" ? "danger" : "warn"
                }>
                  {engine.connection}
                </SettingsStatus>
                {engine.connection !== "connected" && (
                  <Button aria-label="Retry engine status" onClick={retryStatus}>Retry</Button>
                )}
              </div>
            }
          />
        )}
      </SettingsSection>
    </div>
  );
}
