/** The one answer block (w138): every prompt an agent waits on, answered
 * where it is shown — Needs you, the tile, the corner card, the bell, Home —
 * better than going to the session.
 *
 *  - The terminal's own answers, every one, in its order, with its number
 *    and full words, and what each allows in plain words (the server's
 *    model, backend core/answer_block.py). Nothing behind ⋯.
 *  - A permission ("Allow this?", amber) and a question (its own words,
 *    blue) look different at a glance. A permission shows the exact
 *    command, or the file's change as a short coloured diff (whole,
 *    scrolling), where it runs and what can't be undone. A question shows
 *    "1 of 2", boxes to tick and "Type something else" as a field in place.
 *  - What it said just before is one press away, whole, with the task.
 *  - In place, never a window: `size="slim"` is the tile's one line of
 *    numbered answers (its terminal already shows the prompt).
 *  - Fast: number keys, Enter and Esc wherever the block has the keyboard;
 *    an answer shows as sent at once; the half-second guard, the dialog id
 *    and `answerFresh` keep a press off a prompt nobody saw.
 *  - Write back: a No that takes words has its box right there; "Not this —
 *    tell it instead" for every kind; a prompt MindFlock can't read shows
 *    the live terminal (LiveTerm), never "go to the session".
 *
 * Export: Home (components/home) and the tile mount it as it is. */

