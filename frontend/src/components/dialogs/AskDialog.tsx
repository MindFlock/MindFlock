/** "A session is asking you something" — the pop-up in the middle of the
 * screen (lib/ask.ts holds the rules; this is the surface).
 *
 * It NEVER opens by itself (SPEC §6.6.1, OD-83): an ask from a session you
 * can't see is the corner card (components/decisions/CornerCard), which
 * takes no focus; one on screen asks in its own pane. This pop-up opens
 * when you ask for it — a Reply in the bell, a toast or a notification
 * (`openAsk`) or Choose… on a choice card in Needs you (`openAskFromStack`)
 * — and is armed from the start. Alt+A never opens it (SPEC §14.2). Several
 * asking: ONE pop-up, "1 of N", oldest first (`cardQueue`: the dialogs, and
 * a question you opened). No answer is taken for ANSWER_GUARD_MS after a
 * card appears or changes, by key or by click (lib/askGuard).
 *
 * What it shows, per ask:
 *  - a parsed dialog: its question, its command and its own options — the
 *    AnswerStrip's machinery (`useAnswerStrip`: the fresh-read rule, the 409
 *    re-read, the answered latch), 1–9 and Y / N / A pick, Enter presses the
 *    highlighted option ("Always" is never the highlighted one);
 *  - Claude's question prompt (kind "select", lib/askSelect): its tabs, the
 *    question, then the options with their descriptions — one press picks
 *    and moves on; a multi-select ticks boxes and Next sends them; "Type
 *    something" / "Chat about this" open a field; the review lists the
 *    answers with Submit. Each step is read again and shown in place: the
 *    pop-up stays open on the session while the dialog id changes step by
 *    step (`selectFlows`);
 *  - an unparsed dialog: its question and "Open the pane ↗" — there is
 *    nothing it can safely press;
 *  - a question in plain words: an answer box (Enter sends with /send
 *    {text, dialog_safe: true}; Shift+Enter is a new line) and "Open the pane ↗".
 * Esc (and the ×) closes the pop-up and nothing else: the ask stays as it
 * was, nothing opens next (newcomer judge 5, finding 4). "Later" (its button,
 * or J) puts it off and goes on to the next ask: a question is dismissed on
 * the server, a dialog snoozed here until its id changes. Once the server took an answer it
 * steps to the next one still asking, or closes — at once, not when the
 * session's row catches up: a dialog's press or a typed reply as soon as the
 * POST succeeds; Claude's question prompt once its LAST answer went through
 * (`selectFinal`; the steps before it stay in place). The row still saying
 * it asks for a few seconds does not bring it back (`ANSWERED_QUIET_MS`); a
 * new question from the session does. A failed answer stays, with why.
 *
 * The mic (lib/askVoice): its button — and the Talk hotkey, and the top-bar
 * mic — listen for THIS session's answer while the pop-up is up; with "Read
 * replies aloud" on, the pop-up reads the ask out and listens on its own.
 * A hand on the card (`byHand`) stops that: the ask's read-out and its
 * hands-free listen end, and a step that comes up within HAND_QUIET_MS of a
 * hand is not read out. */

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { Dialog, DialogOption } from "../../api/types";
import { ApiError } from "../../api/client";
import { refreshInstances, useInstances, type EventEnvelope } from "../../state/queries";
import { useOutbox } from "../../state/runs";
import { useUi } from "../../state/store";
import { Dialog as UiDialog } from "../ui/Dialog";
import { MicGlyph, talkHotkey } from "../TopBarMic";
import { optionLabel, pairWords, primaryIndex, questionText, retryWords, useAnswerStrip, yesNoPair } from "../AnswerStrip";
import { btnClass } from "../ui/Button";
import { Kbd } from "../ui/Kbd";
import { useCardWordSet } from "../../lib/cardWords";

const cleanLabel = (label: string) => String(label || "").replace(/\s*\(esc\)\s*$/i, "").trim();
import {
  askKindLabel,
  askMemory,
  askQueue,
  cardQueue,
  dismissQuestion,
  nextAfter,
  sendAnswer,
  stackAsk,
  stepAsk,
  type AskItem,
  type EventAsk,
} from "../../lib/ask";
import { askMic, askVoice, clearAskVoice, getMicState, setAskVoice, subscribeMicState, type AskVoice } from "../../lib/askVoice";
import { answerHint, dialogChoices, sayOnSend, TALK_EVENT } from "../../lib/voiceDesktop";
import {
  answerSelect,
  fieldPhrase,
  isBox,
  isSelect,
  selectFlows,
  selectKey,
  selectStage,
  SELECT_POLL_MS,
  takesWords,
  type SelectAct,
  type SelectFlow,
} from "../../lib/askSelect";
import { fetchDialog } from "../../lib/flockActions";
import { meterRef } from "../../lib/voiceMic";
import { forceActivity } from "../../lib/sessionState";
import { selectSession } from "../../lib/sessionActions";
import { slotNumber, windowName } from "../../lib/windowName";
import { errMsg } from "../../lib/format";
import { ARM_HINT, askArm, isGoToAsk } from "../../lib/askGuard";
import { dialogFace, nextShowing, NOTHING_SHOWN, pressVerdict, signChange, type AskFace, type Showing } from "../../lib/deckHold";
import { useFromPaint } from "../../lib/fromPaint";
import { toast } from "../../lib/toast";
import { logAnswer } from "../../lib/answerLog";
import { runDecision } from "../../lib/decisionsRun";
import type { DecisionCard } from "../../lib/decisions";
import { NoteForm } from "../decisions/NoteForm";
import "./AskDialog.css";
import { Icon } from "../../icons";

/** The option a letter picks: Y yes, N no, A always (else null). */
export function letterOption(options: DialogOption[], key: string): DialogOption | null {
  const k = key.toLowerCase();
  const kind = k === "y" ? "yes" : k === "n" ? "no" : k === "a" ? "always" : "";
  return (kind && options.find((o) => o.kind === kind)) || null;
}

/** What a key does in the pop-up showing `d` (pure, for the tests): the
 * option key to press, or null. Digits pick by the option's own key; Y/N/A by
 * kind. Never with a modifier, never while a text box has the keyboard. */
export function askKeyPick(d: Dialog | null, e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey">, typing: boolean): string | null {
  if (!d || !d.parsed || typing || e.ctrlKey || e.metaKey || e.altKey) return null;
  if (/^[1-9]$/.test(e.key)) return d.options.some((o) => o.key === e.key) ? e.key : null;
  return letterOption(d.options, e.key)?.key ?? null;
}

