/** Settings › Notifications' words and the matrix's arithmetic (SPEC §9.3,
 * T-065), kept apart from the screen so tests read them without a React tree.
 *
 * The server owns the groups (backend/web/addons/notify.py NOTIFY_GROUPS:
 * their ids, labels and which rule is in which) and sends each rule's
 * `group`, its switches (`enabled` = This computer, `phone` = ntfy, `app` =
 * the iPhone app) and `default_on`. This file adds what the screen says
 * about a group (one line of help) and decides what a matrix cell shows:
 * on, off, or "2 of 6".
 *
 * The server's rules carry a plain `label` and a one-line `description` for
 * this screen. Their `title`/`body` are the NOTIFICATION's text — templates
 * with `{session}`/`{detail}` filled in when one fires — and read as a broken
 * product as a description ("A team run needs you — {detail}"), so a row
 * never shows them unless they are a finished sentence (a rule from before
 * descriptions existed).
 *
 * Rule ids are the stable keys (POST /api/notify/rules/<id>, muted_rules /
 * enabled_rules in settings.json); group ids too (POST /api/notify/groups/<id>). */

export interface RuleCopy {
  label: string;
  desc: string;
}

/** The places a rule sends to, in the matrix's column order: This computer,
 * the phone's ntfy push, and the iPhone app (the server's `app` channel,
 * addons/notify_app.py). */
export type Channel = "computer" | "phone" | "app";

export interface ChannelCol {
  id: Channel;
  label: string;
}

/** This computer and Phone: the matrix's columns while no iPhone app is in
 * the picture. */
export const CHANNELS: ReadonlyArray<ChannelCol> = [
  { id: "computer", label: "This computer" },
  { id: "phone", label: "Phone" },
];

/** The third column, shown only while it can matter (`showAppColumn`). */
export const APP_CHANNEL: ChannelCol = { id: "app", label: "iPhone app" };

/** The matrix's columns: the iPhone app's only when `withApp`. */
export function matrixChannels(withApp: boolean): ReadonlyArray<ChannelCol> {
  return withApp ? [...CHANNELS, APP_CHANNEL] : CHANNELS;
}

/** Whether the iPhone app column shows: a phone with the app is paired, or
 * the push relay address (Settings › Your phone › Advanced) is set, even
 * one that was refused. Otherwise nothing can reach the app and the column
 * would only be noise. */
export function showAppColumn(phones: ReadonlyArray<{ kind?: string }> | null | undefined, push: { relay_set?: boolean; relay_problem?: string } | null | undefined): boolean {
  if ((phones || []).some((p) => p && p.kind === "app")) return true;
  return !!(push && (push.relay_set || push.relay_problem));
}

/** The card kinds no rule covers (addons/notify_app.py RULE_OF, the kinds
 * mapped to None): only the app's own switch decides whether they go to the
 * iPhone app. Said in one short line under the matrix, in this order;
 * tests/unit/test_notify_app_screen.py holds the kinds to the server's. */
export const NO_RULE_KINDS: ReadonlyArray<[string, string]> = [
  ["setup", "setup"],
  ["ship", "ship"],
  ["finished", "finished, not committed"],
  ["ready_for_pr", "ready for a PR"],
  ["branch_moved", "branch moved"],
  ["checks", "checks"],
  ["pr_checks", "checks"],
  ["share_history", "shared history"],
  ["memory_move", "moves"],
  ["device_takes", "moves"],
  ["finish_line", "finish lines"],
];

/** That line: each word once (a PR's checks are checks too; a computer
 * asking to take sessions is about moves). */
export const NO_RULE_LINE = "No switch here; the iPhone app gets these while on: " + [...new Set(NO_RULE_KINDS.map(([, w]) => w))].join(", ") + ".";

/** The 8 groups in screen order: the server's ids and labels (a label the
 * server sends wins), and one line on what each holds. */
export const NOTIFY_GROUPS: ReadonlyArray<{ id: string; title: string; help: string }> = [
  { id: "sessions", title: "Sessions", help: "A session asks, finishes or stops; team runs" },
  { id: "routes", title: "Routes", help: "A route needs you or finishes" },
  { id: "prs", title: "Pull requests", help: "Approved, changes asked for, merged or closed" },
  { id: "needs", title: "Needs you", help: "Work ready to check, to-dos and follow-ups" },
  { id: "verify", title: "Verify", help: "Steps to check, a check that failed or finished" },
  { id: "usage", title: "Usage & money", help: "Out of usage, usage back, over budget" },
  { id: "safety", title: "Safety", help: "Off-limits files, a computer asking to join" },
  { id: "computer", title: "This computer", help: "Long commands, commit hooks, schedules, memory" },
];

