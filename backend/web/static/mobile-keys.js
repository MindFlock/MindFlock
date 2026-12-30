/* MindFlock phone page — the terminal's key bar, and the agent's own keys.
 *
 * Two rows under the compose box while a terminal is on screen:
 *
 *   #smart-keys  the agent's keys, meaning first: its Stop while a turn
 *                runs (unless a bar key already sends it: Esc does for
 *                Claude Code); the dialog's own options ("Yes · 1", "Always · 2",
 *                "No · Esc") while it asks. The keys come from the server
 *                (GET /api/instances/<t>/keys, core/mobile_keys.py), which
 *                reads them from the provider's data, never from a table of
 *                CLIs here. A Stop is written to the terminal; an option is
 *                answered through POST /answer pinned to its dialog's id,
 *                exactly as the desktop's answer strip does.
 *   #keys        the plain keys a phone keyboard lacks. Customisable from
 *                ⋯ → Keys: reorder, hide, add a key combo (ctrl+c, alt+b,
 *                shift+tab, f5…) or a text snippet (with or without Enter).
 *                Ctrl and Alt are modifiers: one tap holds them for the next
 *                key, a second tap within LOCK_MS keeps them down until
 *                tapped again. Stored in this browser (STORE); the default
 *                is the bar as it always was: esc ctrl tab ↑ ↓ ← → ⏎.
 *
 * The pure half (layout, combos, modifiers, what the smart row shows) is
 * plain functions node runs (tests/unit/test_mobile_keys_js.py); mount()
 * and smartMount() are the DOM half, wired by mobile.js. A seam: without
 * this file the page keeps its static key bar from mobile.html. */
