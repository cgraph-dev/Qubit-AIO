// @vitest-environment jsdom
/**
 * Qubit-safe ChatPage contract.
 *
 * `/chat` drives the native agent turn over SSE
 * (`POST /api/qubit/chat/stream`, the same `voicebridge.chat_transport` module
 * as the non-streaming turn, CLI, and voice PTT) and loads the transcript from
 * the persisted chat-session store. It must never open a raw PTY WebSocket —
 * Qubit policy refuses `/api/pty` with `PTY_NO_SHELL`. These tests pin: real
 * streaming send/receive, server-backed transcript load, loading, typed error
 * + retry, voice fallback, and the absence of any WebSocket.
 */
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useSearchParams } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const capturedSessionListProps = vi.hoisted(
  () => [] as Array<{ source?: string }>,
);

const apiMocks = vi.hoisted(() => ({
  getModelInfo: vi.fn(async () => ({
    model: "qubit-brain4",
    capabilities: { supports_reasoning: true },
  })),
  listChatSessions: vi.fn(async () => ({
    sessions: [{ id: "dashboard-chat" }],
    total: 1,
    limit: 100,
    offset: 0,
  })),
  getChatSessionMessages: vi.fn(async () => ({
    session_id: "dashboard-chat",
    messages: [] as Array<{
      role: string;
      content: string;
      meta?: Record<string, unknown>;
    }>,
    total: 0,
  })),
  getStatus: vi.fn(async () => ({ gateway_state: "stopped" })),
  getLogs: vi.fn(async () => ({ file: "agent", lines: ["debug log line"] })),
  // The debug overlay reads the canonical runtime inventory through
  // api.getRuntime(); the mock must expose the real production method (PRA-02).
  getRuntime: vi.fn(async () => ({
    agent: { state: "ready" },
    broker: { state: "ready" },
    approvals: { pending: 0 },
    providers: { resident_alias: "qubit-brain4" },
  })),
  getChatSessionDrafts: vi.fn(async () => ({ drafts: [] })),
  getChatSessionComments: vi.fn(async () => ({ comments: [] })),
  getChatSessionCi: vi.fn(async () => ({ ci: [] })),
  getChatSession: vi.fn(async () => ({
    session: { id: "dashboard-chat" },
    messages: [],
    message_count: 0,
    meta: {},
  })),
  continueChatHistory: vi.fn(async () => ({ session: { id: "active-copy" } })),
  recoverProfileChatTurn: vi.fn(),
  patchChatSession: vi.fn(async () => ({ ok: true })),
  createChatSession: vi.fn(async () => ({
    session: { id: "fresh-after-switch" },
    ok: true,
  })),
  deleteChatSession: vi.fn(async () => ({ ok: true })),
}));

const streamChatTurn = vi.hoisted(() => vi.fn());
const profileScope = vi.hoisted(() => ({ profile: "", currentProfile: "default" }));

// SakugaSelect is an ARIA combobox built from shadow-DOM controls that a node
// test cannot upgrade. Swap only Select for a native <select> so the existing
// value/change contract stays testable; every other Sakuga surface is real.
vi.mock("@/sakuga/ui", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/sakuga/ui")>();
  const { createElement } = await import("react");
  return {
    ...actual,
    Select: ({ label, options, value, onChange, ...rest }: {
      label: string;
      options: ReadonlyArray<{ value: string; label: string }>;
      value?: string;
      onChange?: (value: string) => void;
      [key: string]: unknown;
    }) => createElement(
      "select",
      {
        "aria-label": label,
        "data-testid": rest["data-testid"],
        value,
        onChange: (event: { target: { value: string } }) => onChange?.(event.target.value),
      },
      options.map((option) => createElement("option", { key: option.value, value: option.value }, option.label)),
    ),
  };
});

vi.mock("@/lib/api", () => ({
  api: {
    getModelInfo: apiMocks.getModelInfo,
    listChatSessions: apiMocks.listChatSessions,
    getChatSessionMessages: apiMocks.getChatSessionMessages,
    getStatus: apiMocks.getStatus,
    getLogs: apiMocks.getLogs,
    getRuntime: apiMocks.getRuntime,
    getChatSessionDrafts: apiMocks.getChatSessionDrafts,
    getChatSessionComments: apiMocks.getChatSessionComments,
    getChatSessionCi: apiMocks.getChatSessionCi,
    describeChatImage: vi.fn(async () => ({ description: "described" })),
    getChatSession: apiMocks.getChatSession,
    continueChatHistory: apiMocks.continueChatHistory,
    recoverProfileChatTurn: apiMocks.recoverProfileChatTurn,
    getProfileChatApproval: vi.fn(async () => ({ approval: null })),
    patchChatSession: apiMocks.patchChatSession,
    createChatSession: apiMocks.createChatSession,
    deleteChatSession: apiMocks.deleteChatSession,
  },
  // Transcript reads go through the backoff wrapper; mocked transports
  // never transiently fail, so a first-attempt passthrough matches the
  // real behavior on a healthy backend.
  withBackoff: (fn: () => Promise<unknown>) => fn(),
  authedFetch: vi.fn(),
  streamChatTurn,
  CHAT_REASONING_LEVELS: [
    { id: "none", budget: 64 },
    { id: "minimal", budget: 128 },
    { id: "low", budget: 256 },
    { id: "medium", budget: 512 },
    { id: "high", budget: 1024 },
    { id: "max", budget: 2048 },
  ],
}));
vi.mock("@/components/ChatSessionList", () => ({
  ChatSessionList: (props: { source?: string }) => {
    capturedSessionListProps.push(props);
    return null;
  },
  FRESH_CHAT_SESSION_ID: "__fresh__",
}));
const liveHandler = vi.hoisted(
  () => ({ current: null as null | ((frame: unknown) => void) }),
);
vi.mock("@/hooks/useChatLiveEvents", () => ({
  useChatLiveEvents: (onFrame: (frame: unknown) => void) => {
    liveHandler.current = onFrame;
  },
}));
const capturedSidebarProps = vi.hoisted(
  () => [] as Array<{ terminalModel?: { model?: string } | null }>,
);
vi.mock("@/components/ChatSidebar", () => ({
  ChatSidebar: (props: { terminalModel?: { model?: string } | null }) => {
    capturedSidebarProps.push(props);
    return null;
  },
}));
vi.mock("@/plugins", () => ({
  PluginSlot: () => null,
}));
vi.mock("@/contexts/usePageHeader", () => ({
  usePageHeader: () => ({ setEnd: vi.fn(), setTitle: vi.fn() }),
}));
vi.mock("@/contexts/useProfileScope", () => ({
  useProfileScope: () => profileScope,
}));
vi.mock("@/i18n", () => ({
  useI18n: () => ({
    t: {
      app: {
        nav: { chat: "Chat" },
        modelToolsSheetTitle: "Model",
        modelToolsSheetSubtitle: "& tools",
      },
    },
  }),
}));

