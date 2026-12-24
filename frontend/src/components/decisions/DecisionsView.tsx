/** Decisions — the main area as a deck of cards: everything across every
 * session that waits on you, one at a time (docs/web-ui.md "Decisions").
 * App renders this in the grid's place while `useUi.view === "decisions"`.
 *
 *   Approve   swipe right · → · the button
 *   Reject    swipe left  · ←
 *   Steer     swipe up    · ↑ or S — a one-line box; Enter sends the words
 *   Later     swipe down  · ↓ — the card goes to the back of the deck
 *   Undo      Z or Ctrl+Z — only where the server can take it back
 *   1–9 pick one of a prompt's own options · D details · O open the session
 *
 * A decision is SENT AT THE CLICK (lib/deckSend): the card leaves at once
 * and, if the server refuses, comes back with one line saying why. Undo is
 * offered only for what can really be undone. What each card's buttons do
 * is lib/decisions' table; lib/decisionsRun carries it out through the
 * existing helpers. */

import { AnswerHistory } from "./AnswerHistory";
import { answerLog, doneFromLog, logAnswer, markUndone } from "../../lib/answerLog";
import { setCapped } from "../../lib/capMap";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { Dialog, Instance } from "../../api/types";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { useFlights, useInstances, useTestPlans } from "../../state/queries";
import { useOutbox } from "../../state/runs";
import { useUi } from "../../state/store";
import { useReviewQuery } from "../todo/review/data";
import {
  actionOf,
  cardFor,
  followStartKey,
  decisionCards,
  deckKey,
  deckOrder,
  diffFiles,
  diffWords,
  FAMILY_OF,
  FAMILY_WORDS,
  cardSubject,
  KIND_WORDS,
  stackTally,
  tallyWords,
  bandOf,
  BAND_WORDS,
  troubleCards,
  troubleTitles,
  cardName,
  namesLine,
  shellTokens,
  type ClosedLite,
  type DecisionFamily,
  leftWords,
  pickOption,
  titlesToRead,
  type DecisionCard,
  type DecisionOp,
  type DeckCommand,
} from "../../lib/decisions";
import { revivingLine, runDecision } from "../../lib/decisionsRun";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { NOT_SENT, notSentToast, returnedLine, UNDO_MS, withReturned, withoutReturned, type Returned } from "../../lib/deckSend";
import { errMsg } from "../../lib/format";
import { decides, heldKey, holdTop, keepsNote, newAhead, newAheadWords, NOTE_KEPT, seenNow, tooSoon, yields, type Held } from "../../lib/deckHold";
import { chainColor } from "../../lib/skyGraph";
import { DecisionIcon } from "./DecisionIcons";
import { fetchDialog } from "../../lib/flockActions";
import { pushedDialog } from "../../lib/askPush";
import { agoWords, cardFace, DECK_KEYS_HELP, outwardKeyLine, type CardFace, type FaceButton, type FaceRow, type FaceRun } from "../../lib/cardFace";
import { openAsk } from "../../lib/ask";
import { askingOf } from "../../lib/ask";
import { isEditingTarget, overlayOpen } from "../../lib/keymap";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { setView } from "../../lib/viewMode";
import { reducedMotion } from "../../lib/viewMode";
import { parseUnifiedDiff } from "../../lib/diff";
import { openSession } from "../outbox/WaitingRow";
import { DialogHead, DialogTabs } from "../Modal";
import { HelpTip } from "../InfoTip";
import { AddDoor, focusAddBox, ListView, TodoBoard, useListTabs, type TodoView } from "../todo/TodoDialog";
import { deckMode, markModeHintSeen, modeHintSeen, modeHintWords, setDeckMode, DECK_MODE_WORDS, type DeckMode } from "../../lib/deckMode";
import { inScope, scopeWords, startIndex, useScopedWaiting, useWaiting, type WaitScope } from "../../lib/waiting";
import { pinTodoAsPane } from "../../lib/todoHub";
import { DECISIONS_PICK_HELP, decisionsPick, doorStart, setDecisionsPicker, type PickSources } from "../../lib/decisionsPick";
import { useCouldntDo } from "../../lib/couldntDo";
import { useLeftovers } from "../tidy/useLeftovers";
import { extensionEnabled, hostVersion, subscribeHost } from "../../extensions/host";
import { TODO_EXT_ID } from "../../lib/todoExt";
import { viewPopoutSupported } from "../../lib/popout";
import { popOutView } from "../../lib/sessionActions";
import { viewTearProps } from "../grid/viewTear";
import type { ReactNode } from "react";
import { useCardWordSet } from "../../lib/cardWords";
import { btnClass } from "../ui/Button";
import { StateChip } from "../ui/StateChip";
import { deriveSessionState } from "../../lib/sessionState";
import "./Decisions.css";
import { FailureFacts } from "../unattended/FailureFacts";
import { Icon } from "../../icons";

export { UNDO_MS };
/** The queue's heading over what was decided in this visit. */
export const DONE_BAND = "Done";

/** The decided cards the queue lists at its foot: the ones no longer in the
 * deck, the newest decision first. */
export function queueDone<T extends { key: string }>(decided: readonly T[], deck: ReadonlyArray<{ key: string }>): T[] {
  const live = new Set(deck.map((c) => c.key));
  return decided.filter((x) => !live.has(x.key)).reverse();
}

/** The heading over the card you came for, when it was brought to the front
 * of the queue from further down. */
export const FRONT_BAND = "Open now";

/** What heads row `i` of the queue: its group's heading where a group
 * starts, nothing inside one. The first card may have been brought to the
 * front (the session whose row, pane or notification opened Decisions): its
 * group starts again further down, and repeating that group's heading and
 * count over one card read as two "To check · 5" lists. It is headed
 * "Open now" instead. */
export function queueHead(bands: readonly string[], i: number): "band" | "front" | null {
  if (i > 0) return bands[i - 1] !== bands[i] ? "band" : null;
  if (!bands.length) return null;
  let left = false;
  for (let k = 1; k < bands.length; k++) {
    if (bands[k] !== bands[0]) left = true;
    else if (left) return "front";
  }
  return "band";
}

/** How long a decided card stays out of the deck while the server catches
 * up; still there after that, it is still waiting and comes back. */
const DONE_HIDE_MS = 8_000;
/** How often the top card's prompt is read again (it may have changed). */
const DIALOG_REREAD_MS = 5000;
/** The card's flight off-screen (the answer is already on its way). */
const EXIT_MS = 140;

type Dir = "right" | "left" | "up" | "down";

/** A session coming back with words waiting for it (the deck's line under
 * the card: "Restarting api…, your note goes in when it's ready"). */
interface Reviving {
  title: string;
  how: string;
  queued: boolean;
  at: number;
}

/** Cards taken away for good (a gone session's Dismiss), kept across
 * visits on this browser. */
const DISMISSED_KEY = "mf.decisions.dismissed";
function loadDismissed(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(DISMISSED_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string").slice(-200) : [];
  } catch {
    return [];
  }
}
function saveDismissed(keys: string[]) {
  try {
    localStorage.setItem(DISMISSED_KEY, JSON.stringify(keys.slice(-200)));
  } catch {
    /* private mode: for this visit only */
  }
}

/** The deck's data: the caches every needs-you surface reads, plus the
 * prompts of the sessions asking (read like the AnswerStrip reads them). */
function useDeckSources(gone: ReadonlySet<string>) {
  const { data: instances } = useInstances();
  const { data: outbox } = useOutbox();
  const { data: flights } = useFlights();
  const { data: plans } = useTestPlans();
  const { data: reviews } = useReviewQuery();
  // Recently closed: the same key and fetch the sidebar reads, so a reopen
  // anywhere refreshes both. A card whose session is there comes back.
  const { data: closedRaw } = useQuery({
    queryKey: ["recently-closed"],
    queryFn: () => api<unknown[]>("/api/recently-closed"),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: false,
  });
  const closed = useMemo(() => (Array.isArray(closedRaw) ? (closedRaw as ClosedLite[]) : null), [closedRaw]);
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
      return [t, String(a?.ts || "") + ":" + String(a?.dialog_id || "") + ":" + String(a?.seq ?? "")] as const;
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
  // What each card is drawn from: the prompt as read, else the one the row
  // itself carried (the push) — so a new card has its question and its
  // buttons on its first paint, while the read confirms it behind.
  const known = useMemo(() => {
    const byTitle = new Map((instances || []).map((i) => [i.title, i]));
    const out: Record<string, { d: Dialog | null; at: number; sig: string }> = {};
    for (const [t, sig] of sigs) {
      if (dialogs[t]?.sig === sig) out[t] = dialogs[t];
      else {
        const pushed = pushedDialog(askingOf(byTitle.get(t) || {}));
        if (pushed) out[t] = { d: pushed, at: Date.now(), sig };
      }
    }
    return out;
  }, [sigs, dialogs, instances]);
  const shown = useMemo(() => {
    const out: Record<string, Dialog | null | undefined> = {};
    for (const [t] of sigs) out[t] = known[t] ? known[t].d : undefined;
    return out;
  }, [sigs, known]);
  const cards = useMemo(() => decisionCards({ ...base, dialogs: shown, reviews, closed, gone }), [base, shown, reviews, closed, gone]);
  return { cards, instances: instances || [], dialogs: known, read, sigs };
}

/** How long after a door opened Decisions its start card may still turn up
 * (the prompt is read, the cards load) and go on top. */
const START_WINDOW_MS = 4000;

