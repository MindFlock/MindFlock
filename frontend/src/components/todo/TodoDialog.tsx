/** The To-do board — the list of what waits on you with the picked item
 * whole beside it (docs/web-ui.md "Decisions: what waits on you, in one
 * place") — and your own list's views. No dialog any more: both live in
 * Decisions (components/decisions/DecisionsView), which mounts these.
 *
 * `TodoBoard` is the two-pane body: on the left the groups (a group with
 * nothing in it is not drawn), on the right the picked item whole.
 *  1. Needs you — lib/waiting's needs group (the rows an agent or route is
 *     stopped on), most urgent first; every one a calm TodoRow: name, one
 *     chip, one line of what it asks, ONE action (the stop's own first: 1 Yes,
 *     Done, Retry, Carry on) and a ⋯ that shows the rest in place;
 *  2. Ready to check — lib/waiting's check group, one line each;
 *  3. Your list + Watching — the To-do extension's own `list` surface,
 *     mounted with `ctx.embedded = true, calm = true` (TodoListEmbed).
 * Decisions' List mode is this board with groups 1–2; its "Your list" and
 * "History" tabs are this board with group 3 (`ListView`).
 * "Start here · 1 of 6 that need you" heads the picked Needs-you item.
 *
 * A target, when there is one, is a row key or session title to pick, or one
 * of your list's views ("todo:list", "couldnt-do", "leftovers",
 * "todo:history" — `viewForTarget`). */

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import type { NeedsYouRow } from "../../lib/needsYou";
import { NEED_YOU_COUNT_CLASS } from "../../lib/stateWords";
import { todoTally, YOUR_LIST } from "../../lib/todoHub";
import { useTodoBadge } from "./useTodoBadge";
import { extensionEnabled, hostVersion, subscribeHost } from "../../extensions/host";
import { TODO_EXT_ID } from "../../lib/todoExt";
import { TodoRow } from "./TodoRow";
import { type DialogTab } from "../ui/DialogTabs";
import { BlockingDetail } from "./BlockingDetail";
import { TodoListEmbed, type TodoListControls } from "./TodoListEmbed";
import { CheckCardDetail, ReadyToCheckList, type ReviewCard } from "./review";
import { CouldntDoView } from "./CouldntDoView";
import { COULDNT_DO_TODO_TARGET as COULDNT_DO_VIEW, useCouldntDo } from "../../lib/couldntDo";
import { TIDY_INTRO, TIDY_TODO_TARGET as TIDY_VIEW } from "../tidy/tidyModel";
import { usePagesChunk } from "../../lib/pagesChunk";
import { useLeftovers } from "../tidy/useLeftovers";
import { leftoverCount as countLeftovers } from "../tidy/tidyModel";
import { focusLead, startIndex, useWaiting, checkKey, type WaitingList } from "../../lib/waiting";
import { btnClass } from "../ui/Button";

/** What is selected on the left. */
export type TodoPick =
  | { group: "blocking"; key: string }
  | { group: "ready"; id: string }
  | { group: "yours"; id: string }
  | null;

/** The pick a target names (a row key, a session title, "run:<id>", a
 * check card's "check:<id>"), in THE order: the first item it names. */
export function pickForTarget(
  rows: readonly NeedsYouRow[],
  cards: readonly Pick<ReviewCard, "id" | "session">[],
  target: string | null | undefined
): TodoPick {
  const items = [
    ...rows.map((r) => ({ key: r.key, title: r.title || "", row: r })),
    ...cards.map((c) => ({ key: checkKey(c.id), title: c.session || "" })),
  ];
  const at = startIndex(items, target);
  if (at < 0) return null;
  return at < rows.length ? { group: "blocking", key: rows[at].key } : { group: "ready", id: cards[at - rows.length].id };
}

/** The to-do a target names ("todo:<id>" → "<id>"), else "". Pure. */
export function todoOfTarget(target: string | null | undefined): string {
  const t = String(target || "");
  return t.startsWith("todo:") ? t.slice(5) : "";
}

/** What stays selected as the lists change: the pick while it is still
 * there, else the first Needs-you row, else the first card to check, else
 * none (a to-do of yours stays until the list says it is gone). */
