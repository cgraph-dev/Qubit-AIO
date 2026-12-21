// @vitest-environment jsdom
/**
 * /models drift A20 — the Qubit "USE AS" model-profile actions.
 *
 * The page must render one "Use as" action per REAL model profile from
 * `GET /api/terminal/profiles`, mark the active one with `aria-pressed`, and
 * route a click through the confirm-gated `PUT /api/terminal/profile`
 * (`setTerminalProfile`). This pins the real registry instead of the cosmetic
 * voice/brain `POST /api/profiles/active` write.
 */
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { clickSakuga, waitForSakuga } from "@qubit/shared/sakuga";

const apiMocks = vi.hoisted(() => ({
  getConfig: vi.fn(),
  getModelsAnalytics: vi.fn(),
  getAuxiliaryModels: vi.fn(),
  getMoaModels: vi.fn(),
  getTerminalProfiles: vi.fn(),
  getActiveTerminalProfile: vi.fn(),
  setTerminalProfile: vi.fn(),
  setModelAssignment: vi.fn(),
  saveMoaModels: vi.fn(),
  getModelOptions: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api: apiMocks }));
vi.mock("@/plugins", () => ({ PluginSlot: () => null }));

const PROFILE = (over: Record<string, unknown>) => ({
  id: "qubit-brain4",
  kind: "local",
  provider: "ollama",
  model: "qubit-brain4",
  locality: "local",
  enabled: true,
  default: true,
  context_tokens: 4096,
  min_context_tokens: 65536,
  meets_floor: false,
  code: "TERMINAL_CONTEXT_BELOW_MINIMUM",
  has_credential: false,
  ...over,
});

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

async function renderModelsPage(ui: ReactNode) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(ui));
}

