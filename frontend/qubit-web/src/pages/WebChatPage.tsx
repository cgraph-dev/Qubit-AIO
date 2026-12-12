/**
 * Qubit WebChat — a separate minimal chat page on the Qubit SSE transport.
 *
 * Explicitly NOT a duplex socket: turns stream over
 * `POST /api/qubit/chat/stream` (the same `voicebridge.chat_transport` SSE
 * module both chats use), mirroring the sibling stream-reader pattern
 * (`start` / `delta` / `progress` / `report` / `done` frames). Session state
 * is server-backed: the page creates or reuses a chat-session id, reloads
 * the persisted transcript on mount, and reconnects with resume (a failed
 * turn keeps the transcript and offers Retry on the SAME session id).
 * Display projection mirrors the upstream webchat semantics the port keeps:
 * bounded history load, session-id continuity across reconnects, and no
 * local transcript invention. No voice controls (the voice surface owns
 * those), no PTY (the terminal surface owns that).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";

import { Markdown } from "@/components/Markdown";
import {
  createWebchatSession,
  getWebchatHistory,
  listWebchatSessions,
  streamWebchatTurn,
} from "@/lib/ocFamilyWebchatApi";
import type { ChatStreamEvent } from "@/lib/api";
import { Button, SakugaLoading, Textarea, emitFx } from "@/sakuga/ui";

interface WebchatMessage {
  role: "user" | "assistant";
  text: string;
  /** Small render-time metadata line (model / elapsed). */
  meta?: string;
  /** Source URLs from a finished build/report frame. */
  sources?: string[];
}

interface WebchatProgress {
  status: string;
  detail?: string;
  task?: string;
}

type WebchatStatus = "loading" | "idle" | "streaming" | "error";

function receiptMeta(event: ChatStreamEvent): string | undefined {
  const parts: string[] = [];
  if (event.receipt?.model) parts.push(String(event.receipt.model));
  if (typeof event.elapsed_ms === "number") parts.push(`${event.elapsed_ms} ms`);
  return parts.length ? parts.join(" · ") : undefined;
}

