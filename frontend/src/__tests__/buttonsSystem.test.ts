/**
 * Every button in the app is the design system's (styles/system.css; see
 * components/ui/Button.tsx): `btn` plus a tier (`btn-primary`, `btn-secondary`,
 * `btn-ghost`, `btn-danger`; `btn-ghost btn-broken` for a small destructive
 * action), or a control that is not a push button at all — an icon, a tab, a
 * chip, a whole row, a menu item, a link in a sentence — named in ALLOWED
 * below with the reason. The owner pointed at bare, unstyled buttons three
 * times (Decisions' Left over, the help menu's dialogs), so this is a rule now,
 * not a fix per screenshot.
 *
 * A source scan, because rendering every surface is impractical: every
 * `<button` tag in components/, popout/ and extensions/ is read to its closing
 * `>` (multi-line tags included, braces and strings skipped) and its className
 * judged. It fails on a bare `<button type="button" onClick=…>` anywhere, and on
 * a home-made tier (`primary`, `danger`, `ghost`, `x-primary`, `x-danger`) — the
 * classes that imitated the system's tiers with a look of their own.
 */
import { describe, expect, it } from "vitest";
import { CSS, SRC, css } from "./sourceText";

/** Not a push button: a class that names a control with a look of its own. */
const ALLOWED: Record<string, string> = {
  linklike: "a link inside a sentence (styles: linklike), not a button",
  "ab-press": "an answer row of the one answer block: the terminal's own answer, its number, words and what it allows; the whole row is the button",
  "ab-all": "the answer block's Yes in all N: a row naming the sessions it answers",
  "home-leg-talk": "a session's name on its line in Home, drawn as the name: one press and Home's field talks to it",
  "home-talking-off": "icon ×: Home's field stops talking to that session (Best place)",
  "home-held-row": "a held part's place in Home: its number, the place and the router's reason; the whole row is the button, as an answer row",
  linkish: "a link inside a sentence, as linklike",
  "moved-hint-link": "the link inside a one-line 'moved' note",
  "often-open": "an Often used project's chip: starts a session in that project",
  "often-live": "the 'N open' part of that chip: goes to the open session",
  "often-icon": "that chip's small icons (show only it, don't show)",
  "ask-x": "icon ×: closes Ask how it works",
  "ask-starter": "a suggested question, drawn as a pill",
  "shortcuts-close": "icon ×: closes the shortcut sheet",
  "shortcut-add": "18px icon + on a shortcut row",
  "shortcut-reset": "18px icon ↺ on a shortcut row",
  "kb-keys": "a Settings › Keyboard row's keys, drawn as key chips: click, then press new ones",
  "hint-dismiss": "icon ×: dismisses a hint",
  "tour-btn": "the round ? beside the Overview's toolbar that opens its guide",
  "dlg-tab": "a dialog's tab strip (ui/DialogTabs)",
  "infotip-btn": "the ? beside a title (InfoTip)",
  "dc-session": "the deck card's session name, a link to it",
  "dc-row": "a choice card's answer: a whole row with its key, the first one filled",
  "home-need-btn": "a row of what needs you on Home (decisions/HomeNeeds), as a Needs you queue row: opens that card",
  "home-need-more": "the line under Home's needs rows, \"and 3 more\": opens Needs you",
  "home-fold": "Home's folded thread, one whole row: brings the thread back",
  "dc-fold": "a decision card's fold title: opens that fold",
  "dcr-file": "a check card's changed file, a whole row: opens its diff in the card",
  "fv-hit": "a file view search result, a whole row (file:line and the line's text): opens the file there",
  "fv-ln": "a line number in the file view's gutter: picks that line (Shift extends) for Edit",
  "dc-far-chip": "the check card's How far it goes chip: opens its five ends",
  "dc-q-btn": "a row of the Needs you queue: shows that card",
  "cd-row": "a Couldn't do row: the whole row picks it",
  "rv-row": "a Ready to check row: the whole row picks it",
  "pj-row-main": "a project's row on Projects (projects/ProjectsList): its mark, name, state word, one line and count; the whole row opens it",
  "pj-rail-row": "a project in the Projects page's left rail (projects/ProjectsPage): the whole row opens it",
  "pj-work-open": "a session's row on a project's page (projects/ProjectView): its name stretches over the row, which opens the session",
  "rv-x": "icon ×: the check card's close",
  "set-nav-item": "Settings' side navigation, one entry per screen",
  "set-nav-back": "Settings page nav's first row: ← Back to your flock",
  "set-nav-finish": "Settings page nav's Finish setting up row: the whole row opens the checklist",
  "set-page-crumb-link": "a Settings page crumb's section name, a link back to it",
  "set-drill": "a Settings section's drill-in row (System logs ›): the whole row opens it",
  "notif-mx-open": "a Notifications matrix row's group name (Sessions · 6 ›): opens that group's events",
  "voice-chip-x": "icon × on a word chip",
  "usage-period": "a segmented choice (7d / 30d, People / Clicks)",
  "accent-swatch": "a colour or theme swatch you pick",
  vchip: "a verify chip (the check's state, drawn as a chip)",
  "logs-path": "a file path shown as a link that opens its folder",
  "nt-chip": "a pick-one chip (a folder, a template, a repo) in a chip row",
  "nf-where-chip": "a 'where it works' chip, as nt-chip",
  "flag-chip": "a flag you toggle, drawn as a chip",
  "nf-general-door": "the New dialog's one-sentence door: a whole card you press",
  "nt-act": "a template chip's small icon actions (▶ run, ⏰ schedule)",
  "ui-dlg-x": "icon ×: ui/Dialog's close, the one close of every dialog (SPEC §4.7)",
  "ui-toast-x": "icon ×: dismisses a ui/Toast",
  "ui-toast-more": "the line under the toasts, \"2 more · see them\": opens the bell on the folded ones",
  "ui-sheet-grab": "ui/Sheet's grab handle: tap or drag down to close the phone sheet",
  "yl-grip": "an idea's grip on Your list (work/IdeasTab): drag it, or ↑ ↓ on it, to reorder",
  "ui-chip-x": "icon × on a ui/Chip: takes it out",
  "ui-picker": "the ui/Picker's 32 px field: shows the value, opens its list",
  "ui-card-more": "a ui/Card's More options fold line: opens the fold",
  "pl-hit": "a stop on the full route line (routes/ProgressLine): opens its popover",
  "re-item": "a saved route in Routes › Saved's list (routes/RouteList): the whole row picks it",
  "re-list-more": "More built-in routes (N) in Routes › Saved's list (routes/RouteList): opens the fold, a quiet row like a heading",
  "re-row-main": "a stop row of the route editor (routes/RouteEditor): the whole row opens its settings",
  "rl-name": "a session's name on a Routes › Running row (routes/RunningList): opens or closes its full line",
  "rpt-key": "a phase chip in Reports › Work's legend (reports/WorkTab): shows or hides, counts or leaves out that phase",
  "rpt-unit-head": "a unit of work's head line in Reports › Work (reports/WorkTab): opens or closes its detail",
  "re-plus-btn": "icon + between two stop rows of the route editor: adds a stop there",
  "re-more-toggle": "the route editor's More settings fold line: opens the fold",
  "wb-wrong": "the work box's 'Wrong one?' link in a destination's detail line: opens the other sessions",
  "tbx-more": "the top box's last line: 'Or send all of it to one place' / 'Everything you have sent…' — a whole-width text row",
  "rzd-x": "icon ×: removes a zone",
  "dlg-filter-clear": "icon ×: clears a filter box",
  "dlg-sort-dir": "icon ↑/↓: flips a sort",
  "rt-step-btn": "a number stepper's − / +",
  "rt-seg-opt": "one option of a segmented control (rt-seg)",
  "ask-opt": "an answer option of the ask pop-up: a whole-row choice",
  "prompt-card-main": "a saved prompt card: the whole card pastes it",
  "prompt-card-expand": "icon ⋮ on a prompt card",
  "prompt-card-del": "icon ✕ on a prompt card",
  "rb-item": "a folder row in the folder browser",
  "setup-chip": "the sidebar footer's 'Finish setting up · N' chip: opens the checklist",
  "fs-row": "a Finish setting up item (setup/SetupChip): the whole row opens where it is set up",
  "fr-agent": "an agent tile (Settings › Coding CLI, styled by firstrun/stepAgent.css): the whole tile picks that agent",
  "chip-noagent": "a pane's 'agent missing' status chip",
  "notif-waiting": "the bell's 'waiting in Decisions' line: a whole row",
  "path-cand": "a Tab-completion candidate chip",
  "psv-tab": "the session viewer's tab strip",
  "psv-file": "a file row in the session viewer",
  "fpw-close": "icon ✕: closes the folder window",
  "fa-opt": "an answer option of a pane's answer strip: the prompt's own choice",
  "fa-open": "icon ↗: opens the prompt",
  "tb-item": "a top-bar item (the top bar's own look)",
  "mf-bar-btn": "an item of the upper, lower or bottom bar: quiet text or an icon (components/bars/bars.css)",
  "lb-tab": "a view tab of the lower bar's loop (role=tab; LowerBar.css)",
  "lb-chev": "the lower bar's ▾ beside Terminals: Panes on screen (LowerBar.css)",
  "tb-brand": "the upper bar's logo and wordmark: What's new (TopBar.css)",
  "tb-box": "the upper bar's top box slot: a field-like box, not a push button (TopBar.css)",
  "mf-wb": "a window button – □ ✕ at the upper bar's right end: the OS title bar's own look, full bar height (WindowControls.css)",
  "mf-agents-row": "a session waiting to start in the bottom bar's Your agents popover: the whole row opens it (bars/items/fleet)",
  "cm-linkbtn": "a link-style choice inside a code map sentence",
  "cm-chip": "a code map filter chip",
  "cm-row": "a code map list row: the whole row opens it",
  "cm-row-act": "a code map row's inline action, sized to the row and shown on hover",
  "cm-fence": "a fence path chip in the code map",
  "cm-seg-opt": "one option of the code map's segmented rule control",
  "ct-link": "a link-style action in the code map's status line",
  "ct-x": "icon ×: dismisses a code map toast",
  "ct-close": "icon ×: closes a code map card",
  "ct-tog": "a code map fold toggle (▸ / ▾)",
  "ct-act-row": "a code map activity row: the whole row opens it",
  "ct-chip": "a code map name chip",
  "ct-bix-q": "icon ? « »: the bird index's head icons",
  "ct-rail-tile": "a bird index summary tile",
  "ct-rail-row": "a bird index session row",
  "ct-bix-follow": "a bird index follow row",
  "ct-bix-more": "a bird index fold caret",
  "ct-bix-sub": "a bird index sub-session row",
  "ct-bix-file": "a bird index file row",
  "ct-rule-go": "a bird index rule row",
  "ct-bix-risk-tog": "the bird index's 'Could break' toggle",
  "ct-bix-atrisk": "the bird index's 'most at risk' row",
  "ct-bix-zb": "a bird index zoom sign (+ / −)",
  "ct-bix-fname": "a bird index folder row",
  "ct-bix-allf": "a link-style 'show all folders'",
  "hub-chip": "a Shared files filter chip",
  "hub-link": "a link-style action in a Shared files sentence",
  "hub-notice-x": "icon ✕: dismisses the Shared files notice",
  "hub-thumb-btn": "an image thumbnail you press to open",
  "hub-name-btn": "an item's name, pressed to open it",
  "hub-ref": "an item's ref code chip (press to copy)",
  "hub-pin-btn": "icon 📌: pins an item",
  "hub-att-x": "icon ✕: drops an attachment",
  "hub-attach-btn": "icon 📎: the composer's attach",
  "diff-file-map": "a Diff toolbar tool (icon + word), the toolbar's own look",
  "fl-stopmenu-item": "a menu item (the Sky's stop menus)",
  "mf-mrow": "the one menu row (ui/Menu, float.css) as a button: the Canvas's search lists (QuickAdd, PlacePicker)",
  "sky-tool-on": "the Sky: secondary (Sky.css)",
  "sky-zoom-btn": "the Sky: secondary, segmented (Sky.css)",
  "sky-stop-chip": "the Sky: quiet (StopShelf.css: no border or fill at rest)",
  "fl-pick": "the Sky: chip",
  "fl-toggle": "the Sky: chip, a switch",
  "sky-ready-run": "the Sky: chip, a ready chain's ▶ Run pill (SkyChain.css)",
  "fl-icon-btn": "the Sky: quiet",
  "fl-gap-add": "the Sky: quiet, accent-edged (FlywayCanvas.css)",
  "skl-card-fold": "the Sky: quiet (SkyLine.css)",
  "sky-lane-toggle": "the Sky: quiet (IntakeLane.css)",
  "sky-lane-more": "the Sky: quiet (IntakeLane.css)",
  "sky-lane-rail-icon": "the Sky: quiet, a kind badge (IntakeLane.css)",
  "sky-shelf-fold": "the Sky: quiet, a tab (StopShelf.css)",
  "sky-drawer-tab": "the Sky: quiet, a tab (Sky.css)",
  "sky-perch-name": "the Sky: link, a name (Sky.css)",
  "fl-strip-line": "the Sky: link, a strip's line (Flights.css)",
  "sky-start-on": "the Sky: link, quiet: a ready chain's start-on line (SkyChain.css)",
  "fl-check-row": "the Sky: a card row (Flights.css)",
  "fl-palette-item": "the Sky: a palette card (StopParts.css)",
  "vf-who-opt": "the Sky: a Verify stop's who-checks choice card (StopParts.css)",
  "rn-add": "icon +: adds a review note on a diff line",
  "rn-link": "a link-style action in a review note",
  "voice-cmds-close": "icon ×: closes the voice commands sheet",
  "assist-close": "icon ×: closes the assistant strip",
  "assist-chip": "an assistant result chip (press to open)",
  "chat-launcher": "the chat dock's launcher pill",
  "chat-pill": "a chat window's pill in the dock",
  "chat-btn": "icon ▁ / ×: a chat window's head icons",
  "bh-text-toggle": "a behavior's text, pressed to unclamp it",
  "bh-caret": "a behavior row's fold caret",
  "acct-chip": "the pane head's account chip",
  "qi-send": "icon ▶: a queued prompt's send",
  "qi-edit": "icon ✎: a queued prompt's edit",
  "qi-add-above": "icon +↑: adds a prompt above",
  "qi-add-below": "icon +↓: adds a prompt below",
  "qi-del": "icon ✕: removes a queued prompt",
  "od-link": "a session name in the order diagram, a link",
  "team-name": "a worker's name in a lead's Team tab, a link to it",
  "team-close-btn": "closing a lead: a whole-row choice with what it does under it (the lead only / the lead and its workers)",
  "hist-find-btn": "icon ↑ / ↓: history find's previous / next",
  "cz-move-btn": "icon ↑ / ↓: moves a Customize row",
  "cz-preview-tab": "a tab in Customize's (inert) pane head preview",
  "tile-take-control": "Take control beside the tile head's Watching ▾ chip, a link (T-163)",
  "row-l2-link": "a sidebar row's line-2 action link: Start anyway, Wake, Commit… (T-163)",
  "guest-pill": "a guest's pill in the pane head",
  "tk-bucket-toggle": "an Incoming work group's fold toggle (the whole head row)",
  "ik-detail-btn": "an Incoming work group's detail line, link-style",
  "tk-bucket-x": "icon ✕: removes an Incoming work group",
  "pr-open-chip": "an open PR chip",
  "repo-chip-x": "icon ✕: removes a repo chip",
  "pr-open-ref": "a PR reference, link-style",
  act: "a pane head's toolbar action (the head's own icon look)",
  nextstep: "a pane head's next-step pill",
  "prompt-pin-mark": "icon ❯: the pinned prompt's mark",
  "bl-dur": "a duration chip in the pane's block menu",
  "pane-find-opt": "a pane find bar option toggle",
  "pane-find-btn": "icon ↑ ↓ ×: a pane find bar's controls",
  "map-arrived-x": "icon ×: hides the Map tab that arrived by itself, inside the pane's tab strip",
  "diff-reload": "icon ↻: reloads the diff",
  "diff-mode-opt": "one option of the Diff tab's segmented mode control",
};

