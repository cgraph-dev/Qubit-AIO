/**
 * /agent-cards — the typed agent card / artifact surface.
 *
 * Ported from the upstream mobile `agent-ui.tsx` (the 1882-line card renderer;
 * MIT, structural port — React + Tailwind, Qubit dark theme, upstream card
 * geometry). The heavy lifting lives in `src/components/om-agent-ui.tsx`.
 *
 * Backend (probed LIVE, real status codes):
 *   GET  /api/qubit/bot/tasks-list          200  read-only task ledger
 *   GET  /api/qubit/bot/ideas-list          200  suggestion ledger
 *   GET  /api/qubit/bot/goals-list          200  goals + schedules sidecar
 *   GET  /api/qubit/bot/alerts-list         200  run receipts
 *   GET  /api/qubit/bot/cards-get?card=..   200/404 rich card by id
 *   GET  /api/qubit/harness/harnesses       200  agent roster
 *
 * Delegation, idea actions and watch schedules use their backend approval and
 * persistence handlers. Notifications show execution receipts.
 */
import { useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router";

import {
  AgentActivityScreen,
  AppsScreen,
  DelegateSheet,
  GoalsScreen,
  IdeasScreen,
  NotificationsSheet,
  TaskDetail,
  useAgentSurface,
} from "@/components/om-agent-ui";
import { cn } from "@/lib/utils";
import { Button } from "@/sakuga/ui";

type CardTab = "activity" | "ideas" | "goals" | "notifications" | "apps";

const TABS: ReadonlyArray<{ id: CardTab; label: string }> = [
  { id: "activity", label: "Activity" },
  { id: "ideas", label: "Ideas" },
  { id: "goals", label: "Goals" },
  { id: "notifications", label: "Notifications" },
  { id: "apps", label: "Apps" },
];

export default function AgentCardsPage() {
  const [search, setSearch] = useSearchParams();
  const tab = TABS.find((item) => item.id === search.get("panel"))?.id ?? "activity";
  const setTab = (next: CardTab) => {
    if (next === tab) return;
    const updated = new URLSearchParams(search);
    if (next === "activity") updated.delete("panel");
    else updated.set("panel", next);
    setSearch(updated);
  };
  const handleTabKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = TABS.findIndex((item) => item.id === tab);
    let next;
    switch (event.key) {
      case "ArrowLeft":
        next = (index - 1 + TABS.length) % TABS.length;
        break;
      case "ArrowRight":
        next = (index + 1) % TABS.length;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = TABS.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
    setTab(TABS[next].id);
  };
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const surface = useAgentSurface();
  const selected = surface.tasks.find((task) => task.id === selectedId);

  return (
    <main
      className="qb-upstream settings-page settings-page--wide"
      aria-label="Agent cards"
    >
      <section aria-label="Agent cards toolbar" className="settings-section">
        <div className="settings-section__header">
          <div className="settings-section__copy">
            <h2 className="settings-section__heading">Agent work &amp; artifacts</h2>
            <p className="settings-section__desc">
              Typed cards for the agent's tasks, ideas, goals and receipts —
              rendered from the live Qubit backends below.
            </p>
          </div>
        </div>
        <div
          className="settings-section__actions min-w-0 flex-wrap"
          role="tablist"
          aria-label="Agent card panels"
          onKeyDown={handleTabKey}
        >
          {TABS.map((item) => (
            <button
              key={item.id}
              id={`agent-cards-tab-${item.id}`}
              type="button"
              role="tab"
              tabIndex={tab === item.id ? 0 : -1}
              aria-selected={tab === item.id}
              aria-controls="agent-cards-panel"
              aria-label={`Show ${item.label} panel`}
              onClick={() => setTab(item.id)}
              className={cn("btn btn--ghost btn--sm", tab === item.id && "active")}
            >
              {item.label}
            </button>
          ))}
        </div>
      </section>

      <section
        id="agent-cards-panel"
        role="tabpanel"
        aria-labelledby={`agent-cards-tab-${tab}`}
        className="settings-section"
      >
        {tab === "activity" ? (
          <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
            <div className="min-w-0 flex-1">
              <AgentActivityScreen
                tasks={surface.tasks}
                loading={surface.loading}
                error={surface.error}
                onReload={surface.reload}
                onOpen={(task) => setSelectedId(task.id)}
                context={surface.context}
              />
            </div>
            <aside className="w-full shrink-0 lg:w-[360px]">
              <div className="rounded-[23px] border border-border bg-card p-5">
                {selected ? (
                  <TaskDetail key={selected.id} task={selected} onClose={() => setSelectedId(null)} />
                ) : (
                  <div className="flex flex-col gap-3">
                    <p className="text-[15px] font-semibold">Task detail</p>
                    <p className="text-[13px] text-muted-foreground">
                      Select a task from the ledger to inspect its state and any
                      stored rich card.
                    </p>
                    <ul className="flex flex-col gap-1">
                      {surface.tasks.slice(0, 6).map((task) => (
                        <li key={task.id}>
                          <Button
                            variant="secondary"
                            aria-label={`Inspect task: ${task.title || task.id}`}
                            onClick={() => setSelectedId(task.id)}
                            className="w-full truncate rounded-[10px] px-2 py-2 text-left text-[13px] hover:bg-[color:var(--background-base)]"
                          >
                            {task.title || task.id}
                          </Button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </aside>
          </div>
        ) : tab === "ideas" ? (
          <IdeasScreen />
        ) : tab === "goals" ? (
          <GoalsScreen />
        ) : tab === "notifications" ? (
          <NotificationsSheet />
        ) : (
          <AppsScreen context={surface.context} />
        )}
      </section>

      <section aria-label="Delegation" className="settings-section">
        <div className="settings-section__copy settings-section__header">
          <h2 className="settings-section__heading">Hand over an outcome</h2>
          <p className="settings-section__desc">
            Delegate a task the agent will plan and run on the server.
          </p>
        </div>
        <DelegateSheet />
      </section>
    </main>
  );
}
