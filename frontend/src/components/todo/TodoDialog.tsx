/** The To-do dialog — work coming back to you (docs/vision/todo.md).
 *
 * Intake is work coming in; To-do is work coming back: the top bar's item
 * right after Intake, Alt+T, the palette's "To-do…", voice "open To-do", the
 * due reminder's "Open the To-do list" and the sidebar To-do bar's Open all
 * land here (lib/todoHub `openTodo`) — unless the person pinned the old grid
 * pane instead.
 *
 * Calm by default (the A/B in ~/MindFlock/ux-lab/orla-ab/TODO-REPORT.md):
 * every waiting item is ONE calm row — its name, one chip, one line of what
 * it asks, ONE action (the stop's own first: 1 Yes, Done, Retry, Carry on)
 * and a ⋯ that shows the rest in place — most urgent first (lib/todoLayout
 * byUrgency). Left, the list in groups (a group with nothing in it is not
 * drawn):
 *  1. Need you — the Needs-you rows an agent or route is stopped on
 *     (lib/todoHub BLOCKING_KINDS);
 *  2. Ready to check — check cards (components/todo/review), one line each;
 *  3. Your list + Watching — the To-do extension's own `list` surface,
 *     mounted here with `ctx.embedded = true, calm = true` (TodoListEmbed):
 *     its Add box first, no tab strip of its own (History is a tab here).
 * Right, the picked item whole — "Start here · 1 of 6 that need you" over
 * the most urgent one, then every choice: a Blocking row's stop and doors, a
 * check card with its verdict bar, or one of your to-dos (the extension
 * draws a picked row's card into the pane, `ctx.detailHost`). With nothing
 * blocked or to check, your first to-do opens there.
 *
 * "One thing at a time" (the head's ⋯, remembered: lib/todoLayout) is the
 * other layout: the picked item whole on top, the three groups folded under
 * it with their counts (TodoFold).
 *
 * The frame is every dialog's (Modal.tsx DialogHead / DialogTabs): the
 * title, its "?" (TODO_HELP), + Add (straight to your list's Add box), ⋯
 * (One thing at a time, New window, Pin as pane) and Close; under it the
 * views as tabs: To-do, Left over (components/tidy: finished agent sessions
 * you can tidy up, its target "leftovers"), Couldn't do (CouldntDoView,
 * lib/couldntDo, its target "couldnt-do") and History (the list's history).
 * The counts live in the tabs and the groups, said once each. The dialog
 * target, when there is one, is a Blocking row's key or session title to
 * select (the bell's "N waiting on you" line, a rail chip, a run toast). */

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NEED_YOU_COUNT_CLASS } from "../../lib/stateWords";
import { useUi } from "../../state/store";
import { Modal } from "../Modal";
import { needsYouCount, useNeedsYou, type NeedsYouRow } from "../../lib/needsYou";
import { blockingRows, pinTodoAsPane, todoTally } from "../../lib/todoHub";
import { useTodoBadge } from "./useTodoBadge";
import { extensionEnabled } from "../../extensions/host";
import { TODO_EXT_ID } from "../../lib/todoExt";
import { TodoRow } from "./TodoRow";
import { DialogHead, DialogTabs, type DialogTab } from "../Modal";
import { HelpTip } from "../InfoTip";
import { BlockingDetail } from "./BlockingDetail";
import { TodoListEmbed, type TodoListControls } from "./TodoListEmbed";
import { CheckCardDetail, ReadyToCheckGroup, useReviewCards, type ReviewCard } from "./review";
import { CouldntDoView } from "./CouldntDoView";
import { COULDNT_DO_TODO_TARGET as COULDNT_DO_VIEW, useCouldntDo } from "../../lib/couldntDo";
import { TidyView, TIDY_INTRO } from "../tidy/TidyView";
import { TIDY_TODO_TARGET as TIDY_VIEW } from "../tidy/tidyModel";
import { useLeftovers } from "../tidy/useLeftovers";
import { viewPopoutSupported } from "../../lib/popout";
import { popOutView } from "../../lib/sessionActions";
import { viewTearProps } from "../grid/viewTear";
import { byUrgency, focusLead, setTodoLayout, todoLayout, type TodoLayout } from "../../lib/todoLayout";
import { btnClass } from "../ui/Button";
import { TodoFold } from "./TodoFold";

