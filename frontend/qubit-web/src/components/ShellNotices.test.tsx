// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n";
import { ProfileContext } from "@/contexts/profile-context";
import { ShellNotices } from "./ShellNotices";

const apiMocks = vi.hoisted(() => ({
  getSharedMetricsConsent: vi.fn(),
  saveSharedMetricsConsent: vi.fn(),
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
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
  }
}

async function renderShell() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root.render(
      <I18nProvider>
        <ProfileContext.Provider value={{ profile: "", currentProfile: "default", profiles: ["default"], setProfile: () => {} }}>
          <ShellNotices status={null} />
        </ProfileContext.Provider>
      </I18nProvider>,
    );
  });
}

function banner() {
  return container.querySelector<HTMLElement>('[data-testid="shared-metrics-consent-banner"]');
}

function button(label: string) {
  const found = Array.from(container.querySelectorAll<HTMLElement>("sakuga-button, button"))
    .find((el) => el.textContent?.trim() === label || el.getAttribute("aria-label") === label);
  if (!found) throw new Error(`missing button ${label}`);
  return found;
}

beforeEach(() => {
  sessionStorage.clear();
  apiMocks.getSharedMetricsConsent.mockReset();
  apiMocks.saveSharedMetricsConsent.mockReset();
  apiMocks.getSharedMetricsConsent.mockResolvedValue({
    enabled: false, send: false, decided: false, managed: false,
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
});

describe("ShellNotices / SharedMetricsConsentBanner", () => {
  it("mounts the consent banner in the shell and saves Share counters", async () => {
    apiMocks.saveSharedMetricsConsent.mockResolvedValue({
      enabled: true, send: true, decided: true, managed: false,
    });
    await renderShell();
    await waitFor(() => Boolean(banner()));
    expect(banner()!.textContent).toContain("Help improve Qubit?");
    await act(async () => button("Share counters").click());
    expect(apiMocks.saveSharedMetricsConsent).toHaveBeenCalledWith({ enabled: true, send: true });
    await waitFor(() => !banner());
  });

  it("records Local only and No thanks as answered choices", async () => {
    apiMocks.saveSharedMetricsConsent.mockResolvedValue({
      enabled: true, send: false, decided: true, managed: false,
    });
    await renderShell();
    await waitFor(() => Boolean(banner()));
    await act(async () => button("Local only").click());
    expect(apiMocks.saveSharedMetricsConsent).toHaveBeenCalledWith({ enabled: true, send: false });
    await waitFor(() => !banner());

    await act(async () => root.unmount());
    container.remove();
    apiMocks.saveSharedMetricsConsent.mockReset();
    apiMocks.saveSharedMetricsConsent.mockResolvedValue({
      enabled: false, send: false, decided: true, managed: false,
    });
    await renderShell();
    await waitFor(() => Boolean(banner()));
    await act(async () => button("No thanks").click());
    expect(apiMocks.saveSharedMetricsConsent).toHaveBeenCalledWith({ enabled: false, send: false });
    await waitFor(() => !banner());
  });

  it("hides the offer when already decided/managed and dismisses for the browser session", async () => {
    apiMocks.getSharedMetricsConsent.mockResolvedValue({
      enabled: false, send: false, decided: true, managed: false,
    });
    await renderShell();
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(banner()).toBeNull();

    await act(async () => root.unmount());
    container.remove();
    apiMocks.getSharedMetricsConsent.mockResolvedValue({
      enabled: false, send: false, decided: false, managed: true,
    });
    await renderShell();
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(banner()).toBeNull();

    await act(async () => root.unmount());
    container.remove();
    apiMocks.getSharedMetricsConsent.mockResolvedValue({
      enabled: false, send: false, decided: false, managed: false,
    });
    await renderShell();
    await waitFor(() => Boolean(banner()));
    await act(async () => button("Dismiss").click());
    expect(sessionStorage.getItem("sharedMetricsOfferDismissed")).toBe("1");
    expect(banner()).toBeNull();
  });
});
