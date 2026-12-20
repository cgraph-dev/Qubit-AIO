// @vitest-environment jsdom
import { act, type ReactNode } from "react";
import "./sakuga-test-dom";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { typeIntoSakuga } from "@qubit/shared/sakuga";

const apiMocks = vi.hoisted(() => ({
  getWebhooks: vi.fn(),
  createWebhook: vi.fn(),
  updateWebhook: vi.fn(),
  rotateWebhookSecret: vi.fn(),
  testWebhook: vi.fn(),
  retryWebhook: vi.fn(),
  getWebhookDeliveries: vi.fn(),
  deleteWebhook: vi.fn(),
  setWebhookEnabled: vi.fn(),
  enableWebhooks: vi.fn(),
  restartGateway: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: apiMocks };
});
vi.mock("@/plugins", () => ({ PluginSlot: () => null }));

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor timeout");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

async function renderPage() {
  const [{ default: WebhooksPage }, { I18nProvider }, { PageHeaderProvider }] =
    await Promise.all([
      import("./WebhooksPage"),
      import("@/i18n"),
      import("@/contexts/PageHeaderProvider"),
    ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  const ui: ReactNode = (
    <I18nProvider>
      <MemoryRouter initialEntries={["/webhooks"]}>
        <PageHeaderProvider pluginTabs={[]}>
          <WebhooksPage />
        </PageHeaderProvider>
      </MemoryRouter>
    </I18nProvider>
  );
  await act(async () => root.render(ui));
}

function buttonByText(text: string): HTMLButtonElement | null {
  return (
    [...document.querySelectorAll<HTMLButtonElement>("button, sakuga-button")].find(
      (b) => b.textContent?.trim() === text,
    ) ?? null
  );
}

function buttonByLabel(label: string): HTMLElement | null {
  return container.querySelector<HTMLElement>(`[aria-label="${label}"]`);
}

async function pickSignature(label: string) {
  const wrapper = document.getElementById("webhook-signature");
  const trigger = wrapper?.querySelector<HTMLElement>('[role="combobox"]');
  if (!trigger) throw new Error("Missing signature select");
  await act(async () => trigger.click());
  const radio = document.querySelector("sakuga-radio");
  const input = [...(radio?.shadowRoot?.querySelectorAll<HTMLInputElement>("input") ?? [])]
    .find((i) => i.closest("label")?.textContent?.includes(label));
  if (!input) throw new Error(`Missing signature option ${label}`);
  await act(async () => input.click());
}

async function fillRequired(name = "gh-hook") {
  for (const [id, value] of [
    ["webhook-name", name],
    ["webhook-url", "https://hooks.example.test/agent"],
    ["webhook-events", "task.completed"],
    ["webhook-secret-ref", "env:SIGNING_SECRET"],
  ] as const) {
    const input = document.getElementById(id);
    await act(async () => typeIntoSakuga(input, value));
  }
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getWebhooks.mockResolvedValue({
    enabled: true,
    base_url: "https://example.test",
    subscriptions: [
      {
        name: "hook",
        description: "",
        events: ["task.completed"],
        deliver: "log",
        deliver_only: false,
        prompt: "",
        skills: [],
        created_at: 1,
        url: "https://hooks.example.test/agent",
        secret_set: true,
        enabled: true,
        signature: "github",
      },
      {
        name: "legacy",
        description: "",
        events: ["task.completed"],
        deliver: "log",
        deliver_only: false,
        prompt: "",
        skills: [],
        created_at: 2,
        url: "https://hooks.example.test/legacy",
        secret_set: true,
        enabled: true,
        signature: null,
      },
    ],
  });
  apiMocks.createWebhook.mockResolvedValue({
    url: "https://hooks.example.test/agent",
    secret: "env:<reference>",
  });
  apiMocks.updateWebhook.mockResolvedValue({ subscription: { name: "hook" } });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("WebhooksPage signature scheme", () => {
  it("displays the stored pin and labels legacy records as unpinned", async () => {
    await renderPage();
    await waitFor(() => container.textContent?.includes("hook") === true);
    expect(container.textContent).toContain("signature: GitHub");
    expect(container.textContent).toContain("signature: Any scheme");
  });

  it("pins a new route to generic by default", async () => {
    await renderPage();
    await waitFor(() => apiMocks.getWebhooks.mock.calls.length > 0);
    await act(async () => buttonByText("New subscription")?.click());
    await waitFor(() => document.getElementById("webhook-name") !== null);
    await fillRequired("plain-hook");
    await act(async () => buttonByText("Create")?.click());
    await waitFor(() => apiMocks.createWebhook.mock.calls.length > 0);
    expect(apiMocks.createWebhook).toHaveBeenCalledWith(
      expect.objectContaining({ name: "plain-hook", signature: "generic" }),
      expect.any(Function),
    );
  });

  it("sends the picked signature scheme on create", async () => {
    await renderPage();
    await waitFor(() => apiMocks.getWebhooks.mock.calls.length > 0);
    await act(async () => buttonByText("New subscription")?.click());
    await waitFor(() => document.getElementById("webhook-name") !== null);
    await fillRequired("gh-hook");
    await pickSignature("GitHub");
    await act(async () => buttonByText("Create")?.click());
    await waitFor(() => apiMocks.createWebhook.mock.calls.length > 0);
    expect(apiMocks.createWebhook).toHaveBeenCalledWith(
      expect.objectContaining({ name: "gh-hook", signature: "github" }),
      expect.any(Function),
    );
  });

  it("updates the signature pin from the edit form", async () => {
    await renderPage();
    await waitFor(() => buttonByLabel("Edit subscription hook") !== null);
    await act(async () => buttonByLabel("Edit subscription hook")?.click());
    await waitFor(() => document.getElementById("webhook-signature") !== null);
    // Existing pin is shown in the selector; pick a new one.
    const trigger = document.querySelector(
      '#webhook-signature [role="combobox"]',
    );
    expect(trigger?.textContent).toContain("GitHub");
    await pickSignature("Linear");
    await act(async () => buttonByText("Save changes")?.click());
    await waitFor(() => apiMocks.updateWebhook.mock.calls.length > 0);
    expect(apiMocks.updateWebhook).toHaveBeenCalledWith(
      "hook",
      expect.objectContaining({ signature: "linear" }),
      1,
    );
  });
});