/** What the pop-up shows, as the guard compares it (lib/deckHold
 * `sameAsk`): the prompt, or the question asked in words; null while the
 * prompt is still being read (nothing to press). */
export function popupFace(title: string, item: { key: string; text?: string }, d: Dialog | null | undefined, isDialog: boolean): AskFace | null {
  if (d) return dialogFace(title, d);
  if (isDialog) return null;
  return { key: item.key, title, kind: "question", want: item.text || "" };
}

/** What an answer to Claude's question prompt said, for Your answers: the
 * option picked, the words typed, or the ticked options a Next commits ("" for
 * a step that answers nothing: back, cancel). Pure. */
export function selectSaid(f: Pick<SelectFlow, "dialog" | "checked">, a: SelectAct): string {
  const label = (key: string) => cleanLabel(f.dialog.options.find((o) => o.key === key)?.label || key);
  if (a.type === "pick") return label(a.key);
  if (a.type === "text" || a.type === "chat") return a.text.trim();
  if (a.type === "next")
    return Object.keys(f.checked || {})
      .filter((k) => f.checked[k])
      .map(label)
      .join(", ");
  return "";
}

/** Does this pair's No ask why first? A No that sends words to the agent
 * ends in "…" in every word set ("No thanks…"), as on the card, the tile
 * and the phone; a folder-trust gate's or a plan's No presses alone. Pure. */
export function noAsksWhy(words: { no: string } | null | undefined): boolean {
  return !!words && /…$/.test(words.no);
}

/** The caption line for a failed /send of an answer. */
export function sendFailure(err: unknown, name: string): { line: string; inDialog: boolean } {
  const body = (err instanceof ApiError ? err.body : (err as { body?: unknown })?.body) as
    | { in_dialog?: boolean; waking?: boolean; paused?: boolean }
    | null
    | undefined;
  const status = (err as { status?: number })?.status;
  if (status === 409 && body?.in_dialog) return { line: name + " is showing a dialog now — answer that first", inDialog: true };
  if (status === 409 && body?.waking) return { line: name + " is waking up — send it again in a moment", inDialog: false };
  if (status === 409 && body?.paused) return { line: name + " is paused — resume it first", inDialog: false };
  return { line: "Couldn't send: " + errMsg(err), inDialog: false };
}

/** "[3] name" — the rail slot first, like every notification. */
function slotName(title: string): { slot: string; name: string } {
  return { slot: slotNumber(title), name: windowName(title) };
}

/** Read the ask out (with "Read replies aloud" on) once per ask. */
const readOut = new Set<string>();

/** A step that comes up this soon after a hand on the card is not read out:
 * a person clicking through is not narrated at; a voice-driven flow is. */
export const HAND_QUIET_MS = 3000;
/** When each session's card was last acted on by hand (ms). */
const handAt = new Map<string, number>();

/** Read this step out? Not within {@link HAND_QUIET_MS} of a hand on the card. */
export function narrate(lastHand: number | undefined, now: number): boolean {
  return !lastHand || now - lastHand >= HAND_QUIET_MS;
}

/** Keys that are no act on the card: moving focus, a lone modifier, a
 * shortcut (the Talk hotkey), and Escape (it closes the pop-up, which stops
 * the read-out anyway). */
export function handKey(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey">): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey) return false;
  return !["Tab", "Shift", "Control", "Alt", "Meta", "CapsLock", "Escape"].includes(e.key);
}

/** A press on the card that answers it by hand: an option, a box, a nav
 * button, a field — never the card's own mic (that is barge-in: the mic
 * stops the speech itself and listens). */
function handTarget(el: EventTarget | null): boolean {
  const t = el as Element | null;
  if (!t || typeof t.closest !== "function" || t.closest(".ask-voice")) return false;
  return !!t.closest("button, textarea, input, [role=checkbox]");
}

