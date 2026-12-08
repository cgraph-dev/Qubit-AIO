// @vitest-environment jsdom
/**
 * /qubit-scheduler — enabled-only cron toggle, TTS writes, power reads,
 * task cancel/retry, and the operator-owned rows disabled-with-reason.
 *
 * The API module is mocked; the suite asserts the page only ever calls the
 * manifest functions, labels the portal rows disambiguated from billing,
 * and never fetches a voice-edit path.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { typeIntoSakuga, waitForSakuga } from "@qubit/shared/sakuga";

const schedMocks = vi.hoisted(() => ({
  pauseCronJob: vi.fn(),
  resumeCronJob: vi.fn(),
  setTtsProvider: vi.fn(),
  enableTtsProfile: vi.fn(),
  disableTtsProfile: vi.fn(),
  setTtsPersona: vi.fn(),
  getSuspendPrepare: vi.fn(),
  getSuspendResume: vi.fn(),
  cancelTask: vi.fn(),
  retryTask: vi.fn(),
}));

vi.mock("@/lib/ocFamilyTalkApi", async (importOriginal) => {
  const orig = (await importOriginal()) as Record<string, unknown>;
  return {
    ...orig,
    setTtsProvider: schedMocks.setTtsProvider,
    enableTtsProfile: schedMocks.enableTtsProfile,
    disableTtsProfile: schedMocks.disableTtsProfile,
    setTtsPersona: schedMocks.setTtsPersona,
    getSuspendPrepare: schedMocks.getSuspendPrepare,
    getSuspendResume: schedMocks.getSuspendResume,
    cancelTask: schedMocks.cancelTask,
    retryTask: schedMocks.retryTask,
  };
});

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      pauseCronJob: schedMocks.pauseCronJob,
      resumeCronJob: schedMocks.resumeCronJob,
    },
  };
});

import SchedulerMediaPage from "@/pages/SchedulerMediaPage";

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function renderPage() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root!.render(
      <MemoryRouter initialEntries={["/qubit-scheduler"]}>
        <SchedulerMediaPage />
      </MemoryRouter>,
    );
  });
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
  });
}

const fetchSpy = vi.hoisted(() => vi.fn());

function armDefaults() {
  schedMocks.pauseCronJob.mockResolvedValue({ ok: true, enabled: false });
  schedMocks.resumeCronJob.mockResolvedValue({ ok: true, enabled: true });
  schedMocks.setTtsProvider.mockResolvedValue({ state: "OK", provider: "piper" });
  schedMocks.enableTtsProfile.mockResolvedValue({ state: "OK" });
  schedMocks.disableTtsProfile.mockResolvedValue({ state: "OK" });
  schedMocks.setTtsPersona.mockResolvedValue({ state: "OK" });
  schedMocks.getSuspendPrepare.mockResolvedValue({ state: "UNAVAILABLE", power: {} });
  schedMocks.getSuspendResume.mockResolvedValue({ state: "UNAVAILABLE", power: {} });
  schedMocks.cancelTask.mockResolvedValue({ state: "OK", cancelled: true });
  schedMocks.retryTask.mockResolvedValue({ state: "OK" });
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchSpy);
  fetchSpy.mockReset();
  for (const fn of Object.values(schedMocks)) fn.mockReset();
  armDefaults();
});

afterEach(() => {
  if (root) root.unmount();
  if (container) container.remove();
  root = null;
  container = null;
  vi.unstubAllGlobals();
});

function text(): string {
  return container!.textContent ?? "";
}

async function setInput(label: string, value: string) {
  const el = container!.querySelector(
    `[aria-label="${label}"]`,
  ) as HTMLElement | null;
  expect(el, `input ${label}`).not.toBeNull();
  await waitForSakuga(el);
  act(() => {
    typeIntoSakuga(el, value);
  });
}

function clickByLabel(label: string) {
  const el = container!.querySelector(
    `[aria-label="${label}"]`,
  ) as HTMLElement | null;
  expect(el, `control ${label}`).not.toBeNull();
  act(() => {
    el!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });
}

describe("SchedulerMediaPage", () => {
  it("reads power state on mount", async () => {
    renderPage();
    await flush();
    expect(schedMocks.getSuspendPrepare).toHaveBeenCalled();
    expect(schedMocks.getSuspendResume).toHaveBeenCalled();
  });

  it("passes the full Cron job ID and owning profile to the schedule toggle", async () => {
    renderPage();
    await flush();
    const apply = container!.querySelector(
      '[aria-label="Apply schedule enabled toggle"]',
    ) as HTMLButtonElement;
    expect(apply.disabled).toBe(true);
    await setInput("Schedule profile", "work");
    await setInput("Schedule job id", "7b0b1c2d3e4f");
    await flush();
    clickByLabel("Apply schedule enabled toggle");
    await flush();
    expect(schedMocks.resumeCronJob).toHaveBeenCalledExactlyOnceWith("7b0b1c2d3e4f", "work");
    expect(schedMocks.pauseCronJob).not.toHaveBeenCalled();
    expect(text()).toContain("cron.update settled");
  });

  it("sets the TTS provider and toggles a speech profile", async () => {
    renderPage();
    await flush();
    clickByLabel("Set TTS provider");
    await flush();
    expect(schedMocks.setTtsProvider).toHaveBeenCalledTimes(1);
    await setInput("Speech-out profile id", "main-voice");
    await flush();
    clickByLabel("Enable TTS profile");
    await flush();
    expect(schedMocks.enableTtsProfile).toHaveBeenCalledWith(
      "main-voice",
      expect.any(Function),
    );
  });

  it("reports a refused speech profile update without a success notice", async () => {
    schedMocks.disableTtsProfile.mockResolvedValue({
      state: "UNAVAILABLE", applied: false, detail: "The shipped speech profile is immutable.",
    });
    renderPage();
    await flush();
    await setInput("Speech-out profile id", "built-in");
    await flush();
    clickByLabel("Disable TTS profile");
    await flush();

    expect(text()).toContain("The shipped speech profile is immutable.");
    expect(text()).not.toContain("tts.disable settled");
  });

  it("cancels by receipt and retries by session", async () => {
    renderPage();
    await flush();
    await setInput("Cancel receipt id", "rcpt-1");
    await flush();
    clickByLabel("Cancel task");
    await flush();
    expect(schedMocks.cancelTask).toHaveBeenCalledWith(
      { receiptId: "rcpt-1", session: undefined },
      expect.any(Function),
    );
    expect(text()).toContain("tasks.cancel settled");
    await setInput("Retry session", "sess-9");
    await flush();
    clickByLabel("Retry task");
    await flush();
    expect(schedMocks.retryTask).toHaveBeenCalledWith(
      { receiptId: undefined, session: "sess-9" },
      expect.any(Function),
    );
    expect(text()).toContain("tasks.retry settled");
  });

  it.each([
    ["Cancel", { state: "UNAVAILABLE", cancelled: false, result: { detail: "No in-flight turn." } }, "No in-flight turn."],
    ["Retry", { state: "FAILED", result: { detail: "The last turn already has an assistant reply." } }, "The last turn already has an assistant reply."],
  ] as const)("shows the backend reason when %s has no effect", async (action, outcome, detail) => {
    const request = action === "Cancel" ? schedMocks.cancelTask : schedMocks.retryTask;
    request.mockResolvedValue(outcome);
    renderPage();
    await flush();
    await setInput(`${action} session`, "sess-9");
    clickByLabel(`${action} task`);
    await flush();

    expect(text()).toContain(detail);
    expect(text()).not.toContain(`tasks.${action.toLowerCase()} settled`);
  });

  it("labels portal rows disambiguated from billing and disables the rest", async () => {
    renderPage();
    await flush();
    const t = text();
    expect(t).toContain("Qubit Gateway Portal (proxy) — portal.list");
    expect(t).toContain("Not the billing portal on the System page.");
    for (const action of [
      "cron.scratch.get",
      "cron.scratch.set",
      "gateway.suspend.handoff",
      "taskSuggestions.create",
      "tasks.dismiss",
      "mentions.list",
      "mentions.dismiss",
    ]) {
      expect(t).toContain(action);
    }
    const refused = container!.querySelectorAll('[data-state="refused"]');
    expect(refused.length).toBeGreaterThanOrEqual(12);
  });

  it("mirrors the upstream scheduler layout: summary strip on top", async () => {
    renderPage();
    await flush();
    const summary = container!.querySelector('[aria-label="Scheduler summary"]');
    expect(summary, "scheduler summary strip").not.toBeNull();
    expect(summary!.textContent).toContain("Schedule");
    expect(summary!.textContent).toContain("Speech");
    expect(summary!.textContent).toContain("Power");
  });

  it("never fetches a voice-edit path", async () => {
    renderPage();
    await flush();
    for (const call of fetchSpy.mock.calls) {
      expect(String(call[0])).not.toMatch(/voice-edit|voice_edit/i);
    }
  });
});
