// @vitest-environment jsdom
/**
 * Open Viking Agent Hub page: mocked-live bot sessions + skills render,
 * and a 404ing bridge row renders its panel honestly disabled with
 * reason (no unconfigured state — the local engine is always present).
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const vikingMocks = vi.hoisted(() => ({
  listVikingBotSessions: vi.fn(),
  listVikingSkills: vi.fn(),
}));

vi.mock("@/lib/ocFamilyVikingApi", () => ({
  listVikingBotSessions: vikingMocks.listVikingBotSessions,
  listVikingSkills: vikingMocks.listVikingSkills,
  isBridgeRowMissing: (e: unknown) =>
    e instanceof Error && (e.message.includes("404") || e.message.toLowerCase().includes("not found")),
  refusalOrError: (e: Error) => e.message,
  normalizeBotSessions: (p: unknown) => (p as { sessions: unknown[] }).sessions ?? [],
  normalizeVikingSkills: (p: unknown) => (p as { skills: unknown[] }).skills ?? [],
}));

import OpenVikingAgentHubPage from "@/pages/OpenVikingAgentHubPage";

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor: condition never became true");
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
  }
}

beforeEach(() => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => {
    root.unmount();
  });
  container.remove();
  vi.resetAllMocks();
});

describe("OpenVikingAgentHubPage", () => {
  it("renders mocked-live bot sessions and skills", async () => {
    vikingMocks.listVikingBotSessions.mockResolvedValue({
      sessions: [{ id: "s1", title: "evening chat", state: "open" }],
    });
    vikingMocks.listVikingSkills.mockResolvedValue({
      skills: [{ id: "sk1", title: "summarize", description: "condenses threads" }],
    });
    await act(async () => {
      root.render(
        <MemoryRouter>
          <OpenVikingAgentHubPage />
        </MemoryRouter>,
      );
    });
    await waitFor(() => container.textContent?.includes("evening chat") ?? false);
    expect(container.querySelector('[data-testid="viking-bot-sessions"]')).not.toBeNull();
    expect(container.textContent).toContain("summarize");
    expect(container.querySelector('[data-testid="viking-skills"]')).not.toBeNull();
  });

  it("retries a failed panel without reloading skills and opens the exact session", async () => {
    vikingMocks.listVikingBotSessions
      .mockRejectedValueOnce(new Error("bot sessions temporarily unavailable"))
      .mockResolvedValueOnce({ sessions: [{ id: "s1", title: "evening chat" }] });
    vikingMocks.listVikingSkills.mockResolvedValue({ skills: [{ id: "sk1", title: "summarize" }] });
    function Location() {
      const { pathname, search } = useLocation();
      return <output>{pathname}{search}</output>;
    }
    await act(async () => {
      root.render(<MemoryRouter><OpenVikingAgentHubPage /><Location /></MemoryRouter>);
    });
    await waitFor(() => container.querySelector('[role="alert"]') !== null);
    expect(container.textContent).toContain("summarize");
    const retry = container.querySelector<HTMLButtonElement>('[aria-label="Retry bot sessions"]');
    expect(retry).not.toBeNull();
    await act(async () => retry?.click());
    await waitFor(() => container.querySelector('[aria-label="Open session evening chat in Chat"]') !== null);
    expect(vikingMocks.listVikingSkills).toHaveBeenCalledTimes(1);
    const session = container.querySelector<HTMLButtonElement>('[aria-label="Open session evening chat in Chat"]');
    await act(async () => session?.click());
    expect(container.querySelector("output")?.textContent).toBe("/qubit-chat?resume=s1&profile=default");
  });

  it("renders honestly disabled panels when bridge rows 404", async () => {
    vikingMocks.listVikingBotSessions.mockRejectedValue(new Error("HTTP 404 not found"));
    vikingMocks.listVikingSkills.mockRejectedValue(new Error("HTTP 404 not found"));
    await act(async () => {
      root.render(
        <MemoryRouter>
          <OpenVikingAgentHubPage />
        </MemoryRouter>,
      );
    });
    await waitFor(() => container.querySelector('[data-testid="viking-sessions-unavailable"]') !== null);
    expect(container.querySelector('[data-testid="viking-skills-unavailable"]')).not.toBeNull();
    expect(container.textContent).not.toContain("SERVER_UNCONFIGURED");
  });
});