/** How long a pick's card has to come on top before the deck's own top is
 * believed again (the card is normally there a render later). */
const PICK_SETTLE_MS = 1500;

/** The view's frame around a body: its head (meta words, the deck's key
 * hint), the tabs and the scope line — DecisionsView draws it. */
type Frame = (meta: ReactNode, hint: ReactNode, body: ReactNode) => ReactNode;

function Deck({
  frame,
  start,
  nonce,
  scope,
  windowed,
  onDeck,
  onTally,
}: {
  frame: Frame;
  start: string;
  nonce: number;
  scope: WaitScope | null;
  windowed: boolean;
  /** The deck's live cards' sessions and the one on top (the rail follows
   * it; a pick reads what is live). */
  onDeck(titles: readonly string[], top: string): void;
  /** How many of the stack's cards need you (null when the stack goes). */
  onTally?(needs: number | null): void;
}) {
  const [gone, setGone] = useState<ReadonlySet<string>>(() => new Set());
  const { cards: allCards, instances, dialogs, read, sigs } = useDeckSources(gone);
  const dialogsRef = useRef(dialogs);
  dialogsRef.current = dialogs;
  // The view's scope (a rail device header's count): its cards only.
  const cards = useMemo(() => {
    if (!scope) return allCards;
    const byTitle = new Map(instances.map((i) => [i.title, i]));
    return allCards.filter((c) => inScope(c.title, scope, byTitle));
  }, [allCards, scope, instances]);
  // Where a door opened it: that session's (or row's) card on top, the rest
  // in THE order after it. The card may turn up a moment later (its prompt
  // being read): it is looked for while the door is fresh.
  const [startKey, setStartKey] = useState("");
  // The start card, once found: its title too, so it can be followed when its
  // key changes (a permission card's, once its prompt is read).
  const startCard = useRef<{ key: string; title: string } | null>(null);
  const asked = useRef<{ target: string; at: number }>({ target: start, at: Date.now() });
  useEffect(() => {
    asked.current = { target: start, at: Date.now() };
    startCard.current = null;
    setStartKey("");
  }, [start, nonce]);
  useEffect(() => {
    const a = asked.current;
    if (!a.target || Date.now() - a.at > START_WINDOW_MS) return;
    const hit = cardFor(cards, a.target);
    if (hit) {
      // A card put Later comes back to the front when it is asked for.
      setLater((l) => (l.includes(hit.key) ? l.filter((k) => k !== hit.key) : l));
      setStartKey(hit.key);
      startCard.current = { key: hit.key, title: hit.title };
      // A door names the card to show: the hold moves to it.
      hold(hit);
      asked.current = { target: "", at: 0 };
    }
  }, [cards, nonce]);
  const [dismissed, setDismissed] = useState<string[]>(loadDismissed);
  // The Done group starts from the record of what was answered (lib/
  // answerLog): it used to be this view's own state, gone at a reload or a
  // change of tab.
  const [decided, setDecided] = useState<Array<{ key: string; family: DecisionFamily; title?: string; words?: string }>>(() =>
    doneFromLog(answerLog(), Date.now()).map((a) => ({ key: a.key, family: "check" as DecisionFamily, title: a.title, words: a.answer }))
  );
  const [reviving, setReviving] = useState<Reviving[]>([]);
  const [now, setNow] = useState(() => Date.now());
  const narrow = useUi((s) => s.narrow);
  const [later, setLater] = useState<string[]>([]);
  const [done, setDone] = useState<Map<string, number>>(new Map());
  const [exit, setExit] = useState<{ key: string; dir: Dir } | null>(null);
  // The card being shown is held on top (lib/deckHold): a more urgent card
  // that arrives queues behind it and is announced, it never replaces it.
  const [held, setHeld] = useState<Held | null>(null);
  const seenAtHold = useRef<ReadonlySet<string>>(new Set());
  const cardsRef = useRef<readonly DecisionCard[]>(cards);
  cardsRef.current = cards;
  /** Hold `card` on top by choice (a door, a click in the queue, Back):
   * every card there now is "already there", not new. */
  const hold = (card: Pick<DecisionCard, "key" | "title" | "kind">) => {
    seenAtHold.current = seenNow(cardsRef.current);
    heldAuto.current = 0; // chosen: it stays whatever arrives
    setHeld({ key: card.key, title: card.title, kind: card.kind });
  };
  // When the deck itself put the held card on top (0: the person chose it),
  // and when the view opened: a card nobody can have read yet still gives
  // way to a more urgent one (lib/deckHold `yields`).
  const heldAuto = useRef(0);
  const openedAt = useRef(Date.now());
  // When the top card last changed, for any reason: a decision made right
  // after is ignored (nobody has read the new card yet).
  const topChange = useRef<{ key: string; at: number }>({ key: "", at: 0 });
  const [steering, setSteering] = useState(false);
  const [steerText, setSteerText] = useState("");
  // The button whose note form is open (null: the card's own words), and
  // the one waiting for its second press.
  const [noteBtn, setNoteBtn] = useState<FaceButton | null>(null);
  const [confirming, setConfirming] = useState<FaceButton | null>(null);
  const [details, setDetails] = useState(false);
  const [shake, setShake] = useState(0);
  // Answers the server refused: their cards are back, each with its line.
  const [returned, setReturned] = useState<Returned[]>([]);
  const undoStack = useRef<Array<{ kind: "later"; key: string } | { kind: "decided"; key: string; undo: () => Promise<void> }>>([]);

  const doneSet = useMemo(() => new Set([...done.keys(), ...dismissed]), [done, dismissed]);
  // The start card stays on top through a key change (lib/decisions
  // followStartKey): before this, a door to a session asking permission
  // showed its card for a moment, then the deck's first card once the
  // prompt had been read.
  useEffect(() => {
    const s = startCard.current;
    if (!s) return;
    const key = followStartKey(cards, s, (k) => doneSet.has(k) || later.includes(k) || decided.some((d) => d.key === k));
    if (key === s.key) return;
    startCard.current = key ? { key, title: s.title } : null;
    if (key) setStartKey(key);
  }, [cards, doneSet, later, decided]);
  const natural = useMemo(() => {
    // Followed here too, not only in the effect, so a read prompt never shows
    // the deck's first card for a frame.
    const s = startCard.current;
    const at = s && s.key === startKey ? followStartKey(cards, s, (k) => doneSet.has(k) || later.includes(k)) || startKey : startKey;
    return deckOrder(cards, later, doneSet, at);
  }, [cards, later, doneSet, startKey]);
  // The hold: the card shown stays on top whatever arrives.
  const heldNow = heldKey(natural, held);
  const holdKey = heldNow && natural[0]?.key !== heldNow && yields(heldAuto.current, openedAt.current) ? "" : heldNow;
  const deck = useMemo(() => holdTop(natural, holdKey), [natural, holdKey]);
  const top = deck[0] || null;
  const topKey = top?.key || "";
  // Read during render, not in an effect: a key press can arrive between
  // the paint of a new top card and the effects that follow it.
  if (topChange.current.key !== topKey) topChange.current = { key: topKey, at: topKey ? Date.now() : 0 };
  useEffect(() => {
    if (!top) {
      if (held) setHeld(null);
      return;
    }
    if (held && holdKey === top.key) {
      // The same card under another key (its prompt was read): follow it.
      if (held.key !== top.key) setHeld({ key: top.key, title: top.title, kind: top.kind });
      return;
    }
    // A new card is on top: it is the one held now, and everything in the
    // deck at this moment is "already there".
    seenAtHold.current = seenNow(natural);
    heldAuto.current = Date.now();
    setHeld({ key: top.key, title: top.title, kind: top.kind });
  }, [topKey, holdKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const ahead = useMemo(() => newAhead(natural, topKey, seenAtHold.current), [natural, topKey]);
  const liveSig = deck.map((c) => c.title).join("\n");
  useEffect(() => {
    onDeck(liveSig ? liveSig.split("\n").filter(Boolean) : [], top?.title || "");
  }, [liveSig, top?.title, onDeck]);

  // A new top card starts closed — but the SAME card under another key (its
  // prompt was read again) keeps an open note box and every typed word
  // (lib/deckHold keepsNote): a refresh used to close "Why not?" and drop
  // the text, and the letters typed next ran as shortcuts.
  const noteCard = useRef<{ title: string; kind: string } | null>(null);
  // The note last sent, until its answer went through: a refusal puts the
  // words back in the box (`noteBack`), on the card of that session.
  const sentNote = useRef<{ title: string; kind: string; text: string; btn: FaceButton | null } | null>(null);
  const noteBack = useRef<{ title: string; kind: string; text: string; btn: FaceButton | null } | null>(null);
  const [noteBackTick, setNoteBackTick] = useState(0);
  const restoredFor = useRef("");
  useEffect(() => {
    const n = noteBack.current;
    if (!n || !top || top.title !== n.title || top.kind !== n.kind || steerTextRef.current.trim()) return;
    noteBack.current = null;
    restoredFor.current = topKey;
    setNoteBtn(n.btn);
    setSteerText(n.text);
    setSteering(true);
  }, [topKey, noteBackTick]); // eslint-disable-line react-hooks/exhaustive-deps
  const steerTextRef = useRef(steerText);
  steerTextRef.current = steerText;
  useEffect(() => {
    const was = noteCard.current;
    noteCard.current = top ? { title: top.title, kind: top.kind } : null;
    setConfirming(null);
    if (steering && keepsNote(was, top, steerTextRef.current)) {
      toast(NOTE_KEPT);
      return;
    }
    // Its refused words just came back into the box (above).
    if (restoredFor.current === topKey) return;
    setSteering(false);
    setSteerText("");
    setNoteBtn(null);
    setDetails(false);
  }, [topKey]); // eslint-disable-line react-hooks/exhaustive-deps
  // What the top card says (lib/cardFace): its two buttons or its rows.
  const wordSet = useCardWordSet();
  const face = useMemo(() => (top ? cardFace(top, wordSet) : null), [top, wordSet]);

  // "waiting 12 min" moves on; a session that came back drops off the
  // reviving line once it picked the words up (working) or after a while.
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    if (!reviving.length) return;
    const live = new Map(instances.map((i) => [i.title, i]));
    const keep = reviving.filter((r) => {
      const i = live.get(r.title);
      if (Date.now() - r.at > 180_000) return false;
      return !(i && i.activity === "working" && Date.now() - r.at > 3000);
    });
    if (keep.length !== reviving.length) setReviving(keep);
  }, [instances, now, reviving]);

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

  /** Send `op` for `card` NOW. The card is hidden while the server catches
   * up; a refusal puts it back with one line saying why. Resolves once the
   * server has answered. */
  const send = useCallback(
    (card: DecisionCard, op: DecisionOp, text: string, revive: boolean, line: string, word: string) => {
      const d = dialogsRef.current[card.title];
      let why = "";
      let outcome: { line?: string; undo?: () => Promise<void> } | null = null;
      const state = { failed: false };
      setReturned((l) => withoutReturned(l, card));
      const sent = runDecision(card, op, {
        text,
        dialog: d?.d,
        loadedAt: d?.at,
        revive,
        onGone: (t) => setGone((g) => new Set(g).add(t)),
        onReviving: (r) => setReviving((l) => [...l.filter((x) => x.title !== r.title), { title: r.title, how: r.how, queued: r.queued, at: Date.now() }]),
        onFail: (w) => (why = w),
        onDone: (o) => (outcome = o),
      }).then((ok) => {
        if (ok) {
          // Written down: what was asked, what you said, to whom, when.
          logAnswer({ title: card.title || "", want: card.want || "", answer: word, key: card.key, from: "deck" });
          if (sentNote.current?.title === card.title) sentNote.current = null;
          if (op.op === "dismiss")
            setDismissed((l) => {
              const next = [...l.filter((k) => k !== card.key), card.key];
              saveDismissed(next);
              return next;
            });
          const o = outcome as { line?: string; undo?: () => Promise<void> } | null;
          if (o?.undo) {
            const undoIt = o.undo;
            undoStack.current.push({ kind: "decided", key: card.key, undo: undoIt });
            toast(o.line || line, { duration: UNDO_MS, action: { label: "Undo", ariaLabel: "Undo " + word, onClick: () => void undo() } });
          } else if (o?.line) toast(o.line);
          return;
        }
        // Refused: back in the deck now, saying why — and with the words
        // that were typed for it, so they are not typed twice.
        state.failed = true;
        const n = sentNote.current;
        if (n && n.title === card.title && text.trim()) {
          noteBack.current = n;
          setNoteBackTick((x) => x + 1);
        }
        setDecided((l) => l.filter((x) => x.key !== card.key));
        setDone((m) => {
          const next = new Map(m);
          next.delete(card.key);
          return next;
        });
        setReturned((l) => withReturned(l, { key: card.key, title: card.title, why: why || NOT_SENT, at: Date.now() }));
        if (why) toast(notSentToast(cardSubject(card, windowName), why), { error: true });
      });
      return { sent, state };
    },
    [] // eslint-disable-line react-hooks/exhaustive-deps
  );

  const undo = useCallback(() => {
    const last = undoStack.current.pop();
    if (!last) return false;
    if (last.kind === "later") {
      setLater((l) => l.filter((k) => k !== last.key));
      toast("Back on top");
      return true;
    }
    // Sent already: the server takes it back (lib/deckSend lists which).
    void last.undo().then(
      () => {
        setDone((m) => {
          const next = new Map(m);
          next.delete(last.key);
          return next;
        });
        setDecided((l) => l.filter((x) => x.key !== last.key));
        markUndone(last.key);
        toast("Undone. It is back on your list.");
      },
      (e) => toast("Couldn't undo it: " + errMsg(e), { error: true })
    );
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
    (card: DecisionCard, cmd: "approve" | "reject" | "steer", text = "", dir?: Dir, opOverride?: DecisionOp, label?: string, keep = false) => {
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
      if ((cmd === "steer" || op.op === "send" || (op.op === "revive_send" && !op.text)) && !text.trim()) {
        setSteering(true);
        return;
      }
      const revive = !opOverride && !!a.revive;
      const word = label || a.label;
      const name = cardSubject(card, windowName);
      const reviveWord = card.where?.revive || "Restart";
      const line =
        op.op === "revive_send" || revive
          ? revivingLine(name, reviveWord === "Reopen" ? "reopened" : reviveWord === "Resume" ? "resumed" : "restarted", op.op === "revive_send")
          : op.op === "fresh"
            ? "Starting a new session in " + (card.where?.repo || "General") + " with this"
            : word + " — " + name;
      // The request goes out first, in this very tick (a tab closing right
      // after the click still delivers it: the answer routes are keepalive).
      // The card's flight is only what the eye sees.
      const { state } = send(card, op, text, revive, line, word);
      toast(line);
      flyOff(card, dir || (cmd === "approve" ? "right" : cmd === "reject" ? "left" : "up"), () => {
        if (state.failed) return; // refused before the flight ended: it stays
        setHeld(null); // decided: the deck's own first card comes up
        // Words that do not settle the card (Please fix it on a failed
        // stop: it stays stopped until it runs again): to the back, kept.
        if (keep) return setLater((l) => [...l.filter((k) => k !== card.key), card.key]);
        setDone((m) => new Map(m).set(card.key, Date.now()));
        setDecided((l) => [...l.filter((x) => x.key !== card.key), { key: card.key, family: FAMILY_OF[card.kind], title: card.title, words: word }]);
      });
    },
    [send]
  );

  const putLater = useCallback((card: DecisionCard) => {
    flyOff(card, "down", () => {
      setHeld(null); // put off: the hold lets go of it
      setLater((l) => [...l.filter((k) => k !== card.key), card.key]);
      undoStack.current.push({ kind: "later", key: card.key });
      toast("Not now. It is at the back", { duration: UNDO_MS, action: { label: "Undo", onClick: () => void undo() } });
    });
  }, [undo]); // eslint-disable-line react-hooks/exhaustive-deps

  // Open session: its terminal; coming back (Alt+J, the View switch) starts
  // on this session's card again — it is the focused one now.
  const openCard = (card: DecisionCard) => {
    // A to-do of Your list: its answers are on the to-do, in that tab.
    if (card.todo) return useUi.getState().openDecisions({ tab: "todo" });
    if (!card.title) return toast("This one is about a whole team run — open it from the bell");
    openSession(card.title, card.kind === "plan" ? "map" : undefined);
    if (!windowed) setView("grid");
  };

  const openDiff = (card: DecisionCard) => {
    if (!card.title || !card.hasDiff) return toast("There is no diff to open for this one");
    openSession(card.title, "diff");
    if (!windowed) setView("grid");
  };

  /** Carry out what a button of the face does. */
  const exec = (card: DecisionCard, r: FaceRun, text: string, word: string) => {
    switch (r.do) {
      case "approve":
        // A plan's Go is on the session's map: open it there.
        if (!card.approve.op && card.approve.opens) return openCard(card);
        // A Verify with no session: its checks are where it is answered.
        if (card.approve.op?.op === "verify" && card.approve.op.act === "open") return openBehaviors({ planId: card.approve.op.plan });
        return decide(card, "approve", text, "right", undefined, word);
      case "reject":
        return decide(card, "reject", text, "left", undefined, word);
      case "say":
        return decide(card, "steer", text || r.text, "up", undefined, word, card.kind === "halted");
      case "pick":
        return run({ cmd: "pick", key: r.key });
      case "open":
        return openCard(card);
      case "diff":
        return openDiff(card);
      case "popup":
        return card.title ? openAsk(card.title) : undefined;
      case "verify_open":
        return card.verifyOpen?.op?.op === "verify" ? openBehaviors({ planId: card.verifyOpen.op.plan }) : undefined;
      case "end_route":
        return decide(card, "reject", text, "left", { op: "flight", verb: "cancel" }, word);
      case "route":
        return decide(card, "approve", text, "right", { op: "flight", verb: r.verb }, word);
    }
  };

  /** A button or a row of the face was pressed (or its key). A No with a
   * note opens the note form; a merge asks once more; the rest goes. */
  const press = (b: FaceButton | FaceRow, confirmed = false) => {
    if (!top || exit) return;
    const btn = b as FaceButton;
    if (btn.off) {
      setShake((n) => n + 1);
      return void toast(btn.off);
    }
    const opens = btn.run.do === "open" || btn.run.do === "diff" || btn.run.do === "popup";
    if (!opens && !btn.note && tooSoon(topChange.current.at)) return;
    if (btn.note) {
      setConfirming(null);
      setNoteBtn(btn);
      return setSteering(true);
    }
    if (btn.confirm && !confirmed) return setConfirming(btn);
    setConfirming(null);
    exec(top, b.run, "", b.label.replace(/…$/, ""));
  };

  const sendNote = () => {
    const t = steerText.trim();
    if (!t || !top) return;
    const b = noteBtn;
    // The words are on their way: the box closes with them. Should the
    // server refuse them, they come back into the box with the card.
    sentNote.current = { title: top.title, kind: top.kind, text: steerText, btn: b };
    setSteering(false);
    setSteerText("");
    setNoteBtn(null);
    if (!b) return decide(top, "steer", t, "up");
    const text = (b.note?.prefix || "") + t;
    const word = b.label.replace(/…$/, "");
    if (b.note?.then === "end_route") return exec(top, { do: "end_route" }, text, word);
    exec(top, b.run, text, word);
  };

  const run = useCallback(
    (c: DeckCommand) => {
      if (c.cmd === "undo") return void undo();
      if (!top || exit) return;
      // The card on top changed a moment ago: this press was aimed at the
      // one before it (or is the second half of a double press). Ignored.
      if (decides(c.cmd) && tooSoon(topChange.current.at)) return;
      switch (c.cmd) {
        case "approve":
          // "Are you sure?" is never answered by the key that asked it: a
          // run of Ys would go straight through. It takes a click.
          if (confirming) return void setShake((n) => n + 1);
          // No key sends work out (lib/cardFace `outward`).
          if (face?.yes?.outward && !face.yes.off) {
            setShake((n) => n + 1);
            return void toast(outwardKeyLine(face.yes));
          }
          return face?.yes ? press(face.yes) : undefined;
        case "reject":
          if (confirming) return setConfirming(null);
          return face?.no ? press(face.no) : undefined;
        case "again": {
          const again = face?.quiet.find((b) => b.key === "R");
          return again ? press(again) : undefined;
        }
        case "diff":
          return openDiff(top);
        case "back": {
          // The card last put off comes back on top. Nothing is decided.
          const last = later[later.length - 1];
          if (!last) return;
          setLater((l) => l.filter((k) => k !== last));
          const card = cards.find((x) => x.key === last);
          if (card) hold(card);
          return;
        }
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
          // A choice card's own answers only (1–n): a digit never answers a
          // permission prompt, whose further answers are in its ⋯ menu.
          const row = face?.rows.find((r) => r.key === c.key);
          if (row && row.run.do !== "pick") return press(row);
          const o = pickOption(top, c.key);
          if (!o) return;
          const word = o.label.replace(/\s*\(esc\)\s*$/i, "");
          // Its prompt left with the agent: the pick goes as words, once it
          // is back (or to a new session in its place).
          if (top.presence === "down" || top.presence === "closed")
            return decide(top, "approve", "", "right", { op: "revive_send", text: "My answer to your question: " + word }, word);
          if (top.presence === "gone") return decide(top, "approve", "My answer to its question: " + word, "right", { op: "fresh" }, word);
          if (top.presence === "away") return run({ cmd: "steer" });
          return decide(top, "approve", "", "right", { op: "answer", key: o.key }, word);
        }
      }
    },
    [top, exit, decide, putLater, undo, face, confirming, later, cards] // eslint-disable-line react-hooks/exhaustive-deps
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
  // The stack's count, from the very cards it holds; the Needs you tab shows
  // the same number (onTally), so the two cannot disagree and a card decided
  // here leaves both at once.
  const tally = useMemo(() => stackTally(deck), [deck]);
  useEffect(() => {
    onTally?.(tally.needs);
  }, [tally.needs, onTally]);
  useEffect(() => () => onTally?.(null), [onTally]);
  const strip = useMemo(
    () => [
      ...decided.filter((x) => !deck.some((c) => c.key === x.key)).map((x) => ({ key: x.key, family: x.family, done: true })),
      ...deck.map((c) => ({ key: c.key, family: FAMILY_OF[c.kind], done: false })),
    ],
    [decided, deck]
  );
  const doneRows = useMemo(() => queueDone(decided, deck), [decided, deck]);
  const queueBands = useMemo(() => natural.map((c) => bandOf(c)), [natural]);
  // A calm head: the title and its help. The numbers head the queue's own
  // groups (a narrow window has no queue, so it keeps them as one line),
  // and the keys are on the buttons and in the ? help.
  return frame(
    <span className={"dc-count" + (narrow || !left ? "" : " sr-only")} aria-live="polite">
      {left ? tallyWords(tally) : leftWords(0)}
    </span>,
    null,
    <>
      {narrow && strip.length > 1 && <ProgressStrip items={strip} current={top?.key || ""} />}
      {top ? (
        <div className="dc-split">
        {/* The queue: every card, in THE order. */}
        {!narrow && (
          <ol className="dc-queue" id="dc-queue" aria-label="Everything waiting on you">
            {natural.map((c, i) => (
              <Fragment key={c.key}>
              {queueHead(queueBands, i) === "front" && (
                <li className="dc-q-band dc-q-band-front" data-band="front">
                  {FRONT_BAND}
                </li>
              )}
              {queueHead(queueBands, i) === "band" && (
                <li className="dc-q-band" data-band={bandOf(c)}>
                  {BAND_WORDS[bandOf(c)]}
                  <span className="dc-q-band-n"> · {natural.filter((x) => bandOf(x) === bandOf(c)).length}</span>
                </li>
              )}
              <li className={"dc-q" + (c.key === top.key ? " dc-q-now" : "")} data-tone={cardFace(c).tone}>
                <button
                  type="button"
                  className="dc-q-btn"
                  aria-current={c.key === top.key ? "true" : undefined}
                  title={cardName(c, windowName) + ": " + c.want}
                  onClick={() => hold(c)}
                >
                  <span className="dc-q-mark" aria-hidden="true">
                    <DecisionIcon family={FAMILY_OF[c.kind]} size={14} />
                  </span>
                  <span className="dc-q-name">{cardName(c, windowName)}</span>
                  <span className="dc-q-words">{c.want}</span>
                  <span className="dc-q-age">{queueAge(c.since, now)}</span>
                </button>
              </li>
              </Fragment>
            ))}
            {/* What you decided leaves the top at once: it waits at the
                foot, under its own heading, until you leave the view. */}
            {doneRows.length > 0 && (
              <li className="dc-q-band dc-q-band-done" data-band="done">
                {DONE_BAND}
                <span className="dc-q-band-n"> · {doneRows.length}</span>
              </li>
            )}
            {doneRows.map((x) => (
                <li key={x.key} className="dc-q dc-q-done">
                  <span className="dc-q-mark" aria-hidden="true">
                    <Icon name="check" size={12} />
                  </span>
                  <span className="dc-q-name">{x.title ? windowName(x.title) : "Done"}</span>
                  <span className="dc-q-words">{x.words || ""}</span>
                </li>
              ))}
          </ol>
        )}
        <div className="dc-stage">
          {/* The pile: the next cards' edges peek out under the top one, in
              their own state's colour — one fewer as the deck runs down. The
              card's drag (--dc-pull) and its exit lift them into place. */}
          <div className={"dc-stack" + (exit ? " dc-advancing" : "")}>
            {deck.slice(1, 3).map((_, i) => (
              <div key={i} className={"dc-ghost dc-ghost-" + (i + 1)} aria-hidden="true" />
            ))}
          <DecisionCardView
            key={top.key}
            card={top}
            face={face || cardFace(top)}
            instances={instances}
            now={now}
            exit={exit && exit.key === top.key ? exit.dir : null}
            returned={returnedLine(returned, top, now)}
            shake={shake}
            details={details}
            onDetails={() => setDetails((v) => !v)}
            steering={steering}
            note={noteBtn}
            steerText={steerText}
            onSteerText={setSteerText}
            onSteerClose={() => {
              setSteering(false);
              setNoteBtn(null);
            }}
            onSteerSend={sendNote}
            confirming={confirming}
            onConfirm={(go) => (go && confirming ? press(confirming, true) : setConfirming(null))}
            onPress={(b) => press(b)}
            onLater={() => run({ cmd: "later" })}
            onOpen={() => openCard(top)}
          />
          </div>
          <div className="dc-under">
            <button type="button" className={btnClass("ghost") + " dc-later"} id="dc-later" title="The next card. Nothing is decided (J)" onClick={() => run({ cmd: "later" })}>
              <span aria-hidden="true">⌄</span> Not now <kbd>J</kbd>
            </button>
          </div>
          <RevivingLines items={reviving} />
          {ahead.length > 0 && (
            <div className="dc-new-ahead" id="dc-new-ahead" role="status" aria-live="polite">
              <DecisionIcon family={FAMILY_OF[ahead[0].kind]} size={13} />
              <span>
                {newAheadWords(ahead.length)} {ahead[0].title ? windowName(ahead[0].title) + ": " : ""}
                {ahead[0].want}
              </span>
            </div>
          )}
          {deck.length > 1 && ahead.length === 0 && (
            <div className="dc-next" title="The next card">
              <DecisionIcon family={FAMILY_OF[deck[1].kind]} size={13} />
              <span className="dc-next-text">
                Next: {deck[1].title ? windowName(deck[1].title) + " — " : ""}
                {deck[1].want}
              </span>
            </div>
          )}
        </div>
        </div>
      ) : (
        <>
          <RevivingLines items={reviving} />
          <EmptyDeck instances={instances} />
        </>
      )}
    </>
  );
}

/** "12 min": how long a card has waited, for the queue (it orders it). */
function queueAge(since: number, nowMs: number): string {
  return agoWords(since, nowMs).replace(/ ago$/, "").replace(/^just now$/, "now");
}

const WAITING_TAB = "waiting";
type DeckTab = typeof WAITING_TAB | TodoView;

/** Decisions — THE one place for what waits on you (docs/web-ui.md): the
 * deck (one card at a time) or the list of the same items, the person's
 * choice (lib/deckMode); your own list and its views beside it. A door
 * (lib/store `openDecisions`) says where to start: the session you were on,
 * the chip or bell row you pressed. */
export function DecisionsView({ windowed = false }: { windowed?: boolean }) {
  const narrow = useUi((s) => s.narrow);
  const [mode, setModeState] = useState<DeckMode>(() => deckMode());
  // The first open says where the other way of looking is — once per
  // browser (seen as soon as it shows), gone on ✕ or on using the toggle.
  const [hint, setHint] = useState(() => !windowed && !modeHintSeen());
  useEffect(() => {
    if (hint) markModeHintSeen();
  }, [hint]);
  const chooseMode = (m: DeckMode) => {
    setDeckMode(m);
    setModeState(m);
    setHint(false);
  };
  const deckStart = useUi((s) => s.deckStart);
  const scope = useUi((s) => s.deckScope);
  const trouble = useTroubleCards(scope);

  const list = useScopedWaiting(scope);
  // One row a session in the List too: a session in "Stopped or failing"
  // is not also under "Ready to check" (the cards' rule, lib/decisions).
  const listNoDown = useMemo(() => {
    const down = troubleTitles(trouble);
    return down.size ? { ...list, checks: list.checks.filter((c) => !c.session || !down.has(c.session)) } : list;
  }, [list, trouble]);
  const all = useWaiting();
  // The stack's own "need you" number while the stack is up (null = it is
  // not): the tab shows it, so tab and stack are one count.
  const [deckNeeds, setDeckNeeds] = useState<number | null>(null);
  const couldnt = useCouldntDo().data;
  const leftovers = useLeftovers().data;
  // Where to start: the door's target (store openDecisions) — or, with none
  // (a reload on #decisions), the focused session. A plain door whose
  // session has nothing waiting goes back to where Decisions was left
  // (lib/decisionsPick doorStart): its tab and the session in front.
  const doorAt = (d: NonNullable<typeof deckStart>) =>
    doorStart({ target: d.target, tab: d.tab, back: d.back }, (t) => startIndex(all.items, t) >= 0);
  const [req, setReq] = useState(() =>
    deckStart ? { ...doorAt(deckStart), n: 0 } : { tab: WAITING_TAB as DeckTab, target: useUi.getState().focused || "", n: 0 }
  );
  const [tab, setTabState] = useState<DeckTab>(req.tab);
  const seenDoor = useRef(deckStart);
  useEffect(() => {
    if (!deckStart || deckStart === seenDoor.current) return;
    seenDoor.current = deckStart;
    const at = doorAt(deckStart);
    setReq((r) => ({ ...at, n: r.n + 1 }));
    setTabState(at.tab);
    // Only when a door asks.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deckStart]);
  const start = req.target;
  const nonce = req.n;
  // A door that names something the scope hides: show everything.
  useEffect(() => {
    if (scope && start && startIndex(list.items, start) < 0 && startIndex(all.items, start) >= 0) useUi.getState().setDeckScope(null);
    // Only when a door asks.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce]);

  // What is in front, per tab: on Needs you the deck's top card or the
  // list's picked row (they report it); on Couldn't do and Left over the
  // session a pick showed there.
  const [waitingFront, setWaitingFront] = useState("");
  const [shownOn, setShownOn] = useState<{ tab: DeckTab; title: string } | null>(null);
  const front = tab === WAITING_TAB ? waitingFront : shownOn?.tab === tab ? shownOn.title : "";
  // The deck's live cards (decided and dismissed ones are not), by session.
  const deckLive = useRef<readonly string[] | null>(null);
  // A pick just made: until its card is on top (the deck finds it a render
  // later), the deck's old top is not reported — the rail would jump back,
  // and a double-click's second click would show the card again instead of
  // opening the session.
  const picking = useRef<{ title: string; at: number } | null>(null);
  const reportFront = useCallback((top: string) => {
    const p = picking.current;
    if (p && top !== p.title && Date.now() - p.at < PICK_SETTLE_MS) return;
    picking.current = null;
    setWaitingFront(top);
  }, []);
  const onDeck = useCallback(
    (titles: readonly string[], top: string) => {
      deckLive.current = titles;
      reportFront(top);
    },
    [reportFront]
  );
  const setTab = (t: DeckTab) => {
    setTabState(t);
    setShownOn(null);
  };

  // The rail agrees: the session in front on Needs you is the rail's
  // selected row, scrolled into view (sidebar/railFollow follows the
  // focus). Only the focus moves — not the grid behind — and nothing here
  // asks Decisions again, so there is no loop.
  useEffect(() => {
    if (windowed || tab !== WAITING_TAB || !waitingFront) return;
    const ui = useUi.getState();
    if (ui.focused !== waitingFront) ui.setFocused(waitingFront);
  }, [windowed, tab, waitingFront]);

  // A pick while Decisions shows (lib/sessionActions selectSession, a
  // main-window pick for this window): bring the session's thing forward,
  // or say "open" and let the session come up in the workspace.
  const sources = useRef<PickSources>({ tab, front, waiting: [], elsewhere: [], couldnt: [], leftovers: [] });
  const scopedTitles = (mode === "cards" && deckLive.current) || list.items.map((i) => i.title);
  sources.current = {
    tab,
    front,
    waiting: scopedTitles,
    elsewhere: scope ? all.items.map((i) => i.title).filter((t) => t && !list.items.some((i) => i.title === t)) : [],
    couldnt: (couldnt?.items || []).filter((i) => i.state === "open" && i.session).map((i) => i.session),
    leftovers: (leftovers?.items || []).map((i) => i.title),
  };
  useEffect(() => {
    setDecisionsPicker((title) => {
      const out = decisionsPick(title, sources.current);
      if (out.kind === "open") return "open";
      if (out.unscope) useUi.getState().setDeckScope(null);
      setTabState(out.tab);
      setShownOn(out.tab === WAITING_TAB ? null : { tab: out.tab, title: out.target });
      // In front at once, so a second pick (a double-click's) opens it.
      sources.current = { ...sources.current, tab: out.tab, front: out.target };
      if (out.tab === WAITING_TAB) {
        picking.current = { title: out.target, at: Date.now() };
        setWaitingFront(out.target);
      }
      setReq((r) => ({ tab: out.tab, target: out.target, n: r.n + 1 }));
      if (!windowed) useUi.getState().setFocused(title);
      return "shown";
    });
    return () => setDecisionsPicker(null);
  }, [windowed]);

  // Leaving: remember the tab and the session in front, so the next plain
  // door (Needs you, Alt+J) comes back here (store deckReturn).
  const here = useRef({ tab, front });
  here.current = { tab, front };
  useEffect(
    () => () => {
      if (!windowed) useUi.getState().setDeckReturn({ tab: here.current.tab, target: here.current.front });
    },
    [windowed]
  );
  const leave = windowed ? () => {} : () => setView("grid");
  const listTabs = useListTabs();
  useSyncExternalStore(subscribeHost, hostVersion, hostVersion);
  const extOn = extensionEnabled(TODO_EXT_ID);

  // The head's ⋯ closes on a press anywhere else.
  const menuRef = useRef<HTMLDetailsElement | null>(null);
  useEffect(() => {
    const away = (e: PointerEvent) => {
      const m = menuRef.current;
      if (m?.open && !m.contains(e.target as Node)) m.open = false;
    };
    document.addEventListener("pointerdown", away, true);
    return () => document.removeEventListener("pointerdown", away, true);
  }, []);
  const closeMenu = () => {
    if (menuRef.current) menuRef.current.open = false;
  };
  const addToList = () => {
    setTab("todo");
    focusAddBox("#decisions-view");
  };
  const modeToggle = tab === WAITING_TAB && (
    <span className="dc-mode-wrap">
    <span className="dc-mode" role="group" aria-label="Show" id="dc-mode">
      {(["cards", "list"] as const).map((m) => (
        <button
          key={m}
          type="button"
          id={"dc-mode-" + m}
          className={"dc-mode-btn" + (mode === m ? " active" : "")}
          aria-pressed={mode === m}
          title={DECK_MODE_WORDS[m].title}
          onClick={() => chooseMode(m)}
        >
          {DECK_MODE_WORDS[m].label}
        </button>
      ))}
    </span>
      {hint && (
        <span className="dc-mode-hint" id="dc-mode-hint" role="note">
          {modeHintWords(mode)}
          <button type="button" className="dc-mode-hint-x" aria-label="Dismiss" title="Got it" onClick={() => setHint(false)}>
            ×
          </button>
        </span>
      )}
    </span>
  );
  const menu = (
    <details className="todo-menu dc-menu" id="dc-menu" ref={menuRef}>
      <summary className={btnClass("ghost", "md")} title="More" aria-label="More Decisions options">
        <Icon name="more" size={14} />
      </summary>
      <div className="todo-menu-pop" role="group" aria-label="More Decisions options">
        {!windowed && viewPopoutSupported() && (
          <button
            type="button"
            id="dc-popout"
            className={btnClass("secondary", "md")}
            title="Open Decisions in a window of its own, to keep it on another screen (Alt+O — or drag this out of the window)"
            onClick={() => popOutView("todo")}
            {...viewTearProps("todo")}
          >
            <Icon name="popout" size={14} /> New window
          </button>
        )}
        {!windowed && (
          <button
            type="button"
            id="dc-pin"
            className={btnClass("secondary", "md")}
            disabled={!extOn}
            title={
              extOn
                ? "Open your list as a pane in Terminals from now on (the pane’s “Open in Decisions” brings it back here)"
                : "The pane is the To-do extension's — it is turned off"
            }
            onClick={() => {
              closeMenu();
              pinTodoAsPane();
            }}
          >
            Pin your list as a pane
          </button>
        )}
      </div>
    </details>
  );
  const tabs = (
    <DialogTabs
      tabs={[
        { key: WAITING_TAB, label: "Needs you", count: deckNeeds ?? list.count, tone: "attention", id: "dc-tab-waiting", title: "Agents stopped until you act, and finished work to check" },
        ...listTabs,
      ]}
      value={tab}
      onChange={(k) => setTab(k as DeckTab)}
      label="Decisions views"
      idPrefix="dc"
      id="dc-tabs"
    />
  );
  const scopeLine = scope && (
    <div className="dc-scope" id="dc-scope" role="status">
      <span>
        {scopeWords(scope)} — {all.count - list.count > 0 ? all.count - list.count + " more need you elsewhere" : "nothing else needs you"}
      </span>
      <button type="button" className="linklike" id="dc-scope-all" onClick={() => useUi.getState().setDeckScope(null)}>
        Show all
      </button>
    </div>
  );
  const frame: Frame = (meta, hint, body) => (
    <main
      id="decisions-view"
      className={"dc-view" + (narrow ? " dc-narrow" : "") + (tab !== WAITING_TAB || mode === "list" ? " dc-has-board" : "")}
      aria-label="Decisions"
      data-mode={mode}
      data-tab={tab}
    >
      <DialogHead
        className="dc-head"
        title="Decisions"
        help={
          <HelpTip id="dc-help">
            {"Everything waiting on you, in one place: agents stopped until you answer or approve, and finished work to check. " +
              "One at a time shows a card with two answers and what each will do; List shows them all, most urgent first. " +
              DECK_KEYS_HELP +
              " " +
              "Your own list, tasks an agent couldn’t do, sessions left over and History are the other tabs. " +
              DECISIONS_PICK_HELP}
          </HelpTip>
        }
        meta={
          (meta || hint) && (
            <>
              {meta}
              {hint}
            </>
          )
        }
        actions={
          // One group on the right, in this order — the mode (Needs you
          // only), + Add, ⋯ — that wraps as a whole under the title on a
          // narrow window rather than one button at a time.
          <span className="dc-head-acts" id="dc-head-acts">
            {modeToggle}
            <AddDoor onAdd={addToList} />
            {menu}
          </span>
        }
      />
      {tabs}
      {scopeLine}
      {body}
    </main>
  );
  if (tab !== WAITING_TAB)
    return frame(
      null,
      null,
      <>
        {/* History starts with what you answered (lib/answerLog). */}
        {tab === "history" && <AnswerHistory nameOf={windowName} onOpen={(t) => openSession(t)} />}
        <ListView view={tab} leave={leave} target={shownOn?.tab === tab ? shownOn.title : ""} nonce={nonce} />
      </>
    );
  if (mode === "list") {
    // Each number once: the Needs you tab says the count, the Ready to check
    // group its own — no head line repeating them, no second Needs you head.
    return frame(
      null,
      null,
      <TodoBoard
        parts={{ needs: true, check: true }}
        list={listNoDown}
        target={start}
        nonce={nonce}
        leave={leave}
        middleCount={trouble.length}
        middle={
          <TroubleGroup
            cards={trouble}
            onShow={(c) => {
              // Its card, with its own buttons, in One at a time.
              chooseMode("cards");
              useUi.getState().openDecisions({ target: c.title || "" });
            }}
          />
        }
        emptyWords={scope ? "Nothing here needs you." : undefined}
        onFront={reportFront}
      />
    );
  }
  return <Deck frame={frame} start={start} nonce={nonce} scope={scope} windowed={windowed} onDeck={onDeck} onTally={setDeckNeeds} />;
}

/** The deck's "Stopped or failing" cards for the List (lib/decisions
 * troubleCards), in the view's scope. */
function useTroubleCards(scope: WaitScope | null): DecisionCard[] {
  const { data: instances } = useInstances();
  const { data: outbox } = useOutbox();
  const { data: flights } = useFlights();
  const { data: plans } = useTestPlans();
  return useMemo(() => {
    const list = instances || [];
    const cards = troubleCards({ instances: list, waiting: outbox?.groups?.waiting, flights, testPlans: plans?.plans });
    if (!scope) return cards;
    const byTitle = new Map(list.map((i) => [i.title, i]));
    return cards.filter((c) => inScope(c.title, scope, byTitle));
  }, [instances, outbox, flights, plans, scope]);
}

/** The List's "Stopped or failing" group: the same cards One at a time
 * shows under that name — agents that stopped, failing checks, a Verify
 * that failed, a usage limit. The List used to leave them out. A row says
 * who and what; Show opens its card, where its buttons are. */
function TroubleGroup({ cards, onShow }: { cards: readonly DecisionCard[]; onShow(card: DecisionCard): void }) {
  if (!cards.length) return null;
  return (
    <section className="todo-group todo-trouble" id="todo-group-trouble" aria-labelledby="todo-group-trouble-h">
      <h3 className="todo-group-head mf-section-label" id="todo-group-trouble-h">
        {BAND_WORDS.trouble}
        <span className="todo-count is-quiet">{cards.length}</span>
      </h3>
      {cards.map((c) => (
        <div key={c.key} className="todo-row todo-trouble-row" data-kind={c.kind}>
          <div className="todo-trouble-line">
            <span className="todo-trouble-name">{cardSubject(c, windowName)}</span>
            <span className="todo-trouble-want" title={c.want}>
              {c.want}
            </span>
            <button type="button" className={btnClass("secondary", "sm")} title="Open its card, with what you can do about it" onClick={() => onShow(c)}>
              Show
            </button>
          </div>
        </div>
      ))}
    </section>
  );
}

/** N of M, one segment per card of this visit, each in its type's colour:
 * the ones decided faded, the one on top lit. Over 40 cards it is one bar. */
function ProgressStrip({ items, current }: { items: Array<{ key: string; family: DecisionFamily; done: boolean }>; current: string }) {
  if (items.length > 40) {
    const done = items.filter((x) => x.done).length;
    return (
      <div className="dc-progress dc-progress-bar" role="progressbar" aria-valuemin={0} aria-valuemax={items.length} aria-valuenow={done}>
        <span style={{ width: (100 * done) / items.length + "%" }} />
      </div>
    );
  }
  return (
    <div className="dc-progress" aria-hidden="true">
      {items.map((x) => (
        <span key={x.key} className={"dc-seg" + (x.done ? " dc-seg-done" : "") + (x.key === current ? " dc-seg-now" : "")} data-family={x.family} title={FAMILY_WORDS[x.family]} />
      ))}
    </div>
  );
}

/** "Restarting api…, your note goes in when it's ready" — one line per
 * session coming back with words waiting for it. */
function RevivingLines({ items }: { items: Reviving[] }) {
  if (!items.length) return null;
  return (
    <ul className="dc-reviving" aria-live="polite">
      {items.map((r) => (
        <li key={r.title}>
          <span className="dc-spin" aria-hidden="true" />
          <span className="dc-dot" style={{ background: chainColor(r.title) }} aria-hidden="true" />
          {revivingLine(windowName(r.title), r.how, r.queued)}
        </li>
      ))}
    </ul>
  );
}

// --- The card ---------------------------------------------------------------------

interface CardProps {
  card: DecisionCard;
  face: CardFace;
  instances: readonly Instance[];
  now: number;
  exit: Dir | null;
  /** Why its last answer was not sent ("" = nothing to say). */
  returned: string;
  shake: number;
  /** Every fold open (E). */
  details: boolean;
  onDetails(): void;
  /** The note form is open, for this button (null: the card's own words). */
  steering: boolean;
  note: FaceButton | null;
  steerText: string;
  onSteerText(t: string): void;
  onSteerClose(): void;
  onSteerSend(): void;
  /** A button waiting for its second press ("Merge it now?"). */
  confirming: FaceButton | null;
  onConfirm(go: boolean): void;
  /** Press a button or a row of the face. */
  onPress(b: FaceButton | FaceRow): void;
  onLater(): void;
  onOpen(): void;
}

/** One fold of the card: its title, the counts beside it, its body. */
interface Fold {
  id: string;
  title: string;
  counts?: ReactNode;
  body: ReactNode;
}

/** The one card shape (lib/cardFace): head, the headline once, the one thing
 * to look at, the folds (all closed), then No and Yes — or a choice's
 * answers as rows — each saying what it will do. */
function DecisionCardView(p: CardProps) {
  const { card, face } = p;
  const noteRef = useRef<HTMLTextAreaElement>(null);
  const shakeAt = useRef(p.shake);
  const [shaking, setShaking] = useState(false);
  const [fold, setFold] = useState("");
  const [menu, setMenu] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  // The ⋯ menu closes like any menu: a press outside it, Escape, another
  // card coming up, or the card going into another mode (the note box).
  useEffect(() => {
    if (!menu) return;
    const out = (e: PointerEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) setMenu(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation(); // the menu's Escape, not the deck's
      setMenu(false);
    };
    document.addEventListener("pointerdown", out, true);
    document.addEventListener("keydown", esc, true);
    return () => {
      document.removeEventListener("pointerdown", out, true);
      document.removeEventListener("keydown", esc, true);
    };
  }, [menu]);
  useEffect(() => setMenu(false), [card.key]);
  useEffect(() => {
    if (p.shake === shakeAt.current) return;
    shakeAt.current = p.shake;
    setShaking(true);
    const t = window.setTimeout(() => setShaking(false), 320);
    return () => clearTimeout(t);
  }, [p.shake]);
  useEffect(() => {
    if (p.steering) noteRef.current?.focus();
  }, [p.steering]);

  const presence = card.presence || "up";
  const ago = agoWords(card.since, p.now);
  // The agent's own question, whole, under the headline — never in a fold.
  // (A permission prompt's bare "Do you want to proceed?" adds nothing.)
  const asked = (card.prep.question || "").trim();
  const question =
    card.kind === "question" || (card.kind === "permission" && asked && !/^(do you want to|would you like to) proceed\??$/i.test(asked)) ? asked : "";
  const checks = card.prep.checks || [];
  const pass = checks.filter((c) => c.result === "pass").length;
  const fail = checks.filter((c) => c.result === "fail").length;
  const d = card.prep.diff;
  const folds: Fold[] = [];
  if (checks.length || (card.prep.claims || []).length)
    folds.push({
      id: "did",
      title: "What it did",
      counts: checks.length ? (
        <>
          {pass > 0 && <span className="dc-fold-ok">
              {pass}
              <Icon name="check" size={12} label="passed" />
            </span>}
          {fail > 0 && <span className="dc-fold-bad">
              {fail}
              <Icon name="st-failed" size={12} label="failed" />
            </span>}
        </>
      ) : undefined,
      body: checks.length ? (
        <ul className="dc-checks" aria-label="What it says it did">
          {checks.map((c, i) => (
            <li key={i} data-result={c.result}>
              <CheckMark result={c.result} />
              <span>{c.text}</span>
            </li>
          ))}
        </ul>
      ) : (
        <ul className="dc-claims">
          {(card.prep.claims || []).map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      ),
    });
  if (d)
    folds.push({
      id: "files",
      title: "Files",
      counts: (
        <>
          {d.files} · <span className="dc-add">+{d.add}</span> <span className="dc-del">−{d.del}</span>
        </>
      ),
      body: <DiffSummary card={card} />,
    });
  if (card.prep.steps && card.prep.steps.length > 0)
    folds.push({
      id: "check",
      title: "How to check",
      body: (
        <ol className="dc-steps">
          {card.prep.steps.map((s, i) => (
            <li key={i}>
              {s.text}
              {s.expect && <span className="dc-muted"> — expect: {s.expect}</span>}
            </li>
          ))}
        </ol>
      ),
    });
  if (card.prep.plan && card.prep.plan.length > 0)
    folds.push({
      id: "plan",
      title: "The plan",
      body: (
        <ol className="dc-plan">
          {card.prep.plan.slice(0, 12).map((x, i) => (
            <li key={i}>
              <span className="dc-plan-n">{i + 1}</span>
              <span>
                {x.title}
                {x.paths.length > 0 && <span className="dc-muted"> — {x.paths.slice(0, 3).join(", ")}</span>}
              </span>
            </li>
          ))}
        </ol>
      ),
    });
  folds.push({ id: "details", title: "Details", body: <CardDetails card={card} /> });
  const isOpen = (id: string) => p.details || fold === id;

  const button = (b: FaceButton, yes: boolean) => (
    <button
      type="button"
      className={yes ? btnClass("primary") + " dc-btn dc-yes dc-approve" : btnClass("secondary") + " dc-btn dc-no"}
      disabled={!!b.off}
      aria-disabled={b.off ? true : undefined}
      title={b.off || b.effect}
      data-key={b.key || undefined}
      onClick={() => p.onPress(b)}
    >
      <span className="dc-btn-top">
        {!yes && b.note && <NoteIcon />}
        <span className="dc-btn-label">{b.label}</span>
        {b.key ? <kbd>{b.key}</kbd> : b.outward && yes ? <span className="dc-btn-click">click</span> : null}
      </span>
      <span className="dc-btn-effect">{b.off || b.effect}</span>
    </button>
  );

  return (
    <article
      className={"dc-card" + (p.exit ? " dc-exit-" + p.exit : "") + (shaking ? " dc-shake" : "")}
      data-kind={card.kind}
      data-tone={face.tone}
      data-presence={presence}
      data-key={card.key}
      aria-label={(card.title ? windowName(card.title) + ": " : "") + face.headline}
    >
      <header className="dc-head-row">
        <button type="button" className="dc-session" title={card.title ? "Open " + windowName(card.title) + " (O)" : ""} onClick={p.onOpen} disabled={(!card.title && !card.todo) || presence === "gone"}>
          {card.todo ? "Your list" : card.title ? windowName(card.title) : card.group ? card.group.titles.length + " agents" : card.kind === "unattended" ? "No session" : "Team run"}
        </button>
        {ago && (
          <span className="dc-ago" title={card.since ? new Date(card.since * 1000).toLocaleString() : ""}>
            · {ago}
          </span>
        )}
        <span className="dc-sp" />
        {face.extras.length > 0 && (
          <div className="dc-more-wrap" ref={menuRef}>
            <button type="button" className={btnClass("ghost") + " dc-more-btn"} aria-label="More answers" aria-haspopup="menu" aria-expanded={menu} title="More answers" onClick={() => setMenu((v) => !v)}>
              <Icon name="more" size={14} />
            </button>
            {menu && (
              <div className="dc-more-pop" role="menu" aria-label="More answers">
                {face.extras.map((b, i) => (
                  <button
                    key={i}
                    type="button"
                    role="menuitem"
                    className="dc-more-item"
                    disabled={!!b.off}
                    onClick={() => {
                      setMenu(false);
                      p.onPress(b);
                    }}
                  >
                    <span className="dc-more-label">
                      {b.label}
                      {b.key && <kbd>{b.key}</kbd>}
                    </span>
                    {b.effect && <span className="dc-more-effect">{b.effect}</span>}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </header>

      {p.returned && (
        <p className="dc-returned" role="alert">
          <b>Not sent.</b> {p.returned}
        </p>
      )}
      {presence !== "up" && card.kind !== "agent_stopped" && <PresenceBanner card={card} />}

      <h2 className="dc-want">{face.headline}</h2>
      {question && question !== face.headline && <p className="dc-question">{question}</p>}
      {card.failure ? (
        // A run that started by itself: MindFlock's words, not the agent's —
        // why, the stop, when, the fix and what trying again does.
        <FailureFacts failure={card.failure} />
      ) : (
        card.reason && card.reason !== face.headline && card.reason !== face.lookAt?.text && card.kind !== "question" && (
          <p className="dc-reason">{card.group ? namesLine(card.group.titles.map((t) => windowName(t))) : card.reason}</p>
        )
      )}

      {face.lookAt && (
        <div className={"dc-look" + (face.lookAt.code ? " dc-look-code" : "")}>
          <LookIcon />
          <span className="dc-look-label">Look at:</span>
          {face.lookAt.code ? <CommandBlock command={face.lookAt.text} /> : <span className="dc-look-text">{face.lookAt.text}</span>}
          {card.hasDiff && !face.lookAt.code && (
            <button type="button" className="dc-look-open linklike" onClick={() => p.onPress({ label: "Open the diff", effect: "", key: "D", run: { do: "diff" } })}>
              Open <Icon name="external" size={12} />
            </button>
          )}
        </div>
      )}

      <div className="dc-folds" role="group" aria-label="More about it">
        {folds.map((f) => (
          <button key={f.id} type="button" className={"dc-fold" + (isOpen(f.id) ? " is-open" : "")} aria-expanded={isOpen(f.id)} onClick={() => setFold((v) => (v === f.id ? "" : f.id))}>
            <span className="dc-fold-mark" aria-hidden="true">
              ›
            </span>
            {f.title}
            {f.counts && <span className="dc-fold-counts">{f.counts}</span>}
          </button>
        ))}
      </div>
      {folds
        .filter((f) => isOpen(f.id))
        .map((f) => (
          <div key={f.id} className="dc-fold-body" data-fold={f.id}>
            {p.details && <div className="dc-label">{f.title}</div>}
            {f.body}
          </div>
        ))}

      {p.steering ? (
        <form
          className="dc-note"
          onSubmit={(e) => {
            e.preventDefault();
            p.onSteerSend();
          }}
        >
          <label className="dc-note-ask" htmlFor="dc-note-box">
            {p.note?.note?.ask || card.steer.placeholder || "Tell it what to do"}
          </label>
          <textarea
            id="dc-note-box"
            ref={noteRef}
            rows={3}
            value={p.steerText}
            onChange={(e) => p.onSteerText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                p.onSteerClose();
              } else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                p.onSteerSend();
              }
            }}
          />
          <div className="dc-note-row">
            <span className="dc-note-keys">Enter sends · Shift+Enter new line · Esc cancels</span>
            <span className="dc-sp" />
            <button type="button" className={btnClass("ghost")} onClick={p.onSteerClose}>
              Cancel
            </button>
            <button type="submit" className={btnClass("primary")} disabled={!p.steerText.trim()} title={p.steerText.trim() ? "" : "Say why first: a few words are enough"}>
              {p.note?.note?.send || (card.steer.op?.op === "fresh" ? "Start" : "Send")}
            </button>
          </div>
          {presence !== "up" && card.steer.why && <p className="dc-steer-hint">{card.steer.why}</p>}
        </form>
      ) : p.confirming ? (
        <div className="dc-confirm" role="alertdialog" aria-label={p.confirming.confirm?.ask}>
          <p className="dc-confirm-ask">{p.confirming.confirm?.ask}</p>
          <div className="dc-note-row">
            <span className="dc-sp" />
            <button type="button" className={btnClass("secondary")} onClick={() => p.onConfirm(false)}>
              Keep it <kbd>N</kbd>
            </button>
            <button type="button" className={btnClass("primary") + " dc-confirm-go"} onClick={() => p.onConfirm(true)}>
              {p.confirming.confirm?.go}
            </button>
          </div>
        </div>
      ) : face.rows.length > 0 ? (
        <div className="dc-rows" role="group" aria-label="Its answers">
          {face.rows.map((r, i) => (
            <button key={r.key} type="button" className={"dc-row" + (i === 0 ? " dc-row-first" : "")} title={r.desc || r.label} data-key={r.key} onClick={() => p.onPress(r)}>
              <kbd>{r.key}</kbd>
              <span className="dc-row-text">
                <span className="dc-row-label">{r.label}</span>
                {r.desc && <span className="dc-row-desc">{r.desc}</span>}
              </span>
            </button>
          ))}
          {face.more && (
            <button type="button" className="dc-row dc-row-more" onClick={() => p.onPress({ label: "More", effect: "", key: "", run: { do: "popup" } })}>
              <span className="dc-row-text">
                <span className="dc-row-label">More…</span>
                <span className="dc-row-desc">Every answer, in its own window</span>
              </span>
            </button>
          )}
        </div>
      ) : (
        <div className="dc-actions">
          {face.quiet.map((b, i) => (
            <button key={i} type="button" className={btnClass("ghost") + " dc-quiet"} disabled={!!b.off} title={b.effect} data-key={b.key || undefined} onClick={() => p.onPress(b)}>
              {b.label}
              {b.key && <kbd>{b.key}</kbd>}
            </button>
          ))}
          {face.quiet.length > 0 && <span className="dc-sp" />}
          {face.no && button(face.no, false)}
          {face.yes && button(face.yes, true)}
        </div>
      )}
    </article>
  );
}

/** The pencil on a No that asks for a note. */
function NoteIcon() {
  return (
    <svg className="dc-pencil" width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M13.6 3.6 16.4 6.4 7 15.8l-3.6.8.8-3.6z" />
      <path d="m11.8 5.4 2.8 2.8" />
    </svg>
  );
}

/** The eye of the "Look at" line. */
function LookIcon() {
  return (
    <svg className="dc-eye" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M1.8 10S4.8 4.5 10 4.5 18.2 10 18.2 10 15.2 15.5 10 15.5 1.8 10 1.8 10z" />
      <circle cx="10" cy="10" r="2.4" />
    </svg>
  );
}

const REVIVE_VERB: Record<string, string> = { Restart: "restarts", Resume: "resumes", Start: "starts", Reopen: "reopens", Wake: "wakes" };

/** What a card says when its session isn't up, and the way on. */
function PresenceBanner({ card }: { card: DecisionCard }) {
  const name = card.title ? windowName(card.title) : "";
  const presence = card.presence || "up";
  const verb = card.where?.revive || "Restart";
  if (presence === "down" || presence === "closed") {
    return (
      <p className="dc-banner" data-presence={presence}>
        <b>
          {name} {presence === "closed" ? "was closed" : "is " + (card.where?.state || "offline")}.
        </b>{" "}
        A note {REVIVE_VERB[verb] || "restarts"} it and goes in when it's ready.
      </p>
    );
  }
  if (presence === "away") {
    const dev = card.device || "the other device";
    return (
      <p className="dc-banner" data-presence="away">
        <b>{dev} isn't answering.</b>{" "}
        <a href={devicePageUrl(dev)} target="_blank" rel="noreferrer">
          Open it on {dev}
        </a>{" "}
        to answer it there.
      </p>
    );
  }
  return (
    <p className="dc-banner" data-presence="gone">
      <b>
        {name} is gone{card.where?.state === "deleted" ? " — it was deleted" : card.where?.state === "its folder is gone" ? " — its folder was deleted" : ""}.
      </b>
    </p>
  );
}

/** Another device's MindFlock, at the port every install serves on. */
function devicePageUrl(device: string): string {
  return "http://" + encodeURIComponent(device) + ":8765/#decisions";
}

/** The command it wants to run, lightly tinted: program, flags, strings,
 * operators. The text is the command exactly (copy gets what runs). */
function CommandBlock({ command }: { command: string }) {
  const toks = useMemo(() => shellTokens(command), [command]);
  return (
    <pre className="dc-command" title="The command it wants to run">
      <span className="dc-prompt" aria-hidden="true">
        $
      </span>
      <code>
        {toks.map((t, i) =>
          t.k === "space" || t.k === "text" ? (
            t.t
          ) : (
            <span key={i} className={"sh-" + t.k}>
              {t.t}
            </span>
          )
        )}
      </code>
    </pre>
  );
}

function CheckMark({ result }: { result: "pass" | "fail" | "none" }) {
  return (
    <svg className="dc-checkmark" data-result={result} width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-label={result === "pass" ? "Checked" : result === "fail" ? "Failed" : "Not checked yet"}>
      <circle cx="8" cy="8" r="6.3" />
      {result === "pass" && <path d="m5.2 8.2 1.9 1.9 3.7-4" />}
      {result === "fail" && <path d="m5.8 5.8 4.4 4.4m0-4.4-4.4 4.4" />}
    </svg>
  );
}

/** The changed files of the top card's session, read once per session and
 * diff size (GET /diff, the Details' own read): the most changed first. */
const FILES_CACHE = new Map<string, Array<{ path: string; add: number; del: number }>>();
/** File lists kept for cards on screen and lately seen. */
export const FILES_CACHE_MAX = 64;
function useTopFiles(card: DecisionCard) {
  const d = card.prep.diff;
  const key = card.hasDiff && d && card.presence !== "gone" ? card.title + "@" + d.files + ":" + d.add + ":" + d.del : "";
  const [files, setFiles] = useState(() => (key ? FILES_CACHE.get(key) || null : null));
  useEffect(() => {
    if (!key) return;
    if (FILES_CACHE.has(key)) return setFiles(FILES_CACHE.get(key)!);
    let live = true;
    api<{ content?: string }>("/api/instances/" + encodeURIComponent(card.title) + "/diff").then(
      (r) => {
        const f = diffFiles(String(r?.content || ""));
        setCapped(FILES_CACHE, key, f, FILES_CACHE_MAX);
        if (live) setFiles(f);
      },
      () => undefined
    );
    return () => {
      live = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return files;
}

/** "3 files +120 −8" with a green/red bar, and the files it touched most. */
function DiffSummary({ card }: { card: DecisionCard }) {
  const d = card.prep.diff!;
  const files = useTopFiles(card);
  const total = d.add + d.del;
  const addPct = total ? Math.max(d.add ? 4 : 0, Math.round((100 * d.add) / total)) : 0;
  return (
    <div className="dc-diffsum">
      <div className="dc-diffline">
        <span className="dc-label">Changes</span>
        <span className="dc-diffbar" aria-hidden="true">
          <span className="dc-diffbar-add" style={{ width: addPct + "%" }} />
          <span className="dc-diffbar-del" style={{ width: (total ? 100 - addPct : 0) + "%" }} />
        </span>
        <span className="dc-diffwords" title={diffWords(d)}>
          {d.files} {d.files === 1 ? "file" : "files"} <span className="dc-add">+{d.add}</span> <span className="dc-del">−{d.del}</span>
        </span>
      </div>
      {files && files.length > 0 && (
        <ul className="dc-files">
          {files.slice(0, 3).map((f) => (
            <li key={f.path}>
              <code title={f.path}>{f.path}</code>
              <span className="dc-add">+{f.add}</span>
              <span className="dc-del">−{f.del}</span>
            </li>
          ))}
          {files.length > 3 && <li className="dc-muted">and {files.length - 3} more</li>}
        </ul>
      )}
    </div>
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

/** The app's own birds (the /bird.png raven the rail's flock flies, as a
 * mask over each species' colour), in a loose V heading off: nothing waits,
 * the flock is out working. Still under prefers-reduced-motion. */
const FLOCK_V: ReadonlyArray<{ x: number; y: number; s: number; d: number }> = [
  { x: 50, y: 20, s: 1, d: 0 },
  { x: 33, y: 38, s: 0.78, d: 0.35 },
  { x: 67, y: 36, s: 0.82, d: 0.6 },
  { x: 18, y: 56, s: 0.62, d: 0.9 },
  { x: 83, y: 54, s: 0.6, d: 0.2 },
  { x: 6, y: 74, s: 0.46, d: 0.75 },
];
function FlockArt() {
  return (
    <div className="dc-flock" aria-hidden="true">
      {FLOCK_V.map((b, i) => (
        <span
          key={i}
          className="dc-bird"
          data-species={i % 6}
          style={{ left: b.x + "%", top: b.y + "%", ["--dc-bird-s" as string]: String(b.s), animationDelay: -b.d + "s" }}
        />
      ))}
    </div>
  );
}

/** Nothing waits: say so, and what the agents are doing meanwhile. */
function EmptyDeck({ instances }: { instances: readonly Instance[] }) {
  const working = instances.filter((i) => i.activity === "working" && !i.hidden_by && !i.workspace_missing);
  return (
    <div className="dc-empty">
      <FlockArt />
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
