/** The places "Ask how something works" can point at: ONE registry of the
 * app's pointable places — an id, the words people use for it, how to get
 * there (open Settings on a screen, open a dialog, show the sidebar, switch
 * view) and the element to spotlight, tour-style (onboarding/CoachTour).
 *
 * Seeded from what the app already knows, so it cannot drift on its own:
 *  - every Settings search entry (palette/settingsSearch SETTINGS_SEARCH)
 *    is a place — its screen, its anchor, its words — generated, not copied;
 *  - a place inside a dialog points at that dialog's own `data-tour="…"`
 *    hook first (the hooks the old per-surface tours named; they stay),
 *    with today's id as its fallback;
 *  - the rest are the top bar's and the sidebar's own stable ids, the ones
 *    the palette already names.
 * A test (helpPlaces.test.ts) pins that every target's hook exists in a
 * component's source and that the words find the right place.
 *
 * Matching a question to places needs no model (`matchPlaces`: the same
 * idea as the docs search — words weighted by how rare they are among the
 * places, a label word counting more than a keyword, a keyword more than the
 * caption). With a model, the server may name ids from `placesForModel()`
 * instead; anything not in this registry is dropped (`placeById`).
 *
 * Pure data + pure functions: lib/helpAsk's `reachPlace` opens what a place
 * needs before it is spotlit. */

import { SETTINGS_SEARCH, type SettingsSearchEntry } from "../components/palette/settingsSearch";
import type { SettingsScreen } from "./openSettings";
import type { DialogName } from "../state/store";
import { asksForLegend } from "../components/omnibox/omniModel";

/** What has to happen before a place is on screen. */
export type PlaceReach =
  | { kind: "none" }
  | { kind: "sidebar" }
  | { kind: "settings"; screen: SettingsScreen }
  | { kind: "dialog"; dialog: DialogName; tab?: string }
  | { kind: "view"; view: "grid" | "sky" }
  | { kind: "hub" }
  /** Routes › Running by itself (components/routes/RoutesPage `openRoutes`). */
  | { kind: "running" }
  /** About this page's card on a page (help/AboutPage), by its address. */
  | { kind: "about"; page: "terminals" }
  /** + New: Home's field with New session chosen (lib/viewMode newSession). */
  | { kind: "new" };

export interface HelpPlace {
  /** Stable, lower-case: `[a-z0-9._:-]` (the server drops anything else). */
  id: string;
  /** What it is, as the UI names it ("Settings › Appearance › Mode"). */
  label: string;
  /** One plain sentence, shown beside the spotlight. */
  caption: string;
  /** The words people use for it, space-separated (a "quoted phrase" is
   * not needed: a keyword of several words matches as a phrase). */
  keywords: readonly string[];
  /** CSS selector list, first match wins (CoachTour's findTarget). */
  target: string;
  reach: PlaceReach;
  /** Said plainly when it is not on screen even after `reach`. */
  how: string;
}

const slug = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");

/** Where each Settings screen sits today, as the Settings list names it:
 * the page, then the part's title on a page of several (SettingsDialog's
 * SECTIONS; a test pins the two). Help names a place by this, never by the
 * screen's old name (newcomer judge N4: "Settings → Connections → GitHub"
 * landed on a page called Health). */
export const SETTINGS_PAGE: Readonly<Record<string, string>> = {
  general: "General",
  appearance: "Appearance",
  notifications: "Notifications",
  voice: "Voice",
  voicewords: "Voice › Voice words",
  pronounce: "Voice › Say it as",
  keyboard: "Keyboard",
  coding: "Agents › Default agent",
  providers: "Agents › Installed agents",
  localmodel: "Agents › Local model",
  accounts: "Accounts & limits",
  spending: "Accounts & limits › Spending",
  orchestration: "Agent teams",
  newwork: "Incoming",
  routeschecks: "Routes & checks",
  workspace: "Projects & git › Folders and branches",
  ide: "Projects & git › Editor",
  cleanup: "Disk cleanup",
  devices: "Your computers",
  devicesync: "Your computers › Settings sync",
  devicereach: "Your computers › Reach from anywhere",
  devicessh: "Your computers › Add over SSH",
  devicerollout: "Your computers › Update rollout",
  mobile: "Your phone",
  peer: "People",
  security: "Access & security",
  connections: "Connections",
  doctor: "Health › Tools on this computer",
  thiscomputer: "Health › This computer",
  logs: "Health › System logs",
  advanced: "Updates",
  extensions: "Extensions",
  traffic: "Extensions › Site traffic",
  experimental: "Experimental",
};

