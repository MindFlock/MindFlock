/** todo/model.js — the To-do window's pure logic: no DOM, no fetch, no clock
 * of its own (every time-dependent function takes `now`), so vitest can pin it
 * (frontend/src/__tests__/todoExtension.test.ts).
 *
 * The item shape is the shared contract's (GET /api/todo): one array, open
 * and done mixed, in display order, open items stably sorted by tier
 * (high → normal → low). Priority lives in `priority` ("high" | "low"; absent
 * = normal), the person-facing kind in `kind` ("manual_test" | "needs_you";
 * absent = a plain task). Due times are LOCAL "YYYY-MM-DDTHH:MM" strings, the
 * same format an <input type="datetime-local"> speaks. */

export const TIERS = ["high", "normal", "low"];

export const TIER_LABELS = { high: "High", normal: "Normal", low: "Low" };

export const KIND_LABELS = { manual_test: "Manual test", needs_you: "Needs you" };

/** Where an item came from, when it was not the person. */
export const SOURCE_LABELS = {
  agent: "from agent",
  assistant: "from Assistant",
  verify: "from verify",
  flight: "from route",
  run: "from team run",
};

/** An item's tier: "high" | "normal" | "low" (anything else reads as normal,
 * so a hand-edited file never hides a row). */
export function tierOf(item) {
  const p = item && item.priority;
  return p === "high" || p === "low" ? p : "normal";
}

function tierRank(item) {
  return TIERS.indexOf(tierOf(item));
}

/** True for the items an agent or a route is waiting on the person for. */
export function isNeedsYou(item) {
  return !!item && (item.kind === "manual_test" || item.kind === "needs_you");
}

/** Open items, in list order. */
export function openItems(todos) {
  return (todos || []).filter((t) => t && !t.done);
}

/** A copy sorted by tier, keeping the incoming order inside a tier (stable,
 * whatever the engine's sort). */
export function sortByTier(items) {
  return (items || [])
    .map((item, i) => ({ item, i }))
    .sort((a, b) => tierRank(a.item) - tierRank(b.item) || a.i - b.i)
    .map((x) => x.item);
}

/** Lower-cased search terms of a filter string (whitespace separated). */
function terms(q) {
  return String(q || "")
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
}

/** Does the item match the filter? Every term must appear somewhere in the
 * text, the details or the session (case-insensitive). An empty filter
 * matches everything. */
export function matchesFilter(item, q) {
  const want = terms(q);
  if (!want.length) return true;
  const hay = [item && item.text, item && item.details, item && item.session]
    .filter(Boolean)
    .join("\n")
    .toLowerCase();
  return want.every((w) => hay.includes(w));
}

/** Group needs-you items by session, groups in order of first appearance;
 * the items without a session form the last group (session ""). */
export function groupBySession(items) {
  const groups = new Map();
  for (const item of items || []) {
    const s = (item && item.session) || "";
    if (!groups.has(s)) groups.set(s, []);
    groups.get(s).push(item);
  }
  const out = [...groups.entries()].map(([session, rows]) => ({ session, items: rows }));
  out.sort((a, b) => (a.session === "") - (b.session === ""));
  return out;
}

/** What the To do tab shows, from the whole list and the filter:
 *   needsYou   [{session, items}]  open manual_test / needs_you items
 *   rest       [{tier, items}]     the other open items, one entry per tier
 *                                  in use (high → low)
 *   showTiers  true when more than one tier is in use among `rest`
 *   open       open count (ignoring the filter)
 *   needs      needs-you count (ignoring the filter)
 *   shown      how many rows the filter let through
 * `keep` (a Set of ids) names the done items still listed, in place and
 * crossed out: the ones the person just checked off in this view. They are
 * rows, never counted as open. */
