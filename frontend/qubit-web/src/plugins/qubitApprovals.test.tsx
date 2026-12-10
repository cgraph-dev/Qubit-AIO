// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import * as React from "react";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

const bundle = readFileSync(new NodeURL(
  "../../../qubit-app/plugins/qubit-approvals/qubit-approvals.js",
  import.meta.url,
), "utf8");

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const record = { id: "fixture-approval", capability: "config.save", summary: "Save fixture settings" };

let unmount: (() => Promise<void>) | undefined;

async function renderApprovals(surface: "page" | "banner", fetchJSON: ReturnType<typeof vi.fn>) {
  let Page: React.ComponentType = () => null;
  let Banner: React.ComponentType = () => null;
  const host = {
    __QUBIT_PLUGIN_SDK__: { React, hooks: React, fetchJSON },
    __QUBIT_PLUGINS__: {
      register: (_plugin: string, component: React.ComponentType) => { Page = component; },
      registerSlot: (_plugin: string, _slot: string, component: React.ComponentType) => { Banner = component; },
    },
  };
  new Function("window", bundle)(host);
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  unmount = async () => {
    await act(async () => root.unmount());
    container.remove();
  };
  await act(async () => root.render(React.createElement(surface === "page" ? Page : Banner)));
  return container;
}

afterEach(async () => {
  await unmount?.();
  unmount = undefined;
  vi.useRealTimers();
});

it("shows an empty queue only after a successful read and lets the operator retry", async () => {
  let rejectInitial!: (error: Error) => void;
  const first = new Promise((_resolve, reject) => { rejectInitial = reject; });
  const fetchJSON = vi.fn()
    .mockReturnValueOnce(first)
    .mockResolvedValueOnce({ approvals: [] });
  const container = await renderApprovals("page", fetchJSON);

  expect(container.querySelector('[role="status"]')?.textContent).toContain("Loading pending confirmations");
  expect(container.querySelector('[data-state="empty"]')).toBeNull();
  await act(async () => rejectInitial(new Error("Journal unavailable")));
  expect(container.querySelector('[role="alert"]')?.textContent).toContain("Journal unavailable");
  expect(container.querySelector('[data-state="empty"]')).toBeNull();
  const retry = [...container.querySelectorAll("button")].find((button) => button.textContent === "Retry approvals");
  await act(async () => retry!.click());

  expect(fetchJSON).toHaveBeenCalledTimes(2);
  expect(container.querySelector('[role="alert"]')).toBeNull();
  expect(container.querySelector('[data-state="empty"]')?.textContent).toBe("No pending confirmations.");
});

describe.each(["page", "banner"] as const)("Approvals %s", (surface) => {
  it("keeps cancellation available for an approval that requires the original form", async () => {
    const fetchJSON = vi.fn().mockResolvedValue({
      approvals: [{ ...record, confirm_in_form: true }],
    });
    const container = await renderApprovals(surface, fetchJSON);
    expect(container.textContent).toContain("Confirm in the original form");
    expect(container.querySelector('[aria-label="Confirm config.save"]')).toBeNull();
    expect(container.querySelector('[aria-label="Cancel config.save"]')).not.toBeNull();
  });

  it("does not restore a confirmed row from an earlier poll", async () => {
    vi.useFakeTimers();
    let finishPoll!: (snapshot: { approvals: typeof record[] }) => void;
    const slowPoll = new Promise<{ approvals: typeof record[] }>((resolve) => { finishPoll = resolve; });
    const fetchJSON = vi.fn()
      .mockResolvedValueOnce({ approvals: [record] })
      .mockReturnValueOnce(slowPoll)
      .mockResolvedValue({ approvals: [] })
      .mockImplementationOnce(() => Promise.resolve({ ok: true }));
    const container = await renderApprovals(surface, fetchJSON);

    await act(async () => { vi.advanceTimersByTime(5000); });
    expect(fetchJSON.mock.calls[1][0]).toBe("/api/ops/approvals");
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Confirm config.save"]')!.click());
    expect(fetchJSON.mock.calls[2][0]).toBe("/api/ops/confirm");
    expect(JSON.parse(fetchJSON.mock.calls[2][1].body)).toEqual({ confirmation_id: record.id });
    await act(async () => finishPoll({ approvals: [record] }));
    expect(container.textContent).not.toContain(record.summary);
  });

  it("keeps a settlement failure visible after the next successful poll", async () => {
    vi.useFakeTimers();
    const fetchJSON = vi.fn((url: string): Promise<{ approvals: (typeof record)[] }> => url.endsWith("/confirm")
      ? Promise.reject(new Error("Confirmation already settled"))
      : Promise.resolve({ approvals: [] }));
    fetchJSON.mockResolvedValueOnce({ approvals: [record] });
    const container = await renderApprovals(surface, fetchJSON);

    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Confirm config.save"]')!.click());
    await act(async () => { vi.advanceTimersByTime(5000); });
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("Confirmation already settled");
    expect(container.textContent).not.toContain(record.summary);
    await act(async () => container.querySelector<HTMLButtonElement>('[role="alert"] button')!.click());
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });

  it("keeps a newer snapshot after another tab has removed the approval", async () => {
    vi.useFakeTimers();
    let finishPoll!: (snapshot: { approvals: typeof record[] }) => void;
    const slowPoll = new Promise<{ approvals: typeof record[] }>((resolve) => { finishPoll = resolve; });
    const fetchJSON = vi.fn()
      .mockResolvedValueOnce({ approvals: [record] })
      .mockReturnValueOnce(slowPoll)
      .mockResolvedValue({ approvals: [] });
    const container = await renderApprovals(surface, fetchJSON);
    await act(async () => { vi.advanceTimersByTime(10000); });
    expect(container.textContent).not.toContain(record.summary);
    await act(async () => finishPoll({ approvals: [record] }));
    expect(container.textContent).not.toContain(record.summary);
  });
});
