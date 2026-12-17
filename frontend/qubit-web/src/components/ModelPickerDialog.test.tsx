// @vitest-environment jsdom
/**
 * ModelPickerDialog — the empty-provider recovery path.
 *
 * With no key and no OAuth login anywhere the picker lists zero providers.
 * Upstream (and Qubit's own /env + /models pages, both real routes) offer the
 * two in-app fixes rather than a dead end. This pins the message, both
 * affordances, and the close-before-navigate contract (the dialog is a
 * full-screen portal and would otherwise keep covering the target page).
 */
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "../pages/sakuga-test-dom";

const navigate = vi.hoisted(() => vi.fn());

vi.mock("react-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router")>();
  return { ...actual, useNavigate: () => navigate };
});

vi.mock("@nous-research/ui/ui/components/button", () => ({
  Button: ({
    children,
    onClick,
    ...rest
  }: {
    children?: ReactNode;
    onClick?: () => void;
    "aria-label"?: string;
  }) => (
    <button type="button" onClick={onClick} aria-label={rest["aria-label"]}>
      {children}
    </button>
  ),
}));
vi.mock("@nous-research/ui/ui/components/checkbox", () => ({
  Checkbox: () => null,
}));
vi.mock("@nous-research/ui/ui/components/list-item", () => ({
  ListItem: ({ children }: { children?: ReactNode }) => <div>{children}</div>,
}));
vi.mock("@nous-research/ui/ui/components/spinner", () => ({
  Spinner: () => <span />,
}));
vi.mock("@nous-research/ui/ui/components/input", () => ({
  Input: (props: Record<string, unknown>) => <input {...props} />,
}));
vi.mock("@nous-research/ui/ui/components/label", () => ({
  Label: ({ children }: { children?: ReactNode }) => <label>{children}</label>,
}));
vi.mock("@/components/ConfirmDialog", () => ({
  ConfirmDialog: () => null,
}));

import { ModelPickerDialog, NO_PROVIDERS_MESSAGE } from "./ModelPickerDialog";

let container: HTMLDivElement;
let root: Root;
const onClose = vi.fn();

async function renderPicker(ui: ReactNode) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(ui));
}

beforeEach(() => {
  onClose.mockReset();
  navigate.mockReset();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
});

describe("ModelPickerDialog empty-provider recovery", () => {
  it("offers the two in-app fixes when no providers exist", async () => {
    await renderPicker(
      <ModelPickerDialog
        loader={async () => ({ providers: [] })}
        onApply={() => undefined}
        onClose={onClose}
      />,
    );

    await vi.waitFor(() =>
      expect(document.body.textContent).toContain(NO_PROVIDERS_MESSAGE),
    );
    const labels = Array.from(document.body.querySelectorAll("button, sakuga-button")).map(
      (b) => b.textContent,
    );
    expect(labels).toContain("Open Keys");
    expect(labels).toContain("Sign in to a provider");
  });

  it("closes the dialog then navigates to the target page", async () => {
    await renderPicker(
      <ModelPickerDialog
        loader={async () => ({ providers: [] })}
        onApply={() => undefined}
        onClose={onClose}
      />,
    );
    await vi.waitFor(() =>
      expect(document.body.textContent).toContain("Open Keys"),
    );

    const openKeys = Array.from(
      document.body.querySelectorAll("button, sakuga-button"),
    ).find((b) => b.textContent === "Open Keys") as HTMLElement;
    await act(async () => {
      openKeys.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });

    expect(onClose).toHaveBeenCalled();
    expect(navigate).toHaveBeenCalledWith("/env");
  });
});

