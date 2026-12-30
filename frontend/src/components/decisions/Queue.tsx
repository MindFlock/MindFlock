/** The Needs you queue (SPEC §6.4, T-034): the stack's table of contents,
 * in the column on the left (264 px), or the whole width in List mode with
 * the same card on its right.
 *
 *   head    "Everything that waits on you"
 *   groups  Waiting on you · Stopped or failing · To check · From your list,
 *           each with how many it holds, oldest first inside each [OD-8]
 *   a row   glyph · name · a few words · how long it has waited ("12 min",
 *           the one running time in the view [OD-47])
 *   decided struck through with ✓ where it was, until you leave the view
 *
 * The order is fixed (`stackOrder`); Not now (J) and Back (K) move the
 * highlight along it, they never reorder it. Pure helpers first, for vitest
 * in node. */

import { bandOf, cardName, FAMILY_OF, type DecisionCard, type DecisionFamily } from "../../lib/decisions";
import { agoWords, cardFace, type CardFace } from "../../lib/cardFace";
import { windowName } from "../../lib/windowName";
import { btnClass } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Icon } from "../../icons";
import { DecisionIcon } from "./DecisionIcons";

/** The queue's groups, in their order. */
export type Group = "waiting" | "stopped" | "check" | "yours";
export const GROUPS: readonly Group[] = ["waiting", "stopped", "check", "yours"];

/** A group's heading in the queue (SPEC §6.4). */
export const GROUP_WORDS: Readonly<Record<Group, string>> = {
  waiting: "Waiting on you",
  stopped: "Stopped or failing",
  check: "To check",
  yours: "From your list",
};

/** A group's short word, for the head's parts ("5 waiting · 3 stopped"). */
export const GROUP_SHORT: Readonly<Record<Group, string>> = {
  waiting: "waiting",
  stopped: "stopped",
  check: "to check",
  yours: "from your list",
};

/** The queue's own heading. */
export const QUEUE_HEAD = "Everything that waits on you";

type Groupable = Pick<DecisionCard, "kind"> & { todo?: unknown };

/** Kinds the deck counts as what needs you that SPEC §6.4 still files
 * under Stopped or failing: something broke and will not fix itself (a
 * failed stop, a scheduled run that failed or did not start). */
const STOPPED_KINDS: readonly string[] = ["halted", "unattended"];

/** Which group a card sits in (SPEC §6.4): a to-do of Your list is From
 * your list; a failed stop or a failed scheduled run is Stopped or
 * failing, with the deck's news band (lib/decisions `bandOf`: an agent
 * that closed, a limit, failing checks, a Verify); finished work is To
 * check; the rest is what an agent is stopped on, Waiting on you. */
/** A row of the list on the left (w152): the decision on top — the card's
 * headline, or the server's when it says more (a command after the colon)
 * — and under it the project and the session. Pure. */
export function queueRowWords(card: DecisionCard, name: (t: string) => string, face?: Pick<CardFace, "headline">): { head: string; sub: string } {
  const h = String((face || cardFace(card)).headline || "").trim();
  const w = String(card.want || "").trim();
  const head = (w && h && w.length > h.length && w.startsWith(h)) || !h ? w : h;
  const who = cardName(card, name);
  const project = card.project?.name ? card.project.name.trim() : "";
  return { head, sub: project && project !== who ? project + " \u00b7 " + who : who };
}

export function groupOf(card: Groupable): Group {
  if (card.todo) return "yours";
  if (STOPPED_KINDS.includes(card.kind)) return "stopped";
  const b = bandOf(card);
  return b === "trouble" ? "stopped" : b === "check" ? "check" : "waiting";
}

/** The stack's order: the groups in turn, the oldest card first inside
 * each (a card with no time last in its group); ties keep the order they
 * came in. Pure, stable. */