export function AskDialog() {
  const open = useUi((s) => s.openDialog === "ask");
  const target = useUi((s) => (s.openDialog === "ask" ? s.dialogTarget : null));
  // Opened by the Needs you stack (lib/ask openAskFromStack): that ask
  // alone, and back to the stack once it is answered or put away.
  const fromStack = useSyncExternalStore(stackAsk.subscribe, stackAsk.get, () => null);
  const overStack = open && !!target && fromStack?.title === target;
  const overStackRef = useRef(overStack);
  overStackRef.current = overStack;
  const { data: instances } = useInstances();
  const { data: outbox } = useOutbox();
  // Asks announced by events, before the rows poll shows them.
  const events = useRef<EventAsk[]>([]);
  const [tick, setTick] = useState(0);
  const bump = useCallback(() => setTick((n) => n + 1), []);
  useEffect(() => {
    let unsubs: Array<() => void> = [];
    let retry: ReturnType<typeof setTimeout> | undefined;
    const attach = () => {
      const ev = window.mindflock?.events;
      if (!ev) {
        retry = setTimeout(attach, 1000); // events.js not loaded yet
        return;
      }
      const replay = (env: EventEnvelope) => typeof ev.isReplay === "function" && ev.isReplay(env);
      unsubs = [
        ev.subscribe("session.question", (env) => {
          if (replay(env) || !env.session) return;
          const d = env.data || {};
          events.current = events.current.filter((e) => e.title !== env.session);
          events.current.push({
            title: env.session,
            kind: "question",
            text: String(d.text || ""),
            ts: Number(d.ts) || Number(env.ts) || 0,
            at: Date.now(),
          });
          bump();
        }),
        ev.subscribe("session.activity_changed", (env) => {
          if (env.new === "working") events.current = events.current.filter((e) => e.title !== env.session);
          bump();
        }),
      ];
    };
    attach();
    return () => {
      clearTimeout(retry);
      unsubs.forEach((u) => u());
    };
  }, [bump]);

  // `tick` re-reads the memory and the events (neither is React state).
  const all = useMemo(
    () => askQueue(instances || [], outbox?.groups?.waiting, events.current),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [instances, outbox, tick]
  );
  // A select flow's step posted or read: re-render (it holds the pop-up open).
  const targetFlow = useSyncExternalStore(selectFlows.subscribe, () => selectFlows.get(target || ""), () => null);
  // Not memoized: the memory changes outside React (a Reply forgets, an
  // answer remembers); the effects below key on `queueKey`.
  const queue = cardQueue(all, askMemory);
  const queueKey = queue.map((q) => q.title + "|" + q.key).join("\n");
  const queueRef = useRef(queue);
  queueRef.current = queue;
  useEffect(() => {
    const asking = new Set(all.map((i) => i.title));
    askMemory.prune(asking);
    selectFlows.prune(asking);
  }, [all]);

  // No opening by itself (SPEC §6.6.1): the corner card is that door.

  // --- armed or not (lib/askGuard) ------------------------------------------ //
  const armed = useSyncExternalStore(askArm.subscribe, askArm.get, () => true);
  // Closed: the next opener decides (by hand = armed).
  useEffect(() => {
    if (!open) askArm.set(true);
    // Closed some other way (another door, another dialog): the stack's
    // pop-up is over, its card stays.
    const a = stackAsk.get();
    if (!open && a) stackAsk.end(a.title, "closed");
  }, [open]);
  // Alt+A arms the pop-up that is up (SPEC §14.2: Alt+A goes to the corner
  // card, which takes the key itself). With neither, it opens nothing: the
  // pop-up came up as a modal with "Sure, just this once" under the
  // keyboard (round 8), and an ask never takes your typing (§6.6.1).
  // Window capture, so it works from a terminal too.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (!isGoToAsk(e) || useUi.getState().openDialog !== "ask" || askArm.get()) return;
      askArm.set(true);
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open]);

  // --- open: follow the queue ---------------------------------------------- //
  const shown = useRef<string[]>([]);
  // Between two steps of Claude's question prompt the rows may say it is
  // not asking for a moment: the flow keeps the pop-up on it.
  const flowing = !!target && selectFlows.active(target);
  const current = open && target ? queue.find((q) => q.title === target) || (flowing ? flowItem(target) : null) : null;
  if (current) shown.current = queue.map((q) => q.title);
  const currentKey = current?.key || "";
  const currentRef = useRef(current);
  currentRef.current = current;
  // Claude's question prompt: its LAST answer went through (`selectFinal`) —
  // answered now, not when the read after it or the row catches up; that
  // read carries on without the pop-up (a prompt still up comes back by its
  // row once ANSWERED_QUIET_MS is over).
  const sentFlow = open && !!target && !!targetFlow?.sent && !targetFlow.ended ? targetFlow : null;
  useEffect(() => {
    if (!target || !sentFlow) return;
    const id = sentFlow.dialog.id;
    askMemory.handle(currentRef.current || flowItem(target), "answered", id);
    bump();
  }, [target, sentFlow, bump]);
  useEffect(() => {
    if (!open || !target || currentKey) return;
    // Over the stack: never on to another session's ask — back to the stack
    // (answered elsewhere, or gone: the stack's own reading decides).
    if (overStackRef.current) {
      stackAsk.end(target, "answered");
      useUi.getState().closeDialog();
      return;
    }
    // Answered, put off, or answered elsewhere: the next one, or close.
    const next = nextAfter(queueRef.current, target, shown.current);
    if (next) useUi.getState().openDialogFor("ask", next);
    else useUi.getState().closeDialog();
  }, [open, target, currentKey, queueKey]);

  if (!open || !current) return null;

  // A flow between steps (not in the queue this render): no stepper.
  const at = queue.findIndex((q) => q.title === current.title);
  const done = (how: "answered" | "later" | "pane", dialogId?: string | null) => {
    askMemory.handle(current, how, dialogId);
    // Put off or taken to the pane: a question with choices lets go too
    // (its flow would otherwise hold the pop-up on it: lib/askSelect drop).
    if (how !== "answered") selectFlows.drop(current.title);
    bump();
    // Opened by the stack: it closes now and the stack carries on — on to
    // the next card after an answer, on the same card after Later.
    if (overStack) {
      stackAsk.end(current.title, how);
      useUi.getState().closeDialog();
    }
  };
  return (
    <UiDialog
      size="M"
      id="ask-dialog"
      className="ask-modal"
      title={windowName(current.title) + " is asking"}
      purpose="Answer here, or put it off with Later: the bell keeps it. Esc just closes this."
      // Opened by itself: focus stays where the person is typing.
      keepFocus={!armed}
      panelProps={{ "data-armed": armed ? "1" : "0" }}
      // A stray press beside the card never puts a question off.
      dirty
      onEscape={() => askMic()?.cancel() === true}
      // Esc and the × close it: the ask is not put off, nothing opens next.
      onCancel={() => closeAsk(current.title)}
    >
      <AskPanel
        key={current.title + "|" + current.key}
        item={current}
        index={overStack ? 0 : Math.max(0, at)}
        count={overStack || at < 0 ? 1 : queue.length}
        onStep={(delta) => {
          if (overStack) return; // the stack is the stepper
          const t = stepAsk(queue, current.title, delta);
          if (t) useUi.getState().openDialogFor("ask", t);
        }}
        onDone={done}
        laterRef={laterRef}
        armed={armed}
      />
    </UiDialog>
  );
}

/** A session walking through Claude's question prompt while its row is a
 * poll behind (see `selectFlows.active`). */
function flowItem(title: string): AskItem {
  const f = selectFlows.get(title);
  return { title, kind: "dialog", text: f?.dialog.question || "", ts: 0, dialogId: f?.dialog.id || null, key: "sel:" + title, parsed: true };
}

/** The panel's Later, for its J key. */
const laterRef: { current: (() => void) | null } = { current: null };

/** Esc or the ×: the pop-up closes and that is all. The ask is not marked
 * put off (no Later, no dismiss on the server) and no next ask opens; over
 * Needs you its card stays where it was. */
export function closeAsk(title: string): void {
  stackAsk.end(title, "closed");
  useUi.getState().closeDialog();
}

/** J (no modifier, not while typing in a field) is Later: put it off and go
 * on to the next ask. Never Esc, which only closes. */
