// @vitest-environment jsdom
/**
 * Open Viking resources page: the four resource sections render with
 * their own orientation copy (Documentation, About, SDK & API,
 * Agent Integrations).
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import OpenVikingResourcesPage from "@/pages/OpenVikingResourcesPage";

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
    new Response(JSON.stringify({ connection: "local" }), { status: 200 }),
  ));
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => {
    root.unmount();
  });
  container.remove();
  vi.unstubAllGlobals();
});

describe("OpenVikingResourcesPage", () => {
  it("renders all four resource sections", async () => {
    await act(async () => {
      root.render(
        <MemoryRouter>
          <OpenVikingResourcesPage />
        </MemoryRouter>,
      );
    });
    for (const section of ["documentation", "about", "sdk-api", "agent-integrations"]) {
      expect(container.querySelector(`[data-testid="viking-resource-${section}"]`)).not.toBeNull();
    }
    expect(container.textContent).toContain("SDK & API");
    expect(container.textContent).toContain("Agent Integrations");
  });

  it("reports failed status reads, retries, and opens the local Context Store", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ code: "ENGINE_UNAVAILABLE", detail: "Engine offline" }), { status: 503 }),
    );

    function Location() {
      return <output>{useLocation().pathname}</output>;
    }
    await act(async () => {
      root.render(<MemoryRouter><OpenVikingResourcesPage /><Location /></MemoryRouter>);
    });
    expect(container.querySelector('[role="alert"]')?.textContent).toBe("Engine offline");

    const retry = container.querySelector<HTMLButtonElement>('[aria-label="Retry engine status"]');
    expect(retry).not.toBeNull();
    await act(async () => retry?.click());
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(container.querySelector('[aria-label="Engine status"]')?.textContent).toContain("connected");

    const docs = container.querySelector<HTMLElement>('[data-testid="viking-resource-documentation"] .settings-row__control > *');
    expect(docs).not.toBeNull();
    await act(async () => docs?.click());
    expect(container.querySelector("output")?.textContent).toBe("/open-viking/context-store");
  });
});
