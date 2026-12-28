/** New: several lines are several sessions (T-175, SPEC §8.4.1, decision
 * 86). As soon as the box holds two or more tasks, a block under it offers
 * a two-way switch of equal weight:
 *
 *   [ 3 sessions, one per line | One session with all 3 lines ]
 *     1  mindflock/add-health-endpoint   add a /health endpoint …
 *     2  mindflock/rate-limit-password   rate-limit the password reset …
 *     3  mindflock/show-plan-name        show the plan name on the billing …
 *
 * With the first chosen the title is "3 new sessions" and the button "Start
 * 3 sessions ↵"; with the second one session gets every line. Nothing starts
 * before the person has seen the count.
 *
 * What a task is: the Dispatch engine's own rule for what belongs together
 * (backend/web/core/prompt_router.py `_blocks`, mirrored by `lineBlocks`
 * below and pinned to it by one shared table of cases,
 * __tests__/fixtures/line_blocks.json, which tests/unit/test_line_blocks.py
 * runs through the Python and manyLines.test.ts through this). A fenced
 * block, indented lines, lines that read as code, a log or a stack trace,
 * the list after a line ending in ":" and a line that carries the one before
 * on ("because …") stay with the line they belong to. So pasted code, or one
 * prompt with line breaks, never becomes several sessions by accident.
 *
 * Which side is preselected: lines you typed → several; text pasted in one
 * go that has a blank line, indentation or a code fence → one session (a
 * pasted prompt is usually one task). A click on the switch wins until the
 * box is emptied.
 *
 * The start goes through POST /api/instances/batch (one start path for each
 * task, the gate asked once). Past this computer's room (GET
 * /api/memory/capacity `room`) the block says how many start now and that
 * the rest wait their turn.
 *
 * Each row can have its own project (lib/linePlaces): a line whose words
 * point at another one says so on its row, "Looks like acme-api · Start it
 * in acme-api"; picked, it reads "in acme-api · Undo" and starts there. */

import { useCallback, useEffect, useRef, useState, type ClipboardEvent } from "react";
import { Icon } from "../../icons";
import { inPlace, looksLike, startItIn, UNDO_PLACE, type LinePick } from "../../lib/linePlaces";
import { Segment } from "../ui/Segment";
import "./manyLines.css";

// ---- What belongs together (the Dispatch engine's no-model rule) --------

/** A line that starts a fenced block (or ends one). */
const FENCE_RE = /^\s*(```|~~~)/;
/** A list item: "- x", "* x", "• x", "1. x", "2) x". */
const BULLET_RE = /^\s*(?:[-*\u2022+]|\d{1,3}[.)])\s+\S/;
/** A line that reads as code, a command, a log or a stack trace. */
const CODEISH_RE =
  /^(?:Traceback \(most recent call last\)|File "|at \S+\(|\w*(?:Error|Exception|Warning)\b[:(]|\$ |>>> |\.\.\. |[{}[\]()<>#=|/\\@`~;]|\d+\s*[:|] )|[{};]\s*$|=>|->|::|==|!=|\w\(\)/;
