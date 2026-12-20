// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({
  getConfigDraft: vi.fn(),
  getSchema: vi.fn(),
  getDefaults: vi.fn(),
  getConfigIssues: vi.fn(),
  getStatus: vi.fn(),
  getBrowserDetected: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMocks,
  ConfirmRequiredError: class ConfirmRequiredError extends Error {},
}));
vi.mock("@/plugins", () => ({ PluginSlot: () => null }));

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor: condition never became true");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getConfigDraft.mockResolvedValue({ config: {}, field_versions: {}, missing_version: "" });
  apiMocks.getSchema.mockResolvedValue({ fields: {}, category_order: [] });
  apiMocks.getDefaults.mockResolvedValue({});
  apiMocks.getConfigIssues.mockResolvedValue({
    issues: [
      { severity: "error", message: "timezone 'Not/AZone' is invalid", hint: "Use an IANA zone name." },
    ],
  });
  apiMocks.getStatus.mockResolvedValue({ config_path: "config.yaml" });
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("ConfigPage issues", () => {
  it("renders read-only config validation issues from /api/config/issues", async () => {
    const [{ default: ConfigPage }, { I18nProvider }, { PageHeaderProvider }, { ProfileContext }] =
      await Promise.all([
        import("./ConfigPage"),
        import("@/i18n"),
        import("@/contexts/PageHeaderProvider"),
        import("@/contexts/profile-context"),
      ]);
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    await act(async () => {
      root.render(
        <I18nProvider>
          <MemoryRouter initialEntries={["/config"]}>
            <PageHeaderProvider pluginTabs={[]}>
              <ProfileContext.Provider value={{ profile: "", currentProfile: "default", profiles: ["default"], setProfile: () => {} }}>
                <ConfigPage />
              </ProfileContext.Provider>
            </PageHeaderProvider>
          </MemoryRouter>
        </I18nProvider>,
      );
    });
    await waitFor(() => container.querySelector('[data-testid="config-issues"]') !== null);
    const issues = container.querySelector('[data-testid="config-issues"]')!;
    expect(issues.textContent).toContain("Configuration issues");
    expect(issues.textContent).toContain("timezone 'Not/AZone' is invalid");
    expect(issues.textContent).toContain("Use an IANA zone name.");
  });
});
