/* MindFlock phone page — the stack (T-091, SPEC §11, §6.1–6.3).
 *
 * "Next card, next card": what needs you, one card at a time, the same cards
 * as the desktop (GET /api/decisions builds them once for every surface). A
 * card shows the same head (the agent's logo · the session · "6 min ago"),
 * the same headline, look-at line, folds (closed), button words and effect lines.
 * Two thumb-sized buttons at the bottom: No left, Yes right.
 *
 *   swipe →   Yes, sent at once. A Yes that sends work out of this computer
 *             (`yes.outward`: push, PR, merge, a message to another person or
 *             computer) is never sent by a swipe: the swipe lights the card's
 *             Yes button and says so, and only a tap on it sends (SPEC §6.3,
 *             OD-99).
 *   swipe ←   No. A No that sends work back to an agent opens the note sheet:
 *             the keyboard comes up, "Also sent:" chips under it, Send stays
 *             off until there are words (the server refuses it without).
 *             MindFlock's own questions ("Leave it") go at once.
 *   swipe ↑ ↓ the next card / the one before; nothing is decided.
 *
 * After an answer the next card is the next one of the same group. Every
 * number here is the server's (the count, "2 of 7"); nothing is counted in
 * the page.
 *
 * A phone that may only answer (its pairing has typing off) gets only the
 * answers core/phone_gate.py ANSWER_ONLY_CARD_OPS lets it make on that kind
 * of card, so no button leads to a 403, and one line says what is left for
 * the computer. Such a phone sends no words: its No goes with the server's
 * fixed note, and the sheet says so.
 *
 * The push's "No…" button opens /m?s=<session>&no=1: mobile.js hands it to
 * open({ session, note: true }), which opens that session's card with its
 * note sheet.
 *
 * Text from agents, sessions and branches only ever goes in as text
 * (textContent, attributes), never as markup; the icons are mobile-home.js's
 * own constant glyphs.
 *
 * A seam: mobile-home.js opens it (window.MindFlockStack.open) and mobile.js
 * mounts it; without this file the Needs you pill opens the 0.24 list. */
