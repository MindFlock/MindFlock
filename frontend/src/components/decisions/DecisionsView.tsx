/** Decisions — the main area as a deck of cards: everything across every
 * session that waits on you, one at a time (docs/web-ui.md "Decisions").
 * App renders this in the grid's place while `useUi.view === "decisions"`.
 *
 *   Approve   swipe right · → · the button
 *   Reject    swipe left  · ←
 *   Steer     swipe up    · ↑ or S — a one-line box; Enter sends the words
 *   Later     swipe down  · ↓ — the card goes to the back of the deck
 *   Undo      Z or Ctrl+Z — while the toast is up
 *   1–9 pick one of a prompt's own options · D details · O open the session
 *
 * A decision waits UNDO_MS before it goes out (the toast's Undo takes it
 * back); the next decision, leaving the view or closing the page sends a
 * waiting one at once. What each card's buttons do is lib/decisions'
 * table; lib/decisionsRun carries it out through the existing helpers. */

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import type { Dialog } from "../../api/types";
import { api } from "../../api/client";
import { useFlights, useInstances, useTestPlans } from "../../state/queries";
import { useOutbox } from "../../state/runs";
import { useUi } from "../../state/store";
import { useReviewQuery } from "../todo/review/data";
import {
  actionOf,
  decisionCards,
  deckKey,
  deckOrder,
  diffWords,
  KIND_WORDS,
  leftWords,
  pickOption,
  swipeCommand,
  titlesToRead,
  type DecisionCard,
  type DecisionOp,
  type DeckCommand,
} from "../../lib/decisions";
import { runDecision } from "../../lib/decisionsRun";
import { fetchDialog } from "../../lib/flockActions";
import { askingOf } from "../../lib/ask";
import { isEditingTarget, overlayOpen } from "../../lib/keymap";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { setView } from "../../lib/viewMode";
import { reducedMotion } from "../../lib/viewMode";
import { parseUnifiedDiff } from "../../lib/diff";
import { openSession } from "../outbox/WaitingRow";
import { DialogHead } from "../Modal";
import { btnClass } from "../ui/Button";
import { StateChip } from "../ui/StateChip";
import { deriveSessionState } from "../../lib/sessionState";
import "./Decisions.css";

/** How long a decision waits for Undo before it goes out. */
export const UNDO_MS = 4000;
/** How long a decided card stays out of the deck while the server catches
 * up; still there after that, it is still waiting and comes back. */
const DONE_HIDE_MS = 20_000;
/** How often the top card's prompt is read again (it may have changed). */
const DIALOG_REREAD_MS = 5000;
/** The card's flight off-screen. */
const EXIT_MS = 220;

type Dir = "right" | "left" | "up" | "down";

interface Pending {
  card: DecisionCard;
  op: DecisionOp;
  text: string;
  dialog?: Dialog | null;
  loadedAt?: number;
  timer: number;
}

/** The deck's data: the caches every needs-you surface reads, plus the
 * prompts of the sessions asking (read like the AnswerStrip reads them). */