/** Drive the mocked SSE transport: deltas then a done event. */
function emitReply(reply: string, thinking = "") {
  streamChatTurn.mockImplementationOnce(
    async (
      _body: unknown,
      handlers: {
        onThinking?: (text: string) => void;
        onStart?: (e: unknown) => void;
        onDelta?: (t: string, e: unknown) => void;
        onDone?: (e: unknown) => void;
      },
    ) => {
      handlers.onStart?.({ event: "start", session: "dashboard-chat" });
      if (thinking) handlers.onThinking?.(thinking);
      const half = Math.max(1, Math.floor(reply.length / 2));
      handlers.onDelta?.(reply.slice(0, half), { event: "delta" });
      handlers.onDelta?.(reply.slice(half), { event: "delta" });
      handlers.onDone?.({
        event: "done",
        reply,
        elapsed_ms: 512,
        receipt: { model: "qubit-brain4", usage: { completion_tokens: 32, decode_tps: 71.2, first_text_ms: 123 } },
      });
    },
  );
}

/** Drive the mocked SSE transport: a typed error event. */
function emitError(code: string, detail: string) {
  streamChatTurn.mockImplementationOnce(
    async (
      _body: unknown,
      handlers: { onError?: (e: unknown) => void },
    ) => {
      handlers.onError?.({ event: "error", code, detail });
    },
  );
}

let container: HTMLDivElement;
let root: Root;

const localStorageMock = (() => {
  let store: Record<string, string> = {};
  return {
    getItem: (key: string) => store[key] ?? null,
    setItem: (key: string, value: string) => {
      store[key] = String(value);
    },
    removeItem: (key: string) => {
      delete store[key];
    },
    clear: () => {
      store = {};
    },
  };
})();

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

async function render(ui: ReactNode) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(ui));
}

async function renderChat() {
  const { default: ChatPage } = await import("./ChatPage");
  await render(
    <MemoryRouter initialEntries={["/chat"]}>
      <ChatPage isActive />
    </MemoryRouter>,
  );
}

/** Render /chat at an explicit URL (e.g. a `?resume=` deep link). */
async function renderChatAt(path: string) {
  const { default: ChatPage } = await import("./ChatPage");
  await render(
    <MemoryRouter initialEntries={[path]}>
      <ChatPage isActive />
    </MemoryRouter>,
  );
}

/**
 * URL probe + a "pick a recent session" control, standing in for the real
 * `ChatSessionList` row click (which the test suite mocks out here).
 */
function SessionPickProbe({ pickId = "voice-picked" }: { pickId?: string }) {
  const [searchParams, setSearchParams] = useSearchParams();
  return (
    <>
      <span data-testid="location">{searchParams.toString()}</span>
      <button
        data-testid="pick-session"
        onClick={() => setSearchParams({ resume: pickId })}
      >
        pick session
      </button>
    </>
  );
}

async function renderChatWithProbe(path: string, pickId?: string) {
  const { default: ChatPage } = await import("./ChatPage");
  await render(
    <MemoryRouter initialEntries={[path]}>
      <ChatPage isActive />
      <SessionPickProbe pickId={pickId} />
    </MemoryRouter>,
  );
}

it("keeps the active page query intact when Chat is mounted in the background", async () => {
  const { default: ChatPage } = await import("./ChatPage");
  await render(
    <MemoryRouter initialEntries={["/guide?profile=work"]}>
      <ChatPage isActive={false} />
      <SessionPickProbe />
    </MemoryRouter>,
  );
  expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("profile=work");
});

function textarea(): HTMLTextAreaElement {
  return container.querySelector("textarea") as HTMLTextAreaElement;
}