/** What is selected on the left. */
export type TodoPick =
  | { group: "blocking"; key: string }
  | { group: "ready"; id: string }
  | { group: "yours"; id: string }
  | null;

/** The Blocking row a dialog target names: its key, its session's title, or
 * a group's rows ("run:<id>"). */
export function rowForTarget(rows: readonly NeedsYouRow[], target: string | null | undefined): NeedsYouRow | null {
  const t = String(target || "");
  if (!t) return null;
  const runId = t.startsWith("run:") ? t.slice(4) : "";
  return (
    rows.find((r) => r.key === t || (!!r.title && r.title === t)) ||
    (runId ? rows.find((r) => r.waiting?.run?.id === runId) || null : null)
  );
}

/** What stays selected as the lists change: the pick while it is still
 * there, else the first Blocking row, else the first open card, else none (a
 * to-do of yours stays until the list says it is gone: `onPick(null)`). */
export function settlePick(
  pick: TodoPick,
  rows: readonly Pick<NeedsYouRow, "key">[],
  cards: readonly Pick<ReviewCard, "id" | "verdict">[]
): TodoPick {
  const open = cards.filter((c) => !c.verdict || c.verdict.state === "open");
  if (pick?.group === "blocking" && rows.some((r) => r.key === pick.key)) return pick;
  if (pick?.group === "ready" && cards.some((c) => c.id === pick.id)) return pick;
  if (pick?.group === "yours") return pick;
  if (rows.length) return { group: "blocking", key: rows[0].key };
  if (open.length) return { group: "ready", id: open[0].id };
  return null;
}

export const TODO_INTRO = "What waits on you: agents blocked on you, work to check, and your own list.";
/** The view of finished sessions to tidy up: ONE name, the tab's. */
export const LEFT_OVER = "Left over";
/** The "?" beside the title: what each tab holds — the sentences the head
 * used to cut off. */
export const TODO_HELP =
  "What waits on you: agents blocked on you, work to check, and your own list. " +
  "Left over holds finished agent sessions you can tidy up; Couldn’t do, tasks an agent couldn’t finish; History, what your list did.";
export const COULDNT_DO_INTRO = "Tasks an agent couldn’t finish, and why — to try again later.";

type TodoView = "todo" | "couldnt" | "leftovers" | "history";

/** The view a dialog target opens on (null: keep the current one). */
export function viewForTarget(target: string | null | undefined): TodoView | null {
  if (target === COULDNT_DO_VIEW) return "couldnt";
  if (target === TIDY_VIEW) return "leftovers";
  return null;
}

export function TodoDialog() {
  const open = useUi((s) => s.openDialog === "todo");
  const target = useUi((s) => (s.openDialog === "todo" ? s.dialogTarget : null));
  if (!open) return null;
  return <TodoDialogBody target={target} />;
}

/** The open dialog (split out so a test renders it: zustand under a static
 * render reads only the store's initial state). `windowed`: To-do in a window
 * of its own (popout/ViewApp): no modal around it, nothing closes it but the
 * window (a row's action that would close the dialog leaves it open), and
 * no Pin as pane / Close — the window's bar has Back to main window. */
