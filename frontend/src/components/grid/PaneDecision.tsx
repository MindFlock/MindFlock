/** The tile's decision card (SPEC §5.4, §6.7, §7.4; T-038): what fills the
 * status line's `decision` slot (grid/PaneStatus) while a session needs you.
 *
 *   ┌ glyph  Wants to run: uv add redis                              ⋯ ┐
 *   └ It wants to run: uv add redis               [No thanks…] [Sure, just this once] ┘
 *   ⋯ Ship it ▾ ▬▬▬▬▬ Step 2 of 5 · Run the tests        ← the route strip (T-041)
 *
 * - The card is the stack's card: the same `decisionCards` list, the same
 *   face (lib/cardFace, in the word set the person chose), the same answer
 *   path (lib/decisionsRun). No tile draws its own buttons.
 * - Compact on a tile among others; the FULL card on a tile alone on screen,
 *   above the full progress line, with a failed stop's four actions (Please
 *   fix it · Stop here… and the quiet Run it again · Skip this stop)
 *   [OD-51]. The compact card puts those two in its ⋯.
 * - Only the focused tile fills its Yes ("one filled Yes per screen"); the
 *   others draw it as an outline. The "Yes → what it does" line shows only on
 *   the focused tile (PaneDecision.css); the Yes tooltip carries it
 *   everywhere.
 * - A No that sends work back opens the card's own note form: nothing goes
 *   to an agent without the words (the server refuses one without, 400).
 * - Deciding here writes the answer down (lib/answerLog), which is what the
 *   stack reads for what is done, and the card leaves the tile at once; an
 *   answer given in the stack (or another tile) takes the card off this tile
 *   the same way, before the server's own update arrives. A refusal brings
 *   the card back with one line saying why.
 *
 * Returning null from `usePaneDecision` keeps the tile's sentence. */

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import type { Dialog, Instance } from "../../api/types";
import { answerLog, logAnswer, markUndone, subscribeAnswers, type Answered } from "../../lib/answerLog";
import { askingOf, openAsk } from "../../lib/ask";
import { pushedDialog } from "../../lib/askPush";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { openScheduledRun } from "../work/ScheduledTab";
import { cardFace, type FaceButton, type FaceRow, type FaceRun } from "../../lib/cardFace";
import { serverKeysFor, useServerCards } from "../../lib/outwardKeys";
import { useCardWordSet } from "../../lib/cardWords";
import { nextShowing, NOTHING_SHOWN, pressVerdict, signChange, type Showing } from "../../lib/deckHold";
import { useFromPaint } from "../../lib/fromPaint";
import { named, NOT_SENT, notSentToast, tellItOpts, UNDO_MS } from "../../lib/deckSend";
import { actionOf, cardSubject, decisionCards, type DecisionCard as Card, type DecisionOp } from "../../lib/decisions";
import { revivingLine, runDecision } from "../../lib/decisionsRun";
import { fetchDialog } from "../../lib/flockActions";
import { errMsg } from "../../lib/format";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { useFlights, useInstances, useTestPlans } from "../../state/queries";
import { useOutbox } from "../../state/runs";
import { useUi } from "../../state/store";
import { DecisionCard } from "../decisions/DecisionCard";
import { openSession } from "../outbox/WaitingRow";
import { useReviewQuery } from "../todo/review/data";
import { useOneList } from "../../lib/oneList";
import { keepsCard, overlapsOf, withOverlap } from "../decisions/kinds/extra";
import { servedCard } from "../decisions/kinds/served";
import "./PaneDecision.css";

/** How long an answer given anywhere keeps its card off the tile while the
 * server's update is on its way (a card whose question comes back later has
 * a new key, or is past this). */
export const ANSWERED_HIDE_MS = 15_000;

/** The keys answered in the last ANSWERED_HIDE_MS and not taken back. Pure. */
export function recentlyAnswered(log: readonly Answered[], now: number): Set<string> {
  const out = new Set<string>();
  for (const a of log) if (!a.undone && now - a.at < ANSWERED_HIDE_MS) out.add(a.key);
  return out;
}

/** The one card a tile shows: its session's first card in the stack's order
 * (one card per session at a time), unless that one was just answered or is
 * on its way (`sending`), or its prompt is still being read (`loading`: the
 * tile's own sentence, "Wants to run: uv add redis", says more than a card
 * with greyed buttons would, for the moment until it is read). Pure. */
