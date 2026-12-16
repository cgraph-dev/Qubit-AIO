import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  type CronTriggerController,
  createCronTriggerController,
} from "@qubit/shared";
import { Clock, Pause, Pencil, Play, Trash2, X, Zap } from "lucide-react";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { Button, Checkbox, Input, NumberField, Select, Textarea, SakugaLoading, emitFx } from "@/sakuga/ui";
import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { H2 } from "@nous-research/ui/ui/components/typography/h2";
import { api, ConfirmRequiredError } from "@/lib/api";
import type {
  CronJob,
  CronDeliveryTarget,
  ModelOptionsResponse,
  ProfileInfo,
  SkillInfo,
  ToolsetInfo,
} from "@/lib/api";
import {
  buildCronJobPayload,
  cronJobHasExecutionContent,
  cronJobFormFromJob,
  cronLastResult,
  formatCronTime,
  type CronJobFormState,
} from "@/lib/cron-job";
import { DeleteConfirmDialog } from "@/components/DeleteConfirmDialog";
import {
  DEFAULT_SCHEDULE_STATE,
  ScheduleBuilder,
} from "@/components/ScheduleBuilder";
import {
  buildScheduleString,
  describeSchedule,
  englishOrdinal,
  parseScheduleString,
  type ScheduleBuilderState,
  type ScheduleDescribeStrings,
} from "@/lib/schedule";
import { useToast } from "@nous-research/ui/hooks/use-toast";
import { useConfirmDelete } from "@nous-research/ui/hooks/use-confirm-delete";
import { useModalBehavior } from "@/hooks/useModalBehavior";
import { Toast } from "@nous-research/ui/ui/components/toast";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { Label } from "@nous-research/ui/ui/components/label";
import { useI18n } from "@/i18n";
import { usePageHeader } from "@/contexts/usePageHeader";
import { PluginSlot } from "@/plugins";
import { SakugaSegmented } from "@/components/sakuga-segmented";
import { AutomationBlueprints } from "@/components/AutomationBlueprints";
import { PageErrorBoundary } from "@/components/PageErrorBoundary";
import { cn, themedBody } from "@/lib/utils";

/** Human-readable error for a failed confirm-gated schedule write. */
function describeConfirmError(e: unknown): string {
  if (e instanceof ConfirmRequiredError) {
    return e.hasConfirmationId ? "confirmation declined" : e.detail;
  }
  return `${e}`;
}

function formatTime(iso?: string | number | null): string {
  return formatCronTime(iso);
}

