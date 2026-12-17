/**
 * Qubit Office launcher (`/qubit-office`).
 *
 * Qubit Office is a standalone app (its own repo, server and port). The
 * dashboard only launches it; it must not embed the Office client or patch its
 * DOM. This page checks the app's public `/health` probe and opens it in a new
 * tab, with an honest "not running" state when the app is down.
 */
import { ExternalLink } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  SettingsPage,
  SettingsPageHeader,
  SettingsRow,
  SettingsSection,
} from "@/components/console-ui";

type LauncherStatus =
  | { state: "checking" | "invalid" | "unavailable"; url: null }
  | { state: "running" | "stopped"; url: string };

function launcherStatus(data: unknown): LauncherStatus {
  if (data && typeof data === "object" && "state" in data) {
    const { state } = data;
    if (state === "invalid") return { state, url: null };
    if ((state === "running" || state === "stopped") && "url" in data && typeof data.url === "string") {
      const url = new URL(data.url);
      if (url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)
        && !url.username && !url.password && url.port !== "0" && url.href === url.origin + "/") {
        return { state, url: url.href };
      }
    }
  }
  return { state: "unavailable", url: null };
}

export default function OfficeLauncherPage() {
  const [status, setStatus] = useState<LauncherStatus>({ state: "checking", url: null });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const opening = useRef<Window | null>(null);
  const requested = useRef(false);
  const retry = useRef<HTMLButtonElement>(null);
  const open = useRef<HTMLAnchorElement>(null);
  const restoreFocus = useRef(false);

  useEffect(() => {
    if (!restoreFocus.current || status.state === "checking") return;
    restoreFocus.current = false;
    if (document.activeElement === document.body) (open.current ?? retry.current)?.focus();
  }, [status]);

  useEffect(() => {
    const controller = new AbortController();

    let poll: number;
    const start = requested.current;
    requested.current = false;
    const token = window.__QUBIT_SESSION_TOKEN__ ?? "";
    function failed() {
      opening.current?.close();
      opening.current = null;
      setBusy(false);
      setStatus({ state: "unavailable", url: null });
    }
    const timer = window.setTimeout(() => {
      controller.abort();
      failed();
    }, 5000);

    fetch("/api/office/launcher", { signal: controller.signal, cache: "no-store",
      ...(start ? { method: "POST", headers: {
        "X-Qubit-Office": "start", "X-Api-Token": token, "X-Qubit-Session-Token": token,
      } } : {}),
    })
      .then(async (response) => {
        if (!response.ok) throw new Error("Office status unavailable");
        const data = await response.json();
        if (controller.signal.aborted) return;
        const result = launcherStatus(data);
        setStatus(result);
        if (result.state === "stopped" && data.busy) {
          setBusy(true);
          poll = window.setTimeout(() => setAttempt(n => n + 1), 1200);
          return;
        }
        setBusy(false);
        setError(data.error || "");
        const tab = opening.current;
        opening.current = null;
        if (tab && !tab.closed) {
          if (result.state === "running") tab.location.replace(result.url);
          else tab.close();
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) failed();
      })
      .finally(() => window.clearTimeout(timer));

    return () => {
      window.clearTimeout(poll);
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [attempt]);

  useEffect(() => () => opening.current?.close(), []);

  function startOffice() {
    const tab = window.open("about:blank", "_blank");
    if (tab) {
      tab.opener = null;
      tab.document.title = "Starting Qubit Office";
      tab.document.body.textContent = "Preparing Qubit Office… First-time installation may take a few minutes.";
    }
    opening.current = tab;
    requested.current = true;
    setError("");
    setBusy(true);
    setAttempt(n => n + 1);
  }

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
        description={<span role="status">{busy ? "Preparing Qubit Office…" : error || statusText}</span>}
        actions={
          !busy && status.state !== "running" && status.state !== "checking" ? (
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              ref={retry}
              onClick={() => {
                setError("");
                restoreFocus.current = true;
                setStatus({ state: "checking", url: null });
                setAttempt((value) => value + 1);
              }}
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
                Starts Office locally. If missing, downloads and builds it from GitHub using Git, Node.js 22.12+ and npm.
              </span>
            ) : (
              <span>The app opens in a new tab at its own address.</span>
            )
          }
          control={
            status.state === "running" ? (
              <a ref={open} className="btn btn--primary btn--sm" href={status.url} target="_blank" rel="noopener noreferrer">
                Open Qubit Office <ExternalLink size={16} aria-hidden="true" />
              </a>
            ) : (
              <button type="button" className="btn btn--primary btn--sm" onClick={startOffice} disabled={busy || status.state !== "stopped"}>
                Open Qubit Office
              </button>
            )
          }
          testId="qubit-office-open"
        />
      </SettingsSection>

      <SettingsSection
        title="How it works"
        description="Qubit Office reads the Claude Code and Codex sources itself, the same as Habblaud. Qubit is added as an additional source in the standalone app; this dashboard can install and start the local server."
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