import { useCallback, useLayoutEffect, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { Dialog } from "../../api/types";
import { api, instApi } from "../../api/client";
import { answerFresh, fetchDialog, whatChanged } from "../../lib/flockActions";
import { answeredInStack, sendAnswer } from "../../lib/ask";
import { guarded, notYet } from "../../lib/askGuard";
import { usePaintClock } from "../../lib/fromPaint";
import { answerSelect, isSelect, selectFlows, SELECT_POLL_MS, type SelectAct } from "../../lib/askSelect";
import { logAnswer } from "../../lib/answerLog";
import { stepGoesOn } from "../../lib/deckHold";
import { noteStepGoesOn } from "../../lib/oneList";
import { windowName } from "../../lib/windowName";
import { diffTone, isAsk, normAnswer, normChange, rowOfKey, sentWords, alsoWords, stepWords, whereWords, digitOf, keyVerdict, type AnswerModel, type AnswerRow, type PendingChange, metaShown, slimFit, stepTitle } from "../../lib/answerBlock";
import { claimInlineKeys, LiveTerm } from "./QuestionBlock";
import { PlanText } from "./PlanCard";
import { btnClass } from "../ui/Button";
import "./AnswerBlock.css";

export interface AnswerBlockProps {
  /** The session that asks. */
  title: string;
  /** The server's model (an ask card's `answer`, or a dialog's). */
  model: AnswerModel;
  /** The Needs you card it sits on: the stack shows the next one after. */
  cardKey?: string;
  /** Takes number keys, Enter and Esc (the stack's top card, a focused
   * corner card). The tile's slim line never does: its terminal does. */
  active?: boolean;
  /** "full" (Needs you, the corner, the bell, Home, a tile's Shell or Diff
   * tab), "slim" (a tile whose terminal shows the prompt) or "stack" (the
   * corner card: slim, but every answer in sight, one per line, so the
   * words are those of Needs you and none hides under More). */
  size?: "full" | "slim" | "stack";
  /** What the session was asked to do, for "What it said before it asked". */
  task?: string;
  /** The card's headline over the block: a title that says the same is not
   * said again. */
  headline?: string;
  /** The card's paragraph: a why or a risk it already says is not said
   * again in the block (each fact once). */
  said?: string;
  /** Once an answer went out. */
  onSent?(): void;
}

/** The block for `model`. */
export function AnswerBlock(p: AnswerBlockProps) {
  if (p.model.shape === "unread") return <LiveTerm title={p.title} />;
  if (p.model.shape === "question") return <QuestionAnswers {...p} />;
  return <PromptAnswers {...p} />;
}

// --------------------------------------------------------------------------- //
// The frame: head, what, answers, what it said
// --------------------------------------------------------------------------- //

function Head({ model, slim, headline }: { model: AnswerModel; slim: boolean; headline?: string }) {
  const step = stepWords(model);
  // In a tile the terminal shows the prompt: the slim bar says none of our
  // own words, only a permission's mark. A question is its own title (its
  // step's question on step 2), the step quiet beside it; no lone mark.
  const shown = slim ? "" : stepTitle(model, headline);
  const mark = isAsk(model);
  if (!shown && !step && !mark) return null;
  return (
    <div className="ab-head">
      {mark && (
        <span className="ab-kind" aria-hidden="true">
          !
        </span>
      )}
      {shown && <span className="ab-title">{shown}</span>}
      {step && <span className="ab-step">{step}</span>}
    </div>
  );
}

/** A slim bar's answers on one line: as many as fit, the rest under More
 * (lib/answerBlock slimFit). Measured once per set of answers, at full
 * width, then on every resize. */
const MORE_W = 76;
function useSlimFit(on: boolean, sig: string) {
  const ol = useRef<HTMLOListElement | null>(null);
  const widths = useRef<number[] | null>(null);
  const [fit, setFit] = useState(Infinity);
  useLayoutEffect(() => {
    widths.current = null;
    setFit(Infinity);
  }, [on, sig]);
  const all = fit === Infinity;
  useLayoutEffect(() => {
    const el = ol.current;
    if (!on || !el) return;
    const measure = () => {
      if (!widths.current) {
        const gap = parseFloat(getComputedStyle(el).columnGap) || 0;
        widths.current = [...el.children].filter((k) => !k.classList.contains("ab-more-li")).map((k) => k.getBoundingClientRect().width + gap);
      }
      const n = slimFit(widths.current, el.clientWidth + 1, MORE_W);
      setFit(n >= widths.current.length ? Infinity : n);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [on, sig, all]);
  return { ol, fit };
}

function SlimMore({ hidden, onMore }: { hidden: number; onMore: () => void }) {
  if (hidden <= 0) return null;
  return (
    <li className="ab-more-li">
      <button type="button" className="ab-more linklike" onClick={onMore}>
        More ({hidden})
      </button>
    </li>
  );
}

function Diff({ change }: { change: PendingChange }) {
  return (
    <div className="ab-diff" role="region" aria-label={"The change to " + change.path} tabIndex={0}>
      {change.hunks.map((h, i) => (
        <div key={i} className="ab-hunk">
          <div className="ab-hunk-at">
            line {h.new_start}
            {h.new_lines > 1 ? "–" + (h.new_start + h.new_lines - 1) : ""}
          </div>
          {h.lines.map((l, j) => (
            <div key={j} className={"ab-dl ab-dl-" + diffTone(l)}>
              <span className="ab-dl-sign">{l.slice(0, 1) === " " ? " " : l.slice(0, 1)}</span>
              <span className="ab-dl-text">{l.slice(1) || " "}</span>
            </div>
          ))}
        </div>
      ))}
      {change.more_lines > 0 && <div className="ab-hunk-at">and {change.more_lines} more lines</div>}
    </div>
  );
}

function usePendingChange(title: string, on: boolean): PendingChange | null | undefined {
  const [change, setChange] = useState<PendingChange | null | undefined>(undefined);
  useEffect(() => {
    if (!on) return;
    let live = true;
    instApi<unknown>(title, "/pending-change").then(
      (v) => live && setChange(normChange(v)),
      () => live && setChange(null)
    );
    return () => {
      live = false;
    };
  }, [title, on]);
  return change;
}

function What({ title, model, said }: { title: string; model: AnswerModel; said?: string }) {
  const w = model.what;
  // Each fact once: the card's paragraph keeps the work and the risk.
  const meta = metaShown(model, said);
  const change = usePendingChange(title, model.shape === "edit");
  return (
    <div className="ab-what">
      {w.command && (
        <pre className="ab-cmd">
          <span className="ab-cmd-sign">$ </span>
          {w.command}
        </pre>
      )}
      {w.tool && (
        <div className="ab-tool">
          <span className="ab-tool-name">{w.tool}</span>
          {w.detail && <span className="ab-tool-detail">{w.detail}</span>}
        </div>
      )}
      {!w.command && !w.tool && w.detail && <p className="ab-detail">{w.detail}</p>}
      {w.file && (
        <>
          <div className="ab-file">
            {w.created ? "New file " : ""}
            <code>{w.file}</code>
          </div>
          {change && change.hunks.length > 0 ? <Diff change={change} /> : change === undefined ? <p className="ab-muted">Reading the change…</p> : null}
        </>
      )}
      {w.folder && (
        <div className="ab-file">
          <code>{w.folder}</code>
        </div>
      )}
      {w.plan && (
        <div className="ab-plan-text">
          <PlanText text={w.plan} />
        </div>
      )}
      {(meta.why || whereWords(model) || meta.risk) && (
        <p className="ab-meta">
          {meta.why && <span className="ab-why">It says why: {meta.why}.</span>}
          {whereWords(model) && <span className="ab-where">{whereWords(model)}</span>}
          {meta.risk && <span className="ab-risk">{meta.risk}</span>}
        </p>
      )}
    </div>
  );
}

/** "What it said before it asked": its last message, whole, with the task —
 * what used to send people to the session. One press. */
function BeforeIt({ title, task }: { title: string; task?: string }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    if (!open || text !== null) return;
    let live = true;
    instApi<{ text?: string }>(title, "/output?view=last_reply").then(
      (r) => live && setText(String(r?.text || "").trim()),
      () => live && setText("")
    );
    return () => {
      live = false;
    };
  }, [open, title, text]);
  return (
    <div className="ab-before">
      <button type="button" className="ab-link linklike" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {open ? "Hide what it said" : "What it said before it asked"}
      </button>
      {open && (
        <div className="ab-said">
          {task && (
            <p className="ab-said-task">
              <span className="ab-said-label">Its task</span> {task}
            </p>
          )}
          {text === null ? <p className="ab-muted">Reading…</p> : text ? <div className="ab-said-text">{text}</div> : <p className="ab-muted">It left no message before this.</p>}
        </div>
      )}
    </div>
  );
}

interface RowProps {
  row: AnswerRow;
  slim: boolean;
  busy: boolean;
  note?: string;
  onNote?(t: string): void;
  onPress(row: AnswerRow): void;
  onSendNote?(row: AnswerRow): void;
  fieldRef?: React.Ref<HTMLTextAreaElement>;
  tickable?: boolean;
}

/** A number key on an answer with a box for words (a No's "what to do
 * instead"): its box first while it is drawn and empty; else it sends (F5).
 * Pure. */
export function whyKey(row: Pick<AnswerRow, "field">, note: string, hasBox: boolean): "box" | "send" {
  return row.field === "why" && hasBox && !note.trim() ? "box" : "send";
}

/** In the open box, its own number with nothing typed sends the answer;
 * once words are typed a digit is just a character. Pure. */
export function boxKeySends(row: Pick<AnswerRow, "n">, note: string, key: string): boolean {
  return !note.trim() && key === row.n;
}

function Row({ row, slim, busy, note, onNote, onPress, onSendNote, fieldRef, tickable }: RowProps) {
  const box = tickable && row.checked !== null;
  return (
    <li className={"ab-row ab-row-" + row.kind + (box ? " ab-row-box" : "") + (row.field === "why" && !slim ? " ab-row-why" : "")}>
      <button type="button" className="ab-press" disabled={busy} data-key={row.n} title={slim && row.says ? row.says : undefined} onClick={() => onPress(row)} aria-pressed={box ? !!row.checked : undefined}>
        <kbd className="ab-n">{row.n}</kbd>
        {box && <span className={"ab-box" + (row.checked ? " is-on" : "")} aria-hidden="true" />}
        <span className="ab-row-text">
          <span className="ab-label">
            {row.label}
            {row.pick && <span className="ab-pick">the agent's pick</span>}
          </span>
          {!slim && row.says && <span className="ab-says">{row.says}</span>}
        </span>
      </button>
      {!slim && row.field === "why" && onNote && (
        <div className="ab-field">
          <textarea
            ref={fieldRef}
            className="ab-input"
            rows={1}
            value={note || ""}
            placeholder="What it should do instead (optional)"
            aria-label={"Your words with " + row.label}
            onChange={(e) => onNote(e.target.value)}
            onKeyDown={(e) => {
              if ((e.key === "Enter" && !e.shiftKey) || boxKeySends(row, note || "", e.key)) {
                e.preventDefault();
                onSendNote?.(row);
              } else if (e.key === "Escape") (e.target as HTMLElement).blur();
            }}
          />
        </div>
      )}
    </li>
  );
}

// --------------------------------------------------------------------------- //
// A permission, an edit, a plan, a trust gate, a question in words
// --------------------------------------------------------------------------- //

function PromptAnswers({ title, model: given, cardKey, active, size = "full", task, headline, said, onSent }: AnswerBlockProps) {
  const [model, setModel] = useState(given);
  const sig = JSON.stringify(given);
  useEffect(() => setModel(given), [sig]); // eslint-disable-line react-hooks/exhaustive-deps
  const [slimOpen, setSlimOpen] = useState(false);
  const slim = size !== "full" && !slimOpen;
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState("");
  const [note, setNote] = useState("");
  const [line, setLine] = useState("");
  const [words, setWords] = useState("");
  // The guard's clock: from when this prompt is on the screen (lib/fromPaint).
  const shownAt = usePaintClock(JSON.stringify(model));
  const live = useRef<{ dialog: Dialog | null; at: number }>({ dialog: null, at: 0 });
  const root = useRef<HTMLElement | null>(null);
  const field = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    if (model.shape === "text") return;
    const ctl = new AbortController();
    const at = Date.now();
    fetchDialog(title, ctl.signal).then(
      (d) => !ctl.signal.aborted && (live.current = { dialog: d, at }),
      () => {}
    );
    return () => ctl.abort();
  }, [title, model.shape]);

  const done = useCallback(
    (said: string) => {
      logAnswer({ title, want: model.title, answer: said, key: "ab:" + title + ":" + (live.current.dialog?.id || model.title), from: "deck" });
      if (cardKey) answeredInStack(title, cardKey);
      onSent?.();
    },
    [title, model.title, cardKey, onSent]
  );

  // The same command asked by other sessions: Yes in each, through each
  // card's own op (its prompt pin and guard), then this one.
  const all = alsoWords(model, windowName(title));
  const yesRow = model.answers.find((a) => a.kind === "yes") || null;
  const pressAll = async (row: AnswerRow) => {
    if (busy) return;
    if (guarded(shownAt.current)) return notYet(root.current, shownAt.current);
    const results = await Promise.allSettled(model.also.map((o) => api("/api/decisions/" + encodeURIComponent(o.id) + "/yes", { json: {} })));
    const missed = model.also.filter((_, i) => results[i].status === "rejected").map((o) => windowName(o.title));
    await press(row);
    if (missed.length) setLine("Not answered in " + missed.join(", ") + ": its prompt moved on. Open it to see the new one.");
  };

  const press = useCallback(
    async (row: AnswerRow, text = "") => {
      if (busy) return;
      if (guarded(shownAt.current)) return notYet(root.current, shownAt.current);
      if (size !== "full" && row.field === "text") return setSlimOpen(true);
      const t = text.trim();
      setLine("");
      setSent(sentWords(row, t));
      setBusy(true);
      try {
        let d = live.current.dialog;
        let at = live.current.at;
        if (!d) {
          at = Date.now();
          d = await fetchDialog(title).catch(() => null);
        }
        if (!d) {
          setSent("");
          setLine("That prompt is no longer on screen: it was answered somewhere else, or the agent moved on. Nothing was pressed.");
          return;
        }
        const out = await answerFresh(title, row.key, d, at);
        if (out.kind === "answered") {
          if (t) await sendAnswer(title, t);
          done(row.label + (t ? ": " + t : ""));
          return;
        }
        setSent("");
        if (out.kind === "already") setLine("It was answered already, somewhere else.");
        else if (out.kind === "changed") {
          setLine(whatChanged(d, out.dialog));
          live.current = { dialog: out.dialog, at: Date.now() };
          const fresh = normAnswer(out.dialog?.answer);
          if (fresh) {
            shownAt.current = Date.now();
            setModel(fresh);
          }
        } else setLine("Couldn't send it. Try again, or answer it in its terminal.");
      } finally {
        setBusy(false);
      }
    },
    [busy, size, title, done]
  );

  const reply = useCallback(async () => {
    const t = words.trim();
    if (!t || busy) return;
    setBusy(true);
    setSent("Sent: “" + t + "”");
    try {
      await sendAnswer(title, t);
      done(t);
    } catch {
      setSent("");
      setLine("Couldn't send it. Try again.");
    } finally {
      setBusy(false);
    }
  }, [words, busy, title, done]);

  // Keys: 1–9 press; Enter sends the box's words; Esc leaves a box.
  const modelRef = useRef(model);
  modelRef.current = model;
  useEffect(() => {
    if (!active || size !== "full") return;
    return claimInlineKeys(title, (e) => {
      if (sent) return false;
      const el = document.activeElement;
      if (el && (el.tagName === "TEXTAREA" || el.tagName === "INPUT")) return false;
      const row = rowOfKey(modelRef.current, digitOf(e));
      if (!row) return false;
      // A push takes Shift with its number, a deploy or an rm no key (the
      // card's Y rule, answer_block.key_rule).
      const v = keyVerdict(modelRef.current, row, e.shiftKey);
      if (v !== "press") {
        setLine(v.line);
        return true;
      }
      // Its box first (F5): the same number again in the empty box, or
      // Enter, sends it, with the words if any.
      if (whyKey(row, note || "", !!field.current) === "box") {
        field.current!.focus();
        return true;
      }
      void press(row, row.field === "why" ? note : "");
      return true;
    });
  }, [active, size, title, sent, note, press]);

  const ask = isAsk(model);
  const pFit = useSlimFit(slim && size !== "stack", model.answers.map((a) => a.key + a.label).join("|"));
  return (
    <section ref={root} className={"ab " + (ask ? "ab-ask" : "ab-q") + " ab-" + model.shape + (slim ? " ab-slim" : "") + (slim && size === "stack" ? " ab-stack" : "")} aria-label={(ask ? "It asks to: " : "It asks you: ") + model.title + " — " + windowName(title)}>
      <Head model={model} slim={slim} headline={headline} />
      {!slim && <What title={title} model={model} said={said} />}
      {sent ? (
        <p className="ab-sent" role="status">
          {sent}
        </p>
      ) : model.shape === "text" ? (
        <div className="ab-reply">
          <textarea
            className="ab-input"
            rows={2}
            value={words}
            placeholder="Your answer"
            aria-label={"Your answer to " + windowName(title)}
            onChange={(e) => setWords(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void reply();
              }
            }}
          />
          <button type="button" className={btnClass("primary", "sm") + " ab-send"} disabled={!words.trim() || busy} onClick={() => void reply()}>
            Send
          </button>
        </div>
      ) : (
        <ol ref={pFit.ol} className="ab-rows" aria-label="Its answers">
          {model.answers.slice(0, slim ? pFit.fit : undefined).map((r) => (
            <Row
              key={r.key}
              row={r}
              slim={slim}
              busy={busy}
              note={r.field === "why" ? note : undefined}
              onNote={setNote}
              fieldRef={r.field === "why" ? field : undefined}
              onPress={(row) => void press(row, row.field === "why" ? note : "")}
              onSendNote={(row) => void press(row, note)}
            />
          ))}
          {slim && <SlimMore hidden={model.answers.length - pFit.fit} onMore={() => setSlimOpen(true)} />}
        </ol>
      )}
      {!slim && !sent && all && yesRow && (
        <button type="button" className="ab-all" disabled={busy} onClick={() => void pressAll(yesRow)}>
          <span className="ab-label">{all.label}</span>
          <span className="ab-says">{all.says}</span>
        </button>
      )}
      {line && (
        <p className="ab-line" role="alert">
          {line}
        </p>
      )}
      {!slim && !sent && <BeforeIt title={title} task={task} />}
    </section>
  );
}