/** The older spellings of the tiers, the same rules (styles/system.css). */
const OLD_SPELLINGS: Record<string, string> = {};

describe("one close", () => {
  it("a hand-drawn panel's × is the dialog's (ui-dlg-x, the x icon at 16, “Close · Esc”)", () => {
    for (const [f, cls] of [
      ["components/helpAsk/AskHelp.tsx", "ask-x"],
      ["components/palette/ShortcutsSheet.tsx", "shortcuts-close"],
      ["components/flights/SkyShortcuts.tsx", "sky-keys-close"],
      ["components/FolderPickerWindow.tsx", "fpw-close"],
    ]) {
      const t = SRC[f];
      expect(t, f).toContain('"ui-dlg-x ' + cls + '"');
      expect(t, f).toMatch(new RegExp('"ui-dlg-x ' + cls + '"[\\s\\S]{0,200}title="Close[^"]*· Esc"[\\s\\S]{0,120}<Icon name="x" size=\\{16\\} />'));
    }
  });
});

describe("one secondary button", () => {
  it("the old test-btn is gone with its last use: every outline button is btn btn-secondary", () => {
    const left = Object.entries(SRC).filter(([, t]) => /(?<![\w-])test-btn(?![\w-])/.test(t)).map(([p]) => p);
    const rules = Object.entries(CSS).filter(([, t]) => /\.test-btn\b/.test(t)).map(([p]) => p);
    expect(left).toEqual([]);
    expect(rules).toEqual([]);
  });
});

