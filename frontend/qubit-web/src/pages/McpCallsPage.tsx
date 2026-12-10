/**
 * MCP calls (`/admin/mcp-calls`).
 *
 * Mirrors the upstream MCP view (summary header, operator-commands card,
 * configured-server rows with enable/probe affordances) and the upstream
 * debug view's manual-RPC card (method select + params JSON + call +
 * result), rebranded to Qubit voice.
 *
 * The direct-call half of the MCP surface the main MCP page does not
 * duplicate: invoke one tool on a configured server (server + tool +
 * args, confirm-gated), list resources, and read one resource by URI.
 * Resource templates and model-context updates are policy-refused backend
 * operations: they render disabled with the exact prerequisite.
 */
import { useEffect, useRef, useState } from "react";
import {
  DISABLED_MCP_ACTIONS,
  callMcpTool,
  listMcpResources,
  readMcpResource,
  type McpCallResponse,
  type McpResourceReadResponse,
  type McpResourcesResponse,
} from "@/lib/ocFamilyAdminApi";
import { refusalOrError } from "@/lib/policy-refusal";
import { Button, Input, Textarea, SakugaLoading, emitFx } from "@/sakuga/ui";

/** Button press IS the confirmation (same pattern as the product pages). */
const CONFIRM_YES = () => true;

/**
 * Operator commands mirror the upstream MCP operator-commands card,
 * rebranded to the Qubit CLI.
 */
const OPERATOR_COMMANDS = [
  "qubit mcp status --verbose",
  "qubit mcp doctor --probe",
  "qubit mcp login <name>",
  "qubit mcp reload",
] as const;

function errText(e: unknown, fallback: string): string {
  return refusalOrError(e, `${fallback}: ${e instanceof Error ? e.message : String(e)}`);
}

function requireMcpSuccess(result: McpCallResponse | McpResourcesResponse | McpResourceReadResponse) {
  if (result.state === "OK") return;
  const detail = [result.operator_prerequisite, result.detail, result.text, result.code, result.state]
    .find((value) => typeof value === "string" && value.trim());
  throw new Error(typeof detail === "string" ? detail : "The server returned no outcome");
}