/** "Settings › Connections › GitHub" for a search entry: the page
 * it sits on today, then the control it names (an entry's own first word is
 * the screen's, sometimes an old name, so it is replaced). */
export function settingsPath(e: Pick<SettingsSearchEntry, "key" | "label">): string[] {
  const parts = e.label.split(" → ");
  const page = SETTINGS_PAGE[e.key];
  if (!page) return parts;
  const head = page.split(" › ");
  const rest = parts.slice(1).filter((w) => !head.includes(w));
  return [...head, ...rest];
}

/** A Settings search entry as a place: its screen (the nav button, else the
 * screen itself) or its anchor inside the screen. */
export function settingsPlace(e: SettingsSearchEntry): HelpPlace {
  const parts = e.label.split(" → ");
  const id = "settings." + e.key + (parts.length > 1 ? "." + slug(parts.slice(1).join(" ")) : "");
  const path = settingsPath(e);
  return {
    id,
    label: "Settings › " + path.join(" › "),
    caption: e.sub.replace(/\.$/, "") + ".",
    keywords: ["settings", ...e.terms],
    target: e.anchor
      ? "#settings-screens " + e.anchor
      : '.set-nav-item[data-screen="' + e.key + '"], #settings-screens [data-screen="' + e.key + '"]',
    reach: { kind: "settings", screen: e.key },
    how: "Open Settings (the gear in the top bar) and pick " + path.join(" › ") + ".",
  };
}

/** The places that are not Settings entries: the top bar, the sidebar, the
 * views and the dialogs' first controls. */
