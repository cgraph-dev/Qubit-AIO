/**
 * Open Viking Agent Hub (`/open-viking/agent-hub`).
 *
 * Qubit-owned console over the local context engine's bot sessions and
 * skills catalog via `@/lib/ocFamilyVikingApi` (`bot_sessions`,
 * `skills_list`). Read-only; each panel degrades independently — a bridge
 * row that still 404s renders honestly disabled with reason.
 *
 * Structure follows the shared settings contract
 * (`.settings-page` > `.settings-section` > `.settings-group` > `.settings-row`)
 * with the layout owning the page title (see ROUTE_TITLES) — no `h1` here.
 * The skills catalog is filterable so a large catalog stays navigable.
 */

import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Bot, Search, Wrench } from "lucide-react";
import { Button, Input, showSakugaToast } from "@/sakuga/ui";
import {
  SettingsEmpty,
  SettingsLoadingSkeleton,
  SettingsPageIntro,
  SettingsRow,
  SettingsSection,
} from "@/components/viking-settings";
import { useProfileScope } from "@/contexts/useProfileScope";
import { copyTextToClipboard } from "@/lib/clipboard";
import {
  isBridgeRowMissing,
  listVikingBotSessions,
  listVikingSkills,
  normalizeBotSessions,
  normalizeVikingSkills,
  refusalOrError,
  type VikingSkillRow,
} from "@/lib/ocFamilyVikingApi";

/** Skills rendered per page before the "Show more" control appears. */
const SKILL_PAGE = 24;

type PanelRead<T> =
  | { status: "loading" }
  | { status: "missing" }
  | { status: "error"; message: string }
  | { status: "done"; rows: T[] };

function useHubPanel<T>(
  read: (signal: AbortSignal) => Promise<unknown>,
  normalize: (payload: unknown) => T[],
  fallback: string,
) {
  const [result, setResult] = useState<PanelRead<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setResult({ status: "loading" });
    void read(controller.signal).then((payload) => {
      if (!controller.signal.aborted) {
        setResult({ status: "done", rows: normalize(payload) });
      }
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setResult(isBridgeRowMissing(error)
          ? { status: "missing" }
          : { status: "error", message: refusalOrError(error, fallback) });
      }
    });
    return () => controller.abort();
  }, [read, normalize, fallback, attempt]);

  return { result, retry: () => setAttempt((n) => n + 1) };
}

const NO_SKILLS: VikingSkillRow[] = [];

