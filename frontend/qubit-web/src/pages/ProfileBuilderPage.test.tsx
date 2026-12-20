// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { typeIntoSakuga } from "@qubit/shared/sakuga";
import "./sakuga-test-dom";

const apiMocks = vi.hoisted(() => ({
  createProfile: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMocks,
  ConfirmRequiredError: class ConfirmRequiredError extends Error {},
}));

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function findButton(scope: ParentNode, label: string) {
  const found = Array.from(scope.querySelectorAll<HTMLElement>("sakuga-button, button"))
    .find((el) => el.textContent?.trim() === label);
  if (!found) throw new Error(`missing button ${label}`);
  return found;
}

beforeEach(() => {
  apiMocks.createProfile.mockReset();
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("ProfileBuilderPage creation receipt", () => {
  it("renders warnings in the receipt instead of leaving the builder", async () => {
    const [{ default: ProfileBuilderPage }, { I18nProvider }] = await Promise.all([
      import("./ProfileBuilderPage"),
      import("@/i18n"),
    ]);
    apiMocks.createProfile.mockResolvedValue({
      ok: true, name: "warn-bot", path: "warn-bot", warnings: ["MCP server could not be saved."],
    });
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    await act(async () => {
      root.render(
        <I18nProvider>
          <MemoryRouter initialEntries={["/profiles/new"]}>
            <ProfileBuilderPage />
          </MemoryRouter>
        </I18nProvider>,
      );
    });
    const nameInput = container.querySelector<HTMLElement>("#pb-name");
    expect(nameInput).not.toBeNull();
    await act(async () => typeIntoSakuga(nameInput, "warn-bot"));
    await act(async () => findButton(container, "5. Review").click());
    await act(async () => findButton(container, "Create profile").click());
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    const receipt = container.querySelector('[role="status"]')!;
    expect(receipt.textContent).toContain('Profile "warn-bot" created');
    expect(receipt.textContent).toContain("MCP server could not be saved.");
    expect(findButton(container, "View profiles")).toBeTruthy();
  });
});
