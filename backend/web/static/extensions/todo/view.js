/** todo/view.js — the To-do window (surface "list", a grid pane).
 *
 * Two tabs over one store (the shared contract, GET /api/todo):
 *
 *   To do    a quick-add row, then "Needs you" (open manual_test / needs_you
 *            items grouped by session — what agents are waiting on), then the
 *            rest, with a tier heading only when more than one tier is used.
 *   History  GET /api/todo/history, grouped by day; Restore / Forget.
 *
 * Rows: checkbox, text, quiet chips (kind, "2/4 steps", session — one click
 * focuses it —, source, due, details marker). A click on the row expands it:
 * the details read-friendly (links, fenced code with Copy; a `- [ ]` task
 * box in them is a toggle that ticks the box in the text and saves the
 * details), "Your steps" (the to-do's `steps`: a checkbox per hands-on
 * action with what to expect, "2 of 4 done", and "Check it off" once every
 * one is ticked — each tick is PATCH {step: {index, text, done}}), the
 * to-do's chat, the editors (details, priority, due, link) and Delete.
 *
 * Chat ("Ask about a to-do", chat.js): an item a session added has a chat
 * button on its line; it opens the row on a small thread — the person's
 * questions and the agent's answers — with a box to ask. The question goes to
 * that session (POST /api/todo/items/<id>/ask); a closed one is reopened from
 * Recently closed when asked, a remote one is read-only. The answer arrives
 * as an `addon.todo.changed` refetch. The box keeps its draft and caret
 * across redraws, so an answer shows up while the person types the next
 * question; clicks inside the chat never change the selection (data-nosel).
 *
 * Have an agent check (chat.js checkOf / checkChip): an open row's line has
 * a button that hands the to-do to an agent (POST /api/todo/check) — the
 * session that added it when it is live, else a new session — which does or
 * verifies it and reports on the thread. Several selected rows go at once
 * (one new session per folder). While an agent is on it the row shows an
 * "Agent checking" chip; its report turns that into "Agent checked" (it
 * checked the to-do off) or "Agent: needs you". A to-do with no known folder
 * opens the folder bar (an inline field with the recent repos) — never
 * window.prompt. Done and Delete leave an inline
 * "Done · Undo" strip for 6 s — never window.confirm/alert/prompt (Electron
 * has none).
 *
 * Order: drag a row by its grip (pointer events, an insertion line), or
 * Alt+Up / Alt+Down. A drop inside another tier's run re-prioritizes the item
 * (PATCH priority, then POST order).
 *
 * Live: refetch on `addon.todo.changed` and every 30 s (the Assistant's agent
 * edits the file directly). A redraw keeps the scroll position, the expanded
 * rows and the focus, and is DEFERRED while a text field inside the list has
 * focus, so nothing being typed is ever lost. Every change is optimistic; a
 * failure shows an error line and refetches.
 *
 * Embedded (host.ctx.embedded === true): the React To-do dialog mounts this
 * surface as its "Your list" + "Watching" groups (docs/vision/todo.md). The
 * dialog has its own header, so the pane title is never set; the tabs, filter
 * and quick-add stay. The To do tab is drawn as two sections, **Your list**
 * (its "Needs you" part holds only the to-dos an agent or a person added —
 * never an old auto copy of a Verify / route / team-run ask, never a
 * follow-up's mirror) and **Watching** (the follow-ups, their needs-you cards
 * first). The contract the dialog passes, all optional but `embedded`:
 *
 *   ctx.embedded    true
 *   ctx.tab         "todo" | "history" | "followups" — the tab to open on
 *   ctx.onControls  (c) => void — called once at mount with
 *                   {showTab(tab), tab()}: the dialog's History button calls
 *                   c.showTab("history") (requestTab("history") and the
 *                   todo.history command reach an embedded window too)
 *   ctx.onTab       (tab) => void — called whenever the tab changes, so the
 *                   dialog can mark its History button
 *   ctx.detailHost  an element in the dialog's right pane: a row then never
 *                   opens in place — a click picks it (one at a time) and its
 *                   details, check, chat and fields draw in the host
 *   ctx.onPick      (id | null) => void — the picked row changed (null: none,
 *                   or it is gone); the controls gain pick(id | "first" |
 *                   null): "first" picks the list's first row once it has one
 *
 * The standalone pane (Pin as pane) keeps the layout above. */

import {
  applyOrder,
  applyTier,
  buildSections,
  closedAt,
  clock,
  formatDue,
  groupHistoryByDay,
  KIND_LABELS,
  matchesFilter,
  openItems,
  orderAfterDrop,
  orderAfterStep,
  paneTitle,
  parseDue,
  SOURCE_LABELS,
  sortByTier,
  stepChip,
  stepCounts,
  stepProgress,
  stepsOf,
  tierOf,
  TIER_LABELS,
  toDueString,
  toggleTaskBox,
  withStep,
} from "./model.js";
import { autoGrow, call, el, errText, focusedSession, icon, isTextEntry, prioritySwitch, renderDetails, renderInlineText, sessionTag } from "./ui.js";
import { amendedLine, askFailure, askTarget, canCheck, checkChip, checking, checkOf, checkOutcome, checkWords, hasChat, lastAt, pruneSeen, threadOf, unseenAnswers, waiting } from "./chat.js";
import { deleteWords, selectionController, splitKey } from "./select.js";
import {
  approvalActions,
  approvalOf,
  approvalWords,
  approveNowLine,
  approveResult,
  canApproveAfterAll,
  canApproveNow,
  PERSON_ONLY_LINE,
  NEEDS_APPROVAL_LINE,
  KEPT_APPROVAL_LINE,
  keptApproval,
  refusalLine,
  withApproval,
  formBody,
  formFor,
  handledCounts,
  handledMode,
  HANDLED_KEY,
  inTrouble,
  offersSuggest,
  splitYourList,
  suggestBody,
  suggestLine,
  SUGGEST_NO_KEY,
  troubleActions,
  waitLine,
  waitOf,
  waitRequest,
  wantsApproval,
} from "./waits.js";
import { renderList as renderFollowups } from "../followup/view.js";

const REFRESH_MS = 30000;
const UNDO_MS = 6000;
const ERROR_MS = 10000;
const FOCUS_POLL_MS = 1500;
const HISTORY_LIMIT = 200;

const EMPTY_LINE = "Things you need to do by hand. Agents add manual test steps here.";

/** Live windows, so the code-backed `todo.history` command can switch an
 * already-open pane (opening it again only reveals it — no re-render). */
const live = new Set();
let wantTab = null;

/** Ask every open To-do window (and the next one to mount) for a tab.
 * True when an embedded window on screen (the To-do dialog's list) took it —
 * the todo.history command then opens no pane over the dialog. */
export function requestTab(tab) {
  wantTab = live.size ? null : tab;
  let shown = false;
  for (const v of live) {
    v.showTab(tab);
    if (v.embedded && v.onScreen()) shown = true;
  }
  return shown;
}

/** The sources the server used to copy live asks from (a Verify step, a
 * route's Wait-for-me stop, a team-run escalation). The To-do dialog's
 * Blocking group shows those asks live, so an old copy is never drawn
 * embedded (the server closes them too: addons/todo/auto.py). */
export const AUTO_SOURCES = ["verify", "flight", "run"];

/** An item one of AUTO_SOURCES added. */
export function isAutoCopy(t) {
  return !!t && AUTO_SOURCES.indexOf(t.source) >= 0;
}

/** Is this surface mounted inside the To-do dialog? */
export function isEmbedded(ctx) {
  return !!ctx && typeof ctx === "object" && ctx.embedded === true;
}

/** The To-do dialog's calm list (ctx.calm, embedded only): no tab strip of
 * its own (the dialog has a History tab), the Add box first, and its own
 * asks called "For you" — "Needs you" is the dialog's, for agents stopped
 * on you. */
export function isCalm(ctx) {
  return isEmbedded(ctx) && ctx.calm === true;
}

/** The heading over the to-dos an agent asked of you. */
export function asksLabel(calm) {
  return calm ? "For you" : "Needs you";
}

/** The dialog's right-pane element (ctx.detailHost) when embedded, else null. */
export function detailHostOf(ctx) {
  if (!isEmbedded(ctx)) return null;
  const h = ctx.detailHost;
  return h && typeof h === "object" && typeof h.appendChild === "function" ? h : null;
}

/** The items the embedded list draws: what an agent or a person added —
 * no old auto copy, no follow-up mirror (its card is under Watching). */
export function ownItems(todos) {
  return (todos || []).filter((t) => t && !isAutoCopy(t) && !isFollowupMirror(t));
}

/** A follow-up's needs-you To-do item ("followup:<id>"): the window shows the
 * follow-up's own card instead, with its decision buttons. */
export function isFollowupMirror(t) {
  return !!t && typeof t.key === "string" && t.key.startsWith("followup:");
}

/** A JSON value from localStorage (`fallback` when missing, unreadable or
 * storage is off). The two waits switches live there, not in api.storage:
 * docs/web-ui.md names them for people to flip by hand. */
export function readLocal(key, fallback) {
  try {
    const raw = typeof localStorage === "undefined" ? null : localStorage.getItem(key);
    if (raw === null) return fallback;
    try {
      return JSON.parse(raw);
    } catch (_) {
      return raw;
    }
  } catch (_) {
    return fallback;
  }
}

export function writeLocal(key, value) {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(key, JSON.stringify(value));
  } catch (_) {
    /* storage off: it lasts this page */
  }
}

/** Your list, counted the way it is drawn: `open` = the person's open
 * to-dos (Handled for you left out), `forYou` = those under "For you" (an
 * approval wanted, a to-do marked for them, one whose wait or check went
 * wrong), `handled` = the open ones MindFlock is handling (waiting, or its
 * check running). `nowS`: epoch seconds. */
export function listCounts(todos, nowS) {
  const s = splitYourList(openItems(todos), nowS);
  const mine = s.mine.filter((t) => !t.done);
  return {
    open: mine.length + s.approvals.length,
    forYou: s.approvals.length + mine.filter((t) => t.kind === "manual_test" || t.kind === "needs_you").length,
    handled: s.handled.length,
  };
}

/** The follow-up extension's code, run inside this window: its "add" dialog
 * is this extension's "followup-add" surface. */
export function followupApi(api) {
  return Object.assign({}, api, {
    ui: Object.assign({}, api.ui, {
      openDialog: (surfaceId, ref, ctx) => api.ui.openDialog(!surfaceId || surfaceId === "add" ? "followup-add" : surfaceId, ref, ctx),
    }),
  });
}