export function WebChatPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedSession = searchParams.get("session");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<WebchatMessage[]>([]);
  const [progress, setProgress] = useState<WebchatProgress[]>([]);
  const [status, setStatus] = useState<WebchatStatus>("loading");
  const [error, setError] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [loadRevision, setLoadRevision] = useState(0);
  const lastPromptRef = useRef<string>("");
  const sessionRef = useRef<string | null>(null);
  const mountedRef = useRef(true);
  const scopeRef = useRef(0);
  const turnRef = useRef<AbortController | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Session create/reuse + bounded history load (server is the authority).
  useEffect(() => {
    let cancelled = false;
    scopeRef.current += 1;
    turnRef.current?.abort();
    turnRef.current = null;
    sessionRef.current = null;
    lastPromptRef.current = "";
    setSessionId(null);
    setMessages([]);
    setProgress([]);
    setInput("");
    setStatus("loading");
    setError(null);
    async function init() {
      try {
        let id = requestedSession;
        if (!id) {
          const listed = await listWebchatSessions(50, 0);
          if (cancelled || !mountedRef.current) return;
          id = listed.sessions?.[0]?.id ?? null;
        }
        if (id) {
          const history = await getWebchatHistory(id);
          if (cancelled || !mountedRef.current) return;
          setMessages(
            (history.messages ?? []).map((m) => ({
              role: m.role === "user" ? "user" : "assistant",
              text: m.content,
            })),
          );
        } else {
          const created = await createWebchatSession("webchat");
          id = created.session.id;
        }
        if (cancelled || !mountedRef.current) return;
        sessionRef.current = id;
        setSessionId(id);
        setStatus("idle");
      } catch (e) {
        if (cancelled || !mountedRef.current) return;
        setError(e instanceof Error ? e.message : String(e));
        setStatus("error");
      }
    }
    void init();
    return () => {
      cancelled = true;
      turnRef.current?.abort();
    };
  }, [requestedSession, loadRevision]);

  useEffect(() => {
    if (status !== "idle" || !sessionId || requestedSession) return;
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("session", sessionId);
      return next;
    }, { replace: true });
  }, [status, sessionId, requestedSession, setSearchParams]);

  const runTurn = useCallback(async (text: string, session: string) => {
    if (turnRef.current) return;
    const request = new AbortController();
    turnRef.current = request;
    const active = () => !request.signal.aborted && mountedRef.current;
    lastPromptRef.current = text;
    setMessages((prev) => [...prev, { role: "user", text }]);
    setProgress([]);
    setError(null);
    setStatus("streaming");
    let acc = "";
    const accIndexRef = { i: -1 };
    setMessages((prev) => {
      accIndexRef.i = prev.length;
      return [...prev, { role: "assistant", text: "" }];
    });
    const patchAssistant = (fn: (m: WebchatMessage) => WebchatMessage) =>
      active() && setMessages((prev) =>
        active() ? prev.map((m, i) => (i === accIndexRef.i ? fn(m) : m)) : prev,
      );
    try {
      await streamWebchatTurn({ text, session }, {
        onStart: (event) => {
          if (!active()) return;
          const sid =
            event.session_id ?? event.session ?? (typeof event.session === "string" ? event.session : undefined);
          if (typeof sid === "string" && sid) {
            sessionRef.current = sid;
            setSessionId(sid);
          }
        },
        onDelta: (delta) => {
          acc += delta;
          const snapshot = acc;
          patchAssistant((m) => ({ ...m, text: snapshot }));
        },
        onProgress: (event) => {
          if (!active()) return;
          setProgress((prev) => [
            ...prev,
            {
              status: event.status ?? event.event,
              detail: event.detail,
              task: event.task,
            },
          ]);
          if (event.text) {
            const snapshot = (acc + event.text);
            acc = snapshot;
            patchAssistant((m) => ({ ...m, text: snapshot }));
          }
        },
        onDone: (event) => {
          if (!active()) return;
          lastPromptRef.current = "";
          const reply =
            event.reply ?? (typeof acc === "string" && acc ? acc : "");
          const meta = receiptMeta(event);
          const sources = event.sources ?? event.receipt?.sources;
          patchAssistant((m) => ({
            ...m,
            text: reply || m.text,
            ...(meta ? { meta } : {}),
            ...(sources?.length ? { sources } : {}),
          }));
          setProgress([]);
          setStatus("idle");
          emitFx("success");
        },
        onError: (event) => {
          if (!active()) return;
          // Transcript is kept; reconnect resumes via Retry on the same id.
          setError(event.detail || event.code || "STREAM_ERROR");
          setStatus("error");
          emitFx("error");
        },
        onCancelled: () => {
          if (!active()) return;
          lastPromptRef.current = "";
          setProgress([]);
          setStatus("idle");
        },
      }, request.signal);
    } catch (e) {
      if (active()) {
        const detail = e instanceof Error ? e.message : String(e);
        if (detail.startsWith("[CHAT_ADMISSION_UNCONFIRMED]")) lastPromptRef.current = "";
        setError(detail);
        setStatus("error");
        emitFx("error");
      }
    } finally {
      if (turnRef.current === request) turnRef.current = null;
    }
  }, []);

  const handleSend = useCallback(() => {
    const text = input.trim();
    const session = sessionRef.current;
    if (!text || status === "streaming" || status === "loading" || !session) return;
    setInput("");
    void runTurn(text, session);
  }, [input, status, runTurn]);

  const handleRetry = useCallback(() => {
    const session = sessionRef.current;
    const text = lastPromptRef.current;
    if (status === "streaming" || status === "loading") return;
    if (!text || !session) {
      if (!requestedSession && session) {
        setSearchParams((prev) => {
          const next = new URLSearchParams(prev);
          next.set("session", session);
          return next;
        }, { replace: true });
      } else {
        setLoadRevision((value) => value + 1);
      }
      return;
    }
    setError(null);
    void runTurn(text, session);
  }, [status, runTurn, requestedSession, setSearchParams]);

  const handleNewChat = useCallback(async () => {
    if (status === "streaming" || status === "loading") return;
    const scope = scopeRef.current;
    lastPromptRef.current = "";
    setStatus("loading");
    setError(null);
    try {
      const created = await createWebchatSession("webchat");
      if (!mountedRef.current || scope !== scopeRef.current) return;
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set("session", created.session.id);
        return next;
      });
    } catch (e) {
      if (!mountedRef.current || scope !== scopeRef.current) return;
      setError(e instanceof Error ? e.message : String(e));
      setStatus("error");
    }
  }, [status, setSearchParams]);

  const streaming = status === "streaming";

  return (
    <div className="qb-chat h-full p-4" data-testid="webchat-page">
      <header className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold">WebChat</h2>
          <p className="qb-bubble-meta" data-testid="webchat-session">
            {sessionId ? `Session ${sessionId}` : "Opening session…"}
          </p>
        </div>
        <Button
          aria-label="New chat"
          data-testid="webchat-new"
          disabled={streaming || status === "loading"}
          onClick={handleNewChat}
        >
          New chat
        </Button>
      </header>

      <div className="qb-chat-scroll" data-testid="webchat-transcript">
        {messages.length === 0 && status === "idle" && (
          <div className="qb-hero">
            <p className="qb-hero-title">WebChat</p>
            <p className="qb-hero-sub">
              Start a new conversation below. History is stored on the server.
            </p>
            <div className="qb-starters">
              {["Summarize the latest session", "What changed today?", "Open a new task"].map(
                (prompt) => (
                  <Button
                    key={prompt}
                    variant="secondary"
                    className="text-left"
                    onClick={() => setInput(prompt)}
                  >
                    {prompt}
                  </Button>
                ),
              )}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            data-testid={`webchat-message-${i}`}
            data-role={m.role}
            className={m.role === "user" ? "qb-bubble-row-user" : "qb-bubble-row-assistant"}
          >
            <div className={m.role === "user" ? "qb-bubble-user" : "qb-bubble-assistant"}>
              {m.role === "user" ? (
                <span className="text-sm">{m.text}</span>
              ) : (
                <Markdown
                  content={m.text || "…"}
                  streaming={streaming && i === messages.length - 1}
                />
              )}
              {m.meta && <div className="qb-bubble-meta">{m.meta}</div>}
              {m.sources && m.sources.length > 0 && (
                <ul className="qb-bubble-sources">
                  {m.sources.map((s, j) => (
                    <li key={j}>
                      <a href={s} target="_blank" rel="noreferrer" className="underline">
                        {s}
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        ))}
        {progress.length > 0 && (
          <div data-testid="webchat-progress" className="qb-progress">
            {progress.map((p, i) => (
              <div key={i}>
                {p.task ? `${p.task}: ` : ""}
                {p.status}
                {p.detail ? ` — ${p.detail}` : ""}
              </div>
            ))}
          </div>
        )}
      </div>

      {status === "error" && error && (
        <div data-testid="webchat-error" role="alert" className="qb-error">
          <span>{error}</span>{" "}
          <Button
            variant="secondary"
            aria-label="Retry"
            data-testid="webchat-retry"
            onClick={handleRetry}
          >
            Retry
          </Button>
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleSend();
        }}
        className="qb-composer"
      >
        <Textarea
          label="Message"
          data-testid="webchat-input"
          aria-label="Message"
          value={input}
          onChange={(value) => setInput(value)}
          rows={1}
          autoResize
          placeholder="Type a message…"
          className="qb-composer-input"
          style={{ maxHeight: 180, overflowY: "auto" }}
        />
        <Button
          aria-label="Send"
          data-testid="webchat-send"
          className="qb-send-btn"
          disabled={streaming || status === "loading" || !sessionId || !input.trim()}
          onClick={handleSend}
        >
          Send
        </Button>
      </form>

      {status === "loading" && (
        <div className="qb-progress" aria-busy="true">
          <SakugaLoading label="Opening session…" />
        </div>
      )}
      <p data-testid="webchat-status" className="qb-progress">
        {status === "loading" && "Opening session…"}
        {status === "idle" && "Ready"}
        {status === "streaming" && "Streaming…"}
        {status === "error" && (lastPromptRef.current ? "Retry sends the last message again." : "Retry reloads session history.")}
      </p>
    </div>
  );
}

export default WebChatPage;
