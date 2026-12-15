/** "Past session" — what a session-search result (Ctrl+P) or a Recently
 * closed row's "Continue in a new session…" opens: where the conversation was, how to get back
 * to it (Open / Reopen / its resume command), and the hand-off prompt that
 * lets a NEW session continue it, in a short (focused) or long (full) form,
 * to copy or to start right away in any installed CLI.
 *
 * Mounted once by the command palette (always in the tree) and drawn in a
 * portal, so it stacks over the palette or the Recently closed dialog. Its
 * state is lib/sessionSearch.ts's tiny store, not a store dialog id.
 * No window.prompt/alert/confirm: they do nothing in the desktop app. */

import { useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "../../api/client";
import type { Instance } from "../../api/types";
import { copyText } from "../../lib/clipboard";
import { errorPop } from "../../lib/errorPop";
import { selectSession } from "../../lib/sessionActions";
import {
  ageText,
  closePastSession,
  CONTINUE_LABEL,
  CONTINUE_TITLE,
  fetchHandoff,
  handoffCreateBody,
  oneLine,
  usePastSession,
  type Handoff,
  type HandoffForm,
  type SearchHit,
} from "../../lib/sessionSearch";
import { toast } from "../../lib/toast";
import { refreshInstances, refreshRecentlyClosed } from "../../state/queries";
import { Modal } from "../Modal";
import "./PastSessionDialog.css";

interface ProviderStatus {
  name: string;
  installed?: boolean;
}

/** The snippet with its matches in <mark>. */
function Snippet({ hit }: { hit: SearchHit }) {
  const text = hit.snippet || hit.first_prompt || "";
  if (!hit.marks?.length) return <>{oneLine(text)}</>;
  const parts: ReactNode[] = [];
  let at = 0;
  hit.marks.forEach(([s, e], i) => {
    if (s > at) parts.push(<span key={"t" + i}>{text.slice(at, s)}</span>);
    parts.push(<mark key={"m" + i}>{text.slice(s, e)}</mark>);
    at = e;
  });
  if (at < text.length) parts.push(<span key="end">{text.slice(at)}</span>);
  return <>{parts}</>;
}

export function PastSessionDialog() {
  const view = usePastSession();
  const [form, setForm] = useState<HandoffForm>("focused");
  const [handoff, setHandoff] = useState<Handoff | null>(null);
  const [prompt, setPrompt] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [agents, setAgents] = useState<string[]>([]);
  const [agent, setAgent] = useState("");
  const [busy, setBusy] = useState(false);
  const [memoryAsk, setMemoryAsk] = useState("");

  const target = view?.target;
  const targetKey = target ? JSON.stringify(target) : "";

  useEffect(() => {
    if (!target) return;
    let live = true;
    setLoading(true);
    setError("");
    fetchHandoff(target, form)
      .then((h) => {
        if (!live) return;
        setHandoff(h);
        setPrompt(h.prompt);
        setAgent((a) => a || h.source.provider || "");
      })
      .catch((err) => {
        if (!live) return;
        setHandoff(null);
        setPrompt("");
        setError((err as Error).message);
      })
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
    // targetKey stands for target (a fresh object each open).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [targetKey, form]);

  useEffect(() => {
    if (!target) return;
    setMemoryAsk("");
    api<{ providers?: ProviderStatus[] }>("/api/providers/status")
      .then((d) => setAgents((d.providers || []).filter((p) => p.installed !== false).map((p) => p.name)))
      .catch(() => setAgents([]));
  }, [targetKey]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!view) {
      setForm("focused");
      setHandoff(null);
      setPrompt("");
      setAgent("");
      setError("");
    }
  }, [view]);

  if (!view) return null;
  const hit = view.hit;
  const title = hit?.title || handoff?.source.title || view.title || "Past session";
  const src = handoff?.source;

  const reopen = async (closedId: string) => {
    setBusy(true);
    try {
      const inst = await api<Instance>(`/api/recently-closed/${encodeURIComponent(closedId)}/reopen`, { method: "POST" });
      closePastSession();
      await refreshInstances();
      refreshRecentlyClosed();
      if (inst?.title) selectSession(inst.title);
      toast("Reopened " + (inst?.title || title));
    } catch (err) {
      errorPop("Reopen failed", (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const start = async (anyway = false) => {
    if (!src) return;
    setBusy(true);
    try {
      const body = handoffCreateBody(src, agent || src.provider, prompt);
      const inst = await api<Instance>("/api/instances", { json: anyway ? { ...body, start_anyway: true } : body });
      closePastSession();
      await refreshInstances();
      if (inst?.title) selectSession(inst.title);
      toast("Started " + (inst?.title || "a new session") + " — it picks up where the old one left off");
    } catch (err) {
      const b = err instanceof ApiError ? (err.body as { memory_confirm?: boolean } | null) : null;
      if (b && b.memory_confirm) setMemoryAsk((err as Error).message);
      else errorPop("Couldn't start the session", (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const open = hit?.open;
  return (
    <Modal id="past-session" portal onClose={closePastSession} role="dialog" aria-label={"Past session " + title}>
      <div className="modal-content past-session">
        <h2 className="past-title">{title}</h2>
        <p className="past-meta muted">
          {[
            hit?.repo || (src?.repo ? src.repo.split("/").filter(Boolean).pop() : ""),
            hit?.branch || src?.branch,
            hit?.provider || src?.provider,
            hit ? ageText(hit.updated_at) : "",
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {hit && (
          <p className="past-snippet">
            <Snippet hit={hit} />
          </p>
        )}
        {open && (
          <div className="past-open">
            {open.kind === "select" && (
              <button
                className="btn btn-primary btn-sm"
                type="button"
                onClick={() => {
                  closePastSession();
                  selectSession(open.title);
                }}
              >
                Open session
              </button>
            )}
            {open.kind === "reopen" && (
              <button className="btn btn-primary btn-sm" type="button" disabled={busy || open.exists === false} onClick={() => void reopen(open.closed_id)}>
                Reopen
              </button>
            )}
            {open.kind === "resume" && open.command && (
              <button
                className="btn btn-secondary btn-sm"
                type="button"
                title={(open.folder ? "cd " + open.folder + " && " : "") + open.command}
                onClick={() =>
                  void copyText((open.folder ? "cd " + JSON.stringify(open.folder) + " && " : "") + open.command).then(
                    (ok) => toast(ok ? "Resume command copied" : "Couldn't copy")
                  )
                }
              >
                Copy resume command
              </button>
            )}
            {open.kind === "reopen" && open.exists === false && (
              <span className="muted"> Its folder is gone; continue it in a new session instead.</span>
            )}
          </div>
        )}

        <div className="past-handoff">
          <div className="past-handoff-head">
            <strong title={CONTINUE_TITLE}>{CONTINUE_LABEL}</strong>
            <span className="past-forms" role="radiogroup" aria-label="Prompt length">
              {(["focused", "full"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  role="radio"
                  aria-checked={form === f}
                  className={"past-form-opt" + (form === f ? " active" : "")}
                  onClick={() => setForm(f)}
                >
                  {f === "focused" ? "Short" : "Full"}
                </button>
              ))}
            </span>
          </div>
          <p className="muted past-help">
            The task, what was done, what is still open and the files it touched. The old conversation is quoted as
            history, not orders. Edit it before you send it if you like.
          </p>
          {error ? (
            <p className="error">{error}</p>
          ) : (
            <textarea
              className="past-prompt"
              aria-label="Prompt for the new session"
              value={loading && !prompt ? "Writing the prompt…" : prompt}
              readOnly={loading}
              onChange={(e) => setPrompt(e.target.value)}
              spellCheck={false}
            />
          )}
          {handoff && (
            <p className="muted past-count">
              {prompt.length.toLocaleString()} characters
              {src && !src.folder_exists && src.repo ? " · its folder is gone: the new session gets a fresh worktree" : ""}
            </p>
          )}
          {memoryAsk && (
            <p className="past-memory">
              {memoryAsk}{" "}
              <button className="btn btn-secondary btn-sm" type="button" disabled={busy} onClick={() => void start(true)}>
                Start anyway
              </button>
            </p>
          )}
          <div className="past-actions">
            <button
              className="btn btn-ghost"
              type="button"
              disabled={!prompt || loading}
              onClick={() => void copyText(prompt).then((ok) => toast(ok ? "Prompt copied" : "Couldn't copy"))}
            >
              Copy
            </button>
            <button className="btn btn-secondary past-close" type="button" onClick={closePastSession}>
              Close
            </button>
            <label className="past-agent">
              in{" "}
              <select value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Agent for the new session">
                {[...new Set([agent, ...agents].filter(Boolean))].map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!prompt || loading || busy || !src || (!src.folder_exists && !src.repo)}
              onClick={() => void start(false)}
            >
              Start new session
            </button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
