// @vitest-environment jsdom
/**
 * /plugins — installed-plugins header parity:
 * - "Update all" is honest: disabled with the source-policy reason instead of a
 *   dead control that calls the gated remote route;
 * - the auto-update switch reads and persists the profile's real state through
 *   GET/PUT /api/dashboard/plugins/auto-update.
 */
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProfileContext } from "@/contexts/profile-context";
import "./sakuga-test-dom";
import { clickSakuga, waitForSakuga } from "@qubit/shared/sakuga";

const apiMocks = vi.hoisted(() => ({
  getPluginsHub: vi.fn(),
  getPluginCatalog: vi.fn(),
  getPluginCatalogDetail: vi.fn(),
  getMemoryProviderConfig: vi.fn(),
  getPluginAutoUpdate: vi.fn(),
  setPluginAutoUpdate: vi.fn(),
  installAgentPluginFromIndex: vi.fn(),
  installAgentPlugin: vi.fn(),
  reloadPlugins: vi.fn(),
  rescanPlugins: vi.fn(),
  enableAgentPlugin: vi.fn(),
  disableAgentPlugin: vi.fn(),
  removeAgentPlugin: vi.fn(),
  updateAgentPlugin: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: apiMocks };
});
vi.mock("@/plugins", () => ({ PluginSlot: () => null }));
vi.mock("@/contexts/usePageHeader", () => ({
  usePageHeader: () => ({ setAfterTitle: vi.fn(), setEnd: vi.fn() }),
}));

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) {
      throw new Error("waitFor: condition never became true");
    }
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

async function renderPage(profile = "work") {
  const [{ default: PluginsPage }, { I18nProvider }] = await Promise.all([
    import("./PluginsPage"),
    import("@/i18n"),
  ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  const ui: ReactNode = (
    <I18nProvider>
      <MemoryRouter initialEntries={["/plugins"]}>
        <ProfileContext.Provider
          value={{
            profile,
            currentProfile: "default",
            profiles: ["default", "work"],
            setProfile: () => {},
          }}
        >
          <PluginsPage />
        </ProfileContext.Provider>
      </MemoryRouter>
    </I18nProvider>
  );
  await act(async () => root.render(ui));
}

beforeEach(() => {
  Object.values(apiMocks).forEach((fn) => fn.mockReset());
  apiMocks.getPluginsHub.mockResolvedValue({
    plugins: [],
    orphan_dashboard_plugins: [],
    providers: {
      memory_provider: "",
      memory_options: [],
      context_engine: "compressor",
      context_options: [],
    },
    catalog_index: null,
  });
  apiMocks.getPluginCatalog.mockResolvedValue({
    ok: true,
    state: "OK",
    count: 0,
    counts: {},
    estop: false,
    remote: { state: "REFUSED", code: "BLOCKED_REMOTE_PLUGIN" },
    pinned_index: null,
    entries: [],
  });
  apiMocks.getPluginAutoUpdate.mockResolvedValue({
    ok: true,
    auto_apply: false,
    check_hours: 24,
  });
  apiMocks.setPluginAutoUpdate.mockResolvedValue({
    ok: true,
    auto_apply: true,
    check_hours: 24,
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("PluginsPage installed-plugins header", () => {
  it("renders an honest disabled Update all with the source-policy reason", async () => {
    await renderPage();
    await waitFor(
      () => container.querySelector('[data-testid="plugin-update-all"]') !== null,
    );
    const button = container.querySelector<HTMLElement>(
      '[data-testid="plugin-update-all"]',
    );
    expect(button?.textContent).toContain("Update all");
    expect(
      button?.hasAttribute("disabled") || (button as HTMLButtonElement)?.disabled,
    ).toBe(true);
    expect(button?.getAttribute("aria-describedby")).toBe("plugin-update-all-policy");
    const policy = container.querySelector('[data-testid="plugin-update-all-policy"]');
    expect(policy?.textContent).toContain("BLOCKED_REMOTE_SOURCE");
    expect(policy?.textContent).toContain("source policy");
  });

  it("loads and persists the profile auto-update switch through the real route", async () => {
    await renderPage("work");
    await waitFor(
      () => container.querySelector('[data-testid="plugin-auto-update"]') !== null,
    );
    expect(apiMocks.getPluginAutoUpdate).toHaveBeenCalledWith("work");
    const toggle = container.querySelector(
      '[data-testid="plugin-auto-update"] [role="switch"]',
    ) as HTMLElement;
    expect(toggle).toBeTruthy();
    await waitForSakuga(toggle);
    expect(toggle.getAttribute("aria-checked")).toBe("false");

    await act(async () => clickSakuga(toggle));
    await waitFor(() => apiMocks.setPluginAutoUpdate.mock.calls.length > 0);
    expect(apiMocks.setPluginAutoUpdate).toHaveBeenCalledWith(true, "work");
    await waitFor(() => toggle.getAttribute("aria-checked") === "true");
  });
});
