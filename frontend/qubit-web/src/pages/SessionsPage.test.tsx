// @vitest-environment jsdom
import { act } from "react";
import "./sakuga-test-dom";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({
  getSessions: vi.fn(),
  getSessionMessages: vi.fn(),
  getEmptySessionsCount: vi.fn(),
  getStatus: vi.fn(),
  searchSessions: vi.fn(),
  importSessions: vi.fn(),
  exportSessionUrl: vi.fn(),
  renameSession: vi.fn(),
  pruneSessions: vi.fn(),
  deleteSession: vi.fn(),
  deleteEmptySessions: vi.fn(),
  bulkDeleteSessions: vi.fn(),
  restoreSession: vi.fn(),
  getProfiles: vi.fn(),
  getActiveProfile: vi.fn(),
  getSessionStats: vi.fn(),
}));

// SakugaInput is a shadow-DOM custom element; node tests cannot upgrade it, so
// swap only Input for a native <input> while every other Sakuga surface stays
// real. This keeps the rename field's value/change contract testable.
vi.mock("@/sakuga/ui", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/sakuga/ui")>();
  const { createElement } = await import("react");
  return {
    ...actual,
    Input: (props: {
      label?: string;
      value?: string;
      placeholder?: string;
      className?: string;
      disabled?: boolean;
      onChange?: (value: string) => void;
      onKeyDown?: (event: { key: string }) => void;
      [key: string]: unknown;
    }) => createElement("input", {
      "aria-label": props.label,
      "data-testid": props["data-testid"],
      value: props.value,
      placeholder: props.placeholder,
      className: props.className,
      disabled: props.disabled,
      onChange: (event: { target: { value: string } }) => props.onChange?.(event.target.value),
      onKeyDown: props.onKeyDown,
    }),
  };
});

vi.mock("@/lib/api", () => ({
  api: apiMocks,
  runMutationWithConfirm: <T,>(call: () => Promise<T>) => call(),
  // ProfileProvider mirrors its selection into the api module.
  setManagementProfile: vi.fn(),
  getManagementProfile: vi.fn(() => ""),
}));
vi.mock("@/components/PlatformsCard", () => ({ PlatformsCard: () => null }));
vi.mock("@/components/Markdown", () => ({
  Markdown: ({ content }: { content?: unknown }) => (
    <span>{content == null ? "" : String(content)}</span>
  ),
}));

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function waitFor(cond: () => boolean, timeoutMs = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > timeoutMs) throw new Error("waitFor: condition never became true");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  }
}

function click(el: Element | null) {
  if (!el) throw new Error("element not rendered");
  el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
}

const button = (label: string) => document.querySelector(`[aria-label="${label}"]`);

async function renderSessionsPage(
  rows: Record<string, unknown>[],
  overviewRows: Record<string, unknown>[] = [],
) {
  // Page list uses limit 20; the overview tab's recent-cards fetch uses 50 —
  // pass `overviewRows` to exercise the Overview panel, otherwise it stays
  // empty and the page falls back to the History list.
  apiMocks.getSessions.mockImplementation(async (limit: number) => ({
    sessions: limit >= 50 ? overviewRows : rows,
    total: limit >= 50 ? overviewRows.length : rows.length,
    limit,
    offset: 0,
  }));
  const [{ default: SessionsPage }, { I18nProvider }, { SystemActionsProvider }, { ProfileProvider }, { PageHeaderProvider }] =
    await Promise.all([
      import("./SessionsPage"),
      import("@/i18n"),
      import("@/contexts/SystemActions"),
      import("@/contexts/ProfileProvider"),
      import("@/contexts/PageHeaderProvider"),
    ]);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () =>
    root.render(
      <I18nProvider>
        <MemoryRouter>
          <SystemActionsProvider>
            <ProfileProvider>
              <PageHeaderProvider pluginTabs={[]}>
                <SessionsPage />
              </PageHeaderProvider>
            </ProfileProvider>
          </SystemActionsProvider>
        </MemoryRouter>
      </I18nProvider>,
    ),
  );
  await waitFor(() => Boolean(button("Session source")));
}

