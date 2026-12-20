import { describe, expect, it } from "vitest";

import {
  createLearnHandoffController,
  formatLearnCommand,
  hasLearnSeedState,
  isUserInitiatedTerminalInput,
  normalizeLearnSeed,
  readLearnSeedFromState,
  stripLearnSeedFromState,
} from "./learn-handoff";

describe("learn handoff helpers", () => {
  it("normalizes and formats a single-line /learn command", () => {
    expect(normalizeLearnSeed("TypeScript refactor workflow")).toBe(
      "TypeScript refactor workflow",
    );
    expect(normalizeLearnSeed("notes\r/exit\nnext\u0007")).toBe(
      "notes /exit next",
    );
    expect(normalizeLearnSeed("before \u001b]52;c;YWJj\u0007 after")).toBe(
      "before after",
    );
    expect(normalizeLearnSeed("notes \u001b[31mred\u001b[0m")).toBe("notes red");
    expect(normalizeLearnSeed(" \r\n\t\u001b\u0015\u007f ")).toBeNull();
    expect(formatLearnCommand("URL: https://example.com; notes\nline2")).toBe(
      "/learn URL: https://example.com; notes line2",
    );
    expect(formatLearnCommand("\u0015\u007f\r\n")).toBeNull();
  });

  it("reads and strips router state only for plain objects", () => {
    expect(hasLearnSeedState(["learnSeed"])).toBe(false);
    expect(hasLearnSeedState({ learnSeed: "test" })).toBe(true);
    expect(readLearnSeedFromState({ learnSeed: "a\u0015b\u001b[31mc\u001b[0m" })).toBe(
      "a b c",
    );
    expect(readLearnSeedFromState({ learnSeed: 42 })).toBeNull();
    expect(stripLearnSeedFromState({ learnSeed: "abc", from: "/skills" })).toEqual({
      from: "/skills",
    });
    expect(stripLearnSeedFromState({ learnSeed: "abc" })).toBeNull();
  });

  it("distinguishes user typing from terminal-generated reports", () => {
    expect(isUserInitiatedTerminalInput("hello")).toBe(true);
    expect(isUserInitiatedTerminalInput("\u001b[200~paste\u001b[201~")).toBe(true);
    expect(isUserInitiatedTerminalInput("\u001b[<0;10;20M")).toBe(false);
    expect(isUserInitiatedTerminalInput("\u001b[1;1R")).toBe(false);
  });
});

describe("learn handoff controller", () => {
  const socket = () => {
    const sent: string[] = [];
    return {
      sent,
      socket: {
        readyState: 1,
        send(data: string) { sent.push(data); },
      },
    };
  };

  it("sends exactly once after the composer-ready delay", async () => {
    const { sent, socket: ws } = socket();
    const controller = createLearnHandoffController({ delayMs: 10 });
    expect(controller.enqueue("docs notes")).toBe(true);
    controller.onSocketOpen(ws);
    controller.onSocketOpen(ws);
    await new Promise((resolve) => setTimeout(resolve, 40));
    expect(sent).toEqual(["/learn docs notes\r"]);
  });

  it("retains an unsent command across a transient reconnect", async () => {
    const { sent, socket: first } = socket();
    const { socket: second } = socket();
    const secondSent: string[] = [];
    second.send = (data: string) => { secondSent.push(data); };
    const controller = createLearnHandoffController({ delayMs: 10 });
    controller.enqueue("retry workflow");
    controller.onSocketOpen(first);
    controller.onSocketClose(first);
    await new Promise((resolve) => setTimeout(resolve, 25));
    expect(sent).toEqual([]);
    controller.onSocketOpen(second);
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(secondSent).toEqual(["/learn retry workflow\r"]);
  });

  it("does not inject into an already-open socket or after user input", async () => {
    const { sent, socket: ws } = socket();
    const controller = createLearnHandoffController({ delayMs: 10 });
    controller.onSocketOpen(ws);
    expect(controller.enqueue("late draft")).toBe(false);
    controller.onUserInput();
    await new Promise((resolve) => setTimeout(resolve, 25));
    expect(sent).toEqual([]);
  });
});