export function renderList(api, host) {
  const root = host.el;
  const ctx = host.ctx && typeof host.ctx === "object" ? host.ctx : {};
  const embedded = isEmbedded(ctx);
  root.classList.add("mfx-todo-root");
  root.classList.toggle("is-embedded", embedded);
  // ctx.calm (isCalm): the dialog already has a History tab and its own
  // "Need you", so the list drops its tab strip and calls its asks "For you".
  const calm = isCalm(ctx);
  root.classList.toggle("is-calm", calm);
  // Picked rows draw their details in the dialog's right pane (detailHostOf).
  const paneHost = detailHostOf(ctx);
  if (paneHost) paneHost.classList.add("mfx-todo", "mfx-todo-pane-detail");
  let reportedPick = null;
  let wantFirst = false;

  // --- state -----------------------------------------------------------------
  let todos = [];
  /** Ids checked off in this view, still listed crossed out (see leaveList). */
  const lingering = new Set();
  let loaded = false;
  let loadFailed = "";
  let tab = ctx.tab === "history" || wantTab === "history" ? "history" : "todo";
  let scrollToFollowups = ctx.tab === "followups" || wantTab === "followups";
  wantTab = null;
  let q = "";
  let history = null;
  let historyFailed = "";
  let historyReq = 0;
  const expanded = new Set();
  const hExpanded = new Set();
  let editText = null;
  let editDetails = null;
  let forgetAsk = null;
  const goneSessions = new Set();
  let lastSession = "";
  let tagOn = api.storage.get("tagSession", true) !== false;
  /** The chat: drafts by item id (they survive redraws), each item's last
   * ask outcome ({sending} | {detail} | {error, action}), and when the person
   * last saw each thread (epoch s; api.storage, so "new answer" survives a
   * reload). */
  const askDrafts = new Map();
  const askState = new Map();
  let chatSeen = api.storage.get("chatSeen", {}) || {};
  let seenTimer = null;
  let askComposing = false;
  /** Have an agent check: each item's last outcome ({sending} | {detail} |
   * {error}), and the folder bar's ask ({ids, line, sending, error}). */
  const checkState = new Map();
  let folderAsk = null;
  let folderSuggested = false;
  /** Waits (waits.js): each item's in-place panel — the ⋯ menu, the "check
   * this later" form ({on, pr, at, approve, sending, error}) or the
   * "Approve now?" line — and its last approve / decline / wait outcome
   * ({sending} | {error}). The ids whose wait suggestion got a No
   * (localStorage, so it is never offered again), and which folded
   * "Handled for you" lines are open. */
  const waitUi = new Map();
  const waitAct = new Map();
  let suggestNo = new Set(readLocal(SUGGEST_NO_KEY, []));
  const handledOpen = new Set();
  let title = "";
  let disposed = false;
  let inflight = 0;
  let mutSeq = 0;
  let pendingDraw = false;
  let drag = null;
  let undo = null;
  const timers = new Set();
  const unsubs = [];

  const later = (fn, ms) => {
    const t = setTimeout(() => {
      timers.delete(t);
      fn();
    }, ms);
    timers.add(t);
    return t;
  };
  const cancel = (t) => {
    if (t) {
      clearTimeout(t);
      timers.delete(t);
    }
  };

  // --- chrome (built once; never redrawn, so typed text survives) -------------
  const tabTodo = el("button", { class: "mfx-todo-tab", type: "button", role: "tab", "data-key": "tab:todo", onClick: () => showTab("todo") });
  const tabHist = el("button", { class: "mfx-todo-tab", type: "button", role: "tab", "data-key": "tab:history", onClick: () => showTab("history") }, "History");
  const filter = el("input", {
    class: "mfx-todo-filter-input",
    type: "search",
    placeholder: "Filter  ( Ctrl+F )",
    "aria-label": "Filter by text, details or session",
    onInput: () => {
      q = filter.value;
      if (fu) fu.setFilter(q);
      if (tab === "history") scheduleHistory(250);
      else draw();
    },
    onKeydown: (e) => {
      if (e.key === "Escape" && filter.value) {
        e.preventDefault();
        e.stopPropagation();
        filter.value = "";
        q = "";
        if (fu) fu.setFilter("");
        if (tab === "history") scheduleHistory(0);
        else draw();
      }
    },
  });
  const head = el(
    "div",
    { class: "mfx-todo-head" },
    el("div", { class: "mfx-todo-tabs", role: "tablist", "aria-label": "To-do views" }, tabTodo, tabHist),
    el("label", { class: "mfx-todo-filter" }, icon("search"), filter)
  );

  const addInput = el("input", {
    class: "mfx-todo-add-input",
    type: "text",
    placeholder: "Add a to-do…",
    "aria-label": "New to-do, Enter to add",
    maxLength: 500,
    onKeydown: (e) => {
      if (e.key === "Enter" && !e.isComposing) {
        e.preventDefault();
        quickAdd();
      } else if (e.key === "Escape") {
        e.stopPropagation();
        if (addInput.value) addInput.value = "";
        else addInput.blur();
      }
    },
    onFocus: () => tag.refresh(),
  });
  const tag = sessionTag(
    () => ({ session: currentSession(), on: tagOn }),
    () => {
      tagOn = !tagOn;
      api.storage.set("tagSession", tagOn);
      tag.refresh();
    }
  );
  const addBtn = el("button", { class: "mfx-todo-icon-btn mfx-todo-add-btn", type: "button", "aria-label": "Add", title: "Add (Enter)", onClick: () => quickAdd() }, icon("plus"));
  const moreBtn = el("button", {
    class: "mfx-todo-link-btn",
    type: "button",
    text: "Details…",
    title: "Add with details, priority and a due time",
    onClick: () => {
      // The quick-add text moves into the dialog but stays in this box until
      // the dialog actually adds: Escape or ✕ there must not lose it.
      const moved = addInput.value;
      const onAdded = () => {
        if (!disposed && addInput.value === moved) addInput.value = "";
      };
      try {
        api.ui.openDialog("add", undefined, { text: moved.trim(), onAdded });
      } catch (err) {
        api.log.error("open add dialog", err);
      }
    },
  });
  const followBtn = el("button", {
    class: "mfx-todo-link-btn",
    type: "button",
    text: "Follow up…",
    title: "Find out later whether something worked: MindFlock checks and tells you",
    onClick: () => openFollowupAdd(),
  });
  const addRow = el(
    "div",
    { class: "mfx-todo-add" },
    el("div", { class: "mfx-todo-add-box" }, addInput, addBtn),
    el("div", { class: "mfx-todo-add-meta" }, tag.node, el("span", { class: "mfx-todo-add-links" }, followBtn, moreBtn))
  );

  const errText_ = el("span", { class: "mfx-todo-error-text" });
  let errTimer = null;
  const errLine = el(
    "div",
    { class: "mfx-todo-error", role: "alert", hidden: true },
    errText_,
    el("button", { class: "mfx-todo-icon-btn", type: "button", "aria-label": "Dismiss", onClick: () => hideError() }, icon("close"))
  );

  const list = el("div", { class: "mfx-todo-list" });
  const dropLine = el("div", { class: "mfx-todo-dropline", hidden: true }, el("span", { class: "mfx-todo-dropline-tier" }));
  const scroll = el("div", { class: "mfx-todo-scroll" }, list, dropLine);

  const undoText = el("span", { class: "mfx-todo-undo-text" });
  const undoBtn = el("button", { class: "mfx-todo-undo-btn", type: "button", text: "Undo", onClick: () => runUndo() });
  const undoStrip = el(
    "div",
    { class: "mfx-todo-undo", role: "status", hidden: true },
    undoText,
    undoBtn,
    el("button", { class: "mfx-todo-icon-btn", type: "button", "aria-label": "Dismiss", onClick: () => hideUndo() }, icon("close"))
  );

  // The folder bar: a to-do with no known folder asks here which folder a
  // new session should check it in (outside the list, so a redraw never
  // drops what is typed).
  const folderListId = "mfx-todo-folders-" + Math.random().toString(36).slice(2, 8);
  const folderList = el("datalist", { id: folderListId });
  const folderText = el("span", { class: "mfx-todo-folder-text" });
  const folderErr = el("div", { class: "mfx-todo-folder-err", role: "alert", hidden: true });
  const folderInput = el("input", {
    class: "mfx-todo-folder-input",
    type: "text",
    placeholder: "Folder, e.g. ~/code/my-repo",
    "aria-label": "Folder for the new session",
    spellcheck: false,
    onKeydown: (e) => {
      e.stopPropagation();
      if (e.key === "Enter" && !e.isComposing) {
        e.preventDefault();
        void submitFolder();
      } else if (e.key === "Escape") {
        e.preventDefault();
        hideFolderAsk();
      }
    },
  });
  folderInput.setAttribute("list", folderListId);
  const folderGo = el("button", { class: "mfx-todo-btn is-primary", type: "button", onClick: () => void submitFolder() }, "Start");
  const folderBar = el(
    "div",
    { class: "mfx-todo-folderbar", role: "group", "aria-label": "Pick a folder for the new session", hidden: true },
    el("div", { class: "mfx-todo-folder-head" }, icon("agent"), folderText, el("span", { class: "mfx-todo-spacer" }), el("button", { class: "mfx-todo-icon-btn", type: "button", "aria-label": "Cancel", title: "Cancel (Esc)", onClick: () => hideFolderAsk() }, icon("close"))),
    el("div", { class: "mfx-todo-folder-row" }, folderInput, folderList, folderGo),
    folderErr
  );

  const selText = el("span", { class: "mfx-todo-sel-text" });
  const selDone = el("button", { class: "mfx-todo-btn", type: "button", onClick: () => doneSelected() }, icon("check"), el("span", { class: "mfx-todo-sel-done-label" }));
  const selDel = el("button", { class: "mfx-todo-btn is-danger", type: "button", title: "Delete (Del)", onClick: () => deleteSelected() }, icon("trash"), el("span", { class: "mfx-todo-sel-del-label" }));
  const selCheck = el("button", { class: "mfx-todo-btn", type: "button", title: "Hand them to agents to do or verify", onClick: () => checkSelected() }, icon("agent"), el("span", { class: "mfx-todo-sel-check-label" }));
  const selBar = el(
    "div",
    { class: "mfx-todo-selbar", role: "toolbar", "aria-label": "Selected items", hidden: true },
    selText,
    el("span", { class: "mfx-todo-spacer" }),
    selCheck,
    selDone,
    selDel,
    el("button", { class: "mfx-todo-icon-btn", type: "button", "aria-label": "Clear the selection", title: "Clear (Esc)", onClick: () => sel && sel.clear() }, icon("close"))
  );
  // The follow-ups live in this window too: their slots are placed by draw().
  const fuNeeds = el("div", { class: "mfx-followup mfx-todo-fu-needs" });
  const fuRest = el("div", { class: "mfx-followup mfx-todo-fu-rest" });
  const fuClosed = el("div", { class: "mfx-followup mfx-todo-fu-closed" });
  const fuStrip = el("div", { class: "mfx-followup mfx-todo-fu-strip" });
  let fu = null;
  let fuState = null;

  const wrap = el("div", { class: "mfx-todo-wrap" }, head, addRow, errLine, fuStrip, scroll, folderBar, selBar, undoStrip);
  root.replaceChildren(wrap);

  // --- helpers ---------------------------------------------------------------
  function currentSession() {
    const s = focusedSession(api);
    if (s) lastSession = s;
    return s || lastSession;
  }

  function knownSessions() {
    try {
      const all = typeof api.sessions === "function" ? api.sessions() : null;
      if (!Array.isArray(all) || !all.length) return null;
      const titles = all.map((s) => s && s.title).filter((t) => typeof t === "string");
      return titles.length === all.length ? new Set(titles) : null;
    } catch (_) {
      return null;
    }
  }

  function showError(msg) {
    errText_.textContent = msg;
    errLine.hidden = false;
    cancel(errTimer);
    errTimer = later(hideError, ERROR_MS);
  }
  function hideError() {
    errLine.hidden = true;
    cancel(errTimer);
    errTimer = null;
  }

  /** `commit` (optional) is the change itself, held back for the undo
   * window: it runs when the strip goes (time, ✕, the next change, the
   * window closing) unless Undo ran first. */
  function showUndo(label, run, action, commit) {
    hideUndo();
    undoText.textContent = label;
    undoBtn.textContent = action || "Undo";
    undoStrip.hidden = false;
    undo = { run, commit, timer: later(hideUndo, UNDO_MS) };
  }
  function hideUndo() {
    const u = undo;
    if (u) cancel(u.timer);
    undo = null;
    undoStrip.hidden = true;
    if (u && u.commit) u.commit();
  }
  function runUndo() {
    const u = undo;
    if (u) cancel(u.timer);
    undo = null;
    undoStrip.hidden = true;
    if (u) u.run();
  }

  function openFollowupAdd() {
    // No ctx: the dialog's "Made in" preselects the session in view itself.
    try {
      api.ui.openDialog("followup-add");
    } catch (err) {
      api.log.error("open follow-up dialog", err);
    }
  }

  // --- selection -------------------------------------------------------------

  /** Open to-dos among the selected keys (what "Mark done" acts on). */
  function selectedOpenTodos(keys) {
    return keys
      .map(splitKey)
      .filter((k) => k.kind === "todo")
      .map((k) => find(k.id))
      .filter((t) => t && !t.done);
  }

  function onSelection(keys) {
    selBar.hidden = !keys.length;
    root.classList.toggle("is-selecting", keys.length > 0);
    if (!keys.length) return;
    selText.textContent = keys.length + " selected";
    const open = selectedOpenTodos(keys);
    selDone.hidden = !open.length;
    selDone.lastChild.textContent = open.length === keys.length ? "Mark done" : "Mark " + open.length + " done";
    selDel.lastChild.textContent = deleteWords(keys).button;
    const can = open.filter(canCheck);
    selCheck.hidden = !can.length;
    selCheck.lastChild.textContent = can.length === 1 ? "Have an agent check" : "Have agents check " + can.length;
  }

  function checkSelected() {
    if (!sel) return;
    const ids = selectedOpenTodos(sel.keys())
      .filter(canCheck)
      .map((t) => t.id);
    if (!ids.length) return;
    sel.clear();
    void startCheck(ids, "");
  }

  // --- have an agent check ---------------------------------------------------

  /** Hand `ids` to agents (POST /api/todo/check). `folder`: where a new
   * session runs when the to-do's own folder is unknown. */
  async function startCheck(ids, folder) {
    ids = ids.filter((id) => canCheck(find(id)) && !(checkState.get(id) || {}).sending);
    if (!ids.length) return;
    for (const id of ids) checkState.set(id, { sending: true });
    mutSeq++;
    inflight++;
    draw(true);
    let failed = "";
    let toCard = "";
    try {
      const r = await call(api, "/api/todo/check", { json: folder ? { ids, folder } : { ids } });
      const fresh = new Map(((r && r.todos) || []).map((x) => [x.id, x]));
      todos = todos.map((x) => fresh.get(x.id) || x);
      for (const row of (r && r.results) || []) {
        checkState.set(row.id, row.ok ? { detail: row.detail || "" } : row.code === "need_folder" || row.code === "needs_approval" ? {} : { error: row.error || "Couldn't hand it to an agent." });
      }
      const out = checkOutcome(r && r.results);
      // Waits for the person's approval (the server refuses a plain check
      // of it): said on its card, and the card brought into view.
      for (const id of out.needsApproval) waitAct.set(id, { error: NEEDS_APPROVAL_LINE });
      if (out.needsApproval.length) toCard = out.needsApproval[0];
      if (out.needFolder.length) {
        const one = (r.results || []).find((x) => x.code === "need_folder");
        askFolder(out.needFolder, out.needFolder.length === 1 ? one.error : out.needFolder.length + " to-dos have no folder to be checked in. Pick one for a new session:");
      } else if (folderAsk) hideFolderAsk();
      if (out.errors.length) showError(out.errors.length === 1 ? out.errors[0] : out.errors.length + " couldn't go to an agent: " + out.errors[0]);
    } catch (err) {
      api.log.error("check", err);
      failed = errText(err);
      for (const id of ids) checkState.set(id, folder ? {} : { error: failed });
      if (!folder) showError("Couldn't hand it to an agent: " + failed);
    } finally {
      inflight--;
      if (inflight === 0) scheduleLoad(250);
    }
    if (disposed) return;
    if (folder && folderAsk) {
      folderAsk.sending = false;
      folderAsk.error = failed;
      paintFolderAsk();
    }
    draw(true);
    if (toCard) {
      const n = findAll("[data-id]").find((x) => x.dataset.id === toCard);
      if (n) n.scrollIntoView({ block: "nearest" });
    }
  }

  function askFolder(ids, line) {
    folderAsk = { ids, line, sending: false, error: "" };
    paintFolderAsk();
    if (!folderSuggested) {
      folderSuggested = true;
      void loadFolderSuggestions();
    }
    folderInput.focus({ preventScroll: true });
  }

  function hideFolderAsk() {
    folderAsk = null;
    paintFolderAsk();
  }

  function paintFolderAsk() {
    folderBar.hidden = !folderAsk;
    if (!folderAsk) return;
    folderText.textContent = folderAsk.line;
    folderGo.disabled = !!folderAsk.sending;
    folderGo.textContent = folderAsk.sending ? "Starting…" : "Start";
    folderErr.hidden = !folderAsk.error;
    folderErr.textContent = folderAsk.error || "";
  }

  async function loadFolderSuggestions() {
    try {
      const r = await api.request("/api/repos/suggest");
      const paths = ((r && r.suggestions) || []).map((x) => x && x.path).filter((x) => typeof x === "string" && x);
      folderList.replaceChildren(...paths.map((p) => el("option", { value: p })));
    } catch (_) {
      /* no suggestions: the field still takes a typed path */
    }
  }

  async function submitFolder() {
    if (!folderAsk || folderAsk.sending) return;
    const folder = folderInput.value.trim();
    if (!folder) {
      folderAsk.error = "Type the folder the new session should work in.";
      paintFolderAsk();
      folderInput.focus();
      return;
    }
    folderAsk.sending = true;
    folderAsk.error = "";
    paintFolderAsk();
    await startCheck(folderAsk.ids.slice(), folder);
  }

  function doneSelected() {
    if (!sel) return;
    const items = selectedOpenTodos(sel.keys());
    if (!items.length) return;
    sel.clear();
    for (const t of items) setDone(t.id, true);
    showUndo("Checked off " + items.length + (items.length === 1 ? " item" : " items"), () => {
      for (const t of items) setDone(t.id, false);
    });
  }

  /** Delete every selected row: hidden at once, sent when the undo window
   * ends. To-dos go to History (Restore brings them back); history entries
   * and follow-ups are removed for good. */
  function deleteSelected() {
    if (!sel) return;
    const keys = sel.keys();
    if (!keys.length) return;
    sel.hide(keys);
    const words = deleteWords(keys);
    showUndo(
      words.done,
      () => sel && sel.show(keys),
      "Undo",
      () => void commitDelete(keys)
    );
  }

  const DELETE_PATH = {
    todo: (id) => "/api/todo/items/" + encodeURIComponent(id),
    hist: (id) => "/api/todo/history/" + encodeURIComponent(id),
    fu: (id) => "/api/followups/" + encodeURIComponent(id),
  };

  async function commitDelete(keys) {
    mutSeq++;
    inflight++;
    const results = await Promise.allSettled(
      keys.map((k) => {
        const { kind, id } = splitKey(k);
        const path = DELETE_PATH[kind];
        return path ? call(api, path(id), { method: "DELETE" }) : Promise.resolve();
      })
    );
    inflight--;
    const failedKeys = keys.filter((_, i) => results[i].status === "rejected");
    const gone = new Set(keys.filter((k) => !failedKeys.includes(k)).map((k) => k));
    todos = todos.filter((t) => !gone.has("todo:" + t.id));
    if (history) history = history.filter((h) => !gone.has("hist:" + h.id));
    if (failedKeys.length) {
      const why = results.find((r) => r.status === "rejected");
      api.log.error("bulk delete", why && why.reason);
      if (sel && !disposed) sel.show(failedKeys);
      if (!disposed) showError("Could not delete " + failedKeys.length + " of " + keys.length + ": " + errText(why && why.reason));
    }
    if (disposed) return;
    setTitle();
    draw();
    scheduleLoad(150);
    if (history !== null) scheduleHistory(300);
    if (fu && keys.some((k) => splitKey(k).kind === "fu")) fu.reload();
  }

  function setTitle() {
    // A follow-up's mirror is counted by its card (as the server's badge
    // does); embedded, an old auto copy is not drawn so not counted either.
    // What MindFlock handles for the person (waits.js) is in neither count.
    const c = listCounts(embedded ? ownItems(todos) : todos.filter((t) => !isFollowupMirror(t)), Date.now() / 1000);
    const next = paneTitle(c.forYou);
    // Embedded, the dialog's own header is the title: never set a second one.
    if (!embedded && next !== title) {
      title = next;
      try {
        host.setTitle(next);
      } catch (_) {
        /* host gone */
      }
    }
    // replaceChildren would print a null child as the text "null".
    tabTodo.replaceChildren(...["To do", c.open ? el("span", { class: "mfx-todo-count", text: String(c.open) }) : null].filter(Boolean));
  }

  function find(id) {
    return todos.find((t) => t.id === id);
  }

  /** Optimistic change: apply `local` and redraw now, then run `remote`; a
   * failure shows the error line, and every settle refetches the truth. */
  async function mutate(what, local, remote) {
    mutSeq++;
    inflight++;
    if (local) {
      local();
      setTitle();
      draw();
    }
    try {
      return await remote();
    } catch (err) {
      api.log.error(what, err);
      showError("Could not " + what + ": " + errText(err));
      return undefined;
    } finally {
      inflight--;
      if (inflight === 0) scheduleLoad(250);
    }
  }

  let loadTimer = null;
  function scheduleLoad(ms) {
    cancel(loadTimer);
    loadTimer = later(() => {
      loadTimer = null;
      void load();
    }, ms);
  }

  async function load() {
    if (disposed) return;
    const seq = mutSeq;
    let r;
    try {
      r = await call(api, "/api/todo");
    } catch (err) {
      if (disposed) return;
      api.log.error("load", err);
      if (!loaded) {
        loadFailed = errText(err);
        draw();
      } else showError("Could not refresh the list: " + errText(err));
      return;
    }
    if (disposed) return;
    // A change made while this was in flight: its own settle refetches.
    if (inflight > 0 || seq !== mutSeq) return;
    todos = Array.isArray(r && r.todos) ? r.todos.filter((t) => t && typeof t === "object" && t.id) : [];
    loaded = true;
    loadFailed = "";
    setTitle();
    draw();
  }

  let histTimer = null;
  function scheduleHistory(ms) {
    cancel(histTimer);
    histTimer = later(() => {
      histTimer = null;
      void loadHistory();
    }, ms);
  }

  async function loadHistory() {
    if (disposed) return;
    const req = ++historyReq;
    let r;
    try {
      r = await call(api, "/api/todo/history?limit=" + HISTORY_LIMIT + (q.trim() ? "&q=" + encodeURIComponent(q.trim()) : ""));
    } catch (err) {
      if (disposed || req !== historyReq) return;
      api.log.error("history", err);
      if (history === null) historyFailed = errText(err);
      else showError("Could not load history: " + errText(err));
      if (tab === "history") draw();
      return;
    }
    if (disposed || req !== historyReq) return;
    history = Array.isArray(r && r.history) ? r.history.filter((h) => h && typeof h === "object") : [];
    historyFailed = "";
    if (tab === "history") draw();
  }

  function showTab(next) {
    if (next !== "todo" && next !== "history") return;
    const changed = tab !== next;
    if (changed) lingering.clear();
    tab = next;
    forgetAsk = null;
    tabTodo.setAttribute("aria-selected", tab === "todo" ? "true" : "false");
    tabHist.setAttribute("aria-selected", tab === "history" ? "true" : "false");
    tabTodo.classList.toggle("is-on", tab === "todo");
    tabHist.classList.toggle("is-on", tab === "history");
    addRow.hidden = tab !== "todo";
    filter.placeholder = tab === "history" ? "Search history" : "Filter";
    if (tab === "history") void loadHistory();
    if (fu) fu.showClosed(tab === "history");
    if (changed) {
      scroll.scrollTop = 0;
      draw(true);
      if (typeof ctx.onTab === "function") {
        try {
          ctx.onTab(tab);
        } catch (err) {
          api.log.error("ctx.onTab", err);
        }
      }
    }
  }

  // --- drawing ---------------------------------------------------------------

  /** Is someone typing in the list (an editor, the due or link field)? */
  function typingInList() {
    const a = document.activeElement;
    if (!a || !(list.contains(a) || (paneHost && paneHost.contains(a))) || !isTextEntry(a)) return false;
    // The ask box keeps its draft and caret across a redraw (askDrafts), so
    // an answer can land while the next question is typed — except mid-IME
    // composition, which a re-created field would break.
    return !isAskInput(a) || askComposing;
  }

  function isAskInput(n) {
    return !!n && !!n.classList && n.classList.contains("mfx-todo-ask-input");
  }

  /** Rebuild the list body, keeping scroll, focus and expanded rows; deferred
   * while a text field in the list has focus or a drag is in progress. */
  function draw(force) {
    if (disposed) return;
    if (!force && (drag || typingInList())) {
      pendingDraw = true;
      return;
    }
    pendingDraw = false;
    const y = scroll.scrollTop;
    const a = document.activeElement;
    const inList = !!a && list.contains(a);
    const key = inList ? a.getAttribute("data-key") || (a.closest("[data-key]") || {}).getAttribute?.("data-key") : null;
    const rows = [...list.querySelectorAll(".mfx-todo-row, .mfx-todo-hrow")];
    const focusedRow = inList ? a.closest(".mfx-todo-row, .mfx-todo-hrow") : null;
    const rowAt = focusedRow ? rows.indexOf(focusedRow) : -1;
    const caret = inList && isAskInput(a) ? [a.selectionStart, a.selectionEnd, a.scrollTop] : null;

    list.replaceChildren(...(tab === "todo" ? drawTodo() : drawHistory()));
    list.setAttribute("aria-busy", "false");
    scroll.scrollTop = y;
    drawPane();

    if (!inList) return;
    const pick = (k) => (k ? [...list.querySelectorAll("[data-key]")].find((n) => n.getAttribute("data-key") === k) : null);
    let target = pick(key);
    if (!target && focusedRow) target = pick(focusedRow.getAttribute("data-key"));
    if (!target && rowAt >= 0) {
      const now = [...list.querySelectorAll(".mfx-todo-row, .mfx-todo-hrow")];
      target = now[Math.min(rowAt, now.length - 1)] || null;
    }
    if (target) {
      target.focus({ preventScroll: true });
      if (caret && isAskInput(target) && typeof target.setSelectionRange === "function") {
        try {
          target.setSelectionRange(caret[0], caret[1]);
          target.scrollTop = caret[2];
        } catch (_) {
          /* a field that no longer takes a range */
        }
      }
    } else scroll.focus({ preventScroll: true });
  }

  function emptyState(head, line) {
    return el("div", { class: "mfx-todo-empty" }, el("div", { class: "mfx-todo-empty-head", text: head }), el("p", { class: "mfx-todo-empty-line", text: line }));
  }

  function drawTodo() {
    if (!loaded) {
      if (loadFailed) {
        return [
          el(
            "div",
            { class: "mfx-todo-empty" },
            el("div", { class: "mfx-todo-empty-head", text: "Could not load the list" }),
            el("p", { class: "mfx-todo-empty-line", text: loadFailed }),
            el("button", { class: "mfx-todo-btn", type: "button", text: "Try again", onClick: () => load() })
          ),
        ];
      }
      return [el("p", { class: "mfx-todo-loading", text: "Loading…" })];
    }
    if (embedded) return drawEmbedded();
    const fuOn = !!(fu && fuState && fuState.loaded);
    // Waits (waits.js): an approval wanted leads Needs you; what MindFlock
    // handles for the person is its own quiet group after the list.
    const split = splitYourList(fuOn ? todos.filter((t) => !isFollowupMirror(t)) : todos, Date.now() / 1000);
    const s = buildSections(split.mine, q, lingering);
    const approvals = split.approvals.filter((t) => matchesFilter(t, q));
    const handled = split.handled.filter((h) => matchesFilter(h.item, q));
    const fuNeedsN = fuOn ? fuState.needs : 0;
    const known = knownSessions();
    const parts = [];
    if (!s.open && !s.shown && !fuNeedsN && !approvals.length) {
      parts.push(emptyState("Nothing to do", EMPTY_LINE));
    } else if (!s.shown && !fuNeedsN && s.open && !approvals.length) {
      parts.push(emptyState("Nothing matches", "No open item mentions “" + q.trim() + "”. History has the finished ones."));
    }
    if (s.needsYou.length || fuNeedsN || approvals.length) {
      const n = s.needsYou.reduce((acc, g) => acc + g.items.length, 0) + fuNeedsN + approvals.length;
      parts.push(
        el(
          "section",
          { class: "mfx-todo-section is-needs", "aria-label": "Needs you" },
          el("h2", { class: "mfx-todo-section-head" }, el("span", { text: "Needs you" }), el("span", { class: "mfx-todo-count is-needs", text: String(n) })),
          approvals.length ? el("div", { class: "mfx-todo-rows", role: "list" }, approvals.map((t) => approvalCard(t, known))) : null,
          fuNeedsN ? fuNeeds : null,
          s.needsYou.map((g) =>
            el(
              "div",
              { class: "mfx-todo-group" },
              el("div", { class: "mfx-todo-group-head" }, g.session ? sessionChip(g.session, known, "group") : el("span", { class: "mfx-todo-muted", text: "No session" })),
              el(
                "div",
                { class: "mfx-todo-rows", role: "list" },
                g.items.map((t) => row(t, "ny:" + g.session, { group: true, known, tierChip: true }))
              )
            )
          )
        )
      );
    }
    if (s.rest.length) {
      parts.push(
        el(
          "section",
          { class: "mfx-todo-section", "aria-label": "To do" },
          s.needsYou.length ? el("h2", { class: "mfx-todo-section-head" }, el("span", { text: "To do" })) : null,
          s.rest.map((g) =>
            el(
              "div",
              { class: "mfx-todo-tier is-" + g.tier },
              s.showTiers ? el("h3", { class: "mfx-todo-tier-head" }, el("span", { text: TIER_LABELS[g.tier] }), el("span", { class: "mfx-todo-tier-n", text: String(g.items.length) })) : null,
              el(
                "div",
                { class: "mfx-todo-rows", role: "list" },
                g.items.map((t) => row(t, "rest", { known, tierChip: !s.showTiers }))
              )
            )
          )
        )
      );
    }
    const hg = handledGroup(handled, known);
    if (hg) parts.push(el("section", { class: "mfx-todo-section is-handled-section", "aria-label": "Handled for you" }, hg));
    if (fu) {
      const fuSection = followupsSection();
      if (fuSection) parts.push(fuSection);
    }
    const done = todos.filter((t) => t.done && !lingering.has(t.id)).length;
    if (done) {
      parts.push(
        el(
          "div",
          { class: "mfx-todo-foot" },
          el("button", { class: "mfx-todo-link-btn", type: "button", "data-key": "foot:history", text: done + " done recently · History", onClick: () => showTab("history") })
        )
      );
    }
    return parts;
  }

  /** The embedded To do tab: "Your list" (its own Needs you part first, then
   * the rest by tier, then "Handled for you") and "Watching" (the
   * follow-ups), matching the To-do dialog's groups. */
  function drawEmbedded() {
    const split = splitYourList(ownItems(todos), Date.now() / 1000);
    const s = buildSections(split.mine, q, lingering);
    const approvals = split.approvals.filter((t) => matchesFilter(t, q));
    const handled = split.handled.filter((h) => matchesFilter(h.item, q));
    const known = knownSessions();
    const nNeeds = approvals.length + s.needsYou.reduce((acc, g) => acc + g.items.length, 0);
    const yours = [];
    if (nNeeds) {
      yours.push(
        el(
          "div",
          { class: "mfx-todo-sub is-needs", "aria-label": asksLabel(calm) },
          el("h3", { class: "mfx-todo-tier-head mfx-todo-sub-head" }, el("span", { text: asksLabel(calm) }), el("span", { class: "mfx-todo-count is-needs", text: String(nNeeds) })),
          approvals.length ? el("div", { class: "mfx-todo-rows", role: "list" }, approvals.map((t) => approvalCard(t, known))) : null,
          s.needsYou.map((g) =>
            el(
              "div",
              { class: "mfx-todo-group" },
              el("div", { class: "mfx-todo-group-head" }, g.session ? sessionChip(g.session, known, "group") : el("span", { class: "mfx-todo-muted", text: "No session" })),
              el(
                "div",
                { class: "mfx-todo-rows", role: "list" },
                g.items.map((t) => row(t, "ny:" + g.session, { group: true, known, tierChip: true }))
              )
            )
          )
        )
      );
    }
    for (const g of s.rest) {
      yours.push(
        el(
          "div",
          { class: "mfx-todo-tier is-" + g.tier },
          s.showTiers || nNeeds ? el("h3", { class: "mfx-todo-tier-head" }, el("span", { text: TIER_LABELS[g.tier] }), el("span", { class: "mfx-todo-tier-n", text: String(g.items.length) })) : null,
          el(
            "div",
            { class: "mfx-todo-rows", role: "list" },
            g.items.map((t) => row(t, "rest", { known, tierChip: !(s.showTiers || nNeeds) }))
          )
        )
      );
    }
    const open = s.open + split.approvals.length;
    if (!open) yours.push(el("p", { class: "mfx-todo-sub-empty", text: split.handled.length ? "Nothing for you to do right now." : EMPTY_LINE }));
    else if (!s.shown && !approvals.length) yours.push(el("p", { class: "mfx-todo-sub-empty", text: "No open item mentions “" + q.trim() + "”." }));
    yours.push(handledGroup(handled, known));
    const parts = [
      el(
        "section",
        { class: "mfx-todo-section is-yours", "aria-label": "Your list" },
        el("h2", { class: "mfx-todo-section-head" }, el("span", { text: "Your list" }), open ? el("span", { class: "mfx-todo-count", text: String(open) }) : null),
        yours
      ),
    ];
    if (fu) {
      const w = watchingSection();
      if (w) parts.push(w);
    }
    const done = todos.filter((t) => t.done && !lingering.has(t.id)).length;
    if (done) {
      parts.push(
        el(
          "div",
          { class: "mfx-todo-foot" },
          el("button", { class: "mfx-todo-link-btn", type: "button", "data-key": "foot:history", text: done + " done recently · History", onClick: () => showTab("history") })
        )
      );
    }
    return parts;
  }

  // --- waits (waits.js) --------------------------------------------------------

  /** "Handled for you": what MindFlock does for the person — drawn under
   * For you, smaller and quieter. Open by default; localStorage
   * mf_todo_handled = "folded" draws it as two folded lines instead (a
   * temporary switch: the waits-place study's runner-up). */
  function handledGroup(handled, known) {
    if (!handled.length) return null;
    const rows = (hs) => el("div", { class: "mfx-todo-rows", role: "list" }, hs.map((h) => handledRow(h.item, h.kind, known)));
    if (handledMode(readLocal(HANDLED_KEY, "open")) === "folded") {
      const c = handledCounts(handled);
      const fold = (key, label, n, sub, hs) => {
        const on = handledOpen.has(key);
        return el(
          "div",
          { class: "mfx-todo-fold" + (on ? " is-open" : "") },
          el(
            "button",
            {
              class: "mfx-todo-fold-btn",
              type: "button",
              "aria-expanded": on ? "true" : "false",
              "data-key": "fold:" + key,
              onClick: () => {
                if (on) handledOpen.delete(key);
                else handledOpen.add(key);
                draw(true);
              },
            },
            icon("chevron"),
            el("span", { class: "mfx-todo-fold-label", text: label }),
            el("span", { class: "mfx-todo-tier-n", text: String(n) }),
            sub ? el("span", { class: "mfx-todo-fold-sub", text: sub }) : null
          ),
          on ? rows(hs) : null
        );
      };
      return el(
        "div",
        { class: "mfx-todo-sub is-handled is-folded", "aria-label": "Handled for you" },
        c.waiting ? fold("waiting", "Waiting on something", c.waiting, "An agent checks each of these when the time comes.", handled.filter((h) => h.kind !== "checked")) : null,
        c.checked ? fold("checked", "Checked for you", c.checked, "", handled.filter((h) => h.kind === "checked")) : null
      );
    }
    return el(
      "div",
      { class: "mfx-todo-sub is-handled", "aria-label": "Handled for you" },
      el("h3", { class: "mfx-todo-tier-head mfx-todo-sub-head" }, el("span", { text: "Handled for you" }), el("span", { class: "mfx-todo-tier-n", text: String(handled.length) })),
      rows(handled)
    );
  }

  /** A row under Handled for you: a quiet mark (a clock while it waits, a
   * dot while its check runs, a tick once checked), the text and ONE plain
   * line; a checked one offers "See what it found" (its thread, at the
   * report), the others a ⋯ (Stop waiting, Approve now, …). */
  function handledRow(t, kind, known) {
    const picked = !!paneHost && expanded.has(t.id);
    const isOpen = !paneHost && expanded.has(t.id);
    const mark =
      kind === "checking"
        ? el("span", { class: "mfx-todo-mark is-checking", title: "An agent is checking this now" }, el("span", { class: "mfx-todo-chat-dot", "aria-hidden": "true" }))
        : el("span", { class: "mfx-todo-mark is-" + kind, "aria-hidden": "true" }, icon(kind === "checked" ? "check" : "clock"));
    const found =
      kind === "checked"
        ? el(
            "button",
            {
              class: "mfx-todo-link-btn mfx-todo-found",
              type: "button",
              "data-key": "found:" + t.id,
              onClick: (e) => {
                e.stopPropagation();
                openChat(t.id);
              },
            },
            "See what it found"
          )
        : null;
    const node = el(
      "div",
      {
        class: "mfx-todo-row is-handled is-" + kind + (isOpen ? " is-open" : "") + (picked ? " is-picked" : "") + (t.done ? " is-done" : ""),
        role: "listitem",
        tabindex: "0",
        "aria-label": t.text,
        "data-key": "row:" + t.id,
        "data-id": t.id,
        "data-sel": t.done ? null : "todo:" + t.id,
        "aria-current": picked ? "true" : null,
        onClick: (e) => {
          if (e.detail > 1) return;
          if (e.target.closest("button, a, input, textarea, select, label, .mfx-todo-more")) return;
          toggleExpand(t.id);
        },
      },
      el(
        "div",
        { class: "mfx-todo-line" },
        mark,
        el("div", { class: "mfx-todo-main" }, el("span", { class: "mfx-todo-text" }, t.text ? renderInlineText(t.text) : "(no text)"), waitBits(t, found)),
        kind === "checked" ? null : menuButton(t)
      ),
      panelBlock(t),
      isOpen ? more(t, known) : null
    );
    return node;
  }

  /** The approval card, first under For you: the to-do, what happened,
   * exactly what an approval does, and the three answers. */
  function approvalCard(t, known) {
    const picked = !!paneHost && expanded.has(t.id);
    const isOpen = !paneHost && expanded.has(t.id);
    const w = approvalWords(t);
    const st = waitAct.get(t.id) || {};
    const chatBtn = hasChat(t, known) ? askButton(t, isOpen || picked) : null;
    return el(
      "div",
      {
        class: "mfx-todo-row is-approval" + (isOpen ? " is-open" : "") + (picked ? " is-picked" : ""),
        role: "listitem",
        tabindex: "0",
        "aria-label": t.text,
        "data-key": "row:" + t.id,
        "data-id": t.id,
        "data-sel": "todo:" + t.id,
        "aria-current": picked ? "true" : null,
        onClick: (e) => {
          if (e.detail > 1) return;
          if (e.target.closest("button, a, input, textarea, select, label, .mfx-todo-more")) return;
          toggleExpand(t.id);
        },
      },
      el(
        "div",
        { class: "mfx-todo-line" },
        el("span", { class: "mfx-todo-mark is-approval", "aria-hidden": "true" }, icon("agent")),
        el(
          "div",
          { class: "mfx-todo-main" },
          el("span", { class: "mfx-todo-text" }, t.text ? renderInlineText(t.text) : "(no text)"),
          el("p", { class: "mfx-todo-approval-seen", text: w.seen }),
          el("p", { class: "mfx-todo-approval-ask", text: w.ask }),
          // The action, quoted on its own line: its words are the to-do's,
          // so no sentence is built around them.
          el("blockquote", { class: "mfx-todo-approval-what", text: "“" + w.action + "”" }),
          el(
            "div",
            { class: "mfx-todo-wait-btns", "data-nosel": "" },
            approvalActions(t).map((a) =>
              el(
                "button",
                {
                  class: "mfx-todo-btn" + (a.primary ? " is-primary" : a.quiet ? " is-quiet" : ""),
                  type: "button",
                  "data-key": a.key + ":" + t.id,
                  disabled: !!st.sending,
                  // Not needed is a tick (with the list's own Undo); the
                  // others are the card's requests.
                  onClick: () => (a.key === "notneeded" ? setDone(t.id, true) : a.key === "approve" ? void approveItem(t.id, false) : void waitCall(t.id, "decline", a.body, "keep it as yours")),
                },
                a.key === "approve" && st.sending ? "Starting…" : a.label
              )
            )
          ),
          st.error ? el("div", { class: "mfx-todo-wait-err", role: "alert", text: st.error }) : null
        ),
        chatBtn
      ),
      isOpen ? more(t, known) : null
    );
  }

  /** Under an item's text: its one wait line, the reason and two answers
   * when its wait or check went wrong, the suggestion offer, and the
   * in-place panel (⋯ menu, "check this later" form, "Approve now?"). */
  function waitBits(t, extra) {
    if (t.done && !t.check) return null;
    const parts = [];
    const line = waitLine(t, new Date());
    const trouble = inTrouble(t);
    const st = waitAct.get(t.id) || {};
    const ui = waitUi.get(t.id);
    if (line) parts.push(el("div", { class: "mfx-todo-waitline" + (trouble ? " is-trouble" : "") }, el("span", { text: line })));
    if (extra) parts.push(extra);
    if (trouble) {
      const cs = checkState.get(t.id) || {};
      // waits.troubleActions: an action nobody answered gets the approval
      // card's answers (no check starts without Approve); the rest a
      // re-check and I'll do it.
      const btn = {
        approve_now: () =>
          el("button", { class: "mfx-todo-btn is-primary", type: "button", "data-key": "tapprove:" + t.id, disabled: !!st.sending || !canApproveNow(t), onClick: () => (waitUi.set(t.id, { mode: "confirm" }), draw(true), focusKey("approvenow:" + t.id)) }, "Approve now…"),
        decline: () => el("button", { class: "mfx-todo-btn", type: "button", "data-key": "tdecline:" + t.id, disabled: !!st.sending, onClick: () => void waitCall(t.id, "decline", {}, "keep it as yours") }, "I'll do it myself"),
        notneeded: () => el("button", { class: "mfx-todo-btn is-quiet", type: "button", "data-key": "tnotneeded:" + t.id, disabled: !!st.sending, onClick: () => setDone(t.id, true) }, "Not needed"),
        recheck: () =>
          el("button", { class: "mfx-todo-btn", type: "button", "data-key": "recheck:" + t.id, disabled: !!(cs.sending || st.sending), onClick: () => void startCheck([t.id], "") }, cs.sending ? "Sending…" : "Have an agent check again"),
        take_back: () => el("button", { class: "mfx-todo-btn", type: "button", "data-key": "mine:" + t.id, disabled: !!st.sending, onClick: () => void takeItBack(t.id) }, "I'll do it"),
      };
      // While Approve now's confirm is open it holds the answers (no second
      // Approve now above it).
      if (!(ui && ui.mode === "confirm")) parts.push(el("div", { class: "mfx-todo-wait-btns" }, troubleActions(t, Date.now() / 1000).map((k) => btn[k]())));
    } else if (offersSuggest(t, suggestNo) && !(ui && ui.mode === "form")) {
      parts.push(
        el(
          "div",
          { class: "mfx-todo-offer" },
          el("span", { class: "mfx-todo-offer-text", text: suggestLine(t) }),
          el("button", { class: "mfx-todo-link-btn", type: "button", "data-key": "offer:" + t.id, disabled: !!st.sending, onClick: () => void acceptSuggest(t.id) }, st.sending ? "Setting it up…" : "Let an agent check it then"),
          el("button", { class: "mfx-todo-link-btn is-quiet", type: "button", "data-key": "offerno:" + t.id, onClick: () => declineSuggest(t.id) }, "No")
        )
      );
    }
    if (st.error && !(ui && ui.mode === "form")) parts.push(el("div", { class: "mfx-todo-wait-err", role: "alert", text: st.error }));
    return parts.length ? el("div", { class: "mfx-todo-waitbits", "data-nosel": "" }, parts) : null;
  }

  /** The in-place panel, full width under the row's line. */
  function panelBlock(t) {
    const panel = waitPanel(t);
    return panel ? el("div", { class: "mfx-todo-panelwrap", "data-nosel": "" }, panel) : null;
  }

  /** The ⋯ on an open row: the wait actions, in place (never a window). */
  function menuButton(t) {
    if (t.done || String(t.id).startsWith("tmp-")) return null;
    const on = (waitUi.get(t.id) || {}).mode === "menu";
    return el(
      "button",
      {
        class: "mfx-todo-icon-btn mfx-todo-menu-btn",
        type: "button",
        "aria-haspopup": "true",
        "aria-expanded": on ? "true" : "false",
        "aria-label": "More for: " + t.text,
        title: "More",
        "data-key": "menu:" + t.id,
        onClick: (e) => {
          e.stopPropagation();
          if (on) waitUi.delete(t.id);
          else waitUi.set(t.id, { mode: "menu" });
          draw(true);
          if (!on) focusKey((waitOf(t) || {}).state === "waiting" ? "mstop:" + t.id : "mlater:" + t.id);
        },
      },
      icon("dots")
    );
  }

  function closePanel(id) {
    waitUi.delete(id);
    draw(true);
    focusKey("row:" + id);
  }

  function panelKey(id) {
    return (e) => {
      e.stopPropagation();
      if (e.key === "Escape") {
        e.preventDefault();
        closePanel(id);
      }
    };
  }

  function waitPanel(t) {
    const ui = waitUi.get(t.id);
    if (!ui || t.done) return null;
    const st = waitAct.get(t.id) || {};
    const w = waitOf(t);
    const waits = !!w && w.state === "waiting";
    if (ui.mode === "menu") {
      const items = [
        el("button", { class: "mfx-todo-menu-item", type: "button", role: "menuitem", "data-key": "mlater:" + t.id, onClick: () => openForm(t.id) }, waits ? "Change what it waits for…" : "Have an agent check this later…"),
        waits ? el("button", { class: "mfx-todo-menu-item", type: "button", role: "menuitem", "data-key": "mstop:" + t.id, disabled: !!st.sending, onClick: () => void stopWaiting(t.id) }, "Stop waiting") : null,
        canApproveNow(t) ? el("button", { class: "mfx-todo-menu-item", type: "button", role: "menuitem", "data-key": "mapprove:" + t.id, onClick: () => (waitUi.set(t.id, { mode: "confirm" }), draw(true), focusKey("approvenow:" + t.id)) }, "Approve now…") : null,
        // Declined ("I'll do it myself"): the person may still hand it over,
        // only through Approve (the same in-place confirm, now: true).
        canApproveAfterAll(t) ? el("button", { class: "mfx-todo-menu-item", type: "button", role: "menuitem", "data-key": "mafter:" + t.id, onClick: () => (waitUi.set(t.id, { mode: "confirm" }), draw(true), focusKey("approvenow:" + t.id)) }, "Have an agent do it after all…") : null,
      ];
      return el("div", { class: "mfx-todo-menu", role: "menu", "aria-label": "More for this to-do", onKeydown: panelKey(t.id) }, items);
    }
    if (ui.mode === "confirm") {
      return el(
        "div",
        { class: "mfx-todo-confirm", role: "group", onKeydown: panelKey(t.id) },
        el("span", { text: approveNowLine(t, new Date()) }),
        el("blockquote", { class: "mfx-todo-approval-what", text: "“" + ((approvalOf(t) || {}).what || "") + "”" }),
        el(
          "div",
          { class: "mfx-todo-wait-btns" },
          el("button", { class: "mfx-todo-btn is-primary", type: "button", "data-key": "approvenow:" + t.id, disabled: !!st.sending, onClick: () => void approveItem(t.id, true) }, st.sending ? "Starting…" : "Approve now"),
          el("button", { class: "mfx-todo-btn is-quiet", type: "button", "data-key": "approvecancel:" + t.id, onClick: () => closePanel(t.id) }, "Cancel")
        )
      );
    }
    return waitForm(t, ui);
  }

  function openForm(id) {
    const t = find(id);
    if (!t) return;
    // waits.formFor: a waiting wait opens on its own values and its
    // approval as it stands, so leaving the box alone sends none.
    const f = formFor(t);
    waitUi.set(id, { mode: "form", form: f });
    draw(true);
    focusKey(f.on === "time" ? "wfat:" + id : "wfpr:" + id);
  }

  /** "Have an agent check this later": when a PR merges, when it is live,
   * or at a time — a PR link box or a date-time box, and whether the
   * person approves its one action first. Its values live in waitUi, so a
   * redraw keeps them. */
  function waitForm(t, ui) {
    const f = ui.form;
    const set = (k, v) => {
      f[k] = v;
      f.error = "";
    };
    const choice = (on, label) =>
      el(
        "button",
        {
          class: "mfx-todo-wf-choice" + (f.on === on ? " is-on" : ""),
          type: "button",
          "aria-pressed": f.on === on ? "true" : "false",
          "data-key": "wfon:" + on + ":" + t.id,
          onClick: () => {
            set("on", on);
            draw(true);
            focusKey((on === "time" ? "wfat:" : "wfpr:") + t.id);
          },
        },
        label
      );
    const submit = (e) => {
      if (e.key === "Enter" && !e.isComposing) {
        e.preventDefault();
        void submitForm(t.id);
      }
    };
    const field =
      f.on === "time"
        ? el("input", { class: "mfx-todo-wf-input", type: "datetime-local", value: f.at || "", "aria-label": "When an agent checks it", "data-key": "wfat:" + t.id, onInput: (e) => set("at", e.target.value), onKeydown: submit })
        : el("input", {
            class: "mfx-todo-wf-input",
            type: "url",
            value: f.pr || "",
            placeholder: "Pull request link, https://github.com/…/pull/123",
            "aria-label": "The pull request's link",
            spellcheck: false,
            "data-key": "wfpr:" + t.id,
            onInput: (e) => set("pr", e.target.value),
            onKeydown: submit,
          });
    const approve = el("input", { type: "checkbox", checked: !!f.approve, "data-key": "wfappr:" + t.id, onChange: (e) => set("approve", e.target.checked) });
    return el(
      "div",
      { class: "mfx-todo-waitform", role: "group", "aria-label": "Have an agent check this later", onKeydown: panelKey(t.id) },
      el("div", { class: "mfx-todo-wf-head", text: "An agent checks this…" }),
      el("div", { class: "mfx-todo-wf-choices", role: "group" }, choice("pr_merged", "when a pull request (PR) merges"), choice("live", "when it is live"), choice("time", "at a time")),
      field,
      el("label", { class: "mfx-todo-wf-approve" }, approve, el("span", { text: "Ask me to approve first (it changes something outside the code)" })),
      f.note ? el("div", { class: "mfx-todo-wf-note", role: "status", text: f.note }) : null,
      el(
        "div",
        { class: "mfx-todo-wait-btns" },
        el("button", { class: "mfx-todo-btn is-primary", type: "button", "data-key": "wfgo:" + t.id, disabled: !!f.sending, onClick: () => void submitForm(t.id) }, f.sending ? "Saving…" : "Check it then"),
        el("button", { class: "mfx-todo-btn is-quiet", type: "button", "data-key": "wfcancel:" + t.id, onClick: () => closePanel(t.id) }, f.saved ? "Close" : "Cancel")
      ),
      f.error ? el("div", { class: "mfx-todo-wait-err", role: "alert", text: f.error }) : null
    );
  }

  async function submitForm(id) {
    const ui = waitUi.get(id);
    const t = find(id);
    if (!ui || !ui.form || !t || ui.form.sending) return;
    const body = formBody(ui.form, t);
    if (body.error) {
      ui.form.error = body.error;
      draw(true);
      return;
    }
    ui.form.sending = true;
    draw(true);
    const r = await waitCall(id, "wait", body, "set the wait", true);
    const now = waitUi.get(id);
    if (r && now && now.form && keptApproval(now.form, r.todo)) {
      // Saved, but the server kept an approval the person unticked (it
      // reaches outside the code): the box shows it ticked, and why.
      now.form.sending = false;
      now.form.approve = now.form.approveWas = true;
      now.form.note = KEPT_APPROVAL_LINE;
      now.form.saved = true;
      draw(true);
    } else if (r) {
      waitUi.delete(id);
      draw(true);
      focusKey("row:" + id);
    } else if (now && now.form) {
      now.form.sending = false;
      now.form.error = (waitAct.get(id) || {}).error || "Couldn't set the wait.";
      waitAct.delete(id);
      draw(true);
    }
  }

  /** POST /api/todo/items/<id>/<path>: the item comes back in place; a
   * failure is said under the item (or, `quiet`, left to the caller).
   * Returns the answer, or null. */
  async function waitCall(id, path, body, what, quiet) {
    if ((waitAct.get(id) || {}).sending) return null;
    waitAct.set(id, { sending: true });
    mutSeq++;
    inflight++;
    draw(true);
    let r = null;
    try {
      r = await call(api, "/api/todo/items/" + encodeURIComponent(id) + "/" + path, { json: body || {} });
      if (r && r.todo && r.todo.id) todos = todos.map((x) => (x.id === id ? r.todo : x));
      waitAct.delete(id);
    } catch (err) {
      api.log.error(what, err);
      // A 403 person_only is the device line; a 400 on /wait is the
      // server's reason (a PR link says what one looks like).
      const st = err && typeof err.status === "number" ? err.status : 0;
      const b = err && err.body && typeof err.body === "object" ? err.body : {};
      // A 409 on /wait: an agent check is starting or running.
      const line = st === 403 && b.reason === "person_only" ? PERSON_ONLY_LINE : st === 400 && path === "wait" ? refusalLine(400, b, "") : st === 409 && path === "wait" ? refusalLine(409, b, "") : "";
      waitAct.set(id, { error: line || (quiet ? "" : "Couldn't " + what + ": ") + errText(err) });
      r = null;
    } finally {
      inflight--;
      if (inflight === 0) scheduleLoad(250);
    }
    if (!disposed) {
      setTitle();
      draw(true);
    }
    return r;
  }

  /** Approve (or, `early`, Approve now): sends the action as drawn and its
   * token. A 409 (it changed since it was drawn) says so in place and
   * re-reads the list, so the card shows the new action before another
   * Approve; a start that failed or was busy leaves it unapproved, said on
   * the card with Approve still there. The card always redraws from the
   * item the server sent back, never from what was sent. */
  async function approveItem(id, early) {
    const t = find(id);
    if (!t || (waitAct.get(id) || {}).sending) return;
    const req = early ? waitRequest("approve_now", t) : approvalActions(t)[0];
    waitAct.set(id, { sending: true });
    mutSeq++;
    inflight++;
    draw(true);
    let res;
    let detail = "";
    try {
      const r = await api.request(req.path, { method: req.method, json: req.body });
      res = approveResult(200, r);
      detail = (r && typeof r.detail === "string" && r.detail) || "";
    } catch (err) {
      api.log.error("start the agent", err);
      res = err && typeof err.status === "number" && err.status ? approveResult(err.status, err.body) : { todo: null, approved: false, stale: false, error: "Couldn't start the agent: " + errText(err) };
    } finally {
      inflight--;
    }
    if (disposed) return;
    if (res.todo) todos = todos.map((x) => (x.id === id ? res.todo : x));
    // 409 changed: the card shows the action the item has now at once (the
    // re-read below confirms it), never the one that was sent.
    else if (res.stale && (res.what || res.token)) todos = todos.map((x) => (x.id === id ? withApproval(x, res.what, res.token) : x));
    if (res.approved) {
      waitAct.delete(id);
      waitUi.delete(id);
      checkState.set(id, { detail });
    } else {
      waitAct.set(id, { error: res.error });
      if (res.stale) waitUi.delete(id);
    }
    setTitle();
    draw(true);
    if (res.stale) await load();
    else if (inflight === 0) scheduleLoad(250);
  }

  async function stopWaiting(id) {
    const r = await waitCall(id, "wait", waitRequest("stop", { id }).body, "stop waiting");
    if (r) closePanel(id);
  }

  /** The suggestion, taken: the wait it names (an approval of the to-do's
   * own words when it reaches outside the code); with no PR named, the
   * form asks for one. */
  async function acceptSuggest(id) {
    const t = find(id);
    if (!t) return;
    const body = suggestBody(t);
    if (!body) {
      openForm(id);
      return;
    }
    await waitCall(id, "wait", body, "set the wait");
  }

  function declineSuggest(id) {
    suggestNo.add(id);
    const ids = new Set(todos.map((x) => x.id));
    suggestNo = new Set([...suggestNo].filter((x) => ids.has(x)));
    writeLocal(SUGGEST_NO_KEY, [...suggestNo]);
    draw(true);
    focusKey("row:" + id);
  }

  /** "I'll do it" on an item whose wait went wrong: plainly the person's
   * now (waits.js waitRequest("take_back"): /decline with an action nobody
   * answered, else /wait {cancel}). */
  async function takeItBack(id) {
    const item = find(id);
    if (!item) return;
    const r = waitRequest("take_back", item);
    await mutate(
      "keep it as yours",
      () => {
        if (item.wait && item.wait.state === "waiting") item.wait = Object.assign({}, item.wait, { state: "cancelled" });
        if (r.path.endsWith("/decline") && item.approval) item.approval = Object.assign({}, item.approval, { declined_at: Date.now() / 1000 });
      },
      () => call(api, r.path, { method: r.method, json: r.body })
    );
  }

  /** Embedded "Watching": every open follow-up, the ones that need you
   * first (their decision cards), then those being checked or watched. */
  function watchingSection() {
    const st = fuState || { loaded: false, needs: 0, checking: 0, watching: 0, line: "" };
    const open = st.needs + st.checking + st.watching;
    if (q.trim() && st.loaded && !open) return null;
    const rest = st.checking + st.watching;
    const head = el(
      "h2",
      { class: "mfx-todo-section-head mfx-todo-fu-head" },
      el("span", { text: "Watching" }),
      st.loaded && open ? el("span", { class: "mfx-todo-fu-line", text: st.line }) : null,
      el("span", { class: "mfx-todo-spacer" }),
      el("button", { class: "mfx-todo-link-btn", type: "button", "data-key": "fu:add", text: "Follow up…", title: "Add a follow-up", onClick: () => openFollowupAdd() })
    );
    const empty =
      st.loaded && !open
        ? el("p", { class: "mfx-todo-fu-empty", text: "Started something whose result only shows later? Follow up on it: MindFlock checks and tells you." })
        : null;
    return el(
      "section",
      { class: "mfx-todo-section mfx-todo-fu is-watching", "aria-label": "Watching", "data-key": "fu:section" },
      head,
      st.needs ? fuNeeds : null,
      rest || !st.loaded ? fuRest : null,
      empty
    );
  }

  /** The session chip: a button that focuses the session (host level 2), or
   * a muted label when the host cannot, or the session is gone. */
  function sessionChip(session, known, where) {
    const can = typeof (api.ui && api.ui.focusSession) === "function";
    const gone = goneSessions.has(session) || (known && !known.has(session));
    if (!can || gone) {
      return el("span", { class: "mfx-todo-chip is-session is-muted", title: gone ? session + " (no longer open)" : session }, icon("session"), el("span", { class: "mfx-todo-chip-text", text: session }));
    }
    return el(
      "button",
      {
        class: "mfx-todo-chip is-session",
        type: "button",
        title: "Go to " + session,
        "aria-label": "Go to session " + session,
        "data-key": where + ":sess:" + session,
        onClick: (e) => {
          e.stopPropagation();
          let ok = false;
          try {
            ok = api.ui.focusSession(session) !== false;
          } catch (err) {
            api.log.error("focusSession", err);
          }
          if (!ok) {
            goneSessions.add(session);
            showError(session + " is not open any more.");
            draw();
          }
        },
      },
      icon("session"),
      el("span", { class: "mfx-todo-chip-text", text: session })
    );
  }

  function chips(t, opts) {
    const out = [];
    const cc = checkChip(t);
    if (cc && !(t.done && cc.state !== "done")) {
      out.push(
        el(
          "button",
          {
            class: "mfx-todo-chip is-check is-" + cc.state,
            type: "button",
            title: cc.title,
            "aria-label": cc.label + ": " + cc.title,
            "data-key": "row:" + t.id + ":check",
            onClick: (e) => {
              e.stopPropagation();
              openChat(t.id);
            },
          },
          cc.state === "working" ? el("span", { class: "mfx-todo-chat-dot", "aria-hidden": "true" }) : icon("agent"),
          el("span", { class: "mfx-todo-chip-text", text: cc.label })
        )
      );
    }
    // An agent said it is done (the server's agent_done): only the person
    // checks it off, so it asks; Confirm is the checkbox's own setDone
    // (day-two audit, k). Reopen stays the unchecked box as it is.
    if (t.agent_done && !t.done) {
      const said = "An agent says this is done. Only you can check it off: Confirm if it is.";
      out.push(
        el(
          "button",
          {
            type: "button",
            class: "mfx-todo-chip is-agent-done",
            title: said,
            "aria-label": said,
            "data-key": "row:" + t.id + ":agentdone",
            onClick: (e) => {
              e.stopPropagation();
              setDone(t.id, true);
            },
          },
          icon("check"),
          el("span", { class: "mfx-todo-chip-text", text: "Agent says done · Confirm" })
        )
      );
    }
    // Calm: a plain ask sits under "For you" already — only Manual test says more.
    if (t.kind && KIND_LABELS[t.kind] && !(calm && t.kind === "needs_you"))
      out.push(el("span", { class: "mfx-todo-chip is-kind is-" + t.kind, text: KIND_LABELS[t.kind] }));
    const steps = opts.noSteps ? "" : stepChip(t);
    if (steps) {
      const c = stepCounts(t);
      const said = "Your steps: " + stepProgress(t);
      out.push(
        el(
          "span",
          { class: "mfx-todo-chip is-steps" + (c.done === c.total ? " is-all" : ""), title: said, "aria-label": said },
          icon("check"),
          el("span", { class: "mfx-todo-chip-text", text: steps })
        )
      );
    }
    const tier = tierOf(t);
    if (opts.tierChip && tier !== "normal") out.push(el("span", { class: "mfx-todo-chip is-tier is-" + tier, text: TIER_LABELS[tier] }));
    if (t.session && !opts.group) out.push(sessionChip(t.session, opts.known, "row:" + t.id));
    const src = t.source && t.source !== "you" ? SOURCE_LABELS[t.source] || "from " + t.source : "";
    if (src) out.push(el("span", { class: "mfx-todo-chip is-source", text: src }));
    const due = formatDue(t.due, new Date());
    if (due) {
      out.push(
        el(
          "span",
          { class: "mfx-todo-chip is-due" + (due.overdue ? " is-overdue" : "") + (due.soon ? " is-soon" : ""), title: due.title },
          icon("clock"),
          el("span", { class: "mfx-todo-chip-text", text: due.label })
        )
      );
    }
    if (t.link) {
      out.push(
        el(
          "a",
          { class: "mfx-todo-chip is-link", href: t.link, target: "_blank", rel: "noopener noreferrer", title: t.link, "aria-label": "Open link " + t.link, "data-key": "row:" + t.id + ":link", onClick: (e) => e.stopPropagation() },
          icon("link")
        )
      );
    }
    if (t.details && String(t.details).trim()) {
      out.push(el("span", { class: "mfx-todo-chip is-notes", title: "Has details", "aria-label": "Has details" }, icon("notes")));
    }
    return out;
  }

  /** One open item. `scope` names the run of rows it can be dragged within. */
  function row(t, scope, opts) {
    const picked = !!paneHost && expanded.has(t.id);
    const isOpen = !paneHost && expanded.has(t.id);
    const editing = editText === t.id;
    const check = el("input", {
      class: "mfx-todo-check",
      type: "checkbox",
      checked: !!t.done,
      "aria-label": "Done: " + t.text,
      "data-key": "chk:" + t.id,
      onChange: (e) => {
        e.stopPropagation();
        setDone(t.id, check.checked);
      },
      onClick: (e) => e.stopPropagation(),
    });
    const grip = el("span", { class: "mfx-todo-grip", title: "Drag to reorder (or Alt+Up / Alt+Down)", "aria-hidden": "true" }, icon("grip"));
    grip.addEventListener("pointerdown", (e) => startDrag(e, t.id, scope, node));
    const text = editing
      ? textEditor(t)
      : el(
          "span",
          {
            class: "mfx-todo-text",
            onDblclick: (e) => {
              e.preventDefault();
              startEditText(t.id);
            },
          },
          t.text ? renderInlineText(t.text) : "(no text)"
        );
    const expandBtn = el(
      "button",
      {
        class: "mfx-todo-icon-btn mfx-todo-expand",
        type: "button",
        "aria-expanded": isOpen ? "true" : "false",
        "aria-label": isOpen ? "Hide details" : "Show details",
        title: isOpen ? "Hide details" : "Show details",
        "data-key": "exp:" + t.id,
        onClick: (e) => {
          e.stopPropagation();
          toggleExpand(t.id);
        },
      },
      icon("chevron")
    );
    const chatBtn = hasChat(t, opts.known) ? askButton(t, isOpen || picked) : null;
    const checkLineBtn = checkButton(t);
    const node = el(
      "div",
      {
        class: "mfx-todo-row" + (isOpen ? " is-open" : "") + (picked ? " is-picked" : "") + (t.done ? " is-done" : "") + (t.id.startsWith("tmp-") ? " is-pending" : ""),
        role: "listitem",
        tabindex: "0",
        "aria-label": t.text,
        "data-key": "row:" + t.id,
        "data-id": t.id,
        "data-sel": "todo:" + t.id,
        "data-scope": scope,
        "aria-current": picked ? "true" : null,
        onClick: (e) => {
          if (e.detail > 1) return;
          if (e.target.closest("button, a, input, textarea, select, label, .mfx-todo-more, .mfx-todo-grip")) return;
          const sel = window.getSelection && window.getSelection();
          if (sel && !sel.isCollapsed && node.contains(sel.anchorNode)) return;
          toggleExpand(t.id);
        },
      },
      el("div", { class: "mfx-todo-line" }, grip, check, el("div", { class: "mfx-todo-main" }, text, el("span", { class: "mfx-todo-chips" }, chips(t, opts)), waitBits(t)), checkLineBtn, chatBtn, menuButton(t), expandBtn),
      panelBlock(t),
      isOpen ? more(t, opts.known) : null
    );
    return node;
  }

  function textEditor(t) {
    let cancelled = false;
    let doneEditing = false;
    const input = el("input", {
      class: "mfx-todo-text-edit",
      type: "text",
      value: t.text || "",
      "aria-label": "Edit text",
      "data-key": "edit:" + t.id,
      maxLength: 500,
      onKeydown: (e) => {
        e.stopPropagation();
        if (e.key === "Enter" && !e.isComposing) {
          e.preventDefault();
          finish(true);
        } else if (e.key === "Escape") {
          e.preventDefault();
          cancelled = true;
          finish(true);
        }
      },
      onBlur: () => finish(false),
      onClick: (e) => e.stopPropagation(),
    });
    function finish(refocus) {
      if (doneEditing) return;
      doneEditing = true;
      editText = null;
      const val = input.value.trim();
      const item = find(t.id);
      const changed = !cancelled && val && item && val !== item.text;
      // Swap back in place (the field may have lost focus to another field
      // in the list, which defers the full redraw).
      const span = el("span", { class: "mfx-todo-text", text: changed ? val : (item && item.text) || "" });
      span.addEventListener("dblclick", (e) => {
        e.preventDefault();
        startEditText(t.id);
      });
      if (input.isConnected) input.replaceWith(span);
      if (refocus) focusKey("row:" + t.id);
      if (changed) {
        void mutate(
          "rename the item",
          () => {
            item.text = val;
          },
          () => call(api, "/api/todo/items/" + encodeURIComponent(t.id), { method: "PATCH", json: { text: val } })
        );
      } else draw();
    }
    return input;
  }

  /** Matches in the list and, embedded with a pane, in the pane. */
  function findAll(selector) {
    const out = [...list.querySelectorAll(selector)];
    return paneHost ? out.concat([...paneHost.querySelectorAll(selector)]) : out;
  }

  function focusKey(k) {
    const n = findAll("[data-key]").find((x) => x.getAttribute("data-key") === k);
    if (n) n.focus({ preventScroll: false });
  }

  /** "Have an agent check" on an open row's line (one click). */
  function checkButton(t) {
    // An approval wanted: its card's Approve is the one way to start it.
    if (!canCheck(t) || wantsApproval(t)) return null;
    const st = checkState.get(t.id) || {};
    return el(
      "button",
      {
        class: "mfx-todo-ask-btn mfx-todo-check-line",
        type: "button",
        title: "Have an agent check this: it does or verifies it and reports here",
        "aria-label": "Have an agent check: " + t.text,
        "data-key": "chkline:" + t.id,
        disabled: !!st.sending,
        onClick: (e) => {
          e.stopPropagation();
          void startCheck([t.id], "");
        },
      },
      icon("agent")
    );
  }

  /** "Open as session" for a quiet check (it has no pane and no sidebar row
   * until then): the host un-quiets it and goes to it. Null when the host
   * cannot focus a session. */
  function openAsSession(session) {
    if (typeof (api.ui && api.ui.focusSession) !== "function") return null;
    return el(
      "button",
      {
        class: "mfx-todo-ask-btn mfx-todo-open-session",
        type: "button",
        title: "Show " + session + " as a session in the grid and sidebar. It then stays open until you close it.",
        "data-key": "chkopen:" + session,
        onClick: (e) => {
          e.stopPropagation();
          try {
            api.ui.focusSession(session);
          } catch (err) {
            api.log.error("focusSession", err);
          }
        },
      },
      icon("session"),
      el("span", { text: "Open as session" })
    );
  }

  /** The check part of an open row: the button and where it goes, or who is
   * on it. Inside `data-nosel`. */
  function checkArea(t, known) {
    if (t.done || wantsApproval(t)) return null;
    const st = checkState.get(t.id) || {};
    if (checking(t)) {
      const c = checkOf(t);
      return el(
        "div",
        { class: "mfx-todo-checkarea is-working", "data-nosel": "", role: "status" },
        el("span", { class: "mfx-todo-chat-dot", "aria-hidden": "true" }),
        el("span", { text: st.detail || (c.quiet ? "An agent is checking this in the background. Its report shows up in the conversation below." : c.session + " is checking this. Its report shows up in the conversation below.") }),
        c.quiet ? openAsSession(c.session) : null
      );
    }
    const w = checkWords(t, known);
    return el(
      "div",
      { class: "mfx-todo-checkarea", "data-nosel": "" },
      el("button", { class: "mfx-todo-btn mfx-todo-check-btn", type: "button", "data-key": "checkbtn:" + t.id, disabled: !!st.sending, onClick: () => void startCheck([t.id], "") }, icon("agent"), st.sending ? "Sending…" : w.button),
      el("span", { class: "mfx-todo-hint" + (st.error ? " is-error" : ""), text: st.error || w.hint })
    );
  }

  /** The chat button on a row's line: the number of messages, marked when
   * an answer came that the person has not seen, or a question waits. */
  function askButton(t, isOpen) {
    const th = threadOf(t);
    const fresh = isOpen ? 0 : unseenAnswers(t, chatSeen[t.id]);
    const who = t.session || "the agent";
    const label = fresh ? fresh + (fresh === 1 ? " new answer from " : " new answers from ") + who : waiting(t) ? "Waiting for " + who + "'s answer" : th.length ? th.length + (th.length === 1 ? " message" : " messages") + " with " + who : "Ask " + who + " about this";
    return el(
      "button",
      {
        class: "mfx-todo-ask-btn" + (fresh ? " is-new" : "") + (waiting(t) ? " is-waiting" : "") + (th.length ? " has-thread" : ""),
        type: "button",
        title: label,
        "aria-label": label,
        "data-key": "askbtn:" + t.id,
        onClick: (e) => {
          e.stopPropagation();
          openChat(t.id);
        },
      },
      icon("chat"),
      th.length ? el("span", { class: "mfx-todo-ask-n", text: String(th.length) }) : null
    );
  }

  function stamp(at) {
    const d = new Date((Number(at) || 0) * 1000);
    if (!at || isNaN(d.getTime())) return "";
    const today = new Date();
    return d.toDateString() === today.toDateString() ? clock(d) : d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " " + clock(d);
  }

  /** The thread under an open row and the box to ask. Inside `data-nosel`:
   * a click here is never a selection gesture. */
  function chatArea(t, known) {
    const target = askTarget(t, known);
    const th = threadOf(t);
    if (target.state === "none" && !th.length) return null;
    markSeen(t);
    const who = target.session || "the agent";
    const st = askState.get(t.id) || {};
    const parts = [];
    parts.push(
      el(
        "div",
        { class: "mfx-todo-chat-head" },
        icon("chat"),
        el("span", { class: "mfx-todo-chat-title", text: target.state === "none" ? (th.some((m) => m.kind === "check") ? "Agent check" : "Questions") : "Ask " + who }),
        target.state === "live" || target.state === "closed" ? el("span", { class: "mfx-todo-chat-sub", text: "what exactly they need you to do" }) : null
      )
    );
    if (th.length) {
      parts.push(
        el(
          "div",
          { class: "mfx-todo-thread", role: "log", "aria-label": "Conversation with " + who },
          th.map((m) =>
            el(
              "div",
              { class: "mfx-todo-msg is-" + m.role + (m.kind === "check" ? " is-check" : "") },
              el("div", { class: "mfx-todo-msg-who" }, el("span", { class: "mfx-todo-msg-name", text: m.role === "you" ? "You" : m.from || who }), el("span", { class: "mfx-todo-msg-time", text: m.pending ? "sending…" : stamp(m.at) })),
              m.role === "agent" ? renderDetails(m.text) : el("div", { class: "mfx-todo-msg-text", text: m.text }),
              amendedLine(m) ? el("div", { class: "mfx-todo-msg-note" }, icon("edit"), el("span", { text: amendedLine(m) })) : null,
              m.kind === "check" && m.role === "agent" ? el("div", { class: "mfx-todo-msg-note" }, icon("agent"), el("span", { text: "Agent check report" })) : null
            )
          )
        )
      );
    }
    if (st.error) {
      parts.push(
        el(
          "div",
          { class: "mfx-todo-chat-status is-error", role: "alert" },
          el("span", { text: st.error }),
          st.action === "reopen" ? el("button", { class: "mfx-todo-btn", type: "button", "data-key": "askreopen:" + t.id, text: "Reopen " + who + " and ask", onClick: () => void sendAsk(t.id, true) }) : null
        )
      );
    } else if (waiting(t) && !st.sending) {
      parts.push(el("div", { class: "mfx-todo-chat-status is-waiting", role: "status" }, el("span", { class: "mfx-todo-chat-dot", "aria-hidden": "true" }), el("span", { text: st.detail || "Waiting for " + who + "'s answer. It shows up here." })));
    }
    if (target.state === "remote") {
      parts.push(el("p", { class: "mfx-todo-chat-note", text: who + " runs on another computer. Sessions there are read-only from here, so ask on that computer." }));
    } else if (target.state === "none") {
      parts.push(el("p", { class: "mfx-todo-chat-note", text: "No session to ask about this one." }));
    } else {
      parts.push(askBox(t, target, who, st));
    }
    return el("section", { class: "mfx-todo-chat", "data-nosel": "", "aria-label": "Ask " + who }, parts);
  }

  function askBox(t, target, who, st) {
    const closed = target.state === "closed";
    const ta = el("textarea", {
      class: "mfx-todo-ask-input",
      rows: 1,
      maxLength: 4000,
      value: askDrafts.get(t.id) || "",
      placeholder: threadOf(t).length ? "Ask a follow-up…" : "What do you need to know? e.g. which account, what should I see…",
      "aria-label": "Ask " + who + " about this to-do",
      "data-key": "ask:" + t.id,
      disabled: !!st.sending,
      onInput: () => {
        if (ta.value) askDrafts.set(t.id, ta.value);
        else askDrafts.delete(t.id);
      },
      onCompositionstart: () => {
        askComposing = true;
      },
      onCompositionend: () => {
        askComposing = false;
      },
      onKeydown: (e) => {
        e.stopPropagation();
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          void sendAsk(t.id, closed);
        } else if (e.key === "Escape") {
          e.preventDefault();
          focusKey("row:" + t.id);
        }
      },
      onClick: (e) => e.stopPropagation(),
    });
    autoGrow(ta);
    const send = el("button", { class: "mfx-todo-btn is-primary mfx-todo-ask-send", type: "button", "data-key": "asksend:" + t.id, disabled: !!st.sending, onClick: () => void sendAsk(t.id, closed) }, closed ? "Reopen & ask" : st.sending ? "Sending…" : "Ask");
    return el(
      "div",
      { class: "mfx-todo-askbox" },
      el("div", { class: "mfx-todo-ask-row" }, ta, send),
      el("div", { class: "mfx-todo-hint", text: closed ? who + " is closed: asking reopens it from Recently closed, on its own folder. Enter asks · Shift+Enter new line" : "Enter asks · Shift+Enter new line · the answer shows up here" })
    );
  }

  function markSeen(t) {
    const at = lastAt(t);
    if (!at || (chatSeen[t.id] || 0) >= at) return;
    chatSeen = Object.assign({}, chatSeen, { [t.id]: at });
    cancel(seenTimer);
    seenTimer = later(() => {
      seenTimer = null;
      try {
        api.storage.set("chatSeen", pruneSeen(chatSeen, todos.map((x) => x.id)));
      } catch (_) {
        /* storage full or gone: "new" just shows again */
      }
    }, 500);
  }

  function focusAsk(id) {
    const ta = findAll(".mfx-todo-ask-input").find((x) => x.getAttribute("data-key") === "ask:" + id);
    if (ta && !ta.disabled) {
      ta.focus({ preventScroll: false });
      ta.setSelectionRange(ta.value.length, ta.value.length);
    }
    return ta;
  }

  function openChat(id) {
    openOne(id);
    draw(true);
    const ta = focusAsk(id);
    if (!ta) {
      const n = findAll(".mfx-todo-chat").find((x) => x.closest("[data-id]") && x.closest("[data-id]").dataset.id === id);
      if (n) n.scrollIntoView({ block: "nearest" });
    }
  }

  /** Send the draft of item `id` to the session that added it. `reopen`:
   * the session is closed; bring it back from Recently closed first. */
  async function sendAsk(id, reopen) {
    const t = find(id);
    const text = (askDrafts.get(id) || "").trim();
    if (!t || !text || (askState.get(id) || {}).sending) return;
    const msg = { role: "you", text, at: Date.now() / 1000, pending: true };
    askDrafts.delete(id);
    askState.set(id, { sending: true });
    t.thread = threadOf(t).concat([msg]);
    mutSeq++;
    inflight++;
    draw(true);
    try {
      const r = await call(api, "/api/todo/items/" + encodeURIComponent(id) + "/ask", { json: reopen ? { text, reopen: true } : { text } });
      if (r && r.todo && r.todo.id) todos = todos.map((x) => (x.id === id ? r.todo : x));
      askState.set(id, { detail: (r && r.detail) || "" });
    } catch (err) {
      api.log.error("ask", err);
      const f = askFailure(err);
      const item = find(id);
      if (item) item.thread = threadOf(item).filter((m) => m !== msg);
      if (!askDrafts.get(id)) askDrafts.set(id, text);
      askState.set(id, { error: f.line, action: f.action });
    } finally {
      inflight--;
      if (inflight === 0) scheduleLoad(250);
    }
    if (disposed) return;
    draw(true);
    focusAsk(id);
  }

  /** With a pane: the picked row's card there (or nothing), keeping focus,
   * the ask box's caret and the pane's scroll; tells the dialog what is
   * picked when that changed. */
  function drawPane() {
    if (!paneHost) return;
    let t = null;
    if (tab === "todo" && loaded) {
      if (wantFirst && !expanded.size) {
        const first = list.querySelector(".mfx-todo-row[data-id]");
        if (first && !first.dataset.id.startsWith("tmp-")) {
          expanded.add(first.dataset.id);
          first.classList.add("is-picked");
          first.setAttribute("aria-current", "true");
          wantFirst = false;
        }
      }
      for (const id of expanded) t = find(id) || null;
    }
    if (!t && tab === "todo" && !loaded) return; // keep the pick until the list is here
    if (!t) expanded.clear();
    const id = t ? t.id : null;
    const a = document.activeElement;
    const inPane = !!a && paneHost.contains(a);
    const key = inPane ? a.getAttribute("data-key") || (a.closest("[data-key]") || {}).getAttribute?.("data-key") : null;
    const caret = inPane && isAskInput(a) ? [a.selectionStart, a.selectionEnd, a.scrollTop] : null;
    const box = paneHost.parentElement;
    const y = box ? box.scrollTop : 0;
    paneHost.replaceChildren(...(t ? [detailCard(t, knownSessions())] : []));
    if (box) box.scrollTop = id === reportedPick ? y : 0;
    if (key) {
      const n = [...paneHost.querySelectorAll("[data-key]")].find((x) => x.getAttribute("data-key") === key);
      if (n) {
        n.focus({ preventScroll: true });
        if (caret && isAskInput(n) && typeof n.setSelectionRange === "function") {
          try {
            n.setSelectionRange(caret[0], caret[1]);
            n.scrollTop = caret[2];
          } catch (_) {
            /* a field that no longer takes a range */
          }
        }
      }
    }
    if (id !== reportedPick) {
      reportedPick = id;
      if (typeof ctx.onPick === "function") {
        try {
          ctx.onPick(id);
        } catch (err) {
          api.log.error("ctx.onPick", err);
        }
      }
    }
  }

  /** A picked row in the pane: done box, its text, chips and the expanded
   * part (details, the agent's check, the chat, fields). */
  function detailCard(t, known) {
    const check = el("input", {
      class: "mfx-todo-check",
      type: "checkbox",
      checked: !!t.done,
      "aria-label": "Done: " + t.text,
      "data-key": "pchk:" + t.id,
      onChange: () => setDone(t.id, check.checked),
    });
    return el(
      "div",
      { class: "mfx-todo-pane-card", "data-id": t.id },
      el("div", { class: "mfx-todo-pane-kind", text: "Your list" }),
      el(
        "div",
        { class: "mfx-todo-pane-head" },
        check,
        el("h3", { class: "mfx-todo-pane-title", title: "Double-click the row on the left to rename" }, t.text ? renderInlineText(t.text) : "(no text)"),
        checkButton(t)
      ),
      el("span", { class: "mfx-todo-chips" }, chips(t, { known, tierChip: true, noSteps: true })),
      more(t, known)
    );
  }

  /** The expanded part of a row: details, the person's steps, the chat,
   * editors, delete. */
  function more(t, known) {
    const fields = el("div", { class: "mfx-todo-fields" });
    const tier = tierOf(t);
    fields.append(
      el("div", { class: "mfx-todo-field" }, el("span", { class: "mfx-todo-field-label", text: "Priority" }), prioritySwitch(tier, (p) => setTier(t.id, p), "pri:" + t.id)),
      dueField(t),
      linkField(t),
      el(
        "button",
        { class: "mfx-todo-btn is-danger mfx-todo-delete", type: "button", "data-key": "del:" + t.id, onClick: (e) => (e.stopPropagation(), removeItem(t.id)) },
        icon("trash"),
        "Delete"
      )
    );
    const meta = [];
    if (t.created_at) {
      const d = new Date(Number(t.created_at) * 1000);
      if (!isNaN(d.getTime())) meta.push("Added " + d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " " + clock(d));
    }
    if (t.session) meta.push("for " + t.session);
    return el(
      "div",
      { class: "mfx-todo-more", onClick: (e) => e.stopPropagation() },
      detailsArea(t),
      stepsArea(t),
      checkArea(t, known),
      chatArea(t, known),
      fields,
      meta.length ? el("div", { class: "mfx-todo-meta", text: meta.join(" · ") }) : null
    );
  }

  function detailsArea(t) {
    if (editDetails === t.id) return detailsEditor(t);
    const has = t.details && String(t.details).trim();
    return el(
      "div",
      { class: "mfx-todo-details-wrap" + (has ? " has-details" : "") },
      has ? renderDetails(t.details, { onTask: (n, done) => setTaskBox(t.id, n, done), keyPrefix: "tbox:" + t.id }) : null,
      el(
        "button",
        { class: "mfx-todo-btn is-quiet", type: "button", "data-key": "editdet:" + t.id, onClick: () => startEditDetails(t.id) },
        icon("edit"),
        has ? "Edit details" : "Add details"
      )
    );
  }

  /** "Your steps": the to-do's hands-on checklist (model.stepsOf) right
   * under the details — a real checkbox per step (its label: the step and
   * what to expect, so a click on the words ticks it too), checked = struck
   * through. A tick is optimistic (setStep). Once every step is ticked an
   * open to-do offers "Check it off". Nothing when it has no steps. */
  function stepsArea(t) {
    const steps = stepsOf(t);
    if (!steps.length) return null;
    const c = stepCounts(t);
    const all = c.done === c.total;
    return el(
      "section",
      { class: "mfx-todo-steps" + (all ? " is-all-done" : ""), "aria-label": "Your steps" },
      el(
        "div",
        { class: "mfx-todo-steps-head" },
        el("span", { class: "mfx-todo-steps-title", text: "Your steps" }),
        el("span", { class: "mfx-todo-steps-count", role: "status", text: stepProgress(t) })
      ),
      el(
        "ol",
        { class: "mfx-todo-steps-list" },
        steps.map((s, i) => {
          const box = el("input", {
            class: "mfx-todo-step-check",
            type: "checkbox",
            checked: s.done,
            "data-key": "step:" + t.id + ":" + i,
            onChange: (e) => {
              e.stopPropagation();
              setStep(t.id, i, box.checked);
            },
            onClick: (e) => e.stopPropagation(),
          });
          return el(
            "li",
            { class: "mfx-todo-step" + (s.done ? " is-done" : "") },
            el(
              "label",
              { class: "mfx-todo-step-label" },
              box,
              el(
                "span",
                { class: "mfx-todo-step-body" },
                el("span", { class: "mfx-todo-step-text" }, renderInlineText(s.text)),
                s.expect ? el("span", { class: "mfx-todo-step-expect" }, el("span", { class: "mfx-todo-step-expect-label", text: "Expect " }), renderInlineText(s.expect)) : null
              )
            )
          );
        })
      ),
      all && !t.done
        ? el(
            "div",
            { class: "mfx-todo-steps-finish" },
            el("span", { class: "mfx-todo-steps-finish-line", text: "Every step done." }),
            el(
              "button",
              {
                class: "mfx-todo-btn is-primary",
                type: "button",
                "data-key": "stepsdone:" + t.id,
                onClick: (e) => {
                  e.stopPropagation();
                  setDone(t.id, true);
                  focusKey(paneHost ? "pchk:" + t.id : "chk:" + t.id);
                },
              },
              icon("check"),
              "Check it off"
            )
          )
        : null
    );
  }

  function detailsEditor(t) {
    let cancelled = false;
    let doneEditing = false;
    const ta = el("textarea", {
      class: "mfx-todo-details-edit",
      value: t.details || "",
      rows: 3,
      maxLength: 20000,
      placeholder: "Steps, commands (in ``` fences, one per block), links…",
      "aria-label": "Details",
      "data-key": "det:" + t.id,
      onKeydown: (e) => {
        e.stopPropagation();
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          finish(true);
        } else if (e.key === "Escape") {
          e.preventDefault();
          cancelled = true;
          finish(true);
        }
      },
      onBlur: () => finish(false),
    });
    const box = el("div", { class: "mfx-todo-details-wrap is-editing" }, ta, el("div", { class: "mfx-todo-hint", text: "Saved when you click away · Ctrl+Enter saves · Esc cancels" }));
    autoGrow(ta);
    function finish(refocus) {
      if (doneEditing) return;
      doneEditing = true;
      editDetails = null;
      const item = find(t.id);
      const val = ta.value.replace(/\s+$/, "");
      const changed = !cancelled && item && val !== (item.details || "");
      const shown = Object.assign({}, item || t, changed ? { details: val } : {});
      if (box.isConnected) box.replaceWith(detailsArea(shown));
      if (refocus) focusKey("editdet:" + t.id);
      if (changed) {
        void mutate(
          "save the details",
          () => {
            if (val) item.details = val;
            else delete item.details;
          },
          () => call(api, "/api/todo/items/" + encodeURIComponent(t.id), { method: "PATCH", json: { details: val } })
        );
      } else draw();
    }
    return box;
  }

  function dueField(t) {
    const current = parseDue(t.due) ? toDueString(parseDue(t.due)) : "";
    let saveTimer = null;
    const input = el("input", {
      class: "mfx-todo-input mfx-todo-due",
      type: "datetime-local",
      value: current,
      "aria-label": "Due",
      "data-key": "due:" + t.id,
      onChange: () => {
        cancel(saveTimer);
        saveTimer = later(save, 600);
      },
      onBlur: () => save(),
      onKeydown: (e) => {
        e.stopPropagation();
        if (e.key === "Enter") {
          e.preventDefault();
          save();
        }
      },
    });
    function save() {
      cancel(saveTimer);
      saveTimer = null;
      const item = find(t.id);
      if (!item) return;
      const v = input.value || "";
      if (v === (item.due || "")) return;
      setDue(t.id, v);
    }
    const clear = current
      ? el("button", { class: "mfx-todo-icon-btn", type: "button", "aria-label": "Clear the due time", title: "Clear", "data-key": "dueclr:" + t.id, onClick: () => setDue(t.id, "") }, icon("close"))
      : null;
    return el("label", { class: "mfx-todo-field" }, el("span", { class: "mfx-todo-field-label", text: "Due" }), el("span", { class: "mfx-todo-field-ctl" }, input, clear));
  }

  function linkField(t) {
    const input = el("input", {
      class: "mfx-todo-input mfx-todo-linkin",
      type: "url",
      value: t.link || "",
      placeholder: "https://…",
      "aria-label": "Link",
      "data-key": "link:" + t.id,
      onKeydown: (e) => {
        e.stopPropagation();
        if (e.key === "Enter") {
          e.preventDefault();
          input.blur();
        } else if (e.key === "Escape") {
          e.preventDefault();
          input.value = t.link || "";
          input.blur();
        }
      },
      onBlur: () => {
        const item = find(t.id);
        const v = input.value.trim();
        if (!item || v === (item.link || "")) return;
        void mutate(
          "save the link",
          () => {
            if (v) item.link = v;
            else delete item.link;
          },
          () => call(api, "/api/todo/items/" + encodeURIComponent(t.id), { method: "PATCH", json: { link: v } })
        );
      },
    });
    return el("label", { class: "mfx-todo-field is-wide" }, el("span", { class: "mfx-todo-field-label", text: "Link" }), input);
  }

  // --- history ---------------------------------------------------------------

  /** The open follow-ups (checking, watching) under the to-dos, with the
   * state in words and the way to add one. Null while a filter hides all. */
  function followupsSection() {
    const st = fuState || { loaded: false, needs: 0, checking: 0, watching: 0, line: "" };
    const open = st.needs + st.checking + st.watching;
    if (q.trim() && st.loaded && !open) return null;
    const rest = st.checking + st.watching;
    const head = el(
      "h2",
      { class: "mfx-todo-section-head mfx-todo-fu-head" },
      el("span", { text: "Follow-ups" }),
      st.loaded && open ? el("span", { class: "mfx-todo-fu-line", text: st.line }) : null,
      el("span", { class: "mfx-todo-spacer" }),
      el("button", { class: "mfx-todo-link-btn", type: "button", "data-key": "fu:add", text: "Follow up…", title: "Add a follow-up", onClick: () => openFollowupAdd() })
    );
    const empty =
      st.loaded && !open
        ? el("p", { class: "mfx-todo-fu-empty", text: "Started something whose result only shows later? Follow up on it: say what you want to find out and when, and MindFlock checks and tells you." })
        : null;
    return el("section", { class: "mfx-todo-section mfx-todo-fu", "aria-label": "Follow-ups", "data-key": "fu:section" }, head, rest || !st.loaded ? fuRest : null, empty);
  }

  function drawHistory() {
    const parts = drawHistoryTodos();
    if (fu && fuState && fuState.closed !== 0 && !(q.trim() && fuState.closed === null)) {
      parts.push(
        el(
          "section",
          { class: "mfx-todo-day mfx-todo-fu", "aria-label": "Closed follow-ups" },
          el("h2", { class: "mfx-todo-section-head" }, el("span", { text: "Closed follow-ups" }), fuState.closed ? el("span", { class: "mfx-todo-tier-n", text: String(fuState.closed) }) : null),
          fuClosed
        )
      );
    }
    return parts;
  }

  function drawHistoryTodos() {
    if (history === null) {
      if (historyFailed) {
        return [
          el(
            "div",
            { class: "mfx-todo-empty" },
            el("div", { class: "mfx-todo-empty-head", text: "Could not load history" }),
            el("p", { class: "mfx-todo-empty-line", text: historyFailed }),
            el("button", { class: "mfx-todo-btn", type: "button", text: "Try again", onClick: () => loadHistory() })
          ),
        ];
      }
      return [el("p", { class: "mfx-todo-loading", text: "Loading history…" })];
    }
    if (!history.length) {
      return [
        q.trim()
          ? emptyState("Nothing matches", "No finished or removed item mentions “" + q.trim() + "”.")
          : emptyState("No history yet", "Items you check off or delete land here, newest first. Restore brings one back."),
      ];
    }
    const known = knownSessions();
    return groupHistoryByDay(history, new Date()).map((day) =>
      el(
        "section",
        { class: "mfx-todo-day", "aria-label": day.label },
        el("h2", { class: "mfx-todo-section-head" }, el("span", { text: day.label }), el("span", { class: "mfx-todo-tier-n", text: String(day.items.length) })),
        el(
          "div",
          { class: "mfx-todo-rows", role: "list" },
          day.items.map((h) => historyRow(h, known))
        )
      )
    );
  }

  function hKey(h) {
    return h.id + "@" + closedAt(h);
  }

  function historyRow(h, known) {
    const k = hKey(h);
    const isOpen = hExpanded.has(k);
    const removed = h.outcome === "removed";
    const at = closedAt(h);
    const asking = forgetAsk === k;
    const head = el(
      "div",
      { class: "mfx-todo-line" },
      el(
        "span",
        { class: "mfx-todo-outcome is-" + (removed ? "removed" : "done"), title: removed ? "Dismissed" : "Done" },
        icon(removed ? "trash" : "check"),
        el("span", { class: "mfx-todo-outcome-word", text: removed ? "Dismissed" : "Done" })
      ),
      el(
        "div",
        { class: "mfx-todo-main" },
        el("span", { class: "mfx-todo-text", text: h.text || "(no text)" }),
        el(
          "span",
          { class: "mfx-todo-chips" },
          h.kind && KIND_LABELS[h.kind] ? el("span", { class: "mfx-todo-chip is-kind is-" + h.kind, text: KIND_LABELS[h.kind] }) : null,
          h.session ? sessionChip(h.session, known, "h:" + k) : null,
          h.details && String(h.details).trim() ? el("span", { class: "mfx-todo-chip is-notes", title: "Has details", "aria-label": "Has details" }, icon("notes")) : null
        )
      ),
      el("span", { class: "mfx-todo-time", text: at ? clock(new Date(at * 1000)) : "" })
    );
    const body = isOpen
      ? el(
          "div",
          { class: "mfx-todo-more", onClick: (e) => e.stopPropagation() },
          h.details && String(h.details).trim() ? renderDetails(h.details) : null,
          el(
            "div",
            { class: "mfx-todo-fields" },
            el("button", { class: "mfx-todo-btn", type: "button", "data-key": "hres:" + k, onClick: () => restore(h) }, icon("restore"), "Restore"),
            asking
              ? el(
                  "span",
                  { class: "mfx-todo-ask", role: "group", "aria-label": "Forget this entry?" },
                  el("span", { text: "Forget for good?" }),
                  el("button", { class: "mfx-todo-btn is-danger", type: "button", text: "Yes", "data-key": "hyes:" + k, onClick: () => forget(h) }),
                  el("button", { class: "mfx-todo-btn", type: "button", text: "No", "data-key": "hno:" + k, onClick: () => ((forgetAsk = null), draw(), focusKey("hfor:" + k)) })
                )
              : el("button", { class: "mfx-todo-btn is-quiet", type: "button", "data-key": "hfor:" + k, onClick: () => ((forgetAsk = k), draw(), focusKey("hno:" + k)) }, icon("trash"), "Forget")
          )
        )
      : null;
    const node = el(
      "div",
      {
        class: "mfx-todo-hrow" + (isOpen ? " is-open" : "") + (removed ? " is-removed" : ""),
        role: "listitem",
        tabindex: "0",
        "aria-expanded": isOpen ? "true" : "false",
        "aria-label": (removed ? "Dismissed: " : "Done: ") + (h.text || ""),
        "data-key": "hrow:" + k,
        "data-sel": "hist:" + h.id,
        "data-hkey": k,
        onClick: (e) => {
          if (e.target.closest("button, a, input, textarea, .mfx-todo-more")) return;
          toggleHistory(k);
        },
      },
      head,
      body
    );
    return node;
  }

  function toggleHistory(k) {
    if (hExpanded.has(k)) hExpanded.delete(k);
    else hExpanded.add(k);
    if (forgetAsk === k) forgetAsk = null;
    draw();
  }

  async function restore(h) {
    const r = await mutate("restore the item", null, () => call(api, "/api/todo/history/" + encodeURIComponent(h.id) + "/restore", { method: "POST" }));
    if (!r) return;
    hExpanded.delete(hKey(h));
    history = (history || []).filter((x) => hKey(x) !== hKey(h));
    draw();
    showUndo("Restored · " + (h.text || ""), () => showTab("todo"), "Show");
    scheduleHistory(300);
  }

  async function forget(h) {
    const k = hKey(h);
    forgetAsk = null;
    const prev = history;
    const r = await mutate(
      "forget the entry",
      () => {
        history = (history || []).filter((x) => hKey(x) !== k);
        if (!h.outcome || h.outcome === "done") todos = todos.filter((t) => !(t.id === h.id && t.done));
      },
      () => call(api, "/api/todo/history/" + encodeURIComponent(h.id), { method: "DELETE" })
    );
    if (!r) {
      history = prev;
      scheduleHistory(0);
    }
  }

  // --- actions ---------------------------------------------------------------

  /** Open row `id` (with a pane: the one picked row). */
  function openOne(id) {
    if (paneHost && !expanded.has(id)) {
      expanded.clear();
      wantFirst = false;
    }
    expanded.add(id);
  }

  /** With a pane: pick row `id` ("first": the list's first row, once there
   * is one; null: none). */
  function pickItem(id) {
    if (id === "first") {
      if (expanded.size) return;
      wantFirst = true;
      draw();
      return;
    }
    wantFirst = false;
    if (id ? expanded.size === 1 && expanded.has(id) : !expanded.size) return;
    expanded.clear();
    if (id) expanded.add(id);
    if (editDetails && editDetails !== id) editDetails = null;
    draw(true);
  }

  function toggleExpand(id) {
    if (paneHost) {
      pickItem(id);
      return;
    }
    if (expanded.has(id)) {
      expanded.delete(id);
      if (editDetails === id) editDetails = null;
    } else expanded.add(id);
    draw();
  }

  // The editor takes focus in the same task as the redraw: a key typed
  // right after the click must never reach the row (Space = done).
  function startEditText(id) {
    if (!find(id)) return;
    editText = id;
    draw(true);
    const input = list.querySelector(".mfx-todo-text-edit");
    if (input) {
      input.focus();
      input.select();
    }
  }

  function startEditDetails(id) {
    editDetails = id;
    openOne(id);
    draw(true);
    const ta = findAll(".mfx-todo-details-edit")[0];
    if (ta) {
      ta.focus();
      ta.setSelectionRange(ta.value.length, ta.value.length);
    }
  }

  async function quickAdd() {
    const text = addInput.value.trim();
    if (!text) return;
    addInput.value = "";
    const body = { text, source: "you" };
    const s = tagOn ? currentSession() : "";
    if (s) body.session = s;
    const tmp = Object.assign({ id: "tmp-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), done: false, created_at: Date.now() / 1000 }, body);
    const r = await mutate(
      "add the item",
      () => {
        todos = sortByTier(openItems(todos).concat([tmp])).concat(todos.filter((t) => t.done));
      },
      () => call(api, "/api/todo/items", { json: body })
    );
    const added = r && Array.isArray(r.added) && r.added[0];
    const updated = r && Array.isArray(r.updated) && r.updated[0];
    const real = added || updated;
    if (real && real.id) todos = todos.map((t) => (t.id === tmp.id ? real : t)).filter((t, i, all) => all.findIndex((x) => x.id === t.id) === i);
    else todos = todos.filter((t) => t.id !== tmp.id);
    if (!r && !addInput.value) addInput.value = text;
    draw();
  }

  function setDone(id, done) {
    const item = find(id);
    if (!item) return;
    // Checked off here: the row stays, crossed out, until the person leaves
    // the list (leaveList) — a slip is one click to undo, and the list does
    // not jump under the pointer.
    if (done) lingering.add(id);
    else lingering.delete(id);
    void mutate(
      done ? "check the item off" : "reopen the item",
      () => {
        item.done = done;
        if (done) item.done_at = Date.now() / 1000;
        else delete item.done_at;
      },
      () => call(api, "/api/todo/items/" + encodeURIComponent(id), { method: "PATCH", json: { done } })
    );
    hideUndo();
  }

  /** Tick (or untick) step `index` of a to-do: optimistic, then ONE step's
   * PATCH — its text rides along, so a list replaced meanwhile is a 409
   * (the error line) and the refetch shows the new steps. */
  function setStep(id, index, done) {
    const item = find(id);
    const step = item ? stepsOf(item)[index] : null;
    if (!step) return;
    void mutate(
      done ? "check the step off" : "untick the step",
      () => {
        item.steps = withStep(item, index, done).steps;
      },
      () => call(api, "/api/todo/items/" + encodeURIComponent(id), { method: "PATCH", json: { step: { index, text: step.text, done } } })
    );
  }

  /** Tick (or untick) the `n`-th `- [ ]` box of a to-do's details: the box
   * changes in the text (model.toggleTaskBox), saved as a details PATCH. */
  function setTaskBox(id, n, done) {
    const item = find(id);
    if (!item) return;
    const next = toggleTaskBox(item.details || "", n, done);
    if (next === null || next === item.details) return;
    void mutate(
      "save the details",
      () => {
        item.details = next;
      },
      () => call(api, "/api/todo/items/" + encodeURIComponent(id), { method: "PATCH", json: { details: next } })
    );
  }

  /** The person left the list (another tab, another window, the pane out of
   * sight): the items they checked off go to History's side for good. */
  function leaveList() {
    if (!lingering.size) return;
    lingering.clear();
    draw();
  }

  function removeItem(id) {
    const item = find(id);
    if (!item) return;
    const before = sortByTier(openItems(todos)).map((t) => t.id);
    expanded.delete(id);
    void mutate(
      "delete the item",
      () => {
        todos = todos.filter((t) => t.id !== id);
      },
      () => call(api, "/api/todo/items/" + encodeURIComponent(id), { method: "DELETE" })
    );
    showUndo("Deleted · " + item.text, () =>
      mutate(
        "restore the item",
        () => {
          todos = applyOrder(todos.concat([Object.assign({}, item)]), before);
        },
        async () => {
          await call(api, "/api/todo/history/" + encodeURIComponent(id) + "/restore", { method: "POST" });
          // Restore lands at the end of its tier: put it back where it was.
          return call(api, "/api/todo/order", { json: { ids: before } });
        }
      )
    );
  }

  function setTier(id, tier) {
    const item = find(id);
    if (!item || tierOf(item) === tier) return;
    void mutate(
      "change the priority",
      () => {
        todos = applyTier(todos, id, tier);
      },
      () => call(api, "/api/todo/items/" + encodeURIComponent(id), { method: "PATCH", json: { priority: tier } })
    );
  }

  function setDue(id, due) {
    const item = find(id);
    if (!item) return;
    void mutate(
      "save the due time",
      () => {
        if (due) item.due = due;
        else delete item.due;
      },
      () => call(api, "/api/todo/items/" + encodeURIComponent(id), { method: "PATCH", json: { due } })
    );
  }

  /** Apply a move computed by orderAfterDrop / orderAfterStep. */
  function applyMove(id, move) {
    if (!move || !move.changed) return;
    void mutate(
      "reorder",
      () => {
        if (move.priority) todos = applyTier(todos, id, move.priority);
        todos = applyOrder(todos, move.ids);
      },
      async () => {
        if (move.priority) {
          await call(api, "/api/todo/items/" + encodeURIComponent(id), { method: "PATCH", json: { priority: move.priority } });
        }
        return call(api, "/api/todo/order", { json: { ids: move.ids } });
      }
    );
  }

  function scopeRows(scope) {
    return [...list.querySelectorAll(".mfx-todo-row")].filter((r) => r.dataset.scope === scope);
  }

  function step(id, dir) {
    const node = list.querySelector('.mfx-todo-row[data-id="' + CSS.escape(id) + '"]');
    if (!node) return;
    const moving = find(id);
    if (!moving || moving.done) return;
    const visible = scopeRows(node.dataset.scope)
      .map((r) => find(r.dataset.id))
      .filter((t) => t && !t.done);
    applyMove(id, orderAfterStep(sortByTier(openItems(todos)), visible, id, dir));
  }

  // --- drag ------------------------------------------------------------------

  function startDrag(e, id, scope, node) {
    if (e.button !== 0 || tab !== "todo") return;
    const dragged = find(id);
    if (dragged && dragged.done) return;
    e.preventDefault();
    e.stopPropagation();
    const grip = e.currentTarget;
    try {
      grip.setPointerCapture(e.pointerId);
    } catch (_) {
      /* synthetic */
    }
    drag = { id, scope, node, grip, pointerId: e.pointerId, y0: e.clientY, y: e.clientY, active: false, target: null, raf: 0 };
    grip.addEventListener("pointermove", onDragMove);
    grip.addEventListener("pointerup", onDragEnd);
    grip.addEventListener("pointercancel", onDragCancel);
    window.addEventListener("keydown", onDragKey, true);
  }

  function onDragMove(e) {
    if (!drag || e.pointerId !== drag.pointerId) return;
    drag.y = e.clientY;
    if (!drag.active) {
      if (Math.abs(drag.y - drag.y0) < 4) return;
      drag.active = true;
      drag.node.classList.add("is-dragging");
      root.classList.add("is-dragging");
      const tick = () => {
        if (!drag || !drag.active) return;
        const r = scroll.getBoundingClientRect();
        const edge = 36;
        if (drag.y < r.top + edge) scroll.scrollTop -= Math.ceil((r.top + edge - drag.y) / 4);
        else if (drag.y > r.bottom - edge) scroll.scrollTop += Math.ceil((drag.y - (r.bottom - edge)) / 4);
        track();
        drag.raf = requestAnimationFrame(tick);
      };
      drag.raf = requestAnimationFrame(tick);
    }
    track();
  }

  /** Where would a drop land now? Sets drag.target and places the line. */
  function track() {
    const rows = scopeRows(drag.scope).filter((r) => r !== drag.node);
    if (!rows.length) {
      drag.target = null;
      dropLine.hidden = true;
      return;
    }
    let anchor = rows.find((r) => {
      const b = r.getBoundingClientRect();
      return drag.y < b.top + b.height / 2;
    });
    let place = "before";
    if (!anchor) {
      anchor = rows[rows.length - 1];
      place = "after";
    }
    drag.target = { anchorId: anchor.dataset.id, place };
    const box = anchor.getBoundingClientRect();
    const base = scroll.getBoundingClientRect();
    const y = (place === "before" ? box.top - 3 : box.bottom + 2) - base.top + scroll.scrollTop;
    dropLine.style.top = Math.round(y) + "px";
    dropLine.style.left = Math.round(box.left - base.left) + "px";
    dropLine.style.width = Math.round(box.width) + "px";
    const from = find(drag.id);
    const to = find(anchor.dataset.id);
    const tierTo = to ? tierOf(to) : null;
    const label = dropLine.firstChild;
    if (from && tierTo && tierOf(from) !== tierTo) {
      label.textContent = "Move to " + TIER_LABELS[tierTo];
      label.hidden = false;
    } else {
      label.textContent = "";
      label.hidden = true;
    }
    dropLine.hidden = false;
  }

  function endDrag(commit) {
    const d = drag;
    if (!d) return;
    drag = null;
    if (d.raf) cancelAnimationFrame(d.raf);
    d.grip.removeEventListener("pointermove", onDragMove);
    d.grip.removeEventListener("pointerup", onDragEnd);
    d.grip.removeEventListener("pointercancel", onDragCancel);
    window.removeEventListener("keydown", onDragKey, true);
    try {
      d.grip.releasePointerCapture(d.pointerId);
    } catch (_) {
      /* already released */
    }
    d.node.classList.remove("is-dragging");
    root.classList.remove("is-dragging");
    dropLine.hidden = true;
    if (commit && d.active && d.target) {
      applyMove(d.id, orderAfterDrop(sortByTier(openItems(todos)), d.id, d.target.anchorId, d.target.place));
    }
    if (pendingDraw) draw();
  }

  function onDragEnd(e) {
    if (drag && e.pointerId === drag.pointerId) endDrag(true);
  }
  function onDragCancel(e) {
    if (drag && e.pointerId === drag.pointerId) endDrag(false);
  }
  function onDragKey(e) {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      endDrag(false);
    }
  }

  // --- keyboard --------------------------------------------------------------

  function allRows() {
    return [...list.querySelectorAll(".mfx-todo-row, .mfx-todo-hrow")];
  }

  function onKey(e) {
    if (disposed || e.defaultPrevented) return;
    // Ctrl/Cmd+F focuses the filter, as on Intake's lists — from a text box
    // too, so it comes before the text-entry return below.
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === "f" || e.key === "F")) {
      e.preventDefault();
      filter.focus();
      filter.select();
      return;
    }
    const t = e.target;
    if (isTextEntry(t)) return;
    const plain = !e.ctrlKey && !e.metaKey && !e.altKey;
    const inLists = scroll.contains(t);
    if (inLists || sel.size()) {
      if (inLists && (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === "a" || e.key === "A")) {
        e.preventDefault();
        sel.selectAll();
        return;
      }
      if (sel.size() && plain && (e.key === "Delete" || e.key === "Backspace")) {
        e.preventDefault();
        deleteSelected();
        return;
      }
      if (sel.size() && e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        sel.clear();
        return;
      }
    }
    if (plain && (e.key === "n" || e.key === "N") && !e.shiftKey) {
      e.preventDefault();
      if (tab !== "todo") showTab("todo");
      addInput.focus();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === "z" || e.key === "Z") && undo) {
      e.preventDefault();
      runUndo();
      return;
    }
    const rowNode = t && t.closest ? t.closest(".mfx-todo-row, .mfx-todo-hrow") : null;
    const rows = allRows();
    if (!rowNode || !list.contains(rowNode)) {
      // From the tabs / filter area: ArrowDown enters the list.
      if (plain && e.key === "ArrowDown" && rows.length && head.contains(t)) {
        e.preventDefault();
        rows[0].focus();
      }
      return;
    }
    const onRow = t === rowNode;
    const isTodo = rowNode.classList.contains("mfx-todo-row");
    const id = rowNode.dataset.id;
    const at = rows.indexOf(rowNode);
    if (e.altKey && !e.ctrlKey && !e.metaKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
      if (!isTodo) return;
      e.preventDefault();
      step(id, e.key === "ArrowUp" ? -1 : 1);
      return;
    }
    if (!plain) return;
    switch (e.key) {
      case "ArrowUp":
      case "ArrowDown": {
        e.preventDefault();
        const next = rows[at + (e.key === "ArrowUp" ? -1 : 1)];
        if (next) next.focus();
        else if (e.key === "ArrowUp" && tab === "todo") addInput.focus();
        return;
      }
      case "Home":
      case "End":
        if (!onRow) return;
        e.preventDefault();
        (e.key === "Home" ? rows[0] : rows[rows.length - 1]).focus();
        return;
      case " ":
        if (!onRow || !isTodo) return;
        e.preventDefault();
        setDone(id, true);
        return;
      case "Enter":
      case "F2":
        if (!onRow) return;
        e.preventDefault();
        if (isTodo) startEditText(id);
        else toggleHistory(rowNode.dataset.hkey);
        return;
      case "ArrowRight":
      case "ArrowLeft": {
        if (!onRow) return;
        e.preventDefault();
        const want = e.key === "ArrowRight";
        if (isTodo) {
          if (expanded.has(id) !== want) toggleExpand(id);
        } else if (hExpanded.has(rowNode.dataset.hkey) !== want) toggleHistory(rowNode.dataset.hkey);
        return;
      }
      case "1":
      case "2":
      case "3":
        if (!isTodo) return;
        e.preventDefault();
        setTier(id, { 1: "high", 2: "normal", 3: "low" }[e.key]);
        return;
      case "Delete":
        if (!onRow || !isTodo) return;
        e.preventDefault();
        removeItem(id);
        return;
      default:
    }
  }

  /** A deferred redraw runs once the person leaves the field. */
  function onFocusOut() {
    if (!pendingDraw) return;
    later(() => {
      if (pendingDraw && !typingInList() && !drag) draw();
    }, 0);
  }

  root.addEventListener("keydown", onKey);
  list.addEventListener("focusout", onFocusOut);
  const onEnter = () => tag.refresh();
  root.addEventListener("pointerenter", onEnter);
  scroll.tabIndex = -1;

  // --- follow-ups + selection -------------------------------------------------
  const fuSig = (st) => (st ? [st.loaded, st.failed, st.needs, st.checking, st.watching, st.line, st.closed].join("|") : "");
  try {
    fu = renderFollowups(
      followupApi(api),
      { el: document.createElement("div"), surfaceId: "list", setTitle() {}, close() {} },
      {
        embed: {
          needsEl: fuNeeds,
          restEl: fuRest,
          closedEl: fuClosed,
          stripEl: fuStrip,
          scrollEl: scroll,
          onState: (st) => {
            const changed = fuSig(st) !== fuSig(fuState);
            fuState = st;
            if (changed && fu) draw();
          },
        },
      }
    );
  } catch (err) {
    api.log.error("follow-ups", err);
    fu = null;
  }
  const sel = selectionController(scroll, onSelection);

  // --- start -----------------------------------------------------------------
  function showFollowups() {
    showTab("todo");
    later(() => {
      const n = list.querySelector('[data-key="fu:section"]');
      if (n) n.scrollIntoView({ block: "start" });
    }, 0);
  }
  const view = {
    embedded,
    onScreen: () => !disposed && root.isConnected,
    showTab: (t) => (t === "followups" ? showFollowups() : showTab(t)),
  };
  live.add(view);
  if (typeof ctx.onControls === "function") {
    try {
      ctx.onControls({ showTab: view.showTab, tab: () => tab, pick: (id) => (paneHost ? pickItem(id === "first" ? "first" : id ? String(id) : null) : undefined) });
    } catch (err) {
      api.log.error("ctx.onControls", err);
    }
  }
  showTab(tab);
  draw(true);
  void load();
  if (scrollToFollowups) {
    scrollToFollowups = false;
    // After the first load, so the section is where it will stay.
    later(showFollowups, 400);
  }

  // A hidden window skips its tick: nobody is looking, and the events
  // stream and the next visible tick catch it up.
  const tick = setInterval(() => {
    if (document.hidden) return;
    void load();
    if (tab === "history") scheduleHistory(0);
  }, REFRESH_MS);
  const focusPoll = setInterval(() => tag.refresh(), FOCUS_POLL_MS);
  if (api.events && typeof api.events.subscribe === "function") {
    try {
      unsubs.push(
        api.events.subscribe("addon.todo.changed", () => {
          scheduleLoad(150);
          if (tab === "history" || history !== null) scheduleHistory(300);
        })
      );
    } catch (err) {
      api.log.error("events", err);
    }
  }

  // Out of sight = left: a pane hidden behind another window, a grid that no
  // longer shows it, the app in the background.
  let seen = null;
  if (typeof IntersectionObserver === "function") {
    seen = new IntersectionObserver((entries) => {
      if (entries.some((en) => !en.isIntersecting)) leaveList();
    });
    seen.observe(root);
  }
  const onHidden = () => {
    if (document.hidden) leaveList();
  };
  document.addEventListener("visibilitychange", onHidden);

  return {
    dispose() {
      // A bulk delete inside its undo window is the person's choice: send it.
      hideUndo();
      disposed = true;
      sel.dispose();
      if (paneHost) {
        paneHost.replaceChildren();
        if (reportedPick && typeof ctx.onPick === "function") {
          try {
            ctx.onPick(null);
          } catch (_) {
            /* the dialog is going */
          }
        }
      }
      if (fu) fu.dispose();
      if (seen) seen.disconnect();
      document.removeEventListener("visibilitychange", onHidden);
      live.delete(view);
      if (drag) endDrag(false);
      clearInterval(tick);
      clearInterval(focusPoll);
      for (const t of timers) clearTimeout(t);
      timers.clear();
      for (const u of unsubs) {
        try {
          if (typeof u === "function") u();
        } catch (_) {
          /* ignore */
        }
      }
      root.removeEventListener("keydown", onKey);
      root.removeEventListener("pointerenter", onEnter);
      list.removeEventListener("focusout", onFocusOut);
      root.classList.remove("mfx-todo-root", "is-dragging");
      root.replaceChildren();
    },
  };
}
