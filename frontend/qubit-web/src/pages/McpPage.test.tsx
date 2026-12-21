// @vitest-environment jsdom
/**
 * /mcp tool invocation — the server row's Invoke control must call the
 * canonical confirm-gated `POST /api/mcp/servers/{name}/invoke` with the
 * selected tool + JSON args, and render the real result/refusal.
 */
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { typeIntoSakuga } from "@qubit/shared/sakuga";

const apiMocks = vi.hoisted(() => ({
  getMcpServers: vi.fn(),
  getMcpCatalog: vi.fn(),
  setMcpServerEnabled: vi.fn(),
  invokeMcpTool: vi.fn(),
  getMcpServerResources: vi.fn(),
  getMcpServerPrompts: vi.fn(),
  getMcpServerResourceTemplates: vi.fn(),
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

async function renderPage() {
  const [{ default: McpPage }, { I18nProvider }] = await Promise.all([
    import("./McpPage"),
    import("@/i18n"),
  ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  const ui: ReactNode = (
    <I18nProvider>
      <MemoryRouter initialEntries={["/mcp"]}>
        <McpPage />
      </MemoryRouter>
    </I18nProvider>
  );
  await act(async () => root.render(ui));
}

function setNativeValue(
  el: HTMLElement,
  value: string,
) {
  if (el.tagName === "SAKUGA-INPUT") {
    typeIntoSakuga(el, value);
    return;
  }
  const target = el as HTMLInputElement | HTMLTextAreaElement;
  const proto =
    target instanceof HTMLTextAreaElement
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")?.set?.call(target, value);
  target.dispatchEvent(new Event("input", { bubbles: true }));
}

beforeEach(() => {
  Object.values(apiMocks).forEach((fn) => fn.mockReset());
  apiMocks.getMcpServers.mockResolvedValue({
    servers: [
      {
        name: "cgraph-graft",
        transport: "stdio",
        url: null,
        command: "node",
        args: ["graft.js"],
        env: {},
        auth: null,
        enabled: true,
        tools: null,
        capabilities: [],
        invocable: true,
        invocation_code: null,
      },
    ],
  });
  apiMocks.getMcpCatalog.mockResolvedValue({ entries: [], diagnostics: [] });
  apiMocks.invokeMcpTool.mockResolvedValue({
    ok: true,
    state: "OK",
    result: { hits: 1 },
  });
  apiMocks.getMcpServerResources.mockResolvedValue({
    ok: true,
    server: "cgraph-graft",
    capability: "resources",
    state: "OK",
    connected: true,
    code: "MCP_READ_OK",
    resources: [{ uri: "graft://code", name: "code", description: "code graph" }],
  });
  apiMocks.getMcpServerPrompts.mockResolvedValue({
    ok: false,
    server: "cgraph-graft",
    capability: "prompts",
    state: "OPERATOR_ONLY",
    connected: false,
    code: "MCP_NOT_CONNECTED",
    detail: "config-declared server records no runnable transport",
  });
  apiMocks.getMcpServerResourceTemplates.mockResolvedValue({
    ok: true,
    server: "cgraph-graft",
    capability: "resource-templates",
    state: "OK",
    connected: true,
    code: "MCP_READ_OK",
    resource_templates: [],
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("McpPage tool invocation", () => {
  it("invokes a tool with JSON args through the canonical route", async () => {
    await renderPage();
    await waitFor(() => apiMocks.getMcpServers.mock.calls.length > 0);
    await waitFor(
      () => container.querySelector('[aria-label="Invoke a tool"]') !== null,
    );

    await act(async () => {
      container
        .querySelector<HTMLElement>('[aria-label="Invoke a tool"]')
        ?.click();
    });

    const toolInput = await (async () => {
      await waitFor(() => container.querySelector("#invoke-tool") !== null);
      return container.querySelector<HTMLElement>("#invoke-tool")!;
    })();
    const argsInput = container.querySelector<HTMLTextAreaElement>("#invoke-args")!;

    await act(async () => {
      setNativeValue(toolInput, "graft_find_code");
      setNativeValue(argsInput, '{"query":"x"}');
    });

    const invokeButton = Array.from(
      container.querySelectorAll<HTMLElement>("button, sakuga-button"),
    ).find((b) => b.textContent?.trim() === "Invoke");
    expect(invokeButton).toBeTruthy();

    await act(async () => {
      invokeButton?.click();
    });

    await waitFor(() => apiMocks.invokeMcpTool.mock.calls.length > 0);
    expect(apiMocks.invokeMcpTool).toHaveBeenCalledWith(
      "cgraph-graft",
      "graft_find_code",
      { query: "x" },
      expect.any(Function),
      "current",
    );
  });

  it("expands Capabilities and renders the real drained lists + typed disposition", async () => {
    await renderPage();
    await waitFor(() => apiMocks.getMcpServers.mock.calls.length > 0);
    await waitFor(
      () => container.querySelector('[aria-label="Capabilities for cgraph-graft"]') !== null,
    );

    await act(async () => {
      container
        .querySelector<HTMLElement>('[aria-label="Capabilities for cgraph-graft"]')
        ?.click();
    });

    await waitFor(() => apiMocks.getMcpServerResources.mock.calls.length > 0);
    await waitFor(() => apiMocks.getMcpServerPrompts.mock.calls.length > 0);
    await waitFor(
      () => apiMocks.getMcpServerResourceTemplates.mock.calls.length > 0,
    );
    expect(apiMocks.getMcpServerResources).toHaveBeenCalledWith("cgraph-graft", "current");
    expect(apiMocks.getMcpServerPrompts).toHaveBeenCalledWith("cgraph-graft", "current");
    expect(apiMocks.getMcpServerResourceTemplates).toHaveBeenCalledWith(
      "cgraph-graft",
      "current",
    );

    // Real drained resource renders verbatim; the typed prompts disposition
    // renders with its code (never a fabricated empty list).
    await waitFor(() => container.textContent?.includes("graft://code") === true);
    expect(container.textContent).toContain("MCP_NOT_CONNECTED");
    expect(container.textContent).toContain("Resource templates");
  });

  it("renders a retryable typed error when a capability read rejects", async () => {
    apiMocks.getMcpServerResources.mockRejectedValueOnce(
      new Error("500: MCP_READ_FAILED: transport failed"),
    );
    await renderPage();
    await waitFor(() => apiMocks.getMcpServers.mock.calls.length > 0);
    await waitFor(
      () => container.querySelector('[aria-label="Capabilities for cgraph-graft"]') !== null,
    );

    await act(async () => {
      container
        .querySelector<HTMLElement>('[aria-label="Capabilities for cgraph-graft"]')
        ?.click();
    });

    await waitFor(
      () =>
        container.querySelector('[aria-label="Retry Resources for cgraph-graft"]') !==
        null,
    );
    expect(container.textContent).toContain("MCP_READ_FAILED");
  });
  it("shows a user-facing invocation label instead of the raw refusal code", async () => {
    apiMocks.getMcpServers.mockResolvedValue({
      servers: [
        {
          name: "airtable",
          transport: "http",
          url: "https://mcp.airtable.test/mcp",
          command: null,
          args: [],
          env: {},
          auth: "oauth",
          enabled: true,
          tools: null,
          capabilities: [],
          invocable: false,
          invocation_code: "MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED",
        },
      ],
    });

    await renderPage();
    await waitFor(() => container.textContent?.includes("airtable") === true);
    expect(container.textContent).toContain("operator approval required");
    expect(container.textContent).not.toContain(
      "MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED",
    );
    const badge = Array.from(container.querySelectorAll<HTMLElement>("[title]")).find(
      (node) => node.getAttribute("title") === "MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED",
    );
    expect(badge).toBeTruthy();

    const capabilities = container.querySelector<HTMLElement>(
      '[aria-label="Capabilities for airtable"]',
    );
    expect(capabilities).toBeTruthy();
    await act(async () => capabilities?.click());
    await waitFor(
      () => container.textContent?.includes("No tools declared") === true,
    );
    expect(container.textContent).toContain("operator approval required");
    expect(container.textContent).not.toContain(
      "MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED",
    );
  });

  it("refreshes canonical invocation state after toggling a server", async () => {
    apiMocks.getMcpServers
      .mockResolvedValueOnce({
        servers: [{
          name: "echo",
          transport: "stdio",
          url: null,
          command: "echo-mcp",
          args: [],
          env: {},
          auth: null,
          enabled: false,
          tools: null,
          capabilities: ["echo"],
          invocable: false,
          invocation_code: "MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED",
        }],
      })
      .mockResolvedValueOnce({
        servers: [{
          name: "echo",
          transport: "stdio",
          url: null,
          command: "echo-mcp",
          args: [],
          env: {},
          auth: null,
          enabled: true,
          tools: null,
          capabilities: ["echo"],
          invocable: true,
          invocation_code: "MCP_INVOCATION_READY",
        }],
      });
    apiMocks.setMcpServerEnabled.mockResolvedValue({
      ok: true, name: "echo", enabled: true,
    });

    await renderPage();
    await waitFor(() => apiMocks.getMcpServers.mock.calls.length === 1);
    await waitFor(() => container.querySelector('[aria-label="Enable"]') !== null);
    expect(
      container.querySelector<HTMLButtonElement>('[aria-label="Invoke a tool"]')
        ?.disabled,
    ).toBe(true);

    await act(async () => {
      container.querySelector<HTMLElement>('[aria-label="Enable"]')?.click();
    });
    await waitFor(() => apiMocks.setMcpServerEnabled.mock.calls.length === 1);
    await waitFor(() => apiMocks.getMcpServers.mock.calls.length === 2);
    await waitFor(
      () => container.querySelector<HTMLButtonElement>(
        '[aria-label="Invoke a tool"]')?.disabled === false,
    );
    expect(apiMocks.setMcpServerEnabled).toHaveBeenCalledWith(
      "echo", true, undefined, "current",
    );
  });

  it("shows a config edit and disables controls that cannot operate on the row", async () => {
    apiMocks.getMcpServers.mockResolvedValue({
      servers: [{
        name: "native-mcp",
        transport: "stdio",
        command: "fixture",
        args: [],
        enabled: false,
        editable: false,
        invocable: false,
        status: "config-changed",
        error: "The runtime configuration changed.",
      }],
    });

    await renderPage();
    await waitFor(() => container.textContent?.includes("The runtime configuration changed.") === true);
    for (const label of ["Delete", "Invoke a tool", "Test connection", "Capabilities for native-mcp"]) {
      const control = container.querySelector<HTMLButtonElement>(`[aria-label="${label}"]`);
      expect(control?.disabled, label).toBe(true);
    }
  });

});
