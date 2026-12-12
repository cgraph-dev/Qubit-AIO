/**
 * OmniRoute page (route /omniroute). Local AI-gateway console.
 *
 * OmniRoute serves `X-Frame-Options: DENY` (+ `frame-ancestors 'none'`), so
 * the dashboard cannot be embedded here — this page shows gateway status,
 * the Qubit wiring (profiles + fallback chain), and opens the dashboard in
 * a new tab. No secret values are ever rendered: the gateway API key lives
 * in the Qubit runtime `.env` as `OMNIROUTE_API_KEY` and is only referenced.
 */
import { useEffect, useState } from "react";
import { api, type TerminalProfileInfo } from "@/lib/api";
import { copyTextToClipboard } from "@/lib/clipboard";
import "./OmniRoutePage.manga.css";

import {
  SettingsPage,
  SettingsPageHeader,
  SettingsRow,
  SettingsSection,
  SettingsValue,
} from "@/components/console-ui";
import { Button, emitFx } from "@/sakuga/ui";

const GATEWAY_DASHBOARD = "http://127.0.0.1:20128";
const GATEWAY_API_BASE = "http://127.0.0.1:20128/v1";

export default function OmniRoutePage() {
  const [profiles, setProfiles] = useState<TerminalProfileInfo[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [copying, setCopying] = useState(false);
  const [copyResult, setCopyResult] = useState<"copied" | "failed" | null>(null);

  useEffect(() => {
    let active = true;
    setFailed(false);
    setProfiles(null);
    void api.getTerminalProfiles().then((rows) => {
      if (active) setProfiles(rows.filter((row) => row.provider.toLowerCase() === "omniroute"));
    }).catch(() => {
      if (active) setFailed(true);
    });
    return () => { active = false; };
  }, [refresh]);

  async function copyAddress() {
    setCopying(true);
    setCopyResult(null);
    try {
      const copied = await copyTextToClipboard(GATEWAY_API_BASE);
      setCopyResult(copied ? "copied" : "failed");
      emitFx(copied ? "success" : "error");
    } catch {
      setCopyResult("failed");
      emitFx("error");
    } finally {
      setCopying(false);
    }
  }

  return (
    <SettingsPage>
      <SettingsPageHeader
        description="OmniRoute gateway links and model profiles registered in Qubit."
        actions={
          <a
            href={GATEWAY_DASHBOARD}
            target="_blank"
            rel="noreferrer"
            className="btn btn--ghost btn--sm"
          >
            Open OmniRoute dashboard (new tab)
          </a>
        }
      />

      <SettingsSection title="Gateway status" testId="omniroute-status">
        <SettingsRow
          title="Server"
          description="Live status is unavailable here. Open OmniRoute to check whether the gateway is running."
          testId="omniroute-status-row"
        />
        <SettingsRow
          title="Default API base URL"
          description={
            <>
              <SettingsValue mono>{GATEWAY_API_BASE}</SettingsValue>
              {copyResult === "copied" ? <span role="status"> Copied.</span> : null}
              {copyResult === "failed" ? <span role="alert"> Could not copy. Select and copy the address manually.</span> : null}
            </>
          }
          control={
            <Button
              type="button"
              variant="secondary"
              className="btn btn--ghost btn--sm"
              disabled={copying}
              onClick={() => void copyAddress()}
            >
              Copy
            </Button>
          }
        />
        <SettingsRow
          title="Default credential reference"
          description={
            <span>
              <SettingsValue mono>env:OMNIROUTE_API_KEY</SettingsValue>
            </span>
          }
        />
      </SettingsSection>

      <SettingsSection
        title="Qubit wiring"
        description="Profile settings come from Qubit's model registry. Check gateway availability in OmniRoute."
      >
        <SettingsRow
          title="Profiles"
          description={
            failed ? <span role="alert">Could not load OmniRoute profiles.</span>
              : profiles === null ? <span role="status">Loading model profiles…</span>
              : profiles.length === 0 ? "No OmniRoute profiles are registered."
              : <span role="list">{profiles.map((profile) => (
                <span key={profile.id} role="listitem" className="block">
                  <SettingsValue mono>{profile.id}</SettingsValue> · {profile.enabled ? "Enabled" : "Disabled"}
                </span>
              ))}</span>
          }
          control={<Button type="button" variant="secondary" onClick={() => setRefresh((value) => value + 1)}>
            {failed ? "Retry" : "Refresh"}
          </Button>}
        />
      </SettingsSection>

      <SettingsSection
        title="Next step"
      >
        <SettingsRow
          title="Connect providers"
          description="Add your provider accounts under Providers in the OmniRoute dashboard so auto has a healthy route to serve."
          control={
            <a
              href={`${GATEWAY_DASHBOARD}/dashboard/providers`}
              target="_blank"
              rel="noreferrer"
              className="btn btn--ghost btn--sm"
            >
              Open Providers
            </a>
          }
        />
      </SettingsSection>
    </SettingsPage>
  );
}