// --------------------------------------------------------------------------- //
// A question: its steps, its choices, boxes, a field in place
// --------------------------------------------------------------------------- //

/** A row that opens the block's one text field: "Type something" and
 * "Chat about this" (its words go with it, so it is not a bare press). */
function opensField(r: AnswerRow): boolean {
  return r.field === "text" || r.kind === "chat";
}

/** What a field row does, in its own words: "Type your own answer", or for
 * "Chat about this", that it talks it over instead of answering. */
function fieldWords(r: AnswerRow): string {
  return r.kind === "chat" ? "Tell it something else to talk over" : "Type your own answer";
}

function QuestionAnswers({ title, model: given, cardKey, active, size = "full", task, headline, said: _said, onSent }: AnswerBlockProps) {
  const flow = useSyncExternalStore(selectFlows.subscribe, () => selectFlows.get(title), () => null);
  const [unread, setUnread] = useState(false);
  const [slimOpen, setSlimOpen] = useState(false);
  const slim = size !== "full" && !slimOpen;
  const root = useRef<HTMLElement | null>(null);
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
  const polling = !!flow && !flow.ended && !flow.busy;
  useEffect(() => {
    if (!polling) return;
    const ctl = new AbortController();
    const timer = window.setInterval(() => {
      const at = Date.now();
      fetchDialog(title, ctl.signal).then((fresh) => !ctl.signal.aborted && selectFlows.polled(title, fresh, at), () => {});
    }, SELECT_POLL_MS);
    return () => {
      ctl.abort();
      clearInterval(timer);
    };
  }, [polling, title]);
  const told = useRef(false);
  // A flow already over when this card came is the question before's (the
  // flows are kept per session): it says nothing about this one.
  const over = useRef(flow && (flow.sent || flow.ended) ? flow : null);
  useEffect(() => {
    if (told.current || !flow || flow === over.current || !(flow.sent || flow.ended === "done")) return;
    told.current = true;
    if (cardKey) answeredInStack(title, cardKey);
    onSent?.();
  }, [flow, title, cardKey, onSent]);

  // The model of the step shown: the live read's, else the card's.
  const model = useMemo(() => normAnswer(flow?.dialog.answer) || given, [flow?.dialog.answer, given]);
  // Each step's rows are new rows: step 2's "1" is not step 1's button with
  // its focus and highlight still on (item 6).
  const stepKey = String(model.steps?.at ?? flow?.dialog.step ?? 0);
  // The guard's clock starts again on each step: a double press of "1" on
  // step 1 must not answer step 2 before anybody read it (lib/fromPaint).
  const shownAt = usePaintClock((flow?.dialog.id || "") + ":" + stepKey);
  const act = useCallback(
    async (a: SelectAct) => {
      if (guarded(shownAt.current)) return notYet(root.current, shownAt.current);
      // A pick with a step after it, or Next between steps: the server says
      // the session was answered, and its card must stay for the next step
      // (the owner's try of update 2b). Marked before the answer goes.
      const d = selectFlows.get(title)?.dialog;
      if (d && ((a.type === "pick" && stepGoesOn(d, { op: "answer", key: a.key })) || (a.type === "next" && (d.steps?.length || 0) >= 2))) noteStepGoesOn(title);
      await selectFlows.act(title, a, {
        answer: (keys, id, text, seq) => answerSelect(title, keys, id, text, seq),
        send: (text) => sendAnswer(title, text),
        fetch: () => fetchDialog(title),
        sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
      });
    },
    [title]
  );
  const pressRow = useCallback(
    (row: AnswerRow) => {
      const f = selectFlows.get(title);
      if (!f || f.busy) return;
      if (opensField(row)) {
        if (slim) return setSlimOpen(true);
        return selectFlows.openField(title, row.key);
      }
      if (model.multi && row.checked !== null) return selectFlows.toggle(title, row.key);
      void act({ type: "pick", key: row.key });
    },
    [title, slim, model.multi, act]
  );
  const sendField = useCallback(() => {
    const f = selectFlows.get(title);
    const t = (f?.text || "").trim();
    if (!f || !f.field || !t) return;
    const opt = f.dialog.options.find((o) => o.key === f.field);
    void act({ type: opt?.kind === "chat" ? "chat" : "text", key: f.field, text: t });
  }, [title, act]);

  const flowRef = useRef(flow);
  flowRef.current = flow;
  useEffect(() => {
    if (!active || size !== "full") return;
    return claimInlineKeys(title, (e) => {
      const f = flowRef.current;
      if (!f || f.ended || f.sent) return false;
      const el = document.activeElement;
      if (el && (el.tagName === "TEXTAREA" || el.tagName === "INPUT")) return false;
      if (e.key === "Enter" && !e.shiftKey) {
        if (model.multi) void act({ type: "next" });
        else if (model.steps?.review) {
          const submit = model.answers.find((a) => a.kind === "submit");
          if (submit) void act({ type: "pick", key: submit.key });
        }
        return true;
      }
      if (e.key === "Escape") {
        if (f.field) selectFlows.closeField(title);
        return !!f.field;
      }
      const row = rowOfKey(model, e.key);
      if (!row) return false;
      pressRow(row);
      return true;
    });
  }, [active, size, title, model, act, pressRow]);

  const fieldEl = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    if (flow?.field) fieldEl.current?.focus();
  }, [flow?.field]);

  const qFit = useSlimFit(slim && size !== "stack", stepKey + (model.answers.map((a) => a.key + a.label).join("|")));
  if (unread || flow?.ended === "handoff") return <LiveTerm title={title} />;
  // One text field: "Type something" and "Chat about this" are rows that
  // open it, each saying what it does.
  const rows = model.answers;
  const checked = (r: AnswerRow) => (r.checked === null ? null : flow ? !!flow.checked[r.key] : r.checked);
  return (
    <section ref={root} className={"ab ab-q ab-question" + (slim ? " ab-slim" : "") + (slim && size === "stack" ? " ab-stack" : "")} aria-label={"It asks you: " + model.title + " — " + windowName(title)}>
      <Head model={model} slim={slim} headline={headline} />
      {flow?.sent || flow?.ended === "done" ? (
        <p className="ab-sent" role="status">
          Sent to {windowName(title)}.
        </p>
      ) : (
        <>
          {!slim && model.review.length > 0 && (
            <dl className="ab-review">
              {model.review.map((r, i) => (
                <div key={i} className="ab-review-row">
                  <dt>{r.question}</dt>
                  <dd>{r.answer}</dd>
                </div>
              ))}
            </dl>
          )}
          {!slim && !model.steps?.review && (flow?.past.length || 0) > 0 && (
            <div className="ab-past">
              <dl>
                {flow!.past.map((p, i) => (
                  <div key={i} className="ab-review-row">
                    <dt>{p.question}</dt>
                    <dd>{p.answer}</dd>
                  </div>
                ))}
              </dl>
              <button type="button" className="ab-link linklike" disabled={!!flow?.busy} onClick={() => void act({ type: "prev" })}>
                Back to change it
              </button>
            </div>
          )}
          <ol ref={qFit.ol} className="ab-rows" aria-label="Its answers">
            {rows.slice(0, slim ? qFit.fit : undefined).map((r) =>
              opensField(r) && !slim ? (
                <li key={stepKey + ":" + r.key} className="ab-row ab-row-text">
                  {flow?.field === r.key ? (
                    <div className="ab-field ab-field-open">
                      <kbd className="ab-n">{r.n}</kbd>
                      <textarea
                        ref={fieldEl}
                        className="ab-input"
                        rows={1}
                        value={flow.text}
                        placeholder={fieldWords(r)}
                        onChange={(e) => selectFlows.setText(title, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !e.shiftKey) {
                            e.preventDefault();
                            sendField();
                          } else if (e.key === "Escape") selectFlows.closeField(title);
                        }}
                      />
                      <button type="button" className={btnClass("primary", "sm") + " ab-send"} disabled={!flow.text.trim() || flow.busy} onClick={sendField}>
                        Send
                      </button>
                    </div>
                  ) : (
                    <button type="button" className="ab-press ab-press-field" data-key={r.n} onClick={() => pressRow(r)}>
                      <kbd className="ab-n">{r.n}</kbd>
                      <span className="ab-row-text">
                        <span className={"ab-label" + (r.kind === "chat" ? "" : " ab-label-field")}>{r.label}</span>
                        {r.says && <span className="ab-says">{r.says}</span>}
                      </span>
                    </button>
                  )}
                </li>
              ) : (
                <Row key={stepKey + ":" + r.key} row={{ ...r, checked: checked(r) }} slim={slim} busy={!!flow?.busy} onPress={pressRow} tickable={model.multi} />
              )
            )}
            {slim && <SlimMore hidden={rows.length - qFit.fit} onMore={() => setSlimOpen(true)} />}
          </ol>
          {!slim && model.multi && (
            <button type="button" className={btnClass("primary", "sm") + " ab-next"} disabled={!flow || flow.busy} onClick={() => void act({ type: "next" })}>
              {model.button || "Next"} <kbd>↵</kbd>
            </button>
          )}
        </>
      )}
      {flow?.note && (
        <p className="ab-line" role="alert">
          {flow.note}
        </p>
      )}
      {!slim && !flow?.sent && <BeforeIt title={title} task={task} />}
    </section>
  );
}