export function tileCard(cards: readonly Card[], title: string, answered: ReadonlySet<string>, sending = ""): Card | null {
  if (!title) return null;
  const own = cards.find((c) => c.title === title);
  if (!own || own.loading || own.key === sending || answered.has(own.key)) return null;
  return own;
}

/** What a tile does with its card's buttons — the stack's own path. */
interface TileCtx {
  dialog: Dialog | null | undefined;
  loadedAt: number;
  /** Take the card off the tile while it is on its way ("" puts it back). */
  hide(key: string): void;
  /** Why its last answer did not go through. */
  returned(key: string, why: string): void;
}

/** Send `cmd` (or `opOverride`) for `card`. A Please fix it on a failed
 * stop (`keep`) does not settle the card: it stays until the stop runs. */
function decide(card: Card, cmd: "approve" | "reject" | "steer", text: string, x: TileCtx, opOverride?: DecisionOp, word?: string, keep = false): void {
  const a = actionOf(card, cmd);
  const op = opOverride || a.op;
  if (!op) return void toast(a.why || "Not something this card can do");
  if (op.op === "make_pr") return void runDecision(card, op);
  // Words are needed and none came with the press: the stack's note form
  // takes them (never an agent-bound answer without its why).
  if ((cmd === "steer" || op.op === "send" || (op.op === "revive_send" && !op.text)) && !text.trim()) return openInStack(card);
  const revive = !opOverride && !!a.revive;
  const label = word || a.label;
  const name = cardSubject(card, windowName);
  const how = card.where?.revive || "Restart";
  const line =
    op.op === "revive_send" || revive
      ? revivingLine(name, how === "Reopen" ? "reopened" : how === "Resume" ? "resumed" : "restarted", op.op === "revive_send")
      : op.op === "fresh"
        ? "Starting a new session in " + (card.where?.repo || "General") + " with this"
        : label + " — " + name;
  if (!keep) x.hide(card.key);
  x.returned(card.key, "");
  // Words to an agent can't be taken back: "Tell it something…" (lib/deckSend).
  const tellIt = tellItOpts(card, op, text);
  toast(line, tellIt);
  let why = "";
  let outcome: { line?: string; undo?: () => Promise<void> } | null = null;
  const failed = () => {
    x.hide("");
    x.returned(card.key, why || NOT_SENT);
    if (why) toast(notSentToast(name, why), { error: true });
  };
  void runDecision(card, op, {
    text,
    dialog: x.dialog,
    loadedAt: x.loadedAt,
    revive,
    onFail: (w) => (why = w),
    onDone: (d) => (outcome = d),
  }).then(
    (ok) => {
      if (!ok) return failed();
      if (!keep) logAnswer({ title: card.title || "", want: card.want || "", answer: label, key: card.key, from: "tile" });
      const o = outcome as { line?: string; undo?: () => Promise<void> } | null;
      if (o?.undo) {
        const undo = o.undo;
        toast(o.line || line, {
          duration: UNDO_MS,
          action: {
            label: "Undo",
            ariaLabel: "Undo " + label,
            onClick: () =>
              void undo().then(
                () => {
                  markUndone(card.key);
                  toast("Undone. It is back on your list.");
                },
                (e) => toast("Couldn't undo it: " + errMsg(e), { error: true })
              ),
          },
        });
      } else if (o?.line) toast(o.line, { ...tellIt, ...named(card.title) });
    },
    (e) => {
      why = errMsg(e);
      failed();
    }
  );
}

/** The stack, at this card (its note form, its other answers). */
function openInStack(card: Card): void {
  useUi.getState().openDecisions({ target: card.key });
}

/** Open the session the card is about (a plan's Go is on its map). */
function openCard(card: Card): void {
  if (card.todo) return useUi.getState().openDecisions({ tab: "todo" });
  if (!card.title) return openInStack(card);
  openSession(card.title, card.kind === "plan" ? "map" : undefined);
}

