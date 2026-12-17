import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { Label } from "@nous-research/ui/ui/components/label";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { ListItem, Button, Checkbox, Input } from "@/sakuga/ui";
import type { GatewayClient } from "@/lib/gatewayClient";
import { Check, RefreshCw, Search, X } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useModalBehavior } from "@/hooks/useModalBehavior";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router";
import { cn, themedBody } from "@/lib/utils";
import { fuzzyRank } from "@/lib/fuzzy";
import { queryMatchesProviderOnly } from "@/lib/model-picker-filter";
import { modelSearchText } from "@/lib/model-search-text";
import "./ModelPickerDialog.css";
import "./ModelPickerDialog.manga.css";

/**
 * Two-stage model picker modal.
 *
 * Mirrors ui-tui/src/components/modelPicker.tsx:
 *   Stage 1: pick provider (authenticated providers only)
 *   Stage 2: pick model within that provider
 *
 * Two invocation modes:
 *
 * 1. Chat-session mode (ChatSidebar) — pass `gw` + `sessionId`. The picker
 *    loads options via `model.options` JSON-RPC and applies the choice via
 *    `config.set`, so expensive-model confirmation can happen before switch.
 *
 * 2. Standalone mode (ModelsPage, Config settings) — pass a `loader` and
 *    `onApply`. The picker fetches options via the REST endpoint and calls
 *    `onApply(provider, model, persistGlobal)` instead of emitting a slash
 *    command.  This lets the Models page reuse the same UI without
 *    requiring an open chat PTY.
 */

interface ModelOptionProvider {
  name: string;
  slug: string;
  models?: string[];
  total_models?: number;
  is_current?: boolean;
  warning?: string;
  // Reference picker shape (forwarded by the backend when the vendored
  // builder exposes it; optional because most providers report no snapshot).
  plan_usage?: Record<string, unknown> | null;
  usage_levels?: Record<string, string> | null;
  usage?: { windows?: unknown[]; accounts?: unknown[] } | null;
}

interface ModelOptionsResponse {
  model?: string;
  provider?: string;
  providers?: ModelOptionProvider[];
}

interface ExpensiveModelConfirmResponse {
  confirm_message?: string;
  confirm_required?: boolean;
  warning?: string;
}

interface ConfigSetResponse extends ExpensiveModelConfirmResponse {
  value?: string;
}

interface PendingExpensiveConfirm {
  message: string;
  model: string;
  persistGlobal: boolean;
  provider: string;
}

interface Props {
  /** Chat-mode: when present, picker emits a slash command via onSubmit. */
  gw?: GatewayClient;
  sessionId?: string;
  onSubmit?(slashCommand: string): void;

  /** Standalone-mode: when present (and onSubmit absent), picker calls onApply. */
  loader?(options?: { refresh?: boolean }): Promise<ModelOptionsResponse>;
  onApply?(args: {
    confirmExpensiveModel?: boolean;
    provider: string;
    model: string;
    persistGlobal: boolean;
  }):
    | Promise<ExpensiveModelConfirmResponse | void>
    | ExpensiveModelConfirmResponse
    | void;

  onClose(): void;
  title?: string;
  /** If true, hides "Persist globally" checkbox — always saves to config.yaml. */
  alwaysGlobal?: boolean;
  sessionOnly?: boolean;
  turnOnly?: boolean;
  /**
   * Session authority override for the header's current-model line. The
   * options payload reports the global picker context while a terminal
   * session can resolve a different model (stored session model / PTY
   * grant); showing the payload value there disagrees with the sidebar
   * MODEL card. When present, the header shows this value labeled
   * "this chat" instead of the payload's global "current".
   */
  currentOverride?: { provider?: string; model: string } | null;
  currentOverrideLabel?: string;
}

