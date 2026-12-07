/** followup/view.js — the Follow-ups pane (surface "list").
 *
 * Built so the person sees in a minute what they are waiting to find out,
 * what came back and what needs their call — and closes the loop in a click.
 *
 *   Open     a line saying the state in words, then
 *            Needs you    cards: verdict, question, the latest check's
 *                         summary, evidence (folded), the session chip, and
 *                         the decision row It worked / Didn't work /
 *                         Check again / Drop
 *            Checking     who is checking, since when, where
 *            Watching     compact rows by next check: countdown, mode,
 *                         repeat; Check now / Reschedule / Edit / Drop
 *   Closed   newest first, outcome + note; Reopen
 *
 * A click on a card or row expands the whole record (question, what
 * "worked" means, baseline, how to check, links, and the timeline of every
 * check). Decisions on a needs-you card and every Drop are held for 6 s
 * behind an Undo strip before they reach the server — never
 * window.confirm/alert/prompt (the Electron app has none).
 *
 * Live: refetch on `addon.followup.*` and every 30 s. A redraw keeps the
 * scroll, the expanded records, the open inline panels and whatever was typed
 * in them, and waits while a text field in the list has focus. */

import {
  applyLocal,
  ago,
  absTime,
  buildSections,
  checkingInfo,
  closedList,
  focusTarget,
  headerCounts,
  headerLine,
  latestCheck,
  modeInfo,
  MODES,
  needsReason,
  nextAt,
  paneTitle,
  repeatInfo,
  timeline,
  verdictInfo,
  whenLabel,
} from "./model.js";
import { autoGrow, call, el, errText, icon, isTextEntry, outcomeBadge, verdictBadge, whenPicker } from "./ui.js";

const REFRESH_MS = 30000;
const UNDO_MS = 6000;
const ERROR_MS = 10000;
const CLOSED_LIMIT = 200;

const OUTCOME_WORDS = { worked: "Closed: it worked", didnt_work: "Closed: it didn't work", dropped: "Dropped" };