const UI_PLACES: HelpPlace[] = [
  {
    id: "topbar.new",
    label: "New session (top bar)",
    caption: "Start a session: say what to do and pick a folder; the agent works on its own branch.",
    keywords: ["new", "new session", "start", "create", "begin", "launch", "agent", "task", "run an agent", "start a session"],
    target: "#new-btn",
    reach: { kind: "none" },
    how: "Click + New in the top bar, or press Alt+N.",
  },
  {
    id: "new.task",
    label: "New session → the task box",
    caption: "Say what you want done here; the cards under it say where it starts, and Enter starts it.",
    keywords: ["describe", "task", "prompt", "what to do", "new session", "start a session", "first session"],
    target: ".home-input",
    reach: { kind: "new" },
    how: "Click + New in the top bar and type the task in Home's field.",
  },
  {
    id: "topbar.intake",
    label: "Incoming (lower bar)",
    caption: "Tickets, pull requests and issues waiting to become sessions, and what starts on its own.",
    keywords: ["intake", "tickets", "ticket", "jira", "linear", "shortcut", "asana", "issues", "pull requests", "prs", "queue", "sources", "auto-start"],
    target: "#intake-btn",
    reach: { kind: "none" },
    how: "Click Incoming at the start of the lower bar, or press Alt+I.",
  },
  {
    id: "intake.sources",
    label: "Incoming › add a source",
    caption: "Connect a ticket tracker or GitHub here, then pick the repo its work lands in.",
    keywords: ["add source", "connect", "tracker", "ticket source", "github issues", "jira", "linear", "shortcut", "asana", "intake"],
    target: '[data-tour="intake-tiles"], #intake-panel:not(:has([data-tour="intake-tiles"])) #intake-add-source',
    reach: { kind: "dialog", dialog: "intake" },
    how: "Open Incoming from the lower bar (Alt+I); the sources are at the top.",
  },
  {
    id: "intake.autostart",
    label: "Incoming › Auto-start",
    caption: "What starts sessions on its own: new tickets, review comments, new issues.",
    keywords: ["auto-start", "autostart", "automatic", "automatically", "on its own", "start on their own", "intake"],
    target: '[data-tour="intake-autostart"], #intake-panel:not(:has([data-tour="intake-autostart"])) #intake-tab-autostart',
    reach: { kind: "dialog", dialog: "intake", tab: "autostart" },
    how: "Open Incoming from the lower bar (Alt+I) and pick Auto-start.",
  },
  {
    id: "topbar.schedule",
    label: "Schedule",
    caption: "Templates that start sessions on their own: daily, on weekdays, once or by cron.",
    keywords: ["schedule", "scheduled", "template", "templates", "cron", "recurring", "daily", "nightly", "weekly", "timer", "every day"],
    target: '[data-tour="schedule-new"], #schedule-task',
    reach: { kind: "dialog", dialog: "schedule" },
    how: "Press Alt+S for Incoming › Scheduled, or type Schedule in the command palette (Ctrl+P).",
  },
  {
    id: "schedule.new",
    label: "Schedule → new template",
    caption: "Make a template here: a name, a folder, the task, and when it runs.",
    keywords: ["new template", "make a template", "create template", "schedule a template", "template", "cron"],
    target: '[data-tour="schedule-new"], #schedule-task',
    reach: { kind: "dialog", dialog: "schedule" },
    how: "Open Incoming › Scheduled (Alt+S) and click Schedule a task.",
  },
  {
    id: "topbar.settings",
    label: "Settings (top bar)",
    caption: "Every setting, with a search box at the top that finds any of them by a word.",
    keywords: ["settings", "preferences", "options", "configure", "config", "gear"],
    target: "#settings-btn, #more-btn",
    reach: { kind: "none" },
    how: "Click Settings in the top bar, or press Ctrl+,.",
  },
  {
    id: "settings.search",
    label: "Settings search",
    caption: "Type a word like dark, phone or parallel and jump straight to that setting.",
    keywords: ["search settings", "find a setting", "settings search", "setting"],
    target: "#settings-search",
    reach: { kind: "settings", screen: "connections" },
    how: "Open Settings; the search box is at the top of its list of screens.",
  },
  {
    id: "topbar.palette",
    label: "Command palette (top bar)",
    caption: "Every command and session by name: type a few letters and press Enter.",
    keywords: ["command palette", "palette", "commands", "command", "search", "find", "launcher", "quick open", "ctrl+p", "ctrl+k"],
    target: "#palette-btn",
    reach: { kind: "none" },
    how: "Press Ctrl+P, or click the search box at the top bar's right end.",
  },
  {
    id: "topbar.theme",
    label: "Light or dark (top bar's More)",
    caption: "Switches between light and dark; colours and themes are in Settings → Appearance.",
    keywords: ["theme", "dark", "light", "dark mode", "light mode", "night", "moon", "sun", "colour", "color", "appearance"],
    target: "#more-btn",
    reach: { kind: "none" },
    how: "Open ⋯ More in the top bar and pick Light theme or Dark theme, or press Ctrl+Shift+L; colours are in Settings → Appearance.",
  },
  {
    id: "topbar.sidebar",
    label: "Show or hide the sidebar (top bar)",
    caption: "Shows or hides the list of sessions on the left; Ctrl+B does the same.",
    keywords: ["sidebar", "hide sidebar", "show sidebar", "collapse", "expand", "rail", "left panel", "toggle sidebar"],
    target: "#sidebar-toggle",
    reach: { kind: "none" },
    how: "Click the sidebar button at the top bar's left end, or press Ctrl+B.",
  },
  {
    id: "topbar.bell",
    label: "Notifications (the bell)",
    caption: "What needs you: questions, finished work and failures, newest first.",
    keywords: ["bell", "notifications", "notification", "alerts", "needs you", "inbox", "what needs me", "waiting for me"],
    target: "#notif-btn",
    reach: { kind: "none" },
    how: "Click the bell in the top bar.",
  },
  {
    id: "topbar.mic",
    label: "Voice (the mic)",
    caption: "Talk to the focused session; its options hold the wake word and spoken replies.",
    keywords: ["voice", "mic", "microphone", "talk", "speak", "dictate", "speech", "wake word", "say", "spoken replies"],
    target: '[data-tour="voice-mic"], #mic-btn',
    reach: { kind: "none" },
    how: "Click the mic in the top bar.",
  },
  {
    id: "sidebar.sessions",
    label: "Your sessions (sidebar)",
    caption: "Every session, one row each: click a row to focus it, and its › menu holds commit, push and PR.",
    keywords: ["sessions", "session list", "rows", "row", "rail", "list", "my sessions", "row menu", "commit", "push", "pull request", "close a session"],
    // Not the voice tour's '[data-tour="session-row"]': no row renders it.
    target: "li.inst, #instance-list",
    reach: { kind: "sidebar" },
    how: "Show the sidebar (Ctrl+B); the sessions are the rows at its top.",
  },
  {
    id: "sidebar.filter",
    label: "Find a session (sidebar)",
    caption: "Press / (or Find a session above the list) and type part of a session's name, branch, task or computer.",
    keywords: ["filter", "search sessions", "find a session", "narrow", "filter sessions", "switch session", "quick switcher", "jump to session"],
    target: "#rail-find",
    reach: { kind: "sidebar" },
    how: "Press / anywhere outside a text field or terminal, or show the sidebar (Ctrl+B) and click Find a session above the sessions.",
  },
  {
    id: "sidebar.views",
    label: "Terminals, Routes and Needs you (lower bar)",
    caption: "The lower bar's tabs: every session as panes (Terminals), its routes and the Canvas (Routes), or what waits on you (Needs you); Ctrl+Y steps through them.",
    keywords: ["grid", "sky", "view", "views", "switch view", "panes", "canvas", "overview", "layout", "panes on screen", "ctrl+y"],
    target: "#view-terminals-btn",
    reach: { kind: "none" },
    how: "Click a tab in the lower bar, under the top bar; Terminals ▾ sets how many panes are on screen. Ctrl+Y steps through the views.",
  },
  {
    id: "upper.help",
    label: "? Help (upper bar)",
    caption: "Every keyboard shortcut, the docs, what's new, Report a problem…, and About this page.",
    keywords: ["help", "report a problem", "report a bug", "feedback", "send feedback", "bug", "problem", "docs", "what's new", "release notes", "shortcuts", "about this page", "f1"],
    target: "#tb-help-btn",
    reach: { kind: "none" },
    how: "The ? at the upper bar's right, between ⋯ and the gear, or F1.",
  },
  {
    id: "sidebar.customize",
    label: "Customize (sidebar foot)",
    caption: "Choose which bars the sidebar shows and what the pane header holds.",
    keywords: ["customize", "customise", "bars", "sidebar bars", "pane header", "prompts bar", "add a bar"],
    target: "#foot-customize-btn, #foot-customize",
    reach: { kind: "sidebar" },
    how: "Show the sidebar (Ctrl+B); Customize is at its foot.",
  },
  {
    id: "sidebar.recent",
    label: "Recently closed (sidebar)",
    caption: "Reopen a session you closed, or clear what it left on disk.",
    keywords: ["recently closed", "reopen", "restore", "undo close", "closed sessions", "bring back", "deleted session"],
    target: "#recent-btn",
    reach: { kind: "sidebar" },
    how: "Press Ctrl+Shift+T to reopen the last one, or pick Recently closed… in the command palette.",
  },
  {
    id: "sidebar.setup",
    label: "Setup checklist (sidebar foot)",
    caption: "The steps to a first session: install your agent, sign in, pick a repo.",
    keywords: ["setup", "set up", "install", "getting started", "checklist", "sign in", "doctor", "first run"],
    target: "#setup-chip",
    reach: { kind: "sidebar" },
    how: "Pick Open Setup checklist in the command palette (Ctrl+P).",
  },
  {
    id: "pane.menu",
    label: "A pane's menu (Terminals)",
    caption: "Each pane's tabs and More menu: the agent, a terminal, the diff, and what to do with the work.",
    keywords: ["pane", "pane menu", "tabs", "terminal", "diff", "changes", "files changed", "pane header"],
    target: '[data-tour="pane-tabs"], [data-tour="pane-menu"]',
    reach: { kind: "view", view: "grid" },
    how: "Switch to Terminals (Ctrl+Y) and look at the top of a session's pane.",
  },
  {
    id: "sky.shelf",
    label: "Saved routes (Routes › Saved)",
    caption: "Routes you saved, ready to fly again; + adds a stop to a session's route.",
    keywords: ["route", "routes", "saved routes", "shelf", "stops", "stop", "chain", "flight", "flights", "fly"],
    target: '.sky-plus, [data-tour="sky-shelf"]',
    reach: { kind: "view", view: "sky" },
    how: "Open Routes › Canvas (Alt+R); the shelf is along its edge.",
  },
  {
    id: "sky.bird",
    label: "The bird (Canvas)",
    caption: "Where a session is on its route: the stop it is flying now.",
    keywords: ["bird", "where is my session", "progress", "current stop", "flying"],
    target: '[data-tour="flights-bird"]',
    reach: { kind: "view", view: "sky" },
    how: "Open Routes › Canvas (Alt+R) and look along a session's route.",
  },
  {
    // "How do I stop everything?" (judge 8, finding 5): the answer was the
    // concurrency limits, never Stop all. A stop question leads with this
    // place and goes there at once (`asksToStopAll`, `leadsWithPlace`).
    id: "routes.stopall",
    label: "Stop all (Routes › Running by itself)",
    caption: "Everything running by itself, and Stop all at the top: it asks first, with the numbers, before it stops anything.",
    keywords: ["stop all", "stop everything", "stop every agent", "stop all agents", "stop agents", "halt", "pause all", "kill all", "emergency stop", "running by itself", "turn everything off"],
    target: ".rbi-top",
    reach: { kind: "running" },
    how: "Open Routes › Running by itself: Stop all is at the top. Or type stop in the top box, or pick Help › Stop all….",
  },
  {
    // "What do the colours mean?" (judge 9, finding 1): Show me offered a
    // branch setting and the Spending switch. The legend is here.
    id: "about.legend",
    label: "What the colours and icons mean (Terminals › About this page)",
    caption: "Every row sign with its word, the route dots and the percentages at the bottom right.",
    keywords: ["colours", "colors", "colour", "color", "icons", "icon", "legend", "dots", "dot", "signs", "symbols", "what do the colours mean", "what does the dot mean", "green", "amber", "red", "grey", "about this page"],
    target: "#about-page-card .about-legend, #about-page-btn",
    reach: { kind: "about", page: "terminals" },
    how: "Switch to Terminals and click About this page at the right end of the lower bar.",
  },
  {
    id: "hub.panel",
    label: "Shared files",
    caption: "Files, pictures and snippets every session can use; drop one in and send it to a session.",
    keywords: ["shared files", "hub", "files", "share", "upload", "screenshot", "image", "picture", "snippet", "attach", "paste"],
    target: "#hub-panel",
    reach: { kind: "hub" },
    how: "Press Alt+H, or pick Shared files… in the command palette.",
  },
];