function useDeckSources() {
  const { data: instances } = useInstances();
  const { data: outbox } = useOutbox();
  const { data: flights } = useFlights();
  const { data: plans } = useTestPlans();
  const { data: reviews } = useReviewQuery();
  const [dialogs, setDialogs] = useState<Record<string, { d: Dialog | null; at: number; sig: string }>>({});
  const base = useMemo(
    () => ({ instances: instances || [], waiting: outbox?.groups?.waiting, flights, testPlans: plans?.plans }),
    [instances, outbox, flights, plans]
  );
  const toRead = useMemo(() => titlesToRead(base), [base]);
  // Each asking session's identity — a new ask reads its prompt again.
  const sigs = useMemo(() => {
    const byTitle = new Map((instances || []).map((i) => [i.title, i]));
    return toRead.map((t) => {
      const a = askingOf(byTitle.get(t) || {});
      return [t, String(a?.ts || "") + ":" + String(a?.dialog_id || "")] as const;
    });
  }, [toRead, instances]);
  const read = useCallback((title: string, sig: string) => {
    fetchDialog(title).then(
      (d) => setDialogs((m) => ({ ...m, [title]: { d, at: Date.now(), sig } })),
      () => setDialogs((m) => ({ ...m, [title]: { d: null, at: Date.now(), sig } }))
    );
  }, []);
  useEffect(() => {
    for (const [t, sig] of sigs) if (dialogs[t]?.sig !== sig) read(t, sig);
    // Only a changed ask reads again here; the top card re-reads on a timer.
  }, [sigs]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = useMemo(() => {
    const out: Record<string, Dialog | null | undefined> = {};
    for (const [t, sig] of sigs) out[t] = dialogs[t]?.sig === sig ? dialogs[t].d : undefined;
    return out;
  }, [sigs, dialogs]);
  const cards = useMemo(() => decisionCards({ ...base, dialogs: shown, reviews }), [base, shown, reviews]);
  return { cards, instances: instances || [], dialogs, read, sigs };
}

export function DecisionsView() {
  const { cards, instances, dialogs, read, sigs } = useDeckSources();
  const narrow = useUi((s) => s.narrow);
  const [later, setLater] = useState<string[]>([]);
  const [done, setDone] = useState<Map<string, number>>(new Map());
  const [exit, setExit] = useState<{ key: string; dir: Dir } | null>(null);
  const [steering, setSteering] = useState(false);
  const [steerText, setSteerText] = useState("");
  const [details, setDetails] = useState(false);
  const [shake, setShake] = useState(0);
  const pending = useRef<Pending | null>(null);
  const undoStack = useRef<Array<{ kind: "later" | "decided"; key: string }>>([]);

  const doneSet = useMemo(() => new Set(done.keys()), [done]);
  const deck = useMemo(() => deckOrder(cards, later, doneSet), [cards, later, doneSet]);
  const top = deck[0] || null;
  const topKey = top?.key || "";

  // A new top card starts closed.
  useEffect(() => {
    setSteering(false);
    setSteerText("");
    setDetails(false);
  }, [topKey]);

  // Decided cards come back if the server still lists them after a while.
  useEffect(() => {
    if (!done.size) return;
    const t = window.setInterval(() => {
      const now = Date.now();
      setDone((m) => {
        let changed = false;
        const next = new Map(m);
        for (const [k, at] of m) if (at && now - at > DONE_HIDE_MS) (next.delete(k), (changed = true));
        return changed ? next : m;
      });
    }, 2000);
    return () => clearInterval(t);
  }, [done.size]);

  // The top card's prompt is read again now and then: it may have changed.
  const topTitle = top && (top.kind === "permission" || top.kind === "choice") ? top.title : "";
  useEffect(() => {
    if (!topTitle) return;
    const sig = sigs.find(([t]) => t === topTitle)?.[1];
    if (sig === undefined) return;
    const t = window.setInterval(() => !document.hidden && read(topTitle, sig), DIALOG_REREAD_MS);
    return () => clearInterval(t);
  }, [topTitle, sigs, read]);

  // --- Sending ---------------------------------------------------------------

  const commit = useCallback((p: Pending) => {
    clearTimeout(p.timer);
    if (pending.current === p) pending.current = null;
    void runDecision(p.card, p.op, { text: p.text, dialog: p.dialog, loadedAt: p.loadedAt }).then((ok) => {
      setDone((m) => {
        const next = new Map(m);
        // Gone through: hide it until the server catches up. Failed: back
        // in the deck now (the error said why).
        if (ok) next.set(p.card.key, Date.now());
        else next.delete(p.card.key);
        return next;
      });
    });
  }, []);

  const flush = useCallback(() => {
    if (pending.current) commit(pending.current);
  }, [commit]);

  // Leaving the view, or the page, sends what is waiting.
  useEffect(() => {
    const bye = () => flush();
    window.addEventListener("pagehide", bye);
    return () => {
      window.removeEventListener("pagehide", bye);
      flush();
    };
  }, [flush]);

  const undo = useCallback(() => {
    const last = undoStack.current.pop();
    if (!last) return false;
    if (last.kind === "later") {
      setLater((l) => l.filter((k) => k !== last.key));
      toast("Back on top");
      return true;
    }
    const p = pending.current;
    if (!p || p.card.key !== last.key) {
      toast("Already sent — it can't be taken back");
      return false;
    }
    clearTimeout(p.timer);
    pending.current = null;
    setDone((m) => {
      const next = new Map(m);
      next.delete(last.key);
      return next;
    });
    setLater((l) => l.filter((k) => k !== last.key));
    toast("Undone — nothing was sent");
    return true;
  }, []);

  const flyOff = (card: DecisionCard, dir: Dir, then: () => void) => {
    if (reducedMotion()) return then();
    setExit({ key: card.key, dir });
    window.setTimeout(() => {
      setExit(null);
      then();
    }, EXIT_MS);
  };

  const decide = useCallback(
    (card: DecisionCard, cmd: "approve" | "reject" | "steer", text = "", dir?: Dir, opOverride?: DecisionOp, label?: string) => {
      const a = actionOf(card, cmd);
      const op = opOverride || a.op;
      if (!op) {
        setShake((n) => n + 1);
        toast(a.why || "Not something this card can do");
        return;
      }
      if (op.op === "make_pr") {
        void runDecision(card, op);
        return;
      }
      if ((cmd === "steer" || op.op === "send") && !text.trim()) {
        setSteering(true);
        return;
      }
      flush();
      const d = dialogs[card.title];
      const p: Pending = {
        card,
        op,
        text,
        dialog: d?.d,
        loadedAt: d?.at,
        timer: 0,
      };
      const word = label || a.label;
      flyOff(card, dir || (cmd === "approve" ? "right" : cmd === "reject" ? "left" : "up"), () => {
        setDone((m) => new Map(m).set(card.key, 0));
        p.timer = window.setTimeout(() => commit(p), UNDO_MS);
        pending.current = p;
        undoStack.current.push({ kind: "decided", key: card.key });
        toast(word + " — " + (card.title ? windowName(card.title) : "the team run"), {
          duration: UNDO_MS,
          action: { label: "Undo", ariaLabel: "Undo " + word, onClick: () => void undo() },
        });
      });
    },
    [commit, dialogs, flush, undo]
  );

  const putLater = useCallback((card: DecisionCard) => {
    flyOff(card, "down", () => {
      setLater((l) => [...l.filter((k) => k !== card.key), card.key]);
      undoStack.current.push({ kind: "later", key: card.key });
      toast("Moved to the back", { duration: UNDO_MS, action: { label: "Undo", onClick: () => void undo() } });
    });
  }, [undo]); // eslint-disable-line react-hooks/exhaustive-deps

  const openCard = (card: DecisionCard) => {
    if (!card.title) return toast("This one is about a whole team run — open it from the bell");
    openSession(card.title, card.kind === "plan" ? "map" : undefined);
    setView("grid");
  };

  const run = useCallback(
    (c: DeckCommand) => {
      if (c.cmd === "undo") return void undo();
      if (!top || exit) return;
      switch (c.cmd) {
        case "approve":
        case "reject":
          return decide(top, c.cmd);
        case "steer":
          if (!top.steer.op) {
            setShake((n) => n + 1);
            return void toast(top.steer.why || "Nothing to steer here");
          }
          return setSteering(true);
        case "later":
          return putLater(top);
        case "details":
          return setDetails((v) => !v);
        case "open":
          return openCard(top);
        case "pick": {
          const o = pickOption(top, c.key);
          if (!o) return;
          return decide(top, "approve", "", "right", { op: "answer", key: o.key }, o.label.replace(/\s*\(esc\)\s*$/i, ""));
        }
      }
    },
    [top, exit, decide, putLater, undo] // eslint-disable-line react-hooks/exhaustive-deps
  );

  // The keyboard: the deck's own keys while it shows and nothing is on top.
  // Window capture runs before the app keymap (document capture), so Z /
  // Ctrl+Z undo a decision here — and with nothing to undo, Ctrl+Z is the
  // keymap's again (reopen the last-closed session).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || overlayOpen()) return;
      const c = deckKey(e, isEditingTarget(document.activeElement));
      if (!c) return;
      if (c.cmd === "undo" && !undoStack.current.length) return;
      e.preventDefault();
      e.stopPropagation();
      run(c);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [run]);

  const left = deck.length;
  return (
    <main id="decisions-view" className={"dc-view" + (narrow ? " dc-narrow" : "")} aria-label="Decisions">
      <DialogHead
        className="dc-head"
        title="Decisions"
        meta={
          <span className="dc-count" aria-live="polite">
            {leftWords(left)}
          </span>
        }
        actions={
          top && (
          <span className="dc-keys" aria-hidden="true">
            <kbd>←</kbd> reject <kbd>→</kbd> approve <kbd>↑</kbd> steer <kbd>↓</kbd> later <kbd>Z</kbd> undo
          </span>
          )
        }
      />
      {top ? (
        <div className="dc-stage">
          {/* The pile: the next cards' edges peek out under the top one, in
              their own state's colour — one fewer as the deck runs down. The
              card's drag (--dc-pull) and its exit lift them into place. */}
          <div className={"dc-stack" + (exit ? " dc-advancing" : "")}>
            {deck.slice(1, 3).map((c, i) => (
              <div key={i} className={"dc-ghost dc-ghost-" + (i + 1)} data-tone={c.chip.tone} aria-hidden="true" />
            ))}
          <DecisionCardView
            key={top.key}
            card={top}
            instances={instances}
            exit={exit && exit.key === top.key ? exit.dir : null}
            shake={shake}
            details={details}
            onDetails={() => setDetails((v) => !v)}
            steering={steering}
            steerText={steerText}
            onSteerText={setSteerText}
            onSteerClose={() => setSteering(false)}
            onSteerSend={() => {
              const t = steerText.trim();
              if (!t) return;
              decide(top, "steer", t, "up");
            }}
            onCommand={run}
            onOpen={() => openCard(top)}
          />
          </div>
          {deck.length > 1 && (
            <div className="dc-next" title="The next card">
              Next: {deck[1].title ? windowName(deck[1].title) + " — " : ""}
              {deck[1].want}
            </div>
          )}
        </div>
      ) : (
        <EmptyDeck instances={instances} />
      )}
    </main>
  );
}

