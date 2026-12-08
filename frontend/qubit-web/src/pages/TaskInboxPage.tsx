/**
 * Task inbox — ledger history, suggestions, mentions.
 *
 * Qubit-owned page (route `/qubit-task-inbox`).
 *
 * (a) The read-only task ledger plus the read-only suggestion list; cancel and
 * retry run via a real action receipt or an in-flight chat session (never a bare
 * task id, which maps to no live run) through the shared confirmation
 * round-trip. `tasks.dismiss` keeps no delivery registry, so it is
 * disabled-with-reason.
 * (b) `mentions.list` / `mentions.dismiss` run no inbox service, so both are
 * disabled-with-reason with the channels counterpart link.
 * (c) `taskSuggestions.create` / `accept` / `dismiss` keep no ephemeral
 * registry, so all three are disabled-with-reason with the `qubit cron add`
 * counterpart link.
 *
 * Look mirrors the upstream workboard UI 1:1 (Qubit voice, rebranded):
 * `ui/src/ui/views/workboard.ts` `renderWorkboard` —
 * `section.workboard > .workboard-main > .workboard-toolbar` (filters +
 * actions) `> .workboard-health` strip `> .callout` error `> .workboard-board`
 * of `section.workboard-column` (header with `h2` + count, then cards) `>`
 * `.workboard-empty-state`. Upstream ships no dedicated tasks/mentions inbox
 * view (closest patterns: `tasks.list`/`tasks.get` ledger refresh in
 * `ui/src/ui/controllers/workboard.ts`, channel mention gating in
 * `src/plugin-sdk/channel-mention-gating.ts`, and the `taskflow-inbox-triage`
 * skill), so the inbox columns below are the closest arrangement of those
 * patterns; every backend call, confirm-gating step, and verbatim refusal
 * reason is unchanged (look changes, behavior doesn't).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Info } from "lucide-react";
import { Link } from "react-router";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { Label } from "@nous-research/ui/ui/components/label";
import { ConfirmDialog } from "@nous-research/ui/ui/components/confirm-dialog";
import {
  MENTIONS_REFUSAL,
  TASKS_DISMISS_REFUSAL,
  cancelTask,
  acceptIdea,
  dismissIdea,
  getTaskLedger,
  getTaskIdeas,
  normalizeSuggestions,
  normalizeTasks,
  retryTask,
  type GatewayRefusal,
  type SuggestionRow,
  type TaskRow,
} from "@/lib/ocFamilyBoardApi";
import { refusalOrError } from "@/lib/policy-refusal";
import { Button, Checkbox, Input, Select, SakugaLoading, emitFx, showSakugaToast } from "@/sakuga/ui";

type InboxViewPreset = "all" | "tasks" | "suggestions";

function taskControlIssue(outcome: unknown, kind: "cancel" | "retry"): string | null {
  const receipt = outcome as {
    state?: string;
    cancelled?: boolean;
    detail?: string;
    result?: { detail?: string };
  } | null;
  const state = receipt?.state?.toUpperCase();
  if (kind === "cancel") {
    if (receipt?.cancelled === true && (state === "OK" || state === "CANCELLED")) return null;
    return receipt?.result?.detail || receipt?.detail || "No running task was cancelled.";
  }
  if (state === "OK" || state === "PARTIAL") return null;
  return receipt?.result?.detail || receipt?.detail || "The task was not retried.";
}

/**
 * A typed refusal is never a working capability — so this row is a legible
 * dead end, not a code-shaped button. It says plainly (a) what the verb does,
 * (b) what you can do instead right now, and (c) how an operator unblocks it
 * (the exact handler that returns the refusal). The `data-testid` and the
 * verbatim code badge stay so the refusal remains machine-detectable.
 */
function RefusalRow({
  refusal,
  counterpartTo,
  counterpartLabel = "Open it",
  unblock,
}: {
  refusal: GatewayRefusal;
  counterpartTo?: string;
  counterpartLabel?: string;
  unblock: string;
}) {
  return (
    <div className="rounded-md border border-dashed p-3 space-y-2" data-testid={`refusal-${refusal.code}`}>
      <div className="flex items-center gap-2 flex-wrap">
        <code className="text-xs font-mono">{refusal.method}</code>
        <Badge tone="secondary">{refusal.code}</Badge>
      </div>
      <p className="text-sm text-muted-foreground">{refusal.detail}</p>
      <p className="text-sm">
        <span className="font-medium">Needs: </span>
        {refusal.prerequisite}
      </p>
      <p className="text-sm">
        <span className="font-medium">Use instead: </span>
        <code className="text-xs font-mono">{refusal.counterpart}</code>
        {counterpartTo ? (
          <>
            {" — "}
            <Link className="underline" to={counterpartTo}>
              {counterpartLabel}
            </Link>
          </>
        ) : null}
      </p>
      <p className="text-sm text-muted-foreground">
        <span className="font-medium">Unblocked by an operator: </span>
        {unblock}
      </p>
      <Button disabled title={refusal.detail}>
        {refusal.method} — unavailable (operator-gated)
      </Button>
    </div>
  );
}