export function laterKey(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">, typing: boolean): boolean {
  if (typing || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return false;
  return e.key === "j" || e.key === "J";
}

interface PanelProps {
  item: AskItem;
  index: number;
  count: number;
  onStep(delta: number): void;
  onDone(how: "answered" | "later" | "pane", dialogId?: string | null): void;
  laterRef: { current: (() => void) | null };
  /** False: it opened by itself and the person has not gone to it — no
   * focus is taken and no key answers (lib/askGuard). */
  armed: boolean;
}

function AskPanel({ item, index, count, onStep, onDone, laterRef, armed }: PanelProps) {
  const { title } = item;
  const { slot, name } = slotName(title);
  const isDialog = item.kind === "dialog";
  const strip = useAnswerStrip(title, isDialog, {
    from: "popup",
    activity: item.key,
    onAnswered: (_key, kind, answered) => {
      if (kind === "already") toast("Already answered — " + name);
      onDone("answered", answered?.id || strip.state.dialog?.id);
      if (kind === "no") {
        // "No…": the agent now wants to hear what to do instead — say it in
        // its pane (the keyboard goes there), with no pop-up in the way.
        selectSession(title);
        useUi.getState().closeDialog();
      }
    },
  });
  const stripD = isDialog ? strip.state.dialog : null;
  // Claude's question prompt: the flow (lib/askSelect) holds the step shown,
  // across re-mounts; the strip's read starts it or moves it on.
  const flow = useSyncExternalStore(
    selectFlows.subscribe,
    () => selectFlows.get(title),
    () => null
  );
  useEffect(() => {
    if (stripD && isSelect(stripD)) selectFlows.offer(title, stripD, strip.state.loadedAt || Date.now());
  }, [stripD, title, strip.state.loadedAt]);
  const sel = flow && flow.ended !== "handoff" ? flow : null;
  // A hand-off reads the strip again: until then its select read is stale.
  const handingOff = flow?.ended === "handoff" && isSelect(stripD);
  const d = sel ? sel.dialog : handingOff ? null : stripD;
  // Every dialog shown here (each step has its own id): a row a poll behind
  // still showing one of them after the answer does not bring the pop-up back.
  useEffect(() => askMemory.saw(title, d?.id), [title, d?.id]);
  const ended = flow?.ended || "";
  useEffect(() => {
    if (ended === "done") onDone("answered", selectFlows.get(title)?.dialog.id);
    else if (ended === "handoff") strip.reload(selectFlows.get(title)?.note || undefined);
    // Once per ending: `strip` and `onDone` are new every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ended, title]);
  // While a step is shown, read it again now and then (a voice answer, the
  // pane, a redraw moved it).
  const polling = !!flow && !flow.ended && !flow.busy;
  useEffect(() => {
    if (!polling) return;
    const ctl = new AbortController();
    const timer = window.setInterval(() => {
      const at = Date.now();
      fetchDialog(title, ctl.signal).then(
        (fresh) => !ctl.signal.aborted && selectFlows.polled(title, fresh, at),
        () => {}
      );
    }, SELECT_POLL_MS);
    return () => {
      ctl.abort();
      clearInterval(timer);
    };
  }, [polling, title]);
  /** A hand on the card: the voice stops reading this ask (and its
   * hands-free listen ends); the next step is read only if no hand came
   * within {@link HAND_QUIET_MS}. */
  const byHand = useCallback(() => {
    handAt.set(title, Date.now());
    askMic()?.quiet(title);
  }, [title]);
  const field = useRef<HTMLTextAreaElement | null>(null);
  const selField = useRef<HTMLTextAreaElement | null>(null);
  const [hasText, setHasText] = useState(false);
  const [sending, setSending] = useState(false);
  // The same latch for `send` itself: Enter and a spoken "over" reach it
  // without the button's disabled state.
  const sendingRef = useRef(false);
  const [note, setNote] = useState("");
  // "No thanks…" asks why first, with Cancel, as the card, the tile and the
  // phone do (judge 2, N6: here it sent No at once). Open: the box's words.
  const [whyNot, setWhyNot] = useState<string | null>(null);
  const whyNotRef = useRef(false);
  whyNotRef.current = whyNot !== null;
  const noFirstRef = useRef<string>("");

  const later = useCallback(() => {
    if (item.kind === "question") {
      dismissQuestion(title).catch((err) => toast("Couldn't put it off: " + errMsg(err)));
    }
    onDone("later", d?.id);
  }, [item.kind, title, onDone, d?.id]);
  laterRef.current = later;

  const openPane = () => {
    onDone("pane", d?.id);
    selectSession(title);
    useUi.getState().closeDialog();
  };

  /** Send the answer box (Enter, the Send button, a spoken "over"). */
  const send = useCallback(
    async (say = false): Promise<{ ok: boolean; line: string }> => {
      const text = (field.current?.value || "").trim();
      if (!text) return { ok: false, line: "Nothing to send yet" };
      if (sendingRef.current) return { ok: false, line: "Still sending" };
      sendingRef.current = true;
      setSending(true);
      setNote("");
      try {
        const r = await sendAnswer(title, text, say || sayOnSend(false));
        const line = (r?.queued ? "Queued for " : "Sent to ") + name + ".";
        toast(line);
        // Your answers lists every answer, a question's too (judge 2, N7).
        logAnswer({ title, want: item.text || "A question", answer: text, key: item.key, from: "popup" });
        onDone("answered");
        return { ok: true, line };
      } catch (err) {
        const f = sendFailure(err, name);
        setNote(f.line);
        if (f.inDialog) {
          // A dialog came up since: show THAT (the queue reads it as one).
          forceActivity(title, "clarify");
          void refreshInstances();
        }
        // Back in the box, so the answer can be fixed and sent again at once.
        field.current?.focus();
        return { ok: false, line: f.line };
      } finally {
        sendingRef.current = false;
        setSending(false);
      }
    },
    [title, name, onDone, item.text, item.key]
  );

  /** One answer to Claude's question prompt (lib/askSelect's sequences);
   * `say` for the words of "Chat about this" sent by voice. Written down
   * for Your answers once it went through (judge 2, N7: a choice answered
   * here was never listed). */
  const act = useCallback(
    async (a: SelectAct, say?: boolean) => {
      const before = selectFlows.get(title);
      await selectFlows.act(title, a, {
        answer: (keys, id, text, seq) => answerSelect(title, keys, id, text, seq),
        send: (text) => sendAnswer(title, text, say ?? sayOnSend(false)),
        fetch: () => fetchDialog(title),
        sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
      });
      const after = selectFlows.get(title);
      const said = before ? selectSaid(before, a) : "";
      if (!before || !said || /^Couldn't answer/.test(after?.note || "")) return;
      const step = before.dialog.step ?? 0;
      logAnswer({ title, want: questionText(before.dialog, "thread") || "A question", answer: said, key: "ask:" + title + ":" + (before.dialog.id || "") + ":" + step, from: "popup" });
    },
    [title]
  );
  /** The open field's words go: "Type something" or "Chat about this". */
  const sendField = useCallback(
    async (say?: boolean): Promise<{ ok: boolean; line: string }> => {
      const f = selectFlows.get(title);
      const opt = f?.dialog.options.find((o) => o.key === f.field);
      const text = (f?.text || "").trim();
      if (!f || !opt || !text) return { ok: false, line: "Nothing to send yet" };
      await act({ type: opt.kind === "chat" ? "chat" : "text", key: opt.key, text }, say);
      const after = selectFlows.get(title);
      if (after?.note && !after.ended) return { ok: false, line: after.note };
      return { ok: true, line: (opt.kind === "chat" ? "Sent to " : "Answered ") + name + "." };
    },
    [title, name, act]
  );

  // The mic answers THIS session while the panel is up.
  const hint = d?.parsed ? name + ": " + dialogChoices(d) : isDialog ? "Answer " + name + " on the screen" : answerHint(name);
  const sendRef = useRef(send);
  sendRef.current = sel?.field ? sendField : send;
  const hintRef = useRef(hint);
  hintRef.current = hint;
  useEffect(() => {
    const voice: AskVoice = {
      title,
      kind: isDialog ? "dialog" : "question",
      hint: () => hintRef.current,
      field: () => field.current || selField.current,
      submit: (say) => sendRef.current(say),
      // "Type something" / "Chat about this" said: open that field.
      phrase: (text) => {
        const want = fieldPhrase(text);
        const f = selectFlows.get(title);
        const opt = want && f && !f.ended ? f.dialog.options.find((o) => o.kind === want) : undefined;
        if (!opt) return false;
        selectFlows.openField(title, opt.key);
        return true;
      },
    };
    setAskVoice(voice);
    return () => {
      clearAskVoice(voice);
      // Stop listening for it only if the pop-up really moved on — a remount
      // (StrictMode's, or a re-key) registers the same session again at once.
      setTimeout(() => {
        if (askVoice()?.title !== title) askMic()?.stop(title);
      }, 0);
    };
  }, [title, isDialog]);

  // Read it out once (only with "Read replies aloud" on — the mic decides);
  // each step of Claude's question prompt once.
  const dialogReady = !!d && (sel ? !sel.busy : strip.state.phase === "ready");
  const readKey = sel && d ? "sel:" + title + "|" + (d.step ?? 0) + "|" + d.question : item.key;
  useEffect(() => {
    if (readOut.has(readKey)) return;
    if (!narrate(handAt.get(title), Date.now())) {
      // Clicked through by hand: this step is not read out (ever).
      if (item.kind === "question" || dialogReady) readOut.add(readKey);
      return;
    }
    if (item.kind === "dialog") {
      if (!dialogReady || !d) return;
      readOut.add(readKey);
      askMic()?.handsFree(title, { dialog: d });
    } else {
      readOut.add(item.key);
      askMic()?.handsFree(title, { question: item.text });
    }
    // d is read through dialogReady's render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [readKey, item.kind, dialogReady, title]);

  // The guard (lib/askGuard): when the card shown last appeared or changed.
  // No answer is taken for ANSWER_GUARD_MS after that, by key or by click.
  // The clock (lib/deckHold `nextShowing`) starts again only when what it
  // shows becomes ANOTHER question: a prompt redrawn or read is the same,
  // the next step of a walk the person answered here is no change under
  // their hand (quiet), anything else is (it says so).
  const showing = useRef<Showing>(NOTHING_SHOWN);
  const answeredHere = useRef<Set<string>>(new Set());
  showing.current = nextShowing(showing.current, popupFace(title, item, d, isDialog), { acted: (k) => answeredHere.current.has(k) });
  useFromPaint(showing);
  const armedRef = useRef(armed);
  armedRef.current = armed;
  /** Inside the guard nothing is taken, and the card says why. A press
   * that is taken marks what it answered as the person's doing. */
  const pastGuard = (): boolean => {
    if (pressVerdict(showing.current) !== "take") {
      signChange(document.getElementById("ask-dialog"), showing.current);
      return false;
    }
    if (showing.current.face) answeredHere.current.add(showing.current.face.key);
    return true;
  };
  /** A click on an answer: refused inside the guard, and — from the
   * keyboard (Enter / Space on a focused button) — while not armed. */
  const mayAnswer = (e?: { detail?: number }): boolean => {
    if (!(armedRef.current || !e || e.detail !== 0)) return false;
    return pastGuard();
  };

  // Keys: 1–9 and Y / N / A pick an option — only once armed, and past the
  // guard (a key inside it is swallowed, not passed on).
  const pickRef = useRef(strip.pick);
  pickRef.current = strip.pick;
  useEffect(() => {
    if (!d?.parsed) return;
    const onKey = (e: KeyboardEvent) => {
      if (!armedRef.current) return;
      const el = document.activeElement;
      const typing = !!el && (el.tagName === "TEXTAREA" || el.tagName === "INPUT");
      if (isSelect(d)) {
        // Claude's question prompt: a digit presses, ticks, or opens a field.
        const k = selectKey(d, e, typing);
        if (!k) return;
        e.preventDefault();
        e.stopPropagation();
        if (!pastGuard()) return;
        byHand();
        if (k.type === "toggle") selectFlows.toggle(title, k.key);
        else if (k.type === "field") selectFlows.openField(title, k.key);
        else void act({ type: "pick", key: k.key });
        return;
      }
      if (whyNotRef.current) return; // the "Why not?" box is open: its own keys
      const key = askKeyPick(d, e, typing);
      if (!key) return;
      e.preventDefault();
      e.stopPropagation();
      if (!pastGuard()) return;
      byHand();
      if (key === noFirstRef.current) return setWhyNot("");
      pickRef.current(key);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [d, title, act, byHand]);

  // J is Later (Esc only closes): put it off and show the next ask. Only
  // once armed, never while typing in a field or the "Why not?" box.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!armedRef.current || whyNotRef.current || e.defaultPrevented) return;
      const el = document.activeElement;
      const typing = !!el && (el.tagName === "TEXTAREA" || el.tagName === "INPUT");
      if (!laterKey(e, typing)) return;
      e.preventDefault();
      e.stopPropagation();
      laterRef.current?.();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [laterRef]);

  // The keyboard lands on the highlighted option (never "Always"), or the
  // answer box.
  // Never while not armed: the keyboard stays where the person is typing.
  const primaryBtn = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (armed && d?.parsed) primaryBtn.current?.focus({ preventScroll: true });
  }, [armed, d?.id, d?.parsed]);
  useEffect(() => {
    if (armed && !isDialog) setTimeout(() => field.current?.focus({ preventScroll: true }), 0);
  }, [armed, isDialog]);
  // Armed after it came up (Alt+A, a click on the card's own ground): the
  // keyboard comes to the card even when it has no button to land on.
  const cardRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => {
      const el = cardRef.current;
      if (el && !el.closest(".ui-dlg")?.contains(document.activeElement)) el.focus({ preventScroll: true });
    }, 0);
    return () => clearTimeout(t);
  }, [armed]);
  // A select option's field opened (a click, its digit, the mic): type there.
  const openField = sel?.field || "";
  useEffect(() => {
    if (openField) setTimeout(() => selField.current?.focus({ preventScroll: true }), 0);
  }, [openField]);

  const kind = askKindLabel(item.kind, d);
  // Before the first read lands (the fetch starts after the first paint).
  const loading = isDialog && !d && (strip.state.phase !== "ready" || handingOff);
  const question = isDialog
    ? (d ? questionText(d, "thread") : "") || item.text
    : item.text || "It asked you a question in its reply";
  const busy = strip.state.phase === "sending" || strip.state.phase === "answered";
  const prim = d ? primaryIndex(d.options) : -1;
  const wordSet = useCardWordSet();
  const pair = d && !isSelect(d) ? yesNoPair(d) : null;
  const words = pair && d ? pairWords(d, wordSet) : null;
  const noFirst = !!pair && noAsksWhy(words);
  noFirstRef.current = noFirst && pair ? pair.no.key : "";
  /** "No…" with its why: the No key, a beat, then the words (the card's own
   * sequence, lib/decisionsRun `answer_then_send`). */
  const sendWhyNot = async () => {
    const text = (whyNot || "").trim();
    if (!text || !pair || !d || busy) return;
    let why = "";
    const ok = await runDecision({ title } as DecisionCard, { op: "answer_then_send", key: pair.no.key }, { text, dialog: d, onFail: (w) => (why = w) });
    if (!ok) return setNote(why || "Couldn't answer: the prompt did not take it");
    const word = (words?.no || "No").replace(/…$/, "");
    logAnswer({ title, want: d.command || d.question || "A prompt", answer: word, note: text, key: "ask:" + title + ":" + d.id, from: "popup" });
    toast(word + " — " + name + ", with your why");
    setWhyNot(null);
    onDone("answered", d.id);
  };

  return (
    <div
      ref={cardRef}
      tabIndex={-1}
      className="ask-card"
      data-ask={item.kind}
      data-title={title}
      data-armed={armed ? "1" : "0"}
      // Going to the card on purpose arms it: a click anywhere on it, or
      // focus moved into it (Tab).
      onPointerDownCapture={(e) => {
        askArm.set(true);
        if (handTarget(e.target)) byHand();
      }}
      onFocusCapture={() => askArm.set(true)}
      onClickCapture={(e) => {
        // An answer inside the guard, or Enter / Space before it is armed.
        const t = e.target as Element | null;
        if (!t?.closest?.("[data-key], #ask-select-submit, #ask-select-next, #ask-select-cancel, #ask-send, #ask-select-send")) return;
        if (mayAnswer(e)) return;
        e.preventDefault();
        e.stopPropagation();
      }}
      onKeyDownCapture={(e) => {
        if (handKey(e) && !(e.target as Element | null)?.closest?.(".ask-voice")) byHand();
      }}
    >
      <div className="ask-head">
        {/* No "Row 3" chip: the number changed card to card and meant
            nothing (judge 5 read a bare 3 twice, judge 6 "Row 3"); the title
            names the session, and its row in the sidebar is on hover. */}
        <span className="ask-kind" data-kind={kind.toLowerCase().replace(/\s+/g, "-")} title={slot ? name + " is row " + slot + " in the sidebar" : undefined}>
          {kind}
        </span>
        {count > 1 && (
          <span className="ask-step" aria-label={"Ask " + (index + 1) + " of " + count}>
            <button type="button" className="btn btn-ghost btn-sm" aria-label="Previous" title="Previous" onClick={() => onStep(-1)}>
              ‹
            </button>
            <span className="ask-step-n">
              {index + 1} of {count}
            </span>
            <button type="button" className="btn btn-ghost btn-sm" aria-label="Next" title="Next" onClick={() => onStep(1)}>
              ›
            </button>
          </span>
        )}
      </div>
      {d?.source && <div className="ask-source">Asked by the {d.source}</div>}

      {loading && <p className="ask-q muted">Reading the prompt…</p>}
      {question && !loading && (
        <p className="ask-q" id="ask-question">
          {question}
        </p>
      )}
      {d?.command && <pre className="ask-cmd">{d.command}</pre>}

      {sel && d && isSelect(d) && (
        <SelectView
          flow={sel.ended || sel.sent ? { ...sel, busy: true } : sel}
          primaryRef={primaryBtn}
          fieldRef={selField}
          onAct={(a) => void act(a)}
          onToggle={(k) => selectFlows.toggle(title, k)}
          onField={(k) => selectFlows.openField(title, k)}
          onText={(t) => selectFlows.setText(title, t)}
          onCloseField={() => selectFlows.closeField(title)}
          onSendField={() => void sendField()}
        />
      )}
      {d?.parsed && !isSelect(d) && pair && words && whyNot !== null && strip.state.phase !== "answered" && (
        <NoteForm
          id="ask-why-not"
          ask={"Why not? " + name + " reads this and carries on without it."}
          send="Send"
          text={whyNot}
          onText={setWhyNot}
          onSend={() => void sendWhyNot()}
          onCancel={() => {
            setWhyNot(null);
            setTimeout(() => primaryBtn.current?.focus({ preventScroll: true }), 0);
          }}
        />
      )}
      {d?.parsed && !isSelect(d) && pair && words && whyNot === null && strip.state.phase !== "answered" && (
        // A prompt with a plain Yes and a plain No: the card's two buttons,
        // No at the left, Yes at the right and the only filled one, each
        // with what it will do; its other answers as quiet rows under them.
        <div className="ask-pair-wrap" role="group" aria-label="Answers">
          <div className="ask-pair">
            <button
              type="button"
              className={btnClass("secondary") + " ask-pair-btn ask-pair-no" + (strip.state.picked === pair.no.key ? " picked" : "")}
              data-key={pair.no.key}
              data-kind="no"
              disabled={busy}
              title={"The prompt's “" + cleanLabel(pair.no.label) + "”"}
              onClick={() => (noFirst ? setWhyNot("") : strip.pick(pair.no.key))}
            >
              <span className="ask-pair-top">
                <span className="ask-pair-label">{words.no}</span>
                <kbd>N</kbd>
              </span>
              <span className="ask-pair-effect">{words.noDoes}</span>
            </button>
            <button
              ref={primaryBtn}
              type="button"
              className={btnClass("primary") + " ask-pair-btn ask-pair-yes" + (strip.state.picked === pair.yes.key ? " picked" : "")}
              data-key={pair.yes.key}
              data-kind="yes"
              disabled={busy}
              title={"The prompt's “" + cleanLabel(pair.yes.label) + "”"}
              onClick={() => strip.pick(pair.yes.key)}
            >
              <span className="ask-pair-top">
                <span className="ask-pair-label">{words.yes}</span>
                <kbd>Y</kbd>
              </span>
              <span className="ask-pair-effect">{words.yesDoes}</span>
            </button>
          </div>
          {pair.rest.map((o) => (
            <button
              key={o.key}
              type="button"
              className={"ask-opt ask-pair-rest" + (strip.state.picked === o.key ? " picked" : "")}
              data-key={o.key}
              data-kind={o.kind}
              disabled={busy}
              title={o.kind === "always" ? "It won't ask for this again" : "Press " + o.key + ": " + o.label}
              onClick={() => strip.pick(o.key)}
            >
              <span className="k">{o.kind === "always" ? "A" : o.key}</span>
              <span className="ask-opt-label">{cleanLabel(o.label)}</span>
            </button>
          ))}
          {strip.state.phase === "sending" && <span className="ask-state">sending…</span>}
        </div>
      )}
      {d?.parsed && !isSelect(d) && !(pair && words && strip.state.phase !== "answered") && (
        <div className="ask-opts" role="group" aria-label="Answers">
          {(strip.state.phase === "answered" ? d.options.filter((o) => o.key === strip.state.picked) : d.options).map((o, i) => (
            <button
              key={o.key}
              ref={i === prim ? primaryBtn : undefined}
              type="button"
              className={"ask-opt" + (i === prim ? " is-default" : "") + (strip.state.picked === o.key ? " picked" : "")}
              data-key={o.key}
              data-kind={o.kind}
              disabled={busy}
              title={"Press " + o.key + ": " + o.label}
              onClick={() => strip.pick(o.key)}
            >
              <span className="k">{o.key}</span>
              <span className="ask-opt-label">{optionLabel(o, "thread", d)}</span>
            </button>
          ))}
          {strip.state.phase === "sending" && <span className="ask-state">sending…</span>}
        </div>
      )}
      {isDialog && !d?.parsed && !loading && (
        <p className="ask-unparsed">This prompt needs the terminal — open the pane to answer it.</p>
      )}

      {!isDialog && (
        <textarea
          ref={field}
          id="ask-answer"
          className="ask-answer"
          rows={3}
          placeholder="Your answer…"
          aria-labelledby="ask-question"
          spellCheck
          // readOnly, not disabled: a disabled box drops focus to the page, and
          // after a failed send you would have to click back in.
          readOnly={sending}
          onInput={(e) => setHasText(!!e.currentTarget.value.trim())}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
            e.preventDefault();
            void send(false);
          }}
        />
      )}

      {(strip.state.note || note || sel?.note) && (
        <div className="ask-note" role="status">
          {note || sel?.note || strip.state.note}
          {!note && !sel?.note && strip.state.retry && strip.state.phase === "ready" && (
            <button type="button" className="linklike ask-retry" data-key={strip.state.retry.key} onClick={() => strip.pick(strip.state.retry!.key)}>
              {retryWords(strip.state.retry.label)}
            </button>
          )}
        </div>
      )}

      <AskMicRow title={title} />

      {!armed && (
        <div className="ask-arm" role="note">
          {ARM_HINT}
        </div>
      )}
      {/* The frame's footer: the keys, the quiet way out, Later, Send. */}
      <div className="ask-foot ui-dlg-foot">
        <span className="ask-keys">
          {d && isSelect(d)
            ? selectStage(d) === "multi" && /^submit$/i.test(String(d.button || "").trim())
              ? "1–9 ticks · Enter submits · J later · Esc closes"
              : SELECT_KEYS[selectStage(d)]
            : d?.parsed
              ? "1–9 or Y / N / A · Enter · J later · Esc closes"
              : !isDialog
                ? "Enter sends · Shift+Enter new line · Esc closes"
                : "J later · Esc closes"}
        </span>
        <button className="btn btn-ghost" type="button" id="ask-open" onClick={openPane}>
          Open the pane <Icon name="external" size={12} />
        </button>
        <button className="btn btn-secondary" type="button" id="ask-later" onClick={later} title="Put it off and show the next ask. The bell keeps it (J)">
          Later <Kbd>J</Kbd>
        </button>
        {!isDialog && (
          <button className="btn btn-primary" type="submit" id="ask-send" disabled={!hasText || sending} onClick={() => void send(false)}>
            {sending ? "Sending…" : "Send"}
          </button>
        )}
      </div>
    </div>
  );
}