// --- The card ---------------------------------------------------------------------

interface CardProps {
  card: DecisionCard;
  instances: readonly import("../../api/types").Instance[];
  exit: Dir | null;
  shake: number;
  details: boolean;
  onDetails(): void;
  steering: boolean;
  steerText: string;
  onSteerText(t: string): void;
  onSteerClose(): void;
  onSteerSend(): void;
  onCommand(c: DeckCommand): void;
  onOpen(): void;
}

type Hint = "approve" | "reject" | "steer" | "later";
const HINT_WORD: Record<Hint, string> = { approve: "Approve", reject: "Reject", steer: "Steer", later: "Later" };
const EXIT_HINT: Record<Dir, Hint> = { right: "approve", left: "reject", up: "steer", down: "later" };
/** How far a swipe must go to count: about a fifth of the window. */
const swipeThreshold = () => Math.min(110, Math.max(70, (window.innerWidth || 800) * 0.18));
/** 0 at rest, 1 at the threshold: how far a drag is along its way. */
const pullOf = (d: { x: number; y: number }) => Math.min(1, Math.max(Math.abs(d.x), Math.abs(d.y)) / swipeThreshold());

/** Elements a press on the card leaves alone (no drag): its controls. */
const INTERACTIVE = "button, a, input, textarea, select, summary, pre, .dc-diff";

