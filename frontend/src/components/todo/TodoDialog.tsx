/** The To-do dialog — work coming back to you (docs/vision/todo.md).
 *
 * Intake is work coming in; To-do is work coming back: the top bar's item
 * right after Intake, Alt+T, the palette's "To-do…", voice "open To-do", the
 * due reminder's "Open the To-do list" and the sidebar To-do bar's Open all
 * land here (lib/todoHub `openTodo`) — unless the person pinned the old grid
 * pane instead.
 *
 * Left, a list in groups (a group with nothing in it is not drawn):
 *  1. Blocking an agent — the Needs-you rows an agent or route is stopped on
 *     (lib/todoHub BLOCKING_KINDS), each with its own action in the row (the
 *     rows the bell's Needs-you section used to draw: BlockingRow).
 *  2. Ready to check — check cards (components/todo/review).
 *  3. Your list + 4. Watching — the To-do extension's own `list` surface,
 *     mounted here with `ctx.embedded = true` (TodoListEmbed).
 * Right, the selected item's detail: a Blocking row's stop and doors, a
 * check card with its verdict bar, or one of your to-dos — the extension
 * draws a picked row's card into the pane (`ctx.detailHost`) instead of
 * opening it in place. With nothing blocked or to check, your first to-do
 * opens there, so the pane is never an empty half of the dialog.
 *
 * The frame is every dialog's (Modal.tsx DialogHead / DialogTabs): the
 * title, its "?" (TODO_HELP — the sentences the head used to cut off), the
 * counts ("3 need you · 5 to check · 2 on your list": todoWords
 * todoHeadCounts — "need you" is the Blocking rows, the shared needs-you
 * count), Pin as pane (the old grid pane from now on, remembered) and Close;
 * under it the views as tabs: To-do, Left over (components/tidy: finished
 * agent sessions you can tidy up, its target "leftovers"), Couldn't do
 * (CouldntDoView, lib/couldntDo, its target "couldnt-do") and History (the
 * list's history). The dialog target, when there is one, is a Blocking row's
 * key or session title to
 * select (the bell's "N waiting on you" line, a rail chip, a run toast). */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { NEED_YOU_COUNT_CLASS } from "../../lib/stateWords";
import { useUi } from "../../state/store";
import { Modal } from "../Modal";
import { needsYouCount, useNeedsYou, type NeedsYouRow } from "../../lib/needsYou";
import { blockingRows, pinTodoAsPane, todoTally } from "../../lib/todoHub";
import { useTodoBadge } from "./useTodoBadge";
import { extensionEnabled } from "../../extensions/host";
import { TODO_EXT_ID } from "../../lib/todoExt";
import { TodoRow } from "./TodoRow";
import { todoHeadCounts } from "./todoWords";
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
  const rows = useMemo(() => blockingRows(needs), [needs]);
  const { cards } = useReviewCards();
  // The head's counts (todoWords todoHeadCounts): "N need you" is the
  // Blocking rows — the agents and routes stopped on you (lib/needsYou via
  // lib/todoHub blockingRows) — then work to check and your own list
  // (GET /api/todo/badge, useTodoBadge).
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
  const counts = todoHeadCounts(tallyOf);

  const card = (
      <div id="todo-card" role={windowed ? "region" : "dialog"} aria-labelledby="todo-title" data-view={view}>
        <DialogHead
          className="todo-head"
          title="To-do"
          titleId="todo-title"
          help={<HelpTip id="todo-help">{TODO_HELP}</HelpTip>}
          meta={
            counts.length > 0 && (
              <span className="todo-tally" id="todo-tally">
                {counts.map((c, i) => (
                  <span key={c.key} className={"todo-tally-part" + (c.tone ? " tone-" + c.tone : "")}>
                    {i > 0 && <span className="todo-tally-sep"> · </span>}
                    {c.text}
                  </span>
                ))}
              </span>
            )
          }
          actions={
            windowed ? undefined : (
            <>
            {viewPopoutSupported() && (
              <button
                type="button"
                id="todo-popout"
                title="Open To-do in a window of its own, to keep it on another screen (Alt+O — or drag this out of the window)"
                onClick={() => popOutView("todo")}
                {...viewTearProps("todo")}
              >
                <span aria-hidden="true">⧉ </span>New window
              </button>
            )}
            <button
              type="button"
              id="todo-pin"
              disabled={!extOn}
              title={
                extOn
                  ? "Open To-do as a pane in Terminals from now on (the pane's “Open as dialog” brings this back)"
                  : "The pane is the To-do extension's — it is turned off"
              }
              onClick={pinTodoAsPane}
            >
              Pin as pane
            </button>
            </>
            )
          }
          onClose={windowed ? undefined : close}
          closeId="todo-close"
        />
        <DialogTabs tabs={tabs} value={view} onChange={(k) => setView(k as TodoView)} label="To-do views" idPrefix="todo" id="todo-tabs" />
        {view === "couldnt" ? (
          <CouldntDoView onLeave={close} />
        ) : view === "leftovers" ? (
          <TidyView onLeave={close} />
        ) : (
          <div className="todo-body">
            <div className="todo-list" aria-label="To-do">
              {view === "todo" && rows.length > 0 && (
                <section className="todo-group todo-blocking" id="todo-group-blocking" aria-labelledby="todo-group-blocking-h">
                  <h3 className="todo-group-head mf-section-label" id="todo-group-blocking-h">
                    Need you
                    <span className={"todo-count " + NEED_YOU_COUNT_CLASS}>{needsYouCount(rows)}</span>
                  </h3>
                  {rows.map((r) => (
                    <TodoRow
                      key={r.key}
                      it={r}
                      selected={shown?.group === "blocking" && shown.key === r.key}
                      flashing={flash === r.key}
                      onSelect={() => pickHere({ group: "blocking", key: r.key })}
                      leave={close}
                    />
                  ))}
                </section>
              )}
              {view === "todo" && (
                <ReadyToCheckGroup
                  selectedId={shown?.group === "ready" ? shown.id : null}
                  onSelect={(id) => pickHere({ group: "ready", id })}
                />
              )}
              <section className="todo-group todo-yours" id="todo-group-yours">
                <TodoListEmbed tab={listTab} onClose={close} pane={{ host: listHost, onPick: onListPick, onControls: setListCtl }} />
              </section>
            </div>
            <div className="todo-detail-pane" aria-live="polite">
              {selRow ? (
                <BlockingDetail it={selRow} leave={close} />
              ) : shown?.group === "ready" ? (
                <CheckCardDetail id={shown.id} onClose={() => setPick(null)} />
              ) : shown?.group === "yours" ? null : (
                <div className="todo-detail-empty muted" id="todo-detail-empty">
                  {empty && !hist
                    ? "Nothing is blocked on you and nothing is waiting to be checked."
                    : "Pick something on the left to see it here."}
                </div>
              )}
              {/* The extension's own DOM goes in here (ctx.detailHost); React
                  renders nothing inside it. */}
              <div className="todo-ext-detail" id="todo-ext-detail" ref={setListHost} hidden={shown?.group !== "yours"} />
            </div>
          </div>
        )}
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
