// @vitest-environment jsdom
import { act, type ReactNode } from "react";
import "./sakuga-test-dom";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { typeIntoSakuga } from "@qubit/shared/sakuga";

const apiMocks = vi.hoisted(() => ({
  getMessagingPlatforms: vi.fn(),
  getMessagingPlatformsSignature: vi.fn(),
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

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: apiMocks };
});

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

function channel() {
  return {
    id: "slack",
    name: "Slack",
    description: "Run Qubit from Slack.",
    docs_url: "",
    enabled: false,
    configured: true,
    gateway_running: true,
    state: "disabled",
    error_code: null,
    error_message: null,
    updated_at: null,
    home_channel: null,
    whatsapp_setup: null,
    env_vars: [
      {
        key: "SLACK_BOT_TOKEN",
        required: true,
        is_set: true,
        redacted_value: null,
        description: "bot token",
        prompt: "Slack bot token",
        help: "",
        url: null,
        is_password: true,
        is_list: false,
        advanced: false,
      },
      {
        key: "SLACK_ALLOWED_USERS",
        required: false,
        is_set: true,
        redacted_value: null,
        description: "allowed users",
        prompt: "Allowed Slack users",
        help: "",
        url: null,
        is_password: false,
        is_list: true,
        value: "111,222",
        advanced: false,
      },
    ],
  };
}

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor timeout");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

function buttonByText(text: string): HTMLElement | null {
  return (
    [...container.querySelectorAll<HTMLElement>("button, sakuga-button")].find(
      (b) => b.textContent?.trim() === text,
    ) ?? null
  );
}

function allowlistHosts(): HTMLElement[] {
  const slot = container.querySelector<HTMLElement>('[data-slot="allowlist-input"]');
  return slot ? [...slot.querySelectorAll<HTMLElement>("sakuga-input")] : [];
}

async function renderChannels() {
  apiMocks.getMessagingPlatforms.mockResolvedValue({
    signature: "sig",
    env_path: "~/.qubit/.env",
    gateway_start_command: "qubit gateway start",
    platforms: [channel()],
    available: [],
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

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getMessagingPlatformsSignature.mockResolvedValue({ signature: "sig" });
  apiMocks.restartGateway.mockResolvedValue({ ok: true });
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

describe("ChannelsPage allowlist config", () => {
  it("prefills saved entries and saves the comma-separated allowlist", async () => {
    apiMocks.updateMessagingPlatform.mockResolvedValue({ ok: true, hot_served: true });
    await renderChannels();
    await act(async () => buttonByText("Configure")?.click());
    await waitFor(() => allowlistHosts().length === 2);

    expect(
      allowlistHosts()[0].shadowRoot?.querySelector<HTMLInputElement>("input")?.value,
    ).toBe("111");
    expect(
      allowlistHosts()[1].shadowRoot?.querySelector<HTMLInputElement>("input")?.value,
    ).toBe("222");

    await act(async () => typeIntoSakuga(allowlistHosts()[0], "333"));
    await act(async () => buttonByText("Add another")?.click());
    await waitFor(() => allowlistHosts().length === 3);
    await act(async () => typeIntoSakuga(allowlistHosts()[2], "444"));
    await act(async () => buttonByText("Save & enable")?.click());
    await waitFor(() => apiMocks.updateMessagingPlatform.mock.calls.length > 0);
    expect(apiMocks.updateMessagingPlatform).toHaveBeenCalledWith(
      "slack",
      { env: { SLACK_ALLOWED_USERS: "333,222,444" }, enabled: true },
      expect.any(Function),
    );
  });

  it("clears an emptied saved allowlist through clear_env", async () => {
    apiMocks.updateMessagingPlatform.mockResolvedValue({ ok: true, hot_served: true });
    await renderChannels();
    await act(async () => buttonByText("Configure")?.click());
    await waitFor(() => allowlistHosts().length === 2);
    await act(async () => typeIntoSakuga(allowlistHosts()[0], ""));
    await act(async () => typeIntoSakuga(allowlistHosts()[1], ""));
    await act(async () => buttonByText("Save & enable")?.click());
    await waitFor(() => apiMocks.updateMessagingPlatform.mock.calls.length > 0);
    expect(apiMocks.updateMessagingPlatform).toHaveBeenCalledWith(
      "slack",
      { env: {}, enabled: true, clear_env: ["SLACK_ALLOWED_USERS"] },
      expect.any(Function),
    );
  });
});
