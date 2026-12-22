/** The Router window (lib/promptRouter, docs/web-ui.md "Router"): one chat
 * box that sends each prompt to the session it belongs to.
 *
 * Type at the bottom, Enter. The server picks (POST /api/router/route): a
 * session you named ("@login-fix …", "tell docs to …"), else a small
 * model's pick, else the session whose task shares the prompt's words.
 * A sure pick is sent after three seconds with Undo; a not-sure one (or
 * every one, with "Always ask before sending") shows up to three sessions
 * and New session as buttons, and nothing is sent until one is clicked.
 *
 * Each sent prompt stays as a bubble: "→ <session>" (click opens it), a
 * small "why" line, and "Wrong one?" — which offers the other picks and
 * sends it there too (the history marks the first one wrong). The history
 * lives on the server (the last 200), so a reload keeps it.
 *
 * Not a modal: a floating card on the right, the app live behind it. Esc
 * or ✕ closes it; Alt+P, the top bar's Router and the palette open it. */

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { ApiError } from "../../api/client";
import { useConfig } from "../../state/queries";
import { useRouterUi, ROUTER_BLURB, ROUTER_LABEL } from "../../lib/promptRouter";
import { selectSession } from "../../lib/sessionActions";
import { windowName } from "../../lib/windowName";
import { btnClass } from "../ui/Button";
import {
  UNDO_MS,
  TEXT_MAX,
  choiceButtons,
  clearRouter,
  failedItem,
  loadRouter,
  memoryConfirmText,
  newLabel,
  nextStep,
  routePrompt,
  sendRouted,
  pickTargets,
  namesLine,
  setAskFirst,
  statusWord,
  whyLine,
  type RoutePick,
  type RouterItem,
  type SendBody,
} from "./routerModel";
import "./RouterWindow.css";

/** The prompt not yet in the history: being routed, waiting out its Undo,
 * waiting for a pick, being sent, or held for "Start anyway". */
type Pending =
  | { phase: "routing"; typed: string }
  | { phase: "countdown"; typed: string; pick: RoutePick }
  | { phase: "ask"; typed: string; pick: RoutePick; corrects?: RouterItem }
  | { phase: "sending"; typed: string; to: string }
  | { phase: "memory"; typed: string; body: SendBody; message: string };

function errText(err: unknown): string {
  return (err as Error)?.message || "Couldn't reach MindFlock. Try again.";
}