/** Where a rule the server put in no known group goes (shown only then). */
export const OTHER_GROUP = { id: "other", title: "Other", help: "Alerts added since this screen was made" };

/** The line over the matrix (SPEC §9.3). */
export const BELL_LINE = "The bell always lists everything";

export interface RuleLike {
  id: string;
  label?: string;
  /** The server's one plain line for this screen. */
  description?: string;
  title?: string;
  event?: string;
  body?: string;
  /** This computer's switch. */
  enabled?: boolean;
  /** The phone's switch (ntfy). */
  phone?: boolean;
  /** The iPhone app's switch. */
  app?: boolean;
  /** The server's group id. */
  group?: string;
  /** What a new install starts with. */
  default_on?: boolean;
}

/** Whether `text` still carries a `{placeholder}` — template text, never a
 * description. */
export function hasPlaceholder(text: string | undefined | null): boolean {
  return /\{[a-z_]+\}/i.test(text || "");
}

/** The words a rule row shows: the server's label and description; failing
 * those, its title / body only when they are finished sentences (an id is
 * never shown as words). */
export function ruleCopy(rule: RuleLike): RuleCopy {
  const label = [rule.label, rule.title].find((t) => t && !hasPlaceholder(t)) || "Another event";
  const desc = [rule.description, rule.body].find((t) => t && !hasPlaceholder(t)) || "";
  return { label, desc };
}

/** Whether `rule` sends to `channel` (a missing flag is on, as before). */
export function ruleOnFor(rule: RuleLike, channel: Channel): boolean {
  if (channel === "app") return rule.app !== false;
  return channel === "phone" ? rule.phone !== false : rule.enabled !== false;
}

export interface RuleGroup<T> {
  id: string;
  title: string;
  help: string;
  rules: T[];
}

/** The rules in their groups, in NOTIFY_GROUPS' order (each group's rules
 * in the server's order); a rule in no known group under "Other" at the end.
 * `labels` are the server's group labels by id (GET /api/notify/config
 * `groups`). Empty groups are dropped. */
export function groupRules<T extends RuleLike>(rules: readonly T[], labels: Readonly<Record<string, string>> = {}): Array<RuleGroup<T>> {
  const known = new Set(NOTIFY_GROUPS.map((g) => g.id));
  const out: Array<RuleGroup<T>> = NOTIFY_GROUPS.map((g) => ({
    id: g.id,
    title: labels[g.id] || g.title,
    help: g.help,
    rules: rules.filter((r) => r.group === g.id),
  }));
  out.push({ ...OTHER_GROUP, rules: rules.filter((r) => !known.has(r.group || "")) });
  return out.filter((g) => g.rules.length);
}

/** What one matrix cell shows: how many of the group's rules send to the
 * channel, and whether that is all, none or some. */
export interface CellState {
  on: number;
  total: number;
  state: "on" | "off" | "partial";
}

export function cellState(rules: readonly RuleLike[], channel: Channel): CellState {
  const on = rules.filter((r) => ruleOnFor(r, channel)).length;
  const total = rules.length;
  return { on, total, state: on === 0 ? "off" : on === total ? "on" : "partial" };
}

/** The words beside a partly-on cell: "2 of 6". */
export function partialWords(c: CellState): string {
  return `${c.on} of ${c.total}`;
}

/** A matrix switch's name for a screen reader: "Sessions on This computer:
 * 2 of 6 on". */
export function cellLabel(group: string, channel: Channel, c: CellState): string {
  const where = matrixChannels(true).find((x) => x.id === channel)?.label || channel;
  const what = c.state === "partial" ? partialWords(c) + " on" : c.state === "on" ? "on" : "off";
  return `${group} on ${where}: ${what}`;
}

/** Where a matrix switch goes when pressed: a partly-on group turns all on. */
export function nextCellValue(c: CellState): boolean {
  return c.state !== "on";
}

/** A rule's default, as the row's help ends: "Default: on". */
export function ruleDefault(rule: RuleLike): string {
  return rule.default_on === false ? "off" : "on";
}

/** Whether a rule differs from its default on a channel the screen shows
 * (the row's `changed` chip): the app's only while its column is there. */
export function ruleChanged(rule: RuleLike, withApp = false): boolean {
  const d = rule.default_on !== false;
  return matrixChannels(withApp).some((c) => ruleOnFor(rule, c.id) !== d);
}

/** Why a channel's column is greyed, or "" when it can send. `appOn`: the
 * iPhone app's notifications are on and can go (GET /api/mobile/push `on`
 * and `relay_set`); null while not known. */
