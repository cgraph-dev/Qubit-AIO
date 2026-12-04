import { useEffect, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@nous-research/ui/ui/components/dialog";
import { Button } from "@/sakuga/ui";
import { ConfirmRequiredError, fetchJSON, settleConfirmation } from "@/lib/api";

const OBSIDIAN = "/api/plugins/obsidian-memory";
const selectClass = "w-full rounded-md border border-border bg-background px-3 py-2 text-sm";

type TrashResult = { trash_path: string; refreshed: boolean };
type TrashConfirmation = { receipt: { results: { result: TrashResult }[] } };

export function ObsidianTrashDialog({ open, onClose, onMoved }: {
  open: boolean;
  onClose: () => void;
  onMoved: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={(value) => { if (!value) onClose(); }}>
      <DialogContent className="w-[calc(100%_-_1rem)] max-h-[calc(100dvh_-_1rem)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Move an Obsidian note to trash</DialogTitle>
          <DialogDescription>Choose a vault and a note. Qubit keeps a recoverable copy in the vault.</DialogDescription>
        </DialogHeader>
        {open && <TrashForm onMoved={onMoved} />}
      </DialogContent>
    </Dialog>
  );
}

function TrashForm({ onMoved }: { onMoved: () => void }) {
  const [vaults, setVaults] = useState<{ name: string }[]>([]);
  const [vault, setVault] = useState("");
  const [notes, setNotes] = useState<{ path: string }[]>([]);
  const [note, setNote] = useState("");
  const [loadingVaults, setLoadingVaults] = useState(true);
  const [loadingNotes, setLoadingNotes] = useState(false);
  const [moving, setMoving] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<TrashResult | null>(null);

  useEffect(() => {
    const request = new AbortController();
    void fetchJSON<{ name: string }[]>(`${OBSIDIAN}/vaults`, { signal: request.signal })
      .then((rows) => { if (!request.signal.aborted) setVaults(rows); })
      .catch(() => { if (!request.signal.aborted) setError("Could not load vaults. Close and reopen this dialog to retry."); })
      .finally(() => { if (!request.signal.aborted) setLoadingVaults(false); });
    return () => request.abort();
  }, []);

  useEffect(() => {
    if (!vault) return;
    const request = new AbortController();
    void fetchJSON<{ path: string }[]>(`${OBSIDIAN}/notes?vault=${encodeURIComponent(vault)}`, { signal: request.signal })
      .then((rows) => { if (!request.signal.aborted) setNotes(rows); })
      .catch(() => { if (!request.signal.aborted) setError("Could not load notes. Choose the vault again to retry."); })
      .finally(() => { if (!request.signal.aborted) setLoadingNotes(false); });
    return () => request.abort();
  }, [vault]);

  async function moveNote() {
    setMoving(true);
    setError("");
    setResult(null);
    try {
      try {
        await fetchJSON(`${OBSIDIAN}/trash`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ vault, path: note }),
        });
        throw new Error("Missing approval request.");
      } catch (reason) {
        if (!(reason instanceof ConfirmRequiredError) || !reason.hasConfirmationId) throw reason;
        if (!window.confirm(reason.detail)) {
          await fetchJSON("/api/ops/cancel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ confirmation_id: reason.confirmationId }),
          });
          return;
        }
        const stat = await settleConfirmation<TrashConfirmation>(reason.confirmationId);
        const moved = stat.receipt.results[0].result;
        setResult(moved);
        setNotes((rows) => rows.filter((row) => row.path !== note));
        setNote("");
        onMoved();
      }
    } catch (reason) {
      setError(reason instanceof Error && !/^\d{3}:/.test(reason.message)
        ? reason.message
        : "Could not move the note. Reopen this dialog to check the vault before trying again.");
    } finally {
      setMoving(false);
    }
  }

  return (
    <div className="min-w-0 space-y-4 overflow-x-hidden px-4 pb-4">
      <label className="block space-y-1">
        <span className="text-sm font-medium">Vault</span>
        <select className={selectClass} value={vault} disabled={loadingVaults || moving} onChange={(event) => {
          const value = event.currentTarget.value;
          setVault(value);
          setNotes([]);
          setNote("");
          setError("");
          setResult(null);
          setLoadingNotes(Boolean(value));
        }}>
          <option value="">{loadingVaults ? "Loading vaults…" : vaults.length ? "Choose a vault" : "No vaults available"}</option>
          {vaults.map(({ name }) => <option key={name}>{name}</option>)}
        </select>
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Note</span>
        <select className={selectClass} value={note} disabled={!notes.length || loadingNotes || moving}
          onChange={(event) => setNote(event.currentTarget.value)}>
          <option value="">{loadingNotes ? "Loading notes…" : vault && !notes.length ? "No notes available" : "Choose a note"}</option>
          {notes.map(({ path }) => <option key={path}>{path}</option>)}
        </select>
      </label>
      {error && <p className="break-words text-sm text-text-secondary" role="alert">{error}</p>}
      {result && (
        <p className="break-words text-sm text-text-secondary" role="status">
          Moved to {result.trash_path}. To restore it, move the file back and remove the .deleted suffix.
          {!result.refreshed && " Use Refresh in the plugin to reload the vault."}
        </p>
      )}
      <div className="flex justify-end">
        <Button disabled={!note || moving} onClick={() => void moveNote()}>
          {moving ? "Moving…" : "Move to Trash"}
        </Button>
      </div>
    </div>
  );
}
