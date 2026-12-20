// @vitest-environment jsdom
/**
 * /skills drift A21 — the category filter panel + live search.
 *
 * The page must render the All/Toolsets/Browse hub view switcher, a Categories
 * panel derived from the real skill payload, and the header search input that
 * narrows the list (and shows the typed empty state when nothing matches).
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { clickSakuga, typeIntoSakuga, waitForSakuga } from "@qubit/shared/sakuga";

const apiMocks = vi.hoisted(() => ({
  getSkills: vi.fn(),
  getToolsets: vi.fn(),
  toggleSkill: vi.fn(),
  getProfiles: vi.fn(),
  getActiveProfile: vi.fn(),
  getSkillHubSources: vi.fn(),
  updateSkillsFromHub: vi.fn(),
  getActionStatus: vi.fn(),
  installSkillFromHub: vi.fn(),
  searchSkillsHub: vi.fn(),
  previewSkillFromHub: vi.fn(),
  scanSkillFromHub: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMocks,
  ConfirmRequiredError: class ConfirmRequiredError extends Error {
    detail = "";
    confirmationId = "";
    get hasConfirmationId() {
      return false;
    }
  },
  setManagementProfile: vi.fn(),
  getManagementProfile: vi.fn(() => ""),
}));
vi.mock("@/plugins", () => ({ PluginSlot: () => null }));

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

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

async function setInputValue(input: Element | null, value: string) {
  if (!input) throw new Error("missing input");
  await waitForSakuga(input);
  typeIntoSakuga(input, value);
}

async function renderSkills() {
  const [
    { default: SkillsPage },
    { I18nProvider },
    { ProfileProvider },
    { PageHeaderProvider },
  ] = await Promise.all([
    import("./SkillsPage"),
    import("@/i18n"),
    import("@/contexts/ProfileProvider"),
    import("@/contexts/PageHeaderProvider"),
  ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () =>
    root.render(
      <I18nProvider>
        <MemoryRouter initialEntries={["/skills"]}>
          <ProfileProvider>
            <PageHeaderProvider pluginTabs={[]}>
              <SkillsPage />
            </PageHeaderProvider>
          </ProfileProvider>
        </MemoryRouter>
      </I18nProvider>,
    ),
  );
  await waitFor(() =>
    Boolean(container.querySelector('sakuga-input[placeholder="Search..."]')),
  );
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getSkills.mockResolvedValue([
    {
      name: "release-helper",
      description: "Cut release notes from the task journal.",
      category: "automation",
      enabled: true,
    },
  ]);
  apiMocks.getToolsets.mockResolvedValue([
    {
      name: "core",
      label: "Core",
      description: "Baseline tools",
      platform: "all",
      platform_label: "All",
      enabled: true,
      configured: true,
      tools: ["read_file"],
    },
  ]);
  apiMocks.toggleSkill.mockResolvedValue({ ok: true });
  apiMocks.getSkillHubSources.mockResolvedValue({
    sources: [
      {
        id: "qubit-local",
        label: "Qubit reviewed local manifests",
        available: true,
      },
    ],
    index_available: false,
    featured: [
      {
        name: "Featured Skill",
        description: "A locally reviewed skill",
        source: "clawhub",
        identifier: "featured-skill",
        trust_level: "trusted",
        repo: null,
        tags: [],
      },
    ],
    installed: {
      "clawhub/featured-skill": {
        name: "featured-skill",
        trust_level: "trusted",
        scan_verdict: "clean",
      },
    },
  });
  apiMocks.updateSkillsFromHub.mockResolvedValue({
    ok: true,
    state: "CURRENT",
    results: [
      {
        name: "local-tool",
        status: "current",
        detail: "local reviewed manifest; no remote update source",
      },
    ],
    skipped: [],
    current: 1,
    action_log: [
      "  = already current  local-tool  (local reviewed manifest; no remote update source)",
    ],
    detail:
      "1 installed local skill(s) already current; remote skill-hub fetches are refused by source policy.",
  });
  apiMocks.getActionStatus.mockResolvedValue({
    running: false,
    lines: [],
  });
  apiMocks.installSkillFromHub.mockResolvedValue({ ok: true });
  apiMocks.searchSkillsHub.mockResolvedValue({
    results: [],
    source_counts: {},
    timed_out: [],
    installed: {},
  });
  apiMocks.previewSkillFromHub.mockResolvedValue({
    name: "Featured Skill",
    description: "A locally reviewed skill",
    source: "clawhub",
    identifier: "featured-skill",
    trust_level: "trusted",
    repo: null,
    tags: [],
    skill_md: "# skill",
    files: ["SKILL.md"],
  });
  apiMocks.scanSkillFromHub.mockResolvedValue({
    name: "Featured Skill",
    identifier: "featured-skill",
    source: "clawhub",
    trust_level: "trusted",
    verdict: "safe",
    summary: "safe",
    policy: "allow",
    policy_reason: "allowed",
    findings: [],
    severity_counts: { critical: 0, high: 0, medium: 0, low: 0 },
  });
  apiMocks.getProfiles.mockResolvedValue({ profiles: [] });
  apiMocks.getActiveProfile.mockResolvedValue({ current: "default", active: "default" });
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 500 })));
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
  vi.stubGlobal("matchMedia", () => ({ addEventListener() {}, matches: false, media: "", removeEventListener() {} }));
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("SkillsPage filter panel (drift A21)", () => {
  it("renders the view switcher, category panel and search filter", async () => {
    await renderSkills();

    expect(container.textContent).toContain("Filters");
    expect(container.textContent).toContain("Categories");
    expect(container.textContent).toContain("All (1)");
    expect(container.textContent).toContain("Toolsets (1)");
    expect(container.textContent).toContain("Browse hub");
    expect(container.textContent).toContain("Automation");
    expect(container.querySelector('sakuga-input[placeholder="Search..."]')).not.toBeNull();
  });

  it("shows the typed empty state when the search matches nothing", async () => {
    await renderSkills();
    const search = container.querySelector(
      'sakuga-input[placeholder="Search..."]',
    );
    expect(search).not.toBeNull();

    await act(async () => setInputValue(search, "zzz-no-skill"));
    await waitFor(() =>
      container.textContent!.includes("No skills match your search or filter."),
    );
  });

  it("marks installed hub hits through the normalized lock id", async () => {
    await renderSkills();
    const browse = Array.from(
      container.querySelectorAll<HTMLElement>("sakuga-button, button"),
    ).find((node) => node.textContent?.includes("Browse hub"));
    expect(browse).toBeTruthy();
    await waitForSakuga(browse!);
    await act(async () => clickSakuga(browse!));

    await waitFor(() => apiMocks.getSkillHubSources.mock.calls.length > 0);
    await waitFor(() =>
      container.textContent?.includes("Featured Skill") === true,
    );
    expect(container.textContent).toContain("Installed");
  });

  it("runs local Update all through the hub route and shows the action log", async () => {
    await renderSkills();
    const browse = Array.from(
      container.querySelectorAll<HTMLElement>("sakuga-button, button"),
    ).find((node) => node.textContent?.includes("Browse hub"));
    expect(browse).toBeTruthy();
    await waitForSakuga(browse!);
    await act(async () => clickSakuga(browse!));

    await waitFor(() =>
      container.textContent?.includes("Featured Skill") === true,
    );
    const updateAll = Array.from(
      container.querySelectorAll<HTMLElement>("sakuga-button, button"),
    ).find((node) => node.textContent?.trim() === "Update all");
    expect(updateAll).toBeTruthy();
    await waitForSakuga(updateAll!);
    await act(async () => clickSakuga(updateAll!));

    await waitFor(() => apiMocks.updateSkillsFromHub.mock.calls.length > 0);
    expect(apiMocks.updateSkillsFromHub).toHaveBeenCalledWith("current");
    await waitFor(
      () => container.querySelector('[data-testid="skill-action-log"]') !== null,
    );
    const log = container.querySelector('[data-testid="skill-action-log"]');
    expect(log?.textContent).toContain("skills-update");
    expect(log?.textContent).toContain("already current");
    expect(log?.textContent).toContain("remote skill-hub fetches are refused");
  });
});