beforeEach(() => {
  for (const fn of Object.values(apiMocks)) fn.mockReset();
  apiMocks.getStatus.mockResolvedValue({});
  apiMocks.getEmptySessionsCount.mockResolvedValue({ count: 0 });
  apiMocks.getProfiles.mockResolvedValue({ profiles: [] });
  // active === current keeps the management profile "" — the precondition
  // under which an unstamped request hits the process's own store.
  apiMocks.getActiveProfile.mockResolvedValue({ current: "default", active: "default" });
  apiMocks.getSessionStats.mockResolvedValue({ by_source: {} });
  apiMocks.getSessionMessages.mockResolvedValue({ messages: [] });
  apiMocks.deleteSession.mockResolvedValue({ ok: true });
  apiMocks.renameSession.mockResolvedValue({ ok: true, title: "Renamed" });
  apiMocks.restoreSession.mockResolvedValue({ ok: true });
  apiMocks.exportSessionUrl.mockReturnValue("/api/sessions/x/export");
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 500 })));
  vi.stubGlobal("ResizeObserver", class { disconnect() {} observe() {} unobserve() {} });
  // gsap ticks through rAF; a synchronous callback recurses to death.
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => setTimeout(() => cb(0), 0) as unknown as number);
  vi.stubGlobal("cancelAnimationFrame", (id: number) => clearTimeout(id));
  vi.stubGlobal("matchMedia", () => ({ addEventListener() {}, matches: false, media: "", removeEventListener() {} }));
  sessionStorage.clear();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  vi.unstubAllGlobals();
});

describe("SessionsPage per-row profile routing (#99387)", () => {
  it("sends every per-row request to the row's owning profile, not the management default", async () => {
    await renderSessionsPage([
      { id: "sid-guanli", profile: "guanli", source: "cli", model: null, title: "Managed", started_at: 1, ended_at: null,
        last_active: 1, is_active: false, message_count: 2, tool_call_count: 0, input_tokens: 1, output_tokens: 1, preview: "hi" },
    ]);

    // expand → transcript read
    await act(async () => click(button("Delete session")!.closest("div.cursor-pointer")));
    await waitFor(() => apiMocks.getSessionMessages.mock.calls.length > 0);
    expect(apiMocks.getSessionMessages).toHaveBeenCalledWith("sid-guanli", "guanli");

    await act(async () => click(button("Export session")));
    expect(apiMocks.exportSessionUrl).toHaveBeenCalledWith("sid-guanli", "guanli");

    await act(async () => click(button("Rename session")));
    const input = document.querySelector<HTMLInputElement>('input[placeholder="Session title"]');
    if (!input) throw new Error("rename input not rendered");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "Renamed");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => click(button("Save title")));
    expect(apiMocks.renameSession).toHaveBeenCalledWith("sid-guanli", "Renamed", "guanli");

    await act(async () => click(button("Delete session")));
    await waitFor(() => Boolean(document.querySelector('[role="alertdialog"]')));
    const confirm = Array.from(document.querySelectorAll('[role="alertdialog"] button')).find(
      (b) => b.textContent?.trim() === "Delete",
    );
    await act(async () => click(confirm ?? null));
    expect(apiMocks.deleteSession).toHaveBeenCalledWith("sid-guanli", "guanli");
  });
});

describe("SessionsPage archived rows", () => {
  it("renders a Restore control that un-archives via the canonical chat-session store", async () => {
    await renderSessionsPage([
      {
        id: "sid-archived",
        profile: null,
        source: "qubit-chat",
        model: null,
        title: "Archived one",
        started_at: 1,
        ended_at: null,
        last_active: 1,
        is_active: false,
        archived: true,
        message_count: 1,
        tool_call_count: 0,
        input_tokens: 1,
        output_tokens: 1,
        preview: "hi",
      },
    ]);

    await act(async () => click(button("Show archived")));
    await waitFor(() => apiMocks.getSessions.mock.calls.some(
      ([, , options]) => options?.archived === "only",
    ));
    const restore = button("Restore session");
    expect(restore).not.toBeNull();
    // An archived row offers Restore, not Delete/Rename.
    expect(button("Delete session")).toBeNull();

    await act(async () => click(restore));
    expect(apiMocks.restoreSession).toHaveBeenCalledWith("sid-archived", "current");
  });
});