/** Roles whose buttons are not push buttons: a menu's items, a tab strip, a
 * listbox's options, a radio group's or a switch's parts. */
const ROLES = /\brole=["{]+"?(menuitem|menuitemradio|menuitemcheckbox|tab|option|radio|switch)\b/;

/**
 * TEMPORARY: files being changed by other sessions right now, left out so
 * neither side conflicts. Each comes back under the rule once that work lands;
 * delete its line then.
 */
const SKIPPED: Record<string, string> = {
  "components/feedback/FeedbackDialog.tsx": "its footer was fixed on another branch and is being edited there (already compliant)",
  "components/sidebar/": "outside this change's reach: another session is changing it",
  "components/grid/ThreadTab.tsx": "being changed by another session",
  "components/grid/RunLeadPanel.tsx": "being changed by another session",
  "components/usage/": "its strings are being reworded by another session",
  "components/LongCommandNotice.tsx": "being changed by another session",
};

const ROOTS = /^(components|popout|extensions)\//;

/** Comments blanked to spaces (a `<button>` in a comment is not a button). */
const blank = (s: string): string =>
  s.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, " ")).replace(/(^|[ \t])\/\/[^\n]*/gm, (m) => m.replace(/[^\n]/g, " "));

/** The index of the `>` that closes the tag opened before `i`: braces and
 * strings inside the tag are skipped, so `onClick={() => a > b}` does not end it. */