/** Every place: the UI's, then one per Settings search entry (first of
 * each id kept). */
export const HELP_PLACES: readonly HelpPlace[] = (() => {
  const out: HelpPlace[] = [];
  const seen = new Set<string>();
  for (const p of [...UI_PLACES, ...SETTINGS_SEARCH.map(settingsPlace)]) {
    if (seen.has(p.id)) continue;
    seen.add(p.id);
    out.push(p);
  }
  return out;
})();

const BY_ID = new Map(HELP_PLACES.map((p) => [p.id, p]));

/** The place with this id, or undefined — the ONLY way an id from the
 * server becomes something the UI acts on. */
export function placeById(id: unknown): HelpPlace | undefined {
  return typeof id === "string" ? BY_ID.get(id) : undefined;
}

/** What the model may choose from: `{id, label}`, the label carrying the
 * caption so it can tell look-alikes apart (cut to the server's 90). */
export function placesForModel(): Array<{ id: string; label: string }> {
  return HELP_PLACES.map((p) => ({ id: p.id, label: (p.label + " — " + p.caption).slice(0, 90) }));
}

// --- matching without a model ------------------------------------------------ //

const STOP = new Set(
  `a an the and or but if then so of to in on at by for with from into onto about as is are was were be been being
  do does did doing done have has had i me my we our you your it its this that these those there here what which who
  whom whose when where why how can could should would will shall may might must not no yes any some all each every
  one just also very more most than too only own same such get got make use using used way thing things mindflock
  tell explain describe please there's what's how's where's show find see look go open work works working`.split(/\s+/)
);

