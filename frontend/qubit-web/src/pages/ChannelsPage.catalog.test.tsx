// @vitest-environment jsdom
import { act, type ReactNode } from "react";
import "./sakuga-test-dom";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CatalogMessagingPlatform, MessagingPlatform } from "@/lib/api";

const apiMocks = vi.hoisted(() => ({
  getMessagingPlatforms: vi.fn(),
  getMessagingPlatformsSignature: vi.fn(),
  installMessagingCatalogPlatform: vi.fn(),
  updateMessagingPlatform: vi.fn(),
  testMessagingPlatform: vi.fn(),
  restartGateway: vi.fn(),
  startTelegramOnboarding: vi.fn(),
  getTelegramOnboardingStatus: vi.fn(),
  applyTelegramOnboarding: vi.fn(),
  cancelTelegramOnboarding: vi.fn(),
  startWhatsAppOnboarding: vi.fn(),
  getWhatsAppOnboardingStatus: vi.fn(),
  applyWhatsAppOnboarding: vi.fn(),
  cancelWhatsAppOnboarding: vi.fn(),
  getActionStatus: vi.fn(),
}));

vi.mock("@/lib/api", () => {
  class ConfirmRequiredError extends Error {}
  return { api: apiMocks, ConfirmRequiredError };
});

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

function row(overrides: Partial<CatalogMessagingPlatform> = {}): CatalogMessagingPlatform {
  return {
    name: "xchat",
    title: "X Chat",
    badge: "official",
    summary: "Talk to Qubit in X's encrypted DMs.",
    disclosure: "",
    blocked: "",
    blocked_reason: "",
    install_command: "qubit plugins install xchat",
    ...overrides,
  };
}

const xchatCard: MessagingPlatform = {
  id: "xchat",
  name: "X Chat",
  description: "X Chat gateway platform",
  docs_url: "",
  enabled: true,
  configured: false,
  gateway_running: true,
  state: "not_configured",
  error_code: null,
  error_message: null,
  updated_at: null,
  home_channel: null,
  env_vars: [
    {
      key: "XCHAT_TOKEN",
      required: true,
      is_set: false,
      redacted_value: null,
      description: "",
      prompt: "X Chat token",
      help: "",
      url: null,
      is_password: true,
      advanced: false,
    },
  ],
};

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor timeout");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

async function render(available: CatalogMessagingPlatform[], platforms: MessagingPlatform[] = []) {
  apiMocks.getMessagingPlatforms.mockResolvedValue({
    signature: "sig-1",
    env_path: "~/.qubit/.env",
    gateway_start_command: "qubit gateway start",
    platforms,
    available,
  });
  const [{ default: ChannelsPage }, { I18nProvider }, { PageHeaderProvider }] =
    await Promise.all([
      import("./ChannelsPage"),
      import("@/i18n"),
      import("@/contexts/PageHeaderProvider"),
    ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  const ui: ReactNode = (
    <I18nProvider>
      <MemoryRouter initialEntries={["/channels"]}>
        <PageHeaderProvider pluginTabs={[]}>
          <ChannelsPage />
        </PageHeaderProvider>
      </MemoryRouter>
    </I18nProvider>
  );
  await act(async () => root.render(ui));
  await waitFor(() => apiMocks.getMessagingPlatforms.mock.calls.length > 0);
}

function rowEl(name: string): HTMLElement {
  const found = container.querySelector<HTMLElement>(`[data-catalog-platform="${name}"]`);
  if (!found) throw new Error(`Missing catalog row ${name}`);
  return found;
}

function button(scope: ParentNode, label: string): HTMLElement | undefined {
  return [...scope.querySelectorAll<HTMLElement>("button, sakuga-button")]
    .find((b) => b.textContent?.trim() === label);
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getMessagingPlatformsSignature.mockResolvedValue({ signature: "sig-1" });
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
  vi.stubGlobal("matchMedia", () => ({
    addEventListener() {}, matches: false, media: "", removeEventListener() {},
  }));
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("ChannelsPage available catalog", () => {
  it("lists an available platform with badge, summary and disclosure", async () => {
    await render([row({ disclosure: "Messages pass through X servers." })]);
    await waitFor(() => container.querySelector('[data-catalog-platform="xchat"]') !== null);
    const el = rowEl("xchat");
    expect(container.textContent).toContain("Available to install");
    expect(el.textContent).toContain("X Chat");
    expect(el.textContent).toContain("Official");
    expect(el.textContent).toContain("Talk to Qubit in X's encrypted DMs.");
    expect(el.textContent).toContain("Disclosure: Messages pass through X servers.");
  });

  it("installs a platform and opens the new card's credential form", async () => {
    await render([row()]);
    await waitFor(() => container.querySelector('[data-catalog-platform="xchat"]') !== null);
    apiMocks.installMessagingCatalogPlatform.mockResolvedValue({
      ok: true, plugin_name: "xchat", platforms: ["xchat"], warnings: [],
    });
    apiMocks.getMessagingPlatforms.mockResolvedValue({
      signature: "sig-2",
      env_path: "~/.qubit/.env",
      gateway_start_command: "qubit gateway start",
      platforms: [xchatCard],
      available: [],
    });
    await act(async () => button(rowEl("xchat"), "Install")?.click());
    await waitFor(() => apiMocks.installMessagingCatalogPlatform.mock.calls.length > 0);
    expect(apiMocks.installMessagingCatalogPlatform).toHaveBeenCalledWith("xchat");
    await waitFor(() =>
      document.getElementById("channel-config-title")?.textContent === "Configure X Chat",
    );
    expect(document.querySelector<HTMLInputElement>("#field-XCHAT_TOKEN")?.type).toBe("password");
  });

  it("keeps a refusal on the row with the install command", async () => {
    await render([row({ name: "qqbot", title: "QQ Bot", badge: "verified" })]);
    await waitFor(() => container.querySelector('[data-catalog-platform="qqbot"]') !== null);
    apiMocks.installMessagingCatalogPlatform.mockResolvedValue({
      ok: false, error: "Clone failed", install_command: "qubit plugins install qqbot",
    });
    const el = rowEl("qqbot");
    expect(el.textContent).toContain("Verified");
    await act(async () => button(el, "Install")?.click());
    await waitFor(() => el.textContent?.includes("Clone failed") ?? false);
    expect(el.textContent).toContain("Run:");
    expect(el.textContent).toContain("qubit plugins install qqbot");
  });

  it("shows the command instead of an Install button when lazy installs are off", async () => {
    await render([
      row({
        blocked: "lazy_installs_off",
        blocked_reason: "security.allow_lazy_installs is off.",
        install_command: "qubit -p work plugins install xchat",
      }),
    ]);
    await waitFor(() => container.querySelector('[data-catalog-platform="xchat"]') !== null);
    const el = rowEl("xchat");
    expect(button(el, "Install")).toBeUndefined();
    expect(el.textContent).toContain("Automatic plugin installs are off (security.allow_lazy_installs).");
    expect(el.textContent).toContain("qubit -p work plugins install xchat");
  });
});
