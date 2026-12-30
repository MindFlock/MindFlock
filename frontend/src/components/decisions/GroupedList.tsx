/** Needs you's list column, drawn from the server's one list (SPEC §6.4,
 * T-173): every card that waits on you, in four groups, oldest first in
 * each, under the head "Everything that waits on you 12".
 *
 *   head    "Everything that waits on you" and THE count (lib/oneList)
 *   groups  Waiting on you · Stopped or failing · To check · From your list,
 *           each with its count; the four add up to the head's number
 *   a row   glyph · name · a few words (the server's `short`) · how long it
 *           has waited ("12m")
 *   decided struck through with ✓ where it was, until you leave the view
 *
 * Your list and Your answers are the lower bar's (SPEC §6.4), never also a
 * foot here: the judge read them twice on one screen.
 *
 * The rows are the server's cards, so the list, its heads and every badge
 * are one list and one count. A row opens the view's own card for the same
 * thing (lib/oneList `ownCardFor`); a row the view draws no card for opens
 * its session. Pure helpers first, for vitest in node. */

import { useEffect, useRef, type ReactNode } from "react";
import type { GroupId } from "../../words";
import { GROUPS } from "../../words";
import { groupOfBand, type OneCount, type OneList, type ServerAnswer, type ServerCard } from "../../lib/oneList";
import { windowName } from "../../lib/windowName";
import { Icon, ICON_NAMES, type IconName } from "../../icons";
import { QUEUE_HEAD, queueAge, type Decided } from "./Queue";
import { AfterSteps, answerFor, parseAfter, takeBackable } from "./AfterSteps";
import { btnClass } from "../ui/Button";

/** A row of the column: a server card that waits, or one answered here. */
export type ListRow = { live: true; card: ServerCard } | { live: false; done: Decided; card?: ServerCard };

export interface ListGroup {
  /** A group of today's (waiting, stopped…), or "project:<id>" (w152). */
  id: GroupId | `project:${string}`;
  heading: string;
  /** A project's state word from the server (stuck, you, other, no_finish,
   * on_track, done…), for the page to colour; "" for today's groups. */
  stateWord?: string;
  /** How many wait in it (the server's count, answers here taken off). */
  count: number;
  rows: ListRow[];
}

/** The tone a row's glyph takes, by its group. */
export function rowTone(band: string): "attention" | "failed" | "done" {
  return band === "trouble" ? "failed" : band === "to_check" ? "done" : "attention";
}

/** The glyph the server named, if the icon set has it. */
export function rowGlyph(glyph: string): IconName {
  return (ICON_NAMES as readonly string[]).includes(glyph) ? (glyph as IconName) : "k-question";
}

/** The name a row shows: its session's window name, else what it is about
 * ("Your list", a scheduled run's name). */
export function rowName(card: Pick<ServerCard, "session" | "subject">, nameOf: (t: string) => string = (t) => t): string {
  const t = card.session?.title || "";
  return t ? nameOf(t) : card.subject || "Your list";
}

/** The column's groups: the server's cards by group in the server's order;
 * a card answered here (`answered` holds its id or ref) is drawn struck
 * through where it was, until the same session waits again (one session,
 * one row: its new card replaces the struck one); a decided card
 * the server already dropped stays struck through by when it asked. Every
 * group is returned while it has rows; the counts are `count`'s. Pure. */
export function listGroups(list: Pick<OneList, "cards">, count: Pick<OneCount, "groups">, decided: readonly Decided[], answered: ReadonlySet<string> = new Set()): ListGroup[] {
  const doneBySession = new Map(decided.filter((d) => d.title).map((d) => [d.title as string, d]));
  const used = new Set<Decided>();
  const out: ListGroup[] = [];
  // One session, one row: a session that waits again (a new card, in any
  // group) has no crossed-out row beside it; the new one replaces it.
  const isLive = (c: ServerCard) => !(answered.has(c.ref) || answered.has(c.id));
  const liveTitles = new Set(list.cards.filter(isLive).map((c) => c.session?.title || "").filter(Boolean));
  for (const g of count.groups) {
    const rows: ListRow[] = [];
    for (const card of list.cards) {
      if (groupOfBand(card.band) !== g.id) continue;
      if (!isLive(card)) {
        if (card.session?.title && liveTitles.has(card.session.title)) continue;
        const d = card.session?.title ? doneBySession.get(card.session.title) : undefined;
        if (d) used.add(d);
        rows.push({ live: false, card, done: d || { key: card.id, title: card.session?.title, words: "", want: card.short, family: "question", group: g.id, since: card.since } });
      } else rows.push({ live: true, card });
    }
    for (const d of decided) {
      if (used.has(d) || d.group !== g.id) continue;
      if (d.title && liveTitles.has(d.title)) continue;
      const s = d.since > 0 ? d.since : Infinity;
      const at = rows.findIndex((r) => {
        const rs = r.live ? r.card.since : r.done.since;
        return (rs > 0 ? rs : Infinity) > s;
      });
      const row: ListRow = { live: false, done: d };
      if (at < 0) rows.push(row);
      else rows.splice(at, 0, row);
    }
    if (rows.length) out.push({ id: g.id, heading: g.heading || GROUPS[g.id].word, count: g.count, rows });
  }
  return out;
}