export function channelOffWhy(channel: Channel, computerState: string, phoneOn: boolean | null, appOn: boolean | null = null): string {
  if (channel === "app") return appOn === false ? "Notifications to the iPhone app are off. Set them up to use this column." : "";
  if (channel === "phone") return phoneOn === false ? "Phone alerts are off. Set them up to use this column." : "";
  return computerState === "on" ? "" : "Alerts on this computer are off. Set them up to use this column.";
}

/** A switch in a column that can't be used yet (This computer or Phone while
 * off): drawn off, whatever was chosen for it, and saying why and how to
 * turn it on (judge 7 daily 6: drawn on and silent, they looked broken). */
export function lockedCellLabel(group: string, column: string, why: string): string {
  return group + " on " + column + ": off for now. " + why;
}

/** The line under the column heads while a column is off: why its switches
 * are drawn off, how to turn it on, and that nothing chosen is lost. */
export function lockedNote(columns: readonly string[]): string {
  if (!columns.length) return "";
  const one = columns.length === 1;
  const names = one ? columns[0] : columns.slice(0, -1).join(", ") + " and " + columns[columns.length - 1];
  return (
    names +
    (one ? " is off, so its switches are drawn off. Set up… at the top of its column turns it on" : " are off, so their switches are drawn off. Set up… at the top of a column turns it on") +
    "; what you chose here is kept for then."
  );
}

/* --------------------------------------------------------------------------
 * The ask card (notifications.ask_popup, saved through the ntfy view like
 * the fields there): a session's permission or choice prompt shows a card
 * that never takes your typing (the corner card, decisions/CornerCard); a question
 * at the end of its reply opens it only from its Reply.
 * ------------------------------------------------------------------------ */

export const ASK_POPUP_LABEL = "Show a card when asked";

export const ASK_POPUP_HINT =
  "When an agent asks for permission or shows a choice — Claude's own questions included — a card shows it, and you answer by click, keys or voice. A question asked in plain words at the end of a reply doesn't show one by itself: the bell and the notification show it, and its Reply opens the card. Later puts it off; the bell keeps it.";

/** The one line shown under the switch (SPEC §9.3); ASK_POPUP_HINT is its info tip. */
export const ASK_POPUP_SHORT = "It never takes your typing. Click it, or press Alt+A, to answer with keys";

/** Under the "needs input" rule: what it covers now. */
export const NEEDS_INPUT_EXTRA = "Also a question asked in plain words at the end of a reply, when that is counted.";

/* The second switch (notifications.prose_questions, off by default): whether
 * a reply that ends with a question in plain words counts as the session
 * asking at all. Off, only a real prompt — a permission, a plan approval,
 * Claude's question menu — raises a Question. */
export const PROSE_QUESTIONS_LABEL = "Count a question at the end of a reply";

export const PROSE_QUESTIONS_HINT =
  "Off: only a real prompt counts — a permission, a plan approval, Claude's question menu. On: a reply that ends with a question also puts a Question on the session's row, in the bell and in the notification, answered with Reply.";

/** The one line shown under the switch; PROSE_QUESTIONS_HINT is its info tip. */
export const PROSE_QUESTIONS_SHORT = "Off: only real prompts. On: a reply ending in a question counts too";

/** The More options fold's one line: what it holds. */
export const MORE_SUMMARY = "Count a question at the end, quiet while you're looking, phone only when away";

/* --------------------------------------------------------------------------
 * Pocket mode: the agent's words in phone pushes (notifications.ntfy_agent_words,
 * saved through the ntfy view as `agent_words`). While the phone is locked
 * nothing on the web can speak, so the push body itself carries the spoken
 * line of a finished turn and the question of a dialog — what a read-aloud
 * app (iOS Announce Notifications) says through the earbuds.
 * ------------------------------------------------------------------------ */

/** The switch's label. */
export const AGENT_WORDS_LABEL = "Include the agent's words";

/** What the words are and where they go. */
export const AGENT_WORDS_HINT = "A finished turn's spoken summary and a dialog's question, via your ntfy server";

/** The consequence on the public default server — shown only there: on a
 * self-hosted ntfy the exposure is the user's own server. */
export const AGENT_WORDS_PUBLIC_HINT = "(a public server stores them)";

/** The hint under the agent-words switch for the configured server. */
export function agentWordsHint(publicServer: boolean): string {
  return publicServer ? AGENT_WORDS_HINT + " " + AGENT_WORDS_PUBLIC_HINT : AGENT_WORDS_HINT;
}

/** The one plain line that makes pocket mode work on an iPhone. */
export const ANNOUNCE_TIP =
  "iPhone: turn on ntfy under Settings → Notifications → Announce Notifications to hear pushes through AirPods.";
