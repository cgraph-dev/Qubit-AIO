/**
 * Qubit Office launcher (`/qubit-office`).
 *
 * Qubit Office is a standalone app (its own repo, server and port). The
 * dashboard only launches it; it must not embed the Office client or patch its
 * DOM. This page checks the app's public `/health` probe and opens it in a new
 * tab, with an honest "not running" state when the app is down.
 */
import { useEffect, useState } from "react";
import {
  SettingsPage,
  SettingsPageHeader,
  SettingsRow,
  SettingsSection,
} from "@/components/console-ui";

const DEFAULT_URL = "http://127.0.0.1:4747/";
type Status = "checking" | "running" | "stopped";

export default function OfficeLauncherPage() {
  const [status, setStatus] = useState<Status>("checking");
  const [url, setUrl] = useState(DEFAULT_URL);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const nextUrl = `http://${window.location.hostname || "127.0.0.1"}:4747/`;
    setUrl(nextUrl);
    setStatus("checking");
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 1500);
    fetch(`${nextUrl}health`, { signal: controller.signal, cache: "no-store" })
      .then((res) => setStatus(res.ok ? "running" : "stopped"))
      .catch(() => setStatus("stopped"))
      .finally(() => window.clearTimeout(timer));
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [attempt]);

  const statusText =
    status === "running"
      ? `Running at ${url}`
      : status === "stopped"
        ? `Not running at ${url}`
        : `Checking ${url}…`;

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
          status === "stopped" ? (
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
            status === "stopped" ? (
              <span>
                Start it from the Qubit-Office repo with{" "}
                <code>npm start</code>, or run it with Docker. Then Retry.
              </span>
            ) : (
              <span>The app opens in a new tab at its own address.</span>
            )
          }
          control={
            <a
              className="btn btn--primary btn--sm"
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              aria-disabled={status !== "running"}
              onClick={(event) => {
                if (status !== "running") event.preventDefault();
              }}
            >
              Open Qubit Office
            </a>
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
              <code>{DEFAULT_URL}</code>, configurable with{" "}
              <code>QUBIT_OFFICE_PORT</code> and{" "}
              <code>QUBIT_OFFICE_HOST</code> in the Qubit-Office repo.
            </span>
          }
          testId="qubit-office-address"
        />
      </SettingsSection>
    </SettingsPage>
  );
}
