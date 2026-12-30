/** A question answered where it is asked: in its Needs you card.
 *
 *   QuestionBlock  Claude's question prompt (kind "select", lib/askSelect),
 *                  whole: every question of the ask as steps (its tabs),
 *                  each option with its full description, boxes for a
 *                  multiple choice, "Type something" with a text box, the
 *                  review with Submit — SelectView (./SelectView), driven
 *                  by the same flow (`selectFlows`), so a step answered in
 *                  the pop-up, the pane or by voice shows here too. Keys:
 *                  1–9 press, tick or open a field; Enter is Next on a
 *                  multiple choice and Submit on the review
 *                  (`inlineQuestionKey`, called by the stack first).
 *   LiveTerm       a dialog MindFlock could not read as data: the session's
 *                  own terminal, live and usable, under the line "MindFlock
 *                  could not turn this one into buttons; answer it here."
 *                  Never "go to the session".
 *
 * Once the ask's last answer went through, the stack hears it as it hears
 * the pop-up's (`answeredInStack`) and shows the next card. */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { Dialog } from "../../api/types";
import { fetchDialog } from "../../lib/flockActions";
import { answerSelect, isSelect, selectFlows, selectKey, selectStage, SELECT_POLL_MS, type SelectAct } from "../../lib/askSelect";
import { answeredInStack, sendAnswer } from "../../lib/ask";
import { sayOnSend } from "../../lib/voiceDesktop";
import { logAnswer } from "../../lib/answerLog";
import { stepGoesOn } from "../../lib/deckHold";
import { noteStepGoesOn } from "../../lib/oneList";
import { useWsTerm } from "../../lib/wsTerm";
import { windowName } from "../../lib/windowName";
import { questionText } from "../AnswerStrip";
import { SelectView, selectSaid } from "./SelectView";
import { termStateText } from "../dialogs/AgentSignIn";

/** The line over a dialog MindFlock could not read as data. */
export const UNREAD_LINE = "MindFlock could not turn this one into buttons; answer it here.";

/** The one inline question that takes keys now (the stack's top card). */
let keysNow: { title: string; onKey: (e: KeyboardEvent) => boolean } | null = null;

/** Does the stack's top card show a question answered in place? */
export function inlineQuestionLive(title: string): boolean {
  return !!keysNow && keysNow.title === title;
}

/** An answer block takes the keys for `title` (the stack's top card): the
 * stack hands it 1–9, Enter and Esc first. Returns its release. */
export function claimInlineKeys(title: string, onKey: (e: KeyboardEvent) => boolean): () => void {
  const mine = { title, onKey };
  keysNow = mine;
  return () => {
    if (keysNow === mine) keysNow = null;
  };
}

/** The stack hands a key to the inline question on its top card first:
 * true when the question took it (the stack then does nothing with it). */
export function inlineQuestionKey(title: string, e: KeyboardEvent): boolean {
  if (!keysNow || keysNow.title !== title) return false;
  return keysNow.onKey(e);
}

/** What Enter does on a step: Next on a multiple choice, Submit answers on
 * the review, nothing on a single choice (a digit answers it). Pure. */
export function enterAct(d: Dialog): SelectAct | null {
  const stage = selectStage(d);
  if (stage === "multi") return { type: "next" };
  if (stage === "review") {
    const submit = d.options.find((o) => o.kind === "yes");
    return submit ? { type: "pick", key: submit.key } : null;
  }
  return null;
}

interface QuestionProps {
  title: string;
  /** The card's key (the stack's hand-back names it). */
  cardKey: string;
  /** Takes the keys (the stack's top card). */
  active: boolean;
  /** The prompt could not be read as a question: the card shows its terminal. */
  onUnread?: () => void;
}