/** The light suffix strip voice help uses (backend core/voice_help _stem). */
export function stem(w: string): string {
  if (w.length > 4 && w.endsWith("ies")) return w.slice(0, -3) + "y";
  if (w.length > 5 && w.endsWith("ing")) return w.slice(0, -3);
  if (w.length > 4 && w.endsWith("ed")) return w.endsWith("ued") || w.endsWith("led") ? w.slice(0, -1) : w.slice(0, -2);
  if (w.length > 3 && w.endsWith("s") && !w.endsWith("ss")) return w.slice(0, -1);
  return w;
}

export function terms(text: string): string[] {
  return (String(text || "").toLowerCase().match(/[a-z0-9+]+/g) || []).filter((w) => !STOP.has(w)).map(stem);
}

interface Indexed {
  place: HelpPlace;
  label: Set<string>;
  keys: Set<string>;
  caption: Set<string>;
  phrases: string[];
}

let _index: { rows: Indexed[]; idf: Map<string, number> } | null = null;

function index() {
  if (_index) return _index;
  const rows: Indexed[] = HELP_PLACES.map((place) => ({
    place,
    label: new Set(terms(place.label)),
    keys: new Set(place.keywords.flatMap(terms)),
    caption: new Set(terms(place.caption)),
    phrases: place.keywords.filter((k) => k.includes(" ")).map((k) => k.toLowerCase()),
  }));
  const df = new Map<string, number>();
  for (const r of rows) for (const t of new Set([...r.label, ...r.keys, ...r.caption])) df.set(t, (df.get(t) || 0) + 1);
  const n = rows.length;
  const idf = new Map<string, number>();
  for (const [t, c] of df) idf.set(t, Math.log(1 + (n - c + 0.5) / (c + 0.5)));
  _index = { rows, idf };
  return _index;
}