export function tagEnd(s: string, i: number): number {
  let depth = 0;
  let q: string | null = null;
  for (; i < s.length; i++) {
    const c = s[i];
    if (q) {
      if (c === "\\") i++;
      else if (c === q) q = null;
    } else if (c === '"' || c === "'" || (c === "`" && depth > 0)) q = c;
    else if (c === "{") depth++;
    else if (c === "}") depth--;
    else if (c === ">" && depth === 0) return i;
  }
  return i;
}

/** The className value of a tag: `"…"` or the balanced `{…}`. */
export function classValue(tag: string): string | undefined {
  const m = /\bclassName=/.exec(tag);
  if (!m) return undefined;
  const i = m.index + m[0].length;
  if (tag[i] === '"') return tag.slice(i, tag.indexOf('"', i + 1) + 1);
  let d = 0;
  let q: string | null = null;
  for (let j = i; j < tag.length; j++) {
    const c = tag[j];
    if (q) {
      if (c === "\\") j++;
      else if (c === q) q = null;
    } else if (c === '"' || c === "'" || c === "`") q = c;
    else if (c === "{") d++;
    else if (c === "}" && --d === 0) return tag.slice(i, j + 1);
  }
  return tag.slice(i);
}

/** Every class a className value can carry: its string literals' words (a
 * comparison's right-hand string, `x === "on"`, is a value, not a class). */