/** The page grouped by project (w152): when any card has a project, one
 * group per project, headed by its name and the server's state, the Projects
 * page's own words ("Invoice export · Waiting on you"; its `state_word` rides
 * along for the colour), its cards in the server's order; the server's `rank`
 * first, else the project with most cards waiting. A proposed finish line is
 * said on the card's point, not here. Rows with no project stay in today's
 * groups, after. No project anywhere: the groups as they are. Pure. */
export function byProject(groups: readonly ListGroup[]): ListGroup[] {
  const projectOf = (r: ListRow) => (r.card && r.card.project && r.card.project.id ? r.card.project : null);
  if (!groups.some((g) => g.rows.some((r) => r.live && projectOf(r)))) return groups.slice();
  const byId = new Map<string, { line: NonNullable<ServerCard["project"]>; rows: ListRow[]; first: number }>();
  const rest: ListGroup[] = [];
  let seen = 0;
  for (const g of groups) {
    const left: ListRow[] = [];
    for (const r of g.rows) {
      const p = projectOf(r);
      if (!p) {
        left.push(r);
        continue;
      }
      const at = byId.get(p.id) || { line: p, rows: [], first: seen++ };
      at.rows.push(r);
      byId.set(p.id, at);
    }
    if (left.length) rest.push({ ...g, rows: left, count: left.filter((r) => r.live).length });
  }
  const rank = (p: { line: { rank?: number } }) => (typeof p.line.rank === "number" ? p.line.rank : Infinity);
  const live = (p: { rows: ListRow[] }) => p.rows.filter((r) => r.live).length;
  const projects = [...byId.entries()]
    .sort(([, a], [, b]) => rank(a) - rank(b) || live(b) - live(a) || a.first - b.first)
    .map(([id, p]): ListGroup => {
      const word = String(p.line.state || "").trim();
      const stateWord = word ? String(p.line.state_word || "").trim() : "";
      return { id: `project:${id}`, heading: p.line.name + (word ? " \u00b7 " + word : ""), stateWord, count: live(p), rows: p.rows };
    });
  return [...projects, ...rest];
}

export interface GroupedListProps {
  list: OneList;
  /** THE count and its groups (lib/oneList `useOneCount`). */
  count: OneCount;
  /** The refs of the card shown now (lib/oneList `refsOf`). */
  current: readonly string[];
  decided: readonly Decided[];
  answered?: ReadonlySet<string>;
  now: number;
  /** List mode: the column takes the width, the card sits on its right. */
  full?: boolean;
  onPick(card: ServerCard): void;
  /** Beside the head (the device filter). */
  filter?: ReactNode;
  /** The refs of cards whose session is closed (in Recently closed): the
   * row says so, as the card does ("theme-toggle was closed."). */
  closed?: ReadonlySet<string>;
  /** Your answers' record (AfterSteps): a struck row says what its answer
   * set in motion (w152). */
  answers?: readonly ServerAnswer[] | null;
  /** Taking an answer back from its struck row, by the row's key, while the
   * deck can (DecisionsView's undo stack). */
  takeBack?: { can(key: string): boolean; go(key: string): void };
}

/** A row's top line (w152): the decision, the server's headline; a failed
 * stop's without the runner's raw line after "failed:" (its card says the
 * cause in plain words). Pure. */
export function rowHead(card: Pick<ServerCard, "headline" | "short" | "kind">): string {
  const h = String(card.headline || card.short || "").trim();
  const m = card.kind === "failed_stop" ? /^(.*?\bfailed):\s+\S/.exec(h) : null;
  return m ? m[1] : h;
}

/** A row's second line (w152): the project and the session ("Invoice
 * export · pdf-layout"), "Closed · " first when its session was closed
 * (its card is kept on purpose: a verdict still goes in, docs/web-ui.md
 * "Steer never dead-ends"). Pure. */