/** A score under this is no match. */
export const MATCH_MIN = 2.2;
/** A match scoring under this share of the best is left out. */
export const MATCH_SHARE = 0.55;

/** Each place's score for `question` (0 = no match): every question word
 * counts its rarity among the places, ×3 in the label, ×2 in the keywords,
 * ×1 in the caption; a keyword phrase found whole in the question adds 3. */
export function scorePlaces(question: string): Array<{ place: HelpPlace; score: number }> {
  const { rows, idf } = index();
  const q = [...new Set(terms(question))];
  const text = " " + String(question || "").toLowerCase().replace(/[^a-z0-9+]+/g, " ") + " ";
  return rows.map((r) => {
    let s = 0;
    for (const t of q) {
      const w = idf.get(t) ?? 0;
      if (r.label.has(t)) s += 3 * w;
      else if (r.keys.has(t)) s += 2 * w;
      else if (r.caption.has(t)) s += w;
    }
    for (const ph of r.phrases) if (text.includes(" " + ph.replace(/[^a-z0-9+]+/g, " ").trim() + " ")) s += 3;
    return { place: r.place, score: s };
  });
}

/** The places `question` is about, best first, at most `n` — none scoring
 * under MATCH_MIN or under MATCH_SHARE of the best. No model. */
export function matchPlaces(question: string, n = 3): HelpPlace[] {
  const scored = scorePlaces(question)
    .filter((x) => x.score >= MATCH_MIN)
    .sort((a, b) => b.score - a.score);
  if (!scored.length) return [];
  const top = scored[0].score;
  return scored
    .filter((x) => x.score >= top * MATCH_SHARE)
    .slice(0, n)
    .map((x) => x.place);
}

