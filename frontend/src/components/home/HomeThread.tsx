/** Home's thread: each thing a person typed, whole, and under it every place
 * a part of it went, with that place's state, latest line and the router's
 * one-line why. Drawn from the server's entries as they are: a held leg is
 * the server's "Not sure", never one the page makes up. */

import { useEffect, useState, type ReactNode } from "react";
import { Icon } from "../../icons";
import { Button } from "../ui/Button";
import { StateChip } from "../ui/StateChip";
import { stateWord } from "../../words";
import type { StateTone } from "../../lib/stateWords";
import { clockWords } from "../../lib/tileState";
import { selectSession } from "../../lib/sessionActions";
import { TextWithFiles } from "./HomeFiles";
import { talkTo } from "./homeTalk";
import {
  askingWords,
  computerWords,
  elapsedWords,
  legRowTitle,
  placeWords,
  replyLine,
  replyOpen,
  secondsLeft,
  tookWords,
  type HomeEntry,
  type HomeLeg,
  type HomeReply,
  type SessionState,
} from "./homeApi";
import { offerWords, StartRightDone, startOffered, startOpen, startRouteWords, startWhole } from "./StartRight";

/** The chip a leg wears once it reached a session: the words table's. */
export function sessionChip(s: SessionState | null | undefined): { label: string; tone: StateTone } | null {
  switch (s) {
    case "working":
      return { label: stateWord("working"), tone: "working" };
    case "asks":
      return { label: stateWord("asks"), tone: "attention" };
    case "idle":
      return { label: stateWord("idle"), tone: "quiet" };
    case "asleep":
      return { label: stateWord("asleep"), tone: "quiet" };
    case "done":
      return { label: stateWord("review"), tone: "attention" };
    case "closed":
      return { label: stateWord("offline"), tone: "quiet" };
    default:
      return null;
  }
}

export { legRowTitle };

/** Where a leg went, in words: a session and its computer, a new session,
 * Home's agent, or one of the other places Dispatch knows. */
export function legPlace(leg: HomeLeg): string {
  switch (leg.kind) {
    case "home":
      return "Home's agent";
    case "new":
      return leg.session
        ? placeWords(leg.session, leg.computer, leg.this_computer)
        : "A new session" + (leg.computer ? " on " + computerWords(leg.computer) + (leg.this_computer ? " (this one)" : "") : "");
    case "idea":
      return "Kept as an idea";
    case "schedule":
      return "Scheduled";
    case "ticket":
      return "A ticket";
    case "remind":
      return "A reminder";
    default:
      return placeWords(leg.session, leg.computer, leg.this_computer);
  }
}

/** What a leg says after its place while it is still on its way. */
export function legMoving(leg: HomeLeg, now = Date.now()): string {
  if (leg.state === "later") return "waits for " + (computerWords(leg.computer) || "its computer");
  if (leg.state === "stopping") return leg.undo?.words || "";
  if (leg.state === "waiting") {
    // Start right's interview says its own wait in its block.
    if (startOpen(leg)) return "";
    const left = secondsLeft(leg, now);
    // At 0 it is on its way: one state ("sending…") and one action (Undo);
    // "going now" beside Send now read as noise (newcomer walk, N5).
    return left > 0 ? "goes in " + left + " s" : "sending…";
  }
  if (leg.state === "sending") return "sending…";
  if (leg.state === "undoing") return "taking it back…";
  if (leg.state === "queued") return leg.this_computer ? "in its queue" : "in its queue there";
  return "";
}

/** A part that went well and needs nothing: it reached its place (sent or
 * in its queue), asks nothing and didn't fail. Drawn on one line. Pure. */
export function legWell(leg: Pick<HomeLeg, "state" | "kind" | "asking" | "error" | "start">): boolean {
  // A Start right leg with questions left, or not started, is drawn whole.
  return (leg.state === "sent" || leg.state === "queued") && leg.kind !== "home" && !leg.asking && !leg.error && !startWhole(leg);
}

/** A well part's one line: "api-auth on laptop", then its state. Pure. */
export function wellWords(leg: HomeLeg): { where: string; state: string } {
  const where = leg.session ? leg.session + (leg.computer ? " on " + computerWords(leg.computer) : "") : legPlace(leg);
  const chip = sessionChip(leg.session_state);
  return { where, state: (chip?.label || legMoving(leg)).toLowerCase() };
}

export interface LegProps {
  leg: HomeLeg;
  /** Drawn on one line, its buttons shown on hover or focus (a part that
   * went well, in an entry that needs nothing). */
  compact?: boolean;
  /** Buttons for this leg (the field's step adds Undo, the picks, the answer). */
  acts?: ReactNode;
  /** The question's block (needs-you-words' AnswerBlock fills this slot). */
  answer?: ReactNode;
}

