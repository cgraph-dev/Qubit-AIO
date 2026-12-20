import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  readChatPanelCollapsed,
  toggleChatPanelCollapsed,
  writeChatPanelCollapsed,
} from "./chat-panel-collapsed";

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}

beforeEach(() => {
  vi.stubGlobal("localStorage", memoryStorage());
});

describe("chat panel collapse persistence", () => {
  it("defaults to open and persists collapse/expand", () => {
    expect(readChatPanelCollapsed()).toBe(false);
    expect(toggleChatPanelCollapsed(false)).toBe(true);
    expect(localStorage.getItem("qubit-chat-panel-collapsed")).toBe("1");
    expect(readChatPanelCollapsed()).toBe(true);
    expect(toggleChatPanelCollapsed(true)).toBe(false);
    expect(localStorage.getItem("qubit-chat-panel-collapsed")).toBe("0");
    writeChatPanelCollapsed(true);
    expect(readChatPanelCollapsed()).toBe(true);
  });

  it("survives throwing storage without crashing", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => {
        throw new Error("denied");
      },
    });
    expect(readChatPanelCollapsed()).toBe(false);
    expect(() => writeChatPanelCollapsed(true)).not.toThrow();
    expect(toggleChatPanelCollapsed(false)).toBe(true);
  });
});
