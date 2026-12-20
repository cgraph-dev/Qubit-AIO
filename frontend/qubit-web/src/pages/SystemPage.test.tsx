// @vitest-environment jsdom
/**
 * /system e-stop — the dashboard's emergency-stop control must read and
 * mutate the ONE shared power latch (`/api/power`), never a legacy 404 path.
 *
 * This pins the control to the canonical endpoint: the badge reflects the
 * live `control.emergency_stop`, latching goes through a confirm dialog, and
 * resetting uses `action:"reset"`.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { typeIntoSakuga } from "@qubit/shared/sakuga";

function toastText(): string {
  return document.querySelector("sakuga-toast")?.shadowRoot?.textContent ?? "";
}
import "./sakuga-test-dom";

const apiMocks = vi.hoisted(() => ({
  getStatus: vi.fn(),
  getSystemStats: vi.fn(),
  getMemory: vi.fn(),
  getCredentialPool: vi.fn(),
  getCheckpoints: vi.fn(),
  getHooks: vi.fn(),
  getCurator: vi.fn(),
  getPortal: vi.fn(),
  checkQubitUpdate: vi.fn(),
  getGatewayStatus: vi.fn(),
  getPowerStatus: vi.fn(),
  powerAction: vi.fn(),
  startGateway: vi.fn(),
  stopGateway: vi.fn(),
  restartGateway: vi.fn(),
  getActionStatus: vi.fn(),
  runBackup: vi.fn(),
  runImport: vi.fn(),
}));

const ConfirmRequiredError = vi.hoisted(
  () =>
    class ConfirmRequiredError extends Error {
      readonly detail: string;
      readonly confirmationId: string;
      constructor(detail: string, confirmationId = "cid") {
        super(`CONFIRM_REQUIRED: ${detail}`);
        this.name = "ConfirmRequiredError";
        this.detail = detail;
        this.confirmationId = confirmationId;
      }
      settle() {
        return Promise.resolve({});
      }
    },
);

vi.mock("@/lib/api", () => ({
  api: apiMocks,
  ConfirmRequiredError,
  parsePolicyRefusal: () => null,
  policyRefusalMessage: () => "",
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

function powerStatus(emergency_stop: boolean, global_disable = false) {
  return {
    state: "OK",
    control: {
      state: "OK",
      emergency_stop,
      global_disable,
      persisted: true,
      max_concurrency: 4,
      active: 0,
    },
  };
}

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="sys-loc">{location.pathname}</span>;
}

async function renderSystem() {
  const [
    { default: SystemPage },
    { I18nProvider },
    { PageHeaderProvider },
  ] = await Promise.all([
    import("./SystemPage"),
    import("@/i18n"),
    import("@/contexts/PageHeaderProvider"),
  ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () =>
    root.render(
      <I18nProvider>
        <MemoryRouter initialEntries={["/system"]}>
          <PageHeaderProvider pluginTabs={[]}>
            <SystemPage />
          </PageHeaderProvider>
          <LocationProbe />
        </MemoryRouter>
      </I18nProvider>,
    ),
  );
  await waitFor(() => container.textContent!.includes("Power control"));
}

function inputByLabel(label: string): HTMLElement | null {
  return (
    [...container.querySelectorAll<HTMLElement>("sakuga-input")].find(
      (el) => (el as HTMLElement & { label?: string }).label === label,
    ) ?? null
  );
}

function buttonByText(text: string): HTMLButtonElement | null {
  // Confirm dialogs portal into document.body, outside `container`. Exact
  // match so "Emergency stop" does not also match the dialog's
  // "Latch emergency stop" action.
  const match = [
    ...document.querySelectorAll<HTMLButtonElement>("button, sakuga-button"),
  ].find((b) => b.textContent?.trim() === text);
  return match ?? null;
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getStatus.mockResolvedValue({
    can_update_qubit: false,
    active_sessions: 0,
  });
  apiMocks.getSystemStats.mockResolvedValue({ os: "linux", arch: "x64" });
  apiMocks.getMemory.mockResolvedValue({
    active: "",
    providers: [],
    builtin_files: { memory: 0, user: 0 },
  });
  apiMocks.getCredentialPool.mockResolvedValue({ providers: [] });
  apiMocks.getCheckpoints.mockResolvedValue({ sessions: [], total_bytes: 0 });
  apiMocks.getHooks.mockResolvedValue({ hooks: [], valid_events: [] });
  apiMocks.getCurator.mockResolvedValue({ enabled: false, paused: false });
  apiMocks.getPortal.mockResolvedValue({ logged_in: false, features: [] });
  apiMocks.checkQubitUpdate.mockRejectedValue(new Error("operator-owned"));
  apiMocks.getGatewayStatus.mockResolvedValue({ supervision: "" });
  apiMocks.getPowerStatus.mockResolvedValue(powerStatus(false));
  apiMocks.getActionStatus.mockReset();
  apiMocks.getActionStatus.mockResolvedValue({ name: "backup_create", running: false, exit_code: 0, lines: [] });
  apiMocks.runBackup.mockReset();
  apiMocks.runImport.mockReset();
  apiMocks.powerAction.mockResolvedValue({ state: "OK", health: "degraded" });
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
  vi.stubGlobal("matchMedia", () => ({
    addEventListener() {},
    matches: false,
    media: "",
    removeEventListener() {},
  }));
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("SystemPage gateway control confirmation", () => {
  it("routes a Restart through the shared confirmation round-trip", async () => {
    // Restart passes api.restartGateway a confirm callback. Invoking it is the
    // human decision; here the api mock calls it immediately to prove the
    // System page owns that round-trip (the old no-confirm POST staged a 409).
    apiMocks.restartGateway.mockImplementation(
      async (confirm?: (detail: string) => boolean | Promise<boolean>) => {
        expect(typeof confirm).toBe("function");
        const ok = await confirm!("gateway restart changes a service");
        expect(ok).toBe(true);
        return { ok: true, name: "gateway-restart", state: "RESTARTING" };
      },
    );
    await renderSystem();

    const restart = buttonByText("Restart");
    expect(restart).not.toBeNull();
    await act(async () => restart!.click());

    // The in-app ConfirmDialog (not window.confirm) collects the decision.
    await waitFor(() => Boolean(buttonByText("Restart gateway")));
    await act(async () => buttonByText("Restart gateway")!.click());

    await waitFor(() => apiMocks.restartGateway.mock.calls.length > 0);
    expect(apiMocks.restartGateway).toHaveBeenCalledTimes(1);
  });

  it("declining the confirmation does not claim success", async () => {
    let decision: boolean | null = null;
    apiMocks.restartGateway.mockImplementation(
      async (confirm?: (detail: string) => boolean | Promise<boolean>) => {
        decision = await confirm!("gateway restart changes a service");
        if (!decision) throw new Error("CONFIRM_REQUIRED");
        return { ok: true, name: "gateway-restart" };
      },
    );
    await renderSystem();

    await act(async () => buttonByText("Restart")!.click());
    await waitFor(() => Boolean(buttonByText("Cancel")));
    // Cancel is the dialog's dismiss action.
    const cancel = [
      ...document.querySelectorAll<HTMLButtonElement>("button, sakuga-button"),
    ].find((b) => b.textContent?.trim() === "Cancel");
    await act(async () => cancel!.click());

    await waitFor(() => decision !== null);
    expect(decision).toBe(false);
  });

  it("reports a declined confirmation as cancelled, not failed", async () => {
    apiMocks.restartGateway.mockImplementation(
      async (confirm?: (detail: string) => boolean | Promise<boolean>) => {
        await confirm!("gateway restart changes a service");
        throw new ConfirmRequiredError("gateway restart changes a service");
      },
    );
    await renderSystem();

    await act(async () => buttonByText("Restart")!.click());
    await waitFor(() => Boolean(buttonByText("Restart gateway")));
    await act(async () => buttonByText("Restart gateway")!.click());

    await waitFor(() => toastText().includes("cancelled"));
    expect(toastText()).not.toContain("Gateway restart failed");
  });
});

describe("SystemPage gateway control honesty", () => {
  it("disables Start (and enables Stop/Restart) while the gateway runs", async () => {
    apiMocks.getStatus.mockResolvedValue({
      can_update_qubit: false,
      active_sessions: 0,
      gateway_running: true,
      gateway_state: "OK",
      gateway_pid: 4242,
    });
    await renderSystem();

    await waitFor(() => buttonByText("Start") !== null);
    expect(buttonByText("Start")!.disabled).toBe(true);
    expect(buttonByText("Restart")!.disabled).toBe(false);
    expect(buttonByText("Stop")!.disabled).toBe(false);
  });

  it("disables Stop (and enables Start) while the gateway is stopped", async () => {
    apiMocks.getStatus.mockResolvedValue({
      can_update_qubit: false,
      active_sessions: 0,
      gateway_running: false,
      gateway_state: "inactive",
      gateway_pid: null,
    });
    await renderSystem();

    await waitFor(() => buttonByText("Start") !== null);
    expect(buttonByText("Start")!.disabled).toBe(false);
    expect(buttonByText("Stop")!.disabled).toBe(true);
  });

  it("stacks the gateway status above the controls on narrow screens", async () => {
    // At 390px the status line plus three buttons used to overflow the card
    // and reach past the viewport edge. The card content stacks below `sm`,
    // and the control group wraps instead of forcing a single clipped row.
    apiMocks.getStatus.mockResolvedValue({
      can_update_qubit: false,
      active_sessions: 0,
      gateway_running: true,
      gateway_state: "OK",
      gateway_pid: 4242,
    });
    await renderSystem();

    await waitFor(() => buttonByText("Start") !== null);
    const start = buttonByText("Start")!;
    const controls = start.parentElement!;
    const cardContent = controls.parentElement!;
    expect(controls.className).toContain("flex-wrap");
    expect(cardContent.className).toContain("flex-col");
    expect(cardContent.className).toContain("sm:flex-row");
    expect(cardContent.className).toContain("sm:items-center");
  });
});

describe("SystemPage emergency stop", () => {
  it.each(["transport", "degraded"])("shows unavailable for a %s power read failure", async (mode) => {
    if (mode === "transport") apiMocks.getPowerStatus.mockRejectedValue(new Error("Unavailable"));
    else apiMocks.getPowerStatus.mockResolvedValue({ state: "degraded" });
    await renderSystem();

    expect(container.textContent).toContain("Power status unavailable");
    expect(container.textContent).not.toContain("operational");
    expect(buttonByText("Emergency stop")).not.toBeNull();
    expect(buttonByText("Reset emergency stop")).toBeNull();
  });

  it("reads the live latch and latches through /api/power after confirmation", async () => {
    apiMocks.getPowerStatus
      .mockResolvedValueOnce(powerStatus(false))
      .mockResolvedValueOnce(powerStatus(true));
    await renderSystem();

    const estop = buttonByText("Emergency stop");
    expect(estop).not.toBeNull();

    await act(async () => estop!.click());
    await waitFor(() => Boolean(buttonByText("Latch emergency stop")));

    const confirmBtn = buttonByText("Latch emergency stop")!;
    await act(async () => confirmBtn.click());
    await waitFor(() =>
      apiMocks.powerAction.mock.calls.some((c) => c[0] === "emergency-stop"),
    );

    expect(apiMocks.powerAction).toHaveBeenCalledWith("emergency-stop");
  });

  it("offers reset (not latch) when the stop is already latched", async () => {
    apiMocks.getPowerStatus.mockResolvedValue(powerStatus(true));
    apiMocks.powerAction.mockResolvedValue({ state: "OK", health: "disabled" });
    await renderSystem();

    await waitFor(() => Boolean(buttonByText("Reset emergency stop")));
    expect(buttonByText("Emergency stop")).toBeNull();

    await act(async () => buttonByText("Reset emergency stop")!.click());
    await waitFor(() =>
      apiMocks.powerAction.mock.calls.some((c) => c[0] === "reset"),
    );
    expect(apiMocks.powerAction).toHaveBeenCalledWith("reset");
  });
});

describe("SystemPage global disable confirmation", () => {
  it("routes Global disable through the same confirm gate as the emergency stop", async () => {
    apiMocks.getPowerStatus
      .mockResolvedValueOnce(powerStatus(false, false))
      .mockResolvedValueOnce(powerStatus(false, true));
    await renderSystem();

    const disable = buttonByText("Global disable");
    expect(disable).not.toBeNull();
    await act(async () => disable!.click());

    // Nothing executes until the human confirms in the dialog.
    expect(apiMocks.powerAction).not.toHaveBeenCalled();
    await waitFor(() => Boolean(buttonByText("Globally disable")));
    await act(async () => buttonByText("Globally disable")!.click());

    await waitFor(() =>
      apiMocks.powerAction.mock.calls.some((c) => c[0] === "disable"),
    );
    expect(apiMocks.powerAction).toHaveBeenCalledWith("disable");
  });

  it("cancelling applies nothing (net-zero)", async () => {
    await renderSystem();

    await act(async () => buttonByText("Global disable")!.click());
    await waitFor(() => Boolean(buttonByText("Globally disable")));
    const cancel = [
      ...document.querySelectorAll<HTMLButtonElement>("button, sakuga-button"),
    ].find((b) => b.textContent?.trim() === "Cancel");
    await act(async () => cancel!.click());

    await waitFor(() => buttonByText("Globally disable") === null);
    expect(apiMocks.powerAction).not.toHaveBeenCalled();
  });
});

describe("SystemPage operations honesty", () => {
  it("leads Open console to the working /operations route without the dead modal", async () => {
    await renderSystem();
    const open = buttonByText("Open console");
    expect(open).not.toBeNull();
    await act(async () => open!.click());
    await waitFor(
      () =>
        container.querySelector('[data-testid="sys-loc"]')?.textContent ===
        "/operations",
    );
  });

  it("removes the dead backup download and upload restore controls", async () => {
    await renderSystem();
    expect(buttonByText("Download backup")).toBeNull();
    expect(buttonByText("Restore upload")).toBeNull();
    expect(document.querySelector('[data-testid="system-restore-input"]')).toBeNull();
    expect(buttonByText("Create backup")).not.toBeNull();
    expect(buttonByText("Restore path")).not.toBeNull();
    expect(container.textContent).toContain("IMPORT_REVIEW_REQUIRED");
    expect(container.textContent).toContain("never exposed for browser download");
  });

  it("creates a server-side backup path and restores that path through the confirm gate", async () => {
    apiMocks.runBackup.mockResolvedValue({
      ok: true,
      name: "backup_create",
      result: { path: "/state/portable-1.vbp", bytes: 1234 },
    });
    apiMocks.runImport.mockResolvedValue({ ok: true, name: "backup_restore" });
    await renderSystem();

    const pass = inputByLabel("Backup passphrase");
    expect(pass).not.toBeNull();
    await act(async () => typeIntoSakuga(pass, "secret-pass"));
    await act(async () => buttonByText("Create backup")!.click());
    await waitFor(() => apiMocks.runBackup.mock.calls.length > 0);
    expect(apiMocks.runBackup).toHaveBeenCalledWith("secret-pass");
    await waitFor(() => Boolean(container.textContent?.includes("portable-1.vbp")));
    expect(buttonByText("Download backup")).toBeNull();

    const path = inputByLabel("Restore from backups path");
    expect(path).not.toBeNull();
    await act(async () => typeIntoSakuga(path, "/state/portable-1.vbp"));
    await act(async () => buttonByText("Restore path")!.click());
    await waitFor(() => Boolean(buttonByText("Restore")));
    expect(apiMocks.runImport).not.toHaveBeenCalled();
    await act(async () => buttonByText("Restore")!.click());
    await waitFor(() => apiMocks.runImport.mock.calls.length > 0);
    expect(apiMocks.runImport).toHaveBeenCalledWith(
      "/state/portable-1.vbp",
      true,
      "secret-pass",
    );
  });

  it("shows a degraded update check accurately", async () => {
    apiMocks.getStatus.mockResolvedValue({
      can_update_qubit: true,
      active_sessions: 0,
    });
    apiMocks.checkQubitUpdate.mockResolvedValue({
      state: "DEGRADED",
      install_method: "git-checkout",
      current_version: "0.0.13",
      behind: null,
      update_available: false,
      can_apply: false,
      update_command: "git pull --ff-only",
      message: "the update source has no branch origin/production",
    });
    await renderSystem();
    await waitFor(() =>
      Boolean(
        container.textContent?.includes(
          "the update source has no branch origin/production",
        ),
      ),
    );
    expect(container.textContent).toContain("degraded");
    expect(container.textContent).not.toContain("latest");
  });
});