export function LegView({ leg, acts, answer, compact }: LegProps) {
  if (compact) {
    const w = wellWords(leg);
    const at = legRowTitle(leg);
    return (
      <div className="home-leg is-compact" data-state={leg.state}>
        {leg.text ? <div className="home-leg-part"><TextWithFiles text={leg.text} /></div> : null}
        <div className="home-leg-head">
          <Icon name={leg.kind === "new" ? "plus" : "terminal"} size={12} />
          {at ? (
            <TalkButton title={at} name={w.where} why={leg.named ? "You named it." : leg.why || ""} />
          ) : (
            <span className="home-leg-place" title={leg.named ? "You named it." : leg.why || undefined}>
              {w.where}
            </span>
          )}
          {w.state ? <span className="home-muted">· {w.state}</span> : null}
          {leg.start?.step === "started" ? <span className="home-muted">· {startRouteWords(leg.start)}</span> : null}
          {leg.start?.step === "started" && leg.start.proof ? (
            <a className="home-start-proof" href={leg.start.proof} target="_blank" rel="noopener noreferrer">
              See it working
            </a>
          ) : null}
          <span className="home-leg-tools">
            {at ? (
              <Button size="sm" variant="quiet" title={"Open " + w.where} onClick={() => openTalking(at)}>
                Open
              </Button>
            ) : null}
            {acts}
          </span>
        </div>
      </div>
    );
  }
  const held = leg.state === "held";
  const failed = leg.state === "failed";
  const gone = leg.state === "undone";
  const chip = !held && !failed && !gone && (leg.state === "sent" || leg.state === "queued") ? sessionChip(leg.session_state) : null;
  const moving = held || failed || gone ? "" : legMoving(leg);
  const row = legRowTitle(leg);
  // Waiting out its 5 s: its place and reason at once, on one line with its
  // buttons ("→ heron-csv · why · goes in 5 s · Undo · Send now").
  const waiting = leg.state === "waiting";
  // Start right's interview or notes: a block under the leg, not buttons on its line.
  const block = startOpen(leg);
  const why = leg.named ? "You named it." : leg.why || "";
  return (
    <div className={"home-leg" + (held ? " is-held" : "") + (failed ? " is-failed" : "") + (gone ? " is-gone" : "")} data-state={leg.state}>
      {leg.text ? <div className="home-leg-part"><TextWithFiles text={leg.text} /></div> : null}
      <div className="home-leg-head">
        {held ? (
          <>
            <Icon name="st-asks" size={12} />
            <b className="home-leg-warn">Not sure where this goes</b>
          </>
        ) : failed ? (
          <>
            <Icon name="st-failed" size={12} />
            <b>Didn't go</b>
            <span className="home-leg-place">{legPlace(leg)}</span>
          </>
        ) : gone ? (
          <span className="home-muted">{leg.undo?.words || "Taken back."}</span>
        ) : (
          <>
            {waiting ? (
              <span className="home-leg-arrow" aria-hidden="true">→</span>
            ) : (
              <Icon name={leg.kind === "home" ? "flock" : leg.kind === "new" ? "plus" : "terminal"} size={12} />
            )}
            {row ? <TalkButton title={row} name={legPlace(leg)} bold /> : <b className="home-leg-place">{legPlace(leg)}</b>}
            {waiting && why ? <span className="home-leg-why is-inline">· {why}</span> : null}
            {chip ? <StateChip label={chip.label} tone={chip.tone} /> : null}
            {moving ? <span className="home-muted">{waiting ? "· " + moving : moving}</span> : null}
            {waiting && acts && !block ? <span className="home-leg-now-acts">{acts}</span> : null}
          </>
        )}
        {row && !held && !gone ? (
          <Button size="sm" variant="quiet" className="home-leg-open" title={"Open " + legPlace(leg)} onClick={() => openTalking(row)}>
            Open
          </Button>
        ) : null}
      </div>
      {leg.line && !held && !gone ? <div className="home-leg-line">{leg.line}</div> : null}
      {startOffered(leg) && leg.start ? (
        <div className="home-leg-why home-start-why">
          {leg.start.why} · {offerWords(leg.start)}
        </div>
      ) : null}
      {leg.start?.step === "started" ? <StartRightDone start={leg.start} /> : null}
      {held && leg.why ? <div className="home-leg-why">{leg.why}</div> : null}
      {failed && leg.error ? <div className="home-leg-why">{leg.error}</div> : null}
      {/* Started by itself with questions left: the routing reason ("New work:
          no session has it yet.") is stale, the start's own lines say it all. */}
      {!held && !failed && !waiting && leg.why && !startWhole(leg) ? <div className="home-leg-why">{leg.named ? "You named it." : leg.why}</div> : null}
      {held && leg.choices?.length && !acts ? (
        <ol className="home-held">
          {leg.choices.slice(0, 4).map((c, i) => (
            <li key={i} className="home-held-row">
              <span className="home-held-n">{i + 1}</span>
              <span className="home-held-label">{c.label}</span>
              {c.to?.why ? <span className="home-held-why">{c.to.why}</span> : null}
            </li>
          ))}
        </ol>
      ) : null}
      {leg.asking ? answer ?? <AskingNote asking={leg.asking} /> : null}
      {acts && (!waiting || block) ? <div className="home-leg-acts">{acts}</div> : null}
    </div>
  );
}

