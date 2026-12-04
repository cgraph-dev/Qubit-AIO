// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import "../pages/sakuga-test-dom";
import { clickSakuga, sakugaValue, typeIntoSakuga, waitForSakuga } from "@qubit/shared/sakuga";
import { AutoField } from "./AutoField";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("AutoField nested scalar persistence", () => {
  it("keeps a typed comma while still emitting lists of trimmed values", async () => {
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    let emitted: unknown;
    function ListFixture() {
      const [value, setValue] = useState<unknown>(["first.md"]);
      return <>
        <AutoField schemaKey="fixture.files" schema={{ type: "list" }}
          value={value} onChange={(next) => { emitted = next; setValue(next); }} />
        <button onClick={() => setValue(["new.md"])}>Load new list</button>
      </>;
    }
    try {
      await act(async () => root.render(<ListFixture />));
      const field = host.querySelector("sakuga-input");
      await waitForSakuga(field);
      await act(async () => typeIntoSakuga(field, "first.md, "));
      expect(sakugaValue(field)).toBe("first.md, ");
      expect(emitted).toEqual(["first.md"]);
      await act(async () => typeIntoSakuga(field, `${sakugaValue(field)}second.md`));
      expect(emitted).toEqual(["first.md", "second.md"]);
      await act(async () => host.querySelector("button")!.click());
      expect(sakugaValue(field)).toBe("new.md");
    } finally {
      await act(async () => root.unmount());
      host.remove();
    }
  });

  it("keeps an empty select option distinct from a literal zero", async () => {
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const changes: unknown[] = [];
    try {
      await act(async () => root.render(
        <AutoField schemaKey="fixture.choice"
          schema={{ type: "select", options: ["", "0", "decline"] }} value="decline"
          onChange={(value) => changes.push(value)} />,
      ));
      const trigger = host.querySelector<HTMLButtonElement>('[role="combobox"]')!;
      for (const index of [1, 2]) {
        await act(async () => trigger.click());
        const radio = host.querySelector("sakuga-radio");
        await waitForSakuga(radio);
        await act(async () => clickSakuga(radio, `label:nth-of-type(${index}) input`));
      }
      expect(changes).toEqual(["", "0"]);
    } finally {
      await act(async () => root.unmount());
      host.remove();
    }
  });

  it("clears a nullable timeout to null while other number fields still clear to zero", async () => {
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const changes: unknown[] = [];
    try {
      await act(async () => root.render(<>
        <AutoField schemaKey="auxiliary.compression.no_progress_timeout"
          schema={{ type: "number", nullable: true }} value={95}
          onChange={(value) => changes.push(value)} />
        <AutoField schemaKey="logging.backup_count" schema={{ type: "number" }}
          value={5} onChange={(value) => changes.push(value)} />
      </>));
      for (const number of host.querySelectorAll('input[type="number"]')) {
        await act(async () => {
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(number, "");
          number.dispatchEvent(new Event("input", { bubbles: true }));
        });
      }
      expect(changes).toEqual([null, 0]);
    } finally {
      await act(async () => root.unmount());
      host.remove();
    }
  });

  it("serializes numeric and boolean edits without converting them to strings, and reloads them", async () => {
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    let record = { retries: 3, enabled: true, name: "007" };
    const render = async () => {
      await act(async () => root.render(
        <AutoField schemaKey="agent.options" schema={{}} value={record} onChange={(value) => { record = value as typeof record; }} />,
      ));
    };
    try {
      await render();
      const number = host.querySelector<HTMLInputElement>('input[type="number"]')!;
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(number, "7");
        number.dispatchEvent(new Event("input", { bubbles: true }));
      });
      expect(record.retries).toBe(7);
      await render();
      const toggle = host.querySelector('[role="switch"]');
      await waitForSakuga(toggle);
      await act(async () => clickSakuga(toggle, "input"));
      expect(record.enabled).toBe(false);
      // This is the actual JSON request/response boundary used by config PUT/GET.
      record = JSON.parse(JSON.stringify(record));
      expect(record).toEqual({ retries: 7, enabled: false, name: "007" });
      await render();
      expect(host.querySelector<HTMLInputElement>('input[type="number"]')!.value).toBe("7");
      expect(host.querySelector('[role="switch"]')!.getAttribute("aria-checked")).toBe("false");
    } finally {
      await act(async () => root.unmount());
      host.remove();
    }
  });
});
