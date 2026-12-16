// @vitest-environment jsdom
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import CronPage from "./CronPage";

const mocks = vi.hoisted(() => ({
  create: vi.fn(),
  targets: vi.fn(),
  setEnd: vi.fn(),
}));
vi.mock("@/lib/api", () => ({
  api: {
    getProfiles: async () => ({ profiles: [{ name: "default" }, { name: "second" }] }),
    getCronJobs: async () => [],
    getSkills: async () => [],
    getToolsets: async () => [],
    getModelOptions: async () => null,
    getCronDeliveryTargets: mocks.targets,
    createCronJob: mocks.create,
  },
}));
vi.mock("@/i18n", async () => {
  const { en } = await import("@/i18n/en");
  return { useI18n: () => ({ t: en, locale: "en" }) };
});
vi.mock("@/contexts/usePageHeader", () => ({ usePageHeader: () => ({ setEnd: mocks.setEnd }) }));
vi.mock("@/plugins", () => ({ PluginSlot: () => null }));
vi.mock("@/components/AutomationBlueprints", () => ({ AutomationBlueprints: () => null }));
vi.mock("@/components/sakuga-segmented", () => ({ SakugaSegmented: () => null }));
vi.mock("@/sakuga/ui", () => ({
  emitFx: vi.fn(),
  Button: ({ children, onClick, disabled }: { children: ReactNode; onClick: () => void; disabled: boolean }) =>
    <button disabled={disabled} onClick={onClick}>{children}</button>,
  Select: ({ id, value, options, onChange }: {
    id: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void;
  }) => <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
    {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>,
  Textarea: ({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) =>
    <textarea id={id} value={value} onChange={(e) => onChange(e.target.value)} />,
  Input: () => null, Checkbox: () => null, NumberField: () => null, SakugaLoading: () => null,
}));

let root: Root;
const field = (id: string) => document.querySelector<HTMLSelectElement | HTMLTextAreaElement>("#cron-" + id)!;
async function change(id: string, value: string) {
  const el = field(id);
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, value);
    el.dispatchEvent(new Event(id === "prompt" ? "input" : "change", { bubbles: true }));
  });
}
beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  mocks.targets.mockImplementation(async (profile: string) => ({
    targets: [{ id: profile, name: profile + " mailbox", home_target_set: true }],
  }));
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () => root.render(<CronPage />));
  await act(async () => document.querySelector("button")!.click());
});
afterEach(async () => {
  await act(async () => root.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("isolates drafts and drops stale catalog entries before another profile finishes loading", async () => {
  await change("prompt", "private instructions");
  await change("deliver", "default");
  expect(field("deliver").textContent).toContain("default mailbox");
  mocks.targets.mockReturnValueOnce(new Promise(() => {}));
  await change("profile", "second");
  expect(field("prompt").value).toBe("");
  expect(field("deliver").textContent).not.toContain("default mailbox");
  await change("prompt", "second draft");
  await change("profile", "default");
  expect(field("prompt").value).toBe("private instructions");
  expect(field("deliver").value).toBe("default");
});

it("keeps a newer draft open when an earlier approval succeeds", async () => {
  let approve!: () => void;
  mocks.create.mockReturnValueOnce(new Promise<void>(resolve => { approve = resolve; }));
  await change("prompt", "first draft");
  await act(async () => document.querySelector<HTMLButtonElement>('[role="dialog"] footer button:last-child')!.click());
  expect(mocks.create).toHaveBeenCalledWith(expect.objectContaining({ prompt: "first draft" }), "default");
  await change("prompt", "updated during approval");
  await act(async () => approve());
  expect(field("prompt").value).toBe("updated during approval");
});
