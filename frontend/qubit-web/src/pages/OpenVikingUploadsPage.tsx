/**
 * Open Viking uploads (`/open-viking/uploads`).
 *
 * Qubit-owned add-resource surface over the local context engine:
 * resource ingest and memory writes are staged and confirm-gated
 * through `@/lib/ocFamilyVikingApi` (`resource_add`, `memory_add`).
 * Nothing is sent without confirmation. A missing bridge row fails
 * honestly with reason — never invented success.
 *
 * Structure follows the shared settings contract
 * (`.settings-page` > `.settings-section` > `.settings-group` > `.settings-row`)
 * composed with the uniform Open Viking shell (`SettingsPageIntro`) and the
 * sibling-view switcher; the layout owns the page title (see ROUTE_TITLES),
 * so this page renders no `h1`.
 */

import { useCallback, useState } from "react";
import { useSearchParams } from "react-router";
import { Database, FolderUp } from "lucide-react";
import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { Button, Input, Tabs, Textarea, emitFx, showSakugaToast } from "@/sakuga/ui";
import {
  SettingsEmpty,
  SettingsPageIntro,
  SettingsRow,
  SettingsSection,
} from "@/components/viking-settings";
import {
  addVikingMemory,
  addVikingResource,
  isBridgeRowMissing,
  refusalOrError,
} from "@/lib/ocFamilyVikingApi";

type Tab = "resource" | "memory";

const TABS = [
  { key: "resource", label: "Add resource", icon: FolderUp },
  { key: "memory", label: "Add memory", icon: Database },
] as const;

/** A staged write kept in page memory after it settles. This is a real
 *  record of what this session sent — never a fabricated history. */
interface StagedWrite {
  kind: Tab;
  label: string;
  at: string;
}