async function renderModels() {
  const [{ default: ModelsPage }, { I18nProvider }, { PageHeaderProvider }] =
    await Promise.all([
      import("./ModelsPage"),
      import("@/i18n"),
      import("@/contexts/PageHeaderProvider"),
    ]);
  await renderModelsPage(
    <I18nProvider>
      <MemoryRouter initialEntries={["/models"]}>
        <PageHeaderProvider pluginTabs={[]}>
          <ModelsPage />
        </PageHeaderProvider>
      </MemoryRouter>
    </I18nProvider>,
  );
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getConfig.mockResolvedValue({});
  apiMocks.getModelsAnalytics.mockResolvedValue({
    models: [],
    totals: {
      distinct_models: 0,
      total_input: 0,
      total_output: 0,
      total_cache_read: 0,
      total_reasoning: 0,
      total_estimated_cost: 0,
      total_actual_cost: 0,
      total_sessions: 0,
      total_api_calls: 0,
    },
    period_days: 30,
  });
  apiMocks.getAuxiliaryModels.mockResolvedValue({
    tasks: [],
    main: { provider: "ollama", model: "qubit-brain4" },
  });
  apiMocks.getMoaModels.mockResolvedValue({
    default_preset: "none",
    active_preset: "none",
    presets: {},
    reference_models: [],
    aggregator: { provider: "", model: "", enabled: false },
    reference_temperature: 0,
    aggregator_temperature: 0,
    reference_timeout: null,
    degraded_reference_policy: "loud",
    enabled: false,
    detail: "MoA fan-out is not shipped",
  });
  apiMocks.getTerminalProfiles.mockResolvedValue([
    PROFILE({ id: "qubit-brain4", provider: "ollama", model: "qubit-brain4" }),
    PROFILE({
      id: "qubit-go",
      kind: "api",
      provider: "opencode-go",
      model: "deepseek-v4-flash",
      locality: "external",
      default: false,
      meets_floor: true,
      code: "OK",
      has_credential: true,
    }),
  ]);
  apiMocks.getActiveTerminalProfile.mockResolvedValue(
    PROFILE({ id: "qubit-brain4", provider: "ollama", model: "qubit-brain4" }),
  );
  apiMocks.setTerminalProfile.mockResolvedValue({
    ok: true,
    profile_id: "qubit-go",
    meets_floor: true,
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("ModelsPage USE AS actions (drift A20)", () => {
  it("renders one Use as action per model profile and marks the active profile", async () => {
    await renderModels();
    await vi.waitFor(() =>
      expect(
        container.querySelector(
          '[aria-label="Use qubit-brain4 as the active model profile"]',
        ),
      ).not.toBeNull(),
    );

    const active = container.querySelector<HTMLButtonElement>(
      '[aria-label="Use qubit-brain4 as the active model profile"]',
    );
    expect(active?.textContent).toContain("Use as");
    expect(active?.getAttribute("aria-pressed")).toBe("true");

    const other = container.querySelector<HTMLButtonElement>(
      '[aria-label="Use qubit-go as the active model profile"]',
    );
    expect(other).not.toBeNull();
    expect(other?.getAttribute("aria-pressed")).toBe("false");
  });

  it("activates a different model profile through the canonical registry", async () => {
    await renderModels();
    await vi.waitFor(() =>
      expect(
        container.querySelector(
          '[aria-label="Use qubit-go as the active model profile"]',
        ),
      ).not.toBeNull(),
    );

    await act(async () => {
      container
        .querySelector(
          '[aria-label="Use qubit-go as the active model profile"]',
        )!
        .dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });

    expect(apiMocks.setTerminalProfile).toHaveBeenCalledWith("qubit-go");
  });
});

describe("ModelsPage Mixture of Agents card", () => {
  it("renders the canonical MoA state and lets an editable empty card open Configure", async () => {
    await renderModels();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Mixture of Agents"),
    );
    await vi.waitFor(() =>
      expect(container.textContent).toContain("MoA fan-out is not shipped"),
    );

    const configureButtons = Array.from(
      container.querySelectorAll<HTMLButtonElement>("button, sakuga-button"),
    ).filter((button) => button.textContent?.trim() === "Configure");
    expect(configureButtons.some((button) => button.disabled)).toBe(false);
    expect(apiMocks.getMoaModels).toHaveBeenCalled();
  });

  it("renders real presets as an editable modal and saves through the API", async () => {
    const reference = {
      provider: "openrouter",
      model: "deepseek/deepseek-v4-pro",
    };
    const aggregator = {
      provider: "openrouter",
      model: "anthropic/claude-opus-4.8",
    };
    const config = {
      default_preset: "studio",
      active_preset: "",
      presets: {
        studio: {
          reference_models: [reference],
          aggregator,
          reference_temperature: null,
          aggregator_temperature: null,
          reference_timeout: null,
          degraded_reference_policy: "loud",
          enabled: true,
        },
      },
      reference_models: [reference],
      aggregator,
      reference_temperature: null,
      aggregator_temperature: null,
      reference_timeout: null,
      degraded_reference_policy: "loud",
      enabled: true,
      read_only: false,
      detail: "Live MoA presets from this profile's config.",
    };
    apiMocks.getMoaModels.mockResolvedValue(config);
    apiMocks.saveMoaModels.mockResolvedValue({
      ...config,
      ok: true,
      read_only: false,
    });
    await renderModels();
    await vi.waitFor(() =>
      expect(document.body.textContent).toContain("studio"),
    );
    const configure = document.body.querySelector<HTMLButtonElement>(
      '[aria-label="Configure Mixture of Agents"]',
    );
    expect(configure).toBeTruthy();
    expect((configure as HTMLElement).hasAttribute("disabled")).toBe(false);

    await act(async () => {
      configure!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    await vi.waitFor(() =>
      expect(document.body.textContent).toContain(
        "Configure Mixture of Agents presets",
      ),
    );
    const save = Array.from(
      document.body.querySelectorAll<HTMLButtonElement>("button, sakuga-button"),
    ).find((button) => button.textContent?.trim() === "Save");
    expect(save).toBeTruthy();
    expect((save as HTMLElement).hasAttribute("disabled")).toBe(false);

    await act(async () => {
      save!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    await vi.waitFor(() =>
      expect(apiMocks.saveMoaModels).toHaveBeenCalledWith(
        expect.objectContaining({ default_preset: "studio" }),
      ),
    );
  });

  it("renders read-only presets and opens a viewer with no Save", async () => {
    const reference = {
      provider: "openrouter",
      model: "deepseek/deepseek-v4-pro",
    };
    const aggregator = {
      provider: "openrouter",
      model: "anthropic/claude-opus-4.8",
    };
    apiMocks.getMoaModels.mockResolvedValue({
      default_preset: "studio",
      active_preset: "",
      presets: {
        studio: {
          reference_models: [reference],
          aggregator,
          reference_temperature: null,
          aggregator_temperature: null,
          reference_timeout: null,
          degraded_reference_policy: "loud",
          enabled: true,
        },
      },
      reference_models: [reference],
      aggregator,
      reference_temperature: null,
      aggregator_temperature: null,
      reference_timeout: null,
      degraded_reference_policy: "loud",
      enabled: true,
      read_only: true,
      detail: "Live MoA presets from this profile's config.",
    });
    await renderModels();
    await vi.waitFor(() =>
      expect(document.body.textContent).toContain("studio"),
    );
    expect(document.body.textContent).toContain("Read-only");

    const view = document.body.querySelector<HTMLButtonElement>(
      '[aria-label="View Mixture of Agents"]',
    );
    expect(view).toBeTruthy();
    expect((view as HTMLElement).hasAttribute("disabled")).toBe(false);

    await act(async () => {
      view!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    await vi.waitFor(() =>
      expect(document.body.textContent).toContain("Mixture of Agents presets"),
    );
    expect(document.body.textContent).toContain("qubit moa configure");
    const save = Array.from(
      document.body.querySelectorAll<HTMLButtonElement>("button, sakuga-button"),
    ).find((button) => button.textContent?.trim() === "Save");
    expect(save).toBeUndefined();
  });
});

describe("ModelsPage auxiliary tasks modal", () => {
  it("portals the modal to document.body above model cards and opens reset confirmation", async () => {
    await renderModels();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Auxiliary tasks"),
    );

    const configure = Array.from(
      container.querySelectorAll<HTMLElement>("button, sakuga-button"),
    ).find((button) => button.textContent?.trim() === "Configure");
    expect(configure).toBeTruthy();
    await waitForSakuga(configure!);
    await act(async () => clickSakuga(configure!));

    await vi.waitFor(() =>
      expect(document.querySelector("#aux-modal-title")).not.toBeNull(),
    );
    const heading = document.querySelector("#aux-modal-title")!;
    const dialog = heading.closest('[role="dialog"]') as HTMLElement;
    expect(dialog).toBeTruthy();
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(dialog.parentElement).toBe(document.body);

    const reset = Array.from(
      dialog.querySelectorAll<HTMLElement>("button, sakuga-button"),
    ).find((button) => button.textContent?.includes("Reset all to auto"));
    expect(reset).toBeTruthy();
    await waitForSakuga(reset!);
    await act(async () => clickSakuga(reset!));
    await vi.waitFor(() =>
      expect(document.querySelector("[data-confirm-backdrop]")).not.toBeNull(),
    );
    expect(document.body.textContent).toContain("Reset auxiliary models");
  });
});

describe("ModelsPage main-model picker authority", () => {
  it("shows the active profile rather than a stale options payload", async () => {
    apiMocks.getActiveTerminalProfile.mockResolvedValue(
      PROFILE({
        id: "opencode-go-deepseek-v4.1-flash",
        kind: "api",
        provider: "opencode-go",
        model: "deepseek-v4.1-flash",
        locality: "external",
        meets_floor: true,
        code: "OK",
        has_credential: true,
      }),
    );
    apiMocks.getModelOptions.mockResolvedValue({
      model: "muse-spark-1.3-contributor",
      provider: "opencode-go",
      providers: [
        {
          name: "OpenCode Go",
          slug: "opencode-go",
          models: ["deepseek-v4.1-flash"],
          is_current: true,
        },
      ],
    });

    await renderModels();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("deepseek-v4.1-flash"),
    );

    const change = Array.from(
      container.querySelectorAll<HTMLButtonElement>("button, sakuga-button"),
    ).find((button) => button.textContent?.trim() === "Change");
    expect(change).not.toBeUndefined();
    await act(async () => change!.click());

    await vi.waitFor(() =>
      expect(
        document.body.querySelector(".qmodel-picker__current-name")?.textContent,
      ).toBe("deepseek-v4.1-flash"),
    );
    expect(
      document.body.querySelector(".qmodel-picker__current-label")?.textContent,
    ).toBe("CURRENT MODEL");
  });

  it("renders one (unset) when no main model is known", async () => {
    apiMocks.getActiveTerminalProfile.mockResolvedValue(null);
    apiMocks.getAuxiliaryModels.mockResolvedValue({ tasks: [], main: null });

    await renderModels();
    await vi.waitFor(() => expect(container.textContent).toContain("Main model"));
    await vi.waitFor(() => {
      const count = (container.textContent?.match(/\(unset\)/g) ?? []).length;
      expect(count).toBe(1);
    });
  });
});