export default function McpCallsPage() {
  const [server, setServer] = useState("");
  const [tool, setTool] = useState("");
  const [argsText, setArgsText] = useState("{}");
  const [invoking, setInvoking] = useState(false);
  const [callResult, setCallResult] = useState<McpCallResponse | null>(null);

  const [resServer, setResServer] = useState("");
  const [resources, setResources] = useState<McpResourcesResponse | null>(null);
  const [resLoading, setResLoading] = useState(false);
  const listRequest = useRef<AbortController | null>(null);

  const [readUri, setReadUri] = useState("");
  const [readResult, setReadResult] = useState<McpResourceReadResponse | null>(null);
  const [readLoading, setReadLoading] = useState(false);
  const readRequest = useRef<AbortController | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => () => {
    listRequest.current?.abort();
    readRequest.current?.abort();
  }, []);

  const changeReadUri = (value: string) => {
    readRequest.current?.abort();
    setReadUri(value);
    setReadLoading(false);
    setReadResult(null);
    setError(null);
  };

  const changeResourceServer = (value: string) => {
    listRequest.current?.abort();
    setResServer(value);
    setResLoading(false);
    setResources(null);
    changeReadUri(readUri);
  };

  const parseArgs = (): Record<string, unknown> | null => {
    try {
      const v: unknown = JSON.parse(argsText.trim() || "{}");
      if (v && typeof v === "object" && !Array.isArray(v)) {
        return v as Record<string, unknown>;
      }
      return null;
    } catch {
      return null;
    }
  };

  const handleCall = async () => {
    const args = parseArgs();
    if (!server.trim() || !tool.trim()) {
      setError("Call needs a server and a tool name");
      return;
    }
    if (!args) {
      setError("Args must be a JSON object");
      return;
    }
    setInvoking(true);
    setError(null);
    setNotice(null);
    setCallResult(null);
    try {
      const res = await callMcpTool(
        { server: server.trim(), tool: tool.trim(), args },
        CONFIRM_YES,
      );
      requireMcpSuccess(res);
      setCallResult(res);
      setNotice(`${server.trim()}/${tool.trim()}: OK`);
      emitFx("success");
    } catch (e) {
      setError(errText(e, "Tool call failed"));
      emitFx("error");
    } finally {
      setInvoking(false);
    }
  };

  const handleListResources = async () => {
    if (!resServer.trim()) {
      setError("Resource list needs a server name");
      return;
    }
    setResLoading(true);
    setError(null);
    setResources(null);
    listRequest.current?.abort();
    const request = new AbortController();
    listRequest.current = request;
    try {
      const result = await listMcpResources(resServer.trim(), request.signal);
      if (request.signal.aborted) return;
      requireMcpSuccess(result);
      setResources(result);
      emitFx("success");
    } catch (e) {
      if (request.signal.aborted) return;
      setError(errText(e, "Resource list failed"));
      emitFx("error");
    } finally {
      if (!request.signal.aborted) setResLoading(false);
    }
  };

  const handleReadResource = async () => {
    if (!resServer.trim() || !readUri.trim()) {
      setError("Resource read needs a server and a URI");
      return;
    }
    setReadLoading(true);
    setError(null);
    setReadResult(null);
    readRequest.current?.abort();
    const request = new AbortController();
    readRequest.current = request;
    try {
      const result = await readMcpResource(resServer.trim(), readUri.trim(), request.signal);
      if (request.signal.aborted) return;
      requireMcpSuccess(result);
      setReadResult(result);
      emitFx("success");
    } catch (e) {
      if (request.signal.aborted) return;
      setError(errText(e, "Resource read failed"));
      emitFx("error");
    } finally {
      if (!request.signal.aborted) setReadLoading(false);
    }
  };

  const resourceRows = resources?.resources ?? [];

  return (
    <div className="flex flex-col gap-4" data-testid="mcp-calls-page">
      {/* ── Card header (upstream MCP summary header) ── */}
      <header className="flex flex-wrap items-start justify-between gap-2 rounded-none border border-border p-4">
        <div>
          <h2 className="text-base font-semibold">MCP calls</h2>
          <p className="text-xs text-muted-foreground">
            Call one tool on a configured server, list resources, read one
            resource. Tool calls are confirm-gated; button press confirms.
          </p>
        </div>
        <span className="text-xs text-muted-foreground" data-testid="mc-summary">
          {resources
            ? `${resourceRows.length} resource${resourceRows.length === 1 ? "" : "s"} listed`
            : "no listing yet"}
        </span>
      </header>

      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
      {notice && <p className="text-xs text-success">{notice}</p>}

      {/* ── Operator commands (upstream MCP operator-commands card) ── */}
      <section
        className="flex flex-col gap-2 rounded-none border border-border p-4"
        data-testid="mc-op-commands"
      >
        <h2 className="text-sm font-medium">MCP operator commands</h2>
        <p className="text-xs text-muted-foreground">
          Status, diagnostics, auth, probing, and runtime reload — run in the
          operator&apos;s own shell.
        </p>
        <div className="flex flex-wrap gap-2">
          {OPERATOR_COMMANDS.map((cmd) => (
            <code key={cmd} className="border border-border px-2 py-1 font-mono text-xs">
              {cmd}
            </code>
          ))}
        </div>
      </section>

      {/* ── Manual call (upstream debug manual-RPC card) ── */}
      <section className="flex flex-col gap-2 rounded-none border border-border p-4">
        <h2 className="text-sm font-medium">Call tool</h2>
        <p className="text-xs text-muted-foreground">
          Method and params, invoked through the confirm round-trip.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="mc-server" className="text-xs text-muted-foreground">
            Server
          </label>
          <Input
            id="mc-server"
            data-testid="mc-server"
            label="Server"
            className="font-mono text-xs"
            placeholder="server name"
            value={server}
            onChange={(value) => setServer(value)}
          />
          <label htmlFor="mc-tool" className="text-xs text-muted-foreground">
            Tool
          </label>
          <Input
            id="mc-tool"
            data-testid="mc-tool"
            label="Tool"
            className="font-mono text-xs"
            placeholder="tool name"
            value={tool}
            onChange={(value) => setTool(value)}
          />
        </div>
        <label htmlFor="mc-args" className="text-xs text-muted-foreground">
          Arguments (JSON object)
        </label>
        <div data-testid="mc-args">
          <Textarea
            label=""
            id="mc-args"
            rows={6}
            value={argsText}
            onChange={(v) => setArgsText(v)}
          />
        </div>
        <div>
          <Button variant="secondary"
            type="button"
            data-testid="mc-invoke"
            className="border border-border px-3 py-1 text-xs uppercase"
            disabled={invoking}
            onClick={() => void handleCall()}
          >
            {invoking ? "Invoking…" : "Invoke"}
          </Button>
        </div>
        {callResult && (
          <pre
            data-testid="mc-result"
            className="max-h-64 overflow-auto border border-border bg-background/40 p-2 font-mono text-xs"
          >
            {JSON.stringify(callResult, null, 2)}
          </pre>
        )}
      </section>

      {/* ── List / read resources ── */}
      <section className="flex flex-col gap-2 rounded-none border border-border p-4">
        <h2 className="text-sm font-medium">Resources</h2>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="mc-res-server" className="text-xs text-muted-foreground">
            Server
          </label>
          <Input
            id="mc-res-server"
            data-testid="mc-res-server"
            label="Server"
            className="font-mono text-xs"
            placeholder="server name"
            value={resServer}
            onChange={changeResourceServer}
          />
          <Button variant="secondary"
            type="button"
            data-testid="mc-list-resources"
            className="border border-border px-2 py-1 text-xs"
            disabled={resLoading}
            onClick={() => void handleListResources()}
          >
            List resources
          </Button>
        </div>
        {resLoading && (
          <div role="status" aria-busy="true" className="flex flex-col items-start gap-1">
            <SakugaLoading label="Loading MCP resources…" />
          </div>
        )}
        {resources && (
          <ul data-testid="mc-resources-list" className="flex flex-col gap-1">
            {resourceRows.length === 0 ? (
              <li className="text-xs text-muted-foreground">
                No resources exposed.
              </li>
            ) : (
              resourceRows.map((r, i) => (
                <li key={i} className="border border-border px-2 py-1 font-mono text-xs">
                  {JSON.stringify(r)}
                </li>
              ))
            )}
          </ul>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="mc-read-uri" className="text-xs text-muted-foreground">
            URI
          </label>
          <div className="qsk-field flex-1">
            <Input
              id="mc-read-uri"
              data-testid="mc-read-uri"
              label="URI"
              className="font-mono text-xs"
              placeholder="resource URI"
              value={readUri}
              onChange={changeReadUri}
            />
          </div>
          <Button variant="secondary"
            type="button"
            data-testid="mc-read-resource"
            className="border border-border px-2 py-1 text-xs"
            disabled={readLoading}
            onClick={() => void handleReadResource()}
          >
            Read resource
          </Button>
        </div>
        {readLoading && (
          <div role="status" aria-busy="true" className="flex flex-col items-start gap-1">
            <SakugaLoading label="Reading MCP resource…" />
          </div>
        )}
        {readResult && (
          <pre
            data-testid="mc-read-result"
            className="max-h-64 overflow-auto border border-border bg-background/40 p-2 font-mono text-xs"
          >
            {JSON.stringify(readResult.contents ?? readResult, null, 2)}
          </pre>
        )}
      </section>

      {/* ── Policy-refused operations ── */}
      <section className="flex flex-col gap-2 rounded-none border border-border p-4">
        <h2 className="text-sm font-medium">Unavailable by policy</h2>
        <p className="text-xs text-muted-foreground">
          No in-tree capability exposes resource templates, and Qubit runs
          no MCP App sandbox. These stay disabled; the reason names the
          exact prerequisite.
        </p>
        <ul className="flex flex-col gap-2">
          {DISABLED_MCP_ACTIONS.map((d) => (
            <li
              key={d.action}
              data-testid={`mc-disabled-${d.action}`}
              className="flex flex-col gap-1 border border-border px-2 py-1.5 opacity-70"
            >
              <div className="flex flex-wrap items-center gap-2">
                <code className="font-mono text-xs">{d.action}</code>
                <Button variant="secondary"
                  type="button"
                  disabled
                  title={d.reason}
                  aria-disabled="true"
                  aria-label={`${d.action} unavailable: ${d.reason}`}
                  className="cursor-not-allowed border border-border px-2 py-1 text-xs"
                >
                  Disabled
                </Button>
              </div>
              <p className="text-xs text-muted-foreground" data-testid={`mc-disabled-reason-${d.action}`}>
                Prerequisite: {d.reason}. Counterpart: {d.counterpart}.
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