/**
 * The Overview "Recent Sessions" card used to be inert metadata that looked
 * like an expandable History row (a dead affordance). It must open the
 * transcript on click.
 */
describe("SessionsPage overview recent-session cards", () => {
  const overviewRow = () => [
    {
      id: "sid-recent",
      profile: null,
      source: "cli",
      model: "prov/model",
      title: "Recent one",
      started_at: 1,
      ended_at: null,
      last_active: 1,
      is_active: false,
      message_count: 2,
      tool_call_count: 0,
      input_tokens: 0,
      output_tokens: 0,
      preview: "hello",
    },
  ];

  it("opens the transcript when a recent-session card is clicked", async () => {
    await renderSessionsPage([], overviewRow());
    const card = document.querySelector(
      '[data-testid="recent-session-sid-recent"]',
    );
    expect(card).not.toBeNull();
    const trigger = card?.querySelector<HTMLElement>('[role="button"]');
    expect(trigger).not.toBeNull();

    await act(async () => click(trigger ?? null));
    await waitFor(() => apiMocks.getSessionMessages.mock.calls.length > 0);
    expect(apiMocks.getSessionMessages).toHaveBeenCalledWith("sid-recent", null);
    expect(trigger?.getAttribute("aria-expanded")).toBe("true");
  });

  // The overview used to drop every live session (`.filter((s) => !s.is_active)`),
  // so the conversation the operator was actually in never appeared in "Recent
  // sessions". It must still appear — but the owner's ordering rule is LAST
  // WORKED ON, not live-first: a closed session touched more recently outranks
  // a live one that has been idle longer.
  it("shows an active session, ordered by last work not by live state", async () => {
    const live = {
      id: "sid-live", profile: null, source: "tui", model: "prov/model",
      title: "Live one", started_at: 5, ended_at: null, last_active: 5,
      is_active: true, message_count: 9, tool_call_count: 0,
      input_tokens: 0, output_tokens: 0, preview: "live",
    };
    const closed = {
      id: "sid-closed", profile: null, source: "cli", model: null,
      title: "Closed one", started_at: 9, ended_at: 9, last_active: 9,
      is_active: false, message_count: 3, tool_call_count: 0,
      input_tokens: 0, output_tokens: 0, preview: "closed",
    };
    await renderSessionsPage([], [closed, live]);
    const cards = Array.from(
      document.querySelectorAll('[data-testid^="recent-session-"]'),
    ).map((n) => n.getAttribute("data-testid"));
    expect(cards).toContain("recent-session-sid-live");
    // last_active 9 (closed) > 5 (live) -> the one worked on most recently leads.
    expect(cards[0]).toBe("recent-session-sid-closed");
  });

  it("orders the History list by last worked on, not start time", async () => {
    // The owner's report: a session worked on for hours sank below newer ones
    // that finished faster, because rows were ordered by creation. Sort is by
    // last_active even if the server ever returns creation order.
    const oldButActive = {
      id: "sid-old", profile: null, source: "tui", model: null,
      title: "Long session", started_at: 1, ended_at: null,
      last_active: 900, is_active: false, message_count: 400,
      tool_call_count: 0, input_tokens: 0, output_tokens: 0, preview: "p",
    };
    const newButDone = {
      id: "sid-new", profile: null, source: "voice", model: null,
      title: "Quick session", started_at: 800, ended_at: 850,
      last_active: 850, is_active: false, message_count: 4,
      tool_call_count: 0, input_tokens: 0, output_tokens: 0, preview: "q",
    };
    const middle = {
      id: "sid-mid", profile: null, source: "cli", model: null,
      title: "Middle session", started_at: 500, ended_at: null,
      last_active: 870, is_active: false, message_count: 12,
      tool_call_count: 0, input_tokens: 0, output_tokens: 0, preview: "r",
    };
    // Deliberately wrong server order (creation order).
    await renderSessionsPage([newButDone, middle, oldButActive]);
    await waitFor(() => Boolean(document.querySelector('[data-testid^="session-row-"]')));
    const titles = Array.from(document.querySelectorAll('[data-testid^="session-row-"]'))
      .map((n) => n.textContent || "");
    const idx = (t: string) => titles.findIndex((x) => x.includes(t));
    expect(idx("Long session")).toBeGreaterThanOrEqual(0);
    expect(idx("Long session")).toBeLessThan(idx("Middle session"));
    expect(idx("Middle session")).toBeLessThan(idx("Quick session"));
  });
});
describe("SessionsPage tab families + source popover dismissal", () => {
  const segments = () => Array.from(
    document.querySelectorAll<HTMLElement>('[role="radiogroup"] > sakuga-button'),
  ).filter(host => host.shadowRoot?.querySelector('button[role="radio"]'));

  const oneRow = () => [
    { id: "sid-1", profile: null, source: "cli", model: null, title: "One", started_at: 1,
      ended_at: null, last_active: 1, is_active: false, message_count: 1,
      tool_call_count: 0, input_tokens: 0, output_tokens: 0, preview: "hi" },
  ];

  it("renders the Chats/Automation/All and Overview/History tab families", async () => {
    await renderSessionsPage(oneRow());
    const labels = segments().map(
      (node) => node.textContent?.trim(),
    );
    expect(labels).toEqual(
      expect.arrayContaining([
        "Chats",
        "Automation",
        "All",
        "Overview",
        "History",
      ]),
    );
  });

  it("keeps keyboard focus on the category while its results are loading", async () => {
    await renderSessionsPage(oneRow());
    let finish!: () => void;
    const pending = new Promise(resolve => {
      finish = () => resolve({ sessions: [], total: 0 });
    });
    // The overview also refreshes on category changes, independently of the list.
    apiMocks.getSessions.mockImplementation((limit: number) =>
      limit >= 50 ? Promise.resolve({ sessions: [], total: 0 }) : pending,
    );
    const [chats, automation] = segments();
    const button = chats.shadowRoot!.querySelector("button")!;
    button.focus();
    await act(async () => {
      button.dispatchEvent(new KeyboardEvent("keydown", {
        key: "ArrowRight", bubbles: true, composed: true,
      }));
    });
    expect(document.querySelector('[aria-busy="true"]')).toBeTruthy();
    expect(document.activeElement).toBe(automation);
    await act(async () => finish());
    expect(document.activeElement).toBe(automation);
    expect(automation.getAttribute("aria-checked")).toBe("true");
  });

  it("switches between the Overview and History panels", async () => {
    await renderSessionsPage(oneRow(), oneRow());
    const radios = segments();
    const overview = radios.find((n) => n.textContent?.trim() === "Overview")!;
    const history = radios.find((n) => n.textContent?.trim() === "History")!;
    expect(overview).toBeTruthy();
    expect(history).toBeTruthy();

    await act(async () => click(overview));
    expect(overview.getAttribute("aria-checked")).toBe("true");
    expect(history.getAttribute("aria-checked")).toBe("false");

    await act(async () => click(history));
    expect(history.getAttribute("aria-checked")).toBe("true");
    expect(overview.getAttribute("aria-checked")).toBe("false");
  });

  it("applies a source check once when the shadow label also clicks its input", async () => {
    apiMocks.getSessionStats.mockResolvedValue({ by_source: { cli: 1, tui: 2 } });
    await renderSessionsPage(oneRow());
    await act(async () => click(button("Session source")));
    const check = document.querySelector<HTMLElement>("[popover] sakuga-checkbox")!;
    const label = check.shadowRoot!.querySelector("label")!;
    expect(check.getAttribute("aria-checked")).toBe("true");
    await act(async () => label.click());
    expect(check.getAttribute("aria-checked")).toBe("false");
    await act(async () => label.click());
    expect(check.getAttribute("aria-checked")).toBe("true");
  });

  it("dismisses the Session source popover on Escape", async () => {
    await renderSessionsPage(oneRow());
    const trigger = button("Session source");
    expect(trigger).toBeTruthy();
    expect(trigger!.getAttribute("aria-expanded")).toBe("false");

    await act(async () => click(trigger));
    expect(trigger!.getAttribute("aria-expanded")).toBe("true");

    await act(async () => {
      document.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
      );
    });
    expect(trigger!.getAttribute("aria-expanded")).toBe("false");
  });

  it("de-brands the automation exclusion list without dropping real automation sources", async () => {
    await renderSessionsPage(oneRow());
    await waitFor(() =>
      apiMocks.getSessions.mock.calls.some(
        (call) =>
          (call[2] as { excludeSources?: string[] } | undefined)?.excludeSources,
      ),
    );
    // Default category is "Chats", which excludes the automation sources.
    const call = apiMocks.getSessions.mock.calls.find(
      (c) => (c[2] as { excludeSources?: string[] } | undefined)?.excludeSources,
    )!;
    const excluded = (call[2] as { excludeSources: string[] }).excludeSources;
    // The dead legacy session-source id has no backend emitter and is gone.
    expect(excluded).not.toContain("hermes_flow");
    // Every real automation source is still excluded from the Chats view.
    expect(excluded).toEqual(
      expect.arrayContaining([
        "cron",
        "tool",
        "api_server",
        "acp",
        "vulcan_delegate",
        "webhook",
      ]),
    );
  });

  it("orders the History list by last-worked-on, not creation time", async () => {
    // Regression: the list used to request `order=created`, so a session
    // touched minutes ago sank below newer-but-idle automation rows and the
    // operator kept losing track of active work. Both the paginated list and
    // the overview poll must ask for `recent` (last_active desc).
    await renderSessionsPage(oneRow());
    await waitFor(() =>
      apiMocks.getSessions.mock.calls.some((call) => call[3] === "recent"),
    );
    const orders = apiMocks.getSessions.mock.calls.map((call) => call[3]);
    expect(orders.length).toBeGreaterThan(0);
    expect(orders.every((order) => order === "recent")).toBe(true);
  });
});

