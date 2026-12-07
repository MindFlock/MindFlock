/** followup/ui.js — DOM helpers shared by the pane (view.js) and the Add
 * dialog (add.js): the element builder, the stroke icon set (no emoji: they
 * render differently on every OS and read as noise), the verdict badge, the
 * quick "when" chips with a live preview box, and the request wrapper that
 * turns the server's {"error": …} body into a thrown Error.
 *
 * Plain DOM, no template strings with user data: every string a person or
 * an agent wrote goes in through textContent or an attribute. */

import { outcomeInfo, previewLine, PRIORITIES, PRIORITY_LABELS, QUICK_WHEN, verdictInfo } from "./model.js";

/** el("div", {class, text, onClick, dataset, …}, child, "text", [more]). */
export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [key, val] of Object.entries(attrs)) {
      if (val === undefined || val === null || val === false) continue;
      if (key === "class") node.className = val;
      else if (key === "text") node.textContent = val;
      else if (key === "dataset") Object.assign(node.dataset, val);
      else if (key === "for") node.htmlFor = val;
      else if (/^on[A-Z]/.test(key)) node.addEventListener(key.slice(2).toLowerCase(), val);
      else if (key.startsWith("aria-") || key.startsWith("data-") || key === "role") node.setAttribute(key, val === true ? "true" : val);
      else if (key in node) node[key] = val;
      else node.setAttribute(key, val === true ? "" : val);
    }
  }
  append(node, children);
  return node;
}

export function append(node, children) {
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (Array.isArray(child)) append(node, child);
    else if (child instanceof Node) node.appendChild(child);
    else node.appendChild(document.createTextNode(String(child)));
  }
  return node;
}

// 24×24, stroke-only, currentColor — drawn at 14–16px next to text.
const ICONS = {
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  agent: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/><path d="M8 10.5h5M10.5 8v5"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  terminal: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M7 10l3 2.5L7 15M12.5 15.5h4.5"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  cross: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  question: '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .8-1 1.5v.6"/><path d="M12 16.8v.2"/>',
  warning: '<path d="M12 4l9 15.5H3z"/><path d="M12 10v4.5M12 17v.2"/>',
  chevron: '<path d="M9 6l6 6-6 6"/>',
  caret: '<path d="M7 10l5 5 5-5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  session: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 10l3 2-3 2M12 15h5"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1"/><path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
  play: '<path d="M8 5.5v13l10-6.5z"/>',
  repeat: '<path d="M4 11V9a3 3 0 0 1 3-3h12l-3-3M20 13v2a3 3 0 0 1-3 3H5l3 3"/>',
  reopen: '<path d="M4 12a8 8 0 1 0 2.34-5.66"/><path d="M4 4v5h5"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
};

export function icon(name, cls) {
  const span = document.createElement("span");
  span.className = "mfx-fu-icon" + (cls ? " " + cls : "");
  span.setAttribute("aria-hidden", "true");
  span.innerHTML =
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">' +
    (ICONS[name] || "") +
    "</svg>";
  return span;
}

/** The app's request, with a body-level {"error": …} turned into a throw and
 * a readable message on every failure. */
export async function call(api, path, opts) {
  const r = await api.request(path, opts);
  if (r && typeof r === "object" && typeof r.error === "string" && r.error) throw new Error(r.error);
  return r;
}

export function errText(err) {
  if (!err) return "unknown error";
  return (err && err.message) || String(err);
}

/** The session the person is looking at (host level 2), or "". */
export function focusedSession(api) {
  try {
    const f = api.ui && api.ui.focusedSession;
    const s = typeof f === "function" ? f() : null;
    return typeof s === "string" ? s : "";
  } catch (_) {
    return "";
  }
}

/** Is this element a text-entry field (where every key is the person's)? */
export function isTextEntry(node) {
  if (!node || !node.tagName) return false;
  if (node.isContentEditable) return true;
  if (node.tagName === "TEXTAREA" || node.tagName === "SELECT") return true;
  if (node.tagName !== "INPUT") return false;
  const t = (node.type || "text").toLowerCase();
  return !["checkbox", "radio", "button", "submit", "reset", "range", "color", "file"].includes(t);
}

/** Grow a textarea with its content, up to its CSS max-height. */
export function autoGrow(ta) {
  const fit = () => {
    ta.style.height = "auto";
    ta.style.height = ta.scrollHeight + 2 + "px";
  };
  ta.addEventListener("input", fit);
  requestAnimationFrame(fit);
  return fit;
}

/** The verdict pill: icon + label, coloured by tone. */
export function verdictBadge(verdict) {
  const v = verdictInfo(verdict);
  return el("span", { class: "mfx-fu-badge is-" + v.tone, title: v.words }, icon(v.icon), el("span", { text: v.label }));
}

