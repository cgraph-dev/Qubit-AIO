// @vitest-environment jsdom
import { act, type ReactNode } from "react";
import "./sakuga-test-dom";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MessagingPlatform, MessagingPlatformsResponse } from "@/lib/api";

const apiMocks = vi.hoisted(() => ({
  getMessagingPlatforms: vi.fn(),
  getMessagingPlatformsSignature: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: apiMocks };
});

let root: Root;
let container: HTMLDivElement;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

const qqCard: MessagingPlatform = {
  id: "qqbot",
  name: "QQ Bot",
  description: "QQ Bot",
  docs_url: "",
  enabled: false,
  configured: false,
  gateway_running: true,
  state: "not_configured",
  error_code: null,
  error_message: null,
  updated_at: null,
  home_channel: null,
  env_vars: [],
};

function listing(signature: string, platforms: MessagingPlatform[]): MessagingPlatformsResponse {
  return {
    signature,
    env_path: "~/.qubit/.env",
    gateway_start_command: "qubit gateway start",
    platforms,
    available: [],
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  apiMocks.getMessagingPlatforms.mockReset();
  apiMocks.getMessagingPlatformsSignature.mockReset();
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
  vi.stubGlobal("matchMedia", () => ({
    addEventListener() {}, matches: false, media: "", removeEventListener() {},
  }));
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("ChannelsPage platform list signature poll", () => {
  it("shows a platform plugin installed in the background without a manual reload", async () => {
    apiMocks.getMessagingPlatforms.mockResolvedValue(listing("before", []));
    apiMocks.getMessagingPlatformsSignature.mockResolvedValue({ signature: "before" });
    const [{ default: ChannelsPage }, { I18nProvider }, { PageHeaderProvider }] =
      await Promise.all([
        import("./ChannelsPage"),
        import("@/i18n"),
        import("@/contexts/PageHeaderProvider"),
      ]);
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
    expect(container.textContent).not.toContain("QQ Bot");

    // Nothing moved: the poll does not rebuild the list.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });
    expect(apiMocks.getMessagingPlatformsSignature).toHaveBeenCalled();
    expect(apiMocks.getMessagingPlatforms).toHaveBeenCalledTimes(1);

    // The background default install lands the plugin: the list's signature moves.
    apiMocks.getMessagingPlatforms.mockResolvedValue(listing("after", [qqCard]));
    apiMocks.getMessagingPlatformsSignature.mockResolvedValue({ signature: "after" });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });

    expect(apiMocks.getMessagingPlatforms).toHaveBeenCalledTimes(2);
    expect(container.textContent).toContain("QQ Bot");
  });
});