export default function TaskInboxPage() {
  const [tasks, setTasks] = useState<TaskRow[]>([]);
  const [suggestions, setSuggestions] = useState<SuggestionRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inboxRead = useRef(0);

  // Toolbar-local view state only (mirrors the upstream workboard toolbar:
  // search, view preset, hide-empty, refresh status). Never sent to the
  // backend; every backend call below is unchanged.
  const [query, setQuery] = useState("");
  const [viewPreset, setViewPreset] = useState<InboxViewPreset>("all");
  const [hideEmpty, setHideEmpty] = useState(false);
  const [lastRefreshAt, setLastRefreshAt] = useState<number | null>(null);

  const [receiptId, setReceiptId] = useState("");
  const [session, setSession] = useState("");
  const [taskId, setTaskId] = useState("");

  const [brokerConfirm, setBrokerConfirm] = useState<{
    title: string;
    description: string;
  } | null>(null);
  const confirmResolverRef = useRef<((ok: boolean) => void) | null>(null);

  const askBrokerConfirm = useCallback((title: string, description: string) => {
    return new Promise<boolean>((resolve) => {
      confirmResolverRef.current = resolve;
      setBrokerConfirm({ title, description });
    });
  }, []);

  const settleBrokerConfirm = useCallback((ok: boolean) => {
    const resolve = confirmResolverRef.current;
    confirmResolverRef.current = null;
    setBrokerConfirm(null);
    resolve?.(ok);
  }, []);

  const load = useCallback(async () => {
    const request = ++inboxRead.current;
    setLoading(true);
    setError("");
    try {
      const [ledger, sugg] = await Promise.all([getTaskLedger(), getTaskIdeas()]);
      if (request !== inboxRead.current) return;
      setTasks(normalizeTasks(ledger));
      setSuggestions(normalizeSuggestions(sugg));
      setLastRefreshAt(Date.now());
    } catch (e) {
      if (request !== inboxRead.current) return;
      const message = refusalOrError(e, "Failed to load the task inbox.");
      setError(message);
      showSakugaToast(message);
      emitFx("error");
    } finally {
      if (request === inboxRead.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const target = {
    receiptId: receiptId.trim(),
    session: session.trim(),
    taskId: taskId.trim(),
  };
  const hasTarget = Boolean(target.receiptId || target.session || target.taskId);

  const runControl = useCallback(
    async (kind: "cancel" | "retry") => {
      if (busy || !hasTarget) return;
      setBusy(true);
      setError("");
      const title = kind === "cancel" ? "Cancel" : "Retry";
      try {
        const call =
          kind === "cancel"
            ? cancelTask(target, (detail) => askBrokerConfirm(`${title} task`, detail))
            : retryTask(target, (detail) => askBrokerConfirm(`${title} task`, detail));
        const issue = taskControlIssue(await call, kind);
        if (issue) {
          setError(issue);
          showSakugaToast(issue);
          emitFx("error");
          return;
        }
        showSakugaToast(`${title} accepted`);
        emitFx("success");
        await load();
      } catch (e) {
        const message = refusalOrError(e, `${title} failed.`);
        setError(message);
        showSakugaToast(message);
        emitFx("error");
      } finally {
        setBusy(false);
      }
    },
    [askBrokerConfirm, busy, hasTarget, load, receiptId, session, taskId],
  );

  const decideIdea = useCallback(
    async (row: SuggestionRow, action: "accept" | "dismiss") => {
      if (busy || !row.id) return;
      setBusy(true);
      setError("");
      const verb = action === "accept" ? "Accept" : "Dismiss";
      try {
        const call =
          action === "accept"
            ? acceptIdea(row.id, (detail) =>
                askBrokerConfirm(`Accept “${row.title || row.id}”`, detail),
              )
            : dismissIdea(row.id, (detail) =>
                askBrokerConfirm(`Dismiss “${row.title || row.id}”`, detail),
              );
        await call;
        showSakugaToast(`${verb} accepted`);
        emitFx("success");
        await load();
      } catch (e) {
        const message = refusalOrError(e, `${verb} failed.`);
        setError(message);
        showSakugaToast(message);
        emitFx("error");
      } finally {
        setBusy(false);
      }
    },
    [askBrokerConfirm, busy, load],
  );

  const q = query.trim().toLowerCase();
  const matches = (...parts: Array<string | undefined>) =>
    q === "" || parts.filter(Boolean).join(" ").toLowerCase().includes(q);
  const visibleTasks = tasks.filter((t) => matches(t.id, t.title, t.state, t.session));
  const visibleSuggestions = suggestions.filter((s) =>
    matches(s.id, s.prompt, s.title, s.reason),
  );

  const showTasksColumn =
    (viewPreset === "all" || viewPreset === "tasks") && !(hideEmpty && visibleTasks.length === 0 && viewPreset === "all");
  const showSuggestionsColumn =
    (viewPreset === "all" || viewPreset === "suggestions") &&
    !(hideEmpty && visibleSuggestions.length === 0 && viewPreset === "all");
  const showFilteredEmpty =
    q !== "" && visibleTasks.length === 0 && visibleSuggestions.length === 0;

  const healthItems: Array<{ key: InboxViewPreset; label: string; count: number }> = [
    { key: "tasks", label: "Ledger entries", count: tasks.length },
    { key: "suggestions", label: "Suggestions", count: suggestions.length },
  ];

  return (
    <section className="workboard">
      <div className="workboard-main space-y-6 p-4">
        <header className="workboard-heading">
          <div className="workboard-heading__identity">
            <h2 className="workboard-page-title text-xl font-semibold">Task inbox</h2>
            <p className="text-sm text-muted-foreground">
              Read-only ledger history and the live derived ideas inbox; cancel/retry run
              against a real receipt or session, and accept/dismiss record a real decision.
            </p>
          </div>
        </header>

        <div className="workboard-toolbar">
          <div className="workboard-toolbar__filters">
            <div className="space-y-1">
              <Label htmlFor="task-inbox-search">Search</Label>
              <Input
                id="task-inbox-search"
                label="Search"
                type="search"
                value={query}
                onChange={setQuery}
                placeholder="Search ledger and suggestions…"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="task-inbox-view">View</Label>
              <Select
                id="task-inbox-view"
                label="View"
                value={viewPreset}
                onChange={(value) => setViewPreset(value as InboxViewPreset)}
                options={[
                  { value: "all", label: "All sections" },
                  { value: "tasks", label: "Task ledger" },
                  { value: "suggestions", label: "Suggestions" },
                ]}
              />
            </div>
            <Checkbox
              id="task-inbox-hide-empty"
              checked={hideEmpty}
              onChange={setHideEmpty}
              aria-label="Hide empty sections"
            >
              Hide empty sections
            </Checkbox>
            {lastRefreshAt ? (
              <span className="workboard-refresh-status">
                Last refreshed{" "}
                {new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(
                  new Date(lastRefreshAt),
                )}
              </span>
            ) : null}
          </div>
          <div className="workboard-toolbar__actions">
            <Button variant="secondary" onClick={() => load()} disabled={loading}>
              Reload
            </Button>
          </div>
        </div>

        <div className="workboard-health" aria-label="Inbox health">
          {healthItems.map((item) => (
            <Button
              key={item.key}
              variant="secondary"
              className={`workboard-health__item workboard-health__item--${item.key} ${
                viewPreset === item.key ? "workboard-health__item--active" : ""
              } ${item.count === 0 ? "workboard-health__item--empty" : ""}`}
              aria-pressed={viewPreset === item.key}
              aria-label={`${item.count} ${item.label}`}
              onClick={() => setViewPreset((prev) => (prev === item.key ? "all" : item.key))}
            >
              <strong>{item.count}</strong>
              {item.label}
            </Button>
          ))}
        </div>

        {loading ? (
          <div role="status" aria-busy="true" className="flex flex-col items-start gap-1">
            <SakugaLoading label="Loading task inbox…" />
          </div>
        ) : null}
        {error ? (
          <div className="callout danger" role="alert">
            {error}
          </div>
        ) : null}

        {showFilteredEmpty ? (
          <div className="workboard-empty-state" role="status">
            <strong>No inbox entries match this filter</strong>
            <span>Clear the search or show all sections.</span>
          </div>
        ) : null}

        <div className="workboard-board-viewport">
          <div className="workboard-board workboard-board--comfortable">
            {showTasksColumn ? (
            <section className="workboard-column workboard-column--tasks">
              <div className="workboard-column__header">
                <h2>Task ledger</h2>
                <span>{visibleTasks.length}</span>
              </div>
              <div className="workboard-column__cards">
                <Card>
                  <CardContent className="pt-4 space-y-2">
                    <div className="flex items-center gap-2">
                      <Button variant="secondary" onClick={() => load()} disabled={loading}>
                        Reload
                      </Button>
                    </div>
                    {visibleTasks.length === 0 && !loading ? (
                      <div className="space-y-1" data-testid="tasks-empty">
                        <p className="text-sm text-muted-foreground">No ledger entries yet.</p>
                        <p className="text-sm text-muted-foreground">
                          The ledger is read-only history of work Qubit has run or scheduled:
                          an entry appears here once a background task, a scheduled job
                          (<code className="text-xs font-mono">qubit cron add</code>), or a
                          kanban run finishes with a recorded state.
                        </p>
                      </div>
                    ) : (
                      <ul className="space-y-1">
                        {visibleTasks.map((t) => (
                          <li key={t.id} className="flex items-center gap-2 text-sm flex-wrap">
                            <code className="text-xs font-mono">{t.id}</code>
                            {t.state ? <Badge tone="outline">{t.state}</Badge> : null}
                            <span>{t.title}</span>
                            {t.session ? (
                              <span className="text-muted-foreground">· {t.session}</span>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </CardContent>
                </Card>
              </div>
            </section>
          ) : null}

          {showSuggestionsColumn ? (
            <section className="workboard-column workboard-column--suggestions">
              <div className="workboard-column__header">
                <h2>Ideas</h2>
                <span>{visibleSuggestions.length}</span>
              </div>
              <div className="workboard-column__cards">
                <Card>
                  <CardContent className="pt-4 space-y-2">
                    {visibleSuggestions.length === 0 && !loading ? (
                      <div className="space-y-1" data-testid="suggestions-empty">
                        <p className="text-sm text-muted-foreground">No ideas right now.</p>
                        <p className="text-sm text-muted-foreground">
                          The inbox derives ideas from Qubit&apos;s own stores. A row appears
                          when a scheduled run or ledger task ends <em>failed</em> with a
                          recorded detail, a cron job&apos;s last status is{" "}
                          <em>UNAVAILABLE</em>, a flow hook is switched off, or an active
                          goal has no milestones. Nothing is fabricated — a clean ledger with
                          no open goals yields none.
                        </p>
                        <p className="text-sm">
                          <Link className="underline" to="/cron">
                            Open Schedules (`qubit cron add`)
                          </Link>
                        </p>
                      </div>
                    ) : (
                      <ul className="space-y-2">
                        {visibleSuggestions.map((s) => (
                          <li
                            key={s.id}
                            className="flex flex-col gap-1 border-b border-border pb-2 text-sm"
                          >
                            <div className="flex items-center gap-2 flex-wrap">
                              <code className="text-xs font-mono">{s.id}</code>
                              {s.kind ? <Badge tone="outline">{s.kind}</Badge> : null}
                              <span>{s.title || s.prompt}</span>
                            </div>
                            {s.reason ? (
                              <span className="text-muted-foreground">{s.reason}</span>
                            ) : null}
                            {s.evidence && s.evidence.length > 0 ? (
                              <ul className="space-y-0.5" data-testid={`idea-evidence-${s.id}`}>
                                {s.evidence.map((ev, i) => (
                                  <li
                                    key={`${s.id}-ev-${i}`}
                                    className="text-xs text-muted-foreground"
                                  >
                                    {ev.kind ? <Badge tone="secondary">{ev.kind}</Badge> : null}{" "}
                                    <span className="font-medium">{ev.title || ev.id}</span>
                                    {ev.excerpt ? <> — {ev.excerpt}</> : null}
                                  </li>
                                ))}
                              </ul>
                            ) : null}
                            <div className="flex items-center gap-2">
                              <Button
                                disabled={busy || !s.id}
                                onClick={() => void decideIdea(s, "accept")}
                              >
                                Start this
                              </Button>
                              <Button
                                variant="secondary"
                                disabled={busy || !s.id}
                                onClick={() => void decideIdea(s, "dismiss")}
                              >
                                Dismiss
                              </Button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </CardContent>
                </Card>
              </div>
            </section>
          ) : null}

          <section className="workboard-column workboard-column--controls">
            <div className="workboard-column__header">
              <h2>Cancel / retry via receipt or session</h2>
              <span>2</span>
            </div>
            <div className="workboard-column__cards">
              <Card>
                <CardContent className="pt-4 space-y-3">
                  <p className="text-sm text-muted-foreground">
                    A bare ledger id maps to no live run — cancel and retry need a real
                    action receipt or an in-flight chat session.
                  </p>
                  <div className="flex items-end gap-2 flex-wrap">
                    <div className="space-y-1">
                      <Label htmlFor="task-inbox-receipt">Receipt id</Label>
                      <Input
                        id="task-inbox-receipt"
                        label="Receipt id"
                        value={receiptId}
                        onChange={setReceiptId}
                        placeholder="action receipt"
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="task-inbox-session">Session</Label>
                      <Input
                        id="task-inbox-session"
                        label="Session"
                        value={session}
                        onChange={setSession}
                        placeholder="chat session"
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="task-inbox-task">Ledger id (read-only)</Label>
                      <Input
                        id="task-inbox-task"
                        label="Ledger id (read-only)"
                        value={taskId}
                        onChange={setTaskId}
                        placeholder="task id"
                      />
                    </div>
                    <Button disabled={busy || !hasTarget} onClick={() => runControl("cancel")}>
                      Cancel
                    </Button>
                    <Button variant="secondary" disabled={busy || !hasTarget} onClick={() => runControl("retry")}>
                      Retry
                    </Button>
                  </div>
                  <RefusalRow
                    refusal={TASKS_DISMISS_REFUSAL}
                    unblock="register a detached-task/subagent completion-delivery registry, then wire `tasks.dismiss` onto it in voicebridge/gateway/qubit_handlers/scheduler_media.py:_tasks_dismiss (currently returns TASKS_DISMISS_OPERATOR_REQUIRED unconditionally)."
                  />
                </CardContent>
              </Card>
            </div>
          </section>

          <section className="workboard-column workboard-column--mentions">
            <div className="workboard-column__header">
              <h2>Mentions (disabled with reason)</h2>
              <span>1</span>
            </div>
            <div className="workboard-column__cards">
              <Card>
                <CardContent className="pt-4 space-y-3">
                  <h3 className="font-medium flex items-center gap-2">
                    <Info size={16} /> Mentions (disabled with reason)
                  </h3>
                  <RefusalRow
                    refusal={MENTIONS_REFUSAL}
                    counterpartTo="/channels"
                    counterpartLabel="Open channels"
                    unblock="stand up a human-mention inbox service backed by the configured message channels, then wire `mentions.list`/`mentions.dismiss` in voicebridge/gateway/qubit_handlers/scheduler_media.py."
                  />
                </CardContent>
              </Card>
            </div>
          </section>

          <section className="workboard-column workboard-column--suggestion-writes">
            <div className="workboard-column__header">
              <h2>Ideas backend</h2>
              <span>1</span>
            </div>
            <div className="workboard-column__cards">
              <Card>
                <CardContent className="pt-4 space-y-3">
                  <h3 className="font-medium flex items-center gap-2">
                    <Info size={16} /> Live derivation
                  </h3>
                  <p className="text-sm text-muted-foreground">
                    The Ideas column above is served by{" "}
                    <code className="text-xs font-mono">/api/qubit/bot/ideas-list</code>{" "}
                    (accept/dismiss over{" "}
                    <code className="text-xs font-mono">ideas-accept</code> /{" "}
                    <code className="text-xs font-mono">ideas-dismiss</code>). Rows
                    derive from the task ledger, cron schedules, flow hooks, and the
                    goal sidecar — nothing is fabricated.
                  </p>
                  <p className="text-sm text-muted-foreground">
                    Durable scheduled work lives on the Schedules page:{" "}
                    <Link className="underline" to="/cron">
                      Open Schedules (`qubit cron add`)
                    </Link>
                    .
                  </p>
                </CardContent>
              </Card>
            </div>
          </section>
        </div>
        </div>

        <ConfirmDialog
          open={brokerConfirm !== null}
          onCancel={() => settleBrokerConfirm(false)}
          onConfirm={() => settleBrokerConfirm(true)}
          title={brokerConfirm?.title ?? "Confirm task control"}
          description={brokerConfirm?.description ?? "The task backend staged this change for confirmation."}
        />
      </div>
    </section>
  );
}
