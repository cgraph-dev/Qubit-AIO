import { useContext, useEffect, useLayoutEffect, useRef, useState, useMemo } from "react";
import {
  Download,
  RotateCcw,
  Search,
  Upload,
  X,
  Settings2,
  Settings,
  Bot,
  Monitor,
  Palette,
  Users,
  Brain,
  Package,
  Lock,
  Globe,
  Mic,
  Volume2,
  Ear,
  ClipboardList,
  MessageCircle,
  Wrench,
  FileQuestion,
  Filter,
  Cloud,
  Sparkles,
  LayoutDashboard,
  BookOpen,
  Route,
  History,
  Shield,
  FileOutput,
  FolderTree,
  RefreshCw,
} from "lucide-react";
import { api, ConfirmRequiredError, type ConfigDraft, type ConfigIssue } from "@/lib/api";
import { ProfileContext } from "@/contexts/profile-context";
import { getNestedValue, setNestedValue } from "@/lib/nested";
import { useToast } from "@nous-research/ui/hooks/use-toast";
import { Toast } from "@nous-research/ui/ui/components/toast";
import { AutoField } from "@/components/AutoField";
import { Card, CardContent, CardHeader, CardTitle } from "@nous-research/ui/ui/components/card";
import { ListItem, Button, Checkbox, FileField, HoverTooltip, Input, Select, SakugaLoading, emitFx } from "@/sakuga/ui";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { useI18n } from "@/i18n";
import { usePageHeader } from "@/contexts/usePageHeader";
import { PluginSlot } from "@/plugins";

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

const CATEGORY_ICONS: Record<
  string,
  React.ComponentType<{ className?: string }>
> = {
  general: Settings,
  agent: Bot,
  terminal: Monitor,
  display: Palette,
  delegation: Users,
  memory: Brain,
  compression: Package,
  security: Lock,
  browser: Globe,
  voice: Mic,
  tts: Volume2,
  stt: Ear,
  logging: ClipboardList,
  discord: MessageCircle,
  auxiliary: Wrench,
  bedrock: Cloud,
  curator: Sparkles,
  kanban: LayoutDashboard,
  model_catalog: BookOpen,
  openrouter: Route,
  sessions: History,
  tool_loop_guardrails: Shield,
  tool_output: FileOutput,
  updates: RefreshCw,
  hosted_rooms: Users,
  worktrees: FolderTree,
};

function CategoryIcon({
  category,
  className,
}: {
  category: string;
  className?: string;
}) {
  const Icon = CATEGORY_ICONS[category] ?? FileQuestion;
  return <Icon className={className ?? "h-4 w-4"} />;
}

/* ------------------------------------------------------------------ */
/*  Component                                                          */
/* ------------------------------------------------------------------ */

/** Human-readable error for a failed confirm-gated settings write. */
function describeConfirmError(e: unknown): string {
  if (e instanceof ConfirmRequiredError) {
    return e.hasConfirmationId ? "confirmation declined" : e.detail;
  }
  return `${e}`;
}

/** Extract the backend typed refusal code from a fetchJSON error
 *  (`"<status>: {json envelope}"`). Returns null when there is no code. */
function typedErrorCode(e: unknown): string | null {
  const message = e instanceof Error ? e.message : String(e);
  const match = message.match(/^\d+:\s*(\{[\s\S]*\})$/);
  if (!match) return null;
  try {
    const envelope = JSON.parse(match[1]) as { code?: unknown };
    return typeof envelope.code === "string" ? envelope.code : null;
  } catch {
    return null;
  }
}

type BrowserDetected = Awaited<ReturnType<typeof api.getBrowserDetected>>;

function isSettingsRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function configChanges(
  next: Record<string, unknown>,
  base: Record<string, unknown>,
  onto: Record<string, unknown> = {},
): Record<string, unknown> {
  let changes = onto;
  for (const [key, value] of Object.entries(next)) {
    const previous = base[key];
    if (isSettingsRecord(value) && isSettingsRecord(previous)) {
      const target = isSettingsRecord(onto[key]) ? onto[key] : {};
      const nested = configChanges(value, previous, target);
      if (nested !== target) changes = { ...changes, [key]: nested };
    } else if (JSON.stringify(previous) !== JSON.stringify(value)) {
      changes = { ...changes, [key]: value };
    }
  }
  return changes;
}