export function classesIn(value: string): Set<string> {
  const v = value.replace(/[!=]==?\s*("[^"]*"|'[^']*')/g, "");
  const out = new Set<string>();
  for (const m of v.matchAll(/"([^"]*)"|'([^']*)'|`([^`]*)`/g)) {
    const text = m[1] ?? m[2] ?? (m[3] || "").replace(/\$\{[^}]*\}/g, " ");
    for (const w of text.split(/\s+/)) if (w) out.add(w);
  }
  return out;
}

const HOME_MADE = (c: string) => c === "primary" || c === "danger" || c === "ghost" || (/-(primary|danger)$/.test(c) && !c.startsWith("btn-"));

/** Why a button's className is not the system's, or "" when it is. */
export function verdict(value: string | undefined): string {
  if (value === undefined) return "no class at all";
  if (/\b(btnClass|stateChipClass|chipClass)\(/.test(value)) return "";
  const t = classesIn(value);
  if (t.has("btn-primary") || (t.has("btn") && (t.has("btn-secondary") || t.has("btn-ghost") || t.has("btn-danger")))) return "";
  if ([...t].some((c) => c in ALLOWED)) return "";
  const home = [...t].filter(HOME_MADE);
  if (home.length) return "a home-made tier (" + home.join(" ") + "): use btn + btn-primary / btn-secondary / btn-ghost / btn-danger";
  if ([...t].some((c) => c in OLD_SPELLINGS)) return "";
  return "no tier: " + ([...t].join(" ") || value);
}

/** Every `<button` of one file that is not the system's: [line, why, tag]. */
export function offenders(source: string): [number, string, string][] {
  const s = blank(source);
  const out: [number, string, string][] = [];
  for (const m of s.matchAll(/<button\b/g)) {
    const start = m.index!;
    const tag = s.slice(start, tagEnd(s, start + 7) + 1);
    let value = classValue(tag);
    // `{...props}` / `className={cls}`: the object's or the constant's class.
    const spread = /\{\.\.\.(\w+)\}/.exec(tag);
    if (value === undefined && spread) {
      const defs = [...s.slice(0, start).matchAll(new RegExp("const " + spread[1] + "\\s*=\\s*\\{\\s*className:\\s*([^\\n]+)", "g"))];
      if (defs.length) value = defs[defs.length - 1][1];
    }
    const ident = value && /^\{(\w+)\}$/.exec(value);
    if (ident) {
      const defs = [...s.slice(0, start).matchAll(new RegExp("const " + ident[1] + "\\s*=\\s*([^\\n;]+)", "g"))];
      if (defs.length) value = defs[defs.length - 1][1];
    }
    const why = ROLES.test(tag) ? "" : verdict(value);
    if (why) out.push([s.slice(0, start).split("\n").length, why, tag.replace(/\s+/g, " ").slice(0, 120)]);
  }
  return out;
}

const FILES = Object.entries(SRC).filter(([p]) => ROOTS.test(p) && p.endsWith(".tsx") && !Object.keys(SKIPPED).some((k) => p.startsWith(k)));

describe("every button is the design system's", () => {
  it("scans the app (components/, popout/, extensions/)", () => {
    expect(FILES.length).toBeGreaterThan(200);
    expect(FILES.some(([p]) => p.startsWith("popout/"))).toBe(true);
    expect(FILES.some(([p]) => p.startsWith("extensions/"))).toBe(true);
  });

  it("no bare or home-made button anywhere", () => {
    const bad = FILES.flatMap(([p, text]) => offenders(text).map(([line, why, tag]) => `${p}:${line} ${why} — ${tag}`));
    expect(bad).toEqual([]);
  });

  it("fails on a bare button, one-line or multi-line, and on a home-made tier", () => {
    expect(offenders('<button type="button" onClick={go}>Go</button>')).toHaveLength(1);
    expect(offenders('<button\n  type="button"\n  disabled={a > b}\n  onClick={() => go(x > 1)}\n>\n  Go\n</button>')).toHaveLength(1);
    expect(offenders('<button type="button" className="queue-add primary">Add</button>')[0][1]).toContain("home-made");
    expect(offenders('<button type="button" className="hub-btn danger">Remove</button>')[0][1]).toContain("home-made");
    expect(offenders('<button type="button" className="mc-danger">Start</button>')[0][1]).toContain("home-made");
    // `btn` with no tier is not a tier.
    expect(offenders('<button type="button" className="btn btn-sm">Check</button>')).toHaveLength(1);
    // A comment is not a button.
    expect(offenders("/* <button type=\"button\" onClick={go}> */")).toEqual([]);
  });

  it("passes the system's tiers, the allowed controls and the menu roles", () => {
    expect(offenders('<button type="button" className="btn btn-secondary btn-sm">Edit</button>')).toEqual([]);
    expect(offenders('<button type="button" className={busy ? "btn btn-danger" : "btn btn-ghost btn-broken"}>Remove</button>')).toEqual([]);
    expect(offenders('<button type="button" className="infotip-btn" aria-label="About">?</button>')).toEqual([]);
    expect(offenders('<button type="button" role="menuitem" className="danger">Remove</button>')).toEqual([]);
    expect(offenders('const cls = "btn btn-secondary";\n<button type="button" className={cls}>Retry</button>')).toEqual([]);
  });

  it("every allowed class is still in use, and every skipped path still exists", () => {
    const all = Object.entries(SRC).filter(([p]) => ROOTS.test(p)).map(([, t]) => t).join("\n");
    for (const c of Object.keys(ALLOWED)) expect(all, c).toMatch(new RegExp("[\"' ]" + c.replace(/[-]/g, "\\-") + "[\"' ]"));
    for (const p of Object.keys(SKIPPED)) expect(Object.keys(SRC).some((k) => k.startsWith(p)), p).toBe(true);
  });
});

describe("the system's look, not a local imitation", () => {
  it("one disabled look for every tier, in system.css; no dashed disabled edge anywhere", () => {
    expect(css("styles/system.css")).toMatch(/\.btn:disabled,\s*\.btn-primary:disabled \{[^}]*background: transparent;[^}]*border-style: solid;/);
    expect(Object.keys(CSS).map(css).join("\n")).not.toMatch(/:disabled[^{]*\{[^}]*border-style: dashed/);
  });

  it("a small destructive action: ghost in the broken tone", () => {
    expect(css("styles/system.css")).toMatch(/\.btn\.btn-ghost\.btn-broken \{[^}]*color: var\(--/);
  });
});

describe("Refresh, Copy, Test and Duplicate look the same everywhere", () => {
  // A button whose whole label is one of these words: the ui/ secondary kind
  // (btn btn-secondary, or <Button> with no other variant).
  const WORDS = "Refresh|Copy|Test|Duplicate";
  // The attributes may hold an arrow (=>) but no other ">".
  const ATTRS = "((?:=>|[^>])*)";
  const plain = new RegExp("<button\\b" + ATTRS + ">\\s*(?:" + WORDS + ")\\s*</button>", "g");
  const kit = new RegExp("<Button\\b" + ATTRS + ">\\s*(?:" + WORDS + ")\\s*</Button>", "g");
  it("every one is the secondary kind", () => {
    const off: string[] = [];
    for (const [path, text] of Object.entries(SRC)) {
      if (!path.endsWith(".tsx")) continue;
      for (const m of text.matchAll(plain)) if (!/className="[^"]*\bbtn btn-secondary\b/.test(m[1])) off.push(path + ": " + m[0].replace(/\s+/g, " ").slice(0, 120));
      for (const m of text.matchAll(kit)) if (/variant="(?!secondary")/.test(m[1])) off.push(path + ": " + m[0].replace(/\s+/g, " ").slice(0, 120));
    }
    expect(off).toEqual([]);
  });
});