/** A session's name on its line: one press and Home talks to it (lines
 * that name nothing go there, and Send says so). */
function TalkButton({ title, name, why, bold }: { title: string; name: string; why?: string; bold?: boolean }) {
  // A full leg's place stays its bold name (the line's other parts line up
  // on it); the press is around it.
  return (
    <button
      type="button"
      className={"home-leg-talk" + (bold ? "" : " home-leg-place")}
      title={"Talk to " + name + ": lines that name nothing go there" + (why ? " · " + why : "")}
      onClick={() => void talkTo(title)}
    >
      {bold ? <b className="home-leg-place">{name}</b> : name}
    </button>
  );
}

/** Opening a session from Home is attention too: Home talks to it after. */
function openTalking(title: string): void {
  void talkTo(title);
  selectSession(title);
}

/** Until the answer's block is in its slot: the question, whole. */
function AskingNote({ asking }: { asking: Record<string, unknown> }) {
  const q = askingWords(asking);
  return (
    <div className="home-leg-asks">
      <StateChip label={stateWord("asks")} tone="attention" />
      {q ? <span className="home-leg-q">{q}</span> : null}
    </div>
  );
}

/** The time so far, ticking once a second while it is open. */
function useElapsed(sinceS: number | null | undefined, on: boolean): string {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [on]);
  return on ? elapsedWords(sinceS, now) : "";
}

/** Home's agent's part: while it works, one line saying what it is doing
 * (from its transcript, server-side) with the time so far and Stop
 * (`acts`); then its words, a short table, an act it asks you to confirm
 * (the press is the person's; the server checks it), and under them, quiet,
 * "How it got this ▸": the steps it took. Its own reasoning is not shown:
 * long, and it would bury the answer. */