describe("structured reasoning rendering", () => {
  const reasoningSession = () => {
    apiMocks.getSessionMessages.mockResolvedValue({
      session_id: "sid-reasoning",
      messages: [
        { role: "user", content: "run the tool" },
        {
          role: "assistant",
          content:
            '<thinking>I will run the tool now. <action>tool_call</action><result>{"ok":true}</result></thinking> Done.',
        },
      ],
    });
    return [
      { id: "sid-reasoning", profile: "default", source: "cli", model: null, title: "Reasoning", started_at: 1,
        ended_at: null, last_active: 1, is_active: false, message_count: 2, tool_call_count: 0,
        input_tokens: 1, output_tokens: 1, preview: "run" },
    ];
  };

  async function expandFirstSession() {
    await act(async () => click(button("Delete session")!.closest("div.cursor-pointer")));
  }

  it("renders assistant reasoning as prose plus labeled code blocks, not raw wrapper tags", async () => {
    await renderSessionsPage(reasoningSession());
    await expandFirstSession();
    await waitFor(() => (document.body.textContent ?? "").includes("tool_call"));

    const text = document.body.textContent ?? "";
    // No raw wrapper tags cluttering the transcript — the core bug.
    expect(text).not.toContain("<thinking>");
    expect(text).not.toContain("</thinking>");
    expect(text).not.toContain("<action>");
    expect(text).not.toContain("</action>");
    expect(text).not.toContain("<result>");
    expect(text).not.toContain("</result>");
    expect(text).toContain("I will run the tool now.");
    expect(text).toContain('{"ok":true}');
    expect(text).toContain("Action");
    expect(text).toContain("Result");
    // Action and result payloads land in code blocks.
    expect(document.querySelectorAll("pre code").length).toBeGreaterThanOrEqual(2);
  });

  it("keeps literal known tags in user messages on the Markdown path", async () => {
    apiMocks.getSessionMessages.mockResolvedValue({
      session_id: "sid-reasoning",
      messages: [
        {
          role: "user",
          content: 'Please echo <action>tool_call</action> and <result>{"ok":true}</result> literally.',
        },
      ],
    });
    await renderSessionsPage([
      { id: "sid-reasoning", profile: "default", source: "cli", model: null, title: "Echo", started_at: 1,
        ended_at: null, last_active: 1, is_active: false, message_count: 1, tool_call_count: 0,
        input_tokens: 1, output_tokens: 1, preview: "echo" },
    ]);
    await expandFirstSession();
    await waitFor(() => (document.body.textContent ?? "").includes("Please echo"));

    const text = document.body.textContent ?? "";
    expect(text).toContain("<action>tool_call</action>");
    expect(text).toContain('<result>{"ok":true}</result>');
    expect(document.querySelectorAll("pre code").length).toBe(0);
  });
});
