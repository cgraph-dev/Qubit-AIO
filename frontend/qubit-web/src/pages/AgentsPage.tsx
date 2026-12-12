/**
 * A41 — Agents home. Read-only roster of the canonical Qubit worker lane and
 * runtime adapters from `GET /api/qubit/agents` (the same modules the CLI and
 * voice use). No second registry and no fabricated agents.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { Button, HoverTooltip, SakugaLoading, emitFx } from "@/sakuga/ui";

import { api } from "@/lib/api";
import { useProfileScope } from "@/contexts/useProfileScope";
import { cn } from "@/lib/utils";

interface AgentRow {
  id: string;
  kind?: string;
  route?: string;
  state?: string;
  enabled?: boolean;
  model?: string | null;
  provider?: string | null;
}

export default function AgentsPage() {
  const { profile } = useProfileScope();
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<{ profile: string; agents: AgentRow[]; authority?: string }>();
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    let active = true;
    const timer = window.setTimeout(() => request.abort(), 10000);
    setState("loading");
    setError(null);
    api
      .getAgents(profile, request.signal)
      .then((res) => {
        if (!active) return;
        if (!Array.isArray(res.agents)) throw new Error("The agent roster response was incomplete.");
        setSnapshot({ profile, agents: res.agents, authority: res.authority });
        setState("ready");
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(request.signal.aborted
          ? "Loading agents timed out. Try refreshing."
          : err instanceof Error ? err.message : String(err));
        setState("error");
        emitFx("error");
      })
      .finally(() => window.clearTimeout(timer));
    return () => {
      active = false;
      window.clearTimeout(timer);
      request.abort();
    };
  }, [profile, revision]);

  const visible = snapshot?.profile === profile ? snapshot : undefined;
  const scopeQuery = profile ? `?profile=${encodeURIComponent(profile)}` : "";

  return (
    <div className={cn("flex min-h-0 w-full min-w-0 flex-1 flex-col gap-3 pt-1 sm:pt-2")}>
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-medium tracking-[0.08em]">
            Agents
          </h2>
          <p className="text-xs text-text-tertiary">
            Agent roster for the selected profile.
          </p>
        </div>
        <HoverTooltip content="Reload the agent roster">
          <Button
            variant="secondary"
            onClick={() => setRevision((value) => value + 1)}
            disabled={state === "loading"}
            aria-label="Refresh agents"
          >
            {state === "loading" ? <Spinner /> : "refresh"}
          </Button>
        </HoverTooltip>
      </div>

      {state === "loading" ? (
        <div role="status" aria-busy="true" className="flex flex-col items-start gap-1">
          <SakugaLoading label="Loading agents…" />
        </div>
      ) : null}
      {state === "error" ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      {visible && visible.agents.length === 0 ? (
        <p className="text-sm text-text-tertiary">No agents reported.</p>
      ) : visible ? (
        <ul className="flex flex-col gap-1" aria-label="Agent roster">
          {visible.agents.map((a) => (
            <li
              key={a.id}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 border border-border bg-background-base/60 px-3 py-2 text-xs"
            >
              <span className="font-mono text-text-secondary">{a.id}</span>
              {a.kind ? (
                <span className="text-text-tertiary">{a.kind}</span>
              ) : null}
              {a.route ? (
                <span className="text-text-tertiary">route: {a.route}</span>
              ) : null}
              {a.model ? (
                <span className="text-text-tertiary">model: {a.model}</span>
              ) : null}
              {a.provider ? (
                <span className="text-text-tertiary">provider: {a.provider}</span>
              ) : null}
              <span
                className="ml-auto font-mono"
                data-enabled={a.enabled}
              >
                {a.state ?? "Unknown"}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {visible?.authority ? (
        <p className="text-[0.6875rem] text-text-tertiary">{visible.authority}</p>
      ) : null}

      <nav aria-label="Agent settings" className="flex flex-wrap gap-x-4 gap-y-2 text-xs">
        <Link className="text-primary underline-offset-4 hover:underline" to={`/models${scopeQuery}`}>
          Model settings
        </Link>
        <Link className="text-primary underline-offset-4 hover:underline" to={`/profiles${scopeQuery}`}>
          Manage profiles
        </Link>
      </nav>
    </div>
  );
}