var MindFlockKeys = (function () {
  "use strict";

  var STORE = "mf_m_keys";
  var LOCK_MS = 450;          // a second tap this soon locks a modifier
  var MAX_CUSTOM = 24;
  var MAX_TEXT = 500;
  var MAX_LABEL = 12;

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

  // The keys MindFlock knows. seq: what the terminal gets. arrow: the CSI
  // final byte (modifiers fold into "ESC [ 1 ; m X"). mod: a modifier.
  var BUILTIN = {
    esc:      { label: "esc", seq: "\x1b", name: "Escape" },
    ctrl:     { label: "ctrl", mod: "ctrl", name: "Ctrl" },
    alt:      { label: "alt", mod: "alt", name: "Alt" },
    tab:      { label: "tab", seq: "\t", name: "Tab" },
    stab:     { label: "⇤tab", seq: "\x1b[Z", name: "Shift+Tab" },
    up:       { label: "↑", seq: "\x1b[A", arrow: "A", name: "Arrow up" },
    down:     { label: "↓", seq: "\x1b[B", arrow: "B", name: "Arrow down" },
    left:     { label: "←", seq: "\x1b[D", arrow: "D", name: "Arrow left" },
    right:    { label: "→", seq: "\x1b[C", arrow: "C", name: "Arrow right" },
    enter:    { label: "⏎", seq: "\r", name: "Enter" },
    home:     { label: "home", seq: "\x1b[H", arrow: "H", name: "Home" },
    end:      { label: "end", seq: "\x1b[F", arrow: "F", name: "End" },
    pgup:     { label: "pgup", seq: "\x1b[5~", name: "Page up" },
    pgdn:     { label: "pgdn", seq: "\x1b[6~", name: "Page down" },
    "ctrl-c": { label: "^C", seq: "\x03", name: "Ctrl+C" },
    "ctrl-d": { label: "^D", seq: "\x04", name: "Ctrl+D" },
    "ctrl-r": { label: "^R", seq: "\x12", name: "Ctrl+R" },
    "ctrl-l": { label: "^L", seq: "\x0c", name: "Ctrl+L" },
    "ctrl-z": { label: "^Z", seq: "\x1a", name: "Ctrl+Z" },
  };
  // The bar a phone starts with: Ctrl+C one tap away (stopping a command
  // is the one Ctrl a person needs without a keyboard), eight keys that fit
  // 44 px each at 390 wide; tab last, so at 320 wide the row scrolls only to
  // it. The held Ctrl waits in the editor. A layout a browser saved keeps
  // its own keys.
  var DEFAULT_SHOWN = ["esc", "ctrl-c", "up", "down", "left", "right", "enter", "tab"];
  // The rest of the built-ins, listed hidden in the editor.
  var DEFAULT_HIDDEN = ["ctrl", "alt", "stab", "home", "end", "pgup", "pgdn", "ctrl-d", "ctrl-r", "ctrl-l", "ctrl-z"];

  // Named keys a combo may end in.
  var NAMED = {
    esc: "\x1b", escape: "\x1b", tab: "\t", enter: "\r", return: "\r", space: " ",
    backspace: "\x7f", bs: "\x7f", delete: "\x1b[3~", del: "\x1b[3~",
    up: "\x1b[A", down: "\x1b[B", right: "\x1b[C", left: "\x1b[D",
    home: "\x1b[H", end: "\x1b[F", pgup: "\x1b[5~", pgdn: "\x1b[6~",
    pageup: "\x1b[5~", pagedown: "\x1b[6~",
    f1: "\x1bOP", f2: "\x1bOQ", f3: "\x1bOR", f4: "\x1bOS",
    f5: "\x1b[15~", f6: "\x1b[17~", f7: "\x1b[18~", f8: "\x1b[19~",
    f9: "\x1b[20~", f10: "\x1b[21~", f11: "\x1b[23~", f12: "\x1b[24~",
  };
  var ARROW_FINAL = { up: "A", down: "B", right: "C", left: "D", home: "H", end: "F" };
  var MOD_WORDS = { ctrl: "ctrl", control: "ctrl", ctl: "ctrl", c: "ctrl", alt: "alt", meta: "alt", opt: "alt",
                    option: "alt", m: "alt", shift: "shift", s: "shift" };

  // --- the layout ---------------------------------------------------------
  // { v: 1, order: [id…] (every key, shown and hidden), hidden: {id: true},
  //   custom: {id: {label, kind: "combo"|"text", combo, text, enter}},
  //   smart: bool (the agent's keys row) }
  function defaults() {
    var hidden = {};
    DEFAULT_HIDDEN.forEach(function (k) { hidden[k] = true; });
    return { v: 1, order: DEFAULT_SHOWN.concat(DEFAULT_HIDDEN), hidden: hidden, custom: {}, smart: true };
  }

  function cleanCustom(c) {
    if (!c || typeof c !== "object") return null;
    var kind = c.kind === "text" ? "text" : "combo";
    var label = String(c.label || "").trim().slice(0, MAX_LABEL);
    if (kind === "combo") {
      var combo = String(c.combo || "").trim().toLowerCase();
      if (!comboSeq(combo)) return null;
      return { kind: kind, label: label || combo, combo: combo };
    }
    var text = String(c.text || "").slice(0, MAX_TEXT);
    if (!text) return null;
    return { kind: kind, label: label || text.slice(0, MAX_LABEL), text: text, enter: !!c.enter };
  }

  // Any stored value (or none) → a layout every key of which exists, in
  // which every built-in appears once; an unreadable store is the default.
  function normalize(raw) {
    var d = defaults();
    if (!raw || typeof raw !== "object" || !Array.isArray(raw.order)) return d;
    var custom = {};
    var n = 0;
    if (raw.custom && typeof raw.custom === "object") {
      Object.keys(raw.custom).forEach(function (id) {
        if (n >= MAX_CUSTOM || !/^k_[0-9a-z]{1,12}$/.test(id)) return;
        var c = cleanCustom(raw.custom[id]);
        if (c) { custom[id] = c; n++; }
      });
    }
    var order = [], seen = {};
    raw.order.forEach(function (id) {
      id = String(id);
      if (seen[id] || !(BUILTIN[id] || custom[id])) return;
      seen[id] = true;
      order.push(id);
    });
    // A built-in the store doesn't name (new in this version) joins hidden.
    var hidden = {};
    if (raw.hidden && typeof raw.hidden === "object")
      Object.keys(raw.hidden).forEach(function (id) { if (raw.hidden[id] && (BUILTIN[id] || custom[id])) hidden[id] = true; });
    d.order.forEach(function (id) {
      if (!seen[id]) { order.push(id); seen[id] = true; hidden[id] = true; }
    });
    Object.keys(custom).forEach(function (id) { if (!seen[id]) { order.push(id); seen[id] = true; } });
    return { v: 1, order: order, hidden: hidden, custom: custom, smart: raw.smart !== false };
  }

  function shown(layout) {
    return layout.order.filter(function (id) { return !layout.hidden[id]; });
  }

  function move(layout, id, dir) {
    var o = layout.order.slice(), i = o.indexOf(id), j = i + dir;
    if (i < 0 || j < 0 || j >= o.length) return layout;
    o[i] = o[j]; o[j] = id;
    return normalize(Object.assign({}, layout, { order: o }));
  }
  function setHidden(layout, id, hide) {
    var h = Object.assign({}, layout.hidden);
    if (hide) h[id] = true; else delete h[id];
    return normalize(Object.assign({}, layout, { hidden: h }));
  }
  function addCustom(layout, def, now) {
    var c = cleanCustom(def);
    if (!c) return null;
    if (Object.keys(layout.custom).length >= MAX_CUSTOM) return null;
    var id = "k_" + (Number(now || Date.now()) % 2176782336).toString(36);
    while (layout.custom[id] || BUILTIN[id]) id += "x";
    var custom = Object.assign({}, layout.custom);
    custom[id] = c;
    // A new key lands just before ⏎ when ⏎ is shown, else at the end.
    var o = layout.order.slice(), at = o.indexOf("enter");
    if (at < 0 || layout.hidden.enter) at = o.length;
    o.splice(at, 0, id);
    return normalize(Object.assign({}, layout, { order: o, custom: custom }));
  }
  function removeCustom(layout, id) {
    if (!layout.custom[id]) return layout;
    var custom = Object.assign({}, layout.custom);
    delete custom[id];
    return normalize(Object.assign({}, layout, { custom: custom, order: layout.order.filter(function (k) { return k !== id; }) }));
  }

  // The key as the bar draws it: {id, label, name, mod?}.
  function keyInfo(layout, id) {
    var b = BUILTIN[id];
    if (b) return { id: id, label: b.label, name: b.name, mod: b.mod || "" };
    var c = layout.custom[id];
    if (!c) return null;
    return { id: id, label: c.label, name: c.kind === "text" ? "Text: " + c.text + (c.enter ? " then Enter" : "") : "Keys: " + c.combo, mod: "" };
  }

  // --- combos and modifiers ----------------------------------------------
  // "ctrl+c" → "\x03", "alt+b" → "\x1bb", "shift+tab" → "\x1b[Z",
  // "ctrl+up" → "\x1b[1;5A", "f5" → "\x1b[15~"; null when it isn't one.
  function comboSeq(combo) {
    var parts = String(combo || "").toLowerCase().replace(/\s+/g, "").split(/[+-](?=.)/);
    if (!parts.length || !parts[parts.length - 1]) return null;
    var key = parts.pop(), mods = { ctrl: false, alt: false, shift: false };
    for (var i = 0; i < parts.length; i++) {
      var m = MOD_WORDS[parts[i]];
      if (!m) return null;
      mods[m] = true;
    }
    if (key.length === 1) return charSeq(key, mods);
    if (!NAMED[key]) return null;
    if (key === "tab" && mods.shift && !mods.ctrl && !mods.alt) return "\x1b[Z";
    return modSeq(NAMED[key], mods, ARROW_FINAL[key] || "");
  }
  function charSeq(ch, mods) {
    if (mods.shift) ch = ch.toUpperCase();
    if (mods.ctrl) {
      var code = ch.toUpperCase().charCodeAt(0);
      if (code >= 64 && code <= 95) ch = String.fromCharCode(code & 0x1f);
      else if (ch === " " || ch === "2") ch = "\x00";
      else return null;
    }
    return (mods.alt ? "\x1b" : "") + ch;
  }
  // A key's bytes with the held modifiers folded in, the xterm way: an
  // arrow or home/end gets ESC [ 1 ; m X; a single character its control
  // code (ctrl) and/or an ESC in front (alt); anything else an ESC in front
  // for alt and nothing for ctrl (there is no ctrl form of a function key a
  // phone needs). arrow: the CSI final byte when the key is an arrow.
  function modSeq(seq, mods, arrow) {
    mods = mods || {};
    if (!mods.ctrl && !mods.alt && !mods.shift) return seq;
    if (arrow) {
      var m = 1 + (mods.shift ? 1 : 0) + (mods.alt ? 2 : 0) + (mods.ctrl ? 4 : 0);
      return "\x1b[1;" + m + arrow;
    }
    if (seq.length === 1 && seq >= " ") return charSeq(seq, mods) || seq;
    return (mods.alt ? "\x1b" : "") + seq;
  }

  // Modifier state: {ctrl: "off"|"armed"|"locked", alt: …, at: {ctrl: ms}}.
  function modsStart() { return { ctrl: "off", alt: "off", at: { ctrl: 0, alt: 0 } }; }
  // A tap on a modifier key: off → armed; armed, tapped again soon → locked;
  // armed (later) or locked → off.
  function tapMod(st, mod, now) {
    var s = { ctrl: st.ctrl, alt: st.alt, at: { ctrl: st.at.ctrl, alt: st.at.alt } };
    if (s[mod] === "off") { s[mod] = "armed"; s.at[mod] = now; }
    else if (s[mod] === "armed" && now - s.at[mod] <= LOCK_MS) s[mod] = "locked";
    else s[mod] = "off";
    return s;
  }
  function held(st) { return { ctrl: st.ctrl !== "off", alt: st.alt !== "off", shift: false }; }
  // After a key used them: an armed modifier lets go, a locked one stays.
  function release(st) {
    return { ctrl: st.ctrl === "locked" ? "locked" : "off", alt: st.alt === "locked" ? "locked" : "off", at: st.at };
  }

  // What a tap on key `id` sends, given the held modifiers: a string, or
  // null for a modifier (the caller taps it instead).
  function seqFor(layout, id, st) {
    var b = BUILTIN[id];
    var mods = held(st || modsStart());
    if (b) {
      if (b.mod) return null;
      return modSeq(b.seq, mods, b.arrow || "");
    }
    var c = layout.custom[id];
    if (!c) return "";
    if (c.kind === "combo") return comboSeq(c.combo) || "";
    return c.text.replace(/\r?\n/g, "\r") + (c.enter ? "\r" : "");
  }
  // Typed text (the terminal's onData) under the held modifiers: one
  // character takes them, anything longer (a paste) goes as it is.
  function typed(data, st) {
    var mods = held(st);
    if (data.length !== 1 || (!mods.ctrl && !mods.alt)) return data;
    return modSeq(data, mods, "");
  }

  // --- the agent's keys ------------------------------------------------------
  // What #smart-keys shows for a session: `map` is GET /keys's answer (or
  // null), `row` the session's row ({activity, asking}). The dialog's
  // options while it asks; nothing otherwise. Stop while a turn runs only
  // when no key on the bar below already sends its bytes (`barSeqs`, the
  // shown keys' sequences): Claude Code's Stop is Esc, and "Stop · Esc"
  // over the bar's own esc was the same key twice (the owner: "it is
  // repetitive"). An agent whose stop is a key the bar lacks (Ctrl+C, …)
  // keeps its Stop; ⋯ → Stop and Chat's Stop stay either way.
  function smartView(map, row, barSeqs) {
    row = row || {};
    if (!map) return [];
    if (map.dialog && map.keys && map.keys.length) return map.keys.filter(function (k) { return k.send === "answer"; });
    if (row.activity === "working") return (map.keys || []).filter(function (k) {
      return k.send === "pty" && !(barSeqs && k.bytes && barSeqs.indexOf(k.bytes) >= 0);
    });
    return [];
  }
  // The bytes each key shown on the bar sends (modifiers and empty keys left out).
  function barSeqs(layout) {
    if (!layout) return [];
    return shown(layout).map(function (id) { return seqFor(layout, id); }).filter(function (q) { return !!q; });
  }
  // Whether the row says a dialog may be up (so /keys should read the screen).
  function rowAsks(row) {
    row = row || {};
    return row.activity === "clarify" || !!(row.asking && row.asking.kind === "dialog");
  }
  // What a change of it is keyed by: a new read only when this moves.
  function smartSig(title, row) {
    row = row || {};
    return [title, row.activity || "", rowAsks(row) ? "ask" : "", (row.asking && row.asking.dialog_id) || ""].join("|");
  }
  // The key's accessible name: "Stop, sends Esc".
  function smartName(k) {
    return (k.meaning || "") + ", sends " + (k.hint || "");
  }

  // ====================== DOM ==================================================
  var ui = { layout: null, mods: modsStart(), bar: null, hooks: null, editId: "" };

  function load() {
    try { return normalize(JSON.parse(localStorage.getItem(STORE) || "null")); } catch (e) { return defaults(); }
  }
  function save(layout) {
    ui.layout = layout;
    try {
      // The default stores nothing: a reset is a clean slate.
      if (JSON.stringify(layout) === JSON.stringify(defaults())) localStorage.removeItem(STORE);
      else localStorage.setItem(STORE, JSON.stringify(layout));
    } catch (e) {}
    render();
  }

  // Draw the bar: one .key button per shown key, before the voice ⚙.
  function render() {
    var bar = ui.bar;
    if (!bar) return;
    var gear = bar.querySelector("#voice-gear");
    Array.prototype.slice.call(bar.querySelectorAll(".key")).forEach(function (b) { b.remove(); });
    shown(ui.layout).forEach(function (id) {
      var k = keyInfo(ui.layout, id);
      if (!k) return;
      var b = document.createElement("button");
      b.type = "button";
      b.className = "key" + (k.mod ? " sticky" : "") + (ui.layout.custom[id] ? " key-custom" : "");
      b.dataset.key = id;
      if (id === "ctrl") b.id = "ctrl";   // the old bar's id: the sheet and the tests know it
      b.textContent = k.label;
      if (k.label !== k.name) b.setAttribute("aria-label", k.name);
      if (k.mod) b.setAttribute("aria-pressed", "false");
      bar.insertBefore(b, gear || null);
    });
    paintMods();
  }
  function paintMods() {
    if (!ui.bar) return;
    ["ctrl", "alt"].forEach(function (m) {
      var b = ui.bar.querySelector('.key[data-key="' + m + '"]');
      if (!b) return;
      var s = ui.mods[m];
      b.classList.toggle("on", s !== "off");
      b.classList.toggle("locked", s === "locked");
      b.setAttribute("aria-pressed", s === "off" ? "false" : "true");
      b.title = s === "locked" ? b.dataset.key + " stays down: tap to let go" : "";
    });
  }
  // The bar was tapped on key `id`: the bytes to send ("" for nothing, null
  // when it was a modifier and the bar only changed its look).
  function press(id, now) {
    var b = BUILTIN[id];
    if (b && b.mod) {
      ui.mods = tapMod(ui.mods, b.mod, now || Date.now());
      paintMods();
      return null;
    }
    var seq = seqFor(ui.layout, id, ui.mods);
    ui.mods = release(ui.mods);
    paintMods();
    return seq;
  }
  function onTyped(data) {
    if (ui.mods.ctrl === "off" && ui.mods.alt === "off") return data;
    var out = typed(data, ui.mods);
    if (data.length === 1) { ui.mods = release(ui.mods); paintMods(); }
    return out;
  }
  function resetMods() {
    ui.mods = modsStart();
    paintMods();
  }
  function ctrlHeld() { return ui.mods.ctrl !== "off"; }
  function setCtrl(on) {
    ui.mods = { ctrl: on ? "armed" : "off", alt: ui.mods.alt, at: { ctrl: Date.now(), alt: ui.mods.at.alt } };
    paintMods();
  }

  // hooks: {openSheet(el), closeSheet(el)}
  function mount(bar, hooks) {
    ui.bar = bar;
    ui.hooks = hooks || {};
    ui.layout = load();
    render();
  }

  // --- ⋯ → Keys: the editor ---------------------------------------------------
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function btn(cls, text, label, run) {
    var b = el("button", cls, text);
    b.type = "button";
    if (label) b.setAttribute("aria-label", label);
    b.addEventListener("click", run);
    return b;
  }
  function editor() { return document.getElementById("keys-sheet"); }
  function openEditor() {
    var sheet = editor();
    if (!sheet) return;
    paintEditor();
    if (ui.hooks.openSheet) ui.hooks.openSheet(sheet); else sheet.classList.remove("hidden");
  }
  function closeEditor() {
    var sheet = editor();
    if (!sheet) return;
    if (ui.hooks.closeSheet) ui.hooks.closeSheet(sheet); else sheet.classList.add("hidden");
  }
  // After Move earlier (-1) / Move later (1): the arrow of the moved key to
  // focus (0 earlier, 1 later). The same one while it still works; at an end
  // it is disabled, so the other one (as Customize does on the desktop).
  function arrowAfterMove(index, count, dir) {
    if (dir < 0) return index <= 0 ? 1 : 0;
    return index >= count - 1 ? 0 : 1;
  }
  // moved: -1 or 1 when a Move arrow repainted the list, "show" for Hide /
  // Show: focus follows the key to the button that repainted it.
  function paintEditor(moved) {
    var list = document.getElementById("keys-edit-list");
    if (!list) return;
    list.textContent = "";
    var L = ui.layout;
    L.order.forEach(function (id, i) {
      var k = keyInfo(L, id);
      if (!k) return;
      var row = el("div", "ke-row" + (L.hidden[id] ? " ke-off" : ""));
      row.dataset.key = id;
      var cap = el("span", "ke-cap", k.label);
      cap.setAttribute("aria-hidden", "true");
      row.appendChild(cap);
      var what = el("span", "ke-name", k.name + (k.mod ? " (tap: next key; tap twice: stays down)" : ""));
      row.appendChild(what);
      row.appendChild(btn("ke-btn", "↑", "Move " + k.name + " earlier", function () { ui.editId = id; save(move(ui.layout, id, -1)); paintEditor(-1); }));
      row.appendChild(btn("ke-btn", "↓", "Move " + k.name + " later", function () { ui.editId = id; save(move(ui.layout, id, 1)); paintEditor(1); }));
      var show = btn("ke-btn ke-show", L.hidden[id] ? "Show" : "Hide", (L.hidden[id] ? "Show " : "Hide ") + k.name, function () {
        ui.editId = id;
        save(setHidden(ui.layout, id, !ui.layout.hidden[id]));
        paintEditor("show");
      });
      row.appendChild(show);
      if (L.custom[id]) row.appendChild(btn("ke-btn ke-del", "Remove", "Remove " + k.name, function () { save(removeCustom(ui.layout, id)); paintEditor(); }));
      if (i === 0) row.querySelectorAll(".ke-btn")[0].disabled = true;
      if (i === L.order.length - 1) row.querySelectorAll(".ke-btn")[1].disabled = true;
      list.appendChild(row);
    });
    var smart = document.getElementById("keys-smart");
    if (smart) smart.checked = L.smart !== false;
    // Keep the key just moved in view (a long list scrolls).
    if (ui.editId) {
      var row = list.querySelector('.ke-row[data-key="' + ui.editId + '"]');
      if (row && row.scrollIntoView) row.scrollIntoView({ block: "nearest" });
      // The arrow just pressed was repainted away: focus the moved key's arrow
      // that still works, so the next press moves it again.
      if (row && (moved === -1 || moved === 1)) {
        var at = L.order.indexOf(ui.editId);
        var arrow = row.querySelectorAll(".ke-btn")[arrowAfterMove(at, L.order.length, moved)];
        if (arrow && arrow.focus) arrow.focus();
      } else if (row && moved === "show") {
        // Hide / Show repainted too: focus stays on the key's (renamed) button.
        var toggle = row.querySelector(".ke-show");
        if (toggle && toggle.focus) toggle.focus();
      }
    }
  }
  function addFromForm() {
    var kind = document.getElementById("keys-add-text-kind").checked ? "text" : "combo";
    var label = document.getElementById("keys-add-label").value;
    var err = document.getElementById("keys-add-error");
    var def = { kind: kind, label: label };
    if (kind === "combo") def.combo = document.getElementById("keys-add-combo").value;
    else {
      def.text = document.getElementById("keys-add-text").value;
      def.enter = document.getElementById("keys-add-enter").checked;
    }
    if (kind === "combo" && !comboSeq(def.combo)) {
      err.textContent = "Not a key combo MindFlock knows. Try ctrl+c, alt+b, shift+tab, ctrl+up or f5.";
      err.classList.remove("hidden");
      return;
    }
    if (kind === "text" && !def.text) {
      err.textContent = "Type the text this key sends.";
      err.classList.remove("hidden");
      return;
    }
    var next = addCustom(ui.layout, def);
    if (!next) {
      err.textContent = "Up to " + MAX_CUSTOM + " keys of your own.";
      err.classList.remove("hidden");
      return;
    }
    err.classList.add("hidden");
    ["keys-add-label", "keys-add-combo", "keys-add-text"].forEach(function (i) { document.getElementById(i).value = ""; });
    save(next);
    paintEditor();
  }
  function syncAddKind() {
    var text = document.getElementById("keys-add-text-kind").checked;
    document.getElementById("keys-add-combo-row").classList.toggle("hidden", text);
    document.getElementById("keys-add-text-row").classList.toggle("hidden", !text);
  }
  function wireEditor() {
    var sheet = editor();
    if (!sheet || sheet.dataset.wired) return;
    sheet.dataset.wired = "1";
    document.getElementById("keys-done").addEventListener("click", closeEditor);
    document.getElementById("keys-reset").addEventListener("click", function () {
      save(defaults());
      paintEditor();
    });
    document.getElementById("keys-add").addEventListener("click", addFromForm);
    document.getElementById("keys-add-text-kind").addEventListener("change", syncAddKind);
    document.getElementById("keys-add-combo-kind").addEventListener("change", syncAddKind);
    var smart = document.getElementById("keys-smart");
    if (smart) smart.addEventListener("change", function () {
      save(Object.assign({}, ui.layout, { smart: smart.checked }));
      smartPaint();
    });
    sheet.addEventListener("click", function (ev) { if (ev.target === sheet) closeEditor(); });
  }

  // --- the agent's keys (DOM) -------------------------------------------------
  // hooks: {title(), row(title), onTerminal() (the agent's terminal is on
  // screen), send(bytes), answer(title, dialogId, keys, seq) → Promise<{ok,
  // changed}>, note(msg)}
  // shown / mine / hold: the answer guard (guard:begin above) — the dialog
  // on the row and since when, and the ones answered here.
  var smart = { el: null, hooks: null, sig: "", map: null, title: "", seq: 0, busy: false, timer: null,
    shown: NOTHING_SHOWN, mine: {}, hold: null };

  function smartMount(host, hooks) {
    smart.el = host;
    smart.hooks = hooks || {};
    wireEditor();
  }
  function smartHide() {
    if (!smart.el) return;
    smart.el.classList.add("hidden");
    smart.el.textContent = "";
    if (smart.hooks && smart.hooks.layout) smart.hooks.layout();
  }
  function smartFetch(title, row) {
    var seq = ++smart.seq;
    var url = "/api/instances/" + encodeURIComponent(title) + "/keys?dialog=" + (rowAsks(row) ? "1" : "0");
    fetch(url, { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (map) {
        if (seq !== smart.seq) return;
        smart.map = map;
        smart.title = title;
        smartPaint();
      });
  }
  // Re-read when the session, its activity or its dialog moved; repaint.
  function smartSync(force) {
    var h = smart.hooks;
    if (!smart.el || !h) return;
    var title = h.title && h.title();
    if (!title || !ui.layout || ui.layout.smart === false || !(h.onTerminal && h.onTerminal())) {
      smart.sig = "";
      smartHide();
      return;
    }
    var row = (h.row && h.row(title)) || {};
    var sig = smartSig(title, row);
    if (force || sig !== smart.sig) {
      smart.sig = sig;
      if (smart.title !== title) { smart.map = null; smart.shown = NOTHING_SHOWN; }
      if (row.activity === "working" || rowAsks(row)) smartFetch(title, row);
      else { smart.map = null; smart.title = title; }
    }
    smartPaint();
  }
  function smartPaint() {
    var h = smart.hooks || {};
    if (!smart.el) return;
    var title = h.title && h.title();
    var keys = (ui.layout && ui.layout.smart !== false && title === smart.title)
      ? smartView(smart.map, (h.row && h.row(title)) || {}, barSeqs(ui.layout)) : [];
    var asked = title === smart.title && smart.map && smart.map.dialog ? guardDialogFace(title, smart.map.dialog) : null;
    smart.shown = nextShowing(smart.shown, asked, { acted: function (k) { return !!smart.mine[k]; } });
    smartHold();
    if (!keys.length || !(h.onTerminal && h.onTerminal())) { smartHide(); return; }
    var was = !smart.el.classList.contains("hidden");
    smart.el.textContent = "";
    var map = smart.map;
    if (map.dialog && map.dialog.question) {
      var q = el("span", "sk-q", map.dialog.question);
      smart.el.appendChild(q);
    }
    keys.forEach(function (k) {
      var b = el("button", "sk sk-" + (k.kind || k.id) + (k.send === "answer" ? " sk-answer" : ""));
      b.type = "button";
      b.setAttribute("aria-label", smartName(k) + (k.label && k.label !== k.meaning ? " (" + k.label + ")" : ""));
      b.appendChild(el("span", "sk-m", k.meaning));
      b.appendChild(el("span", "sk-k", k.hint));
      b.disabled = smart.busy;
      b.addEventListener("pointerdown", function (ev) { ev.preventDefault(); });   // keep the keyboard up
      b.addEventListener("click", function () { smartTap(title, k); });
      smart.el.appendChild(b);
    });
    smart.el.classList.remove("hidden");
    if (!was && h.layout) h.layout();
  }
  // The answers dim for the guard's half second (the desktop's
  // [data-not-yet]); the Stop key never does.
  function smartHold() {
    var e = smart.el;
    if (!e) return;
    var left = smart.shown.face ? ANSWER_GUARD_MS - (Date.now() - smart.shown.at) : 0;
    clearTimeout(smart.hold);
    if (left <= 0) { e.removeAttribute("data-not-yet"); return; }
    e.setAttribute("data-not-yet", "");
    smart.hold = setTimeout(function () { e.removeAttribute("data-not-yet"); }, left);
  }
  function smartTap(title, k) {
    var h = smart.hooks || {};
    if (smart.busy) return;
    if (k.send === "pty") {
      if (h.send) h.send(k.bytes);
      return;
    }
    var map = smart.map;
    if (!map || !map.dialog || !h.answer) return;
    // The dialog came up, or became another one, a moment ago: this tap
    // answers nothing; when it replaced one not answered here, it says so.
    var v = pressVerdict(smart.shown);
    if (v !== "take") {
      if (v === "changed" && h.note) h.note(CHANGED_NOW);
      return;
    }
    smart.mine[smart.shown.face.key] = true;
    smart.busy = true;
    smartPaint();
    h.answer(title, map.dialog.id, k.keys, map.dialog.seq).then(function (out) {
      smart.busy = false;
      if (out && out.ok) {
        // Answered: the agent carries on; the next poll's row says what now.
        smart.map = null;
        smartHide();
        clearTimeout(smart.timer);
        smart.timer = setTimeout(function () { smartSync(true); }, 1500);
        return;
      }
      if (h.note && out && out.error) h.note(out.error);
      smartSync(true);
    });
  }

  return {
    STORE: STORE, LOCK_MS: LOCK_MS, BUILTIN: BUILTIN, DEFAULT_SHOWN: DEFAULT_SHOWN,
    defaults: defaults, normalize: normalize, shown: shown, move: move, arrowAfterMove: arrowAfterMove, setHidden: setHidden,
    addCustom: addCustom, removeCustom: removeCustom, keyInfo: keyInfo,
    comboSeq: comboSeq, modSeq: modSeq, modsStart: modsStart, tapMod: tapMod, release: release,
    seqFor: seqFor, typed: typed,
    smartView: smartView, barSeqs: barSeqs, smartSig: smartSig, rowAsks: rowAsks, smartName: smartName,
    guardDialogFace: guardDialogFace, nextShowing: nextShowing, pressVerdict: pressVerdict, NOTHING_SHOWN: NOTHING_SHOWN,
    // DOM
    mount: mount, render: render, press: press, onTyped: onTyped, resetMods: resetMods,
    ctrlHeld: ctrlHeld, setCtrl: setCtrl, openEditor: openEditor,
    smartMount: smartMount, smartSync: smartSync,
  };
})();

if (typeof window !== "undefined") window.MindFlockKeys = MindFlockKeys;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockKeys;