/** The keys line under Claude's question prompt, by stage. */
export const SELECT_KEYS: Record<ReturnType<typeof selectStage>, string> = {
  single: "1–9 picks · J later · Esc closes",
  multi: "1–9 ticks · Enter next · J later · Esc closes",
  review: "Enter submits · J later · Esc closes",
};

export interface SelectViewProps {
  flow: Pick<SelectFlow, "dialog" | "checked" | "field" | "text" | "busy">;
  primaryRef?: { current: HTMLButtonElement | null };
  fieldRef?: { current: HTMLTextAreaElement | null };
  onAct(a: SelectAct): void;
  onToggle(key: string): void;
  onField(key: string): void;
  onText(text: string): void;
  onCloseField(): void;
  onSendField(): void;
}

/** The multi-select's primary, from the prompt's own button: "Next ›", or
 * "Submit" on the last question (no arrow: nothing comes after it). */
export function navLabel(button: string | null | undefined): string {
  const b = String(button || "").trim() || "Next";
  return /^submit$/i.test(b) ? b : b + " ›";
}

/** Claude's question prompt, one step: its tabs (done ✓, the shown one
 * lit, Submit last), the review's answers, the options with their
 * descriptions — a press (single), a box (multi), a field ("Type
 * something", "Chat about this") — then the nav row in the house
 * `.modal-actions` style: Back on the left, and the step's ONE primary on the
 * right — Next (or the prompt's own `button`, "Submit" on the last question)
 * for a multi-select, "Submit answers" beside a plain Cancel on the review
 * (a confirmation, not a list of options: no digit badges there, though 1 / 2
 * still press them) — with the small "Cancel the question" elsewhere. Pure:
 * the panel owns the flow. */