export function RouterWindow() {
  const guest = !!useConfig().data?.guest;
  const open = useRouterUi((s) => s.open);
  const n = useRouterUi((s) => s.n);
  const [items, setItems] = useState<RouterItem[]>([]);
  const [askFirst, setAskFirstState] = useState(false);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [error, setError] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // The history, each time it opens (another tab may have sent since).
  useEffect(() => {
    if (!open || guest) return;
    let live = true;
    loadRouter()
      .then((s) => {
        if (!live) return;
        setItems(s.items);
        setAskFirstState(s.ask_first);
      })
      .catch((err) => live && setError(errText(err)));
    return () => {
      live = false;
    };
  }, [open, guest]);

  useEffect(() => {
    if (open) inputRef.current?.focus({ preventScroll: true });
  }, [open, n]);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [items.length, pending?.phase]);

  // Closing (or leaving) never sends a prompt still in its Undo pause.
  useEffect(() => {
    if (open) return;
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setPending((p) => {
      if (p?.phase !== "countdown") return p;
      setDraft(p.typed); // back in the box, unsent
      return null;
    });
  }, [open]);
  useEffect(() => () => void (timer.current && clearTimeout(timer.current)), []);

  if (guest || !open) return null;

  const close = () => useRouterUi.getState().close();

  const send = async (body: SendBody, typed: string) => {
    setPending({ phase: "sending", typed, to: body.new ? "a new session" : body.target || "" });
    setError("");
    try {
      const item = await sendRouted(body);
      if (item) setItems((xs) => [...xs.map((x) => (x.id === body.corrects ? { ...x, wrong: true } : x)), item]);
      setPending(null);
    } catch (err) {
      const b = err instanceof ApiError ? err.body : null;
      const mem = memoryConfirmText(b);
      if (mem) {
        setPending({ phase: "memory", typed, body, message: mem });
        return;
      }
      const item = failedItem(b);
      if (item) setItems((xs) => [...xs, item]);
      else setError(errText(err));
      setPending(null);
    }
  };

  const sendTo = (pick: RoutePick, typed: string, target: string | null, how: string, corrects?: RouterItem) =>
    send(
      {
        text: pick.text || typed,
        ...(target ? { target } : { new: true, repo_path: pick.repo?.kind === "repo" ? pick.repo.path : "" }),
        how,
        reason: how === pick.how ? pick.reason : "",
        confidence: pick.confidence,
        ...(corrects ? { corrects: corrects.id } : {}),
      },
      typed
    );

  /** One prompt for several named sessions: each gets it, one after the
   * other, and each has its own line in the history saying so. */
  const sendAll = async (pick: RoutePick, typed: string, how: string) => {
    for (const t of pickTargets(pick)) await sendTo(pick, typed, t, how);
  };

  const submit = async () => {
    const typed = draft.trim().slice(0, TEXT_MAX);
    if (!typed || pending) return;
    setDraft("");
    setError("");
    setPending({ phase: "routing", typed });
    let pick: RoutePick;
    try {
      pick = await routePrompt(typed);
    } catch (err) {
      setPending(null);
      setDraft(typed);
      setError(errText(err));
      return;
    }
    if (nextStep(pick, askFirst) === "ask") {
      setPending({ phase: "ask", typed, pick });
      return;
    }
    setPending({ phase: "countdown", typed, pick });
    timer.current = setTimeout(() => {
      timer.current = null;
      void sendAll(pick, typed, pick.how);
    }, UNDO_MS);
  };

  const undo = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (pending) setDraft(pending.typed);
    setPending(null);
    inputRef.current?.focus();
  };

  const wrongOne = async (item: RouterItem) => {
    if (pending) return;
    setError("");
    setPending({ phase: "routing", typed: item.text });
    try {
      const pick = await routePrompt(item.text);
      setPending({ phase: "ask", typed: item.text, pick: { ...pick, text: item.text, new: false }, corrects: item });
    } catch (err) {
      setPending(null);
      setError(errText(err));
    }
  };

  const toggleAsk = async (on: boolean) => {
    setAskFirstState(on);
    try {
      setAskFirstState((await setAskFirst(on)).ask_first);
    } catch (err) {
      setAskFirstState(!on);
      setError(errText(err));
    }
  };

  const clear = async () => {
    try {
      const s = await clearRouter();
      setItems(s.items);
    } catch (err) {
      setError(errText(err));
    }
  };

  const openSession = (title: string) => {
    if (title) selectSession(title, { open: true });
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    e.stopPropagation(); // the app's keymap must not see the typing
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void submit();
    } else if (e.key === "Escape") {
      e.preventDefault();
      if (pending?.phase === "countdown") undo();
      else close();
    }
  };

  return (
    <section className="router-card" aria-label={ROUTER_LABEL}>
      <header className="router-head">
        <div className="router-title">
          <span className="router-name">{ROUTER_LABEL}</span>
          <span className="router-blurb">{ROUTER_BLURB}</span>
        </div>
        {items.length > 0 && (
          <button type="button" className={btnClass("ghost", "sm")} title="Clear the history" onClick={() => void clear()}>
            Clear
          </button>
        )}
        <button type="button" className="router-x" title="Close (Esc)" aria-label="Close" onClick={close}>
          ×
        </button>
      </header>
      <div className="router-list" ref={listRef}>
        {items.length === 0 && !pending && (
          <p className="router-empty">
            Type what you want done. It goes to the session working on it — or name one: “@login-fix run the tests”, “tell docs to
            add a FAQ”.
          </p>
        )}
        {items.map((it) => (
          <Bubble key={it.id} item={it} onOpen={openSession} onWrong={pending ? undefined : () => void wrongOne(it)} />
        ))}
        {pending && (
          <PendingBubble
            p={pending}
            onUndo={undo}
            onPick={(target) => {
              if (pending.phase === "ask") void sendTo(pending.pick, pending.typed, target, pending.corrects ? "corrected" : "picked", pending.corrects);
            }}
            onAll={() => {
              if (pending.phase === "ask") void sendAll(pending.pick, pending.typed, pending.pick.how);
            }}
            onCancel={() => {
              if (pending.phase === "ask" && !pending.corrects) setDraft(pending.typed);
              setPending(null);
            }}
            onStartAnyway={() => {
              if (pending.phase === "memory") void send({ ...pending.body, start_anyway: true }, pending.typed);
            }}
          />
        )}
      </div>
      {error && <p className="router-error">{error}</p>}
      <textarea
        ref={inputRef}
        className="router-input"
        rows={2}
        maxLength={TEXT_MAX}
        placeholder={pending ? "Pick where the last one goes first…" : "What should happen?  (Enter sends)"}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={onKey}
        aria-label="Prompt"
      />
      <label className="router-ask">
        <input type="checkbox" checked={askFirst} onChange={(e) => void toggleAsk(e.target.checked)} />
        Always ask before sending
      </label>
    </section>
  );
}