export function ModelPickerDialog(props: Props) {
  const {
    gw,
    sessionId,
    onSubmit,
    loader,
    onApply,
    onClose,
    title = "Switch Model",
    alwaysGlobal = false,
    sessionOnly = false,
    turnOnly = false,
    currentOverride = null,
    currentOverrideLabel,
  } = props;
  const standalone = !!loader && !!onApply;

  const [providers, setProviders] = useState<ModelOptionProvider[]>([]);
  const [currentModel, setCurrentModel] = useState("");
  const [reportedProvider, setCurrentProviderSlug] = useState("");
  // Older session receipts may contain only the model. Never guess when
  // several providers serve the same ID.
  const currentProviderSlug = useMemo(() => {
    if (reportedProvider || !currentModel) return reportedProvider;
    const matches = providers.filter(p => p.models?.includes(currentModel));
    return matches.length === 1 ? matches[0].slug : "";
  }, [providers, currentModel, reportedProvider]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedSlug, setSelectedSlug] = useState("");
  const [selectedModel, setSelectedModel] = useState("");
  const [query, setQuery] = useState("");
  const [persistGlobal, setPersistGlobal] = useState(alwaysGlobal);
  const [applying, setApplying] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [pendingConfirm, setPendingConfirm] =
    useState<PendingExpensiveConfirm | null>(null);
  const closedRef = useRef(false);

  const applyOptions = (r: ModelOptionsResponse) => {
    const next = r?.providers ?? [];
    setProviders(next);
    // Session authority wins for the header line when the caller knows what
    // the terminal actually runs (see currentOverride); the payload's
    // top-level model/provider is the global picker context.
    setCurrentModel(currentOverride?.model ?? String(r?.model ?? ""));
    setCurrentProviderSlug(
      currentOverride ? currentOverride.provider ?? "" : String(r?.provider ?? ""),
    );
    setSelectedSlug((prev) => {
      if (prev && next.some((p) => p.slug === prev)) return prev;
      const matches = currentOverride?.model && !currentOverride.provider
        ? next.filter(p => p.models?.includes(currentOverride.model)) : [];
      return (next.find((p) => p.slug === currentOverride?.provider) ??
        (matches.length === 1 ? matches[0] : undefined) ??
        next.find((p) => p.is_current) ?? next[0])?.slug ?? "";
    });
    setSelectedModel("");
  };

  const requestOptions = (refresh = false) =>
    standalone
      ? (loader as (options?: { refresh?: boolean }) => Promise<ModelOptionsResponse>)({
          refresh,
        })
      : (gw as GatewayClient).request<ModelOptionsResponse>(
          "model.options",
          {
            ...(sessionId ? { session_id: sessionId } : {}),
            ...(refresh ? { refresh: true } : {}),
            // Dashboard picker mirrors the TUI: full provider universe with
            // setup warnings. The backend now defaults to the configured
            // subset (#56974), so opt into unconfigured rows explicitly.
            include_unconfigured: true,
          },
        );

  const refreshOptions = () => {
    setError(null);
    setRefreshing(true);

    requestOptions(true)
      .then((r) => {
        if (closedRef.current) return;
        applyOptions(r);
      })
      .catch((e) => {
        if (closedRef.current) return;
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (closedRef.current) return;
        setRefreshing(false);
      });
  };

  // Load providers + models on open.
  useEffect(() => {
    closedRef.current = false;

    requestOptions()
      .then((r) => {
        if (closedRef.current) return;
        applyOptions(r);
      })
      .catch((e) => {
        if (closedRef.current) return;
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (closedRef.current) return;
        setLoading(false);
      });

    return () => {
      closedRef.current = true;
    };
    // Deliberately omit props from deps — stable for the dialog's lifetime.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The terminal grant can resolve after the options payload already set the
  // header line; re-assert the session authority whenever it arrives.
  useEffect(() => {
    if (currentOverride) {
      setCurrentModel(currentOverride.model);
      setCurrentProviderSlug(currentOverride.provider ?? "");
    }
  }, [currentOverride]);

  const dialogRef = useModalBehavior({
    open: true,
    onClose,
    initialFocusSelector: ".qmodel-picker__input",
  });

  const selectedProvider = useMemo(
    () => providers.find((p) => p.slug === selectedSlug) ?? null,
    [providers, selectedSlug],
  );

  const models = useMemo(
    () => selectedProvider?.models ?? [],
    [selectedProvider],
  );

  const trimmedQuery = query.trim();

  // Fuzzy-ranked providers: match on name + slug + the provider's model ids so
  // typing a model name surfaces its provider (preserves the prior behaviour
  // where a model match also revealed its provider).
  //
  // With no query, float providers that actually have models to the top
  // (stable within each group). A fresh install lists ~40 providers and only
  // a couple are configured — burying "OpenRouter · 37 models" under a wall
  // of "0 models" rows made the picker feel broken.
  const filteredProviders = useMemo(() => {
    const ranked = fuzzyRank(
      providers,
      trimmedQuery,
      (p) => `${p.name} ${p.slug} ${(p.models ?? []).join(" ")}`,
    ).map((r) => r.item);
    if (trimmedQuery) return ranked;
    const withModels = ranked.filter((p) => (p.models ?? []).length > 0);
    const withoutModels = ranked.filter((p) => (p.models ?? []).length === 0);
    return [...withModels, ...withoutModels];
  }, [providers, trimmedQuery]);

  // A query that matched the SELECTED provider by name/slug (not its models)
  // located that provider — it shouldn't also hide that provider's models
  // just because their ids don't share a substring with the provider name
  // (e.g. typing "aws" to find "AWS Build" then finding zero of its Claude
  // model ids contain "aws"). Fall back to an unfiltered model list in that
  // case; a query that also matches a model id keeps filtering normally.
  const queryMatchesSelectedProviderOnly = useMemo(
    () => queryMatchesProviderOnly(selectedProvider, models, trimmedQuery),
    [trimmedQuery, selectedProvider, models],
  );

  // Fuzzy-ranked models carrying the matched character positions so the model
  // list can highlight why each entry matched. modelSearchText adds aliases
  // for brand-less wire ids (e.g. Kimi Coding `k3` ↔ search "kimi").
  const filteredModels = useMemo(
    () =>
      fuzzyRank(
        models,
        queryMatchesSelectedProviderOnly ? "" : trimmedQuery,
        modelSearchText,
      ).map((r) => ({
        model: r.item,
        // Positions may land in alias suffixes — keep only in-id highlights.
        positions: r.positions.filter((i) => i >= 0 && i < r.item.length),
      })),
    [models, trimmedQuery, queryMatchesSelectedProviderOnly],
  );

  // Keep the draft across searches, but never let Switch apply a row the
  // operator cannot see in the filtered catalog.
  const canConfirm = !applying && !refreshing && !!selectedModel &&
    filteredProviders.some((provider) => provider.slug === selectedSlug) &&
    filteredModels.some(({ model }) => model === selectedModel);

  useLayoutEffect(() => {
    const panel = dialogRef.current;
    if (!panel || loading) return;
    // Scroll only the two lists. scrollIntoView would also move the page
    // under the dialog. Filtered results start at their highest-ranked row.
    for (const column of panel.querySelectorAll<HTMLElement>(
      ".qmodel-picker__provider-column, .qmodel-picker__model-column",
    )) {
      if (trimmedQuery) {
        column.scrollTop = 0;
        continue;
      }
      const row = column.querySelector<HTMLElement>(".is-active") ??
        column.querySelector(".qmodel-picker__current-tag")?.closest<HTMLElement>(".qsk-list-item");
      if (!row) {
        column.scrollTop = 0;
        continue;
      }
      const heading = column.querySelector<HTMLElement>(".qmodel-picker__column-heading");
      const top = heading?.offsetHeight ?? 0;
      const offset = row.getBoundingClientRect().top - column.getBoundingClientRect().top;
      if (offset < top || offset + row.offsetHeight > column.clientHeight) {
        column.scrollTop += offset - top;
      }
    }
  }, [dialogRef, loading, providers, selectedSlug, trimmedQuery, currentModel, currentProviderSlug]);

  const applySelection = async (
    confirmExpensiveModel = false,
    forced?: PendingExpensiveConfirm,
  ) => {
    const providerSlug = forced?.provider ?? selectedProvider?.slug ?? "";
    const model = forced?.model ?? selectedModel;
    const shouldPersistGlobal = forced?.persistGlobal ?? persistGlobal;

    if (!providerSlug || !model || applying) return;

    if (standalone && onApply) {
      setApplying(true);
      try {
        const result = await onApply({
          confirmExpensiveModel,
          provider: providerSlug,
          model,
          persistGlobal: shouldPersistGlobal,
        });
        if (result?.confirm_required) {
          setPendingConfirm({
            provider: providerSlug,
            model,
            persistGlobal: shouldPersistGlobal,
            message:
              result.confirm_message ||
              result.warning ||
              "This model has unusually high known pricing.",
          });
          return;
        }
        onClose();
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setApplying(false);
      }
    } else if (gw && sessionId) {
      setApplying(true);
      try {
        const global = shouldPersistGlobal ? " --global" : "";
        const result = await gw.request<ConfigSetResponse>("config.set", {
          confirm_expensive_model: confirmExpensiveModel,
          key: "model",
          session_id: sessionId,
          value: `${model} --provider ${providerSlug}${global}`,
        });
        if (result?.confirm_required) {
          setPendingConfirm({
            provider: providerSlug,
            model,
            persistGlobal: shouldPersistGlobal,
            message:
              result.confirm_message ||
              result.warning ||
              "This model has unusually high known pricing.",
          });
          return;
        }
        onClose();
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setApplying(false);
      }
    } else if (onSubmit) {
      const global = shouldPersistGlobal ? " --global" : "";
      onSubmit(`/model ${model} --provider ${providerSlug}${global}`);
      onClose();
    }
  };

  const confirm = () => {
    if (!canConfirm) return;
    void applySelection();
  };

  // Portal to document.body: the main dashboard column in App.tsx is
  // `relative z-2`, which creates a stacking context that traps fixed
  // descendants below the app sidebar (z-50). Without the portal this
  // modal's z-[100] is scoped to z-2 and the sidebar covers its left
  // edge — visible especially in the Large theme variants where the
  // larger root font widens the dialog into the sidebar's column. See
  // Toast.tsx for the same pattern.
  return createPortal(
    <div
      ref={dialogRef}
      className="qmodel-picker__backdrop fixed inset-0 z-[100] flex items-center justify-center p-4"
      onClick={(e) => e.target === e.currentTarget && onClose()}
      role="dialog"
      aria-modal="true"
      aria-labelledby="model-picker-title"
    >
      <div data-qm-panel="" className={cn(themedBody, "qmodel-picker relative flex max-h-[84vh] w-full max-w-4xl flex-col overflow-hidden")}>
        <Button
          variant="secondary"
          onClick={onClose}
          className="qmodel-picker__close absolute right-3 top-3 text-muted-foreground hover:text-foreground"
          aria-label="Close"
        >
          <X />
        </Button>

        <header className="qmodel-picker__header">
          <div className="qmodel-picker__identity">
            <span className="qmodel-picker__mark" aria-hidden="true">
              <span>Q</span><i />
            </span>
            <div className="min-w-0">
              <h2 id="model-picker-title" className="qmodel-picker__title">{title}</h2>
              <p className="qmodel-picker__eyebrow">Choose a provider and model</p>
            </div>
          </div>
          <p className="qmodel-picker__current">
            <span className="qmodel-picker__current-label">{currentOverride ? (currentOverrideLabel ?? "THIS CHAT") : "CURRENT MODEL"}</span>
            <span className="qmodel-picker__current-name" title={currentModel || undefined}>{currentModel || "(unknown)"}</span>
            {currentProviderSlug && <span className="qmodel-picker__provider-slug">{currentProviderSlug}</span>}
          </p>
        </header>

        <div className="qmodel-picker__search-row">
          <div className="qmodel-picker__search">
            <Search className="qmodel-picker__search-icon" aria-hidden="true" />
            <Input
              label="Filter providers and models"
              placeholder="Filter providers and models…"
              value={query}
              onChange={setQuery}
              className="qsk-field qmodel-picker__input"
            />
          </div>
        </div>

        <div className="qmodel-picker__body">
          <ProviderColumn
            loading={loading}
            error={error}
            providers={filteredProviders}
            total={providers.length}
            selectedSlug={selectedSlug}
            currentProviderOverride={currentOverride ? currentProviderSlug : undefined}
            query={trimmedQuery}
            onClose={onClose}
            onSelect={(slug) => {
              setSelectedSlug(slug);
              setSelectedModel("");
            }}
          />

          <ModelColumn
            provider={selectedProvider}
            models={filteredModels}
            allModels={models}
            selectedModel={selectedModel}
            currentModel={currentModel}
            currentProviderSlug={currentProviderSlug}
            onSelect={setSelectedModel}
            onConfirm={(m) => {
              setSelectedModel(m);
              void applySelection(false, {
                provider: selectedProvider?.slug ?? "",
                model: m,
                persistGlobal,
                message: "",
              });
            }}
          />
        </div>

        <footer className="qmodel-picker__footer">
          {alwaysGlobal || sessionOnly || turnOnly ? (
            <span className="qmodel-picker__save-note">
              {turnOnly ? "Applies to the next message." :
                sessionOnly ? "Applies to this session." : "Saves to config.yaml — applies to new sessions."}
            </span>
          ) : (
            <div className="qmodel-picker__persist">
              <Checkbox
                checked={persistGlobal}
                id="model-picker-persist-global"
                aria-label="Persist globally (otherwise this session only)"
                onChange={(checked) => setPersistGlobal(checked === true)}
              />

              <Label
                className="qmodel-picker__persist-label"
                htmlFor="model-picker-persist-global"
              >
                Persist globally (otherwise this session only)
              </Label>
            </div>
          )}

          <div className="qmodel-picker__actions">
            <Button
              variant="secondary"
              className="qmodel-picker__action qmodel-picker__action--refresh"
              onClick={refreshOptions}
              disabled={applying || loading || refreshing}
            >
              {refreshing ? <Spinner /> : <RefreshCw className="h-3.5 w-3.5" />}
              Refresh Models
            </Button>
            <Button variant="secondary" className="qmodel-picker__action" onClick={onClose} disabled={applying}>
              Cancel
            </Button>
            <Button className="qmodel-picker__action qmodel-picker__action--confirm" onClick={confirm} disabled={!canConfirm}>
              {applying ? <Spinner /> : "Switch"}
            </Button>
          </div>
        </footer>
      </div>
      <ConfirmDialog
        open={!!pendingConfirm}
        title="Confirm model change"
        description={pendingConfirm?.message}
        destructive
        confirmLabel="Switch model"
        cancelLabel="Cancel"
        loading={applying}
        onCancel={() => setPendingConfirm(null)}
        onConfirm={() => {
          const pending = pendingConfirm;
          if (!pending) return;
          setPendingConfirm(null);
          void applySelection(true, pending);
        }}
      />
    </div>,
    document.body,
  );
}

/* ------------------------------------------------------------------ */
/*  Provider column                                                    */
/* ------------------------------------------------------------------ */

/** Empty picker: no key and no OAuth login anywhere. Points at the two in-app fixes. */
export const NO_PROVIDERS_MESSAGE =
  "No model providers are set up yet. Add an API key under Keys or sign in to a provider under Models to see models here.";

function ProviderColumn({
  loading,
  error,
  providers,
  total,
  selectedSlug,
  currentProviderOverride,
  query,
  onSelect,
  onClose,
}: {
  loading: boolean;
  error: string | null;
  providers: ModelOptionProvider[];
  total: number;
  selectedSlug: string;
  currentProviderOverride?: string;
  query: string;
  onSelect(slug: string): void;
  /** The links below navigate away; the full-screen dialog must close or it keeps covering the target page. */
  onClose(): void;
}) {
  const navigate = useNavigate();
  return (
    <div className="qmodel-picker__provider-column">
      <div className="qmodel-picker__column-heading">
        <span>PROVIDERS</span>
        <span>{providers.length}<i>/</i>{total}</span>
      </div>
      {loading && (
        <div className="qmodel-picker__loading">
          <Spinner className="text-xs" /> loading…
        </div>
      )}

      {error && <div className="qmodel-picker__error">{error}</div>}

      {!loading && !error && providers.length === 0 && (
        <div className="qmodel-picker__empty">
          {query || total > 0 ? (
            "no matches"
          ) : (
            <div className="qmodel-picker__no-providers">
              <span>{NO_PROVIDERS_MESSAGE}</span>
              <div className="qmodel-picker__no-provider-links">
                <Button
                  variant="secondary"
                  onClick={() => {
                    onClose();
                    navigate("/env");
                  }}
                >
                  Open Keys
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => {
                    onClose();
                    navigate("/models");
                  }}
                >
                  Sign in to a provider
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {providers.map((p) => {
        const active = p.slug === selectedSlug;
        const current = currentProviderOverride === undefined
          ? p.is_current
          : p.slug === currentProviderOverride;
        return (
          <ListItem
            key={p.slug}
            active={active}
            onClick={() => onSelect(p.slug)}
            className={`qmodel-picker__provider-item items-start text-xs border-l-2 ${
              active ? "border-l-primary" : "border-l-transparent"
            }`}
          >
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="font-medium truncate">{p.name}</span>
                {current && <CurrentTag />}
              </div>
              <div className="text-xs text-text-secondary font-mono truncate">
                {p.slug} · {p.total_models ?? p.models?.length ?? 0} models
              </div>
            </div>
          </ListItem>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Model column                                                       */
/* ------------------------------------------------------------------ */

function ModelColumn({
  provider,
  models,
  allModels,
  selectedModel,
  currentModel,
  currentProviderSlug,
  onSelect,
  onConfirm,
}: {
  provider: ModelOptionProvider | null;
  models: { model: string; positions: number[] }[];
  allModels: string[];
  selectedModel: string;
  currentModel: string;
  currentProviderSlug: string;
  onSelect(model: string): void;
  onConfirm(model: string): void;
}) {
  if (!provider) {
    return (
      <div className="qmodel-picker__model-column">
        <div className="qmodel-picker__empty qmodel-picker__choose-provider">
          pick a provider →
        </div>
      </div>
    );
  }

  return (
    <div className="qmodel-picker__model-column">
      <div className="qmodel-picker__column-heading qmodel-picker__models-heading">
        <span>{provider.name}</span>
        <span>{allModels.length} MODELS</span>
      </div>
      {provider.warning && (
        <div className="qmodel-picker__error qmodel-picker__warning">
          {provider.warning}
        </div>
      )}

      {models.length === 0 ? (
        <div className="qmodel-picker__empty">
          {allModels.length
            ? "no models match your filter"
            : "no models listed for this provider"}
        </div>
      ) : (
        models.map(({ model: m, positions }) => {
          const active = m === selectedModel;
          const isCurrent =
            m === currentModel && provider.slug === currentProviderSlug;

          return (
            <ListItem
              key={m}
              active={active}
              onClick={() => onSelect(m)}
              onDoubleClick={() => onConfirm(m)}
              className={`qmodel-picker__model-item px-3 py-1.5 text-xs font-mono ${active ? "qmodel-picker__model-item--selected" : ""}`}
            >
              <Check
                className={`h-3 w-3 shrink-0 ${active ? "text-primary" : "text-transparent"}`}
              />
              <span className="flex-1 truncate">
                <HighlightedText text={m} positions={positions} />
              </span>
              {isCurrent && <CurrentTag />}
            </ListItem>
          );
        })
      )}
      {allModels.length > 0 && allModels.length <= 4 && !selectedModel && (
        <QuantumStateGraphic />
      )}
    </div>
  );
}

function CurrentTag() {
  return (
    <span className="qmodel-picker__current-tag text-display text-xs tracking-wider shrink-0">
      current
    </span>
  );
}

function QuantumStateGraphic() {
  return (
    <div className="qmodel-picker__state-graphic" aria-hidden="true">
      <svg viewBox="0 0 180 150" fill="none">
        <path className="qmodel-picker__circuit-wire" d="M8 35h158M8 75h158M8 115h158M38 35v40m42 0v40m42-80v80" />
        <rect className="qmodel-picker__circuit-gate" x="27" y="24" width="22" height="22" rx="4" />
        <rect className="qmodel-picker__circuit-gate" x="69" y="64" width="22" height="22" rx="4" />
        <rect className="qmodel-picker__circuit-gate" x="111" y="24" width="22" height="22" rx="4" />
        <path className="qmodel-picker__circuit-node" d="M34 35h8m-4-4v8M76 75h8m-4-4v8M118 35h8m-4-4v8" />
        <circle cx="122" cy="75" r="3.5" fill="var(--qmp-accent)" />
        <circle cx="122" cy="115" r="3.5" fill="var(--qmp-secondary)" />
        <path d="M122 78.5v33" stroke="var(--qmp-secondary)" strokeDasharray="2 3" />
        <text x="8" y="18">Q0</text><text x="8" y="58">Q1</text><text x="8" y="98">Q2</text>
        <text x="142" y="30">H</text><text x="142" y="70">RZ</text><text x="142" y="110">MEASURE</text>
      </svg>
      <span>Provider link ready · select an active model state</span>
    </div>
  );
}

/**
 * Render `text` with the characters at `positions` emphasised, so users can
 * see which characters their fuzzy query matched. Positions are indices into
 * `text`; out-of-range indices are ignored.
 */
function HighlightedText({
  text,
  positions,
}: {
  text: string;
  positions: number[];
}) {
  if (!positions.length) {
    return <>{text}</>;
  }

  const hit = new Set(positions);

  return (
    <>
      {Array.from(text).map((ch, i) =>
        hit.has(i) ? (
          <mark
            key={i}
            className="bg-transparent text-primary font-semibold underline underline-offset-2"
          >
            {ch}
          </mark>
        ) : (
          <span key={i}>{ch}</span>
        ),
      )}
    </>
  );
}