/** Carry out what a button of the face does (the stack's `exec`). */
export function runOnTile(card: Card, r: FaceRun, text: string, word: string, x: TileCtx): void {
  switch (r.do) {
    case "approve":
      if (!card.approve.op && card.approve.opens) return openCard(card);
      if (card.approve.op?.op === "verify" && card.approve.op.act === "open") return openBehaviors({ planId: card.approve.op.plan });
      return decide(card, "approve", text, x, undefined, word);
    case "reject":
      return decide(card, "reject", text, x, undefined, word);
    case "say":
      return decide(card, "steer", text || r.text, x, undefined, word, card.kind === "halted");
    case "pick":
      return decide(card, "approve", "", x, { op: "answer", key: r.key }, word);
    case "open":
      return openCard(card);
    case "diff":
      return card.title && card.hasDiff ? openSession(card.title, "diff") : void toast("There is no diff to open for this one");
    case "popup":
      return card.title ? openAsk(card.title) : undefined;
    case "verify_open":
      return card.verifyOpen?.op?.op === "verify" ? openBehaviors({ planId: card.verifyOpen.op.plan }) : undefined;
    case "scheduled":
      return openScheduledRun(r.key);
    case "end_route":
      return decide(card, "reject", text, x, { op: "flight", verb: "cancel" }, word);
    case "route":
      return decide(card, "approve", text, x, { op: "flight", verb: r.verb }, word);
    case "op":
      return decide(card, "approve", text, x, r.op, word, keepsCard(r.op));
    case "canvas":
      return card.title ? useUi.getState().showSky(card.title) : undefined;
  }
}

/** A press from the card: `words` are what its own note form collected.
 * `shown`: what the tile showed and since when (lib/deckHold `nextShowing`;
 * null: no guard, a test's press); `el`: the card, for the guard's sign. */
export function pressOnTile(card: Card, b: FaceButton | FaceRow, words: string | undefined, x: TileCtx, shown: Showing | null = null, el?: Element | null): void {
  const btn = b as FaceButton;
  if (btn.off) return void toast(btn.off);
  const opens = b.run.do === "open" || b.run.do === "diff" || b.run.do === "popup" || b.run.do === "verify_open" || b.run.do === "canvas" || b.run.do === "scheduled";
  // The card appeared or became another question a moment ago: this press
  // was aimed at what was there before. Nothing is taken; the card says so.
  if (!opens && !words && shown && pressVerdict(shown) !== "take") return void signChange(el, shown);
  const word = b.label.replace(/…$/, "");
  if (btn.note) {
    // The card's own note form collected the words; without any, nothing
    // goes (the form keeps its send greyed until there are some).
    const t = (words || "").trim();
    if (!t) return;
    const text = (btn.note.prefix || "") + t;
    if (btn.note.then === "end_route") return runOnTile(card, { do: "end_route" }, text, word, x);
    return runOnTile(card, b.run, text, word, x);
  }
  runOnTile(card, b.run, words || "", word, x);
}

/** The prompt a session shows, read when its ask changes (the push's copy
 * first, so the card has its buttons on its first paint). */
function useTileDialog(inst: Instance, on: boolean): { d: Dialog | null | undefined; at: number } {
  const a = on ? askingOf(inst) : null;
  const sig = a ? String(a.ts || "") + ":" + String(a.dialog_id || "") + ":" + String(a.seq ?? "") : "";
  const [read, setRead] = useState<{ sig: string; d: Dialog | null; at: number } | null>(null);
  const title = inst.title;
  useEffect(() => {
    if (!sig) return;
    let live = true;
    fetchDialog(title).then(
      (d) => live && setRead({ sig, d, at: Date.now() }),
      () => live && setRead({ sig, d: null, at: Date.now() })
    );
    return () => {
      live = false;
    };
  }, [sig, title]);
  const pushedAt = useRef({ sig: "", at: 0 });
  if (!sig) return { d: undefined, at: 0 };
  if (read?.sig === sig) return { d: read.d, at: read.at };
  const pushed = pushedDialog(a);
  if (!pushed) return { d: undefined, at: 0 };
  if (pushedAt.current.sig !== sig) pushedAt.current = { sig, at: Date.now() };
  return { d: pushed, at: pushedAt.current.at };
}

export interface PaneDecisionOpts {
  /** The tile's status says it needs you (lib/tileState `needsYou`). */
  needsYou: boolean;
  /** The tile is alone on screen: the full card, above the full line. */
  alone: boolean;
}

/** The `decision` slot of grid/PaneStatus for one tile: a render function
 * while its session has a card, else null (the sentence stays). */
