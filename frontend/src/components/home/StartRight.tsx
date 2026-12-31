/** Start right in Home's thread (core/start_right.py; docs/web-ui.md "Home ›
 * Start right"). A start that sizes as a feature is offered the fuller way
 * under its leg: one line saying why, inside the usual Undo grace, with Just
 * start. When the grace ends with no answer, the leg keeps waiting as a
 * short interview (a question with picks and a free line, Skip the rest),
 * then the three notes for one Yes. Unanswered for 2 minutes, it starts by
 * itself and the questions left stay under the leg ("Started without the
 * notes: answer any time and the agent is told"). Every press goes through the leg's own
 * door (POST /api/home/leg). A small start nobody steered shows none of
 * this. */

import { useState, type KeyboardEvent } from "react";
import { Button } from "../ui/Button";
import type { HomeLeg, LegStart } from "./homeApi";

export type StartPress =
  | { act: "just" }
  | { act: "full" }
  | { act: "skip" }
  | { act: "yes" }
  | { act: "answer"; q: string; text: string };

/** The leg has Start right's interview or notes open (drawn as a block
 * under the leg, not as buttons on its line). Pure. */
export function startOpen(leg: Pick<HomeLeg, "state" | "start">): boolean {
  return leg.state === "waiting" && (leg.start?.step === "asking" || leg.start?.step === "notes");
}

/** It started by itself with questions left: they stay under the leg, and
 * each answer is typed to the running agent. Pure. */
export function startLate(leg: Pick<HomeLeg, "start">): boolean {
  return leg.start?.step === "started" && !!leg.start.late && !!leg.start.question;
}

/** The leg is drawn whole, not folded to one line: questions left under
 * it, or its route that has not started (and what to do). Pure. */
export function startWhole(leg: Pick<HomeLeg, "start">): boolean {
  return startLate(leg) || (leg.start?.step === "started" && !!leg.start.stalled);
}

/** The leg is in its Undo grace with Start right's offer. Pure. */
export function startOffered(leg: Pick<HomeLeg, "state" | "start">): boolean {
  return leg.state === "waiting" && leg.start?.step === "offer";
}

/** "starts by itself in 9 min" / "in 40 s". Pure. */
export function startsInWords(seconds: number | undefined): string {
  const s = Math.max(0, Math.round(seconds || 0));
  if (s >= 90) return "starts by itself in " + Math.round(s / 60) + " min";
  return s > 0 ? "starts by itself in " + s + " s" : "starting now";
}

/** The offer's second half: what the default does. Pure. */
export function offerWords(start: Pick<LegStart, "way" | "questions">): string {
  const n = start.questions || 4;
  return start.way === "full" ? "Planning it first: " + n + " short questions" : "I'll ask " + n + " short questions first";
}

/** The digit that picks the n-th pick (1 to shown), or -1. Pure. */
export function pickKey(e: { key: string; altKey?: boolean; ctrlKey?: boolean; metaKey?: boolean }, shown: number): number {
  if (e.altKey || e.ctrlKey || e.metaKey || !/^[1-9]$/.test(e.key)) return -1;
  const n = Number(e.key);
  return n <= shown ? n - 1 : -1;
}

/** The interview's question, or the notes waiting for Yes. */
export function StartRightBlock({ start, busy, press }: { start: LegStart; busy: boolean; press: (p: StartPress) => void }) {
  const [free, setFree] = useState("");
  const q = start.question;
  if (start.step === "notes") {
    return (
      <div className="home-start" role="group" aria-label="The three notes">
        <div className="home-start-head">
          <b>Here is what I wrote down</b>
          <span className="home-muted"> · {startsInWords(start.starts_in)}</span>
        </div>
        <dl className="home-start-notes">
          {(start.notes || []).map((n) => (
            <div key={n.key} className="home-start-note">
              <dt>{n.title}</dt>
              <dd>{n.text}</dd>
            </div>
          ))}
        </dl>
        <div className="home-start-acts">
          <Button size="sm" variant="primary" disabled={busy} onClick={() => press({ act: "yes" })}>
            Yes, start
          </Button>
        </div>
      </div>
    );
  }
  if (!q) return null;
  const send = (text: string) => {
    if (busy) return;
    setFree("");
    press({ act: "answer", q: q.id, text });
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).tagName === "INPUT") return;
    const i = pickKey(e, q.picks.length);
    if (i < 0) return;
    e.preventDefault();
    send(q.picks[i]);
  };
  return (
    <div className="home-start" role="group" aria-label={"Question " + q.n + " of " + q.of} onKeyDown={onKey}>
      {start.late ? <div className="home-muted">{start.words || "Started without the notes: answer any time and the agent is told"}</div> : null}
      <div className="home-start-head">
        <span className="home-muted">
          {q.n} of {q.of} ·{" "}
        </span>
        <b>{q.ask}</b>
        {start.late ? null : <span className="home-muted"> · {startsInWords(start.starts_in)}</span>}
      </div>
      <ol className="home-held home-start-picks">
        {q.picks.map((label, i) => (
          <li key={label}>
            <button type="button" className="home-held-row" disabled={busy} onClick={() => send(label)}>
              <kbd className="home-held-n">{i + 1}</kbd>
              <span className="home-held-label">{label}</span>
            </button>
          </li>
        ))}
      </ol>
      <form
        className="home-start-free"
        onSubmit={(e) => {
          e.preventDefault();
          if (free.trim()) send(free.trim());
        }}
      >
        <input
          className="home-start-input"
          aria-label="Or in your own words"
          placeholder="Or in your own words…"
          value={free}
          maxLength={400}
          disabled={busy}
          onChange={(e) => setFree(e.target.value)}
        />
        <Button size="sm" variant="quiet" disabled={busy} onClick={() => press({ act: "skip" })}>
          Skip the rest
        </Button>
      </form>
    </div>
  );
}

/** A started leg's word on its line: "on Start right", or "has not
 * started" when its agent never began the first stop. Pure. */
export function startRouteWords(start: Pick<LegStart, "route" | "stalled">): string {
  return start.stalled ? "has not started" : "on " + (start.route || "Start right");
}

/** Under a started leg: its route, and the page that shows it working once
 * the route's last stop wrote it; or, when its agent never began, that and
 * what to do. */
export function StartRightDone({ start }: { start: LegStart }) {
  if (start.stalled) {
    return (
      <div className="home-leg-why home-start-done home-leg-warn" role="status">
        {start.stalled}. {start.stalled_how || ""}
      </div>
    );
  }
  return (
    <div className="home-leg-why home-start-done">
      On {start.route || "Start right"}: checks first, then a second agent reviews.
      {start.proof ? (
        <>
          {" "}
          <a href={start.proof} target="_blank" rel="noopener noreferrer">
            See it working
          </a>
        </>
      ) : null}
    </div>
  );
}