export function stackOrder<T extends Groupable & Pick<DecisionCard, "since">>(cards: readonly T[]): T[] {
  return cards
    .map((c, i) => ({ c, i, g: GROUPS.indexOf(groupOf(c)), s: c.since > 0 ? c.since : Infinity }))
    .sort((a, b) => a.g - b.g || a.s - b.s || a.i - b.i)
    .map((x) => x.c);
}

/** How many cards each group holds. */
export function groupCounts(cards: readonly Groupable[]): Record<Group, number> {
  const out: Record<Group, number> = { waiting: 0, stopped: 0, check: 0, yours: 0 };
  for (const c of cards) out[groupOf(c)]++;
  return out;
}

/** The head's parts: "5 waiting · 3 stopped · 3 to check · 1 from your
 * list", a group with nothing left out ("" when all are empty). */
export function partsWords(n: Readonly<Record<Group, number>>): string {
  return GROUPS.filter((g) => n[g] > 0)
    .map((g) => n[g] + " " + GROUP_SHORT[g])
    .join(" · ");
}

/** "12 min": how long a card has waited ("now" under a minute; "" with no
 * time). The queue's one running time. */
export function queueAge(since: number, nowMs: number): string {
  return agoWords(since, nowMs).replace(/ ago$/, "").replace(/^just now$/, "now");
}

/** A card decided in this visit: struck through where it was. */
export interface Decided {
  key: string;
  title?: string;
  /** What it was about when no session was ("mac-mini"): the row's name. */
  name?: string;
  /** What was answered ("All good"). */
  words?: string;
  want?: string;
  family: DecisionFamily;
  group: Group;
  since: number;
}

/** One row of the queue: a card that waits, or one decided in this visit. */
export type QueueRow = { live: true; card: DecisionCard } | { live: false; done: Decided };

/** The queue's rows, group by group: the cards that wait, in `cards`'
 * order (the stack's), with the decided ones struck through among them by
 * when they asked. A decided card still in `cards` (the server has not
 * caught up) shows once, as waiting. Pure. */
export function queueGroups(cards: readonly DecisionCard[], decided: readonly Decided[]): Array<{ group: Group; waiting: number; rows: QueueRow[] }> {
  const live = new Set(cards.map((c) => c.key));
  const out: Array<{ group: Group; waiting: number; rows: QueueRow[] }> = [];
  for (const g of GROUPS) {
    const rows: QueueRow[] = cards.filter((c) => groupOf(c) === g).map((card) => ({ live: true as const, card }));
    const waiting = rows.length;
    for (const d of decided) {
      if (d.group !== g || live.has(d.key)) continue;
      const s = d.since > 0 ? d.since : Infinity;
      const at = rows.findIndex((r) => {
        const rs = r.live ? r.card.since : r.done.since;
        return (rs > 0 ? rs : Infinity) > s;
      });
      const row: QueueRow = { live: false, done: d };
      if (at < 0) rows.push(row);
      else rows.splice(at, 0, row);
    }
    if (rows.length) out.push({ group: g, waiting, rows });
  }
  return out;
}

/** The computers the cards are on, with how many each ("" = this one),
 * this computer first: the queue head's filter (S19). Pure. */
export function deviceCounts(cards: readonly Pick<DecisionCard, "device">[]): Array<{ device: string; n: number }> {
  const m = new Map<string, number>();
  for (const c of cards) m.set(c.device || "", (m.get(c.device || "") || 0) + 1);
  return [...m.entries()].map(([device, n]) => ({ device, n })).sort((a, b) => (a.device === "" ? -1 : b.device === "" ? 1 : a.device.localeCompare(b.device)));
}

/** The filter's word for a device scope: undefined = every computer. */
export function deviceWord(device: string | undefined): string {
  return device === undefined ? "All computers" : device || "This computer";
}

/** The queue head's device filter: shown while the cards are on more than
 * one computer, or a filter is on. Sets the stack's scope (the same one a
 * rail device header's count opens). */