function DecisionCardView(p: CardProps) {
  const { card } = p;
  const [drag, setDrag] = useState<{ x: number; y: number } | null>(null);
  const start = useRef<{ x: number; y: number; id: number } | null>(null);
  const steerRef = useRef<HTMLInputElement>(null);
  const shakeAt = useRef(p.shake);
  const [shaking, setShaking] = useState(false);
  useEffect(() => {
    if (p.shake === shakeAt.current) return;
    shakeAt.current = p.shake;
    setShaking(true);
    const t = window.setTimeout(() => setShaking(false), 320);
    return () => clearTimeout(t);
  }, [p.shake]);
  useEffect(() => {
    if (p.steering) steerRef.current?.focus();
  }, [p.steering]);

  const onDown = (e: ReactPointerEvent<HTMLElement>) => {
    if (e.button !== 0 || (e.target as Element).closest(INTERACTIVE)) return;
    start.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  };
  const onMove = (e: ReactPointerEvent<HTMLElement>) => {
    const s = start.current;
    if (!s || s.id !== e.pointerId) return;
    const d = { x: e.clientX - s.x, y: e.clientY - s.y };
    setDrag(d);
    // The pile under it rises as the card goes (no re-render of the view).
    (e.currentTarget.parentElement as HTMLElement | null)?.style.setProperty("--dc-pull", String(pullOf(d)));
  };
  const onUp = (e: ReactPointerEvent<HTMLElement>) => {
    const s = start.current;
    start.current = null;
    if (!s || s.id !== e.pointerId) return;
    const dx = e.clientX - s.x;
    const dy = e.clientY - s.y;
    setDrag(null);
    (e.currentTarget.parentElement as HTMLElement | null)?.style.removeProperty("--dc-pull");
    const c = swipeCommand(dx, dy, swipeThreshold());
    if (c) p.onCommand(c);
  };

  // Where the card is heading, and how far along (0–1 of the way to the
  // threshold): the tint and the big faint word follow it. Leaving, it is
  // the full word of the way it went.
  const hint: Hint | null = p.exit ? EXIT_HINT[p.exit] : drag ? ((swipeCommand(drag.x, drag.y, 24)?.cmd as Hint) ?? null) : null;
  const progress = p.exit ? 1 : drag ? pullOf(drag) : 0;
  const style = {
    ...(drag
      ? { transform: `translate(${drag.x}px, ${drag.y}px) rotate(${Math.max(-12, Math.min(12, drag.x / 18))}deg)`, transition: "none" }
      : {}),
    ["--dc-p" as string]: String(progress),
  } as CSSProperties;
  const hintAction = hint === "approve" ? card.approve : hint === "reject" ? card.reject : hint === "steer" ? card.steer : null;
  const inst = p.instances.find((i) => i.title === card.title);
  const disabled = (["approve", "reject", "steer"] as const)
    .map((k) => card[k])
    .filter((a) => !a.op && a.why && !card.loading);
  const diff = diffWords(card.prep.diff);
  const options = card.prep.options || [];
  return (
    <article
      className={
        "dc-card" +
        (p.exit ? " dc-exit-" + p.exit : "") +
        (shaking ? " dc-shake" : "") +
        (hint ? " dc-hint-" + hint : "") +
        (drag ? " dc-dragging" : "")
      }
      style={style}
      data-kind={card.kind}
      data-key={card.key}
      aria-label={(card.title ? windowName(card.title) + ": " : "") + card.want}
      onPointerDown={onDown}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerCancel={(e) => {
        start.current = null;
        setDrag(null);
        e.currentTarget.parentElement?.style.removeProperty("--dc-pull");
      }}
    >
      {hint && (
        <div className="dc-stamp" aria-hidden="true">
          <span className="dc-stamp-word">{HINT_WORD[hint]}</span>
          <span className="dc-stamp-sub">
            {hint === "later" ? "To the back of the deck" : hintAction?.op ? hintAction.label : "Not here — let go to keep it"}
          </span>
        </div>
      )}

      <header className="dc-who">
        {inst && card.kind !== "ready_to_check" && card.kind !== "ready_for_pr" && card.kind !== "team" && card.kind !== "ship" ? (
          <StateChip state={deriveSessionState(inst)} inst={inst} />
        ) : (
          <StateChip label={card.chip.label} tone={card.chip.tone} />
        )}
        <button type="button" className="dc-session" title={card.title ? "Open " + windowName(card.title) : ""} onClick={p.onOpen} disabled={!card.title}>
          {card.title ? windowName(card.title) : "Team run"}
        </button>
        {card.device && <span className="dc-device" title="The device it runs on">on {card.device}</span>}
        {inst?.provider && <span className="dc-provider">{inst.provider}</span>}
      </header>

      <h2 className="dc-want">{card.want}</h2>
      {card.reason && (
        <p className="dc-reason" title="The agent's own words">
          “{card.reason}”
        </p>
      )}

      <div className="dc-prep">
        {card.loading && <p className="dc-muted">Reading the prompt…</p>}
        {card.prep.command && (
          <pre className="dc-command" title="The command it wants to run">
            <code>{card.prep.command}</code>
          </pre>
        )}
        {card.prep.message && (
          <p className="dc-message">
            <span className="dc-label">Message</span> {card.prep.message}
          </p>
        )}
        {card.kind === "question" && card.prep.question && <p className="dc-question">{card.prep.question}</p>}
        {card.prep.plan && card.prep.plan.length > 0 && (
          <ol className="dc-plan">
            {card.prep.plan.slice(0, 6).map((x, i) => (
              <li key={i}>
                {x.title}
                {x.paths.length > 0 && <span className="dc-muted"> — {x.paths.slice(0, 3).join(", ")}</span>}
              </li>
            ))}
          </ol>
        )}
        {card.prep.claims && card.prep.claims.length > 0 && (
          <ul className="dc-claims">
            {card.prep.claims.slice(0, 3).map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
        )}
        {options.length > 0 && (card.kind === "choice" || !card.approve.op || p.details) && (
          <div className="dc-options" role="group" aria-label="Its options">
            {options.slice(0, 9).map((o) => (
              <button
                key={o.key}
                type="button"
                className={btnClass(o.kind === "yes" ? "primary" : "secondary", "sm")}
                title={"Press " + o.key + ": " + o.label + (o.desc ? "\n" + o.desc : "")}
                onClick={() => p.onCommand({ cmd: "pick", key: o.key })}
              >
                <kbd>{o.key}</kbd> {o.label.replace(/\s*\(esc\)\s*$/i, "")}
              </button>
            ))}
          </div>
        )}
        {diff && (
          <p className="dc-diffline">
            <span className="dc-label">Changes</span> {diff}
          </p>
        )}
      </div>

      <details className="dc-details" open={p.details} onToggle={(e) => (e.currentTarget.open !== p.details ? p.onDetails() : undefined)}>
        <summary>Details</summary>
        {p.details && <CardDetails card={card} />}
      </details>

      {p.steering ? (
        <form
          className="dc-steer"
          onSubmit={(e) => {
            e.preventDefault();
            p.onSteerSend();
          }}
        >
          <input
            ref={steerRef}
            type="text"
            value={p.steerText}
            placeholder={card.steer.placeholder || "Tell it what to do…"}
            aria-label={card.steer.label}
            onChange={(e) => p.onSteerText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                p.onSteerClose();
              }
            }}
          />
          <button type="submit" className={btnClass("primary")} disabled={!p.steerText.trim()}>
            Send
          </button>
          <button type="button" className={btnClass("ghost")} onClick={p.onSteerClose}>
            Cancel
          </button>
        </form>
      ) : (
        <div className="dc-actions">
          <button
            type="button"
            className={btnClass("secondary") + " dc-reject"}
            disabled={!card.reject.op}
            title={(card.reject.why || "") + " (←)"}
            onClick={() => p.onCommand({ cmd: "reject" })}
          >
            ← {card.reject.label}
          </button>
          <button
            type="button"
            className={btnClass("secondary") + " dc-steer-btn"}
            disabled={!card.steer.op}
            title={(card.steer.why || "") + " (↑ or S)"}
            onClick={() => p.onCommand({ cmd: "steer" })}
          >
            ↑ {card.steer.label}
          </button>
          <button type="button" className={btnClass("ghost") + " dc-later"} title="Put it at the back of the deck (↓)" onClick={() => p.onCommand({ cmd: "later" })}>
            ↓ Later
          </button>
          <span className="dc-sp" />
          <button
            type="button"
            className={btnClass("primary") + " dc-approve"}
            disabled={!card.approve.op}
            title={(card.approve.why || "") + " (→)"}
            onClick={() => p.onCommand({ cmd: "approve" })}
          >
            {card.approve.label} →
          </button>
        </div>
      )}
      {disabled.length > 0 && !p.steering && (
        <ul className="dc-why">
          {disabled.map((a, i) => (
            <li key={i}>
              <b>{a.label}:</b> {a.why}
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

/** One tap below: the whole question, the steps to try, the diff. */
function CardDetails({ card }: { card: DecisionCard }) {
  const [diff, setDiff] = useState<{ text: string; error: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const loadDiff = () => {
    setLoading(true);
    api<{ content?: string; error?: string | null }>("/api/instances/" + encodeURIComponent(card.title) + "/diff")
      .then(
        (r) => setDiff({ text: String(r?.content || ""), error: String(r?.error || "") }),
        (e) => setDiff({ text: "", error: String((e as Error)?.message || e) })
      )
      .finally(() => setLoading(false));
  };
  const lines = diff?.text ? parseUnifiedDiff(diff.text).slice(0, 400) : [];
  return (
    <div className="dc-detail-body">
      {card.prep.question && card.kind !== "question" && <p className="dc-question">{card.prep.question}</p>}
      {card.prep.steps && card.prep.steps.length > 0 && (
        <>
          <div className="dc-label">What to try</div>
          <ol className="dc-steps">
            {card.prep.steps.map((s, i) => (
              <li key={i}>
                {s.text}
                {s.expect && <span className="dc-muted"> — expect: {s.expect}</span>}
              </li>
            ))}
          </ol>
        </>
      )}
      {card.prep.claims && card.prep.claims.length > 3 && (
        <ul className="dc-claims">
          {card.prep.claims.slice(3).map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      )}
      <dl className="dc-facts">
        <dt>Kind</dt>
        <dd>{KIND_WORDS[card.kind]}</dd>
        {card.title && (
          <>
            <dt>Session</dt>
            <dd>
              <code>{card.title}</code>
            </dd>
          </>
        )}
        <dt>Approve</dt>
        <dd>{card.approve.why || card.approve.label}</dd>
        <dt>Reject</dt>
        <dd>{card.reject.why || card.reject.label}</dd>
        <dt>Steer</dt>
        <dd>{card.steer.why || card.steer.label}</dd>
      </dl>
      {card.hasDiff &&
        (diff ? (
          diff.error ? (
            <p className="dc-muted">Couldn't read the diff: {diff.error}</p>
          ) : lines.length ? (
            <pre className="dc-diff" aria-label="The diff">
              {lines.map((l, i) => (
                <div key={i} className={"dc-dl dc-dl-" + l.kind}>
                  {l.text || " "}
                </div>
              ))}
            </pre>
          ) : (
            <p className="dc-muted">No changes yet.</p>
          )
        ) : (
          <button type="button" className={btnClass("secondary", "sm") + " dc-diff-btn"} onClick={loadDiff} disabled={loading}>
            {loading ? "Reading the diff…" : "Show the diff"}
          </button>
        ))}
    </div>
  );
}

// --- Empty -----------------------------------------------------------------------

/** Nothing waits: say so, and what the agents are doing meanwhile. */
function EmptyDeck({ instances }: { instances: readonly import("../../api/types").Instance[] }) {
  const working = instances.filter((i) => i.activity === "working" && !i.hidden_by && !i.workspace_missing);
  return (
    <div className="dc-empty">
      <div className="dc-empty-mark" aria-hidden="true">
        ✓
      </div>
      <h2>Nothing needs you</h2>
      <p className="dc-muted">
        {working.length
          ? working.length === 1
            ? "One agent is working. A card shows up here the moment it needs your call."
            : working.length + " agents are working. A card shows up here the moment one needs your call."
          : "No agent is working right now."}
      </p>
      {working.length > 0 && (
        <ul className="dc-working">
          {working.slice(0, 8).map((i) => (
            <li key={i.title}>
              <StateChip state={deriveSessionState(i)} inst={i} />
              <span className="dc-session-name">{windowName(i.title)}</span>
              <span className="dc-muted">{i.task_headline || i.purpose || i.last_prompt || ""}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