export default function OpenVikingUploadsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const tab: Tab = searchParams.get("tab") === "memory" ? "memory" : "resource";
  const [uri, setUri] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState(false);
  const [staged, setStaged] = useState<StagedWrite[]>([]);

  // Staged confirm gate: the write is refused unless the operator approves
  // it explicitly. Uses the platform confirm primitive so the gate is a real
  // round-trip in the browser and stubbable in tests — never a silent send.
  const askConfirm = useCallback((description: string) => {
    return Promise.resolve(
      typeof window !== "undefined" && typeof window.confirm === "function"
        ? window.confirm(description)
        : false,
    );
  }, []);

  function recordStaged(kind: Tab, label: string) {
    setStaged((prev) => [{ kind, label, at: new Date().toLocaleTimeString() }, ...prev].slice(0, 20));
  }

  async function submitResource() {
    const value = uri.trim();
    if (!value || busy) return;
    setBusy(true);
    setNotice("");
    setFailed("");
    try {
      const input = { uri: value, title: title.trim() || undefined };
      const ok = await askConfirm(
        `Save a local reference to ${value}? A resource with the same filename will be replaced.`,
      );
      if (!ok) return;
      await addVikingResource(input, () => true);
      setNotice("Resource reference saved.");
      showSakugaToast("Resource reference saved.");
      emitFx("success");
      recordStaged("resource", title.trim() || value);
      setUri("");
      setTitle("");
    } catch (e) {
      const message = isBridgeRowMissing(e)
        ? "Bridge row missing — resource ingest isn't served by the local engine yet."
        : refusalOrError(e, "Could not save the resource reference.");
      setFailed(message);
      showSakugaToast(message);
        emitFx("error");
    } finally {
      setBusy(false);
    }
  }

  async function submitMemory() {
    const value = text.trim();
    if (!value || busy) return;
    setBusy(true);
    setNotice("");
    setFailed("");
    try {
      const ok = await askConfirm(
        "Stage this note into the local context engine? Nothing is sent until you confirm.",
      );
      if (!ok) return;
      await addVikingMemory({ text: value }, () => true);
      setNotice("Memory saved.");
      showSakugaToast("Memory saved.");
      emitFx("success");
      recordStaged("memory", value.length > 60 ? `${value.slice(0, 57)}…` : value);
      setText("");
    } catch (e) {
      const message = isBridgeRowMissing(e)
        ? "Bridge row missing — memory writes aren't served by the local engine yet."
        : refusalOrError(e, "Could not save the memory.");
      setFailed(message);
      showSakugaToast(message);
        emitFx("error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="qb-upstream viking-settings settings-page settings-page--wide" data-testid="open-viking-uploads-page">
      <SettingsPageIntro currentPath="/open-viking/uploads" showSubnav>
        Save a resource reference or append a note to local memory.
      </SettingsPageIntro>

      <SettingsSection
        title="Write mode"
        ariaLabel="Upload type"
      >
        <Tabs
          label="Write mode"
          options={TABS.map((t) => ({ value: t.key, label: t.label }))}
          selected={tab === "memory" ? 1 : 0}
          onChange={(detail) => {
            const next: Tab = detail.value === "memory" ? "memory" : "resource";
            if (next === tab) return;
            const query = new URLSearchParams(searchParams);
            if (next === "memory") query.set("tab", "memory");
            else query.delete("tab");
            setSearchParams(query);
          }}
        />
      </SettingsSection>

      {notice && (
        <p className="callout" role="status">
          {notice}
        </p>
      )}
      {failed && (
        <p className="callout danger" role="alert">
          {failed}
        </p>
      )}

      <SettingsSection
        title={tab === "resource" ? "Add resource" : "Add memory"}
        description={
          tab === "resource"
            ? "Save the URI and title as a local reference. Linked content stays at its original location."
            : "Append a note to user memory."
        }
        ariaLabel={tab === "resource" ? "Add resource" : "Add memory"}
      >
        {tab === "resource" ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitResource();
            }}
          >
            <SettingsRow
              stacked
              title="Resource URI"
              description="A viking:// path or an https:// link."
              control={
                <Input
                  id="viking-upload-uri"
                  label="Resource URI"
                  className="qsk-field font-courier"
                  placeholder="viking://… or https://…"
                  value={uri}
                  onChange={setUri}
                  disabled={busy}
                />
              }
            />
            <SettingsRow
              stacked
              title="Title"
              description="Optional label shown in the context tree."
              control={
                <Input
                  id="viking-upload-title"
                  label="Resource title"
                  className="qsk-field"
                  value={title}
                  onChange={setTitle}
                  disabled={busy}
                />
              }
            />
            <SettingsRow
              className="settings-row--actions"
              control={
                <Button type="submit" className="uppercase" disabled={busy}>
                  {busy ? <Spinner /> : <FolderUp className="h-4 w-4" aria-hidden />}
                  {busy ? "Staging…" : "Add resource"}
                </Button>
              }
            />
          </form>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitMemory();
            }}
          >
            <SettingsRow
              stacked
              title="Memory text"
              description="A single fact or preference worth remembering."
              control={
                <Textarea
                  label="Memory text"
                  id="viking-memory-text"
                  rows={4}
                  value={text}
                  onChange={(v) => setText(v)}
                  disabled={busy}
                />
              }
            />
            <SettingsRow
              className="settings-row--actions"
              control={
                <Button type="submit" className="uppercase" disabled={busy}>
                  {busy ? <Spinner /> : <Database className="h-4 w-4" aria-hidden />}
                  {busy ? "Staging…" : "Add memory"}
                </Button>
              }
            />
          </form>
        )}
      </SettingsSection>

      <SettingsSection
        title="Saved this session"
        description="Recent writes from this page. Cleared on reload."
        count={staged.length}
        ariaLabel="Saved this session"
      >
        {staged.length === 0 ? (
          <SettingsEmpty>
            No saved items yet.
          </SettingsEmpty>
        ) : (
          <div data-testid="viking-staged">
            {staged.map((row, i) => (
              <SettingsRow
                key={`${row.kind}-${row.at}-${i}`}
                title={row.label}
                description={
                  <span className="flex flex-wrap items-center gap-2">
                    <span>{row.kind === "resource" ? "resource" : "memory"}</span>
                    <span className="settings-row__value settings-row__value--mono">{row.at}</span>
                  </span>
                }
              />
            ))}
          </div>
        )}
      </SettingsSection>

    </div>
  );
}
