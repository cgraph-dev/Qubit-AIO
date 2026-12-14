/**
 * Qubit Office launcher (`/qubit-office`).
 *
 * Qubit Office is a standalone app (its own repo, server and port). The
 * dashboard only launches it; it must not embed the Office client or patch its
 * DOM. This page checks the app's public `/health` probe and opens it in a new
 * tab, with an honest "not running" state when the app is down.
 */
import { ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import {
  SettingsPage,
  SettingsPageHeader,
  SettingsRow,
  SettingsSection,
} from "@/components/console-ui";

type LauncherStatus =
  | { state: "checking" | "invalid" | "unavailable"; url: null }
  | { state: "running" | "stopped"; url: string };

export default function OfficeLauncherPage() {
  const [status, setStatus] = useState<LauncherStatus>({ state: "checking", url: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setStatus({ state: "checking", url: null });

    fetch("/api/office/launcher", { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Office status unavailable");
        const result: LauncherStatus = await response.json();
        if (!controller.signal.aborted) setStatus(result);
      })
      .catch(() => {
        if (!controller.signal.aborted) setStatus({ state: "unavailable", url: null });
      });

    return () => controller.abort();
  }, [attempt]);

  const statusText = {
    checking: "Checking Office status…",
    running: `Running at ${status.url}`,
    stopped: `Not running at ${status.url}`,
    invalid: "Set office.url to a local HTTP address such as http://127.0.0.1:4747/.",
    unavailable: "The dashboard could not check Office status.",
  }[status.state];

  return (
    <SettingsPage wide>
      <SettingsPageHeader
        title="Qubit Office"
        description="Qubit Office is a standalone app with its own server and port. This dashboard launches it; it does not embed the Office client."
      />

      <SettingsSection
        title="Standalone app"
        testId="qubit-office-launcher"
        description={statusText}
        actions={
          status.state !== "running" && status.state !== "checking" ? (
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              onClick={() => setAttempt((value) => value + 1)}
            >
              Retry
            </button>
          ) : null
        }
      >
        <SettingsRow
          title="Open Qubit Office"
          description={
            status.state === "stopped" ? (
              <span>
                Start it from the Qubit-Office repo with{" "}
                <code>npm start</code>, or run it with Docker. Then Retry.
              </span>
            ) : (
              <span>The app opens in a new tab at its own address.</span>
            )
          }
          control={
            status.state === "running" ? (
              <a className="btn btn--primary btn--sm" href={status.url} target="_blank" rel="noopener noreferrer">
                Open Qubit Office <ExternalLink size={16} aria-hidden="true" />
              </a>
            ) : (
              <button type="button" className="btn btn--primary btn--sm" disabled>
                Open Qubit Office
              </button>
            )
          }
          testId="qubit-office-open"
        />
      </SettingsSection>

      <SettingsSection
        title="How it works"
        description="Qubit Office reads the Claude Code and Codex sources itself, the same as Habblaud. Qubit is added as an additional source in the standalone app; this dashboard only provides the link."
      >
        <SettingsRow
          title="Default address"
          description={
            <span>
              <code>http://127.0.0.1:4747/</code>. If you change{" "}
              <code>QUBIT_OFFICE_PORT</code>, set <code>office.url</code> to the same address
              in the Qubit dashboard configuration.
            </span>
          }
          testId="qubit-office-address"
        />
      </SettingsSection>
    </SettingsPage>
  );
}