function Bubble({ item, onOpen, onWrong }: { item: RouterItem; onOpen(t: string): void; onWrong?: () => void }) {
  const status = statusWord(item);
  const why = whyLine(item);
  return (
    <div className={"router-msg" + (item.wrong ? " is-wrong" : "") + (item.status === "failed" ? " is-failed" : "")} data-router-item={item.id}>
      <span className="router-text">{item.text}</span>
      <span className="router-to">
        {item.target ? (
          <button type="button" className="linklike router-link" title={"Open " + windowName(item.target)} onClick={() => onOpen(item.target)}>
            → {windowName(item.target)}
          </button>
        ) : (
          <span>→ nowhere</span>
        )}
        {status && <span className="router-status">· {status}</span>}
        {item.wrong && <span className="router-status">· wrong one</span>}
        {onWrong && !item.wrong && !item.new && item.status !== "failed" && (
          <button type="button" className="linklike router-wrong" onClick={onWrong} title="Send it to another session instead">
            Wrong one?
          </button>
        )}
      </span>
      {why && <span className="router-why">{why}</span>}
    </div>
  );
}

function PendingBubble({
  p,
  onUndo,
  onPick,
  onAll,
  onCancel,
  onStartAnyway,
}: {
  p: Pending;
  onUndo(): void;
  onPick(target: string | null): void;
  onAll(): void;
  onCancel(): void;
  onStartAnyway(): void;
}) {
  const corrects = p.phase === "ask" ? p.corrects : undefined;
  return (
    <div className="router-msg is-pending">
      {!corrects && <span className="router-text">{p.typed}</span>}
      {p.phase === "routing" && <span className="router-why">Finding the right session…</span>}
      {p.phase === "sending" && <span className="router-why">Sending to {p.to === "a new session" ? p.to : windowName(p.to)}…</span>}
      {p.phase === "countdown" && (
        <>
          <span className="router-to">
            <span>→ {namesLine(pickTargets(p.pick).map(windowName))}</span>
            <button type="button" className={btnClass("secondary", "sm")} onClick={onUndo} title="Don't send it (Esc)">
              Undo
            </button>
          </span>
          <span className="router-countdown" style={{ animationDuration: UNDO_MS + "ms" }} aria-hidden="true" />
          <span className="router-why">{whyLine(p.pick)}</span>
        </>
      )}
      {p.phase === "ask" && (
        <div className="router-ask-box">
          <span className="router-why">
            {corrects ? "Send “" + clip(corrects.text) + "” to which session instead?" : p.pick.reason || "Which session is it for?"}
          </span>
          <div className="router-choices">
            {!corrects && p.pick.targets.length > 1 && (
              <button type="button" className={btnClass("primary", "sm")} title="Each of them gets it" onClick={onAll}>
                {"All " + p.pick.targets.length + ": " + namesLine(p.pick.targets.map(windowName))}
              </button>
            )}
            {choiceButtons(p.pick, corrects?.target).map((t) => (
              <button key={t} type="button" className={btnClass("secondary", "sm")} onClick={() => onPick(t)}>
                {windowName(t)}
              </button>
            ))}
            {!corrects && (
              <button
                type="button"
                className={btnClass(p.pick.new ? "primary" : "secondary", "sm")}
                title={p.pick.repo?.why || "Start a session with this as its task"}
                onClick={() => onPick(null)}
              >
                {newLabel(p.pick.repo)}
              </button>
            )}
            <button type="button" className={btnClass("ghost", "sm")} onClick={onCancel}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {p.phase === "memory" && (
        <div className="router-ask-box">
          <span className="router-why">{p.message}</span>
          <div className="router-choices">
            <button type="button" className={btnClass("primary", "sm")} onClick={onStartAnyway}>
              Start anyway
            </button>
            <button type="button" className={btnClass("ghost", "sm")} onClick={onCancel}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function clip(s: string, n = 60): string {
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}
