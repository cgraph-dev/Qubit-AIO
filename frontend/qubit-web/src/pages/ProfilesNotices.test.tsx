// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n";
import { ActiveProfileBanner, UnfinishedDeletesNotice } from "./ProfilesNotices";
import { ProfileCreationReceipt } from "./ProfileCreationReceipt";

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function render(ui: React.ReactNode) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(<I18nProvider>{ui}</I18nProvider>));
}

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
});

describe("ProfilesNotices", () => {
  it("renders the active profile and current/active difference", async () => {
    await render(<ActiveProfileBanner info={{ active: "work", current: "default" }} label="Active profile" />);
    expect(container.textContent).toContain("Active profile: work");
    expect(container.textContent).toContain("(default)");
  });

  it("names unfinished deletes with their finish-or-keep remedy", async () => {
    const message = "Deletion of profile 'gone' did not finish. Finish it with `qubit agent profile delete gone`.";
    await render(<UnfinishedDeletesNotice items={[{ name: "gone", message }]} />);
    const status = container.querySelector('[role="status"]');
    expect(status?.textContent).toContain("Delete did not finish");
    expect(status?.textContent).toContain("gone");
    expect(status?.textContent).toContain(message);
  });
});

describe("ProfileCreationReceipt", () => {
  it("shows every warning message and dismisses explicitly", async () => {
    const onDismiss = vi.fn();
    await render(
      <ProfileCreationReceipt
        receipt={{ title: "Created: warning-bot", messages: ["Warning one", "Warning two"] }}
        onDismiss={onDismiss}
      />,
    );
    const status = container.querySelector('[role="status"]');
    expect(status?.textContent).toContain("Created: warning-bot");
    expect(status?.textContent).toContain("Warning one");
    expect(status?.textContent).toContain("Warning two");
    const dismiss = container.querySelector<HTMLElement>('[aria-label="Dismiss"]');
    expect(dismiss).not.toBeNull();
    await act(async () => dismiss!.click());
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
