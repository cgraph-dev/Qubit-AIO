/* Qubit Approvals — overlay plugin bundle (dependency-free IIFE).
 * Uses only window.__QUBIT_PLUGIN_SDK__ (React, hooks, fetchJSON).
 * Shell-wide pending-confirmation banner (header-banner slot) on the
 * SHARED journal: the same records CLI `qubit approvals`, voice yes/no,
 * and the classic dashboard settle. Confirm/Cancel POST the compat
 * endpoints, which run OPS.confirm_op/cancel_op — one permission /
 * confirmation path, settle-once, audited, redacted. Renders nothing
 * when nothing is pending. Staged mutations answer 409 (never 2xx) so a
 * pending item can never look executed before it is. */
(function () {
  var SDK = window.__QUBIT_PLUGIN_SDK__;
  if (!SDK || !window.__QUBIT_PLUGINS__) return;
  var React = SDK.React;
  var hooks = SDK.hooks;
  var fetchJSON = SDK.fetchJSON;
  var e = React.createElement;

  function useApprovals() {
    var itemsState = hooks.useState([]);
    var items = itemsState[0], setItems = itemsState[1];
    var loadState = hooks.useState("");
    var loadError = loadState[0], setLoadError = loadState[1];
    var snapshotState = hooks.useState(false);
    var hasSnapshot = snapshotState[0], setHasSnapshot = snapshotState[1];
    var retryState = hooks.useState(false);
    var retrying = retryState[0], setRetrying = retryState[1];
    var actionState = hooks.useState("");
    var actionError = actionState[0], setActionError = actionState[1];
    var workingState = hooks.useState([]);
    var working = workingState[0], setWorking = workingState[1];
    var active = hooks.useRef(false);
    var inFlight = hooks.useRef(new Set());
    var sequence = hooks.useRef(0);
    var lastApplied = hooks.useRef(0);

    function accept(sequenceNumber) {
      if (!active.current || sequenceNumber < lastApplied.current) return false;
      lastApplied.current = sequenceNumber;
      return true;
    }

    function refresh(retry) {
      if (!active.current || inFlight.current.size) return;
      var sequenceNumber = ++sequence.current;
      if (retry) setRetrying(true);
      fetchJSON("/api/ops/approvals").then(function (res) {
        if (!accept(sequenceNumber)) return;
        setItems((res && res.approvals) || []);
        setHasSnapshot(true);
        setLoadError("");
        setRetrying(false);
      }).catch(function (ex) {
        if (!accept(sequenceNumber)) return;
        setLoadError(String((ex && ex.message) || ex));
        setRetrying(false);
      });
    }

    hooks.useEffect(function () {
      active.current = true;
      refresh();
      var timer = setInterval(refresh, 5000);
      return function () {
        active.current = false;
        lastApplied.current = ++sequence.current;
        clearInterval(timer);
      };
    }, []);

    function settle(id, action) {
      if (inFlight.current.has(id)) return;
      inFlight.current.add(id);
      // A snapshot requested before this action cannot describe its outcome.
      lastApplied.current = ++sequence.current;
      setWorking(Array.from(inFlight.current));
      setActionError("");
      fetchJSON("/api/ops/" + action, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({confirmation_id: id}),
      }).then(function (res) {
        if (!active.current) return;
        if (!res || !res.ok) {
          throw new Error((res && res.detail) || ("Could not " + action + " this confirmation."));
        }
        setItems(function (prev) {
          return prev.filter(function (row) { return row.id !== id; });
        });
      }).catch(function (ex) {
        if (active.current) setActionError(String((ex && ex.message) || ex));
      }).finally(function () {
        inFlight.current.delete(id);
        if (!active.current) return;
        setWorking(Array.from(inFlight.current));
        refresh();
      });
    }

    return {items: items, working: working, loadError: loadError,
      hasSnapshot: hasSnapshot, retrying: retrying, retry: function () { refresh(true); },
      actionError: actionError, dismissActionError: function () { setActionError(""); },
      settle: settle};
  }

  function approvalError(message, dismiss) {
    return message ? e("div", {role: "alert", "data-state": "degraded",
      style: {color: "#e5484d", margin: "6px 12px"}},
      message, dismiss ? e("button", {type: "button", onClick: dismiss,
        style: {marginLeft: 8}}, "Dismiss") : null) : null;
  }

  function confirmControl(approval, approvals, busy) {
    if (approval.confirm_in_form) return e("span", null, "Confirm in the original form");
    return e("button", {
      type: "button",
      onClick: function () { approvals.settle(approval.id, "confirm"); },
      disabled: !!busy,
      "aria-label": "Confirm " + String(approval.capability || approval.id),
    }, busy ? "Working…" : "Confirm");
  }

  function ApprovalsBanner() {
    var approvals = useApprovals();
    var items = approvals.items;
    var error = approvalError(approvals.actionError || (items.length ? approvals.loadError : ""),
      approvals.actionError ? approvals.dismissActionError : null);
    if (!items.length) return error;
    return e("div", {role: "region", "aria-label": "Pending confirmations",
      "data-state": "pending",
      style: {margin: "8px 12px 0", padding: "8px 12px",
        border: "1px solid #b7791f", borderRadius: 8, fontSize: 13,
        background: "rgba(183,121,31,0.08)"}},
      e("strong", null, "Qubit: " + items.length + " pending confirmation" +
        (items.length === 1 ? "" : "s") + " — "),
      e("span", {style: {opacity: 0.8}},
        "same journal as CLI approvals and voice yes/no. "),
      items.slice(0, 5).map(function (a) {
        var busy = approvals.working.includes(a.id);
        return e("div", {key: a.id, style: {marginTop: 6, display: "flex",
          gap: 8, alignItems: "center", flexWrap: "wrap"}},
          e("span", {style: {flex: "1 1 240px"}},
            e("code", null, String(a.capability || "").slice(0, 48)), " — ",
            String(a.summary || "").slice(0, 140)),
          confirmControl(a, approvals, busy),
          e("button", {
            onClick: function () { approvals.settle(a.id, "cancel"); },
            disabled: !!busy,
            "aria-label": "Cancel " + String(a.capability || a.id),
          }, "Cancel"));
      }),
      error);
  }

  function ApprovalsPage() {
    var approvals = useApprovals();
    var items = approvals.items;

    return e("div", {style: {padding: "16px 20px", maxWidth: 900}},
      e("h1", {style: {margin: "0 0 4px", fontSize: 20}}, "Approvals & Security"),
      e("p", {style: {opacity: 0.72, margin: "0 0 14px", fontSize: 13}},
        "Pending confirmations on the shared journal — the same records CLI ",
        "`qubit approvals`, voice yes/no, and the operations console settle. ",
        "Confirm executes once with a redacted audit receipt."),
      approvalError(approvals.actionError, approvals.dismissActionError),
      approvalError(approvals.loadError, null),
      approvals.loadError ? e("button", {type: "button", onClick: approvals.retry,
        disabled: approvals.retrying || approvals.working.length > 0},
        approvals.retrying ? "Retrying approvals…" : "Retry approvals") : null,
      !items.length ? (
        approvals.loadError ? null : approvals.hasSnapshot
          ? e("p", {"data-state": "empty", style: {opacity: 0.7}}, "No pending confirmations.")
          : e("p", {role: "status"}, "Loading pending confirmations…")
      ) :
        e("div", {role: "list", style: {border: "1px solid #2a3443",
          borderRadius: 8}},
          items.map(function (a) {
            var busy = approvals.working.includes(a.id);
            return e("div", {key: a.id, role: "listitem",
              style: {display: "flex", gap: 10, alignItems: "center",
                padding: "10px 12px", borderBottom: "1px solid #222c39",
                flexWrap: "wrap"}},
              e("span", {style: {flex: "1 1 300px"}},
                e("strong", null, String(a.capability || "").slice(0, 48)),
                e("div", {style: {opacity: 0.7, fontSize: 12}},
                  String(a.summary || "").slice(0, 220))),
              confirmControl(a, approvals, busy),
              e("button", {disabled: !!busy,
                "aria-label": "Cancel " + String(a.capability || a.id),
                onClick: function () { approvals.settle(a.id, "cancel"); }}, "Cancel"));
          })));
  }

  if (window.__QUBIT_PLUGINS__.registerSlot) {
    window.__QUBIT_PLUGINS__.registerSlot(
      "qubit-approvals", "header-banner", ApprovalsBanner);
  }
  window.__QUBIT_PLUGINS__.register("qubit-approvals", ApprovalsPage);
})();