export function TodoDialogBody({ target, windowed = false }: { target: string | null; windowed?: boolean }) {
  const close = windowed ? () => {} : () => useUi.getState().closeDialog();
  const needs = useNeedsYou();
  // The list (default) or one thing at a time — the person's choice, in the
  // head's ⋯, remembered in this browser (lib/todoLayout).
  const [layout, setLayoutState] = useState<TodoLayout>(() => todoLayout());
  const chooseLayout = (v: TodoLayout) => {
    setTodoLayout(v);
    setLayoutState(v);
  };
  // The most urgent first (lib/todoLayout byUrgency): a prompt one press
  // frees, then your steps, then a halted route, then a paused one.
  const rows = useMemo(() => byUrgency(blockingRows(needs)), [needs]);
  const { cards } = useReviewCards();
  // Your list's count (GET /api/todo/badge, useTodoBadge), for its fold.
  const tallyOf = todoTally(rows.length, useTodoBadge());
  const extOn = extensionEnabled(TODO_EXT_ID);
  const [view, setView] = useState<TodoView>(viewForTarget(target) ?? "todo");
  const listTab: "todo" | "history" = view === "history" ? "history" : "todo";
  useEffect(() => {
    const v = viewForTarget(target);
    if (v) setView(v);
  }, [target]);
  const couldnt = useCouldntDo();
  const couldntCount = couldnt.data?.open ?? 0;
  const leftoverCount = useLeftovers().data?.count ?? 0;
  const [flash, setFlash] = useState<string | null>(null);
  // One thing at a time: which groups are open (null: the default — only
  // your list, and only while nothing else is waiting).
  const [folds, setFolds] = useState<Record<string, boolean | null>>({ need: null, ready: null, yours: null });
  const [pick, setPick] = useState<TodoPick>(() => {
    const hit = rowForTarget(rows, target);
    return hit ? { group: "blocking", key: hit.key } : null;
  });
  // History lists only your list's past: no Blocking row or card is picked there.
  const hist = view === "history";
  const shown = useMemo(() => (hist ? settlePick(pick, [], []) : settlePick(pick, rows, cards)), [hist, pick, rows, cards]);

  // Your list draws a picked to-do into this pane element (TodoListEmbed).
  const [listHost, setListHost] = useState<HTMLDivElement | null>(null);
  const [listCtl, setListCtl] = useState<TodoListControls | null>(null);
  const onListPick = useCallback((id: string | null) => {
    setPick((p) => (id ? { group: "yours", id } : p?.group === "yours" ? null : p));
  }, []);
  // Picking a Blocking row or a card un-picks the to-do on the left.
  const pickHere = (next: TodoPick) => {
    setPick(next);
    listCtl?.pick?.(null);
  };
  // Nothing blocked, nothing to check: open the first to-do.
  const nothingShown = shown === null;
  const autoFirst = useRef(false);
  useEffect(() => {
    if (!nothingShown || listTab !== "todo" || !listCtl?.pick) {
      autoFirst.current = false;
      return;
    }
    if (autoFirst.current) return;
    autoFirst.current = true;
    listCtl.pick("first");
  }, [nothingShown, listTab, listCtl]);

  // The head's ⋯ closes on a press anywhere else, or Escape inside it.
  const menuRef = useRef<HTMLDetailsElement | null>(null);
  useEffect(() => {
    const away = (e: PointerEvent) => {
      const m = menuRef.current;
      if (m?.open && !m.contains(e.target as Node)) m.open = false;
    };
    document.addEventListener("pointerdown", away, true);
    return () => document.removeEventListener("pointerdown", away, true);
  }, []);

  // A target arriving while open (the bell's line, a rail chip): select and
  // flash that row.
  useEffect(() => {
    const hit = rowForTarget(rows, target);
    if (!hit) return;
    setPick({ group: "blocking", key: hit.key });
    setFlash(hit.key);
    const t = setTimeout(() => setFlash(null), 1600);
    return () => clearTimeout(t);
    // Only when the target changes — not on every list refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target]);

  const selRow = shown?.group === "blocking" ? rows.find((r) => r.key === shown.key) : undefined;
  const empty = rows.length === 0 && !cards.some((c) => !c.verdict || c.verdict.state === "open");
  const foldOpen = (k: "need" | "ready" | "yours"): boolean => {
    const v = folds[k];
    if (v !== null && v !== undefined) return v;
    return k === "yours" ? empty : false;
  };
  const setFold = (k: "need" | "ready" | "yours", on?: boolean) =>
    setFolds((f) => ({ ...f, [k]: on ?? !foldOpen(k) }));

  const tabs: DialogTab[] = [
    { key: "todo", label: "To-do", count: rows.length, tone: "attention", title: TODO_INTRO },
    { key: "leftovers", label: LEFT_OVER, count: leftoverCount, id: "todo-leftovers", title: TIDY_INTRO },
    { key: "couldnt", label: "Couldn’t do", count: couldntCount, id: "todo-couldnt", title: COULDNT_DO_INTRO },
    {
      key: "history",
      label: "History",
      id: "todo-history",
      disabled: !extOn,
      title: extOn ? "Your list's history — what was done or removed" : "History is the To-do extension's — it is turned off",
    },
  ];
  const openCards = cards.filter((c) => !c.verdict || c.verdict.state === "open");
  const yourList = (
    <TodoListEmbed tab={listTab} onClose={close} pane={{ host: listHost, onPick: onListPick, onControls: setListCtl }} calm />
  );
  const extDetail = (
    // The extension's own DOM goes in here (ctx.detailHost); React renders
    // nothing inside it.
    <div className="todo-ext-detail" id="todo-ext-detail" ref={setListHost} hidden={shown?.group !== "yours"} />
  );
  // Over the picked Blocking item: "Start here · 1 of 6 that need you".
  const at = selRow ? rows.indexOf(selRow) : -1;
  const lead = selRow ? focusLead(at, rows.length) : null;
  const detailBody = (
    <>
      {lead && (
        <div className="todo-focus-lead" id="todo-focus-lead">
          <span className="todo-focus-label">{lead.label}</span>
          {lead.of && <span className="muted">{lead.of}</span>}
        </div>
      )}
      {selRow ? (
        <BlockingDetail it={selRow} leave={close} />
      ) : shown?.group === "ready" ? (
        <CheckCardDetail id={shown.id} onClose={() => setPick(null)} />
      ) : shown?.group === "yours" ? null : (
        <div className="todo-detail-empty muted" id="todo-detail-empty">
          {empty && !hist ? "Nothing is blocked on you and nothing is waiting to be checked." : "Pick something on the left to see it here."}
        </div>
      )}
      {extDetail}
    </>
  );
  // Every Blocking item is one TodoRow, the calm one: name, chip, one line
  // of what it asks, ONE action and a ⋯ for the rest.
  const blockingList = rows.map((r) => (
    <TodoRow
      key={r.key}
      it={r}
      selected={shown?.group === "blocking" && shown.key === r.key}
      flashing={flash === r.key}
      onSelect={() => pickHere({ group: "blocking", key: r.key })}
      leave={close}
    />
  ));
  const readyList = (
    <ReadyToCheckGroup selectedId={shown?.group === "ready" ? shown.id : null} onSelect={(id) => pickHere({ group: "ready", id })} />
  );
  // + Add: straight to your list's Add box (it leads the list), wherever the
  // list is scrolled or folded.
  const addToList = () => {
    if (view !== "todo") setView("todo");
    setFold("yours", true);
    setTimeout(() => {
      const box = document.querySelector<HTMLInputElement>("#todo-card .mfx-todo-add input");
      box?.scrollIntoView({ block: "nearest" });
      box?.focus();
    }, 30);
  };
  const focus = layout === "focus";

  let body: ReactNode;
  if (focus) {
    body = (
      <div className="todo-body is-focus" data-layout="focus">
        <div className="todo-focus" aria-live="polite" id="todo-focus">
          {detailBody}
        </div>
        <div className="todo-folds">
          {view === "todo" && rows.length > 0 && (
            <TodoFold id="todo-group-blocking" label="Need you" count={rows.length} tone="need" open={foldOpen("need")} onToggle={() => setFold("need")}>
              {blockingList}
            </TodoFold>
          )}
          {view === "todo" && openCards.length > 0 && (
            <TodoFold id="todo-group-ready" label="Ready to check" count={openCards.length} open={foldOpen("ready")} onToggle={() => setFold("ready")}>
              {readyList}
            </TodoFold>
          )}
          <TodoFold
            id="todo-group-yours"
            label={hist ? "History" : "Your list"}
            count={hist ? undefined : tallyOf.open}
            open={foldOpen("yours")}
            onToggle={() => setFold("yours")}
          >
            {yourList}
          </TodoFold>
        </div>
      </div>
    );
  } else {
    body = (
      <div className="todo-body" data-layout="list">
        <div className="todo-list" aria-label="To-do">
          {view === "todo" && rows.length > 0 && (
            <section className="todo-group todo-blocking" id="todo-group-blocking" aria-labelledby="todo-group-blocking-h">
              <h3 className="todo-group-head mf-section-label" id="todo-group-blocking-h">
                Need you
                <span className={"todo-count " + NEED_YOU_COUNT_CLASS}>{needsYouCount(rows)}</span>
              </h3>
              {blockingList}
            </section>
          )}
          {view === "todo" && openCards.length > 0 && (
            <section className="todo-group" id="todo-group-ready" aria-labelledby="todo-group-ready-h">
              <h3 className="todo-group-head mf-section-label" id="todo-group-ready-h">
                Ready to check
                <span className="todo-count is-quiet">{openCards.length}</span>
              </h3>
              {readyList}
            </section>
          )}
          <section className="todo-group todo-yours" id="todo-group-yours">
            {yourList}
          </section>
        </div>
        <div className="todo-detail-pane" aria-live="polite">
          {detailBody}
        </div>
      </div>
    );
  }

  const addDoor = (
    <button
      type="button"
      className={btnClass("secondary", "md") + " todo-add-door"}
      id="todo-add-door"
      disabled={!extOn}
      title={extOn ? "Add a to-do or a note for later — it goes on your list" : "Your list is the To-do extension's — it is turned off"}
      onClick={addToList}
    >
      + Add
    </button>
  );
  // The head's ⋯: the doors you need rarely (New window, Pin as pane) and
  // the layout choice.
  const more = (
    <details
      className="todo-menu"
      id="todo-menu"
      ref={menuRef}
      onKeyDown={(e) => {
        if (e.key === "Escape" && menuRef.current?.open) {
          e.stopPropagation();
          menuRef.current.open = false;
        }
      }}
    >
      <summary className={btnClass("ghost", "md")} title="More: one thing at a time, a window of its own, pin as a pane" aria-label="More To-do options">
        ⋯
      </summary>
      <div className="todo-menu-pop" role="group" aria-label="More To-do options">
        <button
          type="button"
          id="todo-layout-focus"
          className={btnClass("secondary", "md")}
          aria-pressed={focus}
          title={
            focus
              ? "Back to the list: everything waiting, most urgent first, the picked one on the right"
              : "Show the most urgent thing whole, with everything else folded under it (remembered in this browser)"
          }
          onClick={() => chooseLayout(focus ? "list" : "focus")}
        >
          {(focus ? "✓ " : "") + "One thing at a time"}
        </button>
        {!windowed && viewPopoutSupported() && (
          <button
            type="button"
            id="todo-popout"
            className={btnClass("secondary", "md")}
            title="Open To-do in a window of its own, to keep it on another screen (Alt+O — or drag this out of the window)"
            onClick={() => popOutView("todo")}
            {...viewTearProps("todo")}
          >
            <span aria-hidden="true">⧉ </span>New window
          </button>
        )}
        {!windowed && (
          <button
            type="button"
            id="todo-pin"
            className={btnClass("secondary", "md")}
            disabled={!extOn}
            title={
              extOn
                ? "Open To-do as a pane in Terminals from now on (the pane’s “Open as dialog” brings this back)"
                : "The pane is the To-do extension's — it is turned off"
            }
            onClick={pinTodoAsPane}
          >
            Pin as pane
          </button>
        )}
      </div>
    </details>
  );

  const card = (
    <div id="todo-card" role={windowed ? "region" : "dialog"} aria-labelledby="todo-title" data-view={view} data-layout={layout}>
      <DialogHead
        className="todo-head"
        title="To-do"
        titleId="todo-title"
        help={<HelpTip id="todo-help">{TODO_HELP}</HelpTip>}
        actions={
          <>
            {addDoor}
            {more}
          </>
        }
        onClose={windowed ? undefined : close}
        closeId="todo-close"
      />
      <DialogTabs tabs={tabs} value={view} onChange={(k) => setView(k as TodoView)} label="To-do views" idPrefix="todo" id="todo-tabs" />
      {view === "couldnt" ? <CouldntDoView onLeave={close} /> : view === "leftovers" ? <TidyView onLeave={close} /> : body}
    </div>
  );
  if (windowed)
    return (
      <div id="todo-dialog" className="todo-window">
        {card}
      </div>
    );
  return (
    <Modal id="todo-dialog" className="top-dialog" onClose={close}>
      {card}
    </Modal>
  );
}