export function rowSub(card: Pick<ServerCard, "session" | "subject" | "ref" | "project">, nameOf: (t: string) => string = (t) => t, closed?: ReadonlySet<string>): string {
  const who = rowName(card, nameOf);
  const project = String(card.project?.name || "").trim();
  const line = project && project !== who ? project + " \u00b7 " + who : who;
  return closed?.has(card.ref) ? "Closed \u00b7 " + line : line;
}

export function GroupedList({ list, count, current, decided, answered, now, full = false, onPick, filter, closed, answers, takeBack }: GroupedListProps) {
  const groups = byProject(listGroups(list, count, decided, answered));
  const cur = new Set(current);
  const navRef = useRef<HTMLElement>(null);
  const curKey = current.join("\n");
  // One "current" row: the keyboard outline follows the card that is open.
  // After J or an answer it stayed on the row that was pressed while
  // another card was open (judge 11, finding 10).
  useEffect(() => {
    const nav = navRef.current;
    const active = typeof document !== "undefined" ? document.activeElement : null;
    if (!nav || !active || !nav.contains(active) || !(active as HTMLElement).classList?.contains("dc-q-btn")) return;
    if (active.getAttribute("aria-current") === "true") return;
    const now = nav.querySelector<HTMLButtonElement>('.dc-q-btn[aria-current="true"]');
    if (now) now.focus({ preventScroll: true });
    else (active as HTMLElement).blur();
  }, [curKey]);
  return (
    <nav ref={navRef} className={"dc-queue-col" + (full ? " is-full" : "")} id="dc-queue-col" aria-label={QUEUE_HEAD}>
      <div className="dc-queue-head">
        <span className="dc-queue-head-words">
          {QUEUE_HEAD}
          <span className="dc-q-band-n" id="dc-queue-count">
            {" "}
            {count.count}
          </span>
        </span>
        {filter}
      </div>
      <ol className="dc-queue" id="dc-queue">
        {groups.map(({ id, heading, stateWord, count: n, rows }) => [
          <li key={"g:" + id} className="dc-q-band" data-band={id} data-state={stateWord || undefined}>
            {heading}
            {n > 0 && <span className="dc-q-band-n"> {n}</span>}
          </li>,
          ...rows.map((r) => {
            if (r.live) {
              const c = r.card;
              const now_ = cur.has(c.ref);
              return (
                <li key={c.id} className={"dc-q" + (now_ ? " dc-q-now" : "")} data-tone={rowTone(c.band)} data-ref={c.ref}>
                  <button type="button" className="dc-q-btn" aria-current={now_ ? "true" : undefined} title={rowHead(c) + " \u2014 " + rowSub(c, windowName, closed)} onClick={() => onPick(c)}>
                    <span className="dc-q-mark" aria-hidden="true">
                      <Icon name={rowGlyph(c.glyph)} size={14} />
                    </span>
                    {/* The decision on top, its project and session under it (w152). */}
                    <span className="dc-q-name dc-q-head">{rowHead(c)}</span>
                    <span className="dc-q-age">{queueAge(c.since, now)}</span>
                    <span className="dc-q-words">{rowSub(c, windowName, closed)}</span>
                  </button>
                </li>
              );
            }
            const name = r.done.title ? windowName(r.done.title) : r.card ? rowName(r.card, windowName) : r.done.name || "Done";
            const said = answerFor({ card: r.card, title: r.done.title, since: r.done.since }, answers);
            const steps = parseAfter(said?.after);
            const back = !!takeBack && takeBackable(takeBack.can(r.done.key), steps);
            return (
              <li key={"done:" + (r.card?.id || r.done.key)} className={"dc-q dc-q-done" + (steps.length || back ? " has-after" : "")} data-tone="done">
                <span className="dc-q-mark" aria-hidden="true">
                  <Icon name="check" size={14} />
                </span>
                <span className="dc-q-name">{name}</span>
                <span className="dc-q-age" />
                <span className="dc-q-words">
                  <span className="sr-only">Answered: </span>
                  {r.done.words || r.done.want || r.card?.short || ""}
                </span>
                {steps.length > 0 && <AfterSteps steps={steps} now={now} />}
                {back && (
                  <button type="button" className={btnClass("quiet", "sm") + " dc-q-takeback"} title={"Takes back your answer to " + name + "; it is back on your list"} onClick={() => takeBack!.go(r.done.key)}>
                    Take it back
                  </button>
                )}
              </li>
            );
          }),
        ])}
      </ol>
    </nav>
  );
}