var MindFlockStack = (function () {
  "use strict";

  var W = typeof window !== "undefined" ? window : null;
  var READ_MS = 4000;      // the list, while the stack is on screen
  var ANSWERED_HOLD_MS = 15000; // an answered card kept off while the server still lists it
  var SWIPE_PX = 80;       // how far a finger goes before it is a swipe
  var MOVE_PX = 8;         // less than this is a tap
  var TOAST_MS = 4000;
  var DIFF_LINES = 400;

  // guard:begin (scripts/phone_shared.py --write copies this from frontend/src/lib/deckHold.ts; do not edit)
  // A press in the first ANSWER_GUARD_MS after the question shown appeared,
  // or became another one, takes nothing; when it replaced a question not
  // answered here, the place says CHANGED_NOW (the desktop's lib/deckHold).
  // A face: {key, title, kind, want, loading}; a Showing: {face, id, at,
  // changed}. Re-reading the same question keeps its clock.
  var ANSWER_GUARD_MS = 500;
  var CHANGED_NOW = "This just changed. Read it, then answer.";
  var CHANGED_SIGN_MS = 1800;
  var GUARD_PROMPT_KINDS = ["permission", "choice", "question", "plan_prompt", "ask"];
  var NOTHING_SHOWN = { face: null, id: "", at: 0, changed: false };
  function guardNumbered(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") >= 0; }
  function guardOldKey(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") < 0; }
  function sameAsk(was, now, ids) {
    ids = ids || {};
    if (was.key === now.key) return true;
    if (!was.title || was.title !== now.title) return false;
    if (was.loading && GUARD_PROMPT_KINDS.indexOf(now.kind) >= 0) return true;
    if (ids.was && ids.was === ids.now) return true;
    if (was.kind !== now.kind) return false;
    if (guardNumbered(was.key) && guardNumbered(now.key)) return false;
    if (guardOldKey(was.key) !== guardOldKey(now.key) && !was.want) return false;
    return (was.want || "") === (now.want || "");
  }
  function nextShowing(prev, face, o) {
    o = o || {};
    if (!face) return prev.face ? NOTHING_SHOWN : prev;
    if (prev.face && sameAsk(prev.face, face, { was: prev.id, now: o.id })) return { face: face, id: o.id, at: prev.at, changed: prev.changed };
    var changed = !!prev.face && !(o.acted && o.acted(prev.face.key));
    return { face: face, id: o.id, at: o.now != null ? o.now : Date.now(), changed: changed };
  }
  function pressVerdict(s, now) {
    if (!s.face) return "settling";
    if ((now != null ? now : Date.now()) - s.at >= ANSWER_GUARD_MS) return "take";
    return s.changed ? "changed" : "settling";
  }
  // A card of GET /api/decisions as the guard knows it (the desktop's corner
  // card agrees): its id names the ask, so another question is another id;
  // a prompt not read yet (`unreadable`) that is read now is the same one.
  function guardCardFace(c) {
    if (!c) return null;
    return { key: String(c.id || ""), title: String((c.session && c.session.title) || ""), kind: String(c.kind || ""), want: String(c.headline || ""), loading: !!c.unreadable };
  }
  // A dialog read from the screen (GET /dialog, /keys) as the guard knows
  // it: the ask's number when the server gave one, else its id; its words.
  function guardDialogFace(title, d) {
    if (!d) return null;
    var n = d.seq;
    return { key: "ask:" + title + (n !== undefined && n !== null ? "#" + n : "@" + (d.id || "")), title: title, kind: "permission", want: [d.question || "", d.command || ""].join("\n") };
  }
  // guard:end

  // ---- what a phone that may only answer can press --------------------------
  // A copy of core/phone_gate.py ANSWER_ONLY_CARD_OPS (tests/unit/
  // test_phone_stack.py keeps the two equal): kind → the ops it may make, or
  // null for every op the card offers. A kind not named: every op.
  var ANSWER_ONLY_OPS = {
    setup: ["no", "open", "skip"],
    budget: ["no", "open"],
    scope: ["no", "open"],
    branch_moved: ["no", "open"],
    pr_checks: null,
    overlap: null,
    memory: ["yes", "no"],
    // Open work's live check: every answer is the person's (Something's
    // wrong gives their note to the session); where a project runs is a
    // setting, so only Not now.
    live_check: null,
    project_production: ["later"],
    // Is this the finish line? Agreeing is for the desk; only Let's change it.
    finish_line: ["no"],
  };
  // What a hidden answer does that such a phone may not (the refusal's words).
  var COMPUTER_WHY = {
    setup: "it runs code that may not be yours",
    budget: "it spends money",
    scope: "it changes what the agent may touch",
    branch_moved: "it sends work out of your computer",
    memory: "it changes a setting",
    project_production: "it changes a setting",
    finish_line: "it agrees to a project's finish line",
  };
  // The note sheet's question: a copy of core/decisions.py _NOTE_ASKS (the
  // words of the server's own 400), kept equal by the same test.
  var NOTE_ASKS = {
    permission: "Say why not: {who} reads your note and carries on without it",
    question: "Say why not: {who} reads your note",
    failed_stop: "Say why you stop the route here: {who} reads your note",
    paused: "Say why it should wait: {who} reads your note, and the route stays paused",
    plan: "Say what should change: {who} plans again with your note",
    ship: "Say what should change first: {who} reads your note. Nothing ships",
    ready_for_pr: "Say what should change first: {who} reads your note",
    finished: "Say what should change first: {who} reads your note",
    followup: "Say what didn't work: {who} reads your note",
    approval: "Say why it isn't needed: your note is kept with the to-do it closes",
  };
  var NOTE_ASK = "Say why: {who} reads your note and fixes it";
  var NOTE_PLACEHOLDER = "e.g. \u201cI don't like it, try again\u201d is enough";

  // ---- the pure rules (tests run these under node) ---------------------------
  function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function str(v) { return v == null ? "" : String(v); }
  // The card's headline: the server's, as is. The desktop's big card prints
  // the same one (frontend lib/cardFace servedHeadline; judge finding 3).
  function headline(c) { return str(c && c.headline).trim(); }
  // A failed stop whose paragraph says the cause in plain words ("2 of 43
  // tests fail", core/decisions_story then_line): the runner's raw line,
  // which then goes in a What it said fold, the headline stopping at
  // "failed" (the desktop's DecisionCard saidTucked). "" otherwise.
  function saidRaw(c) {
    if (!c || c.kind !== "failed_stop" || !/\btests? fails?\b/.test(str(c.story))) return "";
    var m = /^(.*?\bfailed):\s+(\S[\s\S]*)$/.exec(headline(c));
    return m ? m[2].trim() : str(c.look_at && c.look_at.text).trim();
  }
  function saidHead(c) {
    var m = saidRaw(c) ? /^(.*?\bfailed):\s+\S/.exec(headline(c)) : null;
    return m ? m[1] : headline(c);
  }
  // A finish_line card's points (w152), or null when they are not whole;
  // its hash is always a Projects page's (#projects/<id>/finish-line).
  function finishLine(c) {
    var f = c && c.kind === "finish_line" ? c.finish_line : null;
    if (!f || !f.project_id || !Array.isArray(f.statements)) return null;
    var st = f.statements.filter(function (s) { return s && str(s.text).trim(); });
    if (!st.length) return null;
    var h = str(f.hash);
    return { hash: h.indexOf("#projects/") === 0 ? h : "#projects/" + encodeURIComponent(str(f.project_id)) + "/finish-line", statements: st };
  }
  // What proves a point, in words (kinds/served.ts proofWords).
  var PROOF_WORDS = { merged: "merged", deployed: "deployed", checked_live: "checked live", you_said: "you say it works", tests: "tests with evidence" };
  function proofWords(kinds) {
    return kinds.map(function (k) { return PROOF_WORDS[k] || str(k).replace(/_/g, " "); }).join(", ");
  }
  // A button's word without the "…" that says a note follows.
  function word(label) { return str(label).replace(/(\u2026|\.\.\.)\s*$/, "").trim(); }
  // The card's Look at line, or "" when it says nothing its headline does
  // not (a failed stop's reason is already in "“Push” failed: <reason>").
  function lookAtText(card) {
    var t = str(card && card.look_at && card.look_at.text).trim();
    if (!t) return "";
    var norm = function (x) { return str(x).toLowerCase().replace(/[\u201c\u201d"'\u2018\u2019]/g, "").replace(/\s+/g, " ").replace(/[.!:;,\s]+$/, "").trim(); };
    var lt = norm(t), hl = norm(card.headline);
    return lt && hl.indexOf(lt) >= 0 ? "" : t;
  }
  // The label before a look-at line: a command it wants to run, a file it
  // wants to change; any other look-at has none (core/decisions.py
  // LOOK_LABELS, the desktop's lib/cardFace lookLabel).
  function lookLabel(card) {
    var k = card && card.look_at && card.look_at.kind;
    return k === "command" ? "It wants to run: " : k === "file" ? "The file: " : "";
  }
  // ---- the plan on a plan card (core/plan_card.py; the desktop's twin is
  // frontend/src/lib/planPrompt.ts) ---------------------------------------------
  // Headings, bullet and numbered items (with their depth), code fences and
  // paragraphs; anything else is text. Pure.
  function planBlocks(md) {
    var lines = str(md).replace(/\r\n?/g, "\n").split("\n"), out = [], para = [];
    function flush() { if (para.length) out.push({ kind: "p", text: para.join(" ") }); para = []; }
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      var fence = /^\s*(`{3,}|~{3,})\s*([\w+-]*)/.exec(line);
      if (fence) {
        flush();
        var body = [], close = new RegExp("^\\s*" + fence[1].charAt(0) + "{3,}\\s*$");
        for (i++; i < lines.length && !close.test(lines[i]); i++) body.push(lines[i]);
        out.push({ kind: "code", text: body.join("\n") });
        continue;
      }
      var h = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line);
      if (h) { flush(); out.push({ kind: "h", level: h[1].length, text: h[2] }); continue; }
      var li = /^(\s*)([-*+\u2022]|\d+[.)])\s+(.*)$/.exec(line);
      if (li) {
        flush();
        var ordered = /\d/.test(li[2]);
        out.push({ kind: "li", mark: ordered ? li[2] : "\u2022", depth: Math.min(4, Math.floor(li[1].replace(/\t/g, "  ").length / 2)), text: li[3] });
        continue;
      }
      if (!line.trim()) { flush(); if (out.length && out[out.length - 1].kind !== "gap") out.push({ kind: "gap" }); continue; }
      var last = out[out.length - 1];
      if (!para.length && last && last.kind === "li" && /^\s+\S/.test(line)) { last.text += " " + line.trim(); continue; }
      para.push(line.trim());
    }
    flush();
    while (out.length && out[out.length - 1].kind === "gap") out.pop();
    return out;
  }
  // `code` and **bold** inside one line, as [{kind: "code"|"b"|"t", text}].
  function planSpans(text) {
    var out = [], re = /`([^`]+)`|\*\*([^*]+)\*\*/g, at = 0, m;
    text = str(text);
    while ((m = re.exec(text))) {
      if (m.index > at) out.push({ kind: "t", text: text.slice(at, m.index) });
      out.push(m[1] !== undefined ? { kind: "code", text: m[1] } : { kind: "b", text: m[2] });
      at = m.index + m[0].length;
    }
    if (at < text.length) out.push({ kind: "t", text: text.slice(at) });
    return out;
  }
  var PLAN_MISSING = "MindFlock could not read the plan. Open the session to read it before you answer.";
  var PLAN_FOLD_LINES = 12;
  // What the card says about where the plan came from ("" = nothing).
  function planNote(plan) {
    if (!plan || !plan.found) return PLAN_MISSING;
    if (plan.note) return str(plan.note);
    return "";
  }

  // The card a link names: #card=<card id>, or the computer's page's own
  // #needs-you/<card id> (not #needs-you/away…, a filter). An answer id
  // (`<card id>.<8 hex>`, what a push note carries) names its card. "" = no
  // card in it.
  function linkCard(hash) {
    hash = str(hash);
    var m = /(?:^#|&)card=([^&]+)/.exec(hash) || /^#needs-you\/(?!away(?:\/|$))([^/&?]+)$/.exec(hash), id = "";
    try { id = m ? decodeURIComponent(m[1]) : ""; } catch (e) { return ""; }
    return id.length > 300 ? "" : id.replace(/\.[0-9a-f]{8}$/, "");
  }
  // The iPhone app's haptics (mobile-bridge.js); nothing without them.
  function buzz(kind) {
    var B = W && W.MindFlockBridge;
    if (B && typeof B.haptic === "function") B.haptic(kind);
  }
  // The trust of a card about held-back code ({ id, hash, kind }), or null.
  function exactOf(card) {
    return card && card.trust && str(card.trust.hash) ? card.trust : null;
  }
  // Its line when the text it showed changed (core/decision_kinds
  // CHANGED_WHILE_SHOWN).
  var CHANGED_EXACT = "This changed while you looked: read it again";
  function opAllowed(kind, op, answerOnly) {
    if (!answerOnly) return true;
    var ops = has(ANSWER_ONLY_OPS, str(kind)) ? ANSWER_ONLY_OPS[str(kind)] : null;
    return ops == null || ops.indexOf(str(op)) >= 0;
  }

  // What the card offers this phone: { kind, yes, no, rows, more, extras,
  // quiet (a failed stop's Run it again and Skip this stop, as buttons on the
  // card), beside (open work's It works: a quiet button beside Yes), hidden
  // (the labels an answer-only phone may not press), computer (the one line
  // that says so), outward, careful, note, answerOnly }.
  function face(card, answerOnly) {
    card = card || {};
    var kind = str(card.kind);
    var hidden = [];
    function ok(b) { return opAllowed(kind, b.op, answerOnly); }
    var yes = card.yes && card.yes.op ? card.yes : null;
    var no = card.no && card.no.op ? card.no : null;
    if (yes && !ok(yes)) { hidden.push(str(yes.label)); yes = null; }
    if (no && !ok(no)) { hidden.push(str(no.label)); no = null; }
    // Open work's "It works" (an extra: it overrides what went wrong on a
    // live check): a quiet answer beside the main ones, never the No with
    // its cross nor hidden under More (the desktop's extraFace quietWorks).
    var beside = [];
    function works(b) { return kind === "live_check" && !!b && b.op === "works"; }
    var choice = card.choice && Array.isArray(card.choice.options) ? card.choice : null;
    var rows = [];
    if (choice) choice.options.forEach(function (o) {
      if (!o || !o.op) return;
      if (ok(o)) rows.push(o); else hidden.push(str(o.label));
    });
    var extras = [], quiet = [];
    (Array.isArray(card.extras) ? card.extras : []).forEach(function (x) {
      if (!x || !x.op) return;
      // "open" is the page's own: it opens the session here, nothing is posted.
      if (x.op === "open") { if (card.session && card.session.title) extras.push(x); return; }
      // "copy" is the page's own too: it copies its words (a failed queued
      // start's request) here, nothing is posted and the card stays.
      if (x.op === "copy") { if (str(x.text)) extras.push(x); return; }
      if (!ok(x)) { hidden.push(str(x.label)); return; }
      if (works(x)) { beside.push(x); return; }
      if (kind === "failed_stop" && (x.op === "run_again" || x.op === "skip")) quiet.push(x);
      else extras.push(x);
    });
    var computer = "";
    if (answerOnly && hidden.length) {
      computer = "Answer \u201c" + word(hidden[0]) + "\u201d on your computer: " +
        (COMPUTER_WHY[kind] || "this phone can only answer") + ".";
    }
    // "Where does <project> run once it's merged?" (wave 1.28): its three
    // answers are this page's own (PUT /api/projects/production, the
    // desktop's card and Settings the same), never a swipe.
    // The server names the project `project` {slug, project}.
    var pj = card.project || card.production;
    var production = kind === "project_production" && pj && str(pj.slug)
      ? { slug: str(pj.slug), project: str(pj.project) || str(card.subject) || str(pj.slug),
        // No and Not now are the server's answers when it serves them.
        no: card.no && card.no.op ? str(card.no.op) : "",
        later: (Array.isArray(card.extras) ? card.extras : []).filter(function (x) { return x && x.op === "later"; }).length ? "later" : "",
        suggest: prodSuggest(pj.suggest) } : null;
    if (production) { yes = null; no = null; rows = []; extras = []; beside = []; }
    var label = yes ? str(yes.label) : "";
    return {
      production: production,
      kind: kind, yes: yes, no: no, rows: rows, more: !!(choice && choice.more),
      // The server's one line when the card has no answer to press here (a
      // question that asks several things at once, or one it couldn't read).
      why: rows.length || yes || no || beside.length ? "" : str(card.why),
      extras: extras, quiet: quiet, beside: beside, hidden: hidden, computer: computer,
      outward: !!(yes && yes.outward),
      // Amber outline, never the filled button: a check failed, or the
      // server marked it careful (an approval that goes to customers).
      careful: !!(yes && (yes.careful || /^Do it anyway\b/.test(label))),
      note: !!(no && no.note_required),
      yesNote: !!(yes && yes.note_optional),
      // Held-back code: answered by a tap only, never a swipe, and its
      // exact text is one tap away under "What would run".
      exact: !!exactOf(card),
      answerOnly: !!answerOnly,
      // A question in words (w138): typed in the question sheet, never a
      // swiped Yes or No.
      reply: !!(card.answer && card.answer.shape === "text"),
    };
  }

  // A finger's travel → "right" | "left" | "up" | "down" | "".
  function swipe(dx, dy) {
    var ax = Math.abs(dx), ay = Math.abs(dy);
    if (Math.max(ax, ay) < SWIPE_PX) return "";
    if (ax > ay) return dx > 0 ? "right" : "left";
    return dy < 0 ? "up" : "down";
  }
  // What a swipe does on a card's face: { act: "send", op } | { act:
  // "confirm" } (an outward Yes: light the button, send nothing) | { act:
  // "note" } | { act: "next" } | { act: "back" } | { act: "none" }.
  function act(f, dir) {
    if (dir === "up") return { act: "next" };
    if (dir === "down") return { act: "back" };
    if ((f.exact || f.reply) && (dir === "right" || dir === "left")) return { act: "none" };
    if (dir === "right") {
      if (!f.yes || f.rows.length) return { act: "none" };
      return f.outward ? { act: "confirm" } : { act: "send", op: str(f.yes.op) };
    }
    if (dir === "left") {
      if (!f.no || f.rows.length) return { act: "none" };
      return f.note ? { act: "note" } : { act: "send", op: str(f.no.op) };
    }
    return { act: "none" };
  }
  // The hint line under the card: what each swipe does here.
  function hint(f) {
    if (f.rows.length || f.production) return "Tap an answer \u00b7 Swipe \u2191 next";
    if (f.reply) return "Tap Answer to type it \u00b7 Swipe \u2191 next";
    if (f.exact) return "Read \u201cWhat would run\u201d, then tap an answer \u00b7 Swipe \u2191 next";
    var sw = [];
    if (f.yes && !f.outward) sw.push("\u2192 " + word(f.yes.label));
    if (f.no) sw.push("\u2190 " + word(f.no.label));
    sw.push("\u2191 next");
    var line = "Swipe " + sw.join(" \u00b7 ");
    return f.yes && f.outward ? "Yes needs a tap here, not a swipe \u00b7 " + line : line;
  }
  // "If you don't answer" with what waits behind it when the server's
  // sentence names nothing waiting (cardFace.ts ifNoWords).
  function ifNoWords(text, project) {
    var t = str(text).trim(), behind = str(project && project.behind).trim();
    if (!t || !behind || /\bwaits? with it\b/i.test(t)) return t;
    return t + " " + behind;
  }
  // A card's project line in words (cardFace.ts projectWords): null none.
  function projectWords(p) {
    if (!p || typeof p !== "object" || !p.id || !p.name) return null;
    var s = p.statement && typeof p.statement === "object" ? p.statement : null;
    var point = s && s.n && s.of ? (p.proposed ? "proposed " : "") + "point " + s.n + " of " + s.of + (s.text ? ": \u201c" + str(s.text).trim() + "\u201d" : "") : "";
    return { name: str(p.name), point: point, behind: str(p.behind).trim() };
  }
  function lowerFirst(s) { s = str(s); return /^[A-Z][a-z]/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s; }
  // A card to check: "All 2 checks passed" / "1 of 2 checks failed: amounts
  // keep two decimals" ({ text, bad }), or null when no check ran.
  function checksLine(review) {
    var all = review && Array.isArray(review.checks) ? review.checks : [];
    var ran = all.filter(function (c) { return c && (c.passed === true || c.passed === false); });
    // A check still running is never hidden (T-177): "1 still running".
    var running = all.filter(function (c) { return c && c.running && c.passed !== true && c.passed !== false; }).length;
    var wait = running ? " \u00b7 " + running + " still running" : "";
    if (!ran.length) return running ? { text: running === 1 ? "Its check is still running" : running + " checks still running", bad: false, running: true } : null;
    var bad = ran.filter(function (c) { return c.passed === false; });
    if (bad.length) {
      var what = lowerFirst(bad[0].name);
      var lead = ran.length === 1 ? "Its check failed" : bad.length + " of " + ran.length + " checks failed";
      return { text: (what ? lead + ": " + what : lead) + wait, bad: true };
    }
    if (running) return { text: ran.length + " passed" + wait, bad: false, running: true };
    return { text: ran.length === 1 ? "Its check passed" : "All " + ran.length + " checks passed", bad: false };
  }
  // What nobody checked, by name (DecisionCard.tsx uncheckedLine): "Nobody
  // checked: A; B." or "".
  function uncheckedLine(review) {
    var all = review && Array.isArray(review.checks) ? review.checks : [];
    var names = all
      .filter(function (c) { return c && c.passed !== true && c.passed !== false && !c.running; })
      .map(function (c) { return str(c.name).trim().replace(/[.;\s]+$/, ""); })
      .filter(Boolean);
    return names.length ? "Not checked yet: " + names.join("; ") + "." : "";
  }
  // "billing-export also changed export_csv.py", or "".
  function overlapLine(review) {
    var ov = review && review.overlap;
    if (!ov || !ov.path || !Array.isArray(ov.sessions) || !ov.sessions.length) return "";
    var file = str(ov.path).split("/").pop();
    return ov.sessions.map(str).join(", ") + " also changed " + file;
  }
  // The five ends in words (backend core.carry FAR_WORDS), for a card served
  // without its options.
  var FAR_WORDS = {
    "": "mark it reviewed", commit: "commit", push: "commit, push",
    pr: "commit, push, open PR", merge: "commit, push, open PR, merge when green",
  };
  // A card to check: how far its one button carries the work, the server's
  // words (backend core.carry) — { words, rule, pick } (pick: the chip may
  // be changed here: never on a phone that may only answer), or null.
  function farLine(card, answerOnly) {
    var rv = card && card.kind === "review" ? card.review : null;
    if (!rv || typeof rv.far !== "string" || !card.yes) return null;
    var opts = Array.isArray(rv.far_options) ? rv.far_options : [];
    var hit = opts.filter(function (o) { return o && o.id === rv.far; })[0];
    return { words: hit ? str(hit.label) : (has(FAR_WORDS, rv.far) ? FAR_WORDS[rv.far] : rv.far), rule: str(rv.far_rule), pick: !answerOnly && opts.length > 0 };
  }
  // What a Looks good press sends with it: how far its button said, and
  // its words. The server does exactly that or nothing (409 "changed").
  function seenBody(card, op) {
    // A card about held-back code (backend core/decision_kinds trust_card):
    // every answer names the hash of the text it showed, so a text that
    // changed while it was read is refused, never approved.
    if (exactOf(card) && str(op) !== "open") return { hash: str(card.trust.hash) };
    var rv = card && card.kind === "review" ? card.review : null;
    if (!rv || typeof rv.far !== "string" || !card.yes || str(card.yes.op) !== str(op)) return {};
    return { far: rv.far, words: { label: str(card.yes.label), effect: str(card.yes.effect) } };
  }
  // What goes along with a send-back by itself (addons/todo/review.py adds
  // the failed checks to the note): the chips under "Also sent:".
  function alsoSent(card) {
    if (!card || card.kind !== "review" || !card.review || !Array.isArray(card.review.checks)) return [];
    return card.review.checks.filter(function (c) { return c && c.passed === false && c.name; }).map(function (c) { return str(c.name); });
  }
  function noteAsk(card) {
    var who = card && card.session && card.session.title ? str(card.session.title) : "the agent";
    var k = str(card && card.kind);
    return (has(NOTE_ASKS, k) ? NOTE_ASKS[k] : NOTE_ASK).replace("{who}", who);
  }
  // The card to show after `id` left the list (answered, here or elsewhere):
  // the next one of its group, else the next group's first, else the first.
  // The card the address named, when it is in `list` (else "").
  function linkedIn(list) {
    var id = S.linked;
    return id && (list || []).some(function (x) { return x.id === id; }) ? id : "";
  }
  function nextAfter(oldCards, newCards, id) {
    oldCards = oldCards || []; newCards = newCards || [];
    var live = {};
    newCards.forEach(function (c) { live[c.id] = true; });
    var at = -1;
    for (var i = 0; i < oldCards.length; i++) if (oldCards[i].id === id) { at = i; break; }
    if (at >= 0) {
      var band = oldCards[at].band;
      for (var j = at + 1; j < oldCards.length; j++) if (oldCards[j].band === band && live[oldCards[j].id]) return oldCards[j].id;
      for (var k = 0; k < newCards.length; k++) if (newCards[k].band === band) return newCards[k].id;
      for (var m = at + 1; m < oldCards.length; m++) if (live[oldCards[m].id]) return oldCards[m].id;
    }
    return newCards.length ? newCards[0].id : null;
  }
  // The walk's count in Home's own number: "10 need you", then "5 answered
  // · 6 left" — the cards answered here since the stack opened (`seen` and
  // `mine`), and the server's count of what still waits, the one Home and
  // the desktop show. It never counts backwards (judge 3: "1 of 7" did, as
  // answered cards left the list and Not now went round), and it never
  // disagrees with "6 need you" beside it (judge 10 daily, finding 10: "6 of
  // 11" counted the answered ones in, and "6" was a place in the walk).
  function counter(body, id, seen, mine) {
    var H = W ? W.MindFlockHome : null;
    var n = H ? H.needsYouCount(body) : (body && typeof body.count === "number" ? body.count : null);
    var cards = (body && body.cards) || [];
    seen = seen || {};
    mine = mine || {};
    var here = false;
    for (var i = 0; i < cards.length; i++) if (cards[i].id === id) here = true;
    if (n == null || !here) return "";
    var a = 0;
    for (var s in seen) if (has(seen, s) && s !== id && mine[s]) a++;
    return a ? a + " answered \u00b7 " + n + " left" : n + (n === 1 ? " needs you" : " need you");
  }
  // A link's title against a card's session: "<device>::<title>" (the shared
  // phone link) names this computer's session by its device too.
  function sameSession(card, title) {
    var t = card && card.session ? str(card.session.title) : "";
    title = str(title);
    if (!t || !title) return false;
    if (t === title) return true;
    var i = title.indexOf("::");
    return i > 0 && title.slice(i + 2) === t;
  }
  // A unified diff → [{ path, added, removed, lines }].
  function parseDiff(text) {
    var out = [], cur = null;
    str(text).split("\n").forEach(function (ln) {
      var m = /^diff --git a\/(.*) b\/(.*)$/.exec(ln);
      if (m) { cur = { path: m[2], added: 0, removed: 0, lines: [] }; out.push(cur); return; }
      if (!cur) return;
      if (/^(index |--- |\+\+\+ |new file|deleted file|similarity|rename |old mode|new mode)/.test(ln)) return;
      if (ln.charAt(0) === "+") cur.added++;
      else if (ln.charAt(0) === "-") cur.removed++;
      cur.lines.push(ln);
    });
    return out;
  }
  // Look at's Open: a page of this app, or an http(s) link; nothing else.
  function safeUrl(u) {
    u = str(u).trim();
    return /^\/(?!\/)/.test(u) || /^https?:\/\//i.test(u) ? u : "";
  }

  // ---- the screen ------------------------------------------------------------
  var S = {
    root: null, els: null, hooks: {}, isOpen: false, body: null, id: null,
    want: null, answerOnly: false, phoneRead: false, busy: "", sheet: null,
    confirm: "", fold: "", say: null, diff: null, timer: null, seq: 0,
    // The answer block: each card's pending change and "what it said", by id.
    abChange: {}, abSaid: {},
    pushed: false, popping: false, sig: "", mine: {}, answered: {}, toastTimer: null,
    // The answer guard (guard:begin above): the card shown, since when, and
    // the cards the person passed by hand (Not now, a swipe up), which are
    // not "changed under the thumb" when the next one comes up.
    shown: NOTHING_SHOWN, passed: {}, holdTimer: null,
    // The cards this walk has shown, for its counter (counter()).
    walk: {},
    // One card drawn under an entry of Home's thread (inline()): { host,
    // session, onLeave, btns, said, sig }, or null.
    inline: null,
  };
  function H() { return W ? W.MindFlockHome : null; }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  }
  function icon(name, size) {
    var h = H();
    return h ? h.icon(name, size || 16) : el("span");
  }
  function hook(name) {
    var f = S.hooks[name];
    return typeof f === "function" ? f : function () {};
  }
  function nameOf(card) {
    var t = card && card.session ? str(card.session.title) : "";
    if (!t) return str(card && card.subject);
    var n = S.hooks.name ? S.hooks.name(t) : "";
    return n || t;
  }
  function cards() { return (S.body && Array.isArray(S.body.cards)) ? S.body.cards : []; }
  function current() {
    var cs = cards();
    for (var i = 0; i < cs.length; i++) if (cs[i].id === S.id) return cs[i];
    return null;
  }

  // home: the #home section; hooks (mobile.js):
  //   name(title)          the session's name as the page shows it
  //   open(title)          open the session's screen
  //   view(name, session)  a view the phone does not have (on the computer's page)
  function mount(home, hooks) {
    if (!home || S.root) return;
    S.hooks = hooks || {};
    var root = el("section", "v1s");
    root.id = "v1-stack";
    root.hidden = true;
    root.setAttribute("aria-label", "Needs you, one at a time");
    var top = el("div", "v1s-top");
    var back = el("button", "v1-back");
    back.type = "button";
    back.appendChild(icon("chev-l", 14));
    var backText = document.createTextNode(" Home");
    back.appendChild(backText);
    back.addEventListener("click", function () { close(); });
    var of = el("span", "v1s-of");
    top.appendChild(back);
    top.appendChild(of);
    var scroll = el("div", "v1s-scroll");
    var cardBox = el("div", "v1s-cardbox");
    scroll.appendChild(cardBox);
    var btns = el("div", "v1s-btns");
    var toast = el("div", "v1s-toast");
    toast.setAttribute("role", "status");
    toast.hidden = true;
    var layer = el("div", "v1s-layer");
    layer.hidden = true;
    layer.addEventListener("click", function () { closeSheet(); });
    var sheet = el("div", "v1s-sheet");
    sheet.hidden = true;
    sheet.setAttribute("role", "dialog");
    root.appendChild(top);
    root.appendChild(scroll);
    root.appendChild(toast);
    root.appendChild(btns);
    root.appendChild(layer);
    root.appendChild(sheet);
    home.appendChild(root);
    S.root = root;
    S.els = { of: of, scroll: scroll, cardBox: cardBox, btns: btns, toast: toast, layer: layer, sheet: sheet, backText: backText };
    gestures(scroll);
    W.addEventListener("popstate", function () {
      if (S.popping) { S.popping = false; return; }
      if (!S.isOpen) return;
      if (history.state && history.state.mfStack) return;
      S.pushed = false;
      close(true);
    });
    document.addEventListener("keydown", function (ev) {
      if (!S.isOpen) return;
      if (ev.key === "Escape") { if (S.sheet) closeSheet(); else close(); }
    });
    document.addEventListener("visibilitychange", function () { if (S.isOpen && !document.hidden) read(); });
    if (W.visualViewport) W.visualViewport.addEventListener("resize", liftSheet);
  }

  // open(), open("<card id>"), or open({ id?, session?, note? }): the stack,
  // at that card (a session's card: the push's link), its note sheet open
  // when `note`.
  function open(arg) {
    if (!S.root) return;
    var want = typeof arg === "string" ? { id: arg } : (arg && typeof arg === "object" ? arg : {});
    S.want = want.id || want.session ? want : null;
    if (want.id) S.id = want.id;
    // A card the address names (`link`) ends on top: an answer to the card
    // before it, still on its way, neither closes the stack for Home nor
    // moves on past it.
    if (want.link) { S.linked = str(want.id); S.homeAfter = false; }
    S.confirm = ""; S.fold = ""; S.say = null; S.diff = null;
    if (!S.isOpen) {
      S.shown = NOTHING_SHOWN;
      S.walk = {};
      S.isOpen = true;
      S.root.hidden = false;
      var app = document.getElementById("app");
      if (app) app.classList.add("v1-stacked");
      try { history.pushState({ mfStack: 1 }, ""); S.pushed = true; } catch (e) { S.pushed = false; }
    }
    var h = H();
    if (h && h.decisions() && !S.body) S.body = h.decisions();
    if (S.body) settle(S.body, false);
    paint(true);
    if (h) h.redraw();
    read();
    readPhone();
    clearInterval(S.timer);
    S.timer = setInterval(function () { if (!document.hidden) read(false); }, READ_MS);
  }
  // Where ‹ goes: the screen under the stack, by its name (u10's walk: it
  // said "‹ Home" over the sessions list; Home is the thread page). Home
  // stepped aside for the cards → Home; else Home's list under them.
  function backWhere() {
    var T = W ? W.MindFlockThread : null;
    if (T && typeof T.away === "function" && T.away()) return "Home";
    var h = H();
    var v = h && typeof h.view === "function" ? h.view() : "";
    return backName(v);
  }
  function backName(view) {
    return view === "projects" ? "Projects" : view === "routes" ? "On a route" : view === "notdone" ? "Not done yet" : view === "list" ? "Your list" : view === "away" ? "While you were away" : "Sessions";
  }
  function close(fromBack) {
    if (!S.isOpen) return;
    S.isOpen = false;
    S.homeAfter = false;
    S.linked = "";
    clearInterval(S.timer);
    S.timer = null;
    closeSheet(true);
    S.root.hidden = true;
    var app = document.getElementById("app");
    if (app) app.classList.remove("v1-stacked");
    if (!fromBack && S.pushed) { S.popping = true; try { history.back(); } catch (e) { S.popping = false; } }
    S.pushed = false;
    var h = H();
    if (h) { h.redraw(); h.refresh(true); }
    // Opened from Home (its card's ⋯, a card link): back to Home.
    var T = typeof window !== "undefined" ? window.MindFlockThread : null;
    if (T && T.back) T.back();
  }
  // Away to another screen of the page (a session): the stack's history
  // entry is left as a plain one, so Back from there comes Home.
  function leave(fn) {
    leaveInline();
    // A session, not Home, is where this goes.
    var T = typeof window !== "undefined" ? window.MindFlockThread : null;
    if (T && T.forget) T.forget();
    if (S.pushed) { try { history.replaceState(null, ""); } catch (e) {} S.pushed = false; }
    close(true);
    fn();
  }

  // ---- the reads -------------------------------------------------------------
  // Only the newest read counts: one that left before an answer must not
  // bring the answered card back.
  // F3: the server's list drops an answered card 1.3-3.3 s late. A card
  // answered anywhere (session.answered: this phone, the desktop, its
  // terminal) is kept off while the server still lists it, for
  // ANSWERED_HOLD_MS at most (Home's rule, mobile-home.js); a newer prompt
  // is a card with a new id and shows. Pure.
  function dropAnswered(body, answered, now) {
    for (var id in answered) if (now - answered[id] > ANSWERED_HOLD_MS) delete answered[id];
    if (!body || !Array.isArray(body.cards)) return body;
    var gone = 0, counts = {}, k;
    for (k in body.counts || {}) counts[k] = body.counts[k];
    var kept = body.cards.filter(function (c) {
      if (!c || !answered[c.id]) return true;
      gone += 1;
      if (counts[c.band] > 0) counts[c.band] -= 1;
      return false;
    });
    if (!gone) return body;
    var out = {};
    for (k in body) out[k] = body[k];
    out.cards = kept;
    if (body.counts) out.counts = counts;
    if (typeof body.count === "number") out.count = Math.max(0, body.count - gone);
    return out;
  }
  // An answer given anywhere to `title`'s ask: its waiting card off now,
  // then the list read at once (mobile.js, on session.answered).
  function answered(title) {
    var now = Date.now(), hit = false;
    cards().forEach(function (c) {
      if (c && c.band === "blocked" && sameSession(c, title)) { S.answered[c.id] = now; hit = true; }
    });
    if (hit && S.body) {
      settle(dropAnswered(S.body, S.answered, now), false);
      if (S.isOpen || S.inline) paint(true);
    }
    if (S.root || S.inline) read(true);
    return hit;
  }
  // The list, from Home's one shared read (mobile-home.js share: one read
  // for the phone, backoff when it fails); `force` for a read right after
  // something happened (an answer, a link) rather than the screen's clock.
  // Without Home (a page that loads the stack alone) its own read.
  function listened(body) {
    if (!body || !(S.root || S.inline)) return;
    settle(dropAnswered(body, S.answered, Date.now()), true);
    if (S.isOpen || S.inline) paint();
  }
  function read(force) {
    var h = H();
    if (h && h.share && h.listen) {
      h.listen(listened);
      h.share(force !== false);
      return;
    }
    var mine = ++S.seq;
    fetch("/api/decisions").then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (body) {
        // Home's card (inline) reads before the stack's screen is mounted.
        if (mine !== S.seq || !body || !(S.root || S.inline)) return;
        var h = H();
        if (h) h.take(body);
        settle(dropAnswered(body, S.answered, Date.now()), true);
        if (S.isOpen || S.inline) paint();
      });
  }
  // Whether this phone may only answer: its own row of the Paired phones
  // list (GET /api/mobile/phones, `this`) says can_type false.
  function readPhone() {
    if (S.phoneRead) return;
    S.phoneRead = true;
    fetch("/api/mobile/phones").then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (j) {
        var me = j && Array.isArray(j.phones) ? j.phones.filter(function (p) { return p && p.this; })[0] : null;
        var only = !!(me && me.can_type === false);
        if (only !== S.answerOnly) { S.answerOnly = only; if (S.isOpen) paint(true); }
      });
  }
  // A new list: keep the card on screen if it is still there; else the next
  // of its group, saying so when it was answered somewhere else. `fresh`:
  // the server's answer just now (a link's card missing from the Home's
  // older copy is not taken for answered).
  function settle(body, fresh) {
    var old = cards();
    S.body = body;
    var now = cards();
    if (S.want) {
      var want = S.want, hit = null;
      now.forEach(function (c) {
        if (hit) return;
        if ((want.id && c.id === want.id) || (want.session && sameSession(c, want.session))) hit = c;
      });
      if (!hit && !fresh) {
        if (!S.id || !now.some(function (c) { return c.id === S.id; })) S.id = now.length ? now[0].id : null;
        return;
      }
      S.want = null;
      if (hit) {
        if (S.linked && S.linked === want.id) S.linked = hit.id; // a session's name: its card
        S.id = hit.id;
        if (want.note) setTimeout(function () { var c = current(); if (c && c.id === hit.id) noteSheet(c); }, 0);
      } else {
        S.id = now.length ? now[0].id : null;
        S.say = { id: S.id, text: "That one was already answered, or what it asked changed." };
      }
      return;
    }
    if (S.id && now.some(function (c) { return c.id === S.id; })) return;
    var gone = S.id;
    S.id = gone ? nextAfter(old, now, gone) : (now.length ? now[0].id : null);
    // A card whose answer from this phone is still on its way (S.busy) was
    // answered here: the read just landed before the POST came back.
    if (gone && !S.mine[gone] && S.busy !== gone && S.id) S.say = { id: S.id, text: "The one before was answered somewhere else." };
    if (gone && S.sheet && S.sheet.id === gone) closeSheet(true);
  }

  // ---- paint -----------------------------------------------------------------
  // The card on top as an ask: the card without what only time moves (its
  // age, updated in place). Same id and same question: the same string, and
  // a list change does not draw it again: a press under way on its buttons
  // is never lost to a redraw (the iPhone walk: "10 need you" → "11" between
  // the card opening and the tap).
  function askSig(c) {
    if (!c) return "";
    var o = {};
    for (var k in c) if (Object.prototype.hasOwnProperty.call(c, k) && k !== "age_text") o[k] = c[k];
    return JSON.stringify(o);
  }
  // What the list moves on a card left on screen: its age, in place.
  function syncAge(root, c) {
    var age = root && root.querySelector ? root.querySelector(".v1s-age") : null;
    if (age && c && c.age_text) age.textContent = "\u00b7 " + str(c.age_text);
  }
  function notNowEl() {
    var next = el("button", "v1s-notnow", "Not now \u00b7 next card");
    next.type = "button";
    next.addEventListener("click", function () { go(1); });
    return next;
  }
  function paint(force) {
    // A finger is down: drawn after its press (mobile-press.js).
    if (W && W.MindFlockPress && W.MindFlockPress.hold("stack", function () { paint(force); })) return;
    if (!S.isOpen) { paintInline(force); return; }
    if (!S.root) return;
    if (S.els && S.els.backText) S.els.backText.nodeValue = " " + backWhere();
    var c = current();
    var f = c ? face(c, S.answerOnly) : null;
    S.shown = nextShowing(S.shown, guardCardFace(c), { id: c ? str(c.id) : "", acted: function (k) { return !!(S.mine[k] || S.passed[k]); } });
    holdButtons();
    S.els.of.textContent = c ? counter(S.body, c.id, S.walk, S.mine) : "";
    if (c) S.walk[c.id] = true;
    var sig = JSON.stringify([askSig(c), S.answerOnly, S.busy, S.confirm, S.fold, S.say, S.diff && [S.diff.title, S.diff.err, S.diff.files && S.diff.files.length, S.diff.file], c && nameOf(c)]);
    if (sig === S.sig && !force) {
      // The same ask: the card and its buttons stay; the age and "Not now"
      // (which counts the list) change in place.
      if (!c) return;
      syncAge(S.els.cardBox, c);
      var nn = S.els.cardBox.querySelector(".v1s-notnow"), want = showsNotNow(f, cards().length);
      if (want && !nn) S.els.cardBox.appendChild(notNowEl());
      else if (nn) nn.hidden = !want;
      return;
    }
    S.sig = sig;
    var box = S.els.cardBox, btns = S.els.btns;
    box.textContent = "";
    btns.textContent = "";
    if (!c) {
      var empty = el("div", "v1s-empty");
      empty.appendChild(el("h2", "", "Nothing needs you."));
      empty.appendChild(el("p", "", "Your agents are working."));
      box.appendChild(empty);
      btns.hidden = true;
      return;
    }
    btns.hidden = false;
    box.appendChild(cardEl(c, f));
    if (showsNotNow(f, cards().length)) box.appendChild(notNowEl());
    thumbs(btns, c, f);
  }

  function cardEl(c, f) {
    var card = el("article", "v1s-card");
    card.setAttribute("data-card", str(c.id));
    card.setAttribute("data-kind", f.kind);
    // The head: the agent's logo · the session · when. Nothing else.
    var head = el("div", "v1s-head");
    var s = c.session || null;
    var h = H();
    if (s && h) head.appendChild(h.agentLogo(s.agent_logo, s.agent || s.title, 18));
    else head.appendChild(icon(str(c.glyph) || "k-question", 18));
    head.appendChild(el("b", "v1s-who", nameOf(c)));
    if (c.age_text) head.appendChild(el("span", "v1s-age", "\u00b7 " + str(c.age_text)));
    head.appendChild(el("span", "v1s-grow"));
    if (f.extras.length) {
      var more = el("button", "v1s-more");
      more.type = "button";
      more.setAttribute("aria-label", "More for " + nameOf(c));
      more.appendChild(icon("more", 18));
      more.addEventListener("click", function () { extrasSheet(c); });
      head.appendChild(more);
    }
    card.appendChild(head);
    // The project its session serves (w152): name, which point, what waits.
    var pl = projectWords(c.project);
    // The finish line's own project, with no point: the head names it.
    if (pl && !(c.kind === "finish_line" && !pl.point)) {
      var pb = el("div", "v1s-project");
      var top = el("span", "v1s-project-top");
      top.appendChild(el("b", "", pl.name));
      if (pl.point) top.appendChild(document.createTextNode(" \u00b7 " + pl.point));
      pb.appendChild(top);
      card.appendChild(pb);
    }
    var abm = abModel(c);
    // Each fact once (answerBlock.ts headWords): the block's box shows the
    // command, so the headline does not.
    card.appendChild(el("h2", "v1s-hl", abm ? abHeadWords(headline(c), abm) : saidHead(c)));
    // The card's paragraph (the server's story, the same on the desktop):
    // what it was asked, what it did or wants and why, what Yes and No do.
    if (str(c.story).trim()) card.appendChild(el("p", "v1s-story", str(c.story).trim()));
    if (abm) card.appendChild(abEl(c, abm));
    // A plan waiting for a go: the plan itself, on the card.
    if (c.kind === "plan" && c.plan && !(abm && abm.what && abm.what.plan)) card.appendChild(planEl(c.plan, c.session && c.session.title ? function () { openSession(c); } : null));
    var raw = saidRaw(c);
    var lookText = abm || raw ? "" : lookAtText(c);
    var url = c.look_at ? safeUrl(c.look_at.open_url) : "";
    if (lookText || url) {
      var look = el("div", "v1s-look");
      look.appendChild(icon("k-review", 16));
      if (lookText) look.appendChild(el("span", "", lookLabel(c) + lookText));
      if (url) {
        var a = el("a", "v1s-open", "Open ");
        a.href = url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.appendChild(icon("external", 12));
        look.appendChild(a);
      }
      card.appendChild(look);
    }
    // A live check (wave 1.28): what was checked, step by step, and what the
    // agent saw; Yes "It works" and No "Something's wrong..." are the card's.
    if (c.kind === "live_check" && c.live_check) card.appendChild(liveCheckEl(c.live_check));
    var fin = finishLine(c);
    if (fin) {
      var ol = el("ol", "v1s-finish");
      fin.statements.forEach(function (s) {
        var li = el("li", "v1s-finish-item", str(s.text));
        var kinds = Array.isArray(s.proof_kinds) ? s.proof_kinds : [];
        if (kinds.length) li.appendChild(el("span", "v1s-finish-proof", "Proof: " + proofWords(kinds)));
        ol.appendChild(li);
      });
      card.appendChild(ol);
    }
    var unchecked = uncheckedLine(c.review);
    if (unchecked) card.appendChild(el("p", "v1s-unchecked", unchecked));
    var chk = checksLine(c.review), ov = overlapLine(c.review);
    if (chk || ov) {
      var rv = el("div", "v1s-review");
      if (chk) {
        var cl = el("span", chk.bad ? "v1s-bad" : "");
        cl.appendChild(icon(chk.bad ? "x" : "check", 14));
        cl.appendChild(document.createTextNode(" " + chk.text));
        rv.appendChild(cl);
      }
      if (ov) {
        var ol = el("span", "v1s-warn");
        ol.appendChild(icon("merge", 14));
        ol.appendChild(document.createTextNode(" " + ov));
        rv.appendChild(ol);
      }
      card.appendChild(rv);
    }
    // A card to check with no failed check keeps how far Yes goes in its
    // shut Details, as the desktop does (w152): the Yes already says it.
    var tucked = !!c.review && !(Array.isArray(c.review.checks) && c.review.checks.some(function (k) { return k && k.passed === false; }));
    var hasDetails = (Array.isArray(c.folds) ? c.folds : []).some(function (fd) { return fd && fd.id === "details"; });
    var fl = farLine(c, S.answerOnly);
    var farEl = null;
    if (fl) {
      var far = el("p", "v1s-far");
      // The desktop's FarChip FAR_LEAD.
      far.appendChild(document.createTextNode("After Yes: "));
      if (fl.pick) {
        var chip = el("button", "v1s-far-chip", fl.words);
        chip.type = "button";
        chip.disabled = !!S.busy;
        chip.setAttribute("aria-label", "After Yes: " + fl.words + ". Change it for this card");
        chip.appendChild(icon("chev-d", 12));
        chip.addEventListener("click", function () { farSheet(c); });
        far.appendChild(chip);
      } else {
        far.appendChild(el("b", "", fl.words));
      }
      if (fl.rule) far.appendChild(el("span", "v1s-far-rule", " \u00b7 " + fl.rule));
      farEl = far;
    }
    if (farEl && (!tucked || !hasDetails)) card.appendChild(farEl);
    var folds = Array.isArray(c.folds) ? c.folds : [];
    // A question answered here: Details (repo, branch, route) helps nobody
    // decide, so it is not offered (w152, the desktop's too).
    if (abm && abm.shape === "question") folds = folds.filter(function (fd) { return fd && fd.id !== "details"; });
    if (raw) folds = [{ id: "said", title: "What it said", body: raw }].concat(folds);
    if (folds.length) {
      var row = el("div", "v1s-folds");
      folds.forEach(function (fd) {
        var b = el("button", "v1s-fold");
        b.type = "button";
        var on = S.fold === fd.id;
        b.setAttribute("aria-expanded", on ? "true" : "false");
        b.appendChild(icon(on ? "chev-d" : "chev-r", 12));
        b.appendChild(document.createTextNode(" " + str(fd.title)));
        // "0✓ 0✗": nothing ran, which "Not checked yet" already says.
        if (fd.counts && !(unchecked && /^0\D+0\D*$/.test(str(fd.counts).trim()))) b.appendChild(el("span", "v1s-counts", str(fd.counts)));
        b.addEventListener("click", function () {
          S.fold = on ? "" : fd.id;
          if (S.fold === "files") readDiff(c);
          paint(true);
        });
        row.appendChild(b);
      });
      card.appendChild(row);
      var open = folds.filter(function (fd) { return fd.id === S.fold; })[0];
      if (open) card.appendChild(foldBody(c, open));
      if (open && open.id === "details" && farEl && tucked) card.appendChild(farEl);
    }
    if (f.quiet.length) {
      var q = el("div", "v1s-quiet");
      f.quiet.forEach(function (x) {
        var b = el("button", "v1s-qbtn", str(x.label));
        b.type = "button";
        b.disabled = !!S.busy;
        b.addEventListener("click", function () { press(c, x.op, str(x.label)); });
        q.appendChild(b);
      });
      card.appendChild(q);
    }
    if (f.why && !(abSheet(abm) && S.hooks.ask)) card.appendChild(el("p", "v1s-why", f.why));
    if (f.computer) card.appendChild(el("p", "v1s-computer", f.computer));
    // What happens if nobody answers (w150), the server's sentence as is.
    var ifno = ifNoWords(str(c.if_no_answer && c.if_no_answer.text), c.project);
    if (ifno) {
      var np = el("p", "v1s-if-no");
      np.appendChild(el("b", "", "If you don't answer:"));
      np.appendChild(document.createTextNode(" " + ifno));
      card.appendChild(np);
    }
    card.appendChild(el("p", "v1s-hint", hint(f)));
    if (S.say && S.say.id === c.id && S.say.text) {
      var say = el("p", "v1s-say", S.say.text);
      say.setAttribute("role", "status");
      card.appendChild(say);
    }
    var stamp = el("div", "v1s-stamp");
    stamp.setAttribute("aria-hidden", "true");
    card.appendChild(stamp);
    return card;
  }

  // An open fold: its lines; Files lists the changed files and a file opens
  // its diff in place.
  function foldBody(c, fd) {
    var body = el("div", "v1s-foldbody");
    // The exact text that would run: whole, as text, in a box that scrolls
    // inside the card (never the page sideways).
    if (fd.exact) {
      var pre = el("pre", "v1s-exact", str(fd.body));
      pre.tabIndex = 0;
      pre.setAttribute("aria-label", str(fd.title));
      body.appendChild(pre);
      return body;
    }
    if (fd.id !== "files") { body.appendChild(el("div", "v1s-lines", str(fd.body))); return body; }
    var d = S.diff && S.diff.card === c.id ? S.diff : null;
    var listed = c.review && Array.isArray(c.review.files) && c.review.files.length ? c.review.files : null;
    var files = listed || (d && d.files) || [];
    if (!files.length) {
      body.appendChild(el("div", "v1s-lines", d && d.err ? d.err : d && d.files ? "No changes yet." : str(fd.body) || "Reading the files\u2026"));
      return body;
    }
    files.forEach(function (fl) {
      var b = el("button", "v1s-file");
      b.type = "button";
      b.appendChild(el("span", "v1s-path", str(fl.path)));
      b.appendChild(el("span", "v1s-pm", "+" + (Number(fl.added) || 0) + " \u2212" + (Number(fl.removed) || 0)));
      var on = d && d.file === fl.path;
      b.setAttribute("aria-expanded", on ? "true" : "false");
      b.addEventListener("click", function () {
        readDiff(c, function () { S.diff.file = on ? "" : str(fl.path); paint(true); });
      });
      body.appendChild(b);
      if (on) {
        var part = (d.files || []).filter(function (x) { return x.path === fl.path; })[0];
        var pre = el("pre", "v1s-diff");
        if (!part) pre.textContent = d.err || "This file's diff is not here.";
        else part.lines.slice(0, DIFF_LINES).forEach(function (ln) {
          var k = ln.charAt(0);
          pre.appendChild(el("span", k === "+" ? "v1s-add" : k === "-" ? "v1s-del" : k === "@" ? "v1s-hunk" : "", ln + "\n"));
        });
        body.appendChild(pre);
      }
    });
    // Under the files, once they are open: the session's whole diff, as on
    // the desktop's Diff tab (mobile.js's diff hook). Nothing on the card's
    // face: the fold is where its changes are judged.
    var title = c.session && c.session.title ? str(c.session.title) : "";
    if (title && typeof S.hooks.diff === "function") {
      var all = el("button", "v1s-file v1s-file-all");
      all.type = "button";
      all.style.minHeight = "44px";
      all.appendChild(el("span", "v1s-grow", "All changes, as on the desktop's Diff tab"));
      all.appendChild(icon("chev-r", 14));
      all.addEventListener("click", function () { S.hooks.diff(title); });
      body.appendChild(all);
    }
    return body;
  }
  function readDiff(c, then) {
    var title = c.session && c.session.title ? str(c.session.title) : "";
    if (S.diff && S.diff.card === c.id && (S.diff.files || S.diff.err)) { if (then) then(); return; }
    S.diff = { card: c.id, title: title, files: null, err: "", file: "" };
    if (!title) { S.diff.err = "No session to read a diff from."; if (then) then(); return; }
    fetch("/api/instances/" + encodeURIComponent(title) + "/diff")
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (j) {
        if (!S.diff || S.diff.card !== c.id) return;
        if (!j || j.error) S.diff.err = "Couldn't read the diff here. Open it on your computer.";
        else S.diff.files = parseDiff(j.content);
        if (then) then(); else paint(true);
      });
  }

  // A choice's answers as buttons: each with its one-line explanation when
  // the prompt has one, and all drawn alike, none filled or ticked before
  // it is pressed (newcomer judge 5, finding 10; the desktop's choice rows).
  function answerRows(f) {
    return f.rows.map(function (o) {
      return { cls: "v1s-answer", glyph: "", label: str(o.label), effect: str(o.desc) };
    });
  }

  // The two thumb buttons (No left, Yes right), or a choice's answers.
  // ---- the one answer block (w138: backend core/answer_block.py) ------------
  // Every answer the terminal offers, in its order, with its number, its full
  // words and what it allows; a permission and a question told apart at a
  // glance; the command, or the file's change, whole. The desktop's
  // AnswerBlock draws the same model.
  var AB_SHAPES = { permission: 1, edit: 1, plan: 1, trust: 1, question: 1 };
  function abModel(c) {
    var m = c && c.answer;
    if (!m || !AB_SHAPES[m.shape] || !Array.isArray(m.answers) || !m.answers.length) return null;
    return m;
  }
  /** Several steps, or boxes to tick: answered in the phone's question sheet
   * (mobile.js askRenderSelect), never "in the session". */
  function abSheet(m) {
    return !!m && m.shape === "question" && (!!m.multi || !!(m.steps && m.steps.of > 1));
  }
  /** Each answer row's card op (the same ops the card serves, so the phone's
   * answer-only rules hold): "" = not answered from this card. */
  function abOps(c, f, m) {
    var allowed = {}, byKey = {};
    if (f.yes) allowed[str(f.yes.op)] = 1;
    if (f.no) allowed[str(f.no.op)] = 1;
    f.extras.concat(f.rows).forEach(function (x) {
      allowed[str(x.op)] = 1;
      if (x.key != null && /^start_/.test(str(x.op))) byKey[str(x.key)] = str(x.op);
    });
    var pick = 0, yesUsed = false;
    return m.answers.map(function (a) {
      var op = "";
      if (byKey[str(a.key)]) op = byKey[str(a.key)];
      else if (a.kind === "always" && m.shape !== "plan") op = "allow_always";
      else if (a.kind === "no") op = "no";
      else if (a.kind === "choice") op = "pick_" + (++pick);
      else if ((a.kind === "yes" || a.kind === "always") && !yesUsed) { op = "yes"; yesUsed = true; }
      return allowed[op] ? op : "";
    });
  }
  function abDiff(c, host) {
    var t = c.session && c.session.title;
    if (!t) return;
    var have = S.abChange[str(c.id)];
    function draw(ch) {
      host.textContent = "";
      if (!ch || !Array.isArray(ch.hunks) || !ch.hunks.length) { host.hidden = true; return; }
      host.hidden = false;
      ch.hunks.forEach(function (h) {
        host.appendChild(el("div", "v1s-ab-at", "line " + str(h.new_start)));
        (h.lines || []).forEach(function (l) {
          l = str(l);
          var tone = l.charAt(0) === "+" ? "add" : l.charAt(0) === "-" ? "del" : "same";
          host.appendChild(el("div", "v1s-ab-dl v1s-ab-dl-" + tone, (tone === "same" ? "  " : l.charAt(0) + " ") + (l.slice(1) || " ")));
        });
      });
    }
    if (have !== undefined) return draw(have);
    host.appendChild(el("div", "v1s-ab-at", "Reading the change\u2026"));
    fetch("/api/instances/" + encodeURIComponent(t) + "/pending-change")
      .then(function (r) { return r.status === 200 ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (ch) { S.abChange[str(c.id)] = ch; draw(ch); });
  }
  // The headline without the command the block shows (answerBlock.ts
  // headWords): "Wants to run a command: uv add redis" -> "Wants to run a
  // command".
  function abHeadWords(hl, m) {
    // A question in steps says how many it asks (each step's question is
    // the block's title); a question alone is the headline itself (w152).
    if (m && m.shape === "question" && m.steps) return m.steps.of > 1 ? "Has " + m.steps.of + " questions for you" : "Has a question for you";
    var cmd = str(m && m.what && m.what.command);
    var i = hl.indexOf(": ");
    if (!cmd || i < 0) return hl;
    var tail = hl.slice(i + 2).replace(/\u2026$/, "");
    return tail && cmd.indexOf(tail) === 0 ? hl.slice(0, i) : hl;
  }
  // The block's why and risk, each only when the card's paragraph does not
  // say it already (answerBlock.ts metaShown).
  var AB_STOP = "a an and as at by for from in into it its of on or the to with this that add adds use run runs make install installs dependency dependencies package packages command file files project new need needs so can".split(" ");
  function abStems(x) {
    var out = {};
    str(x).toLowerCase().replace(/[^a-z0-9]+/g, " ").split(" ").forEach(function (w) {
      if (w && AB_STOP.indexOf(w) < 0) out[w.slice(0, 4)] = 1;
    });
    return out;
  }
  function abMetaShown(m, said) {
    var flat = function (x) { return str(x).toLowerCase().replace(/\s+/g, " ").trim(); };
    var risk = m.risk && said && flat(said).indexOf(flat(m.risk)) >= 0 ? "" : str(m.risk);
    var why = str(m.why);
    if (why && said) {
      var mine = Object.keys(abStems(why)), theirs = abStems(said);
      var shared = mine.filter(function (w) { return theirs[w]; }).length;
      if (mine.length && shared * 3 >= mine.length * 2) why = "";
    }
    return { why: why, risk: risk };
  }
  // "Yes in all 3" and whom it runs in, when other sessions ask the very
  // same command (the server's answer.also); null when only this one asks.
  function abAlso(c, m) {
    if (!m || m.shape !== "permission" || !Array.isArray(m.also) || !m.also.length) return null;
    var names = [nameOf(c)].concat(m.also.map(function (o) { return str(o.title); }));
    var list = names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
    return { label: "Yes in all " + names.length, says: "Runs it once in each: " + list + "." };
  }
  function abEl(c, m) {
    var q = m.shape === "question";
    var box = el("section", "v1s-ab " + (q ? "v1s-ab-q" : "v1s-ab-ask"));
    var head = el("div", "v1s-ab-head");
    // A permission's mark; a question is its own title (no lone "?").
    if (!q) head.appendChild(el("span", "v1s-ab-kind", "!"));
    // Said once (answerBlock.ts stepTitle): a question's headline is it,
    // except on a later step, whose question is new.
    var norm = function (x) { return str(x).trim().replace(/[\s.?!\u2026:]+$/, "").toLowerCase(); };
    // A question alone is the card's headline (abHeadWords): the block says
    // it only in steps, or when the headline says something else.
    var titled = (q && !!m.steps) || norm(m.title) !== norm(headline(c));
    if (titled) head.appendChild(el("b", "v1s-ab-title", str(m.title)));
    var st = m.steps && m.steps.of > 1 && !m.steps.review ? str(m.steps.at) + " of " + str(m.steps.of) : "";
    if (st) head.appendChild(el("span", "v1s-ab-step", st));
    if (titled || st || !q) box.appendChild(head);
    // A question for the sheet: its choices, ticked or not, so the card says
    // what it asks before the sheet opens.
    if (abSheet(m)) {
      var ul = el("ul", "v1s-ab-choices");
      m.answers.forEach(function (a) {
        if (a.kind === "chat" || a.kind === "text") return;
        var li = el("li", a.checked ? "v1s-ab-on" : "", (m.multi ? (a.checked ? "\u2611 " : "\u2610 ") : str(a.n) + ". ") + str(a.label));
        if (a.pick) li.appendChild(el("span", "v1s-pick", "the agent's pick"));
        if (a.says) li.appendChild(document.createTextNode(" \u2014 " + str(a.says)));
        ul.appendChild(li);
      });
      box.appendChild(ul);
    }
    var w = m.what || {};
    if (w.command) box.appendChild(el("pre", "v1s-ab-cmd", "$ " + str(w.command)));
    if (w.tool) {
      box.appendChild(el("b", "v1s-ab-tool", str(w.tool)));
      if (w.detail) box.appendChild(el("p", "v1s-ab-detail", str(w.detail)));
    } else if (!w.command && w.detail) box.appendChild(el("p", "v1s-ab-detail", str(w.detail)));
    if (w.file) {
      box.appendChild(el("div", "v1s-ab-file", (w.created ? "New file " : "") + str(w.file)));
      var diff = el("div", "v1s-ab-diff");
      box.appendChild(diff);
      abDiff(c, diff);
    }
    if (w.folder) box.appendChild(el("div", "v1s-ab-file", str(w.folder)));
    // The plan formatted, in its own scrolling box (planEl): the card's
    // read of it when it has one, else the block's text.
    if (w.plan) box.appendChild(planEl(c.plan && c.plan.found ? c.plan : { found: true, text: str(w.plan) }, c.session && c.session.title ? function () { openSession(c); } : null));
    var meta = [];
    var shown = abMetaShown(m, str(c.story));
    if (shown.why) meta.push(["", "It says why: " + shown.why + "."]);
    // Where (answerBlock.ts whereWords): a command runs there, an edit or a
    // plan works there; a question or a folder to trust says none.
    if (m.where && m.shape === "permission") meta.push(["", "Runs in " + str(m.where)]);
    else if (m.where && (m.shape === "edit" || m.shape === "plan")) meta.push(["", "In " + str(m.where)]);
    if (shown.risk) meta.push(["v1s-ab-risk", shown.risk]);
    if (meta.length) {
      var mp = el("p", "v1s-ab-meta");
      meta.forEach(function (x) { mp.appendChild(el("span", x[0], x[1])); });
      box.appendChild(mp);
    }
    var t = c.session && c.session.title;
    if (t) {
      var said = S.abSaid[str(c.id)];
      var tog = el("button", "v1s-ab-link", said !== undefined ? "Hide what it said" : "What it said before it asked");
      tog.type = "button";
      tog.addEventListener("click", function () {
        if (S.abSaid[str(c.id)] !== undefined) { delete S.abSaid[str(c.id)]; paint(true); return; }
        S.abSaid[str(c.id)] = null;
        paint(true);
        fetch("/api/instances/" + encodeURIComponent(t) + "/output?view=last_reply")
          .then(function (r) { return r.ok ? r.json() : {}; })
          .catch(function () { return {}; })
          .then(function (j) { if (S.abSaid[str(c.id)] !== undefined) { S.abSaid[str(c.id)] = str(j && j.text).trim(); paint(true); } });
      });
      box.appendChild(tog);
      if (said !== undefined) box.appendChild(el("div", "v1s-ab-said", said === null ? "Reading\u2026" : said || "It left no message before this."));
    }
    return box;
  }

  function thumbs(btns, c, f) {
    function btn(cls, glyph, label, effect, fn) {
      var b = el("button", "v1s-btn " + cls);
      b.type = "button";
      b.disabled = !!S.busy;
      if (glyph) b.appendChild(icon(glyph, 16));
      b.appendChild(el("b", "", label));
      if (effect) b.appendChild(el("span", "v1s-eff", effect));
      b.addEventListener("click", fn);
      btns.appendChild(b);
      return b;
    }
    btns.className = "v1s-btns";
    var abm = abModel(c);
    if (abSheet(abm) && c.session && c.session.title && S.hooks.ask) {
      btns.classList.add("v1s-rows", "v1s-ab-rows");
      btn("v1s-answer v1s-yes", "", "Answer here", abm.multi ? "Tick the boxes, then Next or Submit" : "Pick, then the next question", function () {
        if (!askSheet(c.session.title)) openSession(c);
      });
      return;
    }
    if (f.reply && c.session && c.session.title) {
      btns.classList.add("v1s-rows", "v1s-ab-rows");
      btn("v1s-answer v1s-yes", "", "Answer\u2026", "Type your answer; it goes to the agent", function () {
        if (!(S.hooks.ask && askSheet(c.session.title))) openSession(c);
      });
      return;
    }
    var abo = abm && !abSheet(abm) ? abOps(c, f, abm) : [];
    if (abm && abo.some(Boolean)) {
      btns.classList.add("v1s-rows", "v1s-ab-rows");
      var sheet = c.session && c.session.title && S.hooks.ask ? function () { if (!askSheet(c.session.title)) openSession(c); } : null;
      abm.answers.forEach(function (a, i) {
        var op = abo[i];
        // "Type something else" and "Chat about this": the question sheet,
        // where the field and the chat row live.
        if (!op && sheet && (a.field === "text" || a.kind === "chat")) {
          btn("v1s-answer v1s-ab-row v1s-ab-" + str(a.kind), "", str(a.n) + ". " + str(a.label), str(a.says) || "Type your own answer", sheet).setAttribute("data-key", str(a.n));
          return;
        }
        if (!op) return;
        var b = btn("v1s-answer v1s-ab-row v1s-ab-" + str(a.kind), "", str(a.n) + ". " + str(a.label), str(a.says), function () {
          if (a.field === "why" && f.note) noteSheet(c); else press(c, op, str(a.label));
        });
        b.setAttribute("data-key", str(a.n));
        // The agent's own pick, marked beside its words (w152).
        if (a.pick) {
          for (var k = 0; k < b.childNodes.length; k++) {
            if (b.childNodes[k].tagName === "B") { b.childNodes[k].appendChild(el("span", "v1s-pick", "the agent's pick")); break; }
          }
        }
      });
      // The same command asked by other sessions: Yes in each, named
      // (answerBlock.ts alsoWords), as on the desktop.
      var all = abAlso(c, abm);
      if (all && f.yes) {
        btn("v1s-answer v1s-ab-all", "", all.label, all.says, function () {
          if (S.busy) return;
          abm.also.forEach(function (o) {
            fetch("/api/decisions/" + encodeURIComponent(str(o.id)) + "/yes", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).catch(function () {});
          });
          press(c, f.yes.op, all.label);
        });
      }
      return;
    }
    if (f.production) {
      btns.classList.add("v1s-rows");
      btn("v1s-answer", "", "Not now", "Merged is done for now; ask again from Settings", function () {
        if (f.production.later) press(c, f.production.later, "Not now"); else putProduction(c, { slug: f.production.slug, kind: "later" }, "Not now");
      });
      btn("v1s-answer", "x", "Nothing to deploy", "Merged is done for this project", function () {
        if (f.production.no) press(c, f.production.no, "Nothing to deploy"); else putProduction(c, { slug: f.production.slug, kind: "nothing" }, "Nothing to deploy");
      });
      btn("v1s-answer v1s-yes", "check", "It runs here...", "Say where it runs and how to tell a deploy is finished", function () { productionSheet(c, f.production); });
      return;
    }
    if (f.rows.length) {
      btns.classList.add("v1s-rows");
      answerRows(f).forEach(function (r, i) {
        var o = f.rows[i];
        btn(r.cls, r.glyph, r.label, r.effect, function () { press(c, o.op, str(o.label)); });
      });
      if (f.more && c.session && c.session.title) btn("", "more", "More\u2026", "Every answer, in the session", function () { openSession(c); });
      return;
    }
    if (f.no) {
      btn("v1s-no", f.note ? "send-back" : "x", str(f.no.label), str(f.no.effect), function () {
        if (f.note) noteSheet(c); else press(c, f.no.op, str(f.no.label));
      });
    }
    // Beside Yes, where the No would be: quiet, no glyph, no cross.
    f.beside.forEach(function (x) {
      btn("v1s-beside", "", str(x.label), str(x.why || x.effect), function () { press(c, x.op, str(x.label)); });
    });
    if (f.yes) {
      var y = btn("v1s-yes" + (f.careful ? " v1s-anyway" : "") + (S.confirm === c.id ? " v1s-confirm" : ""),
        f.outward ? "push" : "check", str(f.yes.label), str(f.yes.effect), function () { press(c, f.yes.op, str(f.yes.label)); });
      if (f.outward) y.setAttribute("aria-description", "Sends work out of this computer");
      if (f.yesNote && !S.answerOnly) {
        var wn = el("button", "v1s-with-note", word(str(f.yes.label)) + " with a note...");
        wn.type = "button";
        wn.disabled = !!S.busy;
        wn.addEventListener("click", function () { noteSheet(c, "", "yes"); });
        btns.appendChild(wn);
      }
    }
    if (!f.no && !f.yes && !f.beside.length && c.session && c.session.title) {
      btn("", "chev-r", "Open session", "Answer it there", function () { openSession(c); });
    }
    if (btns.childNodes.length === 1) btns.classList.add("v1s-one");
    btns.hidden = !btns.childNodes.length;
  }

  // ---- moving between cards ---------------------------------------------------
  function go(delta) {
    var cs = cards();
    if (!cs.length) return;
    var at = 0;
    for (var i = 0; i < cs.length; i++) if (cs[i].id === S.id) { at = i; break; }
    if (S.id) S.passed[S.id] = true;
    S.id = cs[(at + delta + cs.length) % cs.length].id;
    S.confirm = ""; S.fold = ""; S.say = null;
    paint(true);
    if (S.els) S.els.scroll.scrollTop = 0;
  }
  function openSession(c) {
    var t = c && c.session ? str(c.session.title) : "";
    if (t) leave(function () { hook("open")(t); });
  }

  // The plan, as elements (text only, never markup): a box that scrolls
  // inside the card, "Show all N lines", and one line on where it came from;
  // a plan it could not read says so, with Open the session. `onOpen`
  // opens the session (null: no button).
  function planEl(plan, onOpen, cls) {
    var box = el("section", (cls || "v1s-plan"));
    box.setAttribute("aria-label", "The plan");
    var note = planNote(plan);
    if (!plan || !plan.found) {
      box.className += " v1s-plan-missing";
      box.appendChild(el("p", "", note));
      if (onOpen) {
        var ob = el("button", "v1s-plan-open", "Open the session");
        ob.type = "button";
        ob.addEventListener("click", onOpen);
        box.appendChild(ob);
      }
      return box;
    }
    var body = el("div", "v1s-plan-body");
    planBlocks(plan.text).forEach(function (b) {
      var row;
      if (b.kind === "gap") { body.appendChild(el("div", "v1s-plan-gap")); return; }
      if (b.kind === "code") { row = el("pre", "v1s-plan-code"); row.appendChild(el("code", "", b.text)); body.appendChild(row); return; }
      row = el("div", b.kind === "h" ? "v1s-plan-h v1s-plan-h" + Math.min(3, b.level) : b.kind === "li" ? "v1s-plan-li" : "v1s-plan-p");
      if (b.kind === "h") { row.setAttribute("role", "heading"); row.setAttribute("aria-level", String(Math.min(6, b.level + 2))); }
      var text = row;
      if (b.kind === "li") {
        row.style.paddingLeft = (b.depth * 14) + "px";
        row.appendChild(el("span", "v1s-plan-mark", b.mark));
        text = el("span", "");
        row.appendChild(text);
      }
      planSpans(b.text).forEach(function (sp) { text.appendChild(el(sp.kind === "code" ? "code" : sp.kind === "b" ? "b" : "span", "", sp.text)); });
      body.appendChild(row);
    });
    box.appendChild(body);
    var lines = str(plan.text).split("\n").length;
    var long = lines > PLAN_FOLD_LINES;
    if (long || note) {
      var foot = el("div", "v1s-plan-foot");
      if (note) foot.appendChild(el("span", "v1s-plan-note", note));
      if (long) {
        var all = el("button", "v1s-plan-all", "Show all " + lines + " lines");
        all.type = "button";
        all.setAttribute("aria-expanded", "false");
        all.addEventListener("click", function () {
          var on = box.getAttribute("data-all") !== "true";
          box.setAttribute("data-all", on ? "true" : "false");
          all.setAttribute("aria-expanded", on ? "true" : "false");
          all.textContent = on ? "Show less" : "Show all " + lines + " lines";
        });
        foot.appendChild(all);
      }
      box.appendChild(foot);
    }
    return box;
  }

  // ---- one card under an entry of Home's thread ----------------------------------
  // inline(host, session, onLeave): the card of that session drawn into
  // host, with its answer block and buttons, answered by press() here, under
  // the same guard; inline(null) lets it go. onLeave: called before anything
  // here takes the person away from Home (a sheet, the session, a view).
  function inline(host, session, onLeave) {
    if (!host) { S.inline = null; return; }
    // The same card again: what it asks may have changed; read it again.
    if (S.inline && S.inline.host === host && S.inline.session === str(session)) { paintInline(true); read(); return; }
    S.inline = { host: host, session: str(session), onLeave: onLeave || null, btns: null, said: "", sig: "" };
    var h = H();
    if (h && h.decisions() && !S.body) S.body = h.decisions();
    paintInline(true);
    read();
    readPhone();
  }
  // The phone's question sheet (mobile.js askOpenFor), from Home first.
  function askSheet(t) {
    leaveInline();
    return S.hooks.ask(t);
  }
  function leaveInline() {
    var I = S.inline;
    if (I && !S.isOpen && I.onLeave) I.onLeave();
  }
  function inlineCard() {
    var I = S.inline, hit = null;
    if (!I) return null;
    cards().forEach(function (c) { if (!hit && sameSession(c, I.session)) hit = c; });
    return hit;
  }
  function paintInline(force) {
    if (W && W.MindFlockPress && W.MindFlockPress.hold("stack-inline", function () { paintInline(force); })) return;
    var I = S.inline;
    if (!I || !I.host) return;
    var c = inlineCard();
    var f = c ? face(c, S.answerOnly) : null;
    S.shown = nextShowing(S.shown, guardCardFace(c), { id: c ? str(c.id) : "", acted: function (k) { return !!(S.mine[k] || S.passed[k]); } });
    var sig = JSON.stringify([askSig(c), S.answerOnly, S.busy, S.say, I.said, !!S.body, c && nameOf(c)]);
    if (sig === I.sig && !force) { syncAge(I.host, c); holdButtons(); return; }
    I.sig = sig;
    I.host.textContent = "";
    I.btns = null;
    if (!c) {
      I.host.appendChild(el("p", "v1s-say", I.said || (S.body ? "Nothing to answer here now." : "Reading what it asks\u2026")));
      return;
    }
    I.host.appendChild(cardEl(c, f));
    var btns = el("div", "v1s-btns");
    thumbs(btns, c, f);
    I.host.appendChild(btns);
    I.btns = btns;
    holdButtons();
  }

  // ---- answering --------------------------------------------------------------
  // The buttons dim for the guard's half second after the card shown
  // appeared or became another question (the desktop's [data-not-yet]).
  function holdButtons() {
    var b = S.isOpen ? S.els && S.els.btns : S.inline && S.inline.btns;
    if (!b) return;
    var left = S.shown.face ? ANSWER_GUARD_MS - (Date.now() - S.shown.at) : 0;
    clearTimeout(S.holdTimer);
    if (left <= 0) { b.removeAttribute("data-not-yet"); return; }
    b.setAttribute("data-not-yet", "");
    S.holdTimer = setTimeout(function () { b.removeAttribute("data-not-yet"); }, left);
  }
  // Whether a press on `c` lands inside the guard: then nothing is sent, and
  // when `c` replaced a card not answered here the card says CHANGED_NOW
  // for CHANGED_SIGN_MS. A press for a card that is not the one shown is
  // refused the same way.
  function guardRefuses(c) {
    var v = S.shown.face && S.shown.id === str(c.id) ? pressVerdict(S.shown) : "changed";
    if (v === "take") return false;
    if (v === "changed") {
      buzz("warning");
      var said = { id: c.id, text: CHANGED_NOW };
      S.say = said;
      setTimeout(function () { if (S.say === said) { S.say = null; paint(true); } }, CHANGED_SIGN_MS);
    }
    paint(true);
    return true;
  }
  // One of the card's ops: POST /api/decisions/<id>/<op> {note?}. A Yes is
  // never queued: with no answer from the computer nothing is sent.
  function press(c, op, label, note) {
    if (!c || S.busy) return;
    op = str(op);
    if (op === "open") { openSession(c); return; }
    // The finish line's No opens it on the page to change it: no answer.
    var fin = op === "no" ? finishLine(c) : null;
    if (fin) { if (typeof location !== "undefined") location.assign("/" + fin.hash); return; }
    // Words the person wrote (a No's reason) took longer than the guard.
    if (!note && guardRefuses(c)) return;
    S.busy = c.id;
    S.say = null;
    paint(true);
    var body = seenBody(c, op);
    if (note) body.note = note;
    // The list as it was at the press: a read that lands while the answer is
    // on its way may drop this card, and then the next of its group can no
    // longer be found from the list alone (SPEC §6.3).
    var before = cards();
    var init = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    fetch("/api/decisions/" + encodeURIComponent(str(c.id)) + "/" + encodeURIComponent(op), init)
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j || {} }; }); })
      .catch(function () { return { status: 0, j: {} }; })
      .then(function (res) {
        S.busy = "";
        var j = res.j;
        if (res.status >= 200 && res.status < 300 && j.ok !== false) {
          var yf = face(c, S.answerOnly);
          buzz(yf.yes && yf.yes.op === op ? "success" : "tap");
          closeSheet(true);
          S.mine[c.id] = true;
          if (j.open) { var t = str(j.open); leave(function () { hook("open")(t); }); return; }
          if (j.view) { var v = str(j.view), s = str(j.session); leave(function () { hook("view")(v, s); }); return; }
          // A No that sends work back says what really happened (the
          // server's outcome: "Sent back. api-docs waits for a free slot (1
          // ahead): it gets your note as soon as it has one"), not only what
          // the button promised (judge 8 daily, finding 6).
          // What it did, where the server knows (`said`: "Skipped Push; the
          // route finished"), comes first.
          toast(word(label) + " \u2014 " + (str(c.subject) || nameOf(c)), str(j.said) || (op === "no" && str(j.outcome)) || str(j.effect));
          var rest = cards().filter(function (x) { return x.id !== c.id; });
          if (S.linked === c.id) S.linked = "";
          // The card the address named meanwhile is next, before the rest.
          var next = linkedIn(rest) || nextAfter(before, rest, c.id);
          S.body = Object.assign({}, S.body, { cards: rest });
          // Answered from a sheet opened on Home's card: back to Home (its
          // thread shows what the answer did), not on to the next card.
          if (S.homeAfter) { close(); return; }
          S.id = next;
          S.confirm = ""; S.fold = ""; S.diff = null;
          paint(true);
          if (S.els) S.els.scroll.scrollTop = 0;
          read();
          return;
        }
        var why = str(j.error);
        if (res.status === 404 && j.code === "gone") { S.mine[c.id] = true; S.say = null; closeSheet(true); toast(exactOf(c) ? CHANGED_EXACT : "That one was already answered, or what it asked changed", ""); read(); return; }
        if (res.status === 400 && j.code === "note_required") { noteSheet(c, why); paint(true); return; }
        if (res.status === 403 && j.code === "answer_only") { S.answerOnly = true; closeSheet(true); }
        buzz("warning");
        S.say = { id: c.id, text: res.status === 0 ? "Couldn't reach your computer. Nothing was sent." : (why || "That did not go through.") };
        if (S.sheet && S.sheet.id === c.id) sheetError(S.say.text);
        paint(true);
        // How far it goes changed since the card was drawn: nothing was
        // sent; the card is read again so its button says the new words.
        if (res.status === 409 && (j.code === "changed" || j.code === "say_far")) read();
      });
  }
  // An outward Yes after a swipe: the button is lit and named; a tap sends.
  function confirmOutward(c, f) {
    S.confirm = c.id;
    S.say = { id: c.id, text: "\u201c" + word(f.yes.label) + "\u201d sends work out of this computer. Tap the button to do it." };
    paint(true);
    var b = S.els.btns.querySelector(".v1s-confirm");
    if (b) { try { b.focus({ preventScroll: true }); } catch (e) { b.focus(); } }
  }

  function toast(title, sub) {
    if (!S.isOpen && S.inline) { S.inline.said = title + (sub ? " \u2014 " + sub : ""); paintInline(true); return; }
    var t = S.els.toast;
    t.textContent = "";
    t.appendChild(el("b", "", title));
    if (sub) t.appendChild(el("span", "", sub));
    t.hidden = false;
    clearTimeout(S.toastTimer);
    S.toastTimer = setTimeout(function () { t.hidden = true; }, TOAST_MS);
  }

  // ---- the sheets: the note, and ⋯ ---------------------------------------------
  function openSheet(id, mode, label) {
    // From a card under Home's entry: the stack, at that card, under the
    // sheet; when the sheet closes the stack goes too, and Home is back.
    if (!S.isOpen && S.inline) { leaveInline(); open(id); S.homeAfter = true; }
    var sh = S.els.sheet;
    sh.textContent = "";
    sh.className = "v1s-sheet v1s-sheet-" + mode;
    sh.setAttribute("aria-label", label);
    sh.appendChild(el("div", "v1s-grab"));
    S.sheet = { id: id, mode: mode };
    S.els.layer.hidden = false;
    sh.hidden = false;
    liftSheet();
    return sh;
  }
  function closeSheet(quiet) {
    if (!S.els) return;
    S.sheet = null;
    S.els.sheet.hidden = true;
    S.els.layer.hidden = true;
    S.els.sheet.textContent = "";
    // Opened from Home's card: Cancel (or Escape, or the backdrop) closes
    // the stack too, and Home is back. Quiet: an answer is on its way (press
    // closes the stack once it is in), or the stack itself is closing.
    if (S.homeAfter && !quiet && S.isOpen) { close(); return; }
    if (!quiet && S.isOpen) paint(true);
  }
  // Over the keyboard: the visual viewport's bottom, not the layout's.
  function liftSheet() {
    if (!S.els || S.els.sheet.hidden) return;
    var vv = W.visualViewport;
    var lift = vv ? Math.max(0, W.innerHeight - vv.height - vv.offsetTop) : 0;
    S.els.sheet.style.bottom = lift + "px";
  }
  function sheetError(text) {
    var e = S.els.sheet.querySelector(".v1s-err");
    if (e) e.textContent = text || "";
  }

  // No: the note form as a bottom sheet, the keyboard up, Send off until
  // there are words. On a phone that may only answer: no words go, said so.
  // `which` "yes": a Yes that may carry a note (a failed live check's Send
  // it back): the note is optional, Send goes without one too.
  function noteSheet(c, why, which) {
    var f = face(c, S.answerOnly);
    var optional = which === "yes";
    var b = optional ? f.yes : f.no;
    if (!b) return;
    var sh = openSheet(c.id, "note", word(b.label));
    sh.appendChild(el("b", "v1s-sh-title", str(b.label)));
    var row = el("div", "v1s-sh-row");
    var cancel = el("button", "v1s-sh-btn", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", function () { closeSheet(); });
    if (S.answerOnly) {
      sh.appendChild(el("p", "v1s-sh-ask", "This phone can only answer, so it sends no words: " + nameOf(c) +
        " is told you said no, without a reason. To say why, answer on your computer."));
      sh.appendChild(el("p", "v1s-err"));
      var go1 = el("button", "v1s-sh-btn v1s-sh-send", word(b.label));
      go1.type = "button";
      go1.addEventListener("click", function () { press(c, b.op, str(b.label)); });
      row.appendChild(cancel);
      row.appendChild(el("span", "v1s-grow"));
      row.appendChild(go1);
      sh.appendChild(row);
      return;
    }
    var ask = el("label", "v1s-sh-ask", why || (optional ? "Your note goes to " + nameOf(c) + " with what the check saw. You can leave it empty." : noteAsk(c)));
    ask.setAttribute("for", "v1s-note");
    sh.appendChild(ask);
    var ta = el("textarea", "v1s-note");
    ta.id = "v1s-note";
    ta.rows = 3;
    ta.placeholder = NOTE_PLACEHOLDER;
    ta.setAttribute("enterkeyhint", "send");
    sh.appendChild(ta);
    var also = alsoSent(c);
    if (also.length) {
      var as = el("div", "v1s-also");
      as.appendChild(el("span", "v1s-also-h", "Also sent:"));
      also.forEach(function (t) {
        var chip = el("span", "v1s-chip");
        chip.appendChild(icon("x", 12));
        chip.appendChild(document.createTextNode(" " + t));
        as.appendChild(chip);
      });
      sh.appendChild(as);
    }
    sh.appendChild(el("p", "v1s-err"));
    var send = el("button", "v1s-sh-btn v1s-sh-send");
    send.type = "button";
    send.disabled = !optional;
    if (!optional) send.title = "Say why first: a few words are enough";
    send.appendChild(icon("send-back", 14));
    send.appendChild(document.createTextNode(optional ? " " + word(b.label) : " Send"));
    function go2() { var t = ta.value.trim(); if (t || optional) press(c, b.op, str(b.label), t); }
    send.addEventListener("click", go2);
    ta.addEventListener("input", function () { send.disabled = !optional && !ta.value.trim(); });
    ta.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); go2(); }
    });
    row.appendChild(cancel);
    row.appendChild(el("span", "v1s-grow"));
    row.appendChild(send);
    sh.appendChild(row);
    // In the same tap as the swipe or the button, so a phone raises its keyboard.
    try { ta.focus({ preventScroll: true }); } catch (e) { ta.focus(); }
  }

  // ---- wave 1.28: the live check, and where a project runs ----------------------
  // The stack's "Not now · next card": there is a next card, and the card
  // has no Not now of its own (the production question's writes the
  // answer down): never two at once.
  function showsNotNow(f, n) { return n > 1 && !(f && f.production); }
  // A step's mark (the desktop's lib/workOpen stepMark).
  function stepMark(s) {
    if (s.person) return { icon: "k-question", words: "Only you can check this" };
    if (s.passed === true) return { icon: "check", words: "Passed" };
    if (s.passed === false) return { icon: "x", words: "Did not pass" };
    return { icon: "more", words: "Not known" };
  }
  function liveCheckEl(lc) {
    var box = el("div", "v1s-live");
    if (str(lc.where)) {
      var w = el("p", "v1s-live-where");
      w.appendChild(el("span", "v1s-live-label", "Checked at "));
      w.appendChild(document.createTextNode(str(lc.where)));
      box.appendChild(w);
    }
    var steps = Array.isArray(lc.steps) ? lc.steps.filter(function (s) { return s && str(s.text).trim(); }) : [];
    if (steps.length) {
      box.appendChild(el("p", "v1s-live-label", "What was checked"));
      var ul = el("ul", "v1s-live-steps");
      steps.forEach(function (s) {
        var m = stepMark(s);
        var li = el("li", "v1s-live-step");
        li.setAttribute("data-passed", s.passed === true ? "true" : s.passed === false ? "false" : "unknown");
        var mk = el("span", "v1s-live-mark");
        mk.setAttribute("role", "img");
        mk.setAttribute("aria-label", m.words);
        mk.appendChild(icon(m.icon, 14));
        li.appendChild(mk);
        var tx = el("span", "v1s-live-text", str(s.text));
        if (str(s.evidence)) tx.appendChild(el("span", "v1s-live-ev", str(s.evidence)));
        if (s.person) tx.appendChild(el("span", "v1s-live-ev", "Only you can check this one."));
        li.appendChild(tx);
        ul.appendChild(li);
      });
      box.appendChild(ul);
    }
    if (str(lc.saw)) {
      box.appendChild(el("p", "v1s-live-label", "What the agent saw"));
      box.appendChild(el("p", "v1s-live-saw", str(lc.saw)));
    }
    return box;
  }
  // What is wrong with an answer before it goes (the desktop's
  // lib/workOpen answerProblem), or "".
  function productionProblem(a) {
    if (a.kind !== "runs") return "";
    if (!str(a.where).trim()) return "Say where it runs, an address or a few words";
    if (a.ready === "minutes" && !(a.minutes >= 1 && a.minutes <= 1440 && Math.round(a.minutes) === a.minutes)) return "Minutes are a whole number from 1 to 1440";
    if (a.ready === "url" && !/^https?:\/\/\S+$/i.test(str(a.version_url).trim())) return "The version address starts with http:// or https://";
    return "";
  }
  // Send a project's answer; the card goes with it.
  function putProduction(c, a, label) {
    if (!c || S.busy) return;
    var problem = productionProblem(a);
    if (problem) { sheetError(problem); return; }
    S.busy = c.id;
    S.say = null;
    paint(true);
    var before = cards();
    fetch("/api/projects/production", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(a) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j || {} }; }); })
      .catch(function () { return { status: 0, j: {} }; })
      .then(function (res) {
        S.busy = "";
        if (res.status >= 200 && res.status < 300 && res.j.ok !== false) {
          buzz("success");
          closeSheet(true);
          S.mine[c.id] = true;
          toast(word(label) + " \u2014 " + (str(c.subject) || nameOf(c)), "");
          var rest = cards().filter(function (x) { return x.id !== c.id; });
          S.body = Object.assign({}, S.body, { cards: rest });
          S.id = nextAfter(before, rest, c.id);
          S.confirm = ""; S.fold = ""; S.diff = null;
          paint(true);
          read();
          return;
        }
        buzz("warning");
        var why = res.status === 0 ? "Couldn't reach your computer. Nothing was sent." : (str(res.j.error) || "That did not go through.");
        S.say = { id: c.id, text: why };
        if (S.sheet && S.sheet.id === c.id) sheetError(why);
        paint(true);
      });
  }
  // "It runs here...": where it runs and how to tell a deploy is finished,
  // ten minutes after the merge by default.
  // The server's prefill: {production | where, from} (lib/workOpen parseSuggest).
  function prodSuggest(raw) {
    if (!raw || typeof raw !== "object") return null;
    var where = str(raw.production) || str(raw.where);
    return where ? { where: where, from: str(raw.from) } : null;
  }
  // How a deploy is seen, as one line (lib/workOpen readyLine).
  function readyLine(ready, minutes, url) {
    if (ready === "github") return "When GitHub says it deployed";
    if (ready === "url") return url ? "When " + url + " shows the commit" : "When a version address shows the commit";
    var m = isFinite(minutes) && minutes > 0 ? minutes : 10;
    return m + (m === 1 ? " minute" : " minutes") + " after the merge";
  }
  var READY = [["minutes", "After minutes", "Checks it this many minutes after the merge"],
    ["github", "GitHub deploy", "Waits for GitHub's deployment or workflow for that commit to finish"],
    ["url", "Version address", "Fetches this address until it answers with the merged commit"]];
  // The form, the desktop's in the phone's own fields: the address first
  // (prefilled when the server knows it, saying from where), then how to
  // tell a deploy is finished as one line with its default and Change.
  function productionSheet(c, prod) {
    var sh = openSheet(c.id, "prod", "Where " + prod.project + " runs");
    sh.appendChild(el("b", "v1s-sh-title", "Where does " + prod.project + " run once it's merged?"));
    var form = el("form", "v1s-prod");
    var wl = el("label", "v1s-prod-label", "Where it runs");
    wl.setAttribute("for", "v1s-prod-where");
    form.appendChild(wl);
    var where = el("input", "v1s-prod-in");
    where.id = "v1s-prod-where";
    where.type = "text";
    where.autocomplete = "off";
    where.setAttribute("enterkeyhint", "done");
    where.placeholder = "https://shop.example.com, or a few words";
    var sg = prod.suggest;
    if (sg && sg.where) where.value = sg.where;
    form.appendChild(where);
    var help = el("p", "v1s-prod-help", sg && sg.where ? "From " + (sg.from || "the repository") + ". Change it if it runs somewhere else." : "The address people use, or where it is deployed. No sign-in or key is ever asked for.");
    help.id = "v1s-prod-where-help";
    where.setAttribute("aria-describedby", help.id);
    where.addEventListener("input", function () { sheetError(""); });
    form.appendChild(help);
    form.appendChild(el("span", "v1s-prod-label", "How to tell a deploy is finished"));
    var ready = "minutes";
    var line = el("p", "v1s-prod-line");
    var now = el("span", "", readyLine("minutes", 10, ""));
    var change = el("button", "v1s-prod-change", "Change");
    change.type = "button";
    line.appendChild(now);
    line.appendChild(document.createTextNode(" \u00b7 "));
    line.appendChild(change);
    form.appendChild(line);
    var open = el("div", "v1s-prod-open");
    open.hidden = true;
    var group = el("div", "v1s-prod-seg");
    group.setAttribute("role", "radiogroup");
    group.setAttribute("aria-label", "How to tell a deploy is finished");
    var why = el("p", "v1s-prod-help", READY[0][2]);
    var minutes = el("input", "v1s-prod-in v1s-prod-min");
    minutes.type = "number"; minutes.min = "1"; minutes.max = "1440"; minutes.value = "10";
    minutes.setAttribute("inputmode", "numeric");
    minutes.setAttribute("aria-label", "Minutes after the merge");
    var minRow = el("div", "v1s-prod-sub");
    minRow.appendChild(minutes);
    minRow.appendChild(el("span", "v1s-prod-help", "minutes after the merge"));
    var url = el("input", "v1s-prod-in");
    url.type = "url"; url.autocomplete = "off";
    url.placeholder = "https://shop.example.com/version";
    url.setAttribute("aria-label", "Version address");
    url.hidden = true;
    var opts = READY.map(function (r) {
      var b = el("button", "v1s-prod-opt", r[1]);
      b.type = "button";
      b.setAttribute("role", "radio");
      b.addEventListener("click", function () { pick(r[0]); });
      group.appendChild(b);
      return b;
    });
    function pick(r) {
      ready = r;
      READY.forEach(function (x, i) { opts[i].setAttribute("aria-checked", x[0] === r ? "true" : "false"); opts[i].tabIndex = x[0] === r ? 0 : -1; if (x[0] === r) why.textContent = x[2]; });
      minRow.hidden = r !== "minutes";
      url.hidden = r !== "url";
      sheetError("");
    }
    pick("minutes");
    open.appendChild(group);
    open.appendChild(why);
    open.appendChild(minRow);
    open.appendChild(url);
    form.appendChild(open);
    change.addEventListener("click", function () {
      line.hidden = true;
      open.hidden = false;
      try { opts[0].focus({ preventScroll: true }); } catch (e) { opts[0].focus(); }
    });
    form.appendChild(el("p", "v1s-err"));
    var row = el("div", "v1s-sh-row");
    var cancel = el("button", "v1s-sh-btn", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", function () { closeSheet(); });
    var save = el("button", "v1s-sh-btn v1s-sh-send", "Save");
    save.type = "submit";
    row.appendChild(cancel);
    row.appendChild(el("span", "v1s-grow"));
    row.appendChild(save);
    form.appendChild(row);
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var a = { slug: prod.slug, kind: "runs", where: where.value.trim(), ready: ready };
      if (ready === "minutes") a.minutes = Number(minutes.value);
      if (ready === "url") a.version_url = url.value.trim();
      putProduction(c, a, "It runs here");
    });
    sh.appendChild(form);
    try { where.focus({ preventScroll: true }); } catch (e) { where.focus(); }
  }

  // How far it goes, for this card only: the five ends (POST
  // /api/carry/cards/<id>); the project's rule is set on the computer.
  function farSheet(c) {
    var rv = c && c.review;
    if (!rv || S.answerOnly) return;
    var sh = openSheet(c.id, "more", "How far Yes goes");
    sh.appendChild(el("b", "v1s-sh-title", "How far Yes goes, for this card only"));
    (rv.far_options || []).forEach(function (o) {
      var b = el("button", "v1s-sh-row-btn" + (o.id === rv.far ? " v1s-on" : ""), str(o.label));
      b.type = "button";
      if (o.id === rv.far) b.setAttribute("aria-current", "true");
      b.addEventListener("click", function () { pickFar(c, o.id); });
      sh.appendChild(b);
    });
    if (rv.project_name) sh.appendChild(el("p", "v1s-computer", "To change " + str(rv.project_name) + "\u2019s rule, use Settings on your computer."));
    sh.appendChild(el("p", "v1s-err"));
    var row = el("div", "v1s-sh-row");
    var cancel = el("button", "v1s-sh-btn", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", function () { closeSheet(); });
    row.appendChild(el("span", "v1s-grow"));
    row.appendChild(cancel);
    sh.appendChild(row);
  }
  function pickFar(c, far) {
    if (S.busy) return;
    if (far === c.review.far) { closeSheet(); return; }
    S.busy = c.id;
    var init = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ far: far }) };
    fetch("/api/carry/cards/" + encodeURIComponent(str(c.id)), init)
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j || {} }; }); })
      .catch(function () { return { status: 0, j: {} }; })
      .then(function (res) {
        S.busy = "";
        var j = res.j;
        if (res.status >= 200 && res.status < 300 && j.card) {
          // The card with its new words, in place: the button says them now.
          S.body = Object.assign({}, S.body, { cards: cards().map(function (x) { return x.id === c.id ? j.card : x; }) });
          S.id = j.card.id;
          closeSheet(true);
          paint(true);
          return;
        }
        sheetError(res.status === 0 ? "Couldn't reach your computer. Nothing changed." : (str(j.error) || "That did not go through."));
      });
  }

  // ⋯: the card's other answers (what this phone may press), and Open session.
  // Copy words to the clipboard and say so (the card stays where it is).
  function copyWords(text) {
    var done = function (ok) { toast(ok ? "Copied" : "Couldn't copy it", ok ? "" : "Select the words on the card instead"); };
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
        return;
      }
    } catch (e) { /* falls through */ }
    done(false);
  }
  function extrasSheet(c) {
    var f = face(c, S.answerOnly);
    var sh = openSheet(c.id, "more", "More for " + nameOf(c));
    sh.appendChild(el("b", "v1s-sh-title", nameOf(c)));
    f.extras.forEach(function (x) {
      var b = el("button", "v1s-sh-row-btn", str(x.label));
      b.type = "button";
      b.addEventListener("click", function () {
        if (x.op === "copy") { closeSheet(); copyWords(str(x.text)); return; }
        closeSheet(true);
        press(c, x.op, str(x.label));
      });
      sh.appendChild(b);
    });
    if (f.computer) sh.appendChild(el("p", "v1s-computer", f.computer));
    var row = el("div", "v1s-sh-row");
    var cancel = el("button", "v1s-sh-btn", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", function () { closeSheet(); });
    row.appendChild(el("span", "v1s-grow"));
    row.appendChild(cancel);
    sh.appendChild(row);
  }

  // ---- swipes ------------------------------------------------------------------
  // Touch (and a mouse, for a desktop browser): sideways moves the card and
  // shows the button's own words; up and down are the next card and the one
  // before when the card is not scrolling.
  function gestures(area) {
    var g = null;
    function cardNode() { return S.els.cardBox.querySelector(".v1s-card"); }
    function start(x, y, target) {
      if (S.sheet || S.busy || !current()) return;
      // A swipe may start on a fold or a button (a drag is never its tap);
      // not in a field, a link or the diff, which scroll or select.
      if (target && target.closest && target.closest("a, textarea, input, pre")) return;
      g = { x: x, y: y, dx: 0, dy: 0, top: area.scrollTop, mode: "" };
    }
    function move(x, y) {
      if (!g) return false;
      g.dx = x - g.x; g.dy = y - g.y;
      if (!g.mode && Math.max(Math.abs(g.dx), Math.abs(g.dy)) > MOVE_PX) g.mode = Math.abs(g.dx) > Math.abs(g.dy) ? "h" : "v";
      var node = cardNode();
      if (!node) return false;
      if (g.mode === "h") {
        node.style.transition = "none";
        node.style.transform = "translateX(" + g.dx + "px) rotate(" + (g.dx / 40).toFixed(2) + "deg)";
        var dir = swipe(g.dx, 0), f = face(current(), S.answerOnly), a = act(f, dir);
        var stamp = node.querySelector(".v1s-stamp");
        var words = "";
        if (a.act === "send") words = word(dir === "right" ? f.yes.label : f.no.label);
        else if (a.act === "note") words = word(f.no.label) + "\u2026";
        else if (a.act === "confirm") words = "Tap \u201c" + word(f.yes.label) + "\u201d";
        if (stamp) { stamp.textContent = words; stamp.className = "v1s-stamp" + (words ? " v1s-on v1s-" + dir : ""); }
        // A light tap as the swipe crosses the line that decides.
        if (!!words !== !!g.over) { g.over = !!words; if (words) buzz("tap"); }
        return true;
      }
      return false;
    }
    var dragged = false;
    function end() {
      if (!g) return;
      var gg = g;
      g = null;
      dragged = !!gg.mode;
      var node = cardNode();
      if (node) {
        node.style.transition = "";
        node.style.transform = "";
        var stamp = node.querySelector(".v1s-stamp");
        if (stamp) { stamp.textContent = ""; stamp.className = "v1s-stamp"; }
      }
      var dir = "";
      if (gg.mode === "h") dir = swipe(gg.dx, 0);
      // Up or down only when the card did not scroll under the finger.
      else if (gg.mode === "v" && Math.abs(area.scrollTop - gg.top) < 2) dir = swipe(0, gg.dy);
      if (dir) swiped(dir);
    }
    // The click a mouse drag ends with is not a press of what it ended on.
    area.addEventListener("click", function (ev) {
      if (dragged) { dragged = false; ev.preventDefault(); ev.stopPropagation(); }
    }, true);
    area.addEventListener("touchstart", function (ev) {
      if (ev.touches.length !== 1) { g = null; return; }
      start(ev.touches[0].clientX, ev.touches[0].clientY, ev.target);
    }, { passive: true });
    area.addEventListener("touchmove", function (ev) {
      if (!g || !ev.touches.length) return;
      if (move(ev.touches[0].clientX, ev.touches[0].clientY) && ev.cancelable) ev.preventDefault();
    }, { passive: false });
    area.addEventListener("touchend", function () { end(); });
    area.addEventListener("touchcancel", function () {
      g = null;
      var node = cardNode();
      if (node) node.style.transform = "";
    });
    area.addEventListener("pointerdown", function (ev) { dragged = false; if (ev.pointerType === "mouse" && ev.button === 0) start(ev.clientX, ev.clientY, ev.target); });
    W.addEventListener("pointermove", function (ev) { if (ev.pointerType === "mouse") move(ev.clientX, ev.clientY); });
    W.addEventListener("pointerup", function (ev) { if (ev.pointerType === "mouse") end(); });
  }
  function swiped(dir) {
    var c = current();
    if (!c) return;
    var f = face(c, S.answerOnly), a = act(f, dir);
    if (a.act === "send") press(c, a.op, str(dir === "right" ? f.yes.label : f.no.label));
    else if (a.act === "confirm") confirmOutward(c, f);
    else if (a.act === "note") noteSheet(c);
    else if (a.act === "next") go(1);
    else if (a.act === "back") go(-1);
    else if (f.rows.length && (dir === "right" || dir === "left")) { S.say = { id: c.id, text: "Tap one of the answers below." }; paint(true); }
  }

  return {
    mount: mount, open: open, close: close, inline: inline, backName: backName,
    isOpen: function () { return S.isOpen; },
    answered: answered,
    // The list read now (mobile.js, on decisions.changed).
    refresh: function () { if (S.root || S.inline) read(); },
    dropAnswered: dropAnswered,
    // the pure rules, for the tests
    face: face, answerRows: answerRows, swipe: swipe, act: act, hint: hint, productionProblem: productionProblem, stepMark: stepMark, showsNotNow: showsNotNow, readyLine: readyLine, prodSuggest: prodSuggest, checksLine: checksLine, uncheckedLine: uncheckedLine, overlapLine: overlapLine, farLine: farLine, seenBody: seenBody,
    headline: headline, projectWords: projectWords, ifNoWords: ifNoWords, alsoSent: alsoSent, noteAsk: noteAsk, nextAfter: nextAfter, counter: counter, sameSession: sameSession,
    parseDiff: parseDiff, safeUrl: safeUrl, opAllowed: opAllowed, word: word, lookAtText: lookAtText, lookLabel: lookLabel, linkCard: linkCard,
    planBlocks: planBlocks, planSpans: planSpans, planNote: planNote, planEl: planEl, PLAN_MISSING: PLAN_MISSING,
    ANSWER_ONLY_OPS: ANSWER_ONLY_OPS, NOTE_ASKS: NOTE_ASKS, NOTE_ASK: NOTE_ASK, SWIPE_PX: SWIPE_PX,
    guardCardFace: guardCardFace, sameAsk: sameAsk, nextShowing: nextShowing, pressVerdict: pressVerdict,
    NOTHING_SHOWN: NOTHING_SHOWN, ANSWER_GUARD_MS: ANSWER_GUARD_MS, CHANGED_NOW: CHANGED_NOW,
  };
})();

if (typeof window !== "undefined") window.MindFlockStack = MindFlockStack;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockStack;