export default function OpenVikingAgentHubPage() {
  const navigate = useNavigate();
  const { currentProfile } = useProfileScope();
  const { result: sessionRead, retry: retrySessions } = useHubPanel(
    listVikingBotSessions, normalizeBotSessions, "Could not load bot sessions.",
  );
  const { result: skillRead, retry: retrySkills } = useHubPanel(
    listVikingSkills, normalizeVikingSkills, "Could not load skills.",
  );
  const skills = skillRead.status === "done" ? skillRead.rows : NO_SKILLS;
  const [skillFilter, setSkillFilter] = useState("");
  const [selectedSkill, setSelectedSkill] = useState<VikingSkillRow | null>(null);
  const [skillLimit, setSkillLimit] = useState(SKILL_PAGE);

  function openSession(id: string) {
    const params = new URLSearchParams({ resume: id });
    // The local Viking endpoint reads the serving dashboard's store.
    params.set("profile", currentProfile);
    void navigate(`/qubit-chat?${params}`);
  }

  const filteredSkills = useMemo(() => {
    const needle = skillFilter.trim().toLowerCase();
    if (!needle) return skills;
    return skills.filter(
      (s) =>
        (s.title ?? "").toLowerCase().includes(needle) ||
        s.id.toLowerCase().includes(needle) ||
        (s.description ?? "").toLowerCase().includes(needle),
    );
  }, [skills, skillFilter]);

  const visibleSkills = useMemo(
    () => filteredSkills.slice(0, skillLimit),
    [filteredSkills, skillLimit],
  );

  return (
    <div className="qb-upstream viking-settings settings-page settings-page--wide" data-testid="open-viking-agent-hub-page">
      <SettingsPageIntro currentPath="/open-viking/agent-hub" showSubnav>
        Bot sessions and the skills catalog from the local context engine.
      </SettingsPageIntro>

      <SettingsSection
        title="Bot sessions"
        description="Conversation sessions recorded by the local engine."
        count={sessionRead.status === "done" ? sessionRead.rows.length : undefined}
        actions={
          <Button className="uppercase" onClick={() => void navigate("/open-viking")}>
            Open Playground
          </Button>
        }
        ariaLabel="Bot sessions"
      >
        {sessionRead.status === "loading" ? (
          <SettingsLoadingSkeleton rows={2} />
        ) : sessionRead.status === "error" ? (
          <SettingsRow
            title="Could not load bot sessions"
            description={<span role="alert">{sessionRead.message}</span>}
            control={<Button aria-label="Retry bot sessions" onClick={retrySessions}>Retry</Button>}
          />
        ) : sessionRead.status === "missing" ? (
          <SettingsRow
            title="Bot sessions unavailable"
            description="Bot-sessions bridge row missing — the local engine isn't serving this list yet."
            testId="viking-sessions-unavailable"
          />
        ) : sessionRead.rows.length === 0 ? (
          <SettingsEmpty>No bot sessions recorded yet.</SettingsEmpty>
        ) : (
          <div data-testid="viking-bot-sessions">
            {sessionRead.rows.map((s) => (
              <SettingsRow
                key={s.id}
                as="button"
                title={s.title || s.id}
                description={
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="settings-row__value settings-row__value--mono">{s.id}</span>
                    {s.state && <span>state: {s.state}</span>}
                  </span>
                }
                onClick={() => openSession(s.id)}
                ariaLabel={`Open session ${s.title || s.id} in Chat`}
              />
            ))}
          </div>
        )}
      </SettingsSection>

      <SettingsSection
        title="Skills"
        description="Installed skill packages available to the bot."
        count={skillRead.status === "done" ? filteredSkills.length : undefined}
        actions={
          skillRead.status !== "done" ? undefined : (
            <div className="flex items-center gap-2">
              <Search className="h-4 w-4 text-muted" aria-hidden />
              <Input
                label="Filter skills"
                className="qsk-field"
                placeholder="Filter skills…"
                value={skillFilter}
                onChange={setSkillFilter}
              />
            </div>
          )
        }
        ariaLabel="Skills"
      >
        {skillRead.status === "loading" ? (
          <SettingsLoadingSkeleton rows={2} />
        ) : skillRead.status === "error" ? (
          <SettingsRow
            title="Could not load skills"
            description={<span role="alert">{skillRead.message}</span>}
            control={<Button aria-label="Retry skills" onClick={retrySkills}>Retry</Button>}
          />
        ) : skillRead.status === "missing" ? (
          <SettingsRow
            title="Skills unavailable"
            description="Skills bridge row missing — the local catalog isn't reachable from this dashboard yet."
            testId="viking-skills-unavailable"
          />
        ) : skills.length === 0 ? (
          <SettingsEmpty>No skills in the catalog.</SettingsEmpty>
        ) : filteredSkills.length === 0 ? (
          <SettingsEmpty>No skills match “{skillFilter.trim()}”.</SettingsEmpty>
        ) : (
          <details open>
            <summary className="settings-row__desc cursor-pointer px-3 py-2">
              {filteredSkills.length} skill{filteredSkills.length === 1 ? "" : "s"} — {skillFilter.trim() ? "filtered" : "expand"} to browse
            </summary>
            <div data-testid="viking-skills">
              {visibleSkills.map((s) => (
                <SettingsRow
                  key={s.id}
                  as="button"
                  title={
                    <span className="flex items-center gap-2">
                      <Wrench className="h-4 w-4" aria-hidden /> {s.title || s.id}
                    </span>
                  }
                  description={
                    <span className="flex flex-col gap-1">
                      {s.description && <span>{s.description}</span>}
                      <span className="settings-row__value settings-row__value--mono">{s.id}</span>
                    </span>
                  }
                  onClick={() => setSelectedSkill((prev) => (prev?.id === s.id ? null : s))}
                  ariaLabel={`Select skill ${s.title || s.id}`}
                />
              ))}
            </div>
            {filteredSkills.length > visibleSkills.length && (
              <SettingsRow
                className="settings-row--actions"
                control={
                  <Button className="uppercase" onClick={() => setSkillLimit((n) => n + SKILL_PAGE)}>
                    Show more ({filteredSkills.length - visibleSkills.length} remaining)
                  </Button>
                }
              />
            )}
          </details>
        )}
      </SettingsSection>

      {selectedSkill && (
        <SettingsSection
          title="Selected skill"
          description={selectedSkill.title || selectedSkill.id}
          ariaLabel="Selected skill"
        >
          <SettingsRow
            title={
              <span className="flex items-center gap-2">
                <Wrench className="h-4 w-4" aria-hidden /> {selectedSkill.title || selectedSkill.id}
              </span>
            }
            description={selectedSkill.description || "No description provided."}
            control={
              <Button className="uppercase" onClick={async () => {
                const copied = await copyTextToClipboard(selectedSkill.id);
                showSakugaToast(copied ? "Skill ID copied." : "Could not copy the skill ID.");
              }}>
                Copy id
              </Button>
            }
          />
          <SettingsRow
            title="Skill id"
            control={
              <span className="settings-row__value settings-row__value--mono">{selectedSkill.id}</span>
            }
          />
        </SettingsSection>
      )}

      <SettingsSection
        title="Agent surface"
        description="Where these entities are used across the console."
        ariaLabel="Agent surface"
      >
        <SettingsRow
          as="button"
          title={
            <span className="flex items-center gap-2">
              <Bot className="h-4 w-4" aria-hidden /> Bot sessions
            </span>
          }
          description="Browse recorded sessions in the Playground context tree."
          onClick={() => void navigate("/open-viking")}
        />
        <SettingsRow
          as="button"
          title={
            <span className="flex items-center gap-2">
              <Search className="h-4 w-4" aria-hidden /> Retrieval
            </span>
          }
          description="Search across memories, sessions, and skills."
          onClick={() => void navigate("/open-viking/retrieval")}
        />
        <SettingsRow
          as="button"
          title={
            <span className="flex items-center gap-2">
              <Wrench className="h-4 w-4" aria-hidden /> Add a memory
            </span>
          }
          description="Stage a note into the context store (confirm-gated)."
          onClick={() => void navigate("/open-viking/uploads?tab=memory")}
        />
      </SettingsSection>
    </div>
  );
}
