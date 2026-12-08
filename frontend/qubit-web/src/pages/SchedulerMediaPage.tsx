/**
 * Scheduler + media console (route /qubit-scheduler).
 *
 * Structure mirrors the ported settings surfaces in this app
 * (`.settings-page` > `.settings-section` > `.settings-group` > `.settings-row`):
 * a page intro, then the live summary tile strip, the schedule toggle, the
 * speech-profile form, the read-only power state, the task cancel/retry lane,
 * and the operations Qubit genuinely cannot run (each an honest status row
 * with its exact prerequisite — never a bare dead button).
 *
 * Behaviour is unchanged from the Qubit backend contract below:
 * the schedule toggle (native Cron pause/resume), the TTS provider/
 * enable/disable/persona writes through the canonical speech profiles
 * (confirm-gated), the power-state reads (`gateway.suspend.prepare` /
 * `gateway.suspend.resume`), and task cancel/retry by receipt or session
 * (confirm-gated).
 *
 * Everything without a local counterpart — per-job scratch, the suspend
 * handoff, the portal proxy, suggestion registry, dismiss registries, and the
 * mention inbox — is listed under "Not available on Qubit" with the exact
 * backend prerequisite. These render as status rows (not controls): there is
 * no route behind them, so there is nothing to click. The portal rows are
 * labeled "Qubit Gateway Portal (proxy)" to disambiguate them from the billing
 * portal on the System page.
 */
import { useCallback, useEffect, useState } from "react";

import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { Link } from "react-router";
import { Button, Checkbox, Input, Select, SakugaLoading, emitFx } from "@/sakuga/ui";
import { api, ConfirmRequiredError } from "@/lib/api";

import {
  DISABLED_SCHEDULER_ACTIONS,
  TTS_PROVIDERS,
  cancelTask,
  disableTtsProfile,
  enableTtsProfile,
  getSuspendPrepare,
  getSuspendResume,
  retryTask,
  setTtsPersona,
  setTtsProvider,
  type SuspendReadResponse,
  type TtsMutationResponse,
} from "@/lib/ocFamilyTalkApi";
import { taskControlIssue } from "@/lib/ocFamilyTasksApi";
import { refusalOrError } from "@/lib/policy-refusal";

/** Button press IS the confirmation (same pattern as the product pages). */
const CONFIRM_YES = () => true;

function errText(e: unknown, fallback: string): string {
  return refusalOrError(e, fallback);
}

function speechWriteIssue(outcome: TtsMutationResponse): string | null {
  if (outcome.state === "OK" && outcome.applied !== false) return null;
  return outcome.detail || "The speech settings could not be updated.";
}