export function ReplyView({
  reply,
  confirm,
  since,
  acts,
  homeOff = false,
}: {
  reply: HomeReply;
  confirm?: ReactNode;
  /** When the question was asked (s): the time so far counts from the
   * agent's own start when the server has it, else from this. */
  since?: number;
  /** Stop while it works; Open Home's agent once it is done (HomePane). */
  acts?: ReactNode;
  /** Home's computer is off (read on another computer). */
  homeOff?: boolean;
}) {
  const open = replyOpen(reply);
  const line = replyLine(reply, homeOff);
  const elapsed = useElapsed(reply.since || since, open && !reply.queued && !homeOff);
  const [shown, setShown] = useState(false);
  const steps = reply.steps || [];
  const took = tookWords(reply.took);
  const failed = reply.state === "failed" && !reply.stopped;
  return (
    <div className={"home-reply" + (failed ? " is-failed" : "") + (reply.stopped ? " is-stopped" : "") + (open ? " is-open" : "")}>
      <div className="home-reply-who">
        <Icon name="flock" size={12} /> Home
      </div>
      {open ? (
        <div className={"home-reply-live" + (reply.queued ? " is-queued" : "")}>
          <span className="home-reply-dot" aria-hidden="true" />
          <span className="home-reply-now" role="status" aria-live="polite" title={line}>
            {line}
          </span>
          {elapsed ? <span className="home-reply-took">{elapsed}</span> : null}
          {acts}
        </div>
      ) : line ? (
        <div className="home-muted">{line}</div>
      ) : null}
      {reply.text ? <div className="home-reply-text">{reply.text}</div> : null}
      {reply.rows && reply.rows.length > 1 ? (
        <table className="home-rows">
          <thead>
            <tr>
              {reply.rows[0].map((h, i) => (
                <th key={i}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {reply.rows.slice(1).map((r, i) => (
              <tr key={i}>
                {r.map((c, j) => (
                  <td key={j}>{c}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {reply.confirm ? confirm ?? <div className="home-confirm-words">{reply.confirm.words}</div> : null}
      {!open && (steps.length || acts) ? (
        <div className="home-reply-how">
          {steps.length ? (
            <Button size="sm" variant="quiet" className="home-reply-how-btn" aria-expanded={shown} onClick={() => setShown((v) => !v)}>
              How it got this
              <Icon name="chev-r" size={12} />
            </Button>
          ) : null}
          {acts}
        </div>
      ) : null}
      {!open && shown && steps.length ? (
        <ol className="home-reply-steps">
          {steps.map((st, i) => (
            <li key={i} className={(st.fail ? "is-failed" : "") + (st.said ? " is-said" : "")}>
              {st.words}
              {st.fail ? <span className="home-muted"> · failed</span> : null}
            </li>
          ))}
          {took ? <li className="home-reply-steps-took">{took}</li> : null}
        </ol>
      ) : null}
    </div>
  );
}

/** Who typed it, when it did not come from this computer's Home. */
/** Whether a part's words are the whole text again (the server tidies a
 * part: a capital, a full stop). Pure. */
export function sameWords(a: string | null | undefined, b: string | null | undefined): boolean {
  const n = (t: string | null | undefined) =>
    String(t || "")
      .toLowerCase()
      .replace(/[\s.!?]+/g, " ")
      .trim();
  return n(a) === n(b);
}

export function fromWords(e: HomeEntry): string {
  const by = e.from.via === "phone" ? "the phone" : e.from.this_computer ? "" : computerWords(e.from.computer);
  const how = e.from.via === "quick" ? "the top box" : e.from.via === "new" ? "New" : "";
  if (by && how) return "From " + by + ", in " + how;
  if (by) return "From " + by;
  if (how) return "In " + how;
  return "";
}

export interface EntryProps {
  entry: HomeEntry;
  /** The one being stepped to from the needs-you line. */
  current?: boolean;
  /** Whether it waits on the person now (default: the server's roll-up). */
  needs?: boolean;
  /** What to draw under each leg: its buttons, its question's answer. */
  legActs?: (leg: HomeLeg, entry: HomeEntry) => ReactNode;
  legAnswer?: (leg: HomeLeg) => ReactNode;
  confirm?: (entry: HomeEntry) => ReactNode;
  /** Under Home's agent's part: Stop while it works, Open Home's agent
   * once done. */
  replyActs?: (entry: HomeEntry) => ReactNode;
  /** Home's computer is off (read on another computer). */
  homeOff?: boolean;
}

export function EntryView({
  entry,
  current,
  needs = entry.state === "needs_you",
  legActs,
  legAnswer,
  confirm,
  replyActs,
  homeOff,
}: EntryProps) {
  const from = fromWords(entry);
  // One leg that carries the whole text says it once, above; Home's agent's
  // leg is its reply, drawn once below.
  const legs = entry.legs
    .filter((l) => !(l.kind === "home" && entry.reply))
    .map((l) => (entry.legs.length === 1 && sameWords(l.text, entry.text) ? { ...l, text: "" } : l));
  // A send that went well is two lines: your words, then where it is. Parts
  // that need something keep their full size.
  const compact = !needs && !entry.reply && legs.length > 0 && legs.every(legWell);
  return (
    <article
      className={"home-entry" + (needs ? " needs-you" : "") + (current ? " is-current" : "") + (compact ? " is-compact" : "")}
      data-id={entry.id}
      aria-label={"You at " + clockWords(entry.at)}
    >
      <time className="home-time" dateTime={new Date(entry.at * 1000).toISOString()} title={compact ? from || undefined : undefined}>
        {clockWords(entry.at)}
      </time>
      <div className="home-said">
        {from && !compact ? <div className="home-from">{from}</div> : null}
        <div className="home-text">
          <TextWithFiles text={entry.text} files={entry.files} />
        </div>
        {entry.files?.some((f) => !f.code) ? (
          <div className="home-files">
            {entry.files.filter((f) => !f.code).map((f) => (
              <span key={f.path} className="home-file" title={f.path}>
                <Icon name="folder" size={12} /> {f.name}
              </span>
            ))}
          </div>
        ) : null}
        {entry.kept === "waiting" ? <div className="home-muted">Sent from this computer. Joins Home's thread when its computer is back.</div> : null}
      </div>
      <div className="home-legs">
        {legs.map((l) => (
          <LegView key={l.id} leg={l} compact={compact} acts={legActs?.(l, entry)} answer={legAnswer?.(l)} />
        ))}
        {entry.reply ? (
          <ReplyView reply={entry.reply} confirm={confirm?.(entry)} since={entry.at} acts={replyActs?.(entry)} homeOff={homeOff} />
        ) : null}
      </div>
    </article>
  );
}
