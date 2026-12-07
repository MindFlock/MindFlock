/** followup/add.js — the Add dialog (surface "add").
 *
 * The four questions of a follow-up, in the order a person thinks them:
 * what did you make, what do you want to find out, when should we look, how
 * should we look. The rest (what "worked" means, the baseline, where to
 * measure, links, priority) sits folded under "Make the check sharper" — it
 * makes an agent's verdict better but is never required.
 *
 * `host.ctx` may carry {session, fromSession, title, question}: the
 * `todo.followup-session` command passes the focused session, shown as a
 * "from <session>" chip (the server fills repo, branch and PR from it).
 * Without one, "Made in" offers the sessions (the one in view preselected)
 * or a folder: an agent check needs to know where to look.
 *
 * Keys: Enter in the title moves on to the question (never submits by
 * accident); Ctrl/Cmd+Enter anywhere submits; Esc closes. A 400 from the
 * server shows next to the field it names, else in the status line. */

import { autoGrow, call, el, errText, focusedSession, icon, prioritySwitch, whenPicker } from "./ui.js";
import { buildCreateBody, errorField, MODES, relTime } from "./model.js";

export function renderAdd(api, host) {
  const root = host.el;
  root.classList.add("mfx-fu-dialog-root");
  const ctx = host.ctx && typeof host.ctx === "object" ? host.ctx : {};
  let disposed = false;
  let busy = false;
  let mode = "agent";
  let priority = "normal";
  let session = typeof ctx.session === "string" ? ctx.session : "";
  const errs = {};

  try {
    host.setTitle(session ? "Add a follow-up · from " + session : "Add a follow-up");
  } catch (_) {
    /* host gone */
  }

  // --- fields -----------------------------------------------------------------
  const title = el("input", {
    class: "mfx-fu-input mfx-fu-big",
    type: "text",
    maxLength: 200,
    value: typeof ctx.title === "string" ? ctx.title : "",
    placeholder: "e.g. Halved the Decodo request rate",
    "aria-label": "What did you make or change?",
    onKeydown: (e) => {
      if (e.key === "Enter" && !e.isComposing && !(e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        question.focus();
      }
    },
  });
  const question = el("textarea", {
    class: "mfx-fu-textarea",
    rows: 2,
    maxLength: 2000,
    value: typeof ctx.question === "string" ? ctx.question : "",
    placeholder: "e.g. Did errors stay flat while traffic halved?",
    "aria-label": "What do you want to find out?",
  });
  autoGrow(question);

  const repeatOn = el("input", { type: "checkbox", "aria-label": "Repeat the check", onChange: () => drawRepeat() });
  const every = el("input", { class: "mfx-fu-input mfx-fu-narrow", type: "text", value: "6h", maxLength: 10, "aria-label": "Repeat every", onInput: () => when.refresh() });
  const maxChecks = el("input", { class: "mfx-fu-input mfx-fu-narrow", type: "number", min: 1, max: 100, value: "5", "aria-label": "Up to how many checks" });
  const repeatFields = el("span", { class: "mfx-fu-repeat-fields" }, "every", every, "up to", maxChecks, "checks");
  const when = whenPicker(api, {
    value: "",
    defaultText: "tomorrow",
    placeholder: "tomorrow (default), in 3h, friday 4pm, 2026-12-08 14:00",
    every: () => (repeatOn.checked ? every.value : ""),
  });
  const repeatRow = el("label", { class: "mfx-fu-repeat" }, repeatOn, el("span", { text: "Repeat" }), repeatFields);
  function drawRepeat() {
    repeatFields.hidden = !repeatOn.checked;
    when.refresh();
  }
  drawRepeat();

  const modeBox = el("div", { class: "mfx-fu-modes", role: "radiogroup", "aria-label": "How should we check?" });
  const command = el("textarea", { class: "mfx-fu-textarea mfx-fu-mono", rows: 2, maxLength: 8000, placeholder: "e.g. uv run pytest tests/integration -q", "aria-label": "Command" });
  const cwd = el("input", { class: "mfx-fu-input", type: "text", maxLength: 1000, placeholder: "Run in (optional; default: the repo)", "aria-label": "Working directory" });
  const preferOrigin = el("input", { type: "checkbox", checked: true });
  const commandBox = el("div", { class: "mfx-fu-mode-extra" }, command, cwd, el("p", { class: "mfx-fu-hint", text: "Runs with sh -c, up to 10 minutes. Exit 0 means it worked. The output is the evidence." }));
  const originBox = el("label", { class: "mfx-fu-check-line" }, preferOrigin, el("span", { class: "mfx-fu-origin-text" }));

  function drawModes() {
    modeBox.replaceChildren(
      ...MODES.map((m) =>
        el(
          "button",
          {
            class: "mfx-fu-mode" + (mode === m.id ? " is-on" : ""),
            type: "button",
            role: "radio",
            "aria-checked": mode === m.id ? "true" : "false",
            onClick: () => {
              mode = m.id;
              drawModes();
              if (mode === "command") command.focus();
            },
          },
          el("span", { class: "mfx-fu-mode-icon" }, icon(m.icon)),
          el("span", { class: "mfx-fu-mode-label", text: m.label }),
          el("span", { class: "mfx-fu-mode-hint", text: m.hint })
        )
      )
    );
    commandBox.hidden = mode !== "command";
    whereBox.hidden = mode !== "agent" || !!session;
    originBox.hidden = mode !== "agent" || !session;
    originBox.querySelector(".mfx-fu-origin-text").textContent = "Ask " + (session || "the session") + " first (it has the context); else a new read-only agent";
  }

  const success = el("textarea", { class: "mfx-fu-textarea", rows: 2, maxLength: 2000, placeholder: "e.g. 4xx rate at or below last week's, volume about half", "aria-label": "What does worked look like?" });
  const baseline = el("textarea", { class: "mfx-fu-textarea", rows: 2, maxLength: 4000, placeholder: "e.g. Last week: 1.2M requests a day, 0.8% 4xx", "aria-label": "What does it look like now?" });
  const how = el("textarea", { class: "mfx-fu-textarea", rows: 2, maxLength: 8000, placeholder: "e.g. Grafana dashboard X, panel Y; or uv run scripts/stats.py", "aria-label": "Where to look, how to measure" });
  const links = el("textarea", { class: "mfx-fu-textarea", rows: 2, placeholder: "One per line; a pull-request link becomes the PR", "aria-label": "Links and PR" });
  [success, baseline, how, links].forEach(autoGrow);
  const prioSlot = el("span");
  function drawPriority() {
    prioSlot.replaceChildren(
      prioritySwitch(priority, (p) => {
        priority = p;
        drawPriority();
      })
    );
  }
  drawPriority();
  const sharper = el(
    "details",
    { class: "mfx-fu-sharper" },
    el("summary", { class: "mfx-fu-sharper-head" }, icon("chevron", "mfx-fu-sharper-caret"), "Make the check sharper", el("span", { class: "mfx-fu-muted", text: " (optional)" })),
    field("success", "What does “worked” look like?", success),
    field("baseline", "What does it look like now?", baseline),
    field("how", "Where to look / how to measure", how),
    field("links", "Links / PR", links),
    field("priority", "Priority", prioSlot)
  );

  // --- the "from <session>" chip --------------------------------------------------
  const fromSlot = el("div", { class: "mfx-fu-from-slot" });
  function drawFrom() {
    // A null child would print as "null": replaceChildren() alone clears.
    if (!session) {
      fromSlot.replaceChildren();
      return;
    }
    fromSlot.replaceChildren(
      el(
        "span",
        { class: "mfx-fu-chip is-session", title: "Made in " + session + ": repo, branch and PR come from it" },
        icon("session"),
        el("span", { class: "mfx-fu-chip-text", text: "from " + session }),
        el(
          "button",
          {
            class: "mfx-fu-chip-x",
            type: "button",
            "aria-label": "Not from " + session,
            title: "Not from this session",
            onClick: () => {
              session = "";
              drawFrom();
              drawModes();
              whereSel.value = NO_SESSION;
              folderBox.hidden = false;
              drawModes();
            },
          },
          icon("close")
        )
      )
    );
  }
  // --- "Made in": a session, or a folder ------------------------------------------
  const NO_SESSION = "";
  const whereSel = el("select", {
    class: "mfx-fu-input mfx-fu-where",
    "aria-label": "Made in which session?",
    onChange: () => pickWhere(whereSel.value),
  });
  const folder = el("input", {
    class: "mfx-fu-input",
    type: "text",
    maxLength: 1000,
    placeholder: "Folder an agent checks in, e.g. ~/MindFlock/app",
    "aria-label": "Folder to check in",
  });
  const folderBox = el("div", { class: "mfx-fu-folder" }, folder);
  const whereBox = el(
    "div",
    { class: "mfx-fu-mode-extra mfx-fu-where-box" },
    el("div", { class: "mfx-fu-sublabel", text: "Where should the agent look? Pick the session it was made in, or a folder." }),
    whereSel,
    folderBox
  );
  function fillWhere(titles, preselect) {
    const opts = [el("option", { value: NO_SESSION, text: "No session: use a folder" })];
    for (const t of titles) opts.push(el("option", { value: t, text: t }));
    whereSel.replaceChildren(...opts);
    whereSel.value = titles.includes(preselect) ? preselect : NO_SESSION;
    folderBox.hidden = !!whereSel.value;
  }
  function pickWhere(value) {
    folderBox.hidden = !!value;
    if (value) {
      session = value;
      drawFrom();
      drawModes();
    }
  }
  fillWhere([], "");
  call(api, "/api/instances")
    .then((rows) => {
      if (disposed) return;
      const titles = (Array.isArray(rows) ? rows : [])
        .map((r) => r && r.title)
        .filter((t) => typeof t === "string" && t && !t.startsWith("check-"))
        .sort((a, b) => a.localeCompare(b));
      fillWhere(titles, focusedSession(api));
      if (whereSel.value && !session) pickWhere(whereSel.value);
    })
    .catch(() => {
      /* no session list: the folder box still works */
    });
  drawFrom();
  drawModes();

  const status = el("div", { class: "mfx-fu-dialog-status", role: "status", "aria-live": "polite" });
  const submit = el("button", { class: "mfx-fu-btn is-primary", type: "button", title: "Ctrl+Enter", onClick: () => send() }, icon("eye"), el("span", { text: "Start watching" }));
  const cancelBtn = el("button", { class: "mfx-fu-btn", type: "button", text: "Cancel", onClick: () => host.close() });

  /** A labelled field with its own error line (filled from a server 400). */
  function field(name, label, control, extra) {
    const err = el("div", { class: "mfx-fu-field-error", role: "alert", hidden: true });
    errs[name] = { err, control };
    return el("div", { class: "mfx-fu-field", "data-field": name }, el("div", { class: "mfx-fu-label", text: label }), control, extra || null, err);
  }

  const form = el(
    "div",
    { class: "mfx-fu-dialog" },
    fromSlot,
    field("title", "What did you make or change?", title),
    field("question", "What do you want to find out?", question),
    field("when", "When should we check?", when.node, repeatRow),
    field("mode", "How should we check?", modeBox, [whereBox, originBox, commandBox]),
    sharper,
    status,
    el("div", { class: "mfx-fu-dialog-actions" }, el("span", { class: "mfx-fu-hint", text: "Ctrl+Enter to start" }), el("span", { class: "mfx-fu-spacer" }), cancelBtn, submit)
  );
  // Server errors naming these land in an existing field's slot.
  errs.every = errs.max_checks = errs.until = errs.when;
  errs.command = errs.cwd = errs.prefer_origin = errs.mode;
  errs.pr_url = errs.links;
  errs.repo_path = errs.session = errs.where = errs.mode;
  root.replaceChildren(form);

  function onKey(e) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      void send();
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      host.close();
    }
  }
  root.addEventListener("keydown", onKey);

  function clearErrors() {
    for (const k of Object.keys(errs)) {
      errs[k].err.hidden = true;
      errs[k].err.textContent = "";
    }
    status.textContent = "";
    status.classList.remove("is-error");
  }

  function showError(msg, name) {
    const slot = name && errs[name];
    if (slot) {
      if (sharper.contains(slot.err)) sharper.open = true;
      slot.err.textContent = msg;
      slot.err.hidden = false;
      const target = slot.control.matches && slot.control.matches("input, textarea") ? slot.control : slot.control.querySelector("input, textarea, button");
      if (target) target.focus();
    } else {
      status.textContent = msg;
      status.classList.add("is-error");
    }
  }

  async function send() {
    if (busy) return;
    clearErrors();
    const body = buildCreateBody({
      title: title.value,
      question: question.value,
      when: when.value(),
      repeat: repeatOn.checked,
      every: every.value,
      max_checks: maxChecks.value,
      mode,
      command: command.value,
      cwd: cwd.value,
      prefer_origin: preferOrigin.checked,
      success: success.value,
      baseline: baseline.value,
      how: how.value,
      links: links.value,
      priority,
      session,
    });
    if (!body.title) return showError("Say what you made or changed.", "title");
    if (!body.question) return showError("Say what you want to find out.", "question");
    if (body.mode === "command" && !body.command) return showError("Type the command to run.", "command");
    if (!session && folder.value.trim()) body.repo_path = folder.value.trim();
    if (body.mode === "agent" && !body.session && !body.repo_path)
      return showError("Pick the session it was made in, or a folder for the agent to check in.", "where");
    busy = true;
    submit.disabled = true;
    try {
      const r = await call(api, "/api/followups", { json: body });
      if (disposed) return;
      const f = r && r.followup;
      const next = f && f.schedule && f.schedule.next_at;
      try {
        if (api.ui && typeof api.ui.toast === "function") api.ui.toast("Watching “" + body.title + "”" + (next ? " · first check " + relTime(next, new Date()) : ""));
      } catch (_) {
        /* no toast */
      }
      host.close();
    } catch (err) {
      api.log.error("add", err);
      if (disposed) return;
      const msg = errText(err);
      showError(msg, errorField(msg));
    } finally {
      busy = false;
      if (!disposed) submit.disabled = false;
    }
  }

  setTimeout(() => {
    if (disposed) return;
    (title.value ? question : title).focus();
  }, 0);

  return {
    dispose() {
      disposed = true;
      when.dispose();
      root.removeEventListener("keydown", onKey);
      root.classList.remove("mfx-fu-dialog-root");
      root.replaceChildren();
    },
  };
}