export function settlePick(
  pick: TodoPick,
  rows: readonly Pick<NeedsYouRow, "key">[],
  cards: readonly Pick<ReviewCard, "id">[]
): TodoPick {
  if (pick?.group === "blocking" && rows.some((r) => r.key === pick.key)) return pick;
  if (pick?.group === "ready" && cards.some((c) => c.id === pick.id)) return pick;
  if (pick?.group === "yours") return pick;
  if (rows.length) return { group: "blocking", key: rows[0].key };
  if (cards.length) return { group: "ready", id: cards[0].id };
  return null;
}

/** The view of finished sessions to tidy up: ONE name, the tab's. */
export const LEFT_OVER = "Left over";
export { YOUR_LIST };
export const COULDNT_DO_INTRO = "Tasks an agent couldn’t finish, and why — to try again later.";
/** The "?" beside My list's title. */
export const TODO_HELP =
  "Your own to-dos and notes, and the ones agents asked of you. " +
  "Left over holds finished agent sessions you can tidy up; Couldn’t do, tasks an agent couldn’t finish; History, what your list did. " +
  "What agents are waiting on is in Needs you.";

export type TodoView = "todo" | "couldnt" | "leftovers" | "history";

/** The view a dialog target opens on (null: keep the current one). */
export function viewForTarget(target: string | null | undefined): TodoView | null {
  if (target === COULDNT_DO_VIEW) return "couldnt";
  if (target === TIDY_VIEW) return "leftovers";
  if (target === "todo:history") return "history";
  return null;
}

/** Focus your list's Add box (it leads the list), wherever it is scrolled. */
export function focusAddBox(root: string) {
  setTimeout(() => {
    const box = document.querySelector<HTMLInputElement>(root + " .mfx-todo-add input");
    box?.scrollIntoView({ block: "nearest" });
    box?.focus();
  }, 30);
}

export interface TodoBoardProps {
  /** Which groups it draws. */
  parts: { needs?: boolean; check?: boolean; yours?: boolean };
  /** Your list's tab (History lists only its past). */
  listTab?: "todo" | "history";
  /** The item to start on (a door's target); `nonce` makes a repeat new. */
  target?: string | null;
  nonce?: number;
  /** Called before a row leaves for elsewhere (a session, the Map). */
  leave(): void;
  /** The list to draw (Decisions passes its scoped one); default: all. */
  list?: WaitingList;
  /** Shown when nothing is waiting. */
  emptyWords?: string;
  /** Told the session of the picked Needs-you row or card to check ("" for
   * none): Decisions' rail follows it (lib/decisionsPick). */
  onFront?(title: string): void;
  /** A group drawn between Needs you and Ready to check (Decisions' List:
   * "Stopped or failing"), and how many rows it holds (for the empty line). */
  middle?: ReactNode;
  middleCount?: number;
}