export function SelectView({ flow, primaryRef, fieldRef, onAct, onToggle, onField, onText, onCloseField, onSendField }: SelectViewProps) {
  const d = flow.dialog;
  const stage = selectStage(d);
  const steps = d.steps || [];
  const step = d.step ?? 0;
  const busy = flow.busy;
  const words = flow.field ? d.options.find((o) => o.key === flow.field) : undefined;
  // The review's two answers are its nav buttons; anything else it offers
  // stays an option.
  const submit = stage === "review" ? d.options.find((o) => o.kind === "yes") : undefined;
  const cancel = stage === "review" ? d.options.find((o) => o.kind === "no") : undefined;
  const opts = d.options.filter((o) => o !== submit && o !== cancel);
  // The one the keyboard lands on: Next (multi), Submit answers (review),
  // else the first option that is a press.
  const prim = stage === "single" ? opts.find((o) => !takesWords(o))?.key || "" : "";
  const label = (o: DialogOption) => (
    <span className="ask-opt-text">
      <span className="ask-opt-label">{o.label}</span>
      {o.desc && <span className="ask-opt-desc">{o.desc}</span>}
    </span>
  );
  return (
    <div className="ask-select" data-stage={stage} aria-busy={busy || undefined}>
      {steps.length > 1 && (
        <ol className="ask-tabs" aria-label="Questions">
          {steps.map((s, i) => (
            <li
              key={i}
              className={"ask-tab" + (i === step ? " active" : "") + (s.done ? " done" : "")}
              aria-current={i === step ? "step" : undefined}
            >
              {s.done && i !== step && <Icon name="check" size={12} />}
              {s.done && i !== step ? " " : ""}
              {s.label || (s.submit ? "Submit" : "Question " + (i + 1))}
            </li>
          ))}
        </ol>
      )}
      {stage === "review" && !!d.review?.length && (
        <dl className="ask-review">
          {d.review.map((r, i) => (
            <div key={i} style={{ display: "contents" }}>
              <dt>{r.question}</dt>
              <dd>{r.answer || "—"}</dd>
            </div>
          ))}
        </dl>
      )}
      {opts.length > 0 && (
        <div className="ask-opts" role="group" aria-label="Answers">
          {opts.map((o) => {
            const box = stage === "multi" && isBox(o) && !takesWords(o);
            const on = !!flow.checked[o.key];
            return (
              <button
                key={o.key}
                ref={o.key === prim ? primaryRef : undefined}
                type="button"
                role={box ? "checkbox" : undefined}
                aria-checked={box ? on : undefined}
                className={"ask-opt" + (o.key === prim ? " is-default" : "") + (flow.field === o.key ? " picked" : "")}
                data-key={o.key}
                data-kind={o.kind}
                disabled={busy}
                title={"Press " + o.key + ": " + o.label}
                onClick={() => (takesWords(o) ? onField(o.key) : box ? onToggle(o.key) : onAct({ type: "pick", key: o.key }))}
              >
                <span className="k">{o.key}</span>
                {box && <span className="ask-box" aria-hidden="true" />}
                {label(o)}
              </button>
            );
          })}
        </div>
      )}
      {words && (
        <div className="ask-sel-field">
          <textarea
            ref={fieldRef}
            id="ask-select-field"
            className="ask-answer"
            rows={2}
            placeholder={words.kind === "chat" ? "What to talk about — it goes to the session…" : "Your answer…"}
            aria-label={words.label}
            spellCheck
            disabled={busy}
            value={flow.text}
            onChange={(e) => onText(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape" && !flow.text) {
                e.preventDefault();
                e.stopPropagation();
                onCloseField();
                return;
              }
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
              e.preventDefault();
              onSendField();
            }}
          />
          <button className="btn btn-primary btn-sm" type="button" id="ask-select-send" disabled={busy || !flow.text.trim()} onClick={onSendField}>
            {words.kind === "chat" ? "Send" : "Answer"}
          </button>
        </div>
      )}
      <div className="ask-sel-nav modal-actions">
        {step > 0 && (
          <button className="btn btn-secondary" type="button" id="ask-select-back" disabled={busy} onClick={() => onAct({ type: "prev" })}>
            ‹ Back
          </button>
        )}
        {!cancel && (
          <button type="button" className="linklike ask-cancel-q" disabled={busy} onClick={() => onAct({ type: "cancel" })}>
            Cancel the question
          </button>
        )}
        <span className="ask-sel-sp" />
        {busy && <span className="ask-state">sending…</span>}
        {cancel && (
          <button className="btn btn-secondary" type="button" id="ask-select-cancel" disabled={busy} title={"Press " + cancel.key} onClick={() => onAct({ type: "pick", key: cancel.key })}>
            {cancel.label}
          </button>
        )}
        {submit && (
          <button
            className="btn btn-primary"
            type="submit"
            id="ask-select-submit"
            ref={primaryRef}
            disabled={busy}
            title={"Enter, or press " + submit.key}
            onClick={() => onAct({ type: "pick", key: submit.key })}
          >
            {submit.label}
          </button>
        )}
        {stage === "multi" && (
          <button className="btn btn-primary" type="submit" id="ask-select-next" ref={primaryRef} disabled={busy} onClick={() => onAct({ type: "next" })}>
            {navLabel(d.button)}
          </button>
        )}
      </div>
    </div>
  );
}