async function typeAndSend(value: string) {
  await act(async () => {
    const el = textarea();
    const setter = Object.getOwnPropertyDescriptor(
      HTMLTextAreaElement.prototype,
      "value",
    )?.set;
    setter?.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => {
    container
      .querySelector('[aria-label="Send"]')!
      .dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });
}

beforeEach(() => {
  profileScope.profile = "";
  window.sessionStorage.clear();
  apiMocks.recoverProfileChatTurn.mockReset();
  capturedSessionListProps.length = 0;
  capturedSidebarProps.length = 0;
  apiMocks.getModelInfo.mockClear();
  apiMocks.listChatSessions.mockReset();
  apiMocks.listChatSessions.mockResolvedValue({
    sessions: [{ id: "dashboard-chat" }],
    total: 1,
    limit: 100,
    offset: 0,
  });
  apiMocks.getChatSessionMessages.mockReset();
  apiMocks.getChatSessionMessages.mockResolvedValue({
    session_id: "dashboard-chat",
    messages: [],
    total: 0,
  });
  apiMocks.getChatSession.mockReset();
  apiMocks.getChatSession.mockResolvedValue({
    session: { id: "dashboard-chat" },
    messages: [],
    message_count: 0,
    meta: {},
  } as never);
  apiMocks.createChatSession.mockReset();
  apiMocks.createChatSession.mockResolvedValue({
    session: { id: "fresh-after-switch" },
    ok: true,
  });
  apiMocks.deleteChatSession.mockReset();
  apiMocks.deleteChatSession.mockResolvedValue({ ok: true });
  apiMocks.getStatus.mockReset();
  apiMocks.getStatus.mockResolvedValue({ gateway_state: "stopped" });
  apiMocks.getLogs.mockReset();
  apiMocks.getLogs.mockResolvedValue({
    file: "agent",
    lines: ["debug log line"],
  });
  streamChatTurn.mockReset();
  vi.stubGlobal("localStorage", localStorageMock);
  localStorageMock.clear();
  vi.stubGlobal("WebSocket", vi.fn());
  Object.defineProperty(window.navigator, "clipboard", {
    configurable: true,
    value: { writeText: vi.fn(async () => {}) },
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("Qubit ChatPage", () => {
  it("isolates the selected profile's transcript and terminal handoff", async () => {
    profileScope.profile = "work";
    localStorageMock.setItem("qubit.chat.transcript.dashboard-chat", JSON.stringify([
      { role: "assistant", text: "listener cache only" },
    ]));
    apiMocks.getChatSessionMessages.mockResolvedValue({
      session_id: "dashboard-chat",
      messages: [{ role: "assistant", content: "named transcript" }],
      total: 1,
    });
    await renderChatAt("/qubit-chat?profile=work&resume=dashboard-chat");
    await vi.waitFor(() => expect(container.textContent).toContain("named transcript"));
    expect(container.textContent).not.toContain("listener cache only");
    expect(apiMocks.getChatSession).toHaveBeenCalledWith("dashboard-chat", "work");
    expect(apiMocks.getChatSessionMessages).toHaveBeenCalledWith("dashboard-chat", 500, "work");
    expect(container.querySelector('[aria-label="Continue this session in the /chat terminal"]')
      ?.getAttribute("href")).toBe("/chat?resume=dashboard-chat&profile=work");

    streamChatTurn.mockRejectedValueOnce(new Error(
      '409: {"code":"CHAT_PROFILE_WORKER_UNAVAILABLE","detail":"Start the selected gateway."}',
    ));
    await typeAndSend("keep my draft");
    expect(streamChatTurn).toHaveBeenCalledWith(
      expect.objectContaining({ text: "keep my draft", session: "dashboard-chat", profile: "work", submission_id: expect.any(String) }),
      expect.any(Object),
      expect.anything(),
    );
    expect(textarea().value).toBe("keep my draft");
    expect(container.textContent).toContain("Start the selected gateway.");
    expect(localStorageMock.getItem("qubit.chat.transcript.dashboard-chat")).toContain("listener cache only");
  });

  it("renders the empty state and the model line", async () => {
    await renderChat();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Start a new run."),
    );
    await vi.waitFor(() =>
      expect(container.textContent).toContain("qubit-brain4"),
    );
    expect(apiMocks.getChatSessionMessages).toHaveBeenCalledWith(
      "dashboard-chat",
    );
  });

  it("renders the single Model & tools complementary wrapper (A31)", async () => {
    await renderChat();
    const panel = container.querySelector<HTMLElement>(
      '#chat-side-panel[role="complementary"]',
    );
    expect(panel).not.toBeNull();
    expect(panel?.getAttribute("aria-label")).toBe("Model & tools");
    expect(container.querySelectorAll('[role="complementary"]').length).toBe(1);
    const toolsHead = container.querySelector("#qchat-module-tools");
    expect(toolsHead?.textContent).toContain("tools");
    expect(toolsHead?.textContent).not.toContain("&");
    expect(
      container.querySelector('[aria-label="Collapse chat side panel"]'),
    ).not.toBeNull();
  });

  it("does not force-scroll the transcript after the reader scrolls upward", async () => {
    await renderChat();
    const transcript = container.querySelector<HTMLElement>(".qchat__transcript")!;
    Object.defineProperties(transcript, {
      scrollHeight: { configurable: true, value: 1200 },
      clientHeight: { configurable: true, value: 400 },
      scrollTop: { configurable: true, writable: true, value: 0 },
    });
    await act(async () => {
      transcript.dispatchEvent(new Event("scroll", { bubbles: true }));
    });
    emitReply("A streamed answer");
    await typeAndSend("hello");
    await act(async () => { await Promise.resolve(); });
    expect(transcript.scrollTop).toBe(0);
  });

  it("follows new output while the reader is within the near-bottom threshold", async () => {
    // The threshold is a REAL distance test (`scrollHeight - scrollTop -
    // clientHeight < 48`), so both sides must be pinned: far-from-bottom must
    // NOT yank (the test above) and inside the 48px band MUST follow. Setting
    // scrollTop so the gap is 14px (< 48) exercises the follow branch.
    await renderChat();
    const transcript = container.querySelector<HTMLElement>(".qchat__transcript")!;
    Object.defineProperties(transcript, {
      scrollHeight: { configurable: true, value: 1200 },
      clientHeight: { configurable: true, value: 400 },
      // 1200 - 786 - 400 = 14px from the bottom — inside the threshold.
      scrollTop: { configurable: true, writable: true, value: 786 },
    });
    await act(async () => {
      transcript.dispatchEvent(new Event("scroll", { bubbles: true }));
    });
    emitReply("A followed answer");
    await typeAndSend("hello again");
    await vi.waitFor(() => expect(transcript.scrollTop).toBe(1200));
    expect(transcript.scrollTop).toBe(1200);
  });

  it("loads the persisted transcript from the chat store", async () => {
    apiMocks.getChatSessionMessages.mockResolvedValueOnce({
      session_id: "chat-abc",
      messages: [
        { role: "user", content: "persisted question" },
        { role: "assistant", content: "persisted answer" },
      ],
      total: 2,
    });
    await renderChat();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("persisted answer"),
    );
    expect(container.textContent).toContain("persisted question");
  });

  it("renders tool rows distinctly with a tool icon (A36)", async () => {
    apiMocks.getChatSessionMessages.mockResolvedValueOnce({
      session_id: "chat-abc",
      messages: [
        { role: "assistant", content: "let me run that" },
        { role: "tool", content: "total 0", meta: { tool_name: "terminal" } },
      ],
      total: 2,
    });
    await renderChat();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("tool: terminal"),
    );
    expect(container.textContent).toContain("total 0");
  });

  it("does not request a transcript for a not-yet-created session", async () => {
    // The unsaved default session has no server record yet: the page probes
    // the canonical session, gets a 404, and must NOT issue a messages request
    // (which would 404 in the console). The empty composer renders instead.
    apiMocks.listChatSessions.mockResolvedValueOnce({
      sessions: [],
      total: 0,
      limit: 100,
      offset: 0,
    });
    apiMocks.getChatSession.mockRejectedValueOnce(new Error("404: missing"));
    await renderChat();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Start a new run."),
    );
    expect(apiMocks.getChatSessionMessages).not.toHaveBeenCalled();
  });

  it("resumes a session hidden from the curated picker list via a direct probe", async () => {
    // The list route hides auto-titled ``dashboard-<hex>`` rows, so a real
    // session the user just created is ABSENT from it. Resuming must still
    // work: the page probes the canonical session directly and, on success,
    // loads its transcript instead of mislabelling it "foreign".
    const hiddenId = "dashboard-9997c619acdb";
    apiMocks.listChatSessions.mockResolvedValueOnce({
      sessions: [],
      total: 0,
      limit: 100,
      offset: 0,
    });
    apiMocks.getChatSession.mockResolvedValueOnce({
      session: { id: hiddenId },
      messages: [],
      message_count: 2,
      meta: {},
    } as never);
    apiMocks.getChatSessionMessages.mockResolvedValueOnce({
      session_id: hiddenId,
      messages: [
        { role: "user", content: "resumed question" },
        { role: "assistant", content: "resumed answer" },
      ],
      total: 2,
    });
    await renderChatAt(`/chat?resume=${hiddenId}`);
    await vi.waitFor(() =>
      expect(container.textContent).toContain("resumed answer"),
    );
    expect(apiMocks.getChatSessionMessages).toHaveBeenCalledWith(hiddenId);
    // Not flagged foreign.
    expect(
      container.querySelector('[data-testid="foreign-session-banner"]'),
    ).toBeNull();
  });

  it("flags a genuinely unknown resume id as foreign (no transcript read)", async () => {
    const strangerId = "not-a-real-session";
    apiMocks.listChatSessions.mockResolvedValueOnce({
      sessions: [],
      total: 0,
      limit: 100,
      offset: 0,
    });
    apiMocks.getChatSession.mockRejectedValueOnce(new Error("404: missing"));
    await renderChatAt(`/chat?resume=${strangerId}`);
    await vi.waitFor(() =>
      expect(
        container.querySelector('[data-testid="foreign-session-banner"]'),
      ).not.toBeNull(),
    );
    expect(apiMocks.getChatSessionMessages).not.toHaveBeenCalled();
  });

  it("streams a turn over SSE and renders the real reply", async () => {
    emitReply("QUBIT_BRAIN4_OK");
    await renderChat();

    await typeAndSend("hello qubit");

    await vi.waitFor(() =>
      expect(container.textContent).toContain("QUBIT_BRAIN4_OK"),
    );
    expect(container.textContent).toContain("You");
    expect(container.textContent).toContain("hello qubit");
    expect(container.textContent).toContain("model=qubit-brain4");
    expect(container.textContent).toContain("71.2 tok/s generation");
    expect(container.textContent).toContain("0.12s to first text");
    expect(container.querySelectorAll(".qchat-more")).toHaveLength(2);
    expect(streamChatTurn).toHaveBeenCalledWith(
      { text: "hello qubit", session: "dashboard-chat" },
      expect.objectContaining({ onDelta: expect.any(Function) }),
      expect.anything(),
    );
  });

  it("switches the Strata session to full tools", async () => {
    apiMocks.getModelInfo.mockResolvedValueOnce({ model: "qwen4", provider: "strata" } as never);
    await renderChat();
    const mode = container.querySelector<HTMLSelectElement>('[aria-label="Chat mode"]')!;
    await act(async () => {
      mode.value = "agent";
      mode.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(mode.value).toBe("agent");
    emitReply("result");
    await typeAndSend("agent prompt");
    expect(streamChatTurn.mock.calls.at(-1)?.[0]).not.toHaveProperty("quick");
  });

  it("offers only the native Strata Qwen4 effort levels", async () => {
    apiMocks.getModelInfo.mockResolvedValueOnce({
      model: "qwen4-35b-a3b-gsq-rco-iq2_s", provider: "strata",
      capabilities: { supports_reasoning: true },
    } as never);
    await renderChat();
    await vi.waitFor(() => {
      const picker = container.querySelector<HTMLSelectElement>('[data-testid="chat-reasoning-picker"]');
      expect(Array.from(picker?.options ?? [], option => option.value)).toEqual(["", "none", "low", "high", "max"]);
      expect(picker?.textContent).toContain("X-High");
    });
    emitReply("result", "synthetic trace");
    await typeAndSend("small prompt");
    await vi.waitFor(() => expect(container.querySelector(".qchat-thought")?.textContent).toContain("synthetic trace"));
    expect(streamChatTurn).toHaveBeenCalledWith(
      expect.objectContaining({ quick: true, show_thinking: true }), expect.anything(), expect.anything()
    );
    expect(JSON.stringify(localStorage)).not.toContain("synthetic trace");
  });

  it("sends the selected reasoning level and persists it per session", async () => {
    emitReply("reasoned");
    await renderChat();

    await act(async () => {
      const picker = container.querySelector(
        '[data-testid="chat-reasoning-picker"]',
      ) as HTMLSelectElement;
      expect(picker).not.toBeNull();
      picker.value = "high";
      picker.dispatchEvent(new Event("change", { bubbles: true }));
    });

    await vi.waitFor(() =>
      expect(apiMocks.patchChatSession).toHaveBeenCalledWith(
        "dashboard-chat",
        { reasoning: "high" },
      ),
    );

    await typeAndSend("think hard");

    await vi.waitFor(() =>
      expect(streamChatTurn).toHaveBeenCalledWith(
        { text: "think hard", session: "dashboard-chat", reasoning: "high" },
        expect.objectContaining({ onDelta: expect.any(Function) }),
        expect.anything(),
      ),
    );
    await vi.waitFor(() =>
      expect(container.textContent).toContain("reasoned"),
    );
  });

  it("never opens a WebSocket (no /api/pty reconnect loop)", async () => {
    emitReply("ok");
    await renderChat();
    await typeAndSend("hello");
    await vi.waitFor(() => expect(container.textContent).toContain("ok"));
    expect(globalThis.WebSocket).not.toHaveBeenCalled();
  });

  it("keeps effort available for servers that omit capability metadata", async () => {
    apiMocks.getModelInfo.mockResolvedValueOnce({ model: "local", capabilities: {} } as never);
    await renderChat();
    const settings = container.querySelector<HTMLButtonElement>(".qchat-preferences")!;
    expect(settings.getAttribute("aria-expanded")).toBe("false");
    await act(async () => settings.click());
    expect(settings.getAttribute("aria-expanded")).toBe("true");
    await vi.waitFor(() => expect(container.querySelector('[data-testid="chat-reasoning-picker"]')).not.toBeNull());
    const toggle = container.querySelector<HTMLButtonElement>('[aria-label="Show thinking details"]')!;
    const original = toggle.getAttribute("aria-pressed");
    await act(async () => toggle.click());
    expect(toggle.getAttribute("aria-pressed")).not.toBe(original);
    await act(async () => toggle.click());
  });

  it("hides the reasoning selector when the model does not support reasoning", async () => {
    apiMocks.getModelInfo.mockResolvedValueOnce({
      model: "qubit-brain4",
      capabilities: { supports_reasoning: false },
    } as never);
    await renderChat();
    await vi.waitFor(() =>
      expect(apiMocks.getModelInfo).toHaveBeenCalled(),
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(
      container.querySelector('[data-testid="chat-reasoning-picker"]'),
    ).toBeNull();
  });

  it("surfaces a typed SSE error and retries the same text", async () => {
    emitError("AGENT_UNAVAILABLE", "no model");
    emitReply("recovered");

    await renderChat();
    await typeAndSend("hello");

    await vi.waitFor(() =>
      expect(container.textContent).toContain("AGENT_UNAVAILABLE"),
    );

    await act(async () => {
      container
        .querySelector('[aria-label="Retry the last message"]')!
        .dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });

    await vi.waitFor(() =>
      expect(container.textContent).toContain("recovered"),
    );
    expect(streamChatTurn).toHaveBeenCalledTimes(2);
  });

  it("surfaces a mid-stream typed error and offers Retry (no crash)", async () => {
    // Deltas arrive, then a typed error before `done`. The page drops the
    // provisional streaming text (it was never a committed turn), surfaces the
    // error honestly, and offers Retry — never blanks the transcript or throws
    // on the truncated frame.
    streamChatTurn.mockImplementationOnce(
      async (
        _body: unknown,
        handlers: {
          onStart?: (e: unknown) => void;
          onDelta?: (t: string, e: unknown) => void;
          onError?: (e: unknown) => void;
        },
      ) => {
        handlers.onStart?.({ event: "start", session: "dashboard-chat" });
        handlers.onDelta?.("half ", { event: "delta" });
        handlers.onDelta?.("written", { event: "delta" });
        handlers.onError?.({ event: "error", code: "STREAM_BROKEN", detail: "socket closed" });
      },
    );
    await renderChat();
    await typeAndSend("stream please");

    await vi.waitFor(() =>
      expect(container.textContent).toContain("STREAM_BROKEN"),
    );
    expect(container.textContent).toContain("socket closed");
    // The truncated provisional text must not linger as a committed reply.
    expect(container.textContent).not.toContain("half written");
    expect(
      container.querySelector('[aria-label="Retry the last message"]'),
    ).not.toBeNull();
  });

  it("reports a typed unsupported state when the browser has no speech API", async () => {
    await renderChat();
    await act(async () => {
      container
        .querySelector('[aria-label="Voice input"]')!
        .dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    await vi.waitFor(() =>
      expect(container.textContent).toContain("VOICE_UNSUPPORTED"),
    );
  });

  it("restores the server transcript after a remount", async () => {
    emitReply("remember me");
    await renderChat();
    await typeAndSend("hello");
    await vi.waitFor(() =>
      expect(container.textContent).toContain("remember me"),
    );

    await act(async () => root.unmount());
    container.remove();
    // The server store now holds the persisted transcript.
    apiMocks.getChatSessionMessages.mockResolvedValue({
      session_id: "dashboard-chat",
      messages: [
        { role: "user", content: "hello" },
        { role: "assistant", content: "remember me" },
      ],
      total: 2,
    });
    await renderChat();

    await vi.waitFor(() =>
      expect(container.textContent).toContain("remember me"),
    );
    expect(container.textContent).toContain("hello");
  });

  it("collapses and restores the chat side panel (A26 control family)", async () => {
    await renderChat();
    await vi.waitFor(() =>
      expect(container.querySelector("#chat-side-panel")).not.toBeNull(),
    );

    await act(async () => {
      container
        .querySelector('[aria-label="Collapse chat side panel"]')!
        .dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(container.querySelector("#chat-side-panel")).toBeNull();
    expect(
      container.querySelector('[aria-label="Show chat side panel"]'),
    ).not.toBeNull();

    await act(async () => {
      container
        .querySelector('[aria-label="Show chat side panel"]')!
        .dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(container.querySelector("#chat-side-panel")).not.toBeNull();
  });

  it("renders the sandboxed HTML preview for assistant markup", async () => {
    apiMocks.getChatSessionMessages.mockResolvedValueOnce({
      session_id: "dashboard-chat",
      messages: [{ role: "assistant", content: "<b>bold</b> reply" }],
      total: 1,
    });
    await renderChat();

    await vi.waitFor(() =>
      expect(container.querySelector('iframe[sandbox=""]')).not.toBeNull(),
    );
    const frame = container.querySelector<HTMLIFrameElement>(
      'iframe[sandbox=""]',
    );
    expect(frame?.getAttribute("title")).toBe("Sandboxed HTML preview");
    expect(frame?.getAttribute("referrerpolicy")).toBe("no-referrer");
    expect(container.textContent).toContain("HTML preview (sandboxed)");
  });

  it("opens the debug overlay over the canonical runtime + logs", async () => {
    await renderChat();
    await act(async () => {
      container
        .querySelector('[aria-label="Show debug overlay"]')!
        .dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });

    const region = await vi.waitFor(() => {
      const node = container.querySelector(
        '[role="region"][aria-label="Debug overlay"]',
      );
      expect(node).not.toBeNull();
      return node as HTMLElement;
    });
    expect(region.dataset.state).not.toBe("idle");
    expect(container.textContent).toContain("gateway: stopped");
    expect(container.textContent).toContain("debug log line");
    expect(apiMocks.getStatus).toHaveBeenCalled();
    expect(apiMocks.getLogs).toHaveBeenCalledWith({ file: "agent", lines: 50 });
    // PRA-02/PRA-03: the overlay must read the canonical runtime inventory and
    // render its real fields, not swallow a missing method.
    expect(apiMocks.getRuntime).toHaveBeenCalled();
    expect(container.textContent).toContain('"agent":"ready"');
    expect(container.textContent).toContain('"provider":"qubit-brain4"');
  });

  // ── Regression: reload must restore the session without a right-rail click ──
  it("loads the transcript even when the session LIST read fails", async () => {
    // The reported defect: on reload the transcript load was gated behind
    // `listChatSessions`; a slow/failing list (backend restarting) left the
    // page blank until a session row was clicked. The list is now auxiliary,
    // so a rejected list must not stop the transcript from painting.
    apiMocks.listChatSessions.mockRejectedValueOnce(new Error("502: backend restarting"));
    apiMocks.getChatSessionMessages.mockResolvedValueOnce({
      session_id: "dashboard-chat",
      messages: [
        { role: "user", content: "reload question" },
        { role: "assistant", content: "reload answer" },
      ],
      total: 2,
    });
    await renderChatAt("/chat?resume=dashboard-chat");
    await vi.waitFor(() =>
      expect(container.textContent).toContain("reload answer"),
    );
    // Not degraded to the page error banner — the transcript is authoritative.
    expect(container.querySelector('[role="alert"][data-state="degraded"]')).toBeNull();
  });

  it("does not duplicate a build-task report into the streaming bubble", async () => {
    // A build turn streams `progress` frames, then the full report as one
    // delta, and writes the same report back on `done` as reportText. Without
    // the guard the report painted twice (streaming bubble + message) and the
    // swap at done flickered. It must appear exactly once, as the message.
    await renderChat();
    await vi.waitFor(() =>
      expect(container.querySelector('#qubit-chat-input')).not.toBeNull(),
    );
    streamChatTurn.mockImplementationOnce(
      async (
        _body: unknown,
        handlers: {
          onProgress?: (e: unknown) => void;
          onDelta?: (t: string, e: unknown) => void;
          onDone?: (e: unknown) => void;
        },
      ) => {
        handlers.onProgress?.({
          event: "progress",
          task: "task-1",
          status: "working",
          detail: "worker started",
        });
        handlers.onDelta?.("FULL_REPORT_BODY", { event: "delta" });
        handlers.onDone?.({
          event: "done",
          reply: "FULL_REPORT_BODY",
          summary: "SHORT_SUMMARY",
          route: "task",
          task: "task-1",
          receipt: { route: "task", task: "task-1" },
        });
      },
    );
    await typeAndSend("build me something");
    await vi.waitFor(() =>
      expect(container.textContent).toContain("SHORT_SUMMARY"),
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    // No live streaming bubble survived the done frame (the flicker source).
    expect(container.querySelector('[data-state="streaming"]')).toBeNull();
    // The full report lives in the message disclosure exactly once — it is NOT
    // also painted into the assistant message body (that would show the whole
    // report twice, once as `text`, once as `reportText`).
    const disclosure = container.querySelector(
      '[data-testid="message-report-full"]',
    );
    expect(disclosure).not.toBeNull();
    expect(
      (disclosure?.textContent?.match(/FULL_REPORT_BODY/g) ?? []).length,
    ).toBe(1);
    // The assistant message body carries the SHORT summary, not the report.
    const messageBody = container.querySelector(
      '[data-message-index] .whitespace-pre-wrap',
    );
    expect(messageBody?.textContent).not.toContain("FULL_REPORT_BODY");
  });

  it("does not re-append a completed build report via the live voice poll", async () => {
    // A `voice-*` session follows the persisted store on a poll that appends
    // only rows past `voiceSyncedRef` (an index). A build turn persists THREE
    // rows server-side (user, the "Working on it…" row from `_stream_task`,
    // and the report row from `_finish_task`) while the client renders two —
    // so a counter that advanced by two pointed one row short and the poll
    // re-appended the report, rendering it twice. This pins the fix: the
    // counter must track the real persisted row count.
    // Seed the persisted transcript with ONE pre-existing row so the live
    // poll's index baseline is non-zero (the realistic case: a live voice
    // session that already has history before the build turn).
    apiMocks.getChatSessionMessages.mockResolvedValue({
      session_id: "voice-abc",
      messages: [{ role: "user", content: "earlier question" }],
      total: 1,
    } as never);
    await renderChatAt("/qubit-chat?resume=voice-abc");
    await vi.waitFor(() =>
      expect(container.textContent).toContain("earlier question"),
    );
    // Once the turn completes the server transcript holds 4 rows:
    // 1 pre-existing + user + started + report.
    apiMocks.getChatSessionMessages.mockResolvedValue({
      session_id: "voice-abc",
      messages: [
        { role: "user", content: "earlier question" },
        { role: "user", content: "build me something" },
        {
          role: "assistant",
          content:
            "Working on it in /chat (task task-1). I'll report back here.",
          meta: { route: "task", task: "task-1", phase: "started" },
        },
        {
          role: "assistant",
          content: "FULL_REPORT_BODY\n\n_Task task-1: done_",
          meta: { route: "task", task: "task-1", phase: "report" },
        },
      ],
      total: 4,
    } as never);
    streamChatTurn.mockImplementationOnce(
      async (
        _body: unknown,
        handlers: {
          onProgress?: (e: unknown) => void;
          onDelta?: (t: string, e: unknown) => void;
          onDone?: (e: unknown) => void;
        },
      ) => {
        handlers.onProgress?.({
          event: "progress",
          task: "task-1",
          status: "working",
          detail: "worker started",
        });
        handlers.onProgress?.({
          event: "progress",
          task: "task-1",
          status: "working",
          detail: "still working (5s)",
        });
        handlers.onDelta?.("FULL_REPORT_BODY", { event: "delta" });
        handlers.onDone?.({
          event: "done",
          reply: "FULL_REPORT_BODY",
          summary: "SHORT_SUMMARY",
          route: "task",
          task: "task-1",
          receipt: { route: "task", task: "task-1" },
        });
      },
    );
    await typeAndSend("build me something");
    await vi.waitFor(() =>
      expect(container.textContent).toContain("SHORT_SUMMARY"),
    );
    // Fire the live-voice poll directly (the same `sync` a focus triggers),
    // rather than waiting out the 2s interval.
    await act(async () => {
      window.dispatchEvent(new Event("focus"));
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    // The report renders exactly once across the whole transcript — the poll
    // must NOT re-append the persisted report row.
    const transcript = container.querySelector(".qchat__transcript");
    expect(
      (transcript?.textContent?.match(/FULL_REPORT_BODY/g) ?? []).length,
    ).toBe(1);
    // And the persisted report row was not appended as a second assistant
    // message (only the turn's own user + assistant rows exist beyond the
    // single pre-existing row).
    expect(container.textContent).not.toContain("_Task task-1: done_");
  });

  it("renders a non-string reply without crashing the page", async () => {
    // <Markdown> parses via `content.split`; a frame whose reply is not text
    // used to throw inside render and blank the route (the black screen).
    await renderChat();
    await vi.waitFor(() =>
      expect(container.querySelector('#qubit-chat-input')).not.toBeNull(),
    );
    streamChatTurn.mockImplementationOnce(
      async (
        _body: unknown,
        handlers: {
          onDelta?: (t: string, e: unknown) => void;
          onDone?: (e: unknown) => void;
        },
      ) => {
        handlers.onDelta?.("partial", { event: "delta" });
        handlers.onDone?.({
          event: "done",
          reply: { not: "text" },
          receipt: { model: "qubit-brain4" },
        });
      },
    );
    await typeAndSend("hello");
    // The page is still mounted and interactive (no uncaught render throw).
    await vi.waitFor(() =>
      expect(container.querySelector("#qubit-chat-input")).not.toBeNull(),
    );
  });

  it("does not strand a blank transcript when a session switch aborts an in-flight turn", async () => {
    // Regression: a provider/session switch aborts the running turn's stream.
    // The stream only clears `busy` in its `.finally` when its signal is NOT
    // aborted, so the abort left `busy` stuck true. The fresh (empty) session
    // then failed `!hasMessages && !busy` and rendered the message-list branch
    // with zero rows — a blank/black transcript pane until a page refresh
    // remounted the component. Switching sessions must clear `busy`.
    await renderChat();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Start a new run."),
    );

    // A turn that never settles (simulating a stream the switch will abort).
    streamChatTurn.mockImplementationOnce(
      () => new Promise<void>(() => {}),
    );
    await typeAndSend("start a long turn");

    // The pane is now busy: the empty state is gone (a turn is running).
    await vi.waitFor(() =>
      expect(container.textContent).not.toContain("Start a new run."),
    );

    // Simulate the switch landing on a fresh, empty session.
    apiMocks.getChatSessionMessages.mockResolvedValue({
      session_id: "fresh-after-switch",
      messages: [],
      total: 0,
    });
    apiMocks.getChatSession.mockResolvedValue({
      session: { id: "fresh-after-switch" },
      messages: [],
      message_count: 0,
      meta: {},
    } as never);
    apiMocks.listChatSessions.mockResolvedValue({
      sessions: [{ id: "fresh-after-switch" }],
      total: 1,
      limit: 100,
      offset: 0,
    });

    // Drive the same state a session switch produces: clear + reload.
    await act(async () => {
      const btn = container.querySelector<HTMLButtonElement>(
        '[aria-label="Start a new chat session"]',
      );
      btn?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      await Promise.resolve();
    });

    // The empty state must paint on the fresh session WITHOUT a refresh.
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Start a new run."),
    );
  });

  it("lists the transcript store, never the canonical superset", async () => {
    // The panel must list the store whose every row opens with a real
    // transcript (`chat`), not the canonical merged superset whose 0-message
    // picker-noise rows open blank. Passing `canonical` from this host was the
    // blank-pane bug; this pins the prop the host actually sends.
    await renderChat();
    await vi.waitFor(() => {
      expect(capturedSessionListProps.length).toBeGreaterThan(0);
    });

    for (const props of capturedSessionListProps) {
      expect(props.source).not.toBe("canonical");
    }
  });

  it("does not remount the session list on a model pick for a DIFFERENT session", async () => {
    // Reported chain: with a session open, switching MODEL PROVIDER must not
    // spawn a new chat or blank the transcript. A per-session model pick
    // publishes `session.updated` for THAT session on the single SSE feed.
    // ChatPage's live handler bumped `sessionListNonce` unconditionally, which
    // remounts `ChatSessionList` (key={nonce}) — dropping its search text,
    // scroll and paging offset, and re-ordering the rows — even though the
    // frame belonged to an unrelated background session. Only a membership/
    // order change (created/deleted, or an update to OUR row) may remount.
    await renderChat();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Start a new run."),
    );

    const before = capturedSessionListProps.length;
    // A model pick on a DIFFERENT (background/voice) session.
    await act(async () => {
      liveHandler.current?.({
        name: "session.updated",
        isSession: true,
        isModelChange: false,
        sessionId: "some-other-session",
        session: { id: "some-other-session", model: "other/model" },
      });
      await Promise.resolve();
    });
    // No remount => no new ChatSessionList render, transcript untouched.
    expect(capturedSessionListProps.length).toBe(before);
    expect(container.textContent).toContain("Start a new run.");
  });

  it("does not blank the transcript when OUR session's model changes", async () => {
    // The active session's own model pick publishes `session.updated` for our
    // id. That must update the MODEL card only — never clear the transcript.
    await renderChat();
    await vi.waitFor(() =>
      expect(container.textContent).toContain("Start a new run."),
    );

    await act(async () => {
      liveHandler.current?.({
        name: "session.updated",
        isSession: true,
        isModelChange: false,
        sessionId: "dashboard-chat",
        session: { id: "dashboard-chat", model: "newprov/newmodel" },
      });
      await Promise.resolve();
    });

    // The panel receives the new model, and the transcript is still mounted.
    await vi.waitFor(() => {
      const last = capturedSidebarProps.at(-1);
      expect(last?.terminalModel?.model).toBe("newprov/newmodel");
    });
    expect(container.textContent).toContain("Start a new run.");
  });
});

it("blocks a second named turn and reconciles the transcript after reload", async () => {
  profileScope.profile = "work";
  window.sessionStorage.setItem("qubit.chat.pending.work/dashboard-chat",
    JSON.stringify({ id: "lost-response", text: "original prompt" }));
  apiMocks.recoverProfileChatTurn.mockResolvedValue({ status: "terminal", outcome: "completed" });
  await renderChatAt("/qubit-chat?profile=work&resume=dashboard-chat");

  const check = () => [...container.querySelectorAll("button")].find((button) => button.textContent === "Check turn");
  await vi.waitFor(() => expect(check()).toBeDefined());
  await typeAndSend("duplicate prompt");
  expect(streamChatTurn).not.toHaveBeenCalled();

  apiMocks.getChatSessionMessages.mockResolvedValueOnce({
    session_id: "dashboard-chat",
    messages: [{ role: "assistant", content: "recovered reply" }],
    total: 1,
  });
  await act(async () => check()?.click());
  expect(apiMocks.recoverProfileChatTurn).toHaveBeenCalledWith("dashboard-chat", "work", "lost-response", false);
  expect(container.textContent).toContain("recovered reply");
  expect(window.sessionStorage.getItem("qubit.chat.pending.work/dashboard-chat")).toBeNull();
});

it("retries a missing named submission with the original text and ID", async () => {
  streamChatTurn.mockResolvedValueOnce(undefined);
  profileScope.profile = "work";
  window.sessionStorage.setItem("qubit.chat.pending.work/dashboard-chat",
    JSON.stringify({ id: "lost-response", text: "original prompt",
      options: { model: "o3-mini", provider: "fixture", reasoning: "high" } }));
  apiMocks.recoverProfileChatTurn.mockResolvedValue({ status: "missing" });
  await renderChatAt("/qubit-chat?profile=work&resume=dashboard-chat");
  const button = (label: string) => [...container.querySelectorAll("button")].find(
    (node) => node.textContent === label,
  );
  await vi.waitFor(() => expect(button("Check turn")).toBeDefined());
  expect(button("Retry same message")).toBeUndefined();
  await act(async () => button("Check turn")?.click());
  await act(async () => {
    const retry = button("Retry same message");
    expect(retry).toBeDefined();
    retry?.click();
    retry?.click();
  });
  expect(streamChatTurn).toHaveBeenCalledTimes(1);
  expect(streamChatTurn).toHaveBeenCalledWith(
    { text: "original prompt", session: "dashboard-chat", profile: "work", submission_id: "lost-response",
      model: "o3-mini", provider: "fixture", reasoning: "high" },
    expect.any(Object),
    expect.anything(),
  );
});

it("retries a failed named turn with a new ID and keeps one user message", async () => {
  profileScope.profile = "work";
  const pendingKey = "qubit.chat.pending.work/dashboard-chat";
  window.sessionStorage.setItem(pendingKey, JSON.stringify({ id: "failed-id", text: "original prompt" }));
  apiMocks.recoverProfileChatTurn.mockResolvedValue({ status: "terminal", outcome: "failed" });
  await renderChatAt("/qubit-chat?profile=work&resume=dashboard-chat");
  const retry = () => [...container.querySelectorAll<HTMLElement>('[aria-label]')].find(
    (node) => node.getAttribute("aria-label") === "Retry the last failed turn",
  );
  const check = () => [...container.querySelectorAll("button")].find((button) => button.textContent === "Check turn");
  await vi.waitFor(() => expect(check()).toBeDefined());
  expect(retry()).toBeUndefined();
  apiMocks.getChatSessionMessages.mockResolvedValueOnce({
    session_id: "dashboard-chat", messages: [{ role: "user", content: "original prompt" }], total: 1,
  });
  await act(async () => check()?.click());
  streamChatTurn.mockImplementationOnce(async (_body, handlers) => {
    handlers.onDone?.({ event: "done", reply: "retried answer" });
  });
  apiMocks.getChatSessionMessages.mockResolvedValueOnce({
    session_id: "dashboard-chat", total: 2,
    messages: [{ role: "user", content: "original prompt" }, { role: "assistant", content: "retried answer" }],
  });
  await vi.waitFor(() => expect(retry()).toBeDefined());
  await act(async () => retry()?.click());
  expect(streamChatTurn).toHaveBeenCalledWith(expect.objectContaining({
    session: "dashboard-chat", profile: "work", retry_of: "failed-id",
    submission_id: expect.not.stringMatching(/^failed-id$/),
  }), expect.any(Object), expect.anything());
  expect(container.textContent?.match(/original prompt/g)).toHaveLength(1);
  expect(container.textContent).toContain("retried answer");
  expect(window.sessionStorage.getItem(pendingKey)).toBeNull();
});

it("continues a named legacy history and reuses the request after a lost response", async () => {
  profileScope.profile = "work";
  apiMocks.continueChatHistory.mockClear();
  apiMocks.continueChatHistory.mockRejectedValueOnce(new Error("Response lost"));
  const legacy = { id: "dashboard-legacy", source: "dashboard" };
  apiMocks.getChatSession.mockResolvedValueOnce({
    session: legacy,
    messages: [],
    message_count: 0,
    meta: {},
  });
  await renderChatWithProbe("/qubit-chat?profile=work&resume=dashboard-legacy");
  const copy = () => [...container.querySelectorAll("button")].find(
    (button) => button.textContent === "Continue in new chat",
  );
  await vi.waitFor(() => expect(copy()).toBeDefined());
  expect(container.querySelector('[aria-label="Message Qubit"]')).toBeNull();
  expect(container.querySelector('[aria-label="Continue this session in the /chat terminal"]')).toBeNull();
  await act(async () => copy()?.click());
  expect(container.textContent).toContain("Response lost");
  expect(container.querySelector('[aria-label="Message Qubit"]')).toBeNull();
  await act(async () => copy()?.click());
  expect(apiMocks.continueChatHistory).toHaveBeenCalledTimes(2);
  expect(apiMocks.continueChatHistory).toHaveBeenCalledWith("dashboard-legacy", "work", expect.any(String));
  expect(apiMocks.continueChatHistory.mock.calls[0]).toEqual(apiMocks.continueChatHistory.mock.calls[1]);
  expect(container.querySelector('[data-testid="location"]')?.textContent).toContain("resume=active-copy");
  await vi.waitFor(() => expect(container.querySelector('[aria-label="Message Qubit"]')).not.toBeNull());
});

describe("ChatPage New chat mint reliability", () => {
  it("mints exactly one session for a repeated New-chat press", async () => {
    // Regression: every press fired `createChatSession`, so a double click
    // minted two `dashboard-*` sessions and the panel could land on either.
    let resolveCreate!: (value: {
      session: { id: string };
      ok: boolean;
    }) => void;
    apiMocks.createChatSession.mockImplementationOnce(
      () => new Promise((resolve) => { resolveCreate = resolve; }),
    );

    await renderChatWithProbe("/qubit-chat?resume=voice-old");
    await vi.waitFor(() =>
      expect(
        container.querySelector('[aria-label="Start a new chat session"]'),
      ).not.toBeNull(),
    );

    await act(async () => {
      const btn = container.querySelector<HTMLButtonElement>(
        '[aria-label="Start a new chat session"]',
      );
      btn?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      btn?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      await Promise.resolve();
    });

    // The second press is coalesced while the first POST is in flight.
    expect(apiMocks.createChatSession).toHaveBeenCalledTimes(1);

    await act(async () => {
      resolveCreate({ session: { id: "fresh-one" }, ok: true });
      await Promise.resolve();
    });
    await vi.waitFor(() =>
      expect(
        container.querySelector('[data-testid="location"]')?.textContent,
      ).toContain("resume=fresh-one"),
    );
    expect(apiMocks.deleteChatSession).not.toHaveBeenCalled();
  });

  it("keeps a session picked while New chat is still minting", async () => {
    // Regression: a slow `createChatSession` response landed after the
    // operator had clicked another session, rewrote `?resume=` to the new
    // empty session, and yanked the transcript off the chosen conversation.
    let resolveCreate!: (value: {
      session: { id: string };
      ok: boolean;
    }) => void;
    apiMocks.createChatSession.mockImplementationOnce(
      () => new Promise((resolve) => { resolveCreate = resolve; }),
    );

    await renderChatWithProbe("/qubit-chat?resume=voice-old");
    await vi.waitFor(() =>
      expect(
        container.querySelector('[aria-label="Start a new chat session"]'),
      ).not.toBeNull(),
    );

    await act(async () => {
      container
        .querySelector<HTMLButtonElement>(
          '[aria-label="Start a new chat session"]',
        )
        ?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      await Promise.resolve();
    });

    // Pick a real session before the mint settles.
    await act(async () => {
      container
        .querySelector<HTMLButtonElement>('[data-testid="pick-session"]')
        ?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      await Promise.resolve();
    });
    await vi.waitFor(() =>
      expect(
        container.querySelector('[data-testid="location"]')?.textContent,
      ).toContain("resume=voice-picked"),
    );

    await act(async () => {
      resolveCreate({ session: { id: "fresh-stale" }, ok: true });
      await Promise.resolve();
    });

    // The pick still wins and the unused fresh row is cleaned up.
    await vi.waitFor(() =>
      expect(apiMocks.deleteChatSession).toHaveBeenCalledWith("fresh-stale"),
    );
    expect(
      container.querySelector('[data-testid="location"]')?.textContent,
    ).toContain("resume=voice-picked");
  });
});


it("delivers a ?learn handoff once and clears the URL param", async () => {
  streamChatTurn.mockResolvedValueOnce(undefined);
  await renderChatWithProbe("/qubit-chat?learn=docs%20notes&keep=1");
  await vi.waitFor(() => expect(streamChatTurn).toHaveBeenCalledTimes(1));
  expect(streamChatTurn.mock.calls[0][0]).toEqual(
    expect.objectContaining({ text: "/learn docs notes", session: "dashboard-chat" }),
  );
  await vi.waitFor(() => {
    const loc = container.querySelector('[data-testid="location"]')?.textContent ?? "";
    expect(loc).not.toContain("learn=");
    expect(loc).toContain("keep=1");
  });
  await new Promise((resolve) => setTimeout(resolve, 60));
  expect(streamChatTurn).toHaveBeenCalledTimes(1);
});
