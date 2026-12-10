/**
 * Nodes page (route /nodes). Enrolled-node console: list/describe, confirm-gated
 * enroll / approve / revoke / remove / dispatch / rename, and per-node
 * capability refresh. Unmanageable rows render disabled with their reason and
 * never fire. There are no message-gateway controls on this page.
 *
 * Backend handlers (already registered in `voicebridge/`, verified live):
 *   GET  /api/qubit/nodes/list          (nodes.list)
 *   GET  /api/qubit/nodes/describe      (nodes.describe, ?node_id=)
 *   POST /api/qubit/nodes/enroll        (nodes.enroll, confirm-gated)
 *   POST /api/qubit/nodes/approve       (nodes.approve, confirm-gated)
 *   POST /api/qubit/nodes/revoke        (nodes.revoke, confirm-gated)
 *   POST /api/qubit/nodes/remove        (nodes.remove, confirm-gated)
 *   GET  /api/qubit/nodes/capabilities  (nodes.capabilities, ?node_id=)
 *   POST /api/qubit/nodes/dispatch      (nodes.dispatch, confirm-gated)
 *   POST /api/qubit/nodes/rename        (nodes.rename, confirm-gated)
 *
 * Built on the shared console-ui render-helper contract
 * (`@/components/console-ui`): a `SettingsPage` root holding a
 * `SettingsPageHeader`, a summary tile strip, and `SettingsSection` groups
 * (enroll / roster / detail). `.settings-row__control` is emitted by the helper
 * ONLY when a control is passed — a control-free row never renders an empty
 * wrapper.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { ConfirmRequiredError } from "@/lib/api";
import { useModalBehavior } from "@/hooks/useModalBehavior";

import { Button, Input, emitFx } from "@/sakuga/ui";

import {
  approveNode,
  describeNode,
  dispatchNode,
  enrollNode,
  listNodes,
  refreshNodeCapabilities,
  removeNode,
  renameNode,
  revokeNode,
  type ConfirmPrompt,
  type NodeDetail,
  type NodeMutationResponse,
  type NodeRow,
} from "@/lib/ocFamilyAgentsApi";
import { refusalOrError } from "@/lib/policy-refusal";
import {
  SettingsEmpty,
  SettingsLoadingSkeleton,
  SettingsPage,
  SettingsPageHeader,
  SettingsRow,
  SettingsSection,
  SettingsSummary,
  SettingsValue,
} from "@/components/console-ui";

interface PendingConfirm {
  detail: string;
  resolve: (value: boolean) => void;
}

export default function NodesPage() {
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [nodes, setNodes] = useState<NodeRow[]>([]);
  const [authority, setAuthority] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<NodeDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [capabilities, setCapabilities] = useState<string[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(null);
  const detailRequest = useRef(0);
  const describedNode = useRef<string | null>(null);
  const cancelledOpener = useRef<HTMLElement | null>(null);

  const [enrollName, setEnrollName] = useState("");
  const [enrollEndpoint, setEnrollEndpoint] = useState("");
  const [dispatchTask, setDispatchTask] = useState("");
  const [dispatchOutput, setDispatchOutput] = useState<NodeMutationResponse | null>(null);
  const [renameName, setRenameName] = useState("");

  const confirmPrompt = useCallback(
    (detailText: string) =>
      new Promise<boolean>((resolve) => {
        emitFx("approval");
        setPendingConfirm({ detail: detailText, resolve });
      }),
    [],
  );

  const load = useCallback(() => {
    setState("loading");
    setError(null);
    listNodes()
      .then((res) => {
        setNodes(res.nodes ?? []);
        setAuthority(res.authority ?? "");
        setState("ready");
      })
      .catch((err: unknown) => {
        setError(refusalOrError(err, "Node list failed."));
        setState("error");
        emitFx("error");
      });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (busy === null && cancelledOpener.current) {
      cancelledOpener.current.focus();
      cancelledOpener.current = null;
    }
  }, [busy]);

  const mutate = useCallback(
    async (label: string, key: string, fn: (confirm: ConfirmPrompt) => Promise<NodeMutationResponse>) => {
      const opener = document.activeElement;
      setBusy(key);
      setNotice(null);
      try {
        const result = await fn(confirmPrompt);
        if (result.ok === false || (result.ok !== true && result.state !== "OK")) {
          setNotice(result.detail || `${label} failed.`);
          emitFx("error");
          return;
        }
        if (result.removed && describedNode.current === result.removed) {
          ++detailRequest.current;
          describedNode.current = null;
          setSelectedId(null);
        }
        if (result.renamed && result.node && typeof result.node !== "string" &&
            describedNode.current === result.previousNodeId) {
          ++detailRequest.current;
          describedNode.current = result.node.id;
          setSelectedId(result.node.id);
          setDetail(result.node);
          setDetailError(null);
          setCapabilities(null);
          setDispatchTask("");
          setDispatchOutput(null);
          setRenameName("");
        }
        setNotice(`${label} completed.`);
        emitFx(/revoke|remove/i.test(label) ? "warning" : "success");
        load();
      } catch (err: unknown) {
        if (err instanceof ConfirmRequiredError) {
          if (opener instanceof HTMLElement) cancelledOpener.current = opener;
          if (key === "enroll" || key.startsWith("revoke:") || key.startsWith("remove:") ||
              key.startsWith("rename:") || key.startsWith("dispatch:")) {
            setNotice(`${label} cancelled.`);
            return;
          }
        }
        setNotice(refusalOrError(err, `${label} failed.`));
        emitFx("error");
      } finally {
        setBusy(null);
      }
    },
    [confirmPrompt, load],
  );

  const describe = useCallback((nodeId: string) => {
    const request = ++detailRequest.current;
    describedNode.current = nodeId;
    setSelectedId(nodeId);
    setDetail(null);
    setDetailError(null);
    setCapabilities(null);
    setDispatchTask("");
    setDispatchOutput(null);
    describeNode(nodeId)
      .then((res) => {
        if (request === detailRequest.current) {
          if (res.node) setDetail(res.node);
          else setDetailError("The node is no longer available.");
        }
      })
      .catch((err: unknown) => {
        if (request !== detailRequest.current) return;
        setDetailError(refusalOrError(err, "Node describe failed."));
        emitFx("error");
      });
  }, []);

  const runDispatch = (nodeId: string) => {
    const capability = dispatchTask.trim();
    const request = detailRequest.current;
    setDispatchOutput(null);
    void mutate("Dispatch", `dispatch:${nodeId}`, async (confirm) => {
      const result = await dispatchNode(
        { node_id: nodeId, task: capability },
        () => confirm(`Run ${capability} for node ${nodeId}?`),
      );
      if (result.state === "OK" && result.ok !== false && result.result !== undefined &&
          request === detailRequest.current) {
        setDispatchOutput(result);
      }
      return result;
    });
  };

  const refreshCapabilities = useCallback((nodeId: string) => {
    const request = detailRequest.current;
    setBusy(`caps:${nodeId}`);
    setNotice(null);
    refreshNodeCapabilities(nodeId)
      .then((res) => {
        if (request !== detailRequest.current) return;
        setCapabilities(res.capabilities ?? []);
        emitFx("success");
      })
      .catch((err: unknown) => {
        if (request !== detailRequest.current) return;
        setNotice(refusalOrError(err, err instanceof Error ? err.message : "Capability refresh failed."));
        emitFx("error");
      })
      .finally(() => setBusy(null));
  }, []);

  const settleConfirm = useCallback(
    (value: boolean) => {
      const pending = pendingConfirm;
      setPendingConfirm(null);
      pending?.resolve(value);
    },
    [pendingConfirm],
  );
  const cancelConfirm = useCallback(() => settleConfirm(false), [settleConfirm]);
  const confirmRef = useModalBehavior({
    open: pendingConfirm !== null,
    onClose: cancelConfirm,
    initialFocusSelector: '[aria-label="Cancel"]',
  });

  const manageReason = (n: NodeRow) =>
    n.manage_reason ?? "This node cannot be managed from the dashboard.";

  const manageableCount = nodes.filter((n) => n.manageable).length;

  return (
    <SettingsPage wide>
      <div className="contents" aria-label="Nodes">
        <SettingsPageHeader
          description="Review connected nodes, manage their access, and assign work."
          actions={
            <Button variant="secondary"
              type="button"
              className="btn btn--ghost btn--sm"
              onClick={load}
              disabled={state === "loading"}
              aria-label="Refresh nodes"
            >
              {state === "loading" ? <Spinner /> : "refresh"}
            </Button>
          }
        />

        <SettingsSummary
          items={[
            { label: "Enrolled", value: state === "ready" ? nodes.length : "…" },
            { label: "Manageable", value: state === "ready" ? manageableCount : "…" },
            { label: "Authority", value: authority || "—" },
          ]}
        />

        <SettingsSection
          ariaLabel="Enroll node form"
          title="Add a node"
          description="Enroll a node with a name and its HTTP or HTTPS endpoint."
        >
          <SettingsRow
            stacked
            title="Enroll node"
            control={
              <>
                <div className="qsk-field">
                  <Input
                    type="text"
                    value={enrollName}
                    onChange={setEnrollName}
                    placeholder="node name"
                    label="Node name"
                    className="settings-input"
                  />
                </div>
                <div className="qsk-field">
                  <Input
                    type="text"
                    value={enrollEndpoint}
                    onChange={setEnrollEndpoint}
                    placeholder="https://node.example"
                    label="Node endpoint"
                    className="settings-input"
                  />
                </div>
                <Button variant="secondary"
                  type="button"
                  className="btn btn--ghost btn--sm"
                  onClick={() =>
                    mutate("Enroll", "enroll", (confirm) =>
                      enrollNode(
                        { name: enrollName.trim(), endpoint: enrollEndpoint.trim() },
                        confirm,
                      ),
                    )
                  }
                  disabled={busy !== null || !enrollName.trim() || !enrollEndpoint.trim()}
                  aria-label="Enroll node"
                >
                  {busy === "enroll" ? <Spinner /> : "enroll"}
                </Button>
              </>
            }
          />
        </SettingsSection>

        <SettingsSection
          ariaLabel="Node roster card"
          title="Roster"
          count={state === "ready" ? nodes.length : undefined}
          description={authority || "Enrolled nodes and live links."}
        >
          {state === "loading" ? (
            <SettingsLoadingSkeleton rows={3} />
          ) : state === "error" ? (
            <SettingsRow role="alert" title="Node list failed" description={error} />
          ) : nodes.length === 0 ? (
            <SettingsEmpty title="No nodes enrolled yet">
              Use the enroll row above to add one.
            </SettingsEmpty>
          ) : (
            <div className="settings-subrows" role="group" aria-label="Node roster">
              {nodes.map((n) => (
                <SettingsRow
                  key={n.id}
                  title={
                    <>
                      <SettingsValue mono>{n.id}</SettingsValue>
                      {n.name ? ` · ${n.name}` : ""}
                    </>
                  }
                  description={
                    <>
                      <span className="settings-row__desc">
                        {n.state ? `state: ${n.state} · ` : ""}
                        {n.manageable ? "manageable" : "not manageable"}
                      </span>
                      {n.manageable ? null : (
                        <span className="settings-row__desc">{manageReason(n)}</span>
                      )}
                    </>
                  }
                  control={
                    <>
                      <Button variant="secondary"
                        type="button"
                        className="btn btn--ghost btn--sm"
                        onClick={() => describe(n.id)}
                        aria-label={`Describe node ${n.id}`}
                      >
                        describe
                      </Button>
                      {n.manageable ? (
                        <>
                          {n.state?.toLowerCase() === "pending" ? <Button variant="secondary"
                            type="button"
                            className="btn btn--ghost btn--sm"
                            onClick={() =>
                              mutate("Approve", `approve:${n.id}`, (confirm) =>
                                approveNode(n.id, confirm),
                              )
                            }
                            disabled={busy !== null}
                            aria-label={`Approve node ${n.id}`}
                          >
                            {busy === `approve:${n.id}` ? <Spinner /> : "approve"}
                          </Button> : null}
                          <Button variant="secondary"
                            type="button"
                            className="btn btn--ghost btn--sm"
                            onClick={() =>
                              mutate("Revoke", `revoke:${n.id}`, (confirm) =>
                                revokeNode(n.id, confirm),
                              )
                            }
                            disabled={busy !== null}
                            aria-label={`Revoke node ${n.id}`}
                          >
                            {busy === `revoke:${n.id}` ? <Spinner /> : "revoke"}
                          </Button>
                          <Button variant="secondary"
                            type="button"
                            className="btn btn--ghost btn--sm"
                            onClick={() =>
                              mutate("Remove", `remove:${n.id}`, (confirm) =>
                                removeNode(n.id, confirm),
                              )
                            }
                            disabled={busy !== null}
                            aria-label={`Remove node ${n.id}`}
                          >
                            {busy === `remove:${n.id}` ? <Spinner /> : "remove"}
                          </Button>
                        </>
                      ) : (
                        <Button variant="secondary"
                          type="button"
                          disabled
                          data-state="refused"
                          title={manageReason(n)}
                          aria-label={`Manage node ${n.id} unavailable`}
                          aria-disabled="true"
                          className="btn btn--ghost btn--sm"
                        >
                          manage unavailable
                        </Button>
                      )}
                    </>
                  }
                />
              ))}
            </div>
          )}
        </SettingsSection>

        {selectedId ? (
          <SettingsSection
            ariaLabel="Node detail"
            title={`Node ${selectedId}`}
            description="Detail, capabilities, dispatch, and rename."
          >
            <SettingsRow
              title="Detail"
              description={
                detailError ? (
                  <span role="alert">{detailError}</span>
                ) : detail ? (
                  <span className="settings-row__desc">
                    {detail.name ? `name: ${detail.name} · ` : ""}
                    {detail.state ? `state: ${detail.state} · ` : ""}
                    {detail.last_seen ? `last seen: ${detail.last_seen} · ` : ""}
                    capabilities:{" "}
                    {detail.capabilities && detail.capabilities.length > 0
                      ? detail.capabilities.join(", ")
                      : "none reported"}
                  </span>
                ) : (
                  <span className="settings-row__desc flex items-center gap-2">
                    <Spinner className="shrink-0" /> Describing…
                  </span>
                )
              }
              control={
                <Button variant="secondary"
                  type="button"
                  className="btn btn--ghost btn--sm"
                  onClick={() => refreshCapabilities(selectedId)}
                  disabled={busy !== null}
                  aria-label={`Refresh capabilities for ${selectedId}`}
                >
                  {busy === `caps:${selectedId}` ? <Spinner /> : "refresh capabilities"}
                </Button>
              }
            />

            {capabilities ? (
              <SettingsRow
                title="Capabilities"
                description={
                  capabilities.length > 0
                    ? `capabilities: ${capabilities.join(", ")}`
                    : "none reported"
                }
              />
            ) : null}

            <SettingsRow
              stacked
              title="Dispatch"
              description="Enter a capability name. Qubit runs local read-only capabilities here."
              control={
                <>
                  <div className="qsk-field">
                    <Input
                      type="text"
                      value={dispatchTask}
                      onChange={(value) => setDispatchTask(value)}
                      placeholder="node.status"
                      label={`Capability for ${selectedId}`}
                      className="settings-input"
                    />
                  </div>
                  <Button variant="secondary"
                    type="button"
                    className="btn btn--ghost btn--sm"
                    onClick={() => runDispatch(selectedId)}
                    disabled={busy !== null || !dispatchTask.trim()}
                    aria-label={`Dispatch to ${selectedId}`}
                  >
                    {busy === `dispatch:${selectedId}` ? <Spinner /> : "dispatch"}
                  </Button>
                </>
              }
            />
            {dispatchOutput ? (
              <SettingsRow
                stacked
                title={dispatchOutput.capability || "Dispatch result"}
                description={dispatchOutput.authority}
                control={
                  <pre aria-label="Node capability result" className="max-h-48 w-full overflow-auto whitespace-pre-wrap text-xs">
                    {JSON.stringify(dispatchOutput.result, null, 2)}
                  </pre>
                }
              />
            ) : null}

            <SettingsRow
              stacked
              title="Rename"
              description="Renaming re-enrolls the node with a new ID and keeps its endpoint and capabilities."
              control={
                <>
                  <div className="qsk-field">
                    <Input
                      type="text"
                      value={renameName}
                      onChange={(value) => setRenameName(value)}
                      placeholder="new node name"
                      label={`Rename ${selectedId}`}
                      className="settings-input"
                    />
                  </div>
                  <Button variant="secondary"
                    type="button"
                    className="btn btn--ghost btn--sm"
                    onClick={() =>
                      mutate("Rename", `rename:${selectedId}`, (confirm) =>
                        renameNode({ node_id: selectedId, name: renameName.trim() }, confirm),
                      )
                    }
                    disabled={busy !== null || !renameName.trim()}
                    aria-label={`Rename node ${selectedId}`}
                  >
                    {busy === `rename:${selectedId}` ? <Spinner /> : "rename"}
                  </Button>
                </>
              }
            />
          </SettingsSection>
        ) : (
          <SettingsSection title="Node detail">
            <SettingsEmpty title="No node selected">
              Describe a node from the roster to inspect its capabilities, dispatch a task,
              or rename it.
            </SettingsEmpty>
          </SettingsSection>
        )}

        {notice ? (
          <p role="status" className="settings-status settings-status--accent">
            {notice}
          </p>
        ) : null}

        {pendingConfirm ? (
          <div
            ref={confirmRef}
            role="dialog"
            tabIndex={-1}
            aria-modal="true"
            aria-label="Confirm node action"
            className="settings-group"
          >
            <SettingsRow
              title="Confirm action"
              description={pendingConfirm.detail}
              control={
                <>
                  <Button variant="secondary"
                    type="button"
                    className="btn btn--ghost btn--sm"
                    onClick={() => settleConfirm(true)}
                    aria-label="Confirm"
                    tabIndex={0}
                  >
                    Confirm
                  </Button>
                  <Button variant="secondary"
                    type="button"
                    className="btn btn--ghost btn--sm"
                    onClick={cancelConfirm}
                    aria-label="Cancel"
                    tabIndex={0}
                  >
                    Cancel
                  </Button>
                </>
              }
            />
          </div>
        ) : null}
      </div>
    </SettingsPage>
  );
}
