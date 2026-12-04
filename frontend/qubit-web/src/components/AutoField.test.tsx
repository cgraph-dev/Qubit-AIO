// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import "../pages/sakuga-test-dom";
import { clickSakuga, waitForSakuga } from "@qubit/shared/sakuga";
import { AutoField } from "./AutoField";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("AutoField nested scalar persistence", () => {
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
