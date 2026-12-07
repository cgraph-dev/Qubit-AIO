// @vitest-environment jsdom
/**
 * /env drift A22 — the Qubit OAUTH/PROVIDERS/TOOLS/GATEWAY/SETTINGS/CUSTOM
 * KEYS tab family.
 *
 * Every section is structural (present even with an empty catalog) and each
 * header tab jumps to its card. This pins the six-tab surface, not a page
 * load.
 */
import { act, useState, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { ProfileContext } from "@/contexts/profile-context";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { typeIntoSakuga } from "@qubit/shared/sakuga";
import "./sakuga-test-dom";

const apiMocks = vi.hoisted(() => ({
  getEnvVars: vi.fn(),
  getOAuthProviders: vi.fn(),
  disconnectOAuthProvider: vi.fn(),
  setEnvVar: vi.fn(),
  deleteEnvVar: vi.fn(),
  revealEnvVar: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api: apiMocks }));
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

function TestProfile({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState("");
  return (
    <ProfileContext.Provider value={{
      profile, setProfile, currentProfile: "default", profiles: ["default", "work"],
    }}>
      <button onClick={() => setProfile("work")}>Use work profile</button>
      {children}
    </ProfileContext.Provider>
  );
}

async function renderEnv() {
  const [{ default: EnvPage }, { I18nProvider }, { PageHeaderProvider }] =
    await Promise.all([
      import("./EnvPage"),
      import("@/i18n"),
      import("@/contexts/PageHeaderProvider"),
    ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () =>
    root.render(
      <I18nProvider>
        <MemoryRouter initialEntries={["/env"]}>
          <PageHeaderProvider pluginTabs={[]}>
            <TestProfile><EnvPage /></TestProfile>
          </PageHeaderProvider>
        </MemoryRouter>
      </I18nProvider>,
    ),
  );
  await waitFor(() => Boolean(container.querySelector("#section-custom")));
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getEnvVars.mockResolvedValue({});
  apiMocks.getOAuthProviders.mockResolvedValue({ providers: [] });
  apiMocks.setEnvVar.mockResolvedValue({ ok: true });
  apiMocks.deleteEnvVar.mockResolvedValue({ ok: true });
  apiMocks.revealEnvVar.mockResolvedValue({ value: "" });
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
  vi.stubGlobal("matchMedia", () => ({ addEventListener() {}, matches: false, media: "", removeEventListener() {} }));
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("EnvPage tab family (drift A22)", () => {
  it("renders the six-section jump nav and every section card", async () => {
    await renderEnv();

    const nav = container.querySelector('nav[aria-label="Jump to section"]');
    expect(nav).not.toBeNull();
    const labels = Array.from(nav!.querySelectorAll<HTMLElement>("button, sakuga-button")).map((b) =>
      b.textContent?.trim(),
    );
    expect(labels).toEqual([
      "OAuth",
      "Providers",
      "Tools",
      "Gateway",
      "Settings",
      "Custom Keys",
    ]);

    for (const id of [
      "section-oauth",
      "section-providers",
      "section-tool",
      "section-messaging",
      "section-setting",
      "section-custom",
    ]) {
      expect(container.querySelector(`#${id}`)).not.toBeNull();
    }
  });

  it("reloads the key inventory when the management profile changes", async () => {
    const row = {
      is_set: true, redacted_value: null, description: "", custom: true,
      category: "custom", is_password: true, tools: [],
    };
    apiMocks.getEnvVars.mockImplementation(async (profile: string) =>
      profile === "work" ? { WORK_ONLY: row } : { DEFAULT_ONLY: row });
    await renderEnv();
    await waitFor(() => Boolean(container.textContent?.includes("DEFAULT_ONLY")));
    const switcher = Array.from(container.querySelectorAll("button"))
      .find((button) => button.textContent === "Use work profile")!;
    await act(async () => switcher.click());
    await waitFor(() => Boolean(container.textContent?.includes("WORK_ONLY")));
    expect(container.textContent).not.toContain("DEFAULT_ONLY");
    expect(apiMocks.getEnvVars.mock.calls).toEqual([["current", true], ["work", true]]);
  });

  it("shows the real is_set state and never a value", async () => {
    apiMocks.getEnvVars.mockResolvedValue({
      AUDIT_SET_KEY: {
        is_set: true,
        redacted_value: null,
        description: "set probe",
        category: "custom",
        is_password: true,
        tools: [],
      },
      AUDIT_UNSET_KEY: {
        is_set: false,
        redacted_value: null,
        description: "unset probe",
        category: "custom",
        is_password: true,
        tools: [],
      },
    });
    await renderEnv();

    await waitFor(() => container.textContent?.includes("AUDIT_SET_KEY") === true);
    expect(container.textContent).toContain("AUDIT_SET_KEY");
    expect(container.textContent).toContain("AUDIT_UNSET_KEY");
    // is_set=true renders the full row: the set-only Replace/Clear actions and
    // the redacted "---" (never a value). is_set=false keeps the "Set" action.
    expect(container.textContent).toContain("Replace");
    expect(container.textContent).toContain("Clear");
    expect(container.textContent).toContain("---");
    expect(container.textContent).toContain("Set");
  });

  it.each(["new", "claimed", "rotated"])("keeps the original revision across recovery refresh (%s key)", async (scenario) => {
    const stored = {
      is_set: true, redacted_value: null, description: "", custom: true,
      category: "custom", is_password: true, tools: [], revision: "first-revision",
    };
    const existing = { ...stored, revision: "draft-revision" };
    apiMocks.getEnvVars
      .mockResolvedValueOnce({
        AUDIT_SAVED_KEY: stored,
        ...(scenario === "rotated" ? { AUDIT_DRAFT_KEY: existing } : {}),
      })
      .mockRejectedValueOnce(new Error("Read-back unavailable"))
      .mockResolvedValue({
        AUDIT_SAVED_KEY: { ...stored, revision: "next-revision" },
        ...(scenario !== "new" ? { AUDIT_DRAFT_KEY: { ...stored, revision: "other-writer" } } : {}),
      });
    await renderEnv();
    const click = async (label: string, key?: string) => {
      const section = container.querySelector("#section-custom")!;
      const row = key ? Array.from(section.querySelectorAll("div.grid.gap-2.border"))
        .find((element) => element.textContent?.includes(key))! : section;
      const button = Array.from(row.querySelectorAll<HTMLElement>("sakuga-button, button"))
        .find((element) => element.textContent?.trim() === label)!;
      await act(async () => button.click());
    };
    const input = (label: string) => container.querySelector(`[aria-label="${label}"]`);

    await click("Replace", "AUDIT_SAVED_KEY");
    await act(async () => typeIntoSakuga(input("AUDIT_SAVED_KEY"), "fixture-replacement"));
    if (scenario === "rotated") await click("Replace", "AUDIT_DRAFT_KEY");
    else {
      await act(async () => typeIntoSakuga(input("Variable name"), "AUDIT_DRAFT_KEY"));
      await click("Add");
    }
    await act(async () => typeIntoSakuga(input("AUDIT_DRAFT_KEY"), "fixture-unsaved"));
    const savedRow = input("AUDIT_SAVED_KEY")!.parentElement!;
    const saveStored = Array.from(savedRow.querySelectorAll<HTMLElement>("sakuga-button, button"))
      .find((element) => element.textContent?.trim() === "Save")!;
    await act(async () => saveStored.click());
    await waitFor(() => apiMocks.getEnvVars.mock.calls.length === 3);
    expect(apiMocks.setEnvVar).toHaveBeenCalledWith("AUDIT_SAVED_KEY", "fixture-replacement", "current", "first-revision");
    expect(input("AUDIT_DRAFT_KEY")).not.toBeNull();
    if (scenario !== "new") apiMocks.setEnvVar.mockRejectedValueOnce(new Error("Key changed"));
    else apiMocks.getEnvVars.mockResolvedValueOnce({ AUDIT_DRAFT_KEY: stored });
    await click("Save");
    expect(apiMocks.setEnvVar).toHaveBeenLastCalledWith(
      "AUDIT_DRAFT_KEY", "fixture-unsaved", "current", scenario === "rotated" ? "draft-revision" : "",
    );
    expect(Boolean(input("AUDIT_DRAFT_KEY"))).toBe(scenario !== "new");
  });
});