export default function SchedulerMediaPage() {
  const [cronId, setCronId] = useState("");
  const [cronProfile, setCronProfile] = useState("default");
  const [cronEnabled, setCronEnabled] = useState(true);

  const [ttsProvider, setTtsProviderChoice] = useState<string>(TTS_PROVIDERS[0]);
  const [ttsProfile, setTtsProfile] = useState("");
  const [ttsPersona, setTtsPersonaInput] = useState("");
  const [ttsSession, setTtsSession] = useState("");

  const [prepare, setPrepare] = useState<SuspendReadResponse | null>(null);
  const [resume, setResume] = useState<SuspendReadResponse | null>(null);
  const [powerState, setPowerState] = useState<"loading" | "ready" | "error">("loading");
  const [powerError, setPowerError] = useState<string | null>(null);

  const [cancelRef, setCancelRef] = useState("");
  const [cancelSession, setCancelSession] = useState("");
  const [retryRef, setRetryRef] = useState("");
  const [retrySession, setRetrySession] = useState("");

  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadPower = useCallback(async () => {
    setPowerState("loading");
    setPowerError(null);
    try {
      const [prep, res] = await Promise.all([getSuspendPrepare(), getSuspendResume()]);
      setPrepare(prep);
      setResume(res);
      setPowerState("ready");
    } catch (e) {
      setPowerError(errText(e, "Power state failed to load"));
      setPowerState("error");
    }
  }, []);

  useEffect(() => {
    void loadPower();
  }, [loadPower]);

  const runWrite = async <T,>(
    verb: string,
    fn: () => Promise<T>,
    checkOutcome?: (outcome: T) => string | null,
  ) => {
    setBusy(verb);
    setNotice(null);
    setError(null);
    try {
      const outcome = await fn();
      const issue = checkOutcome?.(outcome);
      if (issue) {
        setError(issue);
        emitFx("error");
        return;
      }
      setNotice(`${verb} settled ✓`);
      emitFx("success");
    } catch (e) {
      if (verb === "cron.update" && e instanceof ConfirmRequiredError) {
        setNotice("Schedule change cancelled.");
        return;
      }
      setError(errText(e, `${verb} failed`));
      emitFx("error");
    } finally {
      setBusy(null);
    }
  };

  const handleCronToggle = () =>
    runWrite("cron.update", () => {
      const id = cronId.trim();
      const profile = cronProfile.trim();
      return cronEnabled ? api.resumeCronJob(id, profile) : api.pauseCronJob(id, profile);
    });

  const handleTtsProvider = () =>
    runWrite("tts.setProvider", () => setTtsProvider(ttsProvider, CONFIRM_YES), speechWriteIssue);

  const handleTtsEnable = () =>
    runWrite("tts.enable", () => enableTtsProfile(ttsProfile.trim(), CONFIRM_YES), speechWriteIssue);

  const handleTtsDisable = () =>
    runWrite("tts.disable", () => disableTtsProfile(ttsProfile.trim(), CONFIRM_YES), speechWriteIssue);

  const handleTtsPersona = () =>
    runWrite(
      "tts.setPersona",
      () => setTtsPersona(
        { persona: ttsPersona.trim(), session: ttsSession.trim() },
        CONFIRM_YES,
      ),
      speechWriteIssue,
    );

  const handleCancel = () =>
    runWrite(
      "tasks.cancel",
      () => cancelTask(
        {
          receiptId: cancelRef.trim() || undefined,
          session: cancelSession.trim() || undefined,
        },
        CONFIRM_YES,
      ),
      (outcome) => taskControlIssue(outcome, "cancel"),
    );

  const handleRetry = () =>
    runWrite(
      "tasks.retry",
      () => retryTask(
        {
          receiptId: retryRef.trim() || undefined,
          session: retrySession.trim() || undefined,
        },
        CONFIRM_YES,
      ),
      (outcome) => taskControlIssue(outcome, "retry"),
    );

  return (
    <div className="settings-page settings-page--wide">
      <p className="settings-page__intro">
        Schedule toggles, speech profiles, power state, and task cancel/retry on the
        canonical Qubit backend. Every control here has a live route behind it.
      </p>

      {notice ? (
        <p role="status" className="text-xs text-text-secondary">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}

      {/* ── live summary (read-only summary strip) ── */}
      <section aria-label="Scheduler summary" className="settings-section">
        <div className="settings-section__header">
          <div className="settings-section__copy">
            <h2 className="settings-section__heading">Scheduler summary</h2>
            <p className="settings-section__desc">
              Schedule and speech choices alongside live power state.
            </p>
          </div>
          <div className="settings-section__actions">
            <Button
              variant="secondary"
              onClick={() => void loadPower()}
              disabled={powerState === "loading"}
              aria-label="Refresh power state"
            >
              {powerState === "loading" ? <Spinner /> : "refresh"}
            </Button>
          </div>
        </div>
        <dl className="settings-summary settings-group">
          <div className="settings-summary__tile">
            <dt>Schedule choice</dt>
            <dd className={cronEnabled ? "settings-row__value" : "text-destructive"}>
              {cronEnabled ? "Yes" : "No"}
            </dd>
          </div>
          <div className="settings-summary__tile">
            <dt>Speech provider choice</dt>
            <dd className="settings-row__value settings-row__value--mono">{ttsProvider}</dd>
          </div>
          <div className="settings-summary__tile">
            <dt>Power</dt>
            <dd className="settings-row__value">
              {powerState === "loading"
                ? "…"
                : powerState === "error"
                  ? "unavailable"
                  : "reported"}
            </dd>
          </div>
        </dl>
        {powerError ? (
          <p role="alert" className="settings-section__desc text-destructive">
            {powerError}
          </p>
        ) : null}
      </section>

      {/* ── Native Cron pause and resume ── */}
      <section aria-label="Schedule enabled toggle" className="settings-section">
        <div className="settings-section__copy">
          <h2 className="settings-section__heading">Schedule enabled</h2>
          <p className="settings-section__desc">
            Pause or resume a job using its ID and owning profile from <Link to="/cron">Cron</Link>.
          </p>
        </div>
        <div className="settings-group">
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Job id</div>
              <p className="settings-row__desc">Copy the full job ID.</p>
            </div>
            <div className="settings-row__control">
              <Input
                label="Schedule job id"
                value={cronId}
                onChange={setCronId}
                placeholder="job id"
                className="qsk-field"
              />
            </div>
          </div>
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Profile</div>
            </div>
            <div className="settings-row__control">
              <Input
                label="Schedule profile"
                value={cronProfile}
                onChange={setCronProfile}
                placeholder="default"
                className="qsk-field"
              />
            </div>
          </div>
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Enabled</div>
              <p className="settings-row__desc">Pause or resume the schedule.</p>
            </div>
            <div className="settings-row__control">
              <Checkbox
                checked={cronEnabled}
                onChange={setCronEnabled}
                aria-label="Schedule enabled"
              >
                enabled
              </Checkbox>
            </div>
          </div>
          <div className="settings-row settings-row--actions">
            <div className="settings-row__text">
              <div className="settings-row__title">Apply</div>
            </div>
            <div className="settings-row__control">
              <Button
                onClick={() => void handleCronToggle()}
                disabled={busy !== null || !cronId.trim() || !cronProfile.trim()}
                aria-label="Apply schedule enabled toggle"
              >
                {busy === "cron.update" ? <Spinner /> : "apply"}
              </Button>
            </div>
          </div>
        </div>
      </section>

      {/* ── TTS writes (confirm-gated) ── */}
      <section aria-label="Speech profiles" className="settings-section">
        <div className="settings-section__copy">
          <h2 className="settings-section__heading">Speech (TTS)</h2>
          <p className="settings-section__desc">
            Qubit keeps no global TTS auto-mode flag or persona bundle: enable/disable
            flips the per-profile flag and persona selects a profile for a session.
          </p>
        </div>
        <div className="settings-group">
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Provider</div>
              <p className="settings-row__desc">Choose the speech-out provider to save.</p>
            </div>
            <div className="settings-row__control">
              <Select
                label="TTS provider"
                options={TTS_PROVIDERS.map((p) => ({ value: p, label: p }))}
                value={ttsProvider}
                onChange={setTtsProviderChoice}
              />
              <Button
                onClick={() => void handleTtsProvider()}
                disabled={busy !== null}
                aria-label="Set TTS provider"
              >
                {busy === "tts.setProvider" ? <Spinner /> : "set provider"}
              </Button>
            </div>
          </div>
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Speech-out profile</div>
              <p className="settings-row__desc">
                Enable or disable the named speech-out profile.
              </p>
            </div>
            <div className="settings-row__control">
              <Input
                label="Speech-out profile id"
                value={ttsProfile}
                onChange={setTtsProfile}
                placeholder="speech-out profile id"
                className="qsk-field"
              />
              <Button
                onClick={() => void handleTtsEnable()}
                disabled={busy !== null || !ttsProfile.trim()}
                aria-label="Enable TTS profile"
              >
                {busy === "tts.enable" ? <Spinner /> : "enable"}
              </Button>
              <Button
                variant="secondary"
                onClick={() => void handleTtsDisable()}
                disabled={busy !== null || !ttsProfile.trim()}
                aria-label="Disable TTS profile"
              >
                {busy === "tts.disable" ? <Spinner /> : "disable"}
              </Button>
            </div>
          </div>
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Persona</div>
              <p className="settings-row__desc">
                Select a speech-out profile for a session.
              </p>
            </div>
            <div className="settings-row__control">
              <Input
                label="TTS persona"
                value={ttsPersona}
                onChange={setTtsPersonaInput}
                placeholder="persona (speech-out profile id)"
                className="qsk-field"
              />
              <Input
                label="TTS persona session"
                value={ttsSession}
                onChange={setTtsSession}
                placeholder="session id"
                className="qsk-field"
              />
              <Button
                onClick={() => void handleTtsPersona()}
                disabled={busy !== null || !ttsPersona.trim() || !ttsSession.trim()}
                aria-label="Set TTS persona"
              >
                {busy === "tts.setPersona" ? <Spinner /> : "set persona"}
              </Button>
            </div>
          </div>
        </div>
      </section>

      {/* ── suspend prepare/resume (power-state read) ── */}
      <section aria-label="Power state" className="settings-section">
        <div className="settings-section__copy">
          <h2 className="settings-section__heading">Power state</h2>
          <p className="settings-section__desc">
            Qubit never drains or suspends its process from here; this reports the
            real local power/e-stop state only.
          </p>
        </div>
        <div className="settings-group">
          {powerState === "loading" ? (
            <div className="settings-row">
              <div className="settings-row__text">
                <div className="settings-row__title flex items-center gap-2">
                  <SakugaLoading label="Reading power state…" />
                </div>
              </div>
            </div>
          ) : powerState === "error" ? (
            <div className="settings-row">
              <div className="settings-row__text">
                <p role="alert" className="settings-row__desc text-destructive">
                  {powerError}
                </p>
              </div>
            </div>
          ) : (
            <div className="settings-row settings-row--stacked">
              <div className="settings-row__text">
                <div className="settings-row__title">Reported state</div>
              </div>
              <div className="settings-row__control">
                <pre className="max-h-40 w-full overflow-auto whitespace-pre-wrap text-left text-xs text-text-secondary">
                  {JSON.stringify({ prepare, resume }, null, 2)}
                </pre>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* ── tasks.cancel / tasks.retry (confirm-gated) ── */}
      <section aria-label="Task cancel and retry" className="settings-section">
        <div className="settings-section__copy">
          <h2 className="settings-section__heading">Task cancel / retry</h2>
          <p className="settings-section__desc">
            Cancel and retry resolve a real action receipt or an in-flight chat
            session. A bare ledger id maps to no live run and stays uncancelled.
          </p>
        </div>
        <div className="settings-group">
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Cancel</div>
              <p className="settings-row__desc">Receipt id or session.</p>
            </div>
            <div className="settings-row__control">
              <Input
                label="Cancel receipt id"
                value={cancelRef}
                onChange={setCancelRef}
                placeholder="receipt id"
                className="qsk-field"
              />
              <Input
                label="Cancel session"
                value={cancelSession}
                onChange={setCancelSession}
                placeholder="session (alternative)"
                className="qsk-field"
              />
              <Button
                onClick={() => void handleCancel()}
                disabled={busy !== null || (!cancelRef.trim() && !cancelSession.trim())}
                aria-label="Cancel task"
              >
                {busy === "tasks.cancel" ? <Spinner /> : "cancel"}
              </Button>
            </div>
          </div>
          <div className="settings-row">
            <div className="settings-row__text">
              <div className="settings-row__title">Retry</div>
              <p className="settings-row__desc">Receipt id or session.</p>
            </div>
            <div className="settings-row__control">
              <Input
                label="Retry receipt id"
                value={retryRef}
                onChange={setRetryRef}
                placeholder="receipt id"
                className="qsk-field"
              />
              <Input
                label="Retry session"
                value={retrySession}
                onChange={setRetrySession}
                placeholder="session (alternative)"
                className="qsk-field"
              />
              <Button
                onClick={() => void handleRetry()}
                disabled={busy !== null || (!retryRef.trim() && !retrySession.trim())}
                aria-label="Retry task"
              >
                {busy === "tasks.retry" ? <Spinner /> : "retry"}
              </Button>
            </div>
          </div>
        </div>
      </section>

      {/* ── genuinely unavailable (no route behind them) ── */}
      <section aria-label="Unavailable scheduler operations" className="settings-section">
        <div className="settings-section__copy">
          <h2 className="settings-section__heading">
            Not available on Qubit{" "}
            <span className="settings-count">{DISABLED_SCHEDULER_ACTIONS.length}</span>
          </h2>
          <p className="settings-section__desc">
            These operations name a store or service Qubit does not run.
            There is no route behind them, so they are reported here rather than
            offered as controls.
          </p>
        </div>
        <div className="settings-group">
          {DISABLED_SCHEDULER_ACTIONS.map((a) => (
            <div
              key={a.action}
              className="settings-row settings-row--stacked"
              data-state="refused"
              aria-label={`${a.action} unavailable`}
              title={`${a.code}: ${a.reason}`}
            >
              <div className="settings-row__text">
                <div className="settings-row__title font-mono">
                  {a.action.startsWith("portal.")
                    ? `Qubit Gateway Portal (proxy) — ${a.action}`
                    : a.action}
                </div>
                <p className="settings-row__desc">
                  Needs {a.reason}. Counterpart: {a.counterpart}.
                  {a.action.startsWith("portal.")
                    ? " Not the billing portal on the System page."
                    : ""}
                </p>
              </div>
              <div className="settings-row__control">
                <span className="settings-status settings-status--warn" role="note">
                  <span className="settings-status__dot" aria-hidden="true" />
                  {a.code}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