/** A question that only asks where something is ("where is the bell",
 * "where do I change the theme", "show me Intake"): its first pointer is
 * shown at once. */
export function isWhereQuestion(question: string): boolean {
  return /^\s*(where('s| is| are| do i| can i| would i)?\b|show me\b|how do i (find|get to|open)\b|which button\b)/i.test(question);
}

/** A question about stopping everything at once ("How do I stop all agents
 * at once?", "stop everything", "how to halt every session"): not about
 * the limits on how many run. */
export function asksToStopAll(question: string): boolean {
  const q = " " + String(question || "").toLowerCase().replace(/[^a-z]+/g, " ") + " ";
  if (!/ (stop|stopping|halt|kill|pause|end|turn off|shut down|shut off) /.test(q)) return false;
  return / (all|everything|every|at once|agents|sessions|routes) /.test(q);
}

/** A question whose first pointer is shown at once: where something is,
 * or how to stop everything (it opens Running by itself). */
export function leadsWithPlace(question: string): boolean {
  return isWhereQuestion(question) || asksToStopAll(question);
}

/** A question about what the colours, icons or dots on screen mean: the
 * top box's own test, or any question naming them with "mean" ("what does
 * the dot next to a session mean"). */
export function asksWhatSignsMean(question: string): boolean {
  const q = String(question || "");
  return asksForLegend(q) || (/\b(colou?rs?|icons?|dots?|legend|symbols?|signs?)\b/i.test(q) && /\bmean(s|ing)?\b/i.test(q));
}

/** The pointers for an answer: the model's ids (registry ones only) when it
 * named any, else the words' own matches. A question about stopping
 * everything leads with Stop all, whatever else was named. A question
 * about what the colours, icons or dots mean points at the legend and
 * nothing else (judge 9, finding 1: a "Show me" must lead where the answer
 * is about, or not be offered). */
export function pointersFor(question: string, modelIds: readonly unknown[] | undefined | null, n = 3, guess = true): HelpPlace[] {
  if (asksWhatSignsMean(question) && !asksToStopAll(question)) return [placeById("about.legend")!];
  const fromModel: HelpPlace[] = [];
  for (const id of modelIds || []) {
    const p = placeById(id);
    if (p && !fromModel.includes(p)) fromModel.push(p);
  }
  // `guess` false (an answer the docs don't have): no places matched on the
  // question's words alone, which are about no answer (judge 9, finding 1:
  // "Show me" offered unrelated settings).
  const found = fromModel.length ? fromModel : guess ? matchPlaces(question, n) : [];
  if (!asksToStopAll(question)) return found.slice(0, n);
  const stop = placeById("routes.stopall")!;
  return [stop, ...found.filter((p) => p !== stop)].slice(0, n);
}

/** The hooks a selector list relies on — `#id`, `.class`, `[attr="value"]`
 * — for the test that pins each one to a component that renders it. */
export function selectorHooks(selector: string): Array<{ kind: "id" | "class" | "attr"; name: string; value?: string }> {
  const out: Array<{ kind: "id" | "class" | "attr"; name: string; value?: string }> = [];
  const re = /#([\w-]+)|\.([\w-]+)|\[([\w-]+)(?:="([^"]*)")?\]/g;
  for (let m = re.exec(selector); m; m = re.exec(selector)) {
    if (m[1]) out.push({ kind: "id", name: m[1] });
    else if (m[2]) out.push({ kind: "class", name: m[2] });
    else out.push({ kind: "attr", name: m[3], value: m[4] });
  }
  return out;
}
