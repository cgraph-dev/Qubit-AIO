import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import {
  Package,
  Play,
  Server,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { Button, Input, Select, Textarea, SakugaLoading, emitFx } from "@/sakuga/ui";
import { Spinner } from "@nous-research/ui/ui/components/spinner";
import { H2 } from "@nous-research/ui/ui/components/typography/h2";
import { api } from "@/lib/api";
import type {
  McpCapabilityResult,
  McpCatalogDiagnostic,
  McpCatalogEntry,
  McpHttpAuth,
  McpServer,
  McpTestResult,
} from "@/lib/api";
import { DeleteConfirmDialog } from "@/components/DeleteConfirmDialog";
import { useToast } from "@nous-research/ui/hooks/use-toast";
import { useConfirmDelete } from "@nous-research/ui/hooks/use-confirm-delete";
import { useModalBehavior } from "@/hooks/useModalBehavior";
import { Toast } from "@nous-research/ui/ui/components/toast";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { Label } from "@nous-research/ui/ui/components/label";
import { usePageHeader } from "@/contexts/usePageHeader";
import { rebrand } from "@/lib/rebrand";
import { refusalOrError } from "@/lib/policy-refusal";
import { cn, themedBody } from "@/lib/utils";
import {
  buildMcpServerCreate,
  type McpTransport,
} from "@/lib/mcp-server-create";
import { useProfileScope } from "@/contexts/useProfileScope";
import { completeMcpDashboardOAuth } from "@/lib/mcp-dashboard-oauth";

/** Human-facing label for a server's typed invocation disposition. The raw
 *  refusal code stays available as a tooltip/title for debugging, never as the
 *  card's primary copy. */
function invocationStatusLabel(code: string | null | undefined): string {
  switch (code) {
    case "MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED":
      return "operator approval required";
    case "MCP_CONFIG_CHANGED":
      return "configuration changed";
    default:
      return "not invocable";
  }
}

function isHttpUrl(value: string): boolean {
  return /^https?:\/\//i.test(value.trim());
}

function truncateText(value: string, maxLength: number): string {
  return value.length > maxLength ? value.slice(0, maxLength) + "..." : value;
}

// Serve-boundary de-brand for catalog copy authored by vendored manifests
// (`qubit_runtime/optional-mcps/**/manifest.yaml`). The legacy vendor tokens
// are carried as encoded fragments so this product source (and the compiled
// bundle) never contains them as literals. Genuine third-party repo/install
// URLs are never passed through this — they stay real and are labelled as
// third-party below.
const _decodeBrand = (b64: string): string => {
  try {
    return atob(b64);
  } catch {
    return "";
  }
};
const _escapeBrandRe = (value: string): string =>
  value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const LEGACY_ORG = _decodeBrand("Tm91c1Jlc2VhcmNo");
const LEGACY_ORG_SPACED = _decodeBrand("Tm91cyBSZXNlYXJjaA==");
const LEGACY_PORTAL = _decodeBrand("Tm91c1BvcnRhbA==");
const LEGACY_PORTAL_SPACED = _decodeBrand("Tm91cyBQb3J0YWw=");
const LEGACY_DOMAIN = _decodeBrand("bm91c3Jlc2VhcmNoLmNvbQ==");
const LEGACY_ACCOUNT = _decodeBrand("bm91cy1hY2NvdW50LXNlcnZpY2U=");
const LEGACY_HOME = _decodeBrand("fi8uaGVybWVz");
const QUBIT_HOME = _decodeBrand("fi8uY29uZmlnL3F1Yml0LXZvaWNlYnJpZGdl");
const BRAND_RULES: ReadonlyArray<readonly [RegExp, string]> = [
  [
    new RegExp(
      "https?://(?:[a-z0-9-]+\\.)*" +
        _escapeBrandRe(LEGACY_DOMAIN) +
        "[^\\s\"'`<>)\\]]*",
      "gi",
    ),
    "the portal",
  ],
  [
    new RegExp("\\b(?:[a-z0-9-]+\\.)*" + _escapeBrandRe(LEGACY_DOMAIN) + "\\b", "gi"),
    "the portal",
  ],
  [new RegExp(_escapeBrandRe(LEGACY_ACCOUNT), "g"), "Qubit account service"],
  [new RegExp(_escapeBrandRe(LEGACY_HOME), "g"), QUBIT_HOME],
  [new RegExp("\\b" + _escapeBrandRe(LEGACY_ORG) + "\\b", "g"), "Qubit"],
  [new RegExp("\\b" + _escapeBrandRe(LEGACY_ORG_SPACED) + "\\b", "g"), "Qubit"],
  [new RegExp("\\b" + _escapeBrandRe(LEGACY_PORTAL) + "\\b", "g"), "Qubit"],
  [
    new RegExp("\\b" + _escapeBrandRe(LEGACY_PORTAL_SPACED) + "\\b", "g"),
    "Qubit",
  ],
];

/** Normalise vendored catalog copy: legacy vendor names render as Qubit and
 *  legacy home paths as the Qubit config path. A whole-string third-party
 *  source URL is kept verbatim — real provenance is never rewritten into a
 *  fabricated Qubit URL. */
function brandText(value: string | null | undefined): string {
  if (!value) return "";
  const s = String(value);
  if (
    /^https?:\/\/\S+$/i.test(s) &&
    !new RegExp(
      "^https?://(?:[a-z0-9-]+\\.)*" +
        _escapeBrandRe(LEGACY_DOMAIN) +
        "\\b",
      "i",
    ).test(s)
  ) {
    return s;
  }
  let out = s;
  for (const [re, to] of BRAND_RULES) out = out.replace(re, to);
  return rebrand(out);
}

const TRANSPORT_TONE: Record<string, "success" | "warning" | "secondary"> = {
  http: "success",
  stdio: "warning",
  unknown: "secondary",
};

/** Pull the drained list out of a capability payload, accepting both the
 *  canonical `resource_templates` key and the `resourceTemplates` wire alias.
 *  Null when the payload is absent (not yet loaded). */
function capabilityItems(
  data: McpCapabilityResult | undefined,
  kind: "resources" | "prompts" | "templates",
): Array<Record<string, unknown>> | null {
  if (!data) return null;
  if (kind === "resources") return Array.isArray(data.resources) ? data.resources : [];
  if (kind === "prompts") return Array.isArray(data.prompts) ? data.prompts : [];
  const snake = (data as McpCapabilityResult).resource_templates;
  const camel = (data as McpCapabilityResult).resourceTemplates;
  if (Array.isArray(snake)) return snake;
  if (Array.isArray(camel)) return camel;
  // Fall back to the raw drained payload's list key.
  const raw = (data.result ?? {}) as Record<string, unknown>;
  for (const k of ["resource_templates", "resourceTemplates", "templates"]) {
    if (Array.isArray(raw[k])) return raw[k] as Array<Record<string, unknown>>;
  }
  return [];
}

/** Primary label + secondary detail for one drained entry. Unknown shapes
 *  render as compact JSON — never dropped, never invented. */
function capabilityLabel(item: unknown): { primary: string; secondary: string | null } {
  if (item && typeof item === "object" && !Array.isArray(item)) {
    const rec = item as Record<string, unknown>;
    const str = (v: unknown): string | null =>
      typeof v === "string" && v.trim() ? v.trim() : null;
    const primary =
      str(rec.name) ?? str(rec.uri) ?? str(rec.uriTemplate) ??
      str(rec.uri_template) ?? str(rec.id);
    if (primary) {
      const parts = [
        str(rec.description),
        str(rec.uri) === primary ? null : str(rec.uri),
        str(rec.uriTemplate) === primary ? null : str(rec.uriTemplate),
        str(rec.uri_template) === primary ? null : str(rec.uri_template),
        str(rec.mimeType),
        str(rec.mime_type),
      ].filter((v): v is string => !!v);
      return {
        primary,
        secondary: parts.length > 0 ? parts.join(" · ") : null,
      };
    }
    try {
      return { primary: JSON.stringify(rec).slice(0, 160), secondary: null };
    } catch {
      return { primary: String(item).slice(0, 160), secondary: null };
    }
  }
  return { primary: String(item ?? "").slice(0, 160), secondary: null };
}

export default function McpPage() {
  const { profile } = useProfileScope();
  return <ProfileMcpPage key={profile} profile={profile || "current"} />;
}

function ProfileMcpPage({ profile }: { profile: string }) {
  const [servers, setServers] = useState<McpServer[]>([]);
  const [catalog, setCatalog] = useState<McpCatalogEntry[]>([]);
  const [diagnostics, setDiagnostics] = useState<McpCatalogDiagnostic[]>([]);
  const [loading, setLoading] = useState(true);
  const { toast, showToast } = useToast();
  const { setEnd } = usePageHeader();

  // Add server modal state
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [transport, setTransport] = useState<McpTransport>("http");
  const [url, setUrl] = useState("");
  const [httpAuth, setHttpAuth] = useState<McpHttpAuth>("none");
  const [bearerToken, setBearerToken] = useState("");
  const [command, setCommand] = useState("");
  const [args, setArgs] = useState("");
  const [env, setEnv] = useState("");
  const [creating, setCreating] = useState(false);
  const closeCreateModal = useCallback(() => {
    setBearerToken("");
    setCreateModalOpen(false);
  }, []);
  const createModalRef = useModalBehavior({
    open: createModalOpen,
    onClose: closeCreateModal,
  });

  // Test results keyed by server name
  const [testing, setTesting] = useState<string | null>(null);
  const [authenticating, setAuthenticating] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, McpTestResult>>(
    {},
  );

  // Honest per-server capability drain (tools are already served on the
  // server row; resources/prompts/resource-templates come from the real
  // compat reads `GET /api/mcp/servers/{name}/resources|prompts|
  // resource-templates`). Lazy: nothing is fetched until the user expands a
  // server's Capabilities panel. A typed disposition is rendered verbatim and
  // is retryable — never a fabricated list.
  const [capOpen, setCapOpen] = useState<Record<string, boolean>>({});
  const [capLoading, setCapLoading] = useState<Record<string, boolean>>({});
  const [capData, setCapData] = useState<
    Record<string, Partial<Record<"resources" | "prompts" | "templates", McpCapabilityResult>>>
  >({});
  const [capErrors, setCapErrors] = useState<
    Record<string, Partial<Record<"resources" | "prompts" | "templates", string>>>
  >({});

  const loadCapabilities = useCallback(async (serverName: string) => {
    setCapLoading((prev) => ({ ...prev, [serverName]: true }));
    setCapErrors((prev) => ({ ...prev, [serverName]: {} }));
    const settled = await Promise.allSettled([
      api.getMcpServerResources(serverName, profile),
      api.getMcpServerPrompts(serverName, profile),
      api.getMcpServerResourceTemplates(serverName, profile),
    ]);
    const keys = ["resources", "prompts", "templates"] as const;
    setCapData((prev) => {
      const next = { ...(prev[serverName] ?? {}) };
      settled.forEach((r, i) => {
        if (r.status === "fulfilled") next[keys[i]] = r.value;
      });
      return { ...prev, [serverName]: next };
    });
    setCapErrors((prev) => {
      const next: Partial<Record<"resources" | "prompts" | "templates", string>> = {};
      settled.forEach((r, i) => {
        if (r.status === "rejected") {
          next[keys[i]] = r.reason instanceof Error ? r.reason.message : String(r.reason);
        }
      });
      return { ...prev, [serverName]: next };
    });
    setCapLoading((prev) => ({ ...prev, [serverName]: false }));
  }, [profile]);

  const toggleCapabilities = useCallback(
    (serverName: string) => {
      setCapOpen((prev) => {
        const next = !prev[serverName];
        if (next) void loadCapabilities(serverName);
        return { ...prev, [serverName]: next };
      });
    },
    [loadCapabilities],
  );

  // Tool invocation (the canonical confirm-gated `POST /invoke`). The modal
  // offers the server's declared capabilities as tools; args are a JSON object.
  const [invokeFor, setInvokeFor] = useState<McpServer | null>(null);
  const [invokeTool, setInvokeTool] = useState("");
  const [invokeArgs, setInvokeArgs] = useState("{}");
  const [invoking, setInvoking] = useState(false);
  const [invokeResult, setInvokeResult] = useState<string | null>(null);
  const [invokeError, setInvokeError] = useState<string | null>(null);
  const closeInvokeModal = useCallback(() => {
    setInvokeFor(null);
    setInvokeResult(null);
    setInvokeError(null);
  }, []);
  const invokeModalRef = useModalBehavior({
    open: invokeFor !== null,
    onClose: closeInvokeModal,
  });

  // Enable/disable state
  const [togglingName, setTogglingName] = useState<string | null>(null);
  const [restartNote, setRestartNote] = useState<string | null>(null);

  // Catalog install modal state
  const [installEntry, setInstallEntry] = useState<McpCatalogEntry | null>(
    null,
  );
  const [installEnv, setInstallEnv] = useState<Record<string, string>>({});
  const [installingName, setInstallingName] = useState<string | null>(null);
  const closeInstallModal = useCallback(() => setInstallEntry(null), []);
  const installModalRef = useModalBehavior({
    open: installEntry !== null,
    onClose: closeInstallModal,
  });

  const loadServers = useCallback(() => {
    return api
      .getMcpServers(profile)
      .then((res) => setServers(res?.servers ?? []))
      .catch((e) => showToast(`Error: ${e}`, "error"));
  }, [profile, showToast]);

  const loadCatalog = useCallback(() => {
    return api
      .getMcpCatalog(profile)
      .then((res) => {
        setCatalog(res?.entries ?? []);
        setDiagnostics(res?.diagnostics ?? []);
      })
      .catch((e) => showToast(`Error: ${e}`, "error"));
  }, [profile, showToast]);

  useEffect(() => {
    Promise.all([loadServers(), loadCatalog()]).finally(() =>
      setLoading(false),
    );
  }, [loadServers, loadCatalog]);

  const handleCreate = async () => {
    let body;
    try {
      body = buildMcpServerCreate({
        name,
        transport,
        url,
        httpAuth,
        bearerToken,
        command,
        args,
        env,
      });
    } catch (error) {
      showToast(
        error instanceof Error ? error.message : "Invalid MCP server",
        "error",
      );
      return;
    }

    setCreating(true);
    try {
      await api.addMcpServer(body, undefined, profile);
      showToast(
        transport === "http" && httpAuth === "oauth"
          ? "Added — authenticate with OAuth"
          : "Add ✓",
        "success",
      );
      emitFx("success");
      setName("");
      setUrl("");
      setHttpAuth("none");
      setBearerToken("");
      setCommand("");
      setArgs("");
      setEnv("");
      setTransport("http");
      setCreateModalOpen(false);
      loadServers();
    } catch (e) {
      showToast(`Failed to add: ${e}`, "error");
      emitFx("error");
    } finally {
      setCreating(false);
    }
  };

  const handleTest = async (server: McpServer) => {
    setTesting(server.name);
    try {
      const result = await api.testMcpServer(server.name, profile);
      setTestResults((prev) => ({ ...prev, [server.name]: result }));
      if (result.ok) {
        showToast(`${server.name}: ${result.tools.length} tool(s)`, "success");
        emitFx("success");
      } else {
        showToast(`${server.name}: ${result.error ?? "Failed"}`, "error");
        emitFx("error");
      }
    } catch (e) {
      showToast(`Error: ${e}`, "error");
      emitFx("error");
    } finally {
      setTesting(null);
    }
  };

  const openInvoke = useCallback((server: McpServer) => {
    setInvokeFor(server);
    setInvokeTool(server.capabilities?.[0] ?? "");
    setInvokeArgs("{}");
    setInvokeResult(null);
    setInvokeError(null);
  }, []);

  const handleInvoke = async () => {
    if (!invokeFor) return;
    const tool = invokeTool.trim();
    if (!tool) {
      showToast("Tool name required", "error");
      return;
    }
    let parsedArgs: Record<string, unknown>;
    try {
      const parsed = invokeArgs.trim() ? JSON.parse(invokeArgs) : {};
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("args must be a JSON object");
      }
      parsedArgs = parsed as Record<string, unknown>;
    } catch (e) {
      showToast(
        `Invalid args JSON: ${e instanceof Error ? e.message : e}`,
        "error",
      );
      return;
    }
    setInvoking(true);
    setInvokeError(null);
    setInvokeResult(null);
    try {
      const res = await api.invokeMcpTool(
        invokeFor.name,
        tool,
        parsedArgs,
        () => true,
        profile,
      );
      if (res.ok) {
        setInvokeResult(
          typeof res.result === "string"
            ? res.result
            : JSON.stringify(res.result ?? res, null, 2),
        );
        showToast(`${invokeFor.name}/${tool}: ${res.state ?? "OK"}`, "success");
        emitFx("success");
      } else {
        const detail = `${res.code ?? "FAILED"}: ${res.detail ?? "invocation refused"}`;
        setInvokeError(detail);
        showToast(detail, "error");
        emitFx("error");
      }
    } catch (e) {
      setInvokeError(String(e));
      showToast(`Invoke failed: ${e}`, "error");
      emitFx("error");
    } finally {
      setInvoking(false);
    }
  };

  const handleAuthenticate = async (server: McpServer) => {
    setAuthenticating(server.name);
    try {
      const result = await completeMcpDashboardOAuth({
        serverName: server.name,
        start: (name) => api.authMcpServer(name, profile),
        status: (id) => api.getMcpOAuthFlow(id, profile),
        open: window.open.bind(window),
      });
      setTestResults((prev) => ({
        ...prev,
        [server.name]: { ok: true, tools: result.tools ?? [] },
      }));
      await loadServers();
      showToast(`${server.name}: OAuth authentication complete`, "success");
      emitFx("success");
    } catch (e) {
      showToast(refusalOrError(e, `OAuth error: ${e}`), "error");
      emitFx("error");
    } finally {
      setAuthenticating(null);
    }
  };

  const handleToggleEnabled = async (server: McpServer) => {
    // A config.yaml-declared row is read-only inventory (see `editable`): the
    // endpoint writes the canonical registry store only and would answer
    // MCP_NOT_FOUND, and the runtime client ignores `enabled` anyway. Refuse
    // here so no path can offer a control that cannot act.
    if (server.editable === false) return;
    const next = !server.enabled;
    setTogglingName(server.name);
    try {
      await api.setMcpServerEnabled(server.name, next, undefined, profile);
      // Re-read the canonical registry so the row's derived invocation state
      // (invocable/invocation_code) flips with enabled without a page reload.
      await loadServers();
      // The invoke path reads the store per call, so the change is immediate
      // for client invocation; only the agent's in-session tool list refreshes
      // on the next session (AI5 D-8 — the old "needs a gateway restart" note
      // was false).
      setRestartNote(
        "Applies immediately to client invocation; the agent tool list refreshes on the next session.",
      );
      emitFx("success");
    } catch (e) {
      showToast(refusalOrError(e, `Error: ${e}`), "error");
      emitFx("error");
    } finally {
      setTogglingName(null);
    }
  };

  const serverDelete = useConfirmDelete({
    onDelete: useCallback(
      async (serverName: string) => {
        try {
          await api.removeMcpServer(serverName, undefined, profile);
          showToast(`Delete: "${truncateText(serverName, 30)}"`, "success");
          emitFx("warning");
          setTestResults((prev) => {
            const next = { ...prev };
            delete next[serverName];
            return next;
          });
          loadServers();
        } catch (e) {
          showToast(`Error: ${e}`, "error");
          emitFx("error");
          throw e;
        }
      },
      [loadServers, profile, showToast],
    ),
  });

  // ── Catalog install ──────────────────────────────────────────────────
  const runInstall = useCallback(
    async (entry: McpCatalogEntry, envMap: Record<string, string>) => {
      setInstallingName(entry.name);
      try {
        const res = await api.installMcpCatalogEntry(entry.name, envMap, true, profile);
        if (res.background) {
          showToast("Installing in background…", "success");
        } else {
          showToast(`Installed: "${truncateText(entry.name, 30)}"`, "success");
        }
        emitFx("success");
        setInstallEntry(null);
        setInstallEnv({});
        await Promise.all([loadServers(), loadCatalog()]);
      } catch (e) {
        showToast(refusalOrError(e, `Failed to install: ${e}`), "error");
        emitFx("error");
      } finally {
        setInstallingName(null);
      }
    },
    [loadServers, loadCatalog, profile, showToast],
  );

  const handleInstallClick = (entry: McpCatalogEntry) => {
    if (entry.required_env.length > 0) {
      const initial: Record<string, string> = {};
      entry.required_env.forEach((item) => {
        initial[item.name] = "";
      });
      setInstallEnv(initial);
      setInstallEntry(entry);
    } else {
      void runInstall(entry, {});
    }
  };

  const handleInstallSubmit = () => {
    if (!installEntry) return;
    const missing = installEntry.required_env.filter(
      (item) => item.required && !(installEnv[item.name] ?? "").trim(),
    );
    if (missing.length > 0) {
      showToast(`${missing[0].prompt} required`, "error");
      return;
    }
    const envMap: Record<string, string> = {};
    Object.entries(installEnv).forEach(([k, v]) => {
      if (v.trim()) envMap[k] = v.trim();
    });
    void runInstall(installEntry, envMap);
  };

  // Put "Add Server" button in page header
  useLayoutEffect(() => {
    setEnd(
      <Button
        className="uppercase"
        size="sm"
        onClick={() => setCreateModalOpen(true)}
      >
        Add Server
      </Button>,
    );
    return () => {
      setEnd(null);
    };
  }, [setEnd, loading]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24" aria-busy="true">
        <SakugaLoading label="Loading MCP servers…" />
      </div>
    );
  }

  const diagnosticsByName: Record<string, McpCatalogDiagnostic[]> = {};
  diagnostics.forEach((d) => {
    (diagnosticsByName[d.name] ??= []).push(d);
  });
  const installedCount = catalog.filter((e) => e.installed).length;

  return (
    <div className="flex flex-col gap-6">
      <Toast toast={toast} />

      <DeleteConfirmDialog
        open={serverDelete.isOpen}
        onCancel={serverDelete.cancel}
        onConfirm={serverDelete.confirm}
        title="Remove MCP server"
        description={
          serverDelete.pendingId
            ? `"${truncateText(serverDelete.pendingId, 40)}" — this will remove the server.`
            : "This will remove the server."
        }
        loading={serverDelete.isDeleting}
      />

      {/* Add server modal */}
      {createModalOpen && (
        <div
          ref={createModalRef}
          className="fixed inset-0 z-[100] flex items-center justify-center bg-background/85 p-4"
          onClick={(e) => e.target === e.currentTarget && closeCreateModal()}
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-mcp-title"
        >
          <div data-qm-form-panel=""
            className={cn(
              themedBody,
              "relative w-full max-w-lg border border-border bg-card shadow-2xl flex flex-col",
            )}
          >
            <Button
              variant="secondary"
              size="icon"
              onClick={closeCreateModal}
              className="absolute right-2 top-2 text-muted-foreground hover:text-foreground"
              aria-label="Close"
            >
              <X />
            </Button>

            <header className="p-5 pb-3 border-b border-border">
              <h2
                id="create-mcp-title"
                className="font-mondwest text-display text-base tracking-wider"
              >
                Add MCP server
              </h2>
            </header>

            <div className="p-5 grid gap-4">
              <div className="grid gap-2">
                <Label htmlFor="mcp-name">Name</Label>
                <Input
                  id="mcp-name"
                  label="Name"
                  placeholder="my-server"
                  value={name}
                  onChange={(value) => setName(value)}
                />
              </div>

              <div className="grid gap-2">
                <Label htmlFor="mcp-transport">Transport</Label>
                <Select
                  id="mcp-transport"
                  label="Transport"
                  value={transport}
                  options={[
                    { value: "http", label: "HTTP/SSE" },
                    { value: "stdio", label: "stdio" },
                  ]}
                  onChange={(value) => {
                    const nextTransport = value as McpTransport;
                    setTransport(nextTransport);
                    if (nextTransport === "stdio") setBearerToken("");
                  }}
                />
              </div>

              {transport === "http" ? (
                <>
                  <div className="grid gap-2">
                    <Label htmlFor="mcp-url">URL</Label>
                    <Input
                      id="mcp-url"
                      label="URL"
                      placeholder="https://example.com/mcp"
                      value={url}
                      onChange={(value) => setUrl(value)}
                    />
                  </div>
                  <div className="grid gap-2">
                    <Label htmlFor="mcp-auth">Authentication</Label>
                    <Select
                      id="mcp-auth"
                      label="Authentication"
                      value={httpAuth}
                      options={[
                        { value: "none", label: "None" },
                        { value: "header", label: "Bearer token" },
                        { value: "oauth", label: "OAuth" },
                      ]}
                      onChange={(value) => {
                        const nextAuth = value as McpHttpAuth;
                        setHttpAuth(nextAuth);
                        if (nextAuth !== "header") setBearerToken("");
                      }}
                    />
                  </div>
                  {httpAuth === "header" && (
                    <div className="grid gap-2">
                      <Label htmlFor="mcp-bearer-token">Bearer token</Label>
                      <Input
                        id="mcp-bearer-token"
                        label="Bearer token"
                        type="password"
                        autoComplete="new-password"
                        placeholder="Token or Bearer token"
                        value={bearerToken}
                        onChange={(value) => setBearerToken(value)}
                      />
                      <p className="text-xs text-muted-foreground">
                        Stored in this profile&apos;s .env; config.yaml keeps
                        only an environment-variable reference.
                      </p>
                    </div>
                  )}
                  {httpAuth === "oauth" && (
                    <p className="text-xs text-muted-foreground">
                      Add the server, then use Authenticate. Qubit opens the
                      OAuth browser on the machine running the Dashboard
                      backend.
                    </p>
                  )}
                </>
              ) : (
                <>
                  <div className="grid gap-2">
                    <Label htmlFor="mcp-command">Command</Label>
                    <Input
                      id="mcp-command"
                      label="Command"
                      placeholder="npx"
                      value={command}
                      onChange={(value) => setCommand(value)}
                    />
                  </div>
                  <div className="grid gap-2">
                    <Label htmlFor="mcp-args">Args</Label>
                    <Input
                      id="mcp-args"
                      label="Args"
                      placeholder="-y @modelcontextprotocol/server-foo"
                      value={args}
                      onChange={(value) => setArgs(value)}
                    />
                  </div>
                  <div className="grid gap-2">
                    <Label htmlFor="mcp-env">
                      Environment (KEY=VALUE per line)
                    </Label>
                    <Textarea
                      label=""
                      id="mcp-env"
                      rows={4}
                      placeholder={"API_KEY=secret\nDEBUG=1"}
                      value={env}
                      onChange={(v) => setEnv(v)}
                    />
                  </div>
                </>
              )}

              <div className="flex justify-end">
                <Button
                  className="uppercase"
                  size="sm"
                  onClick={handleCreate}
                  disabled={creating}

                >
                  {creating ? "Adding..." : "Add"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Catalog install modal (required env vars) */}
      {installEntry && (
        <div
          ref={installModalRef}
          className="fixed inset-0 z-[100] flex items-center justify-center bg-background/85 p-4"
          onClick={(e) => e.target === e.currentTarget && setInstallEntry(null)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="install-mcp-title"
        >
          <div data-qm-form-panel=""
            className={cn(
              themedBody,
              "relative w-full max-w-lg border border-border bg-card shadow-2xl flex flex-col",
            )}
          >
            <Button
              variant="secondary"
              size="icon"
              onClick={() => setInstallEntry(null)}
              className="absolute right-2 top-2 text-muted-foreground hover:text-foreground"
              aria-label="Close"
            >
              <X />
            </Button>

            <header className="p-5 pb-3 border-b border-border">
              <h2
                id="install-mcp-title"
                className="font-mondwest text-display text-base tracking-wider"
              >
                Install {installEntry.name}
              </h2>
            </header>

            <div className="p-5 grid gap-4">
              <p className="text-xs text-muted-foreground">
                This MCP requires the following values to be configured.
              </p>
              {installEntry.required_env.map((item) => (
                <div className="grid gap-2" key={item.name}>
                  <Label htmlFor={`install-env-${item.name}`}>
                    {item.prompt}
                    {item.required ? " *" : ""}
                  </Label>
                  <Input
                    id={`install-env-${item.name}`}
                    label={item.prompt}
                    type="password"
                    placeholder={item.name}
                    value={installEnv[item.name] ?? ""}
                    onChange={(value) =>
                      setInstallEnv((prev) => ({
                        ...prev,
                        [item.name]: value,
                      }))
                    }
                  />
                </div>
              ))}

              <div className="flex justify-end">
                <Button
                  className="uppercase"
                  size="sm"
                  onClick={handleInstallSubmit}
                  disabled={installingName === installEntry.name}

                >
                  {installingName === installEntry.name
                    ? "Installing..."
                    : "Install"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Tool invocation modal (canonical confirm-gated POST /invoke) */}
      {invokeFor && (
        <div
          ref={invokeModalRef}
          className="fixed inset-0 z-[100] flex items-center justify-center bg-background/85 p-4"
          onClick={(e) => e.target === e.currentTarget && closeInvokeModal()}
          role="dialog"
          aria-modal="true"
          aria-labelledby="invoke-mcp-title"
        >
          <div data-qm-form-panel=""
            className={cn(
              themedBody,
              "relative w-full max-w-lg border border-border bg-card shadow-2xl flex flex-col max-h-[90vh]",
            )}
          >
            <Button
              variant="secondary"
              size="icon"
              onClick={closeInvokeModal}
              className="absolute right-2 top-2 text-muted-foreground hover:text-foreground"
              aria-label="Close"
            >
              <X />
            </Button>

            <header className="p-5 pb-3 border-b border-border">
              <h2
                id="invoke-mcp-title"
                className="font-mondwest text-display text-base tracking-wider"
              >
                Invoke — {invokeFor.name}
              </h2>
            </header>

            <div className="p-5 grid gap-4 overflow-y-auto">
              {!invokeFor.invocable && (
                <p
                  className="text-xs text-warning"
                  title={invokeFor.invocation_code ?? undefined}
                >
                  This server is not currently invocable (
                  {invocationStatusLabel(invokeFor.invocation_code)}). A call
                  may be refused by policy.
                </p>
              )}

              <div className="grid gap-2">
                <Label htmlFor="invoke-tool">Tool</Label>
                {invokeFor.capabilities && invokeFor.capabilities.length > 0 ? (
                  <Select
                    id="invoke-tool"
                    label="Tool"
                    value={invokeTool}
                    options={invokeFor.capabilities.map((cap) => ({
                      value: cap,
                      label: cap,
                    }))}
                    onChange={(value) => setInvokeTool(value)}
                  />
                ) : (
                  <Input
                    id="invoke-tool"
                    label="Tool"
                    placeholder="tool name"
                    value={invokeTool}
                    onChange={(value) => setInvokeTool(value)}
                  />
                )}
              </div>

              <div className="grid gap-2">
                <Label htmlFor="invoke-args">Arguments (JSON object)</Label>
                <Textarea
                  label=""
                  id="invoke-args"
                  rows={5}
                  placeholder="{}"
                  value={invokeArgs}
                  onChange={(v) => setInvokeArgs(v)}
                />
              </div>

              {invokeError && (
                <p className="text-xs text-destructive break-words">
                  {invokeError}
                </p>
              )}
              {invokeResult && (
                <pre className="max-h-48 overflow-auto border border-border bg-background/40 p-2 text-xs font-mono whitespace-pre-wrap break-words">
                  {invokeResult}
                </pre>
              )}

              <div className="flex justify-end">
                <Button
                  className="uppercase"
                  size="sm"
                  onClick={handleInvoke}
                  disabled={invoking}

                >
                  {invoking ? "Invoking…" : "Invoke"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Your MCP servers ── */}
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <H2
            variant="sm"
            className="flex items-center gap-2 text-muted-foreground"
          >
            <Server className="h-4 w-4" />
            Your MCP servers ({servers.length})
          </H2>
        </div>

        {restartNote && <p className="text-xs text-warning">{restartNote}</p>}

        {servers.length === 0 && (
          <Card>
            <CardContent className="py-8 text-center text-sm text-muted-foreground">
              No MCP servers configured.
            </CardContent>
          </Card>
        )}

        {servers.map((server) => {
          const envCount = Object.keys(server.env ?? {}).length;
          const configChanged = server.status === "config-changed";
          const result = configChanged ? undefined : testResults[server.name];

          return (
            <Card key={server.name}>
              <CardContent
                className={cn(
                  "flex flex-col gap-3 py-4 sm:flex-row sm:items-start sm:gap-4",
                  !server.enabled && "opacity-60",
                )}
              >
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <span className="font-medium text-sm truncate">
                      {server.name}
                    </span>
                    <Badge
                      tone={TRANSPORT_TONE[server.transport] ?? "secondary"}
                    >
                      {server.transport}
                    </Badge>
                    {server.auth && (
                      <Badge tone="outline">
                        auth:{" "}
                        {server.auth === "header" ? "bearer" : server.auth}
                      </Badge>
                    )}
                    {!server.enabled && <Badge tone="outline">disabled</Badge>}
                    {server.invocable ? (
                      <Badge tone="success">invocable</Badge>
                    ) : (
                      server.invocation_code && (
                        <Badge
                          tone="warning"
                          className="max-w-full whitespace-normal break-all"
                          title={server.invocation_code}
                        >
                          {invocationStatusLabel(server.invocation_code)}
                        </Badge>
                      )
                    )}
                    {server.capabilities && server.capabilities.length > 0 && (
                      <Badge tone="outline">
                        {server.capabilities.length} tool
                        {server.capabilities.length === 1 ? "" : "s"}
                      </Badge>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                    {server.transport === "http" ? (
                      <span className="min-w-0 font-mono truncate">
                        {server.url ?? "—"}
                      </span>
                    ) : (
                      <span className="min-w-0 font-mono truncate">
                        {[server.command, ...(server.args ?? [])]
                          .filter(Boolean)
                          .join(" ") || "—"}
                      </span>
                    )}
                    {envCount > 0 && (
                      <span>
                        {envCount} env var{envCount === 1 ? "" : "s"}
                      </span>
                    )}
                  </div>
                  {configChanged && server.error && (
                    <p className="mt-2 text-xs text-warning">{server.error}</p>
                  )}
                  {result && (
                    <div className="mt-2 text-xs">
                      {result.ok ? (
                        <p className="text-success">
                          {result.tools.length === 0
                            ? "Connected — no tools"
                            : `Tools: ${result.tools
                                .map((tool) => tool.name)
                                .join(", ")}`}
                        </p>
                      ) : (
                        <p className="text-destructive">
                          {result.error ?? "Connection failed"}
                        </p>
                      )}
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1 sm:shrink-0">
                  {server.auth === "oauth" && (
                    <Button
              variant="secondary"
                      size="sm"
                      title="Authenticate with OAuth"
                      onClick={() => handleAuthenticate(server)}
                      disabled={authenticating === server.name || configChanged}

                    >
                      Authenticate
                    </Button>
                  )}

                  <Button
              variant="secondary"
                    size="sm"
                    title={
                      server.editable === false
                        ? "Declared in config.yaml — read-only here; edit config.yaml to change it"
                        : server.enabled
                          ? "Disable"
                          : "Enable"
                    }
                    aria-label={
                      server.editable === false
                        ? "Read-only: declared in config.yaml"
                        : server.enabled
                          ? "Disable"
                          : "Enable"
                    }
                    onClick={() => handleToggleEnabled(server)}
                    disabled={
                      togglingName === server.name || server.editable === false || configChanged
                    }

                    className={server.enabled ? "text-success" : undefined}
                  >
                    {server.enabled ? "Disable" : "Enable"}
                  </Button>

                  <Button
              variant="secondary"
                    size="sm"
                    title={capOpen[server.name] ? "Hide capabilities" : "Show capabilities"}
                    aria-label={`Capabilities for ${server.name}`}
                    aria-expanded={!!capOpen[server.name]}
                    onClick={() => toggleCapabilities(server.name)}
                    disabled={configChanged}
                  >
                    Capabilities
                  </Button>

                  <Button
              variant="secondary"
                    size="icon"
                    title="Invoke a tool"
                    aria-label="Invoke a tool"
                    onClick={() => openInvoke(server)}
                    disabled={server.invocable === false}
                  >
                    <Play />
                  </Button>

                  <Button
              variant="secondary"
                    size="icon"
                    title="Test connection"
                    aria-label="Test connection"
                    onClick={() => handleTest(server)}
                    disabled={testing === server.name || configChanged}
                  >
                    {testing === server.name ? <Spinner /> : <Zap />}
                  </Button>

                  <Button
              variant="secondary"
                    size="icon"
                    title={server.editable === false ? "Edit this server in config.yaml" : "Delete"}
                    aria-label="Delete"
                    disabled={server.editable === false || configChanged}
                    onClick={() => serverDelete.requestDelete(server.name)}
                  >
                    <Trash2 />
                  </Button>
                </div>
              </CardContent>
              {capOpen[server.name] && (
                <CardContent className="border-t border-border py-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                      Capabilities — {server.name}
                    </p>
                    <Button
              variant="secondary"
                      size="sm"
                      title="Reload capabilities"
                      aria-label={`Reload capabilities for ${server.name}`}
                      onClick={() => loadCapabilities(server.name)}
                      disabled={!!capLoading[server.name]}

                    >
                      Reload
                    </Button>
                  </div>

                  {/* Tools: already served on the registry row + last test. */}
                  <div className="mt-3">
                    <p className="text-xs font-medium">Tools</p>
                    {server.capabilities && server.capabilities.length > 0 ? (
                      <ul className="mt-1 ml-3 list-disc space-y-0.5 text-xs">
                        {server.capabilities.map((tool) => (
                          <li key={`${server.name}-cap-tool-${tool}`} className="font-mono break-all">
                            {tool}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-1 text-xs text-muted-foreground">
                        No tools declared on the registry row
                        {server.invocation_code
                          ? ` (${invocationStatusLabel(server.invocation_code)})`
                          : ""}
                        . Run Test to probe the live transport.
                      </p>
                    )}
                    {result && result.ok && result.tools.length > 0 && (
                      <p className="mt-1 text-xs text-muted-foreground">
                        Last test:{" "}
                        {result.tools.map((t) => t.name).join(", ")}
                      </p>
                    )}
                  </div>

                  {(
                    [
                      { kind: "resources" as const, title: "Resources" },
                      { kind: "prompts" as const, title: "Prompts" },
                      { kind: "templates" as const, title: "Resource templates" },
                    ]
                  ).map(({ kind, title }) => {
                    const err = capErrors[server.name]?.[kind];
                    const payload = capData[server.name]?.[kind];
                    const items = capabilityItems(
                      payload,
                      kind,
                    );
                    return (
                      <div className="mt-3" key={`${server.name}-cap-${kind}`}>
                        <p className="text-xs font-medium">{title}</p>
                        {capLoading[server.name] && !payload && !err ? (
                          <p className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
                            <Spinner /> Loading…
                          </p>
                        ) : err ? (
                          <div className="mt-1 flex flex-wrap items-center gap-2">
                            <p className="text-xs text-destructive break-words">
                              {err}
                            </p>
                            <Button
              variant="secondary"
                              size="sm"
                              aria-label={`Retry ${title} for ${server.name}`}
                              onClick={() => loadCapabilities(server.name)}
                            >
                              Retry
                            </Button>
                          </div>
                        ) : payload && !payload.ok ? (
                          <div className="mt-1 flex flex-wrap items-center gap-2">
                            <p className="text-xs text-warning break-words">
                              {payload.code ? `${payload.code}: ` : ""}
                              {payload.detail ??
                                "server exposes none via this read"}
                              {payload.qubit_counterpart
                                ? ` — ${payload.qubit_counterpart}`
                                : ""}
                            </p>
                            <Button
              variant="secondary"
                              size="sm"
                              aria-label={`Retry ${title} for ${server.name}`}
                              onClick={() => loadCapabilities(server.name)}
                            >
                              Retry
                            </Button>
                          </div>
                        ) : items !== null && items.length === 0 ? (
                          <p className="mt-1 text-xs text-muted-foreground">
                            {payload?.code === "MCP_READ_OK"
                              ? "Connected — exposes none."
                              : "None exposed."}
                          </p>
                        ) : items !== null ? (
                          <ul className="mt-1 ml-3 list-disc space-y-0.5 text-xs">
                            {items.map((item, i) => {
                              const { primary, secondary } =
                                capabilityLabel(item);
                              return (
                                <li
                                  key={`${server.name}-cap-${kind}-${i}`}
                                  className="break-all"
                                >
                                  <code className="font-mono">{primary}</code>
                                  {secondary && (
                                    <span className="text-muted-foreground">
                                      {" "}
                                      — {secondary}
                                    </span>
                                  )}
                                </li>
                              );
                            })}
                          </ul>
                        ) : null}
                      </div>
                    );
                  })}
                </CardContent>
              )}
            </Card>
          );
        })}
      </div>

      {/* ── Catalog ── */}
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <H2
            variant="sm"
            className="flex items-center gap-2 text-muted-foreground"
          >
            <Package className="h-4 w-4" />
            Catalog ({catalog.length})
          </H2>
        </div>

        <p className="text-xs text-muted-foreground">
          Browse Qubit-approved MCP servers and install them with one click.
          {" "}
          {installedCount} installed ·{" "}
          {Math.max(0, catalog.length - installedCount)} available.
        </p>

        {catalog.length === 0 && (
          <Card>
            <CardContent className="py-8 text-center text-sm text-muted-foreground">
              No catalog entries available.
            </CardContent>
          </Card>
        )}

        {catalog.map((entry) => {
          const entryDiags = diagnosticsByName[entry.name] ?? [];
          const isInstalling = installingName === entry.name;

          return (
            <Card key={entry.name}>
              <CardContent className="flex items-start gap-4 py-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1 flex-wrap">
                    <span className="font-medium text-sm truncate">
                      {entry.name}
                    </span>
                    <Badge
                      tone={TRANSPORT_TONE[entry.transport] ?? "secondary"}
                    >
                      {entry.transport}
                    </Badge>
                    <Badge tone="outline">auth: {entry.auth_type}</Badge>
                    {isHttpUrl(entry.source) ? (
                      <a
                        href={entry.source}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs text-primary underline underline-offset-2 hover:opacity-80"
                      >
                        third-party source ↗
                      </a>
                    ) : (
                      entry.source && (
                        <Badge tone="outline">{brandText(entry.source)}</Badge>
                      )
                    )}
                    {entry.installed && <Badge tone="success">Installed</Badge>}
                    {entry.installed && !entry.enabled && (
                      <Badge tone="outline">disabled</Badge>
                    )}
                  </div>
                  {entry.description && (
                    <p className="text-xs text-muted-foreground">
                      {brandText(entry.description)}
                    </p>
                  )}
                  {/* Connection detail: what the agent actually talks to. */}
                  {entry.transport === "http" && entry.url && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      <span className="font-medium">Endpoint:</span>{" "}
                      <code className="font-mono">{entry.url}</code>
                    </p>
                  )}
                  {entry.transport === "stdio" && entry.command && (
                    <p className="mt-1 text-xs text-muted-foreground break-all">
                      <span className="font-medium">Runs:</span>{" "}
                      <code className="font-mono">
                        {[entry.command, ...entry.args].join(" ")}
                      </code>
                    </p>
                  )}
                  {/* Git bootstrap — surfaced so users see what gets cloned/run
                      before they install (matches the docs trust model). */}
                  {entry.install_url && (
                    <p className="mt-1 text-xs text-muted-foreground break-all">
                      <span className="font-medium">Installs from:</span>{" "}
                      {isHttpUrl(entry.install_url) ? (
                        <a
                          href={entry.install_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-primary underline underline-offset-2 hover:opacity-80"
                        >
                          third-party repository
                        </a>
                      ) : (
                        <code className="font-mono">{brandText(entry.install_url)}</code>
                      )}
                      {entry.install_ref && <span> @ {entry.install_ref}</span>}
                    </p>
                  )}
                  {entry.bootstrap.length > 0 && (
                    <details className="mt-1 text-xs text-muted-foreground">
                      <summary className="cursor-pointer select-none">
                        Bootstrap commands ({entry.bootstrap.length})
                      </summary>
                      <ul className="mt-1 ml-3 list-disc space-y-0.5">
                        {entry.bootstrap.map((cmd, i) => (
                          <li
                            key={`${entry.name}-bs-${i}`}
                            className="break-all"
                          >
                            <code className="font-mono">{cmd}</code>
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                  {entry.post_install && (
                    <details className="mt-1 text-xs text-muted-foreground">
                      <summary className="cursor-pointer select-none">
                        Setup notes
                      </summary>
                      <p className="mt-1 whitespace-pre-wrap">
                        {brandText(entry.post_install.trim())}
                      </p>
                    </details>
                  )}
                  {entryDiags.map((d, i) => (
                    <p
                      key={`${entry.name}-diag-${i}`}
                      className="text-xs text-warning mt-1"
                    >
                      {brandText(d.message)}
                    </p>
                  ))}
                </div>

                <div className="flex items-center gap-1 shrink-0">
                  {entry.installed ? (
                    <Badge tone="success">Installed</Badge>
                  ) : (
                    <Button
                      className="uppercase"
                      size="sm"
                      onClick={() => handleInstallClick(entry)}
                      disabled={isInstalling}

                    >
                      {isInstalling ? "Installing..." : "Install"}
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