/** The pop-up's mic: push to talk for THIS session's answer (the same Talk
 * event the hotkey dispatches, so the top-bar mic does the listening), with
 * what it hears underneath. */
function AskMicRow({ title }: { title: string }) {
  const st = useSyncExternalStore(subscribeMicState, getMicState, getMicState);
  // An answer by voice is likely: the mic opens now, not at the press.
  useEffect(() => askMic()?.warm?.(), [title]);
  const mic = askMic();
  if (!mic || !mic.supported()) return null;
  const mine = st.title === title;
  const listening = st.listening && mine;
  const key = talkHotkey();
  const talk = (phase: "down" | "up") => window.dispatchEvent(new CustomEvent(TALK_EVENT, { detail: { phase } }));
  return (
    <div className="ask-voice">
      <button
        type="button"
        id="ask-mic"
        ref={meterRef}
        className={"ask-mic tb-item mic-ring" + (listening ? " listening" : "")}
        aria-pressed={listening}
        aria-label={listening ? "Listening — stop" : "Answer by voice"}
        title={listening ? "Listening — click to stop" : "Answer by voice" + (key ? " (" + key + ")" : "")}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.preventDefault();
          try {
            e.currentTarget.setPointerCapture(e.pointerId);
          } catch {
            /* synthetic */
          }
          talk("down");
        }}
        onPointerUp={() => talk("up")}
        // A pointer the browser takes back (a touch become a scroll) ends
        // the hold too, as on the top-bar mic: no release ever comes.
        onPointerCancel={() => talk("up")}
        onClick={(e) => {
          // Keyboard activation (Enter / Space) has no pointer events.
          if (e.detail === 0) talk("down");
        }}
      >
        <MicGlyph />
      </button>
      <span className="ask-voice-text">
        {listening || (mine && st.caption) ? (
          <>
            {st.caption}
            {st.unsure && <span className="ask-unsure"> {st.unsure}</span>}
          </>
        ) : (
          <span className="muted">{key ? "Hotkey: " + key : "Answer by voice"}</span>
        )}
      </span>
    </div>
  );
}