export function renderList(api, host, opts) {
  const root = host.el;
  /** Embedded in the To-do window (todo/view.js): no tabs or head of its
   * own; the needs-you cards, the checking/watching rows and the closed rows
   * go into three slots the host window places, its error and undo strips
   * into a fourth, and every draw reports the counts through onState. */
  const embed = opts && opts.embed ? opts.embed : null;
  if (!embed) root.classList.add("mfx-fu-root");
  let filterQ = "";
  let closedWanted = false;

  // --- state -----------------------------------------------------------------
  let items = [];
  let counts = null;
  let loaded = false;
  let loadFailed = "";
  let closed = null;
  let closedFailed = "";
  let tab = host.ctx && host.ctx.tab === "closed" ? "closed" : "open";
  const expanded = new Set();
  /** id → "again" | "drop" | "reschedule" | "edit" | "reopen": one inline
   * panel per record. */
  const panels = new Map();
  /** id → {commit, label}: decisions waiting out their undo window; their
   * records stay hidden meanwhile. */
  const pending = new Map();
  const goneSessions = new Set();
  let pickers = [];
  let title = "";
  let disposed = false;
  let inflight = 0;
  let mutSeq = 0;
  let pendingDraw = false;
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

  // --- chrome (built once) ---------------------------------------------------
  const tabOpen = el("button", { class: "mfx-fu-tab", type: "button", role: "tab", onClick: () => showTab("open") });
  const tabClosed = el("button", { class: "mfx-fu-tab", type: "button", role: "tab", text: "Closed", onClick: () => showTab("closed") });
  const addBtn = el("button", { class: "mfx-fu-btn is-primary mfx-fu-add-btn", type: "button", title: "Add a follow-up", onClick: () => openAdd() }, icon("plus"), el("span", { text: "Add" }));
  const head = el(
    "div",
    { class: "mfx-fu-head" },
    el("div", { class: "mfx-fu-tabs", role: "tablist", "aria-label": "Follow-ups views" }, tabOpen, tabClosed),
    el("span", { class: "mfx-fu-spacer" }),
    addBtn
  );
  const stateLine = el("div", { class: "mfx-fu-state", "aria-live": "polite" });

  const errText_ = el("span", { class: "mfx-fu-error-text" });
  let errTimer = null;
  const errLine = el(
    "div",
    { class: "mfx-fu-error", role: "alert", hidden: true },
    errText_,
    el("button", { class: "mfx-fu-icon-btn", type: "button", "aria-label": "Dismiss", onClick: () => hideError() }, icon("close"))
  );

  const list = embed ? embed.restEl : el("div", { class: "mfx-fu-list" });
  const scroll = embed ? embed.scrollEl : el("div", { class: "mfx-fu-scroll" }, list);
  const zones = embed ? [embed.needsEl, embed.restEl, embed.closedEl] : [list];
  const inZones = (n) => !!n && zones.some((z) => z.contains(n));
  const allIn = (sel) => zones.flatMap((z) => [...z.querySelectorAll(sel)]);

  const undoText = el("span", { class: "mfx-fu-undo-text" });
  const undoStrip = el(
    "div",
    { class: "mfx-fu-undo", role: "status", hidden: true },
    undoText,
    el("button", { class: "mfx-fu-undo-btn", type: "button", text: "Undo", onClick: () => runUndo() }),
    el("button", { class: "mfx-fu-icon-btn", type: "button", "aria-label": "Dismiss", onClick: () => commitUndo() }, icon("close"))
  );

  if (embed) embed.stripEl.replaceChildren(errLine, undoStrip);
  else root.replaceChildren(el("div", { class: "mfx-fu-wrap" }, head, stateLine, errLine, scroll, undoStrip));

  // --- helpers ---------------------------------------------------------------
  function openAdd() {
    try {
      api.ui.openDialog("add");
    } catch (err) {
      api.log.error("open add dialog", err);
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

  /** Hold a decision for UNDO_MS behind the strip, then send it. A second
   * decision sends the first one at once (only one strip at a time). */
  function holdDecision(id, label, commit) {
    commitUndo();
    pending.set(id, { commit });
    panels.delete(id);
    undoText.textContent = label;
    undoStrip.hidden = false;
    undo = { id, timer: later(commitUndo, UNDO_MS) };
    draw(true);
  }
  function runUndo() {
    const u = undo;
    hideUndo();
    if (!u) return;
    pending.delete(u.id);
    draw(true);
  }
  function commitUndo() {
    const u = undo;
    hideUndo();
    if (!u) return;
    const p = pending.get(u.id);
    if (p) void p.commit();
  }
  function hideUndo() {
    if (undo) cancel(undo.timer);
    undo = null;
    undoStrip.hidden = true;
  }

  function setTitle() {
    const c = headerCounts(items, counts);
    const next = paneTitle(c.needs_you);
    if (next !== title && !embed) {
      title = next;
      try {
        host.setTitle(next);
      } catch (_) {
        /* host gone */
      }
    }
    const open = c.needs_you + c.checking + c.watching;
    tabOpen.replaceChildren(
      ...["Open", open ? el("span", { class: "mfx-fu-count" + (c.needs_you ? " is-needs" : ""), text: String(c.needs_you || open) }) : null].filter(Boolean)
    );
    tabOpen.title = c.needs_you ? c.needs_you + " need you" : "";
  }

  /** Send a change; a failure shows the error line, every settle refetches.
   * `local` (optional) applies the change to the list at once. */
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
      if (!disposed) showError("Could not " + what + ": " + errText(err));
      return undefined;
    } finally {
      inflight--;
      if (inflight === 0 && !disposed) scheduleLoad(250);
    }
  }

  const post = (path, json) => call(api, path, { json: json || {} });
  const enc = encodeURIComponent;

  function closeIt(f, outcome, note) {
    holdDecision(f.id, OUTCOME_WORDS[outcome] + " · " + f.title, () =>
      mutate("close " + f.title, () => {
        pending.delete(f.id);
        items = applyLocal(items, f.id, { close: outcome, note, at: Date.now() / 1000 });
      }, () => post("/api/followups/" + enc(f.id) + "/close", { outcome, note: note || "" }))
    );
  }

  function checkAgain(f, when) {
    holdDecision(f.id, "Checking again " + when + " · " + f.title, () =>
      mutate("schedule another check", () => {
        pending.delete(f.id);
        items = applyLocal(items, f.id, { snooze: true, next_at: null });
      }, () => post("/api/followups/" + enc(f.id) + "/snooze", { when }))
    );
  }

  function reschedule(f, when) {
    panels.delete(f.id);
    void mutate("reschedule", null, () => post("/api/followups/" + enc(f.id) + "/snooze", { when }));
    draw(true);
  }

  function checkNow(f) {
    void mutate("start a check", () => {
      items = applyLocal(items, f.id, { checkNow: true, at: Date.now() / 1000 });
    }, () => post("/api/followups/" + enc(f.id) + "/check-now"));
  }

  function reopen(f, when) {
    panels.delete(f.id);
    void mutate("reopen", () => {
      if (closed) closed = closed.filter((c) => c.id !== f.id);
    }, () => post("/api/followups/" + enc(f.id) + "/reopen", when ? { when } : {})).then(() => {
      if (!disposed && closed !== null) void loadClosed();
    });
    draw(true);
  }

  function saveEdit(f, patch) {
    panels.delete(f.id);
    void mutate("save the change", () => {
      items = items.map((x) => (x.id === f.id ? Object.assign({}, x, patch) : x));
    }, () => call(api, "/api/followups/" + enc(f.id), { method: "PATCH", json: patch }));
  }

  // --- loading ---------------------------------------------------------------
  let loadTimer = null;
  function scheduleLoad(ms) {
    cancel(loadTimer);
    loadTimer = later(() => {
      loadTimer = null;
      void load();
      if (closed !== null || tab === "closed" || closedWanted) void loadClosed();
    }, ms);
  }

  async function load() {
    if (disposed) return;
    const seq = mutSeq;
    let r;
    try {
      r = await call(api, "/api/followups?closed=0");
    } catch (err) {
      if (disposed) return;
      api.log.error("load", err);
      if (!loaded) {
        loadFailed = errText(err);
        draw();
      } else showError("Could not refresh: " + errText(err));
      return;
    }
    if (disposed || inflight > 0 || seq !== mutSeq) return;
    items = Array.isArray(r && r.followups) ? r.followups.filter((f) => f && typeof f === "object" && f.id) : [];
    counts = r && r.counts && typeof r.counts === "object" ? r.counts : null;
    loaded = true;
    loadFailed = "";
    setTitle();
    draw();
  }

  let closedReq = 0;
  async function loadClosed() {
    if (disposed) return;
    const req = ++closedReq;
    let r;
    try {
      r = await call(api, "/api/followups?closed=1&limit=" + CLOSED_LIMIT);
    } catch (err) {
      if (disposed || req !== closedReq) return;
      api.log.error("closed", err);
      if (closed === null) closedFailed = errText(err);
      else showError("Could not load closed follow-ups: " + errText(err));
      if (tab === "closed" || closedWanted) draw();
      return;
    }
    if (disposed || req !== closedReq) return;
    closed = closedList(Array.isArray(r && r.followups) ? r.followups : []);
    closedFailed = "";
    if (tab === "closed" || closedWanted) draw();
  }

  function showTab(next) {
    if (next !== "open" && next !== "closed") return;
    const changed = tab !== next;
    tab = next;
    tabOpen.setAttribute("aria-selected", tab === "open" ? "true" : "false");
    tabClosed.setAttribute("aria-selected", tab === "closed" ? "true" : "false");
    tabOpen.classList.toggle("is-on", tab === "open");
    tabClosed.classList.toggle("is-on", tab === "closed");
    if (tab === "closed") void loadClosed();
    if (changed && !embed) {
      scroll.scrollTop = 0;
      draw(true);
    }
  }

  // --- drawing ---------------------------------------------------------------
  function typingInList() {
    const a = document.activeElement;
    return !!a && inZones(a) && isTextEntry(a);
  }

  /** Rebuild the body, keeping scroll, focus and anything typed in an open
   * panel (inputs carry a data-key; their values are carried over). */
  function draw(force) {
    if (disposed) return;
    if (!force && typingInList()) {
      pendingDraw = true;
      return;
    }
    pendingDraw = false;
    const y = scroll.scrollTop;
    const a = document.activeElement;
    const focusKey = a && inZones(a) ? a.getAttribute("data-key") : null;
    const typed = new Map();
    for (const n of allIn("input[data-key], textarea[data-key], select[data-key]")) {
      typed.set(n.getAttribute("data-key"), n.type === "checkbox" ? n.checked : n.value);
    }
    for (const p of pickers) p.dispose();
    pickers = [];

    const now = new Date();
    // The state in words; with nothing open the empty state says it instead.
    const c = headerCounts(visible(items), pendingCountsAdjust());
    stateLine.textContent = loaded ? headerLine(c, now) : "";
    stateLine.hidden = tab !== "open" || !loaded || !(c.needs_you + c.checking + c.watching);
    if (embed) drawEmbedded(now, c);
    else list.replaceChildren(...(tab === "open" ? drawOpen(now) : drawClosed(now)));
    scroll.scrollTop = y;

    for (const n of allIn("input[data-key], textarea[data-key], select[data-key]")) {
      const k = n.getAttribute("data-key");
      if (!typed.has(k)) continue;
      const v = typed.get(k);
      if (n.type === "checkbox") n.checked = v;
      else if (n.value !== v) {
        n.value = v;
        n.dispatchEvent(new Event(n.tagName === "SELECT" ? "change" : "input"));
      }
    }
    if (focusKey) {
      const t = allIn("[data-key]").find((n) => n.getAttribute("data-key") === focusKey);
      if (t) t.focus({ preventScroll: true });
    }
  }

  /** Records waiting out an undo are not shown, and not counted. */
  function visible(list_) {
    return list_.filter((f) => !pending.has(f.id) && matches(f, filterQ));
  }
  function pendingCountsAdjust() {
    // The server's counts include held records; recount locally while any
    // decision is pending so the header agrees with what is on screen.
    return pending.size ? null : counts;
  }

  function emptyOpen() {
    return el(
      "div",
      { class: "mfx-fu-empty" },
      el("div", { class: "mfx-fu-empty-head", text: "Nothing to follow up on" }),
      el("p", { class: "mfx-fu-empty-line", text: "Started something whose result only shows later? Say what you want to find out and when; MindFlock checks and tells you." }),
      el("button", { class: "mfx-fu-btn is-primary", type: "button", onClick: () => openAdd() }, icon("plus"), el("span", { text: "Add a follow-up" })),
      el("p", { class: "mfx-fu-example" }, el("span", { class: "mfx-fu-example-q", text: "“Did the overnight eval beat b1?”" }), el("span", { text: " — tomorrow 9am, an agent checks" }))
    );
  }

  function failed(headText, msg, retry) {
    return el(
      "div",
      { class: "mfx-fu-empty" },
      el("div", { class: "mfx-fu-empty-head", text: headText }),
      el("p", { class: "mfx-fu-empty-line", text: msg }),
      el("button", { class: "mfx-fu-btn", type: "button", text: "Try again", onClick: () => retry() })
    );
  }

  function section(cls, label, n, body) {
    return el(
      "section",
      { class: "mfx-fu-section " + cls, "aria-label": label },
      el("h3", { class: "mfx-fu-section-head" }, el("span", { text: label }), el("span", { class: "mfx-fu-count", text: String(n) })),
      body
    );
  }

  function drawOpen(now) {
    if (!loaded) return [loadFailed ? failed("Could not load follow-ups", loadFailed, load) : el("p", { class: "mfx-fu-loading", text: "Loading…" })];
    const s = buildSections(visible(items));
    if (!s.needsYou.length && !s.checking.length && !s.watching.length) return [emptyOpen()];
    const out = [];
    if (s.needsYou.length) out.push(section("is-needs", "Needs you", s.needsYou.length, el("div", { class: "mfx-fu-cards" }, s.needsYou.map((f) => needsCard(f, now)))));
    if (s.checking.length) out.push(section("is-checking", "Checking now", s.checking.length, el("div", { class: "mfx-fu-rows" }, s.checking.map((f) => checkingRow(f, now)))));
    if (s.watching.length) out.push(section("is-watching", "Watching", s.watching.length, el("div", { class: "mfx-fu-rows" }, s.watching.map((f) => watchingRow(f, now)))));
    return out;
  }

  /** The embedded layout: cards into needsEl, the other open rows into
   * restEl (their own small headings), closed rows into closedEl once the
   * host asked for them; the host draws every heading around the slots. */
  function drawEmbedded(now, c) {
    const s = loaded ? buildSections(visible(items)) : { needsYou: [], checking: [], watching: [] };
    embed.needsEl.replaceChildren(...s.needsYou.map((f) => needsCard(f, now)));
    const rest = [];
    if (!loaded) {
      rest.push(loadFailed ? failed("Could not load follow-ups", loadFailed, load) : el("p", { class: "mfx-fu-loading", text: "Loading…" }));
    } else {
      if (s.checking.length) rest.push(section("is-checking", "Checking now", s.checking.length, el("div", { class: "mfx-fu-rows" }, s.checking.map((f) => checkingRow(f, now)))));
      if (s.watching.length) rest.push(section("is-watching", "Watching", s.watching.length, el("div", { class: "mfx-fu-rows" }, s.watching.map((f) => watchingRow(f, now)))));
    }
    embed.restEl.replaceChildren(...rest);
    const closedRows = closed === null ? null : closed.filter((f) => !pending.has(f.id) && matches(f, filterQ));
    if (closedWanted) {
      if (closedRows === null) {
        embed.closedEl.replaceChildren(closedFailed ? failed("Could not load closed follow-ups", closedFailed, loadClosed) : el("p", { class: "mfx-fu-loading", text: "Loading…" }));
      } else embed.closedEl.replaceChildren(el("div", { class: "mfx-fu-rows" }, closedRows.map((f) => closedRow(f, now))));
    } else embed.closedEl.replaceChildren();
    try {
      embed.onState({
        loaded,
        failed: !loaded && !!loadFailed,
        needs: s.needsYou.length,
        checking: s.checking.length,
        watching: s.watching.length,
        line: loaded ? headerLine(c, now) : "",
        closed: closedRows === null ? null : closedRows.length,
      });
    } catch (err) {
      api.log.error("onState", err);
    }
  }

  function drawClosed(now) {
    if (closed === null) return [closedFailed ? failed("Could not load closed follow-ups", closedFailed, loadClosed) : el("p", { class: "mfx-fu-loading", text: "Loading…" })];
    const rows = closed.filter((f) => !pending.has(f.id));
    if (!rows.length) return [el("div", { class: "mfx-fu-empty" }, el("div", { class: "mfx-fu-empty-head", text: "Nothing closed yet" }), el("p", { class: "mfx-fu-empty-line", text: "Follow-ups you mark worked, didn't work or drop land here, with their whole check history." }))];
    return [el("div", { class: "mfx-fu-rows" }, rows.map((f) => closedRow(f, now)))];
  }

  // --- pieces ------------------------------------------------------------------

  /** Click anywhere on a card/row (but a control) toggles the full record. */
  function expandable(node, f) {
    node.addEventListener("click", (e) => {
      if (e.target.closest("button, a, input, textarea, select, label, details, pre, .mfx-fu-panel")) return;
      toggle(f.id);
    });
    return node;
  }
  function toggle(id) {
    if (expanded.has(id)) expanded.delete(id);
    else expanded.add(id);
    draw(true);
  }
  function togglePanel(id, kind) {
    if (panels.get(id) === kind) panels.delete(id);
    else panels.set(id, kind);
    draw(true);
    later(() => {
      const box = allIn('[data-panel="' + CSS.escape(id) + '"] input, [data-panel="' + CSS.escape(id) + '"] textarea')[0];
      if (box) box.focus();
    }, 0);
  }

  function titleBtn(f) {
    return el(
      "button",
      { class: "mfx-fu-title", type: "button", "aria-expanded": expanded.has(f.id) ? "true" : "false", "data-key": "title:" + f.id, onClick: () => toggle(f.id) },
      icon("chevron", "mfx-fu-caret"),
      el("span", { class: "mfx-fu-title-text", text: f.title || "(untitled)" })
    );
  }

  /** The session chip: focuses that session (host level 2); muted when the
   * host cannot, or the session is gone. */
  function sessionChip(session, label) {
    if (!session) return null;
    const can = typeof (api.ui && api.ui.focusSession) === "function";
    const text = label ? label + " " + session : session;
    if (!can || goneSessions.has(session)) {
      return el("span", { class: "mfx-fu-chip is-session is-muted", title: goneSessions.has(session) ? session + " (no longer open)" : session }, icon("session"), el("span", { class: "mfx-fu-chip-text", text }));
    }
    return el(
      "button",
      {
        class: "mfx-fu-chip is-session",
        type: "button",
        title: "Go to " + session,
        "aria-label": "Go to session " + session,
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
            draw(true);
          }
        },
      },
      icon("session"),
      el("span", { class: "mfx-fu-chip-text", text })
    );
  }

  /** The check session (if any) and the origin, each once. */
  function sessionChips(f) {
    const target = focusTarget(f);
    const out = [];
    if (target && target !== f.session) out.push(sessionChip(target, "checked in"));
    if (f.session) out.push(sessionChip(f.session, target && target !== f.session ? "made in" : ""));
    return out;
  }

  function modeChip(f) {
    const m = modeInfo(f.mode);
    return el("span", { class: "mfx-fu-chip is-mode", title: m.label }, icon(m.icon), el("span", { class: "mfx-fu-chip-text", text: m.short }));
  }

  function evidenceBlock(text, open) {
    if (!text) return null;
    return el("details", { class: "mfx-fu-evidence", open: !!open }, el("summary", { class: "mfx-fu-evidence-head", text: "Evidence" }), el("pre", { class: "mfx-fu-pre", text }));
  }

  function btn(cls, iconName, label, onClick, extra) {
    return el("button", Object.assign({ class: "mfx-fu-btn " + cls, type: "button", onClick: (e) => (e.stopPropagation(), onClick(e)) }, extra || {}), iconName ? icon(iconName) : null, el("span", { text: label }));
  }

  function needsCard(f, now) {
    const last = latestCheck(f);
    const v = verdictInfo(last ? last.verdict : "due");
    const at = last && last.at ? last.at : f.updated_at;
    const panel = panels.get(f.id);
    const noRun = !!(last && last.verdict === "stalled");
    const card = el(
      "article",
      { class: "mfx-fu-card is-" + v.tone + (expanded.has(f.id) ? " is-open" : ""), "data-key": "card:" + f.id, "data-sel": "fu:" + f.id },
      el("div", { class: "mfx-fu-card-top" }, verdictBadge(last ? last.verdict : "due"), titleBtn(f), el("span", { class: "mfx-fu-time", title: absTime(at, now), text: ago(at, now) })),
      el("p", { class: "mfx-fu-question" }, el("span", { class: "mfx-fu-q-mark", text: "Q" }), el("span", { text: f.question || "" })),
      last && last.summary ? el("p", { class: "mfx-fu-summary", text: last.summary }) : el("p", { class: "mfx-fu-summary is-muted", text: capital(needsReason(f)) }),
      // The badge already says the verdict; a reason line earns its place only
      // when it adds something ("out of checks", "no later check scheduled").
      extraReason(f, last) ? el("p", { class: "mfx-fu-reason", text: capital(extraReason(f, last)) }) : null,
      evidenceBlock(last && last.evidence),
      el("div", { class: "mfx-fu-chips-row" }, sessionChips(f), modeChip(f)),
      el(
        "div",
        { class: "mfx-fu-decide", role: "group", "aria-label": "Decide" },
        // A check that never ran (stalled) has nothing to judge: lead with
        // trying again, and keep the verdict buttons for when you know.
        noRun ? null : btn("is-good", "check", "It worked", () => closeIt(f, "worked", "")),
        noRun ? null : btn("is-bad", "cross", "Didn't work", () => closeIt(f, "didnt_work", "")),
        btn("is-again" + (noRun ? " is-lead" : "") + (panel === "again" ? " is-on" : ""), "repeat", "Check again", () => togglePanel(f.id, "again"), { "aria-expanded": panel === "again" ? "true" : "false" }),
        btn("is-quiet" + (panel === "drop" ? " is-on" : ""), null, "Drop", () => togglePanel(f.id, "drop"), { "aria-expanded": panel === "drop" ? "true" : "false" })
      ),
      panel === "again" ? whenPanel(f, "again", "Check then", (w) => checkAgain(f, w)) : null,
      panel === "drop" ? dropPanel(f) : null,
      expanded.has(f.id) ? record(f, now) : null
    );
    return expandable(card, f);
  }

  function checkingRow(f, now) {
    const c = checkingInfo(f, now);
    const row = el(
      "div",
      { class: "mfx-fu-row is-checking" + (expanded.has(f.id) ? " is-open" : ""), role: "listitem", "data-key": "row:" + f.id, "data-sel": "fu:" + f.id },
      el(
        "div",
        { class: "mfx-fu-line" },
        el("span", { class: "mfx-fu-pulse", "aria-hidden": "true" }),
        titleBtn(f),
        el("span", { class: "mfx-fu-time", title: absTime(f.checking && f.checking.since, now), text: c.since ? "for " + c.since : "" })
      ),
      el("div", { class: "mfx-fu-sub" }, icon(modeInfo(f.mode).icon), el("span", { class: "mfx-fu-who", text: c.who }), c.session ? sessionChip(c.session) : null),
      expanded.has(f.id) ? record(f, now) : null
    );
    return expandable(row, f);
  }

  function watchingRow(f, now) {
    const w = whenLabel(nextAt(f), now);
    const rep = repeatInfo(f);
    const m = modeInfo(f.mode);
    const panel = panels.get(f.id);
    const row = el(
      "div",
      { class: "mfx-fu-row is-watching" + (expanded.has(f.id) ? " is-open" : ""), role: "listitem", "data-key": "row:" + f.id, "data-sel": "fu:" + f.id },
      el(
        "div",
        { class: "mfx-fu-line" },
        el("span", { class: "mfx-fu-mode-dot", title: m.label }, icon(m.icon)),
        titleBtn(f),
        el("span", { class: "mfx-fu-countdown" + (w.overdue ? " is-overdue" : ""), title: w.abs }, w.rel || "not scheduled")
      ),
      el(
        "div",
        { class: "mfx-fu-sub" },
        el("span", { class: "mfx-fu-abs", text: w.abs }),
        rep ? el("span", { class: "mfx-fu-repeat-info" }, icon("repeat"), el("span", { text: rep })) : null,
        f.priority === "high" ? el("span", { class: "mfx-fu-chip is-high", text: "High" }) : null,
        el("span", { class: "mfx-fu-spacer" }),
        el(
          "span",
          { class: "mfx-fu-actions" },
          iconBtn("play", "Check now", () => checkNow(f)),
          iconBtn("clock", "Reschedule", () => togglePanel(f.id, "reschedule"), panel === "reschedule"),
          iconBtn("edit", "Edit", () => togglePanel(f.id, "edit"), panel === "edit"),
          iconBtn("close", "Drop", () => togglePanel(f.id, "drop"), panel === "drop")
        )
      ),
      panel === "reschedule" ? whenPanel(f, "reschedule", "Reschedule", (when) => reschedule(f, when)) : null,
      panel === "edit" ? editPanel(f) : null,
      panel === "drop" ? dropPanel(f) : null,
      expanded.has(f.id) ? record(f, now) : null
    );
    return expandable(row, f);
  }

  function closedRow(f, now) {
    const panel = panels.get(f.id);
    const row = el(
      "div",
      { class: "mfx-fu-row is-closed" + (expanded.has(f.id) ? " is-open" : ""), role: "listitem", "data-key": "row:" + f.id, "data-sel": "fu:" + f.id },
      el("div", { class: "mfx-fu-line" }, outcomeBadge(f.outcome), titleBtn(f), el("span", { class: "mfx-fu-time", title: absTime(f.closed_at, now), text: ago(f.closed_at || f.updated_at, now) })),
      f.outcome_note ? el("p", { class: "mfx-fu-note", text: f.outcome_note }) : null,
      el("div", { class: "mfx-fu-sub" }, el("span", { class: "mfx-fu-muted", text: checkCount(f) }), el("span", { class: "mfx-fu-spacer" }), btn("is-quiet" + (panel === "reopen" ? " is-on" : ""), "reopen", "Reopen", () => togglePanel(f.id, "reopen"))),
      panel === "reopen" ? whenPanel(f, "reopen", "Reopen", (when) => reopen(f, when)) : null,
      expanded.has(f.id) ? record(f, now) : null
    );
    return expandable(row, f);
  }

  function checkCount(f) {
    const n = Array.isArray(f.checks) ? f.checks.length : 0;
    return n ? n + (n === 1 ? " check" : " checks") : "no checks";
  }

  function iconBtn(name, label, onClick, on) {
    return el(
      "button",
      { class: "mfx-fu-icon-btn" + (on ? " is-on" : ""), type: "button", title: label, "aria-label": label, "aria-pressed": on ? "true" : null, onClick: (e) => (e.stopPropagation(), onClick()) },
      icon(name)
    );
  }

  // --- inline panels -------------------------------------------------------------

  function whenPanel(f, kind, verb, go) {
    const key = kind + ":" + f.id;
    const submit = () => {
      const when = picker.value();
      if (!when) {
        picker.input.focus();
        return;
      }
      go(when);
    };
    const picker = whenPicker(api, { keyPrefix: key, onEnter: submit, placeholder: kind === "reopen" ? "tomorrow (default), in 3d, monday" : "e.g. in 6h, tomorrow 9am, friday" });
    pickers.push(picker);
    const send = btn("is-primary", null, verb, () => (kind === "reopen" && !picker.value() ? go("") : submit()));
    return el(
      "div",
      { class: "mfx-fu-panel", "data-panel": f.id, onKeydown: (e) => panelKeys(e, f.id) },
      picker.node,
      el("div", { class: "mfx-fu-panel-actions" }, btn("is-quiet", null, "Cancel", () => togglePanel(f.id, kind)), send)
    );
  }

  function dropPanel(f) {
    const note = el("textarea", { class: "mfx-fu-textarea", rows: 2, maxLength: 2000, placeholder: "Why drop it? (optional)", "aria-label": "Note", "data-key": "drop:" + f.id });
    autoGrow(note);
    note.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        closeIt(f, "dropped", note.value.trim());
      }
    });
    return el(
      "div",
      { class: "mfx-fu-panel", "data-panel": f.id, onKeydown: (e) => panelKeys(e, f.id) },
      note,
      el("div", { class: "mfx-fu-panel-actions" }, btn("is-quiet", null, "Cancel", () => togglePanel(f.id, "drop")), btn("is-danger", "close", "Drop it", () => closeIt(f, "dropped", note.value.trim())))
    );
  }

  function editPanel(f) {
    const k = (name) => "edit:" + f.id + ":" + name;
    const area = (name, label, max, ph) => {
      const t = el("textarea", { class: "mfx-fu-textarea", rows: 2, maxLength: max, value: f[name] || "", placeholder: ph || "", "aria-label": label, "data-key": k(name) });
      autoGrow(t);
      return el("label", { class: "mfx-fu-field" }, el("span", { class: "mfx-fu-label", text: label }), t);
    };
    const q = area("question", "What do you want to find out?", 2000);
    const s = area("success", "What does “worked” look like?", 2000);
    const b = area("baseline", "What does it look like now?", 4000);
    const h = area("how", "Where to look / how to measure", 8000);
    const modeSel = el("select", { class: "mfx-fu-input", "aria-label": "How to check", "data-key": k("mode") }, MODES.map((m) => el("option", { value: m.id, text: m.label, selected: (f.mode || "agent") === m.id })));
    const cmd = el("textarea", { class: "mfx-fu-textarea mfx-fu-mono", rows: 2, maxLength: 8000, value: f.command || "", placeholder: "Command (sh -c)", "aria-label": "Command", "data-key": k("command") });
    const cmdWrap = el("label", { class: "mfx-fu-field" }, el("span", { class: "mfx-fu-label", text: "Command" }), cmd);
    const syncMode = () => (cmdWrap.hidden = modeSel.value !== "command");
    modeSel.addEventListener("change", syncMode);
    syncMode();
    const save = () => {
      const val = (node) => node.querySelector("textarea").value.trim();
      const patch = { question: val(q), success: val(s), baseline: val(b), how: val(h), mode: modeSel.value };
      if (!patch.question) {
        showError("The question can't be empty.");
        return;
      }
      if (patch.mode === "command") {
        patch.command = cmd.value.trim();
        if (!patch.command) {
          showError("Type the command to run.");
          return;
        }
      }
      saveEdit(f, patch);
    };
    return el(
      "div",
      {
        class: "mfx-fu-panel is-edit",
        "data-panel": f.id,
        onKeydown: (e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            save();
          } else panelKeys(e, f.id);
        },
      },
      q,
      s,
      b,
      h,
      el("label", { class: "mfx-fu-field" }, el("span", { class: "mfx-fu-label", text: "How should we check?" }), modeSel),
      cmdWrap,
      el("div", { class: "mfx-fu-panel-actions" }, btn("is-quiet", null, "Cancel", () => togglePanel(f.id, "edit")), btn("is-primary", null, "Save", save))
    );
  }

  function panelKeys(e, id) {
    if (e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    panels.delete(id);
    draw(true);
  }

  // --- the full record -------------------------------------------------------------

  function record(f, now) {
    const rows = [
      ["Question", f.question],
      ["Worked means", f.success],
      ["Baseline", f.baseline],
      ["How to check", f.how],
      f.mode === "command" ? ["Command", f.command, true] : null,
      f.mode === "command" && f.cwd ? ["Runs in", f.cwd, true] : null,
      f.branch ? ["Branch", f.branch, true] : null,
      f.repo_path ? ["Repo", f.repo_path, true] : null,
    ].filter((r) => r && r[1]);
    const links = [f.pr_url, ...(Array.isArray(f.links) ? f.links : [])].filter((x) => typeof x === "string" && x);
    const rep = repeatInfo(f, now);
    return el(
      "div",
      { class: "mfx-fu-record" },
      el(
        "dl",
        { class: "mfx-fu-dl" },
        rows.map(([k, v, mono]) => [el("dt", { text: k }), el("dd", { class: mono ? "mfx-fu-mono" : "", text: v })]),
        links.length ? [el("dt", { text: f.pr_url ? "PR / links" : "Links" }), el("dd", { class: "mfx-fu-links" }, links.map(linkNode))] : null,
        rep ? [el("dt", { text: "Repeats" }), el("dd", { text: rep })] : null
      ),
      el("div", { class: "mfx-fu-timeline-head", text: "Timeline" }),
      timelineNode(f, now)
    );
  }

  function linkNode(href) {
    if (/^https?:\/\//i.test(href)) {
      return el("a", { class: "mfx-fu-link", href, target: "_blank", rel: "noopener noreferrer", onClick: (e) => e.stopPropagation() }, icon("link"), el("span", { text: href }));
    }
    return el("span", { class: "mfx-fu-link is-text" }, icon("link"), el("span", { text: href }));
  }

  function timelineNode(f, now) {
    const rows = timeline(f);
    if (!rows.length) return el("p", { class: "mfx-fu-muted", text: "No checks yet." });
    return el(
      "ol",
      { class: "mfx-fu-timeline" },
      rows.map((r) => {
        if (r.kind === "check") {
          return el(
            "li",
            { class: "mfx-fu-tl is-" + r.tone },
            el(
              "div",
              { class: "mfx-fu-tl-head" },
              el("span", { class: "mfx-fu-tl-n", text: "#" + r.n }),
              verdictBadge(r.verdict),
              el("span", { class: "mfx-fu-tl-when", title: absTime(r.at, now), text: r.at ? absTime(r.at, now) : "" }),
              el("span", { class: "mfx-fu-tl-by", text: "by " + r.by })
            ),
            r.summary ? el("p", { class: "mfx-fu-tl-summary", text: r.summary }) : null,
            evidenceBlock(r.evidence),
            r.next_at ? el("p", { class: "mfx-fu-tl-next", text: "Asked to look again " + absTime(r.next_at, now) }) : null
          );
        }
        const tone = r.kind === "closed" ? r.tone : r.kind === "checking" ? "checking" : "neutral";
        const label = r.kind === "created" ? r.text : r.kind === "checking" ? r.text + " (now)" : r.label + (r.text ? ": " + r.text : "");
        return el(
          "li",
          { class: "mfx-fu-tl is-" + tone + " is-" + r.kind },
          el("div", { class: "mfx-fu-tl-head" }, el("span", { class: "mfx-fu-tl-label", text: label }), el("span", { class: "mfx-fu-tl-when", text: r.at ? absTime(r.at, now) : "" }))
        );
      })
    );
  }

  function capital(s) {
    const t = String(s || "");
    return t.charAt(0).toUpperCase() + t.slice(1);
  }

  // --- wiring ----------------------------------------------------------------------
  function onFocusOut() {
    if (!pendingDraw) return;
    later(() => {
      if (pendingDraw && !typingInList()) draw();
    }, 0);
  }
  for (const z of zones) z.addEventListener("focusout", onFocusOut);

  showTab(tab);
  setTitle();
  draw(true);
  void load();

  // A hidden window skips its tick; the events and the next tick catch up.
  const tick = setInterval(() => {
    if (document.hidden) return;
    void load();
    if (tab === "closed" || closedWanted) void loadClosed();
  }, REFRESH_MS);
  if (api.events && typeof api.events.subscribe === "function") {
    for (const name of ["addon.followup.changed", "addon.followup.checking", "addon.followup.needs_you"]) {
      try {
        unsubs.push(api.events.subscribe(name, () => scheduleLoad(150)));
      } catch (err) {
        api.log.error("events", err);
      }
    }
  }

  return {
    /** Embedded: the host window's filter text. */
    setFilter(q) {
      const next = String(q || "");
      if (next === filterQ) return;
      filterQ = next;
      draw();
    },
    /** Embedded: the host shows (or hides) the closed rows. */
    showClosed(on) {
      closedWanted = !!on;
      if (closedWanted) void loadClosed();
      draw(true);
    },
    /** Refetch now (after a change made outside this view). */
    reload() {
      scheduleLoad(0);
    },
    dispose() {
      disposed = true;
      // A decision still inside its undo window is the person's choice: send it.
      if (undo) {
        const p = pending.get(undo.id);
        hideUndo();
        if (p) void p.commit();
      }
      clearInterval(tick);
      for (const p of pickers) p.dispose();
      for (const t of timers) clearTimeout(t);
      timers.clear();
      for (const u of unsubs) {
        try {
          if (typeof u === "function") u();
        } catch (_) {
          /* ignore */
        }
      }
      for (const z of zones) z.removeEventListener("focusout", onFocusOut);
      if (embed) {
        for (const z of zones) z.replaceChildren();
        embed.stripEl.replaceChildren();
        return;
      }
      root.classList.remove("mfx-fu-root");
      root.replaceChildren();
    },
  };
}


/** The filter: every word of `q` appears in the title, question, session,
 * branch or the latest check's summary (case-insensitive). */
export function matches(f, q) {
  const words = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const last = Array.isArray(f.checks) && f.checks.length ? f.checks[f.checks.length - 1] : null;
  const hay = [f.title, f.question, f.session, f.branch, last && last.summary].filter(Boolean).join(" ").toLowerCase();
  return words.every((w) => hay.includes(w));
}

/** The needs-you reason when it says more than the verdict badge does. */
const PLAIN_VERDICT_WORDS = ["it worked", "it didn't work", "couldn't tell", "too early to tell", "the check never reported", "time to check"];
function extraReason(f, last) {
  const why = String((f && f.needs_you_reason) || "").trim();
  if (!why || !last || !last.summary) return "";
  return PLAIN_VERDICT_WORDS.includes(why.toLowerCase()) ? "" : why;
}