function configChangesOutsideImport(
  changes: Record<string, unknown>,
  imported: Record<string, unknown>,
): Record<string, unknown> {
  const remaining = { ...changes };
  for (const [key, value] of Object.entries(imported)) {
    if (!Object.hasOwn(remaining, key)) continue;
    const change = remaining[key];
    if (isSettingsRecord(change) && isSettingsRecord(value)) {
      const nested = configChangesOutsideImport(change, value);
      if (Object.keys(nested).length) {
        remaining[key] = nested;
        continue;
      }
    }
    delete remaining[key];
  }
  return remaining;
}

function changedFieldVersions(changes: Record<string, unknown>, draft: ConfigDraft) {
  const versions: Record<string, string> = Object.create(null);
  function collect(record: Record<string, unknown>, prefix: string) {
    for (const [name, value] of Object.entries(record)) {
      const path = prefix + name;
      if (isSettingsRecord(value)) collect(value, `${path}.`);
      else versions[path] = draft.field_versions[path] ?? draft.missing_version;
    }
  }
  collect(changes, "");
  return versions;
}

export default function ConfigPage() {
  const { profile } = useContext(ProfileContext);
  return <ProfileSettings key={profile} profile={profile || "current"} />;
}

function ProfileSettings({ profile }: { profile: string }) {
  const [config, setConfig] = useState<Record<string, unknown> | null>(null);
  const [schema, setSchema] = useState<Record<
    string,
    Record<string, unknown>
  > | null>(null);
  const [categoryOrder, setCategoryOrder] = useState<string[]>([]);
  const [defaults, setDefaults] = useState<Record<string, unknown> | null>(
    null,
  );
  const [saving, setSaving] = useState(false);
  const savedConfig = useRef<Record<string, unknown>>({});
  const savedDraft = useRef<ConfigDraft | null>(null);
  const mounted = useRef(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [configPath, setConfigPath] = useState<string | null>(null);
  const [configIssues, setConfigIssues] = useState<ConfigIssue[]>([]);
  const [activeCategory, setActiveCategory] = useState<string>("");
  const [browserDetected, setBrowserDetected] = useState<BrowserDetected | null>(null);
  const [browserChoice, setBrowserChoice] = useState("");
  const [browserProfileChoice, setBrowserProfileChoice] = useState("");
  const [browserBusy, setBrowserBusy] = useState(false);
  const [browserMessage, setBrowserMessage] = useState("");
  const [useMyBrowser, setUseMyBrowser] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  // Confirm gates for staged writes: the deferral for api.saveConfig's
  // confirm callback, plus the copy shown in the dialog.
  const [confirmation, setConfirmation] = useState<{ action: "save" | "restart"; detail: string } | null>(null);
  // Set on every real save: the dashboard record is live immediately, but
  // running processes read config at boot — the banner below says so and
  // offers the gateway restart. Cleared on reload.
  const [restartNeeded, setRestartNeeded] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verifyNote, setVerifyNote] = useState("");
  const saveDecisionRef = useRef<((ok: boolean) => void) | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      saveDecisionRef.current?.(false);
      saveDecisionRef.current = null;
    };
  }, []);
  const { toast, showToast } = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { t } = useI18n();
  const { setEnd } = usePageHeader();

  useLayoutEffect(() => {
    if (!config || !schema) {
      setEnd(null);
      return;
    }
    setEnd(
      <div className="w-full min-w-0 sm:max-w-xs">
        <Input
          label={t.common.search}
          placeholder={t.common.search}
          value={searchQuery}
          onChange={(value) => setSearchQuery(value)}
        />
        {searchQuery && (
          <Button
            variant="secondary"
            className="mt-1 text-muted-foreground hover:text-foreground"
            onClick={() => setSearchQuery("")}
            aria-label={t.common.clear}
          >
            <X />
          </Button>
        )}
      </div>,
    );
    return () => setEnd(null);
  }, [config, schema, searchQuery, setEnd, t.common.clear, t.common.search]);

  function prettyCategoryName(cat: string): string {
    const key = cat as keyof typeof t.config.categories;
    if (t.config.categories[key]) return t.config.categories[key];
    return cat.charAt(0).toUpperCase() + cat.slice(1);
  }

  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoadError(null);
    setConfigIssues([]);
    api.getConfigIssues(profile)
      .then((res) => {
        if (live) setConfigIssues(Array.isArray(res?.issues) ? res.issues : []);
      })
      .catch(() => { if (live) setConfigIssues([]); });
    Promise.all([api.getConfigDraft(profile), api.getSchema(profile), api.getDefaults(profile)])
      .then(([draft, resp, nextDefaults]) => {
        if (!live) return;
        // The Plugins page owns memory-provider selection.
        const fields = { ...resp.fields } as Record<string, Record<string, unknown>>;
        delete fields["memory.provider"];
        savedDraft.current = draft;
        savedConfig.current = draft.config;
        setConfig(draft.config);
        setSchema(fields);
        setCategoryOrder(resp.category_order ?? []);
        setDefaults(nextDefaults);
      })
      .catch(() => { if (live) setLoadError("Failed to load configuration."); });
    api.getStatus().then((resp) => {
      if (live) setConfigPath(resp?.config_path ?? null);
    }).catch(() => {});
    return () => { live = false; };
  }, [loadAttempt, profile]);

  // Set active category when categories load
  useEffect(() => {
    if (categoryOrder.length > 0 && !activeCategory) {
      setActiveCategory(categoryOrder[0]);
    }
  }, [categoryOrder, activeCategory]);

  useEffect(() => {
    if (activeCategory !== "browser") return;
    let live = true;
    api.getBrowserDetected(profile).then((info) => {
      if (!live) return;
      setBrowserDetected(info);
      setUseMyBrowser(Boolean(info.current.cdp_url));
      const current = info.current.profile_dir;
      const browser =
        info.browsers.find((b) => b.profile_root === current) ||
        info.browsers.find((b) =>
          b.profiles.some((p) => p.path === current),
        ) ||
        info.browsers[0];
      setBrowserChoice(browser?.id ?? "");
      const profile =
        browser?.profiles.find((p) => p.path === current) ||
        browser?.profiles.find((p) => p.name === browser.active_profile) ||
        browser?.profiles[0];
      setBrowserProfileChoice(profile?.path ?? "");
    }).catch(() => { if (live) setBrowserMessage("Could not detect installed browsers."); });
    return () => { live = false; };
  }, [activeCategory, profile]);

  /* ---- Categories ---- */
  const categories = useMemo(() => {
    if (!schema) return [];
    const allCats = [
      ...new Set(
        Object.values(schema).map((s) => String(s.category ?? "general")),
      ),
    ];
    const ordered = categoryOrder.filter((c) => allCats.includes(c));
    const extra = allCats.filter((c) => !categoryOrder.includes(c)).sort();
    return [...ordered, ...extra];
  }, [schema, categoryOrder]);

  /* ---- Category field counts ---- */
  const categoryCounts = useMemo(() => {
    if (!schema) return {};
    const counts: Record<string, number> = {};
    for (const s of Object.values(schema)) {
      const cat = String(s.category ?? "general");
      counts[cat] = (counts[cat] || 0) + 1;
    }
    return counts;
  }, [schema]);

  /* ---- Search ---- */
  const isSearching = searchQuery.trim().length > 0;
  const lowerSearch = searchQuery.toLowerCase();

  const searchMatchedFields = useMemo(() => {
    if (!isSearching || !schema) return [];
    return Object.entries(schema).filter(([key, s]) => {
      const label = key.split(".").pop() ?? key;
      const humanLabel = label.replace(/_/g, " ");
      return (
        key.toLowerCase().includes(lowerSearch) ||
        humanLabel.toLowerCase().includes(lowerSearch) ||
        String(s.category ?? "")
          .toLowerCase()
          .includes(lowerSearch) ||
        String(s.description ?? "")
          .toLowerCase()
          .includes(lowerSearch)
      );
    });
  }, [isSearching, lowerSearch, schema]);

  /* ---- Active tab fields ---- */
  const activeFields = useMemo(() => {
    if (!schema || isSearching) return [];
    return Object.entries(schema).filter(
      ([, s]) => String(s.category ?? "general") === activeCategory,
    );
  }, [schema, activeCategory, isSearching]);

  /* ---- Handlers ---- */
  // Qubit confirm-gates settings writes: the first PUT stages a typed
  // CONFIRM_REQUIRED envelope. api.saveConfig owns the round-trip; the
  // in-app ConfirmDialog (not window.confirm) collects the human decision
  // through this deferred promise.
  const confirmAction = (action: "save" | "restart", detail: string) =>
    new Promise<boolean>((resolve) => {
      if (!mounted.current || saveDecisionRef.current) {
        resolve(false);
        return;
      }
      saveDecisionRef.current = resolve;
      setConfirmation({ action, detail });
    });

  const commitConfig = async (next: Record<string, unknown>) => {
    const baseline = savedDraft.current;
    if (!baseline) throw new Error("Load settings before saving.");
    let declined = false;
    try {
      const result = await api.saveConfig(next, profile, false, async (detail) => {
        declined = !(await confirmAction("save", detail));
        return !declined;
      }, changedFieldVersions(next, baseline));
      if (result?.applied_to_home === false) {
        throw new Error("Settings were saved for this dashboard. The runtime configuration write failed.");
      }
      return true;
    } catch (error) {
      if (declined && error instanceof ConfirmRequiredError) return false;
      throw error;
    }
  };

  const decideConfirmation = (ok: boolean) => {
    setConfirmation(null);
    saveDecisionRef.current?.(ok);
    saveDecisionRef.current = null;
  };

  const restartGateway = async () => {
    setRestarting(true);
    try {
      await api.restartGateway((detail) => confirmAction("restart", detail), profile);
      showToast("Gateway restarting…", "success");
      setRestartNeeded(false);
    } catch (error) {
      if (!(error instanceof ConfirmRequiredError)) {
        showToast(`Failed to restart: ${describeConfirmError(error)}`, "error");
      }
    } finally {
      setRestarting(false);
    }
  };

  const handleSave = async () => {
    if (!config) return;
    const changes = configChanges(config, savedConfig.current);
    if (Object.keys(changes).length === 0) {
      showToast("Settings already up to date.", "success");
      return;
    }
    setSaving(true);
    try {
      if (!(await commitConfig(changes))) return;
      setRestartNeeded(true);
      try {
        const draft = await api.getConfigDraft(profile);
        const persisted = draft.config;
        savedDraft.current = draft;
        savedConfig.current = persisted;
        setConfig((current) => current ? configChanges(current, config, persisted) : persisted);
        showToast(t.config.configSaved, "success");
      } catch {
        showToast("Settings saved. Could not refresh the saved values.", "error");
      }
      void emitFx("success");
    } catch (e) {
      const code = typedErrorCode(e);
      if (code === "CONFIG_EDIT_CONFLICT") {
        showToast("A setting changed while you were editing. Keep a copy of your edits, then reload Settings to review the current values.", "error");
        return;
      }
      if (code === "CONFIG_NO_FIELDS") {
        try {
          const draft = await api.getConfigDraft(profile);
          const persisted = draft.config;
          savedDraft.current = draft;
          savedConfig.current = persisted;
          setConfig((current) => current ? configChanges(current, config, persisted) : persisted);
        } catch {
          /* keep the local edits */
        }
        showToast("Settings already up to date.", "success");
        return;
      }
      showToast(`${t.config.failedToSave}: ${describeConfirmError(e)}`, "error");
      void emitFx("error");
    } finally {
      setSaving(false);
    }
  };

  const handleReset = () => {
    if (!defaults || !config) return;
    // Scope the reset to what the user is currently looking at:
    //   - search mode → the matched fields
    //   - form mode   → the active category's fields
    // Resetting the whole config here was a footgun (issue reported by @ykmfb001):
    // the button sits next to the category tabs and users reasonably assumed
    // "reset this tab", not "wipe my entire config.yaml".
    const scopedFields = isSearching ? searchMatchedFields : activeFields;
    if (scopedFields.length === 0) return;
    setConfirmReset(true);
  };

  const executeReset = () => {
    if (!defaults || !config) return;
    setConfirmReset(false);
    const scopedFields = isSearching ? searchMatchedFields : activeFields;
    if (scopedFields.length === 0) return;
    const scopeLabel = isSearching
      ? t.config.searchResults
      : prettyCategoryName(activeCategory);
    let next: Record<string, unknown> = config;
    for (const [key] of scopedFields) {
      next = setNestedValue(next, key, getNestedValue(defaults, key));
    }
    setConfig(next);
    showToast(
      t.config.resetScopeToast.replace("{scope}", scopeLabel),
      "success",
    );
  };

  const handleExport = () => {
    if (!config) return;
    const blob = new Blob([JSON.stringify(config, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "qubit-config.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  // Import is not just a client-side preview: the parsed tree is staged to
  // the canonical config through the same confirm-gated write as Save, so an
  // "imported" toast always means the backend holds the values.
  const handleImport = (files: File[]) => {
    const file = files[0];
    if (!file || !config) return;
    const previousEdits = configChanges(config, savedConfig.current);
    const reader = new FileReader();
    reader.onload = async () => {
      if (!mounted.current) return;
      let imported: Record<string, unknown>;
      try {
        imported = JSON.parse(reader.result as string) as Record<
          string,
          unknown
        >;
      } catch {
        showToast(t.config.invalidJson, "error");
        return;
      }
      if (!imported || typeof imported !== "object" || Array.isArray(imported)) {
        showToast(t.config.invalidJson, "error");
        return;
      }
      setSaving(true);
      try {
        if (!(await commitConfig(imported))) return;
        setRestartNeeded(true);
        // Converge on the server record, not the file bytes: the backend
        // drops unchanged leaves, refuses secret-shaped values, and rejects
        // unknown keys, so an optimistic setConfig(imported) can disagree
        // with the next refresh.
        try {
          const draft = await api.getConfigDraft(profile);
          const persisted = draft.config;
          const unrelatedEdits = configChangesOutsideImport(previousEdits, imported);
          const rebased = configChanges(unrelatedEdits, persisted, persisted);
          savedDraft.current = draft;
          savedConfig.current = persisted;
          setConfig((current) => current ? configChanges(current, config, rebased) : rebased);
          showToast(t.config.configImported, "success");
        } catch {
          showToast("Settings imported. Could not refresh the saved values.", "error");
        }
      } catch (err) {
        showToast(
          `${t.config.failedToSave}: ${describeConfirmError(err)}`,
          "error",
        );
      } finally {
        setSaving(false);
        if (fileInputRef.current) fileInputRef.current.value = "";
      }
    };
    reader.readAsText(file);
  };

  /* ---- Loading ---- */
  if (loadError) return <div role="alert" className="p-6">
    <p>{loadError}</p><Button onClick={() => setLoadAttempt((n) => n + 1)}>Retry</Button>
  </div>;
  if (!config || !schema) {
    return (
      <div className="flex items-center justify-center py-24" aria-busy="true">
        <SakugaLoading label="Loading configuration…" />
      </div>
    );
  }

  /* ---- Render field list (shared between search & normal) ---- */
  const renderFields = (
    fields: [string, Record<string, unknown>][],
    showCategory = false,
  ) => {
    let lastSection = "";
    let lastCat = "";
    return fields.map(([key, s]) => {
      const parts = key.split(".");
      const section = parts.length > 1 ? parts[0] : "";
      const cat = String(s.category ?? "general");
      const showCatBadge = showCategory && cat !== lastCat;
      const showSection =
        !showCategory &&
        section &&
        section !== lastSection &&
        section !== activeCategory;
      lastSection = section;
      lastCat = cat;

      return (
        <div key={key}>
          {showCatBadge && (
            <div className="flex items-center gap-2 pt-4 pb-2 first:pt-0">
              <CategoryIcon
                category={cat}
                className="h-4 w-4 text-muted-foreground"
              />
              <span className="font-mondwest text-display text-xs font-semibold tracking-wider text-muted-foreground">
                {prettyCategoryName(cat)}
              </span>
              <div className="flex-1 border-t border-border" />
            </div>
          )}
          {showSection && (
            <div className="flex items-center gap-2 pt-4 pb-2 first:pt-0">
              <span className="font-mondwest text-display text-xs font-semibold tracking-wider text-muted-foreground">
                {section.replace(/_/g, " ")}
              </span>
              <div className="flex-1 border-t border-border" />
            </div>
          )}
          <div className="py-1">
            <AutoField
              schemaKey={key}
              schema={s}
              value={getNestedValue(config, key)}
              onChange={(v) => setConfig(setNestedValue(config, key, v))}
            />
          </div>
        </div>
      );
    });
  };

  return (
    <div className="qm-config-page flex flex-col gap-4">
      <PluginSlot name="config:top" />
      <Toast toast={toast} />

      {configIssues.length > 0 && (
        <Card className="border-warning/50">
          <CardContent className="flex flex-col gap-2 p-4 text-sm" role="status" data-testid="config-issues">
            <div className="font-medium">Configuration issues</div>
            {configIssues.map((issue, index) => (
              <div key={index} className="text-xs">
                <span className={issue.severity === "error" ? "font-semibold text-destructive" : "font-semibold text-warning"}>
                  {issue.severity}
                </span>
                {": "}
                <span>{issue.message}</span>
                {issue.hint && (
                  <span className="mt-0.5 block text-muted-foreground">{issue.hint}</span>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {(() => {
        // Two model slots by design (terminal /chat pin vs main agent slot):
        // a /chat switch never rewrites the main leaf, so show both live
        // instead of letting the main value look stale.
        const terminalModel = String(
          getNestedValue(config ?? {}, "terminal.model") ?? "",
        );
        const mainModel = String(getNestedValue(config ?? {}, "model") ?? "");
        if (!terminalModel) return null;
        return (
          <Card>
            <CardContent className="flex flex-col gap-1 p-4 text-sm">
              <div>
                Main model (this page):{" "}
                <span className="font-medium">{mainModel || "-"}</span>
              </div>
              <div>
                Terminal (/chat, live):{" "}
                <span className="font-medium">{terminalModel}</span>
                {terminalModel !== mainModel && (
                  <span className="text-muted-foreground">
                    {" "}
                    - separate slots by design; switch /chat from /chat or
                    the Models page
                  </span>
                )}
              </div>
            </CardContent>
          </Card>
        );
      })()}

      {restartNeeded && (
        <Card className="border-warning/50">
          <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="text-sm">
              Settings saved — the dashboard record is live now. Running
              processes read config at boot: restart the gateway, and restart
              the dashboard service{" "}
              <code className="bg-muted/50 px-1">
                systemctl --user restart qubit-voicebridge
              </code>{" "}
              to apply everywhere.
              {verifyNote && (
                <div className="mt-1 text-xs text-muted-foreground">
                  {verifyNote}
                </div>
              )}
            </div>
            <Button
              className="uppercase"
              disabled={restarting || saving}
              onClick={() => void restartGateway()}
            >
              {restarting ? "Restarting…" : "Restart gateway"}
            </Button>
            <Button
              className="uppercase"
              disabled={verifying}
              onClick={() => {
                setVerifying(true);
                setVerifyNote("");
                api
                  .getConfigEffective()
                  .then((res) => {
                    const stale = Object.entries(res.services || {})
                      .filter(([, s]) => s.state === "stale")
                      .map(([name]) => name);
                    if (res.verdict === "active") {
                      showToast("Verified live everywhere.", "success");
                      setVerifyNote("Verified live everywhere.");
                      setRestartNeeded(false);
                    } else {
                      const msg =
                        stale.length > 0
                          ? `Still stale: ${stale.join(", ")}. Restart, then verify again.`
                          : `Verify inconclusive (${res.verdict}).`;
                      showToast(msg, "error");
                      setVerifyNote(msg);
                    }
                  })
                  .catch((e) => {
                    showToast(`Verify failed: ${e}`, "error");
                    setVerifyNote(`Verify failed: ${e}`);
                  })
                  .finally(() => setVerifying(false));
              }}
            >
              {verifying ? "Verifying…" : "Verify"}
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="qm-config-actions flex min-w-0 flex-col gap-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
        <div className="flex min-w-0 items-center gap-2 sm:flex-1">
          <Settings2 className="h-4 w-4 shrink-0 text-muted-foreground" />
          <code className="min-w-0 flex-1 break-words text-xs text-muted-foreground bg-muted/50 px-2 py-0.5">
            {configPath ?? t.config.configPath}
          </code>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 sm:shrink-0">
          <HoverTooltip content={t.config.exportConfig}>
            <Button
              variant="secondary"
              onClick={handleExport}
              title={t.config.exportConfig}
              aria-label={t.config.exportConfig}
            >
              <Download />
            </Button>
          </HoverTooltip>
          <HoverTooltip content={t.config.importConfig}>
            <FileField
              ref={fileInputRef}
              label=""
              buttonLabel={t.config.importConfig}
              accept=".json"
              showList={false}
              inputProps={{ "data-testid": "config-import-input", disabled: saving || restarting } as Record<string, unknown>}
              onFiles={handleImport}
            >
              <Upload />
            </FileField>
          </HoverTooltip>
          {(() => {
            const resetScopeLabel = isSearching
              ? t.config.searchResults
              : prettyCategoryName(activeCategory);
            const resetTitle = t.config.resetScopeTooltip.replace(
              "{scope}",
              resetScopeLabel,
            );
            return (
              <HoverTooltip content={resetTitle}>
                <Button
                  variant="secondary"
                  disabled={saving || restarting}
                  onClick={handleReset}
                  title={resetTitle}
                  aria-label={resetTitle}
                >
                  <RotateCcw />
                </Button>
              </HoverTooltip>
            );
          })()}

          <div className="w-px h-5 bg-border mx-1" />

          <Button
            className="uppercase"
            onClick={handleSave}
            disabled={saving || restarting}
          >
            {saving ? t.common.saving : t.common.save}
          </Button>
        </div>
      </div>

      <div className="flex flex-col sm:flex-row gap-4">
          <aside aria-label={t.config.filters} className="qm-config-categories sm:w-56 sm:shrink-0">
            <div className="sm:sticky sm:top-4">
              <div className="flex flex-col border border-border bg-muted/20">
                <div className="hidden sm:flex items-center gap-2 px-3 py-2 border-b border-border">
                  <Filter className="h-3 w-3 text-text-tertiary" />
                  <span className="font-mondwest text-display text-xs tracking-[0.12em] text-text-secondary">
                    {t.config.filters}
                  </span>
                </div>

                <div className="hidden sm:block px-3 pt-2 pb-1 font-mondwest text-display text-xs tracking-[0.12em] text-text-tertiary">
                  {t.config.sections}
                </div>

                <div className="flex sm:flex-col gap-1 sm:gap-px p-2 sm:pt-1 overflow-x-auto sm:overflow-x-visible scrollbar-none sm:max-h-[calc(100vh-260px)] sm:overflow-y-auto">
                  {categories.map((cat) => {
                    const isActive = !isSearching && activeCategory === cat;

                    return (
                      <ListItem
                        key={cat}
                        active={isActive}
                        onClick={() => {
                          setSearchQuery("");
                          setActiveCategory(cat);
                        }}
                        className="qm-config-category rounded-none whitespace-nowrap px-2 py-1 text-xs"
                      >
                        <CategoryIcon
                          category={cat}
                          className="h-3.5 w-3.5 shrink-0"
                        />
                        <span className="flex-1 truncate">
                          {prettyCategoryName(cat)}
                        </span>
                        <span
                          className={`text-xs tabular-nums ${
                            isActive
                              ? "text-text-secondary"
                              : "text-text-tertiary"
                          }`}
                        >
                          {categoryCounts[cat] || 0}
                        </span>
                      </ListItem>
                    );
                  })}
                </div>
              </div>
            </div>
          </aside>

          <div className="flex-1 min-w-0">
            {isSearching ? (
              <Card>
                <CardHeader className="py-3 px-4">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <Search className="h-4 w-4" />
                      {t.config.searchResults}
                    </CardTitle>
                    <Badge tone="secondary" className="text-xs">
                      {searchMatchedFields.length}{" "}
                      {t.config.fields.replace(
                        "{s}",
                        searchMatchedFields.length !== 1 ? "s" : "",
                      )}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="grid gap-2 px-4 pb-4">
                  {searchMatchedFields.length === 0 ? (
                    <p className="text-sm text-muted-foreground text-center py-8">
                      {t.config.noFieldsMatch.replace("{query}", searchQuery)}
                    </p>
                  ) : (
                    renderFields(searchMatchedFields, true)
                  )}
                </CardContent>
              </Card>
            ) : (
              /* Active category */
              <Card>
                <CardHeader className="py-3 px-4">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <CategoryIcon
                        category={activeCategory}
                        className="h-4 w-4"
                      />
                      {prettyCategoryName(activeCategory)}
                    </CardTitle>
                    <Badge tone="secondary" className="text-xs">
                      {activeFields.length}{" "}
                      {t.config.fields.replace(
                        "{s}",
                        activeFields.length !== 1 ? "s" : "",
                      )}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="grid gap-2 px-4 pb-4">
                  {activeCategory === "browser" && (
                    <div className="mb-3 border border-border bg-muted/10 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-sm font-medium">Use my installed browser</div>
                        <Checkbox
                          checked={useMyBrowser}
                          onChange={(on) => {
                            setUseMyBrowser(on);
                            if (!config) return;
                            if (on) {
                              const path = browserProfileChoice;
                              let next = setNestedValue(config, "browser.cdp_url", path ? "http://127.0.0.1:9222" : "");
                              next = setNestedValue(next, "browser.profile_dir", path);
                              next = setNestedValue(next, "browser.use_real_profile", false);
                              setConfig(next);
                            } else {
                              let next = setNestedValue(config, "browser.cdp_url", "");
                              next = setNestedValue(next, "browser.profile_dir", "");
                              next = setNestedValue(next, "browser.use_real_profile", false);
                              setConfig(next);
                            }
                          }}
                        >
                          Use my installed browser (optional)
                        </Checkbox>
                      </div>
                      <p className="mt-1 text-xs text-muted-foreground">
                        Qubit attaches to one Chromium window over CDP; the profile stays yours and is never copied.
                      </p>
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        <Select
                          label="Installed browser"
                          options={[
                            ...(browserDetected?.browsers ?? []).map((b) => ({ value: b.id, label: b.name })),
                            ...(!browserDetected?.browsers.length
                              ? [{ value: "", label: "No Chromium detected" }]
                              : []),
                          ]}
                          value={browserChoice}
                          onChange={(id) => {
                            setBrowserChoice(id);
                            const b = browserDetected?.browsers.find((x) => x.id === id);
                            const prof = b?.profiles.find((x) => x.name === b.active_profile) || b?.profiles[0];
                            setBrowserProfileChoice(prof?.path ?? "");
                            if (useMyBrowser && config) {
                              let next = setNestedValue(config, "browser.profile_dir", prof?.path ?? "");
                              next = setNestedValue(next, "browser.cdp_url", prof ? "http://127.0.0.1:9222" : "");
                              setConfig(next);
                            }
                          }}
                        />
                        <Select
                          label="Profile"
                          options={(browserDetected?.browsers.find((b) => b.id === browserChoice)?.profiles ?? []).map((p) => ({
                            value: p.path,
                            label: p.name,
                          }))}
                          value={browserProfileChoice}
                          onChange={(path) => {
                            setBrowserProfileChoice(path);
                            if (useMyBrowser && config) {
                              let next = setNestedValue(config, "browser.profile_dir", path);
                              next = setNestedValue(next, "browser.cdp_url", path ? "http://127.0.0.1:9222" : "");
                              setConfig(next);
                            }
                          }}
                        />
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <Button
                          className="uppercase"
                          disabled={browserBusy || !browserChoice || !browserProfileChoice}
                          onClick={() => {
                            setBrowserBusy(true);
                            setBrowserMessage("Launching…");
                            setUseMyBrowser(true);
                            if (config) {
                              let next = setNestedValue(config, "browser.profile_dir", browserProfileChoice);
                              next = setNestedValue(next, "browser.cdp_url", "http://127.0.0.1:9222");
                              next = setNestedValue(next, "browser.use_real_profile", false);
                              setConfig(next);
                            }
                            api.openBrowser({
                              browser: browserChoice,
                              profile_dir: browserProfileChoice,
                              port: 9222,
                            }).then((res) => {
                              setBrowserMessage(res.message);
                              return api.getBrowserDetected(profile);
                            }).then((info) => {
                              setBrowserDetected(info);
                              if (info.current.cdp_url && config) {
                                let next = setNestedValue(config, "browser.cdp_url", info.current.cdp_url);
                                next = setNestedValue(next, "browser.profile_dir", info.current.profile_dir);
                                next = setNestedValue(next, "browser.use_real_profile", false);
                                setConfig(next);
                              }
                            }).catch((e) => setBrowserMessage(String(e)))
                              .finally(() => setBrowserBusy(false));
                          }}
                        >
                          {browserBusy ? "Opening…" : "Open browser"}
                        </Button>
                        <Button
                          variant="secondary"
                          onClick={() => {
                            api.getBrowserDetected(profile).then(setBrowserDetected).catch(() => {});
                          }}
                        >
                          Refresh
                        </Button>
                        <span className="text-xs text-muted-foreground">
                          {browserDetected?.cdp.ready
                            ? `CDP ready (${browserDetected.cdp.version})`
                            : "CDP not ready"}
                          {browserMessage ? ` — ${browserMessage}` : ""}
                        </span>
                      </div>
                    </div>
                  )}
                  {renderFields(activeFields)}
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      <PluginSlot name="config:bottom" />
      <ConfirmDialog
        open={confirmReset}
        onCancel={() => setConfirmReset(false)}
        onConfirm={executeReset}
        title={t.config.confirmResetScope.replace(
          "{scope}",
          isSearching
            ? t.config.searchResults
            : prettyCategoryName(activeCategory),
        )}
        description={`This will reset ${
          (isSearching ? searchMatchedFields : activeFields).length
        } field(s) to their default values.`}
        destructive
        confirmLabel={t.config.resetDefaults}
      />
      <ConfirmDialog
        open={confirmation !== null}
        onCancel={() => decideConfirmation(false)}
        onConfirm={() => decideConfirmation(true)}
        title={confirmation?.action === "restart" ? "Restart the gateway?" : "Apply these settings to Qubit?"}
        description={confirmation?.detail ?? ""}
        confirmLabel={confirmation?.action === "restart" ? "Restart gateway" : t.common.save}
      />
    </div>
  );
}