describe("ModelPickerDialog current-model header", () => {
  const loader = async () => ({
    model: "muse-spark-1.3-contributor",
    provider: "opencode-go",
    providers: [
      {
        name: "OpenCode Go",
        slug: "opencode-go",
        models: ["deepseek-v4.1-flash", "muse-spark-1.3-contributor"],
        is_current: true,
      },
    ],
  });

  it("does not apply a hidden draft and restores it when the filter clears", async () => {
    const onApply = vi.fn();
    await renderPicker(
      <ModelPickerDialog loader={loader} onApply={onApply} onClose={onClose} />,
    );
    const field = document.querySelector(".qmodel-picker__input")!.shadowRoot!.querySelector("input")!;
    const select = document.querySelector<HTMLElement>(".qmodel-picker__model-item")!;
    const confirm = document.querySelector<HTMLElement>(".qmodel-picker__action--confirm")!;
    const filter = (value: string) => act(async () => {
      field.value = value;
      field.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    });
    await act(async () => select.click());
    expect(confirm.hasAttribute("disabled")).toBe(false);
    await filter("muse-spark");
    expect(document.querySelectorAll(".qmodel-picker__model-item")).toHaveLength(1);
    expect(confirm.hasAttribute("disabled")).toBe(true);
    await act(async () => confirm.click());
    expect(onApply).not.toHaveBeenCalled();
    await filter("");
    expect(confirm.hasAttribute("disabled")).toBe(false);
    await act(async () => confirm.click());
    expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ model: "deepseek-v4.1-flash" }));
  });

  it("labels an authority override as THIS CHAT by default", async () => {
    await renderPicker(
      <ModelPickerDialog
        loader={loader}
        currentOverride={{ provider: "opencode-go", model: "deepseek-v4.1-flash" }}
        onApply={() => undefined}
        onClose={onClose}
      />,
    );

    await vi.waitFor(() =>
      expect(
        document.body.querySelector(".qmodel-picker__current-name")?.textContent,
      ).toBe("deepseek-v4.1-flash"),
    );
    expect(
      document.body.querySelector(".qmodel-picker__current-label")?.textContent,
    ).toBe("THIS CHAT");
  });

  it("recovers a unique provider from a model-only session", async () => {
    await renderPicker(
      <ModelPickerDialog
        loader={async () => {
          const catalog = await loader();
          return { ...catalog, providers: [...catalog.providers,
            { name: "Strata", slug: "strata", models: ["local-qwen4"] }] };
        }}
        currentOverride={{ model: "local-qwen4" }}
        onApply={() => undefined}
        onClose={onClose}
      />,
    );
    await vi.waitFor(() => {
      expect(document.body.querySelector(".qmodel-picker__provider-slug")?.textContent).toBe("strata");
      expect(document.body.querySelector(".qmodel-picker__model-column")?.textContent).toContain("local-qwen4");
    });
  });

  it("marks the active chat provider when the catalog marks another provider current", async () => {
    await renderPicker(
      <ModelPickerDialog
        loader={async () => {
          const catalog = await loader();
          return {
            ...catalog,
            providers: [
              ...catalog.providers,
              { name: "Fixture", slug: "custom:fixture", models: [catalog.model], is_current: false },
            ],
          };
        }}
        currentOverride={{ provider: "custom:fixture", model: "muse-spark-1.3-contributor" }}
        onApply={() => undefined}
        onClose={onClose}
      />,
    );

    await vi.waitFor(() => {
      const marked = Array.from(document.body.querySelectorAll(
        ".qmodel-picker__provider-item .qmodel-picker__current-tag",
      ));
      expect(marked.map((tag) => tag.closest(".qmodel-picker__provider-item")?.textContent))
        .toEqual([expect.stringContaining("custom:fixture")]);
    });
  });

  it("uses an explicit override label for a global slot", async () => {
    await renderPicker(
      <ModelPickerDialog
        loader={loader}
        currentOverride={{ provider: "opencode-go", model: "deepseek-v4.1-flash" }}
        currentOverrideLabel="CURRENT MODEL"
        onApply={() => undefined}
        onClose={onClose}
      />,
    );

    await vi.waitFor(() =>
      expect(
        document.body.querySelector(".qmodel-picker__current-name")?.textContent,
      ).toBe("deepseek-v4.1-flash"),
    );
    expect(
      document.body.querySelector(".qmodel-picker__current-label")?.textContent,
    ).toBe("CURRENT MODEL");
  });
});