export function usePaneDecision(inst: Instance, o: PaneDecisionOpts): ((at: { focused: boolean }) => ReactNode) | null {
  const on = o.needsYou;
  const { data: instances } = useInstances();
  const { data: outbox } = useOutbox();
  const { data: flights } = useFlights(on);
  const { data: plans } = useTestPlans(on);
  const { data: reviews } = useReviewQuery();
  const dialog = useTileDialog(inst, on);
  const log = useSyncExternalStore(subscribeAnswers, answerLog, answerLog);
  const [sending, setSending] = useState("");
  const [returned, setReturned] = useState<{ key: string; why: string }>({ key: "", why: "" });
  const title = inst.title;
  // Two sessions, one file (T-178): the server's overlap cards name them.
  const oneList = useOneList();
  const overlap = useMemo(() => overlapsOf(oneList).get(title), [oneList, title]);
  const card = useMemo(() => {
    if (!on) return null;
    const all = instances || [];
    const list = all.some((i) => i.title === title) ? all : [...all, inst];
    const cards = decisionCards({
      instances: list,
      waiting: outbox?.groups?.waiting,
      flights,
      testPlans: plans?.plans,
      dialogs: { [title]: dialog.d },
      reviews,
    });
    // Code MindFlock held back here (backend core/setup_trust): the server's
    // one card, the same words as Needs you, the corner card and the phone
    // (a route stop parked on it is that card, never the stop's own).
    const held = (oneList?.cards || []).find((c) => c.kind === "setup" && c.session?.title === title);
    if (held) return tileCard([servedCard(held)], title, recentlyAnswered(log, Date.now()), sending);
    return tileCard(cards, title, recentlyAnswered(log, Date.now()), sending);
  }, [on, instances, inst, title, outbox, flights, plans, dialog.d, reviews, log, sending, oneList]);
  // When the card on the tile appeared or became another question (a
  // prompt that was only read is the same one): a press right after is
  // not taken. One the person answered here is no change under the hand.
  const shown = useRef<Showing>(NOTHING_SHOWN);
  shown.current = nextShowing(shown.current, card ? { key: card.key, title: card.title || "", kind: card.kind, want: card.want, loading: !!card.loading, unread: !!card.unread } : null, {
    acted: (k) => k === sending || recentlyAnswered(log, Date.now()).has(k),
  });
  useFromPaint(shown);
  const x = useMemo<TileCtx>(
    () => ({
      dialog: dialog.d,
      loadedAt: dialog.at,
      hide: setSending,
      returned: (k, why) => setReturned({ key: k, why }),
    }),
    [dialog.d, dialog.at]
  );
  const onPress = useCallback((c: Card, b: FaceButton | FaceRow, words?: string, el?: Element | null) => pressOnTile(c, b, words, x, shown.current, el), [x]);
  if (!card) return null;
  const why = returned.key === card.key ? returned.why : "";
  return ({ focused }) => (
    <PaneDecisionCard card={card} instances={instances} focused={focused} alone={o.alone} returned={why} onPress={onPress} overlap={overlap} />
  );
}

/** The card itself, compact or full, in the word set the person chose. */
export function PaneDecisionCard({
  card,
  instances,
  focused,
  alone,
  returned,
  onPress,
  overlap,
}: {
  card: Card;
  instances?: readonly Instance[];
  focused: boolean;
  alone: boolean;
  returned: string;
  onPress(c: Card, b: FaceButton | FaceRow, words?: string, el?: Element | null): void;
  /** The other live sessions that changed a file this one changed. */
  overlap?: readonly string[];
}) {
  const set = useCardWordSet();
  // Whether its Yes sends work out is the server's word (lib/outwardKeys).
  const served = useServerCards();
  // Another live session changed a file this one changed (T-178): its look-at
  // line starts by saying so.
  const face = useMemo(
    () => withOverlap(card, cardFace(card, set, serverKeysFor(card, served)), overlap || []),
    [card, set, served, overlap],
  );
  const box = useRef<HTMLDivElement | null>(null);
  return (
    <div ref={box} className="pane-decision" data-size={alone ? "full" : "compact"} data-focused={focused ? "true" : "false"}>
      <DecisionCard
        card={card}
        face={face}
        size={alone ? "full" : "compact"}
        instances={instances}
        primary={focused}
        returned={returned}
        onPress={(b, words) => onPress(card, b, words, box.current)}
        onOpen={() => openCard(card)}
      />
    </div>
  );
}
