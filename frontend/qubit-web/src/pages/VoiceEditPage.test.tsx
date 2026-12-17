// @vitest-environment jsdom
/** VoiceEditPage — settings load, opt-in toggle, prompt restore, command help. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "./sakuga-test-dom";
import { clickSakuga, sakugaInnerAll, typeIntoSakuga, waitForSakuga } from "@qubit/shared/sakuga";
import type { VoiceEditSettings } from "@/lib/voiceEdit";

const CATALOG = {
  ok: true,
  groups: [
    {
      id: "local",
      title: "This machine (local actions)",
      intro: "",
      items: [
        {
          name: "open_website",
          desc: "open a website in the browser",
          examples: [{ text: "open youtube", verified: true }],
          confirm: false,
        },
      ],
    },
    {
      id: "dictation",
      title: "Dictation & edits",
      intro: "",
      items: [
        {
          name: "dictate",
          desc: "type words verbatim",
          examples: [{ text: "Qubit, type this for me: buy milk", verified: true }],
          confirm: false,
        },
      ],
    },
  ],
  custom_commands: [],
  custom_actions: ["open_website", "play_youtube", "open_app", "open_document"],
};

const mocks = vi.hoisted(() => ({
  settings: vi.fn(),
  log: vi.fn(),
  commands: vi.fn(),
  saveSettings: vi.fn(),
  restore: vi.fn(),
  exportSettings: vi.fn(),
  importSettings: vi.fn(),
  begin: vi.fn(),
  capture: vi.fn(),
  transform: vi.fn(),
  edit: vi.fn(),
  retry: vi.fn(),
  apply: vi.fn(),
  revert: vi.fn(),
  cancel: vi.fn(),
}));

vi.mock("@/lib/voiceEdit", async () => {
  const actual = await vi.importActual<typeof import("@/lib/voiceEdit")>(
    "@/lib/voiceEdit",
  );
  return { ...actual, voiceEdit: mocks };
});
vi.mock("@/lib/clipboard", () => ({ copyTextToClipboard: vi.fn(async () => true) }));

function settings(over: Partial<VoiceEditSettings> = {}): VoiceEditSettings {
  return {
    enabled: false,
    routing: "auto",
    local_profile: "qubit-brain4",
    api_profile: "",
    allow_api: true,
    confirm_before_replace: true,
    auto_send: false,
    insertion_method: "clipboard_paste",
    default_prompt: "clarify",
    asr_device: "",
    stt_engine: "",
    hotkey_mode: "hold",
    request_ttl_s: 300,
    per_app: {},
    prompt_versions: { clarify: "1" },
    prompts: [
      {
        action: "clarify",
        title: "Clear for LLM",
        version: "1",
        text: "Rewrite the selected text so another language model can understand it.",
        customized: false,
        effective_text: "Rewrite the selected text so another language model can understand it.",
      },
    ],
    ...over,
  };
}

let container: HTMLDivElement;
let root: Root;
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flush() {
  await act(async () => {
    await Promise.resolve();
  });
}

beforeEach(() => {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  mocks.log.mockResolvedValue({
    ok: true,
    events: [
      { ts: 2, event: "voice_edit.wake.command", chars: 41, engine: "kws" },
      { ts: 3, event: "qubit_compat.voice_edit.dictate", chars: 24,
        explicit: true },
    ],
    summary: { count: 2, errors: 0, last_error: null, last_event: null },
  });
  mocks.commands.mockResolvedValue(CATALOG);
});

afterEach(() => {
  act(() => root?.unmount());
  container.remove();
  vi.clearAllMocks();
});

describe("VoiceEditPage", () => {
  it("renders settings and the type-this-for-me command help", async () => {
    mocks.settings.mockResolvedValue({ settings: settings() });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    expect(container.textContent).toContain("Voice Typing & Editing");
    expect(container.textContent).toContain("Qubit, type this for me:");
    expect(container.textContent).toContain("Clear for LLM");
  });

  it("shows the voice activity log with metadata only", async () => {
    mocks.settings.mockResolvedValue({ settings: settings() });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    expect(container.querySelector('[data-testid="voice-edit-log"]')).toBeTruthy();
    const rows = container.querySelectorAll('[data-testid="voice-log-row"]');
    expect(rows.length).toBe(2);
    const text = container.querySelector('[data-testid="voice-edit-log"]')?.textContent ?? "";
    expect(text).toContain("wake.command");
    expect(text).toContain("chars=41");
    expect(text).toContain("dictate");
    expect(mocks.log).toHaveBeenCalled();
  });

  it("opts in through the enable checkbox", async () => {
    mocks.settings.mockResolvedValue({ settings: settings() });
    mocks.saveSettings.mockResolvedValue({ settings: settings({ enabled: true }) });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    const box = container.querySelector('[data-testid="voice-edit-enabled"]');
    await waitForSakuga(box);
    await act(async () => {
      clickSakuga(box, "input");
      await Promise.resolve();
    });
    expect(mocks.saveSettings).toHaveBeenCalledWith({ enabled: true });
    expect(container.textContent).toContain("qubit-voice-typing");
  });

  it("renders the STT mode/model and router controls from settings", async () => {
    mocks.settings.mockResolvedValue({
      settings: settings({
        stt_mode: "streaming",
        stt_model: "medium",
        router: "brain",
      }),
    });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    const mode = container.querySelector('[data-testid="voice-edit-stt-mode"]');
    const model = container.querySelector('[data-testid="voice-edit-stt-model"]');
    const router = container.querySelector('[data-testid="voice-edit-router"]');
    expect(mode?.textContent).toContain("Streaming (live interim)");
    expect(model?.textContent).toContain("medium ≈ 1.5 GB RAM/VRAM");
    expect(router?.textContent).toContain("Brain (local model)");
    const modelTrigger = model?.querySelector<HTMLButtonElement>('button[role="combobox"]');
    await act(async () => modelTrigger?.click());
    const modelList = document.querySelector("sakuga-radio");
    await waitForSakuga(modelList);
    expect(modelList?.shadowRoot?.textContent).toContain("small ≈ 0.5 GB RAM/VRAM");
    await act(async () => modelTrigger?.click());
    expect(container.textContent).toContain(
      "never bypasses confirmation or e-stop",
    );
  });

  it("saves the STT mode through the existing settings PUT", async () => {
    mocks.settings.mockResolvedValue({ settings: settings() });
    mocks.saveSettings.mockResolvedValue({
      settings: settings({ stt_mode: "streaming" }),
    });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    const mode = container.querySelector('[data-testid="voice-edit-stt-mode"]');
    await chooseOption(mode, "streaming");
    expect(mocks.saveSettings).toHaveBeenCalledWith({ stt_mode: "streaming" });
  });

  it("saves the router selection through the existing settings PUT", async () => {
    mocks.settings.mockResolvedValue({ settings: settings() });
    mocks.saveSettings.mockResolvedValue({
      settings: settings({ router: "brain" }),
    });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    const router = container.querySelector('[data-testid="voice-edit-router"]');
    await chooseOption(router, "brain");
    expect(mocks.saveSettings).toHaveBeenCalledWith({ router: "brain" });
  });

  it("renders the live commands catalog with example phrases", async () => {
    mocks.settings.mockResolvedValue({ settings: settings() });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    expect(mocks.commands).toHaveBeenCalled();
    expect(container.querySelector('[data-testid="voice-edit-commands"]')).toBeTruthy();
    expect(container.textContent).toContain("open_website");
    expect(container.textContent).toContain("open youtube");
  });

  async function setInput(el: Element | null, value: string) {
    if (!el) throw new Error("missing input");
    await waitForSakuga(el);
    typeIntoSakuga(el, value);
  }

  async function chooseOption(host: Element | null, value: string) {
    if (!host) throw new Error("missing select");
    const trigger = host.querySelector<HTMLButtonElement>('button[role="combobox"]');
    if (!trigger) throw new Error("missing select trigger");
    await act(async () => trigger.click());
    const radio = document.querySelector("sakuga-radio");
    await waitForSakuga(radio);
    const option = sakugaInnerAll<HTMLInputElement>(radio, "input").find((i) => i.value === `:${value}`);
    if (!option) throw new Error(`missing option ${value}`);
    await act(async () => {
      option.click();
      await Promise.resolve();
    });
  }

  it("adds a custom shortcut through the settings PUT", async () => {
    mocks.settings.mockResolvedValue({ settings: settings() });
    mocks.saveSettings.mockResolvedValue({ settings: settings() });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    const phrase = container.querySelector('[data-testid="voice-edit-alias-phrase"]');
    const target = container.querySelector('[data-testid="voice-edit-alias-target"]');
    await act(async () => {
      await setInput(phrase, "open my dashboard");
      await setInput(target, "https://example.com");
      await Promise.resolve();
    });
    const add = container.querySelector(
      '[data-testid="voice-edit-alias-add"]',
    ) as HTMLButtonElement;
    expect(add.disabled).toBe(false);
    await act(async () => {
      add.click();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(mocks.saveSettings).toHaveBeenCalledWith({
      custom_commands: [
        {
          phrase: "open my dashboard",
          action: "open_website",
          target: "https://example.com",
        },
      ],
    });
  });

  it("deletes a custom shortcut through the settings PUT", async () => {
    const alias = {
      phrase: "open my dashboard",
      action: "open_website",
      target: "https://example.com",
    };
    mocks.settings.mockResolvedValue({ settings: settings() });
    mocks.commands.mockResolvedValue({ ...CATALOG, custom_commands: [alias] });
    mocks.saveSettings.mockResolvedValue({ settings: settings() });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    expect(
      container.querySelector('[data-testid="voice-edit-alias-row-0"]'),
    ).toBeTruthy();
    const del = container.querySelector(
      '[data-testid="voice-edit-alias-delete-0"]',
    ) as HTMLButtonElement;
    await act(async () => {
      del.click();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(mocks.saveSettings).toHaveBeenCalledWith({ custom_commands: [] });
    mocks.commands.mockResolvedValue(CATALOG);
  });

  it("shows a dictation transcript from the try-it panel", async () => {
    mocks.settings.mockResolvedValue({ settings: settings({ enabled: true }) });
    mocks.begin.mockResolvedValue({ request_id: "r1" });
    mocks.capture.mockResolvedValue({ selection: {}, target_app: "" });
    mocks.transform.mockResolvedValue({
      ok: true,
      mode: "dictate",
      transcript: "typed by voice",
      request_id: "r1",
    });
    const { default: VoiceEditPage } = await import("./VoiceEditPage");
    await act(async () => root.render(<VoiceEditPage />));
    await flush();
    const run = container.querySelector(
      '[data-testid="voice-edit-run"]',
    ) as HTMLButtonElement;
    await act(async () => {
      run.click();
      await Promise.resolve();
      await Promise.resolve();
    });
    const ta = container
      .querySelector('[data-testid="voice-edit-original-input"]')
      ?.querySelector("textarea") as HTMLTextAreaElement;
    expect(ta.value).toBe("typed by voice");
    expect(mocks.transform).toHaveBeenCalled();
  });
});

describe("voice settings recovery", () => {
  it("recovers from a stalled read and ignores its late result", async () => {
    const { default: Page } = await import("./VoiceEditPage");
    vi.useFakeTimers();
    try {
      let resolve!: (value: unknown) => void;
      mocks.settings.mockReturnValueOnce(new Promise((done) => { resolve = done; }))
        .mockResolvedValue({ settings: settings() });
      await act(async () => root.render(<Page />));
      await act(async () => { await vi.advanceTimersByTimeAsync(15000); });
      expect(mocks.settings.mock.calls[0][0].aborted).toBe(true);
      expect(container.querySelector('[role="alert"]')?.textContent).toContain("too long");
      expect(container.textContent).not.toContain("Loading…");
      const retry = container.querySelector<HTMLElement>('[data-testid="voice-edit-retry-settings"]')!;
      await act(async () => retry.click());
      expect(document.activeElement).toBe(container.querySelector("h2"));
      await act(async () => resolve({settings:settings({prompts:[]})}));
      expect(container.textContent).toContain("Clear for LLM");
    } finally {
      vi.useRealTimers();
    }
  });

  it.each([
    ["clarify", true], ["clarify", false], ["all", true], ["all", false],
  ] as const)("reads back restore %s, customized=%s", async (action, customized) => {
    const { default: Page } = await import("./VoiceEditPage");
    const prompt = settings().prompts[0];
    mocks.settings.mockResolvedValueOnce({settings:settings({prompts:[{...prompt,customized:true}]})})
      .mockResolvedValue({settings:settings({prompts:[{...prompt,customized}]})});
    mocks.restore.mockResolvedValue({settings:settings()});
    await act(async () => root.render(<Page />));
    const button = container.querySelector<HTMLElement>(`[data-testid="voice-edit-restore-${action}"]`)!;
    await act(async () => button.click());
    expect(mocks.restore).toHaveBeenCalledWith(action === "all" ? undefined : action);
    expect(mocks.settings).toHaveBeenCalledTimes(2);
    expect(container.textContent).toContain(customized ? "Could not verify" : action === "all" ? "defaults restored" : "default restored");
  });
});