/** The two panes: the groups on the left, the picked item on the right. */
export function TodoBoard({ parts, listTab = "todo", target, nonce, leave, list: given, emptyWords, onFront, middle, middleCount = 0 }: TodoBoardProps) {
  const all = useWaiting();
  const list = given || all;
  const rows = parts.needs ? list.needs : NO_ROWS;
  const cards = parts.check ? list.checks : NO_CARDS;
  const hist = listTab === "history";
  const [flash, setFlash] = useState<string | null>(null);
  const [pick, setPick] = useState<TodoPick>(() => pickForTarget(rows, cards, target));
  const shown = useMemo(() => (hist ? settlePick(pick, [], []) : settlePick(pick, rows, cards)), [hist, pick, rows, cards]);

  // Your list draws a picked to-do into this pane element (TodoListEmbed).
  const [listHost, setListHost] = useState<HTMLDivElement | null>(null);
  const [listCtl, setListCtl] = useState<TodoListControls | null>(null);
  const onListPick = useCallback((id: string | null) => {
    setPick((p) => (id ? { group: "yours", id } : p?.group === "yours" ? null : p));
  }, []);
  // Picking a Needs-you row or a card un-picks the to-do on the left.
  const pickHere = (next: TodoPick) => {
    setPick(next);
    listCtl?.pick?.(null);
  };
  // A to-do named by the target ("todo:<id>", Needs you's row for it): that
  // to-do is the one opened, not the list's first.
  const todoTarget = todoOfTarget(target);
  useEffect(() => {
    if (!parts.yours || hist || !todoTarget || !listCtl?.pick) return;
    listCtl.pick(todoTarget);
    // Only when the target (or its nonce) changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [todoTarget, nonce, listCtl]);
  // Nothing waiting: open the first to-do.
  const nothingShown = shown === null;
  const autoFirst = useRef(false);
  useEffect(() => {
    if (!parts.yours || !nothingShown || hist || !listCtl?.pick || todoTarget) {
      autoFirst.current = false;
      return;
    }
    if (autoFirst.current) return;
    autoFirst.current = true;
    listCtl.pick("first");
  }, [parts.yours, nothingShown, hist, listCtl, todoTarget]);

  // A target arriving while open (the bell's line, a rail chip): pick and
  // flash its item.
  useEffect(() => {
    const hit = pickForTarget(rows, cards, target);
    if (!hit) return;
    setPick(hit);
    const k = hit.group === "blocking" ? hit.key : hit.group === "ready" ? checkKey(hit.id) : "";
    setFlash(k);
    // Picked from elsewhere (the rail): its row is scrolled into view.
    const f = requestAnimationFrame(() =>
      document
        .querySelector<HTMLElement>(".todo-list .todo-row.is-selected, .todo-list .rv-row.selected")
        ?.scrollIntoView({ block: "nearest" })
    );
    const t = setTimeout(() => setFlash(null), 1600);
    return () => {
      clearTimeout(t);
      cancelAnimationFrame(f);
    };
    // Only when the target (or its nonce) changes — not on every refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target, nonce]);

  const selRow = shown?.group === "blocking" ? rows.find((r) => r.key === shown.key) : undefined;
  const frontTitle = selRow ? selRow.title || "" : shown?.group === "ready" ? cards.find((c) => c.id === shown.id)?.session || "" : "";
  useEffect(() => {
    onFront?.(frontTitle);
  }, [frontTitle, onFront]);
  const empty = rows.length === 0 && cards.length === 0 && middleCount === 0;
  const at = selRow ? rows.indexOf(selRow) : -1;
  const lead = selRow ? focusLead(at, rows.length) : null;
  // Nothing waiting: ONE line, one column — not a "nothing" on each side.
  if (parts.needs && !parts.yours && empty)
    return (
      <div className="todo-body is-empty" data-layout="list">
        <p className="todo-empty-line muted" id="todo-list-empty">
          {emptyWords || "Nothing needs you right now. When an agent stops for you or finishes work to check, it shows up here."}
        </p>
      </div>
    );
  return (
    <div className="todo-body" data-layout="list">
      <div className="todo-list" aria-label={parts.needs ? "What waits on you" : YOUR_LIST}>
        {parts.needs && rows.length > 0 && (
          // Headed like Ready to check under it: the tab above holds both
          // groups, so each says what it is (its count is THE count).
          <section className="todo-group todo-blocking" id="todo-group-blocking" aria-labelledby="todo-group-blocking-h">
            <h2 className="todo-group-head mf-section-label" id="todo-group-blocking-h">
              Needs you
              <span className={"todo-count " + NEED_YOU_COUNT_CLASS}>{list.count}</span>
            </h2>
            {rows.map((r) => (
              <TodoRow
                key={r.key}
                it={r}
                selected={shown?.group === "blocking" && shown.key === r.key}
                flashing={flash === r.key}
                onSelect={() => pickHere({ group: "blocking", key: r.key })}
                leave={leave}
              />
            ))}
          </section>
        )}
        {parts.needs && middle}
        {parts.check && cards.length > 0 && (
          <section className="todo-group" id="todo-group-ready" aria-labelledby="todo-group-ready-h">
            <h2 className="todo-group-head mf-section-label" id="todo-group-ready-h">
              Ready to check
              <span className="todo-count is-quiet">{cards.length}</span>
            </h2>
            <ReadyToCheckList
              cards={cards}
              selectedId={shown?.group === "ready" ? shown.id : null}
              onSelect={(id) => pickHere({ group: "ready", id })}
            />
          </section>
        )}
        {parts.yours && (
          <section className="todo-group todo-yours" id="todo-group-yours">
            <TodoListEmbed tab={listTab} onClose={leave} pane={{ host: listHost, onPick: onListPick, onControls: setListCtl }} calm />
          </section>
        )}
      </div>
      <div className="todo-detail-pane" aria-live="polite">
        {lead && (
          <div className="todo-focus-lead" id="todo-focus-lead">
            <span className="todo-focus-label">{lead.label}</span>
            {lead.of && <span className="muted">{lead.of}</span>}
          </div>
        )}
        {selRow ? (
          <BlockingDetail it={selRow} leave={leave} />
        ) : shown?.group === "ready" ? (
          <CheckCardDetail id={shown.id} onClose={() => setPick(null)} />
        ) : shown?.group === "yours" ? null : (
          <div className="todo-detail-empty muted" id="todo-detail-empty">
            {/* History: the list says when it is empty; nothing to point at. */}
            {hist ? null : "Pick something on the left to see it here."}
          </div>
        )}
        {/* The extension's own DOM goes in here (ctx.detailHost); React
            renders nothing inside it. */}
        {parts.yours && <div className="todo-ext-detail" id="todo-ext-detail" ref={setListHost} hidden={shown?.group !== "yours"} />}
      </div>
    </div>
  );
}
const NO_ROWS: NeedsYouRow[] = [];
const NO_CARDS: ReviewCard[] = [];

/** Your list's views as tabs — the one strip, in My list's dialog and in
 * Decisions alike. */
export function useListTabs(): DialogTab[] {
  // Re-read when the extensions sync (Decisions can mount before they do).
  useSyncExternalStore(subscribeHost, hostVersion, hostVersion);
  const extOn = extensionEnabled(TODO_EXT_ID);
  const open = todoTally(0, useTodoBadge()).open;
  const couldntCount = useCouldntDo().data?.open ?? 0;
  const leftoverCount = countLeftovers(useLeftovers().data);
  return [
    {
      key: "todo",
      label: YOUR_LIST,
      count: open,
      id: "todo-yours-tab",
      disabled: !extOn,
      title: extOn ? "Your own to-dos and notes, and the ones agents asked of you" : "Your list is the To-do extension's — it is turned off",
    },
    { key: "couldnt", label: "Couldn’t do", count: couldntCount, id: "todo-couldnt", title: COULDNT_DO_INTRO },
    { key: "leftovers", label: LEFT_OVER, count: leftoverCount, id: "todo-leftovers", title: TIDY_INTRO },
    {
      key: "history",
      label: "History",
      id: "todo-history",
      disabled: !extOn,
      title: extOn ? "Your list's history: to-dos checked off or dismissed" : "History is the To-do extension's — it is turned off",
    },
  ];
}

/** One of your list's views, drawn. `target`: a session a pick brought
 * here (lib/decisionsPick) — its item is picked and shown. */
export function ListView({ view, leave, target = "", nonce = 0 }: { view: TodoView; leave(): void; target?: string; nonce?: number }) {
  if (view === "couldnt") return <CouldntDoView onLeave={leave} target={target} nonce={nonce} />;
  if (view === "leftovers") return <TidySlot onLeave={leave} target={target} nonce={nonce} />;
  return <TodoBoard parts={{ yours: true }} listTab={view === "history" ? "history" : "todo"} leave={leave} target={target} nonce={nonce} />;
}

/** Leftovers: TidyView loads with the pages that load on first open
 * (lazyPages.ts, SPEC §16), and is drawn the moment that chunk is in. */
function TidySlot(props: { onLeave(): void; target: string; nonce: number }) {
  const pages = usePagesChunk(true);
  if (!pages) return null; // on its way (lib/pagesChunk)
  const { TidyView } = pages;
  return <TidyView {...props} />;
}

/** "+ Add": straight to your list's Add box. */
export function AddDoor({ onAdd, id = "todo-add-door" }: { onAdd(): void; id?: string }) {
  useSyncExternalStore(subscribeHost, hostVersion, hostVersion);
  const extOn = extensionEnabled(TODO_EXT_ID);
  return (
    <button
      type="button"
      className={btnClass("secondary", "md") + " todo-add-door"}
      id={id}
      disabled={!extOn}
      title={extOn ? "Add a to-do or a note for later — it goes on your list" : "Your list is the To-do extension's — it is turned off"}
      onClick={onAdd}
    >
      + Add
    </button>
  );
}