export function buildSections(todos, q, keep) {
  const open = sortByTier(openItems(todos));
  const needsAll = open.filter(isNeedsYou);
  const listed =
    keep && keep.size ? sortByTier((todos || []).filter((t) => t && (!t.done || keep.has(t.id)))) : open;
  const visible = listed.filter((t) => matchesFilter(t, q));
  const needsYou = groupBySession(visible.filter(isNeedsYou));
  const others = visible.filter((t) => !isNeedsYou(t));
  const rest = TIERS.map((tier) => ({ tier, items: others.filter((t) => tierOf(t) === tier) })).filter(
    (g) => g.items.length
  );
  return {
    needsYou,
    rest,
    showTiers: rest.length > 1,
    open: open.length,
    needs: needsAll.length,
    shown: visible.length,
  };
}

/** The pane title: "To-do", plus how many items need the person. */
export function paneTitle(needs) {
  if (!needs) return "To-do";
  return "To-do · " + needs + (needs === 1 ? " needs you" : " need you");
}

/** The ids of the open items in the order a drop leaves them, and the tier
 * the dragged item ends in.
 *
 *   order      the open items in their current list order (tier-sorted)
 *   dragId     the item being moved
 *   anchorId   the row it was dropped on
 *   place      "before" | "after" the anchor
 *
 * The dragged item takes the anchor's tier (a drop inside another tier's run
 * re-prioritizes it: the caller PATCHes `priority` first, then POSTs the
 * order). Returns {ids, priority, changed}: `priority` is the new tier when it
 * changed, else null; `changed` is false for a drop that moves nothing. */
export function orderAfterDrop(order, dragId, anchorId, place) {
  const list = (order || []).slice();
  const ids = list.map((t) => t.id);
  const from = ids.indexOf(dragId);
  if (from < 0 || dragId === anchorId || ids.indexOf(anchorId) < 0) {
    return { ids, priority: null, changed: false };
  }
  const [dragged] = list.splice(from, 1);
  const anchorAt = list.findIndex((t) => t.id === anchorId);
  const anchor = list[anchorAt];
  const at = place === "after" ? anchorAt + 1 : anchorAt;
  const oldTier = tierOf(dragged);
  const newTier = tierOf(anchor);
  list.splice(at, 0, newTier === oldTier ? dragged : Object.assign({}, dragged, { priority: newTier }));
  const next = sortByTier(list).map((t) => t.id);
  const priority = newTier === oldTier ? null : newTier;
  const changed = priority !== null || next.some((id, i) => id !== ids[i]);
  return { ids: next, priority, changed };
}

/** Keyboard move (Alt+Up / Alt+Down) inside the rows the person sees:
 * `visible` is that run of rows (one section) in screen order. Returns the
 * orderAfterDrop result, or null when the row is already at that edge. */
export function orderAfterStep(order, visible, id, dir) {
  const at = (visible || []).findIndex((t) => t.id === id);
  if (at < 0) return null;
  const to = at + (dir < 0 ? -1 : 1);
  if (to < 0 || to >= visible.length) return null;
  return orderAfterDrop(order, id, visible[to].id, dir < 0 ? "before" : "after");
}

/** Local mirror of the server's POST /api/todo/order: the named open ids
 * first in that order, the open items not named after them (relative order
 * kept), tiers still win; done items keep trailing. Unknown ids are ignored. */
export function applyOrder(todos, ids) {
  const all = todos || [];
  const byId = new Map(all.map((t) => [t.id, t]));
  const seen = new Set();
  const named = [];
  for (const id of ids || []) {
    const t = byId.get(id);
    if (t && !t.done && !seen.has(id)) {
      named.push(t);
      seen.add(id);
    }
  }
  const restOpen = all.filter((t) => !t.done && !seen.has(t.id));
  const done = all.filter((t) => t.done);
  return sortByTier(named.concat(restOpen)).concat(done);
}

/** Local mirror of a priority PATCH: the item takes `tier` and moves to the
 * END of that tier's open run. */