function asText(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function truncateText(value: string, maxLength: number): string {
  return value.length > maxLength
    ? value.slice(0, maxLength) + "..."
    : value;
}

function getJobPrompt(job: CronJob): string {
  return asText(job.prompt);
}

function NameCheckboxPicker({
  id,
  available,
  selected,
  onChange,
  emptyLabel,
}: {
  id: string;
  available: Array<{ name: string; description?: string | null }>;
  selected: string[];
  onChange: (names: string[]) => void;
  emptyLabel: string;
}) {
  const items = available ?? [];
  const chosen = selected ?? [];
  const names = items.map((item) => item.name);
  const orphaned = chosen.filter((s) => !names.includes(s));
  const all = [...orphaned.map((name) => ({ name, description: "" })), ...items];

  if (all.length === 0) {
    return <p className="text-xs text-muted-foreground">{emptyLabel}</p>;
  }

  const toggle = (name: string, checked: boolean) => {
    if (checked) onChange([...chosen, name]);
    else onChange(chosen.filter((s) => s !== name));
  };

  return (
    <div
      id={id}
      className="max-h-36 overflow-y-auto border border-border bg-background/40 p-1"
    >
      {all.map((item) => (
        <Checkbox
          key={item.name}
          className="flex cursor-pointer items-center gap-2 px-2 py-1 text-xs hover:bg-muted/40"
          title={item.description || undefined}
          checked={chosen.includes(item.name)}
          onChange={(checked) => toggle(item.name, checked)}
        >
          <span className="font-mono-ui truncate">{item.name}</span>
        </Checkbox>
      ))}
    </div>
  );
}

interface CronJobEditorState extends CronJobFormState {
  scheduleState: ScheduleBuilderState;
}

interface CronJobFormResources {
  availableSkills: SkillInfo[];
  availableToolsets: ToolsetInfo[];
  modelOptions: ModelOptionsResponse | null;
  deliveryTargets: CronDeliveryTarget[];
}

function emptyCronJobForm(): CronJobEditorState {
  return {
    name: "",
    prompt: "",
    schedule: "",
    deliver: "local",
    repeat: "",
    skills: [],
    provider: "",
    model: "",
    base_url: "",
    script: "",
    no_agent: false,
    context_from: "",
    continuity: false,
    enabled_toolsets: [],
    workdir: "",
    scheduleState: { ...DEFAULT_SCHEDULE_STATE },
  };
}

function editorFormFromJob(job: CronJob): CronJobEditorState {
  const form = cronJobFormFromJob(job);
  return { ...form, scheduleState: parseScheduleString(form.schedule) };
}

function buildCronJobPayloadFromEditor(form: CronJobEditorState) {
  const { scheduleState, ...payloadForm } = form;
  return buildCronJobPayload({
    ...payloadForm,
    schedule: buildScheduleString(scheduleState),
  });
}

const LOCAL_DELIVERY_TARGETS: CronDeliveryTarget[] = [
  { id: "local", name: "Local", home_target_set: true, home_env_var: null },
];

interface DeliveryTargetsWire {
  targets?: CronDeliveryTarget[];
  delivery_targets?: { accounts?: Array<Record<string, unknown>> };
}

/**
 * The canonical endpoint serves ``{targets: CronDeliveryTarget[]}`` (the
 * reference shape). Older Qubit builds returned the messaging envelope
 * ``{delivery_targets: {accounts: [...]}}``; accept both so the dropdown
 * degrades to the local-only seed rather than ``undefined`` if the shape
 * regresses again.
 */
function normalizeDeliveryTargets(
  res: DeliveryTargetsWire | undefined,
): CronDeliveryTarget[] {
  if (Array.isArray(res?.targets) && res.targets.length > 0) return res.targets;
  const accounts = res?.delivery_targets?.accounts;
  if (Array.isArray(accounts)) {
    const mapped = accounts
      .map((a) => ({
        id: String(a.id ?? a.account ?? ""),
        name: String(a.name ?? a.account ?? a.id ?? ""),
        home_target_set: Boolean(a.home_target_set),
        home_env_var:
          typeof a.home_env_var === "string" ? a.home_env_var : null,
      }))
      .filter((t) => t.id);
    if (mapped.length > 0) return mapped;
  }
  return LOCAL_DELIVERY_TARGETS;
}

function selectOptions(
  current: string,
  options: Array<{ value: string; label: string }>,
): Array<{ value: string; label: string }> {
  const known = new Set(options.map((option) => option.value));
  return [
    ...options,
    ...(current && !known.has(current) ? [{ value: current, label: current }] : []),
  ];
}

function CronAdvancedFields({
  idPrefix,
  form,
  onChange,
  modelOptions,
  availableToolsets,
}: {
  idPrefix: string;
  form: CronJobEditorState;
  onChange: (form: CronJobEditorState) => void;
  modelOptions: ModelOptionsResponse | null;
  availableToolsets: ToolsetInfo[];
}) {
  const update = <K extends keyof CronJobEditorState,>(
    key: K,
    next: CronJobEditorState[K],
  ) => {
    onChange({ ...form, [key]: next });
  };

  const providers = (modelOptions?.providers ?? []).filter(
    (p) => p.authenticated !== false,
  );
  const selectedProvider = providers.find((p) => p.slug === form.provider);
  const models = selectedProvider?.models ?? [];

  return (
    <details className="cron-advanced-fields border border-border bg-background/30 p-3">
      <summary className="cursor-pointer text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Advanced options · Models, scripts & tools
      </summary>
      <p className="cron-form__hint">Optional settings for experienced users. You can leave these unchanged for a standard scheduled task.</p>
      <div className="mt-3 grid gap-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="grid gap-1">
            <Label htmlFor={`${idPrefix}-provider`}>AI service (optional)</Label>
            <Select
              id={`${idPrefix}-provider`}
              label="Provider"
              value={form.provider}
              options={[
                { value: "", label: "Default" },
                ...selectOptions(
                  form.provider,
                  providers.map((p) => ({ value: p.slug, label: p.name })),
                ),
              ]}
              onChange={(v) => {
                onChange({ ...form, provider: v, model: "" });
              }}
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor={`${idPrefix}-model`}>AI model (optional)</Label>
            <Select
              id={`${idPrefix}-model`}
              label="Model"
              value={form.model}
              options={[
                { value: "", label: "Default" },
                ...selectOptions(
                  form.model,
                  models.map((model) => ({ value: model, label: model })),
                ),
              ]}
              onChange={(v) => update("model", v)}
            />
          </div>
        </div>

        <div className="grid gap-1">
          <Label htmlFor={`${idPrefix}-base-url`}>Custom API address</Label>
          <Input
            id={`${idPrefix}-base-url`}
            label="Base URL override"
            placeholder="https://api.example.com/v1"
            value={form.base_url}
            onChange={(value) => update("base_url", value)}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
          <Checkbox
            className="flex items-center gap-2 text-xs text-muted-foreground"
            checked={form.no_agent}
            onChange={(checked) => update("no_agent", checked)}
          >
            Run only the script (skip the AI agent and send its output)
          </Checkbox>
          <div className="grid gap-1">
            <Label htmlFor={`${idPrefix}-script`}>Script to run</Label>
            <Input
              id={`${idPrefix}-script`}
              label="Script"
              value={form.script}
              onChange={(value) => update("script", value)}
              placeholder="relative/path/in/scripts"
            />
          </div>
        </div>

        <div className="grid gap-1">
          <Label htmlFor={`${idPrefix}-workdir`}>Working folder</Label>
          <Input
            id={`${idPrefix}-workdir`}
            label="Workdir"
            value={form.workdir}
            onChange={(value) => update("workdir", value)}
            placeholder="/absolute/project/path"
          />
        </div>

        <Checkbox
          className="flex items-center gap-2 text-xs text-muted-foreground"
          checked={form.continuity}
          onChange={(checked) => update("continuity", checked)}
        >
          Remember the previous run (helps avoid repeated work)
        </Checkbox>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="grid gap-1">
            <Label htmlFor={`${idPrefix}-context-from`}>Use context from other jobs</Label>
            <Textarea
              label=""
              id={`${idPrefix}-context-from`}
              rows={3}
              placeholder="one job id per line"
              value={form.context_from}
              onChange={(v) => update("context_from", v)}
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor={`${idPrefix}-toolsets`}>Tools this job can use</Label>
            <NameCheckboxPicker
              id={`${idPrefix}-toolsets`}
              available={availableToolsets}
              selected={form.enabled_toolsets}
              onChange={(v) => update("enabled_toolsets", v)}
              emptyLabel="No toolsets available."
            />
          </div>
        </div>
      </div>
    </details>
  );
}

interface CronJobFormFieldsProps {
  idPrefix: string;
  autoFocus?: boolean;
  form: CronJobEditorState;
  resources: CronJobFormResources;
  onChange: (form: CronJobEditorState) => void;
}

function CronJobFormFields({
  idPrefix,
  form,
  resources,
  onChange,
}: CronJobFormFieldsProps) {
  const { t } = useI18n();
  const { availableSkills, availableToolsets, deliveryTargets, modelOptions } = resources;
  const update = <K extends keyof CronJobEditorState,>(
    key: K,
    next: CronJobEditorState[K],
  ) => {
    onChange({ ...form, [key]: next });
  };
  const targets = deliveryTargets ?? [];
  const onlyLocalAvailable =
    targets.filter((target) => target.id !== "local").length === 0;

  const deliveryOptions = selectOptions(
    form.deliver,
    targets.map((target) => {
      const base = target.id === "local" ? t.cron.delivery.local : target.name;
      if (target.id !== "local" && !target.home_target_set) {
        const hint = t.cron.delivery.needsHomeChannel ?? "set a home channel first";
        return { value: target.id, label: `${base} — ${hint}` };
      }
      return { value: target.id, label: base };
    }),
  );

  return (
    <div className="cron-form-sections">
      <section className="cron-form-section" aria-label="Task details">
        <h3 className="cron-form-section__title">01 · What should Qubit do?</h3>
        <p className="cron-form__hint">Give your task a name and tell Qubit what to do when it runs.</p>
      <div className="grid gap-2">
        <Label htmlFor={`${idPrefix}-name`}>{t.cron.nameOptional}</Label>
        <Input
          id={`${idPrefix}-name`}
          label={t.cron.nameOptional}
          placeholder={t.cron.namePlaceholder}
          value={form.name}
          onChange={(value) => update("name", value)}
        />
      </div>

      <div className="grid gap-2">
        <Label htmlFor={`${idPrefix}-prompt`}>{t.cron.prompt}</Label>
        <Textarea
          label=""
          id={`${idPrefix}-prompt`}
          rows={4}
          placeholder={t.cron.promptPlaceholder}
          value={form.prompt}
          onChange={(v) => update("prompt", v)}
        />
      </div>

      </section>
      <section className="cron-form-section" aria-label="Schedule">
        <h3 className="cron-form-section__title">02 · When should it run?</h3>
        <p className="cron-form__hint">Choose how often the task runs. You can change it later.</p>
      <ScheduleBuilder
        value={form.scheduleState}
        onChange={(state) => update("scheduleState", state)}
      />

      </section>
      <section className="cron-form-section" aria-label="Results and delivery">
        <h3 className="cron-form-section__title">03 · Where should results go?</h3>
        <p className="cron-form__hint">Choose where Qubit sends the result, or keep it inside Qubit.</p>
      <div className="grid gap-2">
        <Label htmlFor={`${idPrefix}-deliver`}>{t.cron.deliverTo}</Label>
        <Select
          id={`${idPrefix}-deliver`}
          label={t.cron.deliverTo}
          value={form.deliver}
          options={deliveryOptions}
          onChange={(v) => update("deliver", v)}
        />
        {onlyLocalAvailable && (
          <p className="text-xs text-muted-foreground">
            {t.cron.delivery.noneConfigured ??
              "No messaging platforms configured. Set one up under Channels to deliver reports."}
          </p>
        )}
      </div>

      <div className="grid gap-2">
        <Label htmlFor={`${idPrefix}-repeat`}>Maximum runs (optional)</Label>
        <NumberField
          label=""
          id={`${idPrefix}-repeat`}
          min={1}
          value={form.repeat}
          description={t.cron.repeatPlaceholder}
          onChange={(v) => update("repeat", typeof v === "number" ? String(v) : v)}
        />
        <p className="cron-form__hint">Leave blank to keep running on the selected schedule.</p>
      </div>

      <div className="grid gap-2">
        <Label htmlFor={`${idPrefix}-skills`}>Helpful skills (optional)</Label>
        <NameCheckboxPicker
          id={`${idPrefix}-skills`}
          available={availableSkills}
          selected={form.skills}
          onChange={(skills) => update("skills", skills)}
          emptyLabel="No skills installed for this profile."
        />
        <p className="text-xs text-muted-foreground">
          Qubit loads these skills before running your task. Leave empty to use your usual settings.
        </p>
      </div>

      </section>
      <CronAdvancedFields
        idPrefix={`${idPrefix}-advanced`}
        form={form}
        onChange={onChange}
        modelOptions={modelOptions}
        availableToolsets={availableToolsets}
      />
    </div>
  );
}

function getJobName(job: CronJob): string {
  return asText(job.name).trim();
}

function getJobTitle(job: CronJob): string {
  const name = getJobName(job);
  if (name) return name;

  const prompt = getJobPrompt(job);
  if (prompt) return truncateText(prompt, 60);

  const script = asText(job.script);
  if (script) return truncateText(script, 60);

  return job.id || "Cron job";
}

function getJobScheduleDisplay(
  job: CronJob,
  strings: ScheduleDescribeStrings,
): string {
  // Prefer a structured render so cron expressions like
  // ``30 14 * * 1,3,5`` surface as "Weekly on Mon, Wed, Fri at 14:30"
  // in the list instead of the raw five-field gibberish. Falls back
  // through the existing chain (``schedule_display`` from the backend,
  // then the structured ``display`` field, then the raw ``expr``) so
  // legacy job rows still render *something* meaningful.
  return describeSchedule(
    job.schedule,
    asText(job.schedule_display) || asText(job.schedule?.display),
    strings,
  );
}

// Paused is one view-state: the schedules store pauses by flipping
// ``enabled`` to 0 and keeps ``last_state`` for the last run outcome, so a
// paused job can serve an empty state (never run) or a run outcome (OK/FAILED).
// Canonicalize the backend's paused aliases (``paused``/``disabled``/
// ``stopped``) and the ``enabled === false`` store truth to ``paused`` so the
// badge, the toggle handler, and the Resume/Pause button all agree.
const PAUSED_JOB_STATES = new Set(["paused", "disabled", "stopped"]);

function getJobState(job: CronJob): string {
  const raw = asText(job.state).trim().toLowerCase();
  if (PAUSED_JOB_STATES.has(raw)) return "paused";
  if (job.enabled === false) return "paused";
  return raw || "scheduled";
}

function getRepeatDisplay(job: CronJob): string {
  const repeat = job.repeat;
  if (!repeat || repeat.times == null) return "forever";
  const completed = repeat.completed ?? 0;
  return completed > 0 ? `${completed}/${repeat.times}` : `${repeat.times} times`;
}

function getJobMode(job: CronJob): string {
  if (job.no_agent) return "Script only";
  if (job.script) return "script+agent";
  return "agent";
}

function getModelDisplay(job: CronJob): string {
  const provider = asText(job.provider);
  const model = asText(job.model);
  if (provider && model) return `${provider}/${model}`;
  return model || provider;
}

function getJobProfile(job: CronJob): string {
  return asText(job.profile) || asText(job.profile_name) || "default";
}

function getJobKey(job: CronJob): string {
  return `${getJobProfile(job)}:${job.id}`;
}

function splitJobKey(key: string): { profile: string; id: string } {
  const idx = key.indexOf(":");
  if (idx === -1) return { profile: "default", id: key };
  return { profile: key.slice(0, idx) || "default", id: key.slice(idx + 1) };
}

function profileLabel(profile: string): string {
  return profile === "default" ? "default" : profile;
}

const STATUS_TONE: Record<string, "success" | "warning" | "destructive"> = {
  enabled: "success",
  scheduled: "success",
  paused: "warning",
  error: "destructive",
  completed: "destructive",
};

const EMPTY_JOBS: CronJob[] = [];

export default function CronPage() {
  const [jobSnapshot, setJobSnapshot] = useState<{ profile: string; jobs: CronJob[] }>();
  const [jobRequest, setJobRequest] = useState<{ profile: string; pending: boolean; failed: boolean }>();
  const [pendingJobActions, setPendingJobActions] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const jobActionControllerRef = useRef<CronTriggerController | null>(null);

  useEffect(() => {
    const controller = createCronTriggerController((key, running) => {
      if (jobActionControllerRef.current !== controller) return;
      setPendingJobActions((current) => {
        const next = new Set(current);
        if (running) next.add(key);
        else next.delete(key);
        return next;
      });
    });
    jobActionControllerRef.current = controller;

    return () => {
      jobActionControllerRef.current = null;
    };
  }, []);
  const [profiles, setProfiles] = useState<ProfileInfo[]>([]);
  const [selectedProfile, setSelectedProfile] = useState("all");
  const [view, setView] = useState<"jobs" | "blueprints">("jobs");
  const currentSnapshot = jobSnapshot?.profile === selectedProfile ? jobSnapshot : undefined;
  const jobs = currentSnapshot?.jobs ?? EMPTY_JOBS;
  const currentRequest = jobRequest?.profile === selectedProfile ? jobRequest : undefined;
  const loading = currentRequest?.pending ?? true;
  const jobsFailed = currentRequest?.failed ?? false;
  const { toast, showToast } = useToast();
  const { t, locale } = useI18n();
  const { setEnd } = usePageHeader();

  // Translation surface for the human-readable schedule describer.
  // English ordinals are a special case ("1st", "2nd", "23rd"); every
  // other locale falls back to the plain numeric form, which avoids
  // shipping incorrect grammar (e.g. naive "1th"/"2th" suffixes that
  // don't exist in most languages).
  //
  // Built inline (not memoized) — the cron page renders a small job
  // list, this is single-digit microseconds, and a useMemo here would
  // just add boilerplate.
  const scheduleDescribeStrings: ScheduleDescribeStrings = {
    ...t.cron.scheduleDescribe,
    weekdaysShort: t.cron.scheduleModes.weekdaysShort,
    ordinal: locale === "en" ? englishOrdinal : (n: number) => String(n),
  };

  // New job modal state
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [createProfile, setCreateProfile] = useState("default");
  // Drafts can contain private prompts, delivery destinations and local paths.
  // Keep the entire editor (including the schedule builder) with its owner.
  const [drafts, setDrafts] = useState(() => new Map<string, CronJobEditorState>());
  const createForm = drafts.get(createProfile) ?? emptyCronJobForm();
  const createRevision = useRef(0);
  const closeCreateModal = useCallback(() => {
    createRevision.current++;
    setCreateModalOpen(false);
  }, []);
  const changeCreateProfile = (profile: string) => {
    createRevision.current++;
    setCreateProfile(profile);
  };
  const setCreateForm = (form: CronJobEditorState) => {
    createRevision.current++;
    setDrafts((old) => new Map(old).set(createProfile, form));
  };
  const createModalRef = useModalBehavior({
    open: createModalOpen,
    onClose: closeCreateModal,
  });
  const [creating, setCreating] = useState(false);

  // Edit job modal state
  const [editJob, setEditJob] = useState<CronJob | null>(null);
  const [editForm, setEditForm] = useState<CronJobEditorState>(
    emptyCronJobForm,
  );
  const [saving, setSaving] = useState(false);
  const editRevision = useRef(0);
  const closeEditModal = useCallback(() => {
    editRevision.current++;
    setEditJob(null);
  }, []);
  const editModalRef = useModalBehavior({
    open: editJob !== null,
    onClose: closeEditModal,
  });

  const resourceProfile = editJob ? getJobProfile(editJob) : createProfile;
  const [catalog, setCatalog] = useState<{ profile: string; resources: CronJobFormResources }>();
  const resources = catalog?.profile === resourceProfile ? catalog.resources : {
    availableSkills: [], availableToolsets: [], modelOptions: null,
    deliveryTargets: LOCAL_DELIVERY_TARGETS,
  };

  const openEditModal = useCallback((job: CronJob) => {
    setEditJob(job);
    setEditForm(editorFormFromJob(job));
  }, []);

  const selectedProfileRef = useRef(selectedProfile);
  const jobsRequestGenerationRef = useRef(0);
  const jobsActiveRef = useRef(false);

  const loadJobs = useCallback((profile: string) => {
    if (!jobsActiveRef.current || selectedProfileRef.current !== profile) return;

    const generation = ++jobsRequestGenerationRef.current;
    const isCurrent = () =>
      jobsRequestGenerationRef.current === generation &&
      selectedProfileRef.current === profile;
    setJobRequest({ profile, pending: true, failed: false });

    return api
      .getCronJobs(profile)
      .then((nextJobs) => {
        if (!isCurrent()) return;
        setJobSnapshot({ profile, jobs: Array.isArray(nextJobs) ? nextJobs : [] });
        setJobRequest({ profile, pending: false, failed: false });
      })
      .catch(() => {
        if (isCurrent()) setJobRequest({ profile, pending: false, failed: true });
      });
  }, []);

  useEffect(() => {
    api
      .getProfiles()
      .then((res) => setProfiles(res?.profiles ?? []))
      .catch(() => setProfiles([]));
  }, []);

  useEffect(() => {
    jobsActiveRef.current = true;
    selectedProfileRef.current = selectedProfile;
    loadJobs(selectedProfile);

    return () => {
      jobsActiveRef.current = false;
      jobsRequestGenerationRef.current += 1;
    };
  }, [loadJobs, selectedProfile]);

  // Load resources from the profile the create/edit form actually targets.
  // Pass "default" explicitly so the global dashboard profile switch cannot
  // redirect a default-profile cron form to some other profile.
  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.getSkills(resourceProfile).catch(() => []),
      api.getToolsets(resourceProfile).catch(() => []),
      api.getModelOptions(resourceProfile).catch(() => null),
      api.getCronDeliveryTargets(resourceProfile).catch(() => undefined),
    ]).then(([skills, toolsets, options, targets]) => {
      if (cancelled) return;
      const skillList = Array.isArray(skills) ? skills : [];
      const toolsetList = Array.isArray(toolsets) ? toolsets : [];
      setCatalog({
        profile: resourceProfile,
        resources: {
          availableSkills: [...skillList].sort((a, b) => a.name.localeCompare(b.name)),
          availableToolsets: [...toolsetList].sort((a, b) => a.name.localeCompare(b.name)),
          modelOptions: options,
          deliveryTargets: normalizeDeliveryTargets(targets),
        },
      });
    });
    return () => {
      cancelled = true;
    };
  }, [resourceProfile]);

  const handleCreate = async () => {
    const payload = buildCronJobPayloadFromEditor(createForm);
    if (
      !payload.schedule ||
      (!payload.no_agent && !cronJobHasExecutionContent(payload))
    ) {
      showToast("Add instructions and choose when this task should run.", "error");
      return;
    }
    if (payload.no_agent && !payload.script) {
      showToast("Choose a script to run this task without an AI assistant.", "error");
      return;
    }
    const revision = createRevision.current;
    setCreating(true);
    try {
      // Schedule creation stages on the shared approval journal; the shared
      // helper re-issues with confirm once the human approves.
      await api.createCronJob(payload, createProfile);
      // Approval may settle after closing, changing profile or typing a new draft.
      const current = selectedProfileRef.current;
      if (current === "all" || current === createProfile) void loadJobs(current);
      setDrafts((old) => {
        if (old.get(createProfile) !== createForm) return old;
        const next = new Map(old);
        next.delete(createProfile);
        return next;
      });
      if (revision !== createRevision.current) return;
      showToast(t.common.create + " ✓", "success");
      emitFx("success");
      closeCreateModal();
    } catch (e) {
      if (revision !== createRevision.current) return;
      showToast(`${t.config.failedToSave}: ${describeConfirmError(e)}`, "error");
      emitFx("error");
    } finally {
      setCreating(false);
    }
  };

  const handleEdit = async () => {
    if (!editJob) return;
    const payload = buildCronJobPayloadFromEditor(editForm);
    if (
      !payload.schedule ||
      (!payload.no_agent && !cronJobHasExecutionContent(payload))
    ) {
      showToast("Add instructions and choose when this task should run.", "error");
      return;
    }
    if (payload.no_agent && !payload.script) {
      showToast("Choose a script to run this task without an AI assistant.", "error");
      return;
    }
    const revision = editRevision.current;
    setSaving(true);
    try {
      await api.updateCronJob(
        editJob.id,
        payload,
        getJobProfile(editJob),
      );
      const current = selectedProfileRef.current;
      if (current === "all" || current === getJobProfile(editJob)) void loadJobs(current);
      if (revision !== editRevision.current) return;
      showToast("Saved changes ✓", "success");
      emitFx("success");
      closeEditModal();
    } catch (e) {
      if (revision !== editRevision.current) return;
      showToast(`${t.config.failedToSave}: ${describeConfirmError(e)}`, "error");
      emitFx("error");
    } finally {
      setSaving(false);
    }
  };

  const handlePauseResume = async (job: CronJob) => {
    const controller = jobActionControllerRef.current;
    if (!controller) return;

    const viewProfile = selectedProfile;
    const profile = getJobProfile(job);
    const isPaused = getJobState(job) === "paused";
    const action = isPaused ? t.cron.resume : t.cron.pause;
    const isCurrentView = () =>
      jobActionControllerRef.current === controller &&
      selectedProfileRef.current === viewProfile;

    try {
      await controller.run(`schedule:${getJobKey(job)}`, async () => {
        if (isPaused) {
          await api.resumeCronJob(job.id, profile);
        } else {
          await api.pauseCronJob(job.id, profile);
        }

        if (isCurrentView()) {
          showToast(`${action}: "${truncateText(getJobTitle(job), 30)}"`, "success");
          emitFx("success");
        }

        const displayedProfile = selectedProfileRef.current;
        if (displayedProfile === "all" || displayedProfile === profile) {
          await loadJobs(displayedProfile);
        }
      });
    } catch (e) {
      if (!isCurrentView()) return;
      showToast(`${t.status.error}: ${describeConfirmError(e)}`, "error");
      emitFx("error");
    }
  };

  const handleTrigger = async (job: CronJob) => {
    const jobKey = getJobKey(job);
    const label = truncateText(getJobTitle(job), 30);
    const viewProfile = selectedProfile;
    const controller = jobActionControllerRef.current;

    if (!controller) return;

    try {
      // No pre-request toast: the controller's running state already gives
      // immediate in-progress feedback (disabled + spinning action), and a
      // success-styled toast before the HTTP response would claim a result
      // the request has not produced yet. Terminal feedback only.
      const result = await controller.run(
        `trigger:${jobKey}`,
        () => api.triggerCronJob(job.id, getJobProfile(job)),
      );

      if (
        jobActionControllerRef.current !== controller ||
        selectedProfileRef.current !== viewProfile ||
        !result.started
      ) return;

      showToast(`Queued “${label}”`, "success");
      emitFx("success");
      loadJobs(viewProfile);
    } catch (e) {
      if (
        jobActionControllerRef.current === controller &&
        selectedProfileRef.current === viewProfile
      ) {
        showToast(`${t.status.error}: ${e}`, "error");
        emitFx("error");
      }
    }
  };

  const jobDelete = useConfirmDelete({
    onDelete: useCallback(
      async (key: string) => {
        const { profile, id } = splitJobKey(key);
        const job = jobs.find((j) => getJobKey(j) === key);
        try {
          // The delete stages a 409; the helper re-issues with confirm after
          // the human approves (body + query, since DELETE bodies are parsed).
          await api.deleteCronJob(id, profile);
          const current = selectedProfileRef.current;
          if (current !== "all" && current !== profile) return;
          void loadJobs(current);
          showToast(
            `${t.common.delete}: "${job ? truncateText(getJobTitle(job), 30) : id}"`,
            "success",
          );
          emitFx("warning");
        } catch (e) {
          const current = selectedProfileRef.current;
          if (current === "all" || current === profile) {
            showToast(`${t.status.error}: ${describeConfirmError(e)}`, "error");
            emitFx("error");
          }
          throw e;
        }
      },
      [jobs, loadJobs, showToast, t.common.delete, t.status.error],
    ),
  });

  // Put "Create" button in page header
  useLayoutEffect(() => {
    setEnd(
      <Button
        className="uppercase"
        size="sm"
        onClick={() => {
          setCreateProfile(selectedProfile === "all" ? "default" : selectedProfile);
          setCreateModalOpen(true);
        }}
      >
        {t.common.create}
      </Button>,
    );
    return () => {
      setEnd(null);
    };
  }, [setEnd, t.common.create, selectedProfile]);

  const pendingJob = jobDelete.pendingId
    ? jobs.find((j) => getJobKey(j) === jobDelete.pendingId)
    : null;

  return (
    <PageErrorBoundary label="Cron">
    <div className="flex flex-col gap-6">
      <PluginSlot name="cron:top" />
      <Toast toast={toast} />

      <SakugaSegmented
        value={view}
        onChange={(v) => setView(v as "jobs" | "blueprints")}
        options={[
          { value: "jobs", label: "Jobs" },
          { value: "blueprints", label: "Blueprints" },
        ]}
      />

      {view === "blueprints" && (
        <AutomationBlueprints
          profile={selectedProfile === "all" ? "default" : selectedProfile}
          onCreated={() => loadJobs(selectedProfile)}
        />
      )}


      <DeleteConfirmDialog
        open={jobDelete.isOpen}
        onCancel={jobDelete.cancel}
        onConfirm={jobDelete.confirm}
        title={t.cron.confirmDeleteTitle}
        description={
          pendingJob
            ? `"${truncateText(getJobTitle(pendingJob), 40)}" — ${
                t.cron.confirmDeleteMessage
              }`
            : t.cron.confirmDeleteMessage
        }
        loading={jobDelete.isDeleting}
      />

      {/* Create job modal */}
      {createModalOpen && (
        <div
          ref={createModalRef}
          className="fixed inset-0 z-[100] flex items-center justify-center bg-background/85 p-4"
          onClick={(e) => e.target === e.currentTarget && closeCreateModal()}
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-cron-title"
        >
          <div data-qm-form-panel="" className={cn(themedBody, "cron-editor-dialog relative w-full max-w-3xl max-h-[90vh] border border-border bg-card shadow-2xl flex flex-col")}>
            <Button
              variant="secondary"
              size="icon"
              onClick={closeCreateModal}
              className="absolute right-2 top-2 z-10 text-muted-foreground hover:text-foreground"
              aria-label="Close"
            >
              <X />
            </Button>

            <header className="p-5 pb-3 pr-14 border-b border-border">
              <h2
                id="create-cron-title"
                className="cron-editor-dialog__title font-mondwest text-display text-base tracking-wider"
              >
                {t.cron.newJob}
              </h2>
            </header>

            <div className="cron-editor-dialog__body min-h-0 overflow-y-auto p-5 grid gap-4">
              <div className="grid gap-2">
                <Label htmlFor="cron-profile">Run this task as</Label>
                <Select
                  id="cron-profile"
                  label="Profile"
                  value={createProfile}
                  options={profiles.map((profile) => ({
                    value: profile.name,
                    label: profileLabel(profile.name),
                  }))}
                  onChange={changeCreateProfile}
                />
              </div>

              <CronJobFormFields
                key={createProfile}
                idPrefix="cron"
                autoFocus
                form={createForm}
                onChange={setCreateForm}
                resources={resources}
              />

            </div>
            <footer className="cron-editor-dialog__actions flex items-center justify-end">
              <Button variant="secondary" size="sm" onClick={closeCreateModal} disabled={creating}>
                {t.common.cancel}
              </Button>
              <Button className="uppercase" size="sm" onClick={handleCreate} disabled={creating}>
                {creating ? <><Spinner /> {t.common.creating}</> : t.common.create}
              </Button>
            </footer>
          </div>
        </div>
      )}

      {/* Edit job modal */}
      {editJob && (
        <div
          ref={editModalRef}
          className="fixed inset-0 z-[100] flex items-center justify-center bg-background/85 p-4"
          onClick={(e) => e.target === e.currentTarget && closeEditModal()}
          role="dialog"
          aria-modal="true"
          aria-labelledby="edit-cron-title"
        >
          <div data-qm-form-panel="" className={cn(themedBody, "cron-editor-dialog relative w-full max-w-3xl max-h-[90vh] border border-border bg-card shadow-2xl flex flex-col")}>
            <Button
              variant="secondary"
              size="icon"
              onClick={closeEditModal}
              className="absolute right-2 top-2 z-10 text-muted-foreground hover:text-foreground"
              aria-label="Close"
            >
              <X />
            </Button>

            <header className="p-5 pb-3 pr-14 border-b border-border">
              <h2
                id="edit-cron-title"
                className="cron-editor-dialog__title font-mondwest text-display text-base tracking-wider"
              >
                Edit job
              </h2>
            </header>

            <div className="cron-editor-dialog__body min-h-0 overflow-y-auto p-5 grid gap-4">
              <CronJobFormFields
                idPrefix="edit-cron"
                autoFocus
                form={editForm}
                onChange={(form) => {
                  editRevision.current++;
                  setEditForm(form);
                }}
                resources={resources}
              />

            </div>
            <footer className="cron-editor-dialog__actions flex items-center justify-between">
              <span className="text-xs text-muted-foreground font-mono-ui truncate pr-4" title={editJob.id}>
                Job: {editJob.id}
              </span>
              <div className="flex items-center gap-2">
                <Button variant="secondary" size="sm" onClick={closeEditModal} disabled={saving}>
                  {t.common.cancel}
                </Button>
                <Button className="uppercase" size="sm" onClick={handleEdit} disabled={saving}>
                  {saving ? <><Spinner /> {t.common.loading}</> : "Save changes"}
                </Button>
              </div>
            </footer>
          </div>
        </div>
      )}

      {view === "jobs" && (
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <H2
            variant="sm"
            className="flex items-center gap-2 text-muted-foreground"
          >
            <Clock className="h-4 w-4" />
            {t.cron.scheduledJobs}{currentSnapshot && ` (${jobs.length})`}
          </H2>

          <div className="grid gap-1 min-w-[220px]">
            <Label htmlFor="cron-profile-filter">Profile</Label>
            <Select
              id="cron-profile-filter"
              label="Profile"
              value={selectedProfile}
              options={[
                { value: "all", label: "All profiles" },
                ...profiles.map((profile) => ({
                  value: profile.name,
                  label: profileLabel(profile.name),
                })),
              ]}
              onChange={setSelectedProfile}
            />
          </div>
        </div>

        {loading && (
          <div className="flex items-center justify-center py-6" role="status">
            <SakugaLoading label={t.common.loading} />
          </div>
        )}
        {jobsFailed && (
          <Card>
            <CardContent className="flex flex-col items-center gap-3 py-6 text-center text-sm">
              <span role="alert">
                {(t.common.loadFailed ?? "Could not load {what}.").replace("{what}", t.cron.scheduledJobs)}
              </span>
              <Button size="sm" onClick={() => loadJobs(selectedProfile)}>
                {t.common.retry}
              </Button>
            </CardContent>
          </Card>
        )}
        {!loading && !jobsFailed && currentSnapshot && jobs.length === 0 && (
          <Card>
            <CardContent className="flex flex-col items-center gap-3 py-8 text-center text-sm text-muted-foreground">
              <span>{t.cron.noJobs}</span>
              <Button
                className="uppercase"
                size="sm"
                onClick={() => {
                  setCreateProfile(
                    selectedProfile === "all" ? "default" : selectedProfile,
                  );
                  setCreateModalOpen(true);
                }}
              >
                {t.common.create}
              </Button>
            </CardContent>
          </Card>
        )}

        {jobs.map((job) => {
          const state = getJobState(job);
          const promptText = getJobPrompt(job);
          const title = getJobTitle(job);
          const hasName = Boolean(getJobName(job));
          const deliver = asText(job.deliver);
          const profile = getJobProfile(job);
          const jobKey = getJobKey(job);
          const changingSchedule = pendingJobActions.has(`schedule:${jobKey}`);
          const triggering = pendingJobActions.has(`trigger:${jobKey}`);
          const mode = getJobMode(job);
          const modelDisplay = getModelDisplay(job);
          const toolsets = Array.isArray(job.enabled_toolsets)
            ? job.enabled_toolsets.filter(Boolean)
            : [];
          const lastResult = cronLastResult(job);

          return (
            <Card key={jobKey}>
              <CardContent className="flex flex-col items-start gap-4 py-4 sm:flex-row">
                <div className="w-full min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 mb-1 [&>span]:max-w-full [&>span]:whitespace-normal [&>span]:[overflow-wrap:anywhere]">
                    <span className="w-full font-medium text-sm break-words sm:w-auto sm:max-w-full">
                      {title}
                    </span>
                    <Badge tone={STATUS_TONE[state] ?? "secondary"}>
                      {state}
                    </Badge>
                    {lastResult && lastResult.status !== "ok" && (
                      <Badge
                        tone={lastResult.tone}
                        title={lastResult.detail ?? undefined}
                        data-testid="cron-last-result"
                      >
                        {lastResult.status}
                      </Badge>
                    )}
                    <Badge tone="outline">{profileLabel(profile)}</Badge>
                    {deliver && deliver !== "local" && (
                      <Badge tone="outline">{deliver}</Badge>
                    )}
                    {Array.isArray(job.skills) && job.skills.length > 0 && (
                      <Badge tone="outline" title={job.skills.join(", ")}>
                        {job.skills.length === 1
                          ? job.skills[0]
                          : `${job.skills.length} skills`}
                      </Badge>
                    )}
                    {mode !== "agent" && (
                      <Badge tone="outline">{mode}</Badge>
                    )}
                    {modelDisplay && (
                      <Badge tone="outline" title={modelDisplay}>
                        model
                      </Badge>
                    )}
                    {toolsets.length > 0 && (
                      <Badge tone="outline" title={toolsets.join(", ")}>
                        {toolsets.length} toolsets
                      </Badge>
                    )}
                  </div>
                  {hasName && promptText && (
                    <p className="text-xs text-muted-foreground truncate mb-1">
                      {truncateText(promptText, 100)}
                    </p>
                  )}
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                    <span className="font-mono-ui">
                      {getJobScheduleDisplay(job, scheduleDescribeStrings)}
                    </span>
                    <span>Runs: {getRepeatDisplay(job)}</span>
                    <span>
                      {t.cron.last}: {formatTime(job.last_run_at)}
                    </span>
                    <span>
                      {t.cron.next}: {formatTime(job.next_run_at)}
                    </span>
                  </div>
                  {job.last_delivery_error && (
                    <p className="text-xs text-destructive mt-1">
                      delivery: {job.last_delivery_error}
                    </p>
                  )}
                  {job.last_fire_error?.detail && (
                    <p className="text-xs text-destructive mt-1">
                      missed scheduled fire ({formatTime(job.last_fire_error.at ?? null)}):{" "}
                      {job.last_fire_error.detail}
                    </p>
                  )}
                  {job.last_error && (
                    <p className="text-xs text-destructive mt-1">
                      {job.last_error}
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-1 shrink-0">
                  <Button
                    variant="secondary"
                    size="icon"
                    disabled={changingSchedule}
                    title={state === "paused" ? t.cron.resume : t.cron.pause}
                    aria-label={
                      state === "paused" ? t.cron.resume : t.cron.pause
                    }
                    onClick={() => handlePauseResume(job)}
                    className={
                      state === "paused" ? "text-success" : "text-warning"
                    }
                  >
                    {changingSchedule ? <Spinner /> : state === "paused" ? <Play /> : <Pause />}
                  </Button>

                  <Button
                    variant="secondary"
                    size="icon"
                    disabled={triggering}
                    title={t.cron.triggerNow}
                    aria-label={t.cron.triggerNow}
                    onClick={() => handleTrigger(job)}
                  >
                    {triggering ? <Spinner /> : <Zap />}
                  </Button>

                  <Button
                    variant="secondary"
                    size="icon"
                    title="Edit job"
                    aria-label="Edit job"
                    onClick={() => openEditModal(job)}
                  >
                    <Pencil />
                  </Button>

                  <Button
                    variant="secondary"
                    size="icon"
                    title={t.common.delete}
                    aria-label={t.common.delete}
                    onClick={() => jobDelete.requestDelete(jobKey)}
                  >
                    <Trash2 />
                  </Button>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
      )}

      <PluginSlot name="cron:bottom" />
    </div>
    </PageErrorBoundary>
  );
}
