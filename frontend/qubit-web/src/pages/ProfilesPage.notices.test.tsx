// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { typeIntoSakuga } from "@qubit/shared/sakuga";
import "./sakuga-test-dom";

const apiMocks = vi.hoisted(() => ({
  getProfiles: vi.fn(),
  getActiveProfile: vi.fn(),
  createProfile: vi.fn(),
  getModelOptions: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api: apiMocks }));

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

async function renderProfiles() {
  const [{ default: ProfilesPage }, { I18nProvider }, { PageHeaderProvider }, { ProfileContext }] =
    await Promise.all([
      import("./ProfilesPage"),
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
        <MemoryRouter initialEntries={["/profiles"]}>
          <PageHeaderProvider pluginTabs={[]}>
            <ProfileContext.Provider value={{ profile: "", currentProfile: "default", profiles: ["default"], setProfile: () => {} }}>
              <ProfilesPage />
            </ProfileContext.Provider>
          </PageHeaderProvider>
        </MemoryRouter>
      </I18nProvider>,
    );
  });
}

function findButton(scope: ParentNode, label: string) {
  const found = Array.from(scope.querySelectorAll<HTMLElement>("sakuga-button, button"))
    .find((el) => el.textContent?.trim() === label);
  if (!found) throw new Error(`missing button ${label}`);
  return found;
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getActiveProfile.mockResolvedValue({ active: "default", current: "default" });
  apiMocks.getModelOptions.mockResolvedValue({ providers: [] });
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("ProfilesPage notices and receipt", () => {
  it("renders unfinished delete notices from the profile list", async () => {
    const message = "Deletion of profile 'gone' did not finish: its files still remain. Finish it with `qubit agent profile delete gone`.";
    apiMocks.getProfiles.mockResolvedValue({
      profiles: [],
      unfinished_deletes: [{ name: "gone", path: "gone", message }],
    });
    await renderProfiles();
    await waitFor(() => container.textContent?.includes(message) === true);
    expect(container.textContent).toContain("Delete did not finish");
    expect(container.textContent).toContain("gone");
  });

  it("shows a creation receipt for warnings and dismisses it", async () => {
    const createdAt = {
      name: "warning-bot", path: "warning-bot", is_default: false, model: null, provider: null,
      has_env: false, skill_count: 0, gateway_running: false, description: "", description_auto: false,
      distribution_name: null, distribution_version: null, distribution_source: null, has_alias: false,
    };
    apiMocks.getProfiles.mockResolvedValue({ profiles: [createdAt] });
    apiMocks.createProfile.mockResolvedValue({
      ok: true, name: "warning-bot", path: "warning-bot", model_set: true,
      warnings: ["Subscription logins stay with default."],
    });
    await renderProfiles();
    await waitFor(() => container.querySelector('[data-dashboard-page-header]') !== null);
    const header = container.querySelector('[data-dashboard-page-header]')!;
    await act(async () => findButton(header, "Create").click());
    await waitFor(() => container.querySelector('[role="dialog"]') !== null);
    const input = container.querySelector<HTMLElement>("#profile-name");
    expect(input).not.toBeNull();
    await act(async () => {
      typeIntoSakuga(input, "warning-bot");
    });
    const dialog = container.querySelector('[role="dialog"]')!;
    await act(async () => findButton(dialog, "Create").click());
    await waitFor(() => container.textContent?.includes("Subscription logins stay with default.") === true);
    const receipt = container.querySelector('[role="status"]')!;
    expect(receipt.textContent).toContain("Created: warning-bot");
    const dismiss = receipt.querySelector<HTMLElement>('[aria-label="Dismiss"]');
    expect(dismiss).not.toBeNull();
    await act(async () => dismiss!.click());
    expect(container.textContent).not.toContain("Subscription logins stay with default.");
  });
});