export function DeviceFilter({ devices, device, onDevice }: { devices: Array<{ device: string; n: number }>; device: string | undefined; onDevice(d: string | undefined): void }) {
  const m = useMenuTrigger();
  if (devices.length < 2 && device === undefined) return null;
  const total = devices.reduce((a, d) => a + d.n, 0);
  const entries: MenuEntry[] = [
    { id: "all", label: "All computers", shortcut: String(total), onSelect: () => onDevice(undefined) },
    ...devices.map((d) => ({ id: "d:" + d.device, label: deviceWord(d.device), shortcut: String(d.n), onSelect: () => onDevice(d.device) })),
  ];
  return (
    <>
      <button type="button" {...m.triggerProps} className={btnClass("ghost", "sm") + " dc-queue-device"} id="dc-queue-device" title="Show the cards of one computer">
        {deviceWord(device)}
        <Icon name="chev-d" size={12} />
      </button>
      {m.open && <Menu {...m.menuProps} label="Which computer" entries={entries} />}
    </>
  );
}

export interface QueueProps {
  /** The cards that wait, in the stack's order. */
  cards: readonly DecisionCard[];
  /** The card shown now ("" = none). */
  current: string;
  decided: readonly Decided[];
  now: number;
  /** List mode: the queue takes the width, the card sits on its right. */
  full?: boolean;
  onPick(card: DecisionCard): void;
  /** Your list's open to-dos (the foot link's number). */
  /** The head's device filter: the computers every live card is on, the
   * one shown now (undefined = all) and how to pick one. */
  devices?: Array<{ device: string; n: number }>;
  device?: string;
  onDevice?(d: string | undefined): void;
}

export function Queue({ cards, current, decided, now, full = false, onPick, devices, device, onDevice }: QueueProps) {
  const groups = queueGroups(cards, decided);
  return (
    <nav className={"dc-queue-col" + (full ? " is-full" : "")} id="dc-queue-col" aria-label={QUEUE_HEAD}>
      <div className="dc-queue-head">
        <span className="dc-queue-head-words">{QUEUE_HEAD}</span>
        {devices && onDevice && <DeviceFilter devices={devices} device={device} onDevice={onDevice} />}
      </div>
      <ol className="dc-queue" id="dc-queue">
        {groups.map(({ group, waiting, rows }) => [
          <li key={"g:" + group} className="dc-q-band" data-band={group}>
            {GROUP_WORDS[group]}
            {waiting > 0 && <span className="dc-q-band-n"> {waiting}</span>}
          </li>,
          ...rows.map((r) =>
            r.live ? (
              <li key={r.card.key} className={"dc-q" + (r.card.key === current ? " dc-q-now" : "")} data-tone={cardFace(r.card).tone}>
                <button
                  type="button"
                  className="dc-q-btn"
                  aria-current={r.card.key === current ? "true" : undefined}
                  title={queueRowWords(r.card, windowName).head + " \u2014 " + queueRowWords(r.card, windowName).sub}
                  onClick={() => onPick(r.card)}
                >
                  <span className="dc-q-mark" aria-hidden="true">
                    <DecisionIcon family={FAMILY_OF[r.card.kind]} size={14} />
                  </span>
                  {/* The decision on top, the project and session under it (w152). */}
                  <span className="dc-q-name dc-q-head">{queueRowWords(r.card, windowName).head}</span>
                  <span className="dc-q-age">{queueAge(r.card.since, now)}</span>
                  <span className="dc-q-words">{queueRowWords(r.card, windowName).sub}</span>
                </button>
              </li>
            ) : (
              <li key={"done:" + r.done.key} className="dc-q dc-q-done" data-tone="done">
                <span className="dc-q-mark" aria-hidden="true">
                  <Icon name="check" size={14} />
                </span>
                <span className="dc-q-name">{r.done.title ? windowName(r.done.title) : r.done.name || "Done"}</span>
                <span className="dc-q-age" />
                <span className="dc-q-words">
                  <span className="sr-only">Answered: </span>
                  {r.done.words || r.done.want || ""}
                </span>
              </li>
            )
          ),
        ])}
      </ol>
    </nav>
  );
}
