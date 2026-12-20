// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import "../pages/sakuga-test-dom";
import { typeIntoSakuga } from "@qubit/shared/sakuga";
import { AllowlistInput, joinAllowlist, splitAllowlist } from "./AllowlistInput";

let root: Root | null = null;
let container: HTMLDivElement | null = null;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function mount(value: string, onChange = vi.fn()) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  act(() => {
    root!.render(
      <AllowlistInput id="allowed" label="Allowed users" value={value} onChange={onChange} />,
    );
  });
  return onChange;
}

function hosts(): HTMLElement[] {
  return [...container!.querySelectorAll<HTMLElement>("sakuga-input")];
}

function button(label: string): HTMLElement {
  const found = [...container!.querySelectorAll<HTMLElement>("button, sakuga-button")]
    .find((node) => node.textContent?.trim() === label);
  if (!found) throw new Error(`Missing button ${label}`);
  return found;
}

afterEach(() => {
  act(() => root?.unmount());
  container?.remove();
  root = null;
  container = null;
});

describe("AllowlistInput", () => {
  it("splits comma/newline values and joins unique trimmed entries", () => {
    expect(splitAllowlist(" 111, 222\n333 ,, ")).toEqual(["111", "222", "333"]);
    expect(joinAllowlist([" 111 ", "222", "111", ""])).toBe("111,222");
  });

  it("renders one input per saved entry and emits comma-separated updates", () => {
    const onChange = mount("111,222");
    expect(hosts()).toHaveLength(2);
    expect(hosts()[0].shadowRoot?.querySelector<HTMLInputElement>("input")?.value).toBe("111");
    expect(hosts()[1].shadowRoot?.querySelector<HTMLInputElement>("input")?.value).toBe("222");

    act(() => typeIntoSakuga(hosts()[0], "333"));
    expect(onChange).toHaveBeenLastCalledWith("333,222");
  });

  it("adds and removes rows while keeping a lone empty input", () => {
    const onChange = mount("111");
    act(() => button("Add another").click());
    expect(hosts()).toHaveLength(2);
    act(() => typeIntoSakuga(hosts()[1], "444"));
    expect(onChange).toHaveBeenLastCalledWith("111,444");

    const removeButtons = [...container!.querySelectorAll<HTMLElement>('[aria-label="Remove"]')];
    act(() => removeButtons[1].click());
    expect(hosts()).toHaveLength(1);
    expect(onChange).toHaveBeenLastCalledWith("111");
  });

  it("splits a pasted comma list into separate rows", () => {
    const onChange = mount("");
    act(() => typeIntoSakuga(hosts()[0], "123, 456,789"));
    expect(hosts()).toHaveLength(3);
    expect(onChange).toHaveBeenLastCalledWith("123,456,789");
  });
});