/** The closed-outcome pill. */
export function outcomeBadge(outcome) {
  const o = outcomeInfo(outcome);
  return el("span", { class: "mfx-fu-badge is-" + o.tone }, icon(o.icon), el("span", { text: o.label }));
}

/** High / Normal / Low as a three-button switch. `onPick(tier)`. */
export function prioritySwitch(current, onPick) {
  return el(
    "div",
    { class: "mfx-fu-seg", role: "group", "aria-label": "Priority" },
    PRIORITIES.map((t) =>
      el("button", {
        class: "mfx-fu-seg-btn is-" + t + (current === t ? " is-on" : ""),
        type: "button",
        text: PRIORITY_LABELS[t],
        "aria-pressed": current === t ? "true" : "false",
        onClick: (e) => {
          e.stopPropagation();
          onPick(t);
        },
      })
    )
  );
}

/** A "when" picker: the quick chips, a free text box and a live preview
 * line from GET /api/followups/when (debounced; the newest answer wins).
 *
 *   whenPicker(api, {value, placeholder, onEnter, keyPrefix, every})
 *     → {node, input, value(), refresh(), dispose()}
 *
 * `every()` (optional) returns the repeat text so the preview can say
 * "then every 6h". A chip fills the box and previews at once. */
export function whenPicker(api, opts) {
  const o = opts || {};
  let seq = 0;
  let timer = null;
  let disposed = false;
  const preview = el("div", { class: "mfx-fu-preview", "aria-live": "polite" });
  const input = el("input", {
    class: "mfx-fu-input mfx-fu-when-input",
    type: "text",
    value: o.value || "",
    placeholder: o.placeholder || "e.g. tomorrow 9am, in 3h, friday 4pm",
    "aria-label": "When to check",
    maxLength: 200,
    "data-key": o.keyPrefix ? o.keyPrefix + ":when" : null,
    onInput: () => {
      markChips();
      schedule(250);
    },
    onKeydown: (e) => {
      if (e.key === "Enter" && !e.isComposing && typeof o.onEnter === "function") {
        e.preventDefault();
        o.onEnter(e);
      }
    },
  });
  const chips = el(
    "div",
    { class: "mfx-fu-chips", role: "group", "aria-label": "Quick times" },
    QUICK_WHEN.map((q) =>
      el("button", {
        class: "mfx-fu-chip-btn",
        type: "button",
        text: q.label,
        "data-key": o.keyPrefix ? o.keyPrefix + ":chip:" + q.when : null,
        dataset: { when: q.when },
        onClick: (e) => {
          e.stopPropagation();
          input.value = q.when;
          markChips();
          schedule(0);
        },
      })
    )
  );
  const node = el("div", { class: "mfx-fu-when" }, chips, el("div", { class: "mfx-fu-when-row" }, icon("clock", "mfx-fu-when-icon"), input), preview);

  /** The chip whose text is in the box lights up; typing clears it. */
  function markChips() {
    const text = input.value.trim();
    for (const b of chips.children) b.classList.toggle("is-on", b.dataset.when === text);
  }

  function schedule(ms) {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      void run();
    }, ms);
  }

  async function run() {
    const text = input.value.trim();
    const every = typeof o.every === "function" ? (o.every() || "").trim() : "";
    if (!text && !o.defaultText) {
      preview.textContent = "";
      preview.className = "mfx-fu-preview";
      return;
    }
    const mine = ++seq;
    let reply;
    try {
      reply = await api.request("/api/followups/when?text=" + encodeURIComponent(text || o.defaultText) + (every ? "&every=" + encodeURIComponent(every) : ""));
    } catch (err) {
      reply = { ok: false, error: errText(err) };
    }
    if (disposed || mine !== seq) return;
    const p = previewLine(reply, new Date());
    preview.className = "mfx-fu-preview" + (p.ok ? "" : " is-error");
    // replaceChildren would print a null child as the text "null".
    preview.replaceChildren(
      ...[
        p.ok ? icon("check") : icon("warning"),
        el("span", { text: (p.ok && !text && o.defaultText ? "Default: " : "") + p.text }),
        p.more ? el("span", { class: "mfx-fu-muted", text: " · " + p.more }) : null,
      ].filter(Boolean)
    );
  }

  markChips();
  if (input.value || o.defaultText) schedule(0);
  return {
    node,
    input,
    value: () => input.value.trim(),
    refresh: () => schedule(150),
    dispose() {
      disposed = true;
      if (timer) clearTimeout(timer);
    },
  };
}