/** Claude's question prompt, whole, answerable in the card. */
export function QuestionBlock({ title, cardKey, active, onUnread }: QuestionProps) {
  const flow = useSyncExternalStore(selectFlows.subscribe, () => selectFlows.get(title), () => null);
  const [unread, setUnread] = useState(false);
  const name = windowName(title);
  // The first read: starts the flow (or joins one the pop-up started).
  useEffect(() => {
    const ctl = new AbortController();
    const at = Date.now();
    fetchDialog(title, ctl.signal).then(
      (d) => {
        if (ctl.signal.aborted) return;
        if (d && isSelect(d)) selectFlows.offer(title, d, at);
        else if (!selectFlows.get(title)) setUnread(true);
      },
      () => !ctl.signal.aborted && !selectFlows.get(title) && setUnread(true)
    );
    return () => ctl.abort();
  }, [title]);
  useEffect(() => {
    if (unread || flow?.ended === "handoff") onUnread?.();
  }, [unread, flow?.ended]); // eslint-disable-line react-hooks/exhaustive-deps
  // Read again now and then while a step shows (a voice answer, the pane).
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
  // The last answer went through: the stack moves on.
  const told = useRef(false);
  // A flow already over when this card came is the question before's (the
  // flows are kept per session): it says nothing about this one.
  const over = useRef(flow && (flow.sent || flow.ended) ? flow : null);
  useEffect(() => {
    if (told.current || !flow || flow === over.current || !(flow.sent || flow.ended === "done")) return;
    told.current = true;
    answeredInStack(title, cardKey);
  }, [flow, title, cardKey]);

  const act = useCallback(
    async (a: SelectAct) => {
      const before = selectFlows.get(title);
      // A pick with a step after it: the server's word that it was answered
      // must not take the card off while it goes on (marked before it goes).
      if (before && a.type === "pick" && stepGoesOn(before.dialog, { op: "answer", key: a.key })) noteStepGoesOn(title);
      await selectFlows.act(title, a, {
        answer: (keys, id, text, seq) => answerSelect(title, keys, id, text, seq),
        send: (text) => sendAnswer(title, text, sayOnSend(false)),
        fetch: () => fetchDialog(title),
        sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
      });
      const after = selectFlows.get(title);
      const said = before ? selectSaid(before, a) : "";
      if (!before || !said || /^Couldn't answer/.test(after?.note || "")) return;
      const step = before.dialog.step ?? 0;
      // A step with another after it leaves the session listed: its card
      // stays, held, for the next step (the owner's try of update 2b).
      logAnswer({ title, want: questionText(before.dialog, "thread") || "A question", answer: said, key: "ask:" + title + ":" + (before.dialog.id || "") + ":" + step, from: "deck", goesOn: !(after?.sent || after?.ended) });
    },
    [title]
  );
  const sendField = useCallback(() => {
    const f = selectFlows.get(title);
    const opt = f?.dialog.options.find((o) => o.key === f.field);
    const text = (f?.text || "").trim();
    if (!f || !opt || !text) return;
    void act({ type: opt.kind === "chat" ? "chat" : "text", key: opt.key, text });
  }, [title, act]);

  // Keys, through the stack (it runs first and asks here).
  const flowRef = useRef(flow);
  flowRef.current = flow;
  useEffect(() => {
    if (!active) return;
    const mine = {
      title,
      onKey: (e: KeyboardEvent): boolean => {
        const f = flowRef.current;
        if (!f || f.ended || f.sent) return false;
        const el = document.activeElement;
        const typing = !!el && (el.tagName === "TEXTAREA" || el.tagName === "INPUT");
        if (typing) return false;
        if (e.key === "Enter" && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey) {
          const a = enterAct(f.dialog);
          if (a && !f.busy) void act(a);
          return true;
        }
        const k = selectKey(f.dialog, e, typing);
        if (!k) return false;
        if (f.busy) return true;
        if (k.type === "toggle") selectFlows.toggle(title, k.key);
        else if (k.type === "field") selectFlows.openField(title, k.key);
        else void act({ type: "pick", key: k.key });
        return true;
      },
    };
    keysNow = mine;
    return () => {
      if (keysNow === mine) keysNow = null;
    };
  }, [active, title, act]);

  const field = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    if (flow?.field) field.current?.focus();
  }, [flow?.field]);

  if (unread || flow?.ended === "handoff") return null;
  if (!flow) return <p className="dc-muted dc-q-reading">Reading the question…</p>;
  if (flow.sent || flow.ended === "done")
    return (
      <p className="dc-said" role="status">
        Sent to {name}.
      </p>
    );
  return (
    <div className="dc-inline-q" aria-label={"The question from " + name}>
      <SelectView
        flow={flow}
        fieldRef={field}
        onAct={(a) => void act(a)}
        onToggle={(k) => selectFlows.toggle(title, k)}
        onField={(k) => selectFlows.openField(title, k)}
        onText={(t) => selectFlows.setText(title, t)}
        onCloseField={() => selectFlows.closeField(title)}
        onSendField={sendField}
      />
      {flow.note && (
        <p className="dc-returned" role="alert">
          {flow.note}
        </p>
      )}
    </div>
  );
}

/** The session's own terminal in the card, live: for a dialog MindFlock
 * could not turn into buttons. */
export function LiveTerm({ title }: { title: string }) {
  const host = useRef<HTMLDivElement>(null);
  const state = useWsTerm(host, "/api/instances/" + encodeURIComponent(title) + "/terminal", true, true);
  const said = termStateText(state);
  return (
    <section className="dc-live" aria-label={"The terminal of " + windowName(title)}>
      <p className="dc-live-line">{UNREAD_LINE}</p>
      <div className="dc-live-term" ref={host} />
      {said && <p className="dc-muted dc-live-state">{said}</p>}
    </section>
  );
}