export function applyTier(todos, id, tier) {
  const all = (todos || []).slice();
  const at = all.findIndex((t) => t.id === id);
  if (at < 0) return all;
  const item = Object.assign({}, all[at]);
  if (tier === "high" || tier === "low") item.priority = tier;
  else delete item.priority;
  all.splice(at, 1);
  const open = all.filter((t) => !t.done);
  const done = all.filter((t) => t.done);
  if (item.done) return sortByTier(open).concat(done.concat([item]));
  return sortByTier(open.concat([item])).concat(done);
}

// --- details → blocks -------------------------------------------------------

const URL_RE = /\bhttps?:\/\/[^\s<>"'`]+/g;

/** Split one run of text into [{type:"text", text} | {type:"link", href,
 * text}], trimming sentence punctuation (and an unbalanced closing bracket)
 * off the end of a URL. */
export function linkify(text) {
  const out = [];
  const s = String(text || "");
  let last = 0;
  URL_RE.lastIndex = 0;
  let m;
  while ((m = URL_RE.exec(s))) {
    let url = m[0];
    for (;;) {
      const tail = url.slice(-1);
      if (/[.,;:!?]/.test(tail)) url = url.slice(0, -1);
      else if (tail === ")" && (url.match(/\(/g) || []).length < (url.match(/\)/g) || []).length) url = url.slice(0, -1);
      else if (tail === "]" && (url.match(/\[/g) || []).length < (url.match(/\]/g) || []).length) url = url.slice(0, -1);
      else break;
    }
    if (m.index > last) out.push({ type: "text", text: s.slice(last, m.index) });
    out.push({ type: "link", href: url, text: url });
    last = m.index + url.length;
    URL_RE.lastIndex = last;
  }
  if (last < s.length) out.push({ type: "text", text: s.slice(last) });
  return out;
}

/** Details text → read-friendly blocks:
 *   {type: "text", parts: linkify(…)}             prose between fences
 *   {type: "code", lang, code, open?: true}       a ``` fenced block
 * A fence line is ``` (optionally indented, optionally followed by a
 * language word). An unterminated fence runs to the end of the text and is
 * marked `open: true` — still shown as code, so a half-pasted command stays
 * copyable. Blank-only prose between blocks is dropped. */
export function parseDetails(details) {
  return splitFences(details).map((b) => (b.type === "code" ? b : { type: "text", parts: linkify(b.text) }));
}

/** parseDetails' split: {type:"prose", text} between fences, code blocks. */
function splitFences(details) {
  const lines = String(details || "")
    .replace(/\r\n?/g, "\n")
    .split("\n");
  const blocks = [];
  let prose = [];
  let code = null;
  const flushProse = () => {
    const text = prose.join("\n").replace(/^\n+|\n+$/g, "");
    if (text.trim()) blocks.push({ type: "prose", text });
    prose = [];
  };
  for (const line of lines) {
    const fence = /^\s*```\s*([\w+#.-]*)\s*$/.exec(line);
    if (code) {
      if (/^\s*```\s*$/.test(line)) {
        blocks.push({ type: "code", lang: code.lang, code: code.lines.join("\n") });
        code = null;
      } else code.lines.push(line);
    } else if (fence) {
      flushProse();
      code = { lang: fence[1] || "", lines: [] };
    } else prose.push(line);
  }
  if (code) blocks.push({ type: "code", lang: code.lang, code: code.lines.join("\n"), open: true });
  else flushProse();
  return blocks;
}

// --- markdown (details, the agent's answers) ---------------------------------