/** A line that carries on the sentence before it. */
const CARRY_RE = /^(?:because|since|so that|which|that|but|or|with|where|when|while|unless|until|e\.g\.|i\.e\.|for example)\b/i;
/** A line ending like this asks for what follows (a list, a snippet). */
const OPENS_RE = /[:,(\[{\\-]\s*$/;

/** The box's lines, grouped: each group is one line that reads as a task
 * of its own, then the lines that belong to it. The mirror of
 * prompt_router._blocks, line for line. */
export function lineBlocks(text: string): string[][] {
  const groups: string[][] = [];
  let fenced = false;
  let blank = false;
  let intro = false;
  for (const raw of String(text || "").replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (FENCE_RE.test(line)) {
      if (!groups.length) groups.push([]);
      groups[groups.length - 1].push(line);
      fenced = !fenced;
      blank = false;
      continue;
    }
    if (fenced) {
      groups[groups.length - 1].push(line);
      continue;
    }
    if (!line.trim()) {
      blank = true;
      continue;
    }
    const last = groups.length ? groups[groups.length - 1] : null;
    const prev = last && last.length ? last[last.length - 1] : "";
    const indented = line[0] === " " || line[0] === "\t";
    const bullet = BULLET_RE.test(line);
    const carries =
      groups.length > 0 &&
      (indented || CODEISH_RE.test(line.trim()) || (bullet && intro) || (!blank && !bullet && (OPENS_RE.test(prev) || CARRY_RE.test(line))));
    if (carries) {
      if (blank) groups[groups.length - 1].push("");
      groups[groups.length - 1].push(line);
    } else {
      groups.push([line]);
      intro = line.endsWith(":");
    }
    if (line.endsWith(":")) intro = true;
    blank = false;
  }
  return groups.filter((g) => g.some((x) => x.trim()));
}

/** The tasks the box holds: one per group, its lines kept. */
export function lineTasks(text: string): string[] {
  return lineBlocks(text)
    .map((g) => g.join("\n").replace(/^\n+|\n+$/g, ""))
    .filter((t) => /[A-Za-z0-9]/.test(t));
}

/** The box's non-empty lines (what "One session with all 5 lines" counts). */
export function lineCount(text: string): number {
  return String(text || "")
    .split(/\r?\n/)
    .filter((l) => l.trim()).length;
}

/** Text pasted in one go reads as ONE prompt when it has a blank line,
 * indentation or a code fence (and more than one line). */
export function pastedAsOne(pasted: string): boolean {
  const t = String(pasted || "").replace(/\r\n/g, "\n");
  if (t.split("\n").filter((l) => l.trim()).length < 2) return false;
  return /\n[ \t]*\n/.test(t.trim()) || /^[ \t]+\S/m.test(t) || /^\s*(```|~~~)/m.test(t);
}

// ---- The words ---------------------------------------------------------

/** Most sessions one Start makes (session_create.BATCH_MAX). */
export const MANY_MAX = 20;

export const manyTitle = (n: number) => n + " new sessions";
export const MANY_PURPOSE = "One per line. Each starts on its own branch.";
export const manyStartLabel = (n: number) => "Start " + n + " sessions";
export const manyOption = (n: number) => n + " sessions, one per line";
export const oneOption = (lines: number) => "One session with all " + lines + " lines";

/** How many of `n` start now, given this computer's room (null = no limit
 * known). The first always starts: the person asked for it. */
export function startNowCount(n: number, room: number | null | undefined): number {
  if (room === null || room === undefined || !Number.isFinite(room)) return n;
  return Math.max(1, Math.min(n, Math.floor(room)));
}

/** The line when not all of them fit now, else "". */
export function waitWords(n: number, room: number | null | undefined): string {
  const now = startNowCount(n, room);
  if (now >= n) return "";
  const rest = n - now;
  const tail = rest === 1 ? "the other one waits its turn and starts by itself." : "the other " + rest + " wait their turn and start by themselves.";
  return now + " at a time is the limit on this computer now; " + tail;
}

/** The line when there are more tasks than one Start makes, else "". */
export function overMaxWords(n: number): string {
  return n > MANY_MAX ? MANY_MAX + " sessions at once is the most. Remove some lines, or start one session with all of them." : "";
}

/** The toast after a batch: how many, how many of them wait their turn
 * (first, so a toast cut to one line still says it), then the names. */
export function startedWords(titles: readonly string[], waiting: number): string {
  const wait = waiting > 0 ? " (" + waiting + (waiting === 1 ? " waits its turn" : " wait their turn") + ")" : "";
  return "Started " + titles.length + " sessions" + wait + ": " + titles.join(", ");
}

// ---- The state ---------------------------------------------------------

export type ManyChoice = "many" | "one";

export type ManyLinesState = {
  /** The tasks the box holds (≥ 2: the switch shows). */
  tasks: string[];
  /** Its non-empty lines. */
  lines: number;
  /** The switch shows (two or more tasks). */
  shown: boolean;
  choice: ManyChoice;
  /** Several sessions will start (shown, and the first side chosen). */
  many: boolean;
  choose(c: ManyChoice): void;
  /** The box's onPaste: a pasted prompt defaults to one session. */
  onPaste(e: ClipboardEvent<HTMLTextAreaElement>): void;
  /** Words put in by a button (saved text, a shared file): they belong to
   * the task already there, so the box defaults to one session. */
  keepOne(): void;
};

/** The choice the person sees before Start: their click, else what the
 * text says (a pasted prompt → one, typed lines → several). */
export function effectiveChoice(picked: ManyChoice | null, pastedOne: boolean): ManyChoice {
  return picked ?? (pastedOne ? "one" : "many");
}

export function useManyLines(text: string, off = false): ManyLinesState {
  const [picked, setPicked] = useState<ManyChoice | null>(null);
  const [pastedOne, setPastedOne] = useState(false);
  const empty = !text.trim();
  // An emptied box forgets both: the next text decides afresh.
  useEffect(() => {
    if (empty) {
      setPicked(null);
      setPastedOne(false);
    }
  }, [empty]);
  const tasks = off ? [] : lineTasks(text);
  const shown = tasks.length >= 2;
  const choice = effectiveChoice(picked, pastedOne);
  const onPaste = useCallback((e: ClipboardEvent<HTMLTextAreaElement>) => {
    const got = e.clipboardData?.getData("text/plain") || e.clipboardData?.getData("text") || "";
    if (pastedAsOne(got)) setPastedOne(true);
  }, []);
  const keepOne = useCallback(() => setPastedOne(true), []);
  return {
    tasks,
    lines: lineCount(text),
    shown,
    choice,
    many: shown && choice === "many",
    choose: setPicked,
    onPaste,
    keepOne,
  };
}

/** This computer's room for more sessions now (GET /api/memory/capacity),
 * read when the block first shows; null = no limit known. */
export function useRoom(shown: boolean, read: () => Promise<{ room?: number | null }>): number | null {
  const [room, setRoom] = useState<number | null>(null);
  const asked = useRef(false);
  useEffect(() => {
    if (!shown) {
      asked.current = false;
      return;
    }
    if (asked.current) return;
    asked.current = true;
    let live = true;
    read()
      .then((c) => {
        if (live) setRoom(typeof c?.room === "number" ? c.room : null);
      })
      .catch(() => {
        if (live) setRoom(null);
      });
    return () => {
      live = false;
    };
  }, [shown, read]);
  return room;
}

// ---- The block ---------------------------------------------------------

/** A line's place (lib/linePlaces): the other project its words point at,
 * and the one the person put it in (it starts there). */
export type LinePlace = { other: LinePick | null; picked: LinePick | null };

export type ManyLinesProps = {
  state: ManyLinesState;
  /** The branch (or name) each task's session gets, in task order. */
  names: readonly string[];
  room: number | null;
  /** Each task's place, in task order. */
  places?: readonly LinePlace[];
  onPlace?(i: number, pick: LinePick | null): void;
};

/** A row's place: "in acme-api · Undo" once picked, else "Looks like
 * acme-api · Start it in acme-api" when its words point elsewhere. */
function RowPlace({ place, onPlace }: { place?: LinePlace; onPlace(pick: LinePick | null): void }) {
  if (place?.picked)
    return (
      <span className="ml-place is-picked">
        <Icon name="folder" size={12} />
        <b>{inPlace(place.picked.name)}</b>
        <button type="button" className="linklike ml-place-undo" onClick={() => onPlace(null)}>
          {UNDO_PLACE}
        </button>
      </span>
    );
  if (!place?.other) return null;
  const other = place.other;
  return (
    <span className="ml-place">
      <span className="muted">{looksLike(other.name)}</span>
      <button type="button" className="linklike ml-place-pick" title={other.path} onClick={() => onPlace(other)}>
        {startItIn(other.name)}
      </button>
    </span>
  );
}

/** The block under the box: the switch, then one row per task (number,
 * branch, task) or the one-session line. Draws nothing for one task. */
export function ManyLines({ state, names, room, places, onPlace }: ManyLinesProps) {
  if (!state.shown) return null;
  const n = state.tasks.length;
  const over = overMaxWords(n);
  const wait = state.many && !over ? waitWords(n, room) : "";
  return (
    <div className="ml-block" id="new-many" data-many={state.many ? "many" : "one"}>
      <div className="ml-head">
        <Segment<ManyChoice>
          label="How many sessions"
          className="ml-seg"
          value={state.choice}
          onChange={state.choose}
          options={[
            { value: "many", label: manyOption(n), id: "new-many-each" },
            { value: "one", label: oneOption(state.lines), id: "new-many-one" },
          ]}
        />
        <span className="ml-note">{state.many ? "each on its own branch, with the choices below" : "one branch; the agent gets every line"}</span>
      </div>
      {state.many && (
        <ol className="ml-rows" aria-label="What will start">
          {state.tasks.map((t, i) => {
            const [first, ...rest] = t.split("\n");
            const more = rest.filter((x) => x.trim()).length;
            return (
              <li className="ml-row" key={i}>
                <span className="ml-n">{i + 1}</span>
                <span className="ml-name" title={names[i] || ""}>
                  {names[i] || ""}
                </span>
                <span className="ml-task" title={t}>
                  {first}
                  {more > 0 && <span className="ml-more"> · and {more === 1 ? "1 more line" : more + " more lines"}</span>}
                </span>
                {onPlace && <RowPlace place={places?.[i]} onPlace={(pick) => onPlace(i, pick)} />}
              </li>
            );
          })}
        </ol>
      )}
      {(over || wait) && (
        <p className={"ml-wait" + (over ? " ml-over" : "")} id="new-many-wait" role={over ? "alert" : undefined}>
          <Icon name={over ? "x" : "queue"} size={14} />
          <span>{over || wait}</span>
        </p>
      )}
    </div>
  );
}