// `code` · [text](url) · **bold** / __bold__ · *em* / _em_. Underscores
// count only at word edges, so snake_case_names stay as they are.
const INLINE_RE =
  /`([^`\n]+)`|\[([^\]\n]+)\]\(((?:https?:\/\/|mailto:)[^\s)]+)\)|\*\*(?=\S)([^*\n]+?)\*\*|(?<![\w_])__(?=\S)([^_\n]+?)__(?![\w_])|(?<![\w*])\*([^\s*](?:[^*\n]*?[^\s*])?)\*(?![\w*])|(?<![\w_])_([^\s_](?:[^_\n]*?[^\s_])?)_(?![\w_])/g;

/** One run of text → inline parts: {type:"text", text} · {type:"link",
 * href, text} · {type:"code", text} · {type:"strong"|"em", parts}. Bare
 * URLs link too (linkify); a link only ever points at http(s) or mailto. */
export function parseInline(text, depth) {
  const s = String(text || "");
  const d = depth || 0;
  const out = [];
  const plain = (t) => {
    for (const p of linkify(t)) {
      const prev = out[out.length - 1];
      if (p.type === "text" && prev && prev.type === "text") prev.text += p.text;
      else out.push(p);
    }
  };
  const re = new RegExp(INLINE_RE.source, "g");
  let last = 0;
  let m;
  while ((m = re.exec(s))) {
    const em = m[6] !== undefined ? m[6] : m[7];
    if (m.index > last) plain(s.slice(last, m.index));
    if (m[1] !== undefined) out.push({ type: "code", text: m[1] });
    else if (m[2] !== undefined) out.push({ type: "link", href: m[3], text: m[2] });
    else if (m[4] !== undefined || m[5] !== undefined) {
      const inner = m[4] !== undefined ? m[4] : m[5];
      out.push({ type: "strong", parts: d < 3 ? parseInline(inner, d + 1) : [{ type: "text", text: inner }] });
    } else {
      const inner = em;
      out.push({ type: "em", parts: d < 3 ? parseInline(inner, d + 1) : [{ type: "text", text: inner }] });
    }
    last = m.index + m[0].length;
  }
  if (last < s.length) plain(s.slice(last));
  return out;
}

const HEADING_RE = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const ITEM_RE = /^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$/;
const TASK_RE = /^\[([ xX])\]\s+(.*)$/;
const QUOTE_RE = /^\s{0,3}>\s?(.*)$/;
const RULE_RE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;

/** Prose (no fences) → markdown blocks: {type:"heading", level, parts} ·
 * {type:"list", ordered, items:[{parts, task?: "open"|"done", indent}]} ·
 * {type:"quote", parts} · {type:"rule"} · {type:"text", parts} (a
 * paragraph; its single line breaks are kept). */
function markdownBlocks(text) {
  const blocks = [];
  let para = [];
  let list = null;
  let quote = null;
  const flushPara = () => {
    const t = para.join("\n").replace(/^\n+|\n+$/g, "");
    if (t.trim()) blocks.push({ type: "text", parts: parseInline(t) });
    para = [];
  };
  const flushList = () => {
    if (list) blocks.push(list);
    list = null;
  };
  const flushQuote = () => {
    if (quote) blocks.push({ type: "quote", parts: parseInline(quote.join("\n")) });
    quote = null;
  };
  const flush = () => {
    flushPara();
    flushList();
    flushQuote();
  };
  for (const line of String(text || "").split("\n")) {
    if (!line.trim()) {
      flush();
      continue;
    }
    let m;
    if (RULE_RE.test(line)) {
      flush();
      blocks.push({ type: "rule" });
    } else if ((m = HEADING_RE.exec(line))) {
      flush();
      blocks.push({ type: "heading", level: m[1].length, parts: parseInline(m[2]) });
    } else if ((m = ITEM_RE.exec(line))) {
      flushPara();
      flushQuote();
      const ordered = /\d/.test(m[2]);
      if (list && list.ordered !== ordered && m[1].length < 2) flushList();
      if (!list) list = { type: "list", ordered, start: ordered ? parseInt(m[2], 10) || 1 : 1, items: [] };
      const task = TASK_RE.exec(m[3]);
      const item = { parts: parseInline(task ? task[2] : m[3]), indent: Math.min(2, Math.floor(m[1].replace(/\t/g, "  ").length / 2)) };
      if (task) item.task = task[1] === " " ? "open" : "done";
      list.items.push(item);
    } else if ((m = QUOTE_RE.exec(line))) {
      flushPara();
      flushList();
      (quote = quote || []).push(m[1]);
    } else if (list && /^\s+\S/.test(line)) {
      // An indented line under an item continues it.
      const it = list.items[list.items.length - 1];
      it.parts = it.parts.concat([{ type: "text", text: "\n" }], parseInline(line.trim()));
    } else {
      flushList();
      flushQuote();
      para.push(line);
    }
  }
  flush();
  return blocks;
}

/** Details (or an agent's answer) → blocks to draw as a small markdown page:
 * parseDetails' fenced code blocks, and between them markdownBlocks. */
export function parseMarkdown(details) {
  const out = [];
  for (const b of splitFences(details)) {
    if (b.type === "code") out.push(b);
    else out.push(...markdownBlocks(b.text));
  }
  // Number the task boxes in reading order: toggleTaskBox(text, n) finds the
  // same box by the same count.
  let n = 0;
  for (const b of out) if (b.type === "list") for (const i of b.items) if (i.task) i.taskIndex = n++;
  return out;
}

/** Details with its `n`-th task box (`- [ ]` / `- [x]`, counted in reading
 * order outside fenced code, as parseMarkdown numbers them) set to `done`
 * (a boolean; omitted = flipped). Returns the new text, or null when there
 * is no such box. Line endings come back as \n; nothing else moves. */
export function toggleTaskBox(details, n, done) {
  const lines = String(details || "")
    .replace(/\r\n?/g, "\n")
    .split("\n");
  let inCode = false;
  let seen = 0;
  for (let k = 0; k < lines.length; k++) {
    const line = lines[k];
    if (inCode) {
      if (/^\s*```\s*$/.test(line)) inCode = false;
      continue;
    }
    if (/^\s*```\s*([\w+#.-]*)\s*$/.test(line)) {
      inCode = true;
      continue;
    }
    if (RULE_RE.test(line) || HEADING_RE.test(line)) continue;
    const m = ITEM_RE.exec(line);
    if (!m || !TASK_RE.test(m[3])) continue;
    if (seen++ !== n) continue;
    const at = line.length - m[3].length; // where "[ ]" starts
    const was = line[at + 1] !== " ";
    const want = done === undefined ? !was : !!done;
    lines[k] = line.slice(0, at + 1) + (want ? "x" : " ") + line.slice(at + 2);
    return lines.join("\n");
  }
  return null;
}

// --- steps (the person's hands-on checklist) ---------------------------------

/** A to-do's steps → [{text, expect, done}] (a bare string is a step; one
 * written before steps could be checked off reads as not done; one with no
 * text is skipped). */
export function stepsOf(item) {
  const raw = item && Array.isArray(item.steps) ? item.steps : [];
  const out = [];
  for (const s of raw) {
    const step = typeof s === "string" ? { text: s } : s;
    if (!step || typeof step !== "object" || typeof step.text !== "string" || !step.text.trim()) continue;
    out.push({ text: step.text, expect: typeof step.expect === "string" ? step.expect : "", done: step.done === true });
  }
  return out;
}

/** {done, total} of a to-do's steps. */
export function stepCounts(item) {
  const steps = stepsOf(item);
  return { done: steps.filter((s) => s.done).length, total: steps.length };
}

/** "2 of 4 done" (the checklist's head) · "" when there are no steps. */
export function stepProgress(item) {
  const c = stepCounts(item);
  return c.total ? c.done + " of " + c.total + " done" : "";
}

/** The row chip: "2/4 steps" (one step: "0/1 step") · "" without steps. */
export function stepChip(item) {
  const c = stepCounts(item);
  return c.total ? c.done + "/" + c.total + (c.total === 1 ? " step" : " steps") : "";
}

/** The to-do with step `index` set to `done` (a new object; the stored
 * steps keep any other field) — the optimistic half of a step toggle. */
export function withStep(item, index, done) {
  const raw = item && Array.isArray(item.steps) ? item.steps : [];
  const steps = raw.map((s, i) => {
    if (i !== index) return s;
    const step = typeof s === "string" ? { text: s, expect: "" } : s;
    return Object.assign({}, step, { done: !!done });
  });
  return Object.assign({}, item, { steps });
}

// --- time -------------------------------------------------------------------

function pad(n) {
  return String(n).padStart(2, "0");
}

const DAY_MS = 86400000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function startOfDay(d) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

/** Whole local days between two instants (b's day minus a's day). DST-safe:
 * rounds the midnight-to-midnight distance. */
function dayDiff(a, b) {
  return Math.round((startOfDay(b) - startOfDay(a)) / DAY_MS);
}

/** "HH:MM" (24 h) of a Date. */
export function clock(d) {
  return pad(d.getHours()) + ":" + pad(d.getMinutes());
}

/** "Nov 16", or "Nov 16, 2025" outside `now`'s year. */
function shortDate(d, now) {
  const base = MONTHS[d.getMonth()] + " " + d.getDate();
  return d.getFullYear() === now.getFullYear() ? base : base + ", " + d.getFullYear();
}

/** A due string ("YYYY-MM-DDTHH:MM", local) → Date, or null when empty or
 * malformed. Accepts seconds and a space separator from hand edits. */
export function parseDue(due) {
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(String(due || "").trim());
  if (!m) return null;
  const d = new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  return isNaN(d.getTime()) ? null : d;
}

/** A Date → the contract's / datetime-local's "YYYY-MM-DDTHH:MM". */
export function toDueString(d) {
  return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes());
}

/** The due chip: {label, overdue, soon, title} or null without a due.
 *   overdue   "overdue · 14:30" today, "overdue · Nov 14" earlier
 *   today     "today 14:30"     (soon = within the next hour)
 *   tomorrow  "tomorrow 09:00"
 *   ≤ 6 days  "Fri 09:00"
 *   later     "Nov 30" */
export function formatDue(due, now) {
  const d = parseDue(due);
  if (!d) return null;
  const n = now instanceof Date ? now : new Date(now);
  const title = "Due " + WEEKDAYS[d.getDay()] + " " + shortDate(d, n) + " " + clock(d);
  const days = dayDiff(n, d);
  if (d.getTime() < n.getTime()) {
    return { label: "overdue · " + (days === 0 ? clock(d) : shortDate(d, n)), overdue: true, soon: false, title };
  }
  const soon = d.getTime() - n.getTime() <= 3600000;
  if (days === 0) return { label: "today " + clock(d), overdue: false, soon, title };
  if (days === 1) return { label: "tomorrow " + clock(d), overdue: false, soon, title };
  if (days <= 6) return { label: WEEKDAYS[d.getDay()] + " " + clock(d), overdue: false, soon: false, title };
  return { label: shortDate(d, n), overdue: false, soon: false, title };
}

/** A day heading for epoch seconds: "Today", "Yesterday", else
 * "Mon, Nov 16" (with the year outside `now`'s year). */
export function dayLabel(epoch, now) {
  const d = new Date(epoch * 1000);
  const n = now instanceof Date ? now : new Date(now);
  const days = dayDiff(d, n);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return WEEKDAYS[d.getDay()] + ", " + shortDate(d, n);
}

/** History entries (newest first) → [{key, label, items}] by the local day
 * of `closed_at` (falling back to done_at, then created_at). Entries keep
 * their incoming order inside a day; days are newest first. */
export function groupHistoryByDay(history, now) {
  const n = now instanceof Date ? now : new Date(now);
  const days = new Map();
  for (const h of history || []) {
    const at = closedAt(h);
    const d = new Date(at * 1000);
    const key = d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
    if (!days.has(key)) days.set(key, { key, label: dayLabel(at, n), at, items: [] });
    days.get(key).items.push(h);
  }
  return [...days.values()].sort((a, b) => b.at - a.at).map(({ key, label, items }) => ({ key, label, items }));
}

/** When a history entry closed, epoch seconds (0 when nothing says). */
export function closedAt(h) {
  return Number((h && (h.closed_at || h.done_at || h.created_at)) || 0);
}
