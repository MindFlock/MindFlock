/** The names of every glyph in `sprite.svg`, by family (SPEC §4.5), and the
 * colour each status glyph carries (SPEC §4.3). The icons test checks that
 * this list, the sprite's symbols and ICONS.md's rows are the same set. */

import { stateWord } from "../words";

export const ICON_FAMILIES = {
  Views: ["v-terminals", "route", "sidebar", "popout", "bird"],
  States: [
    "st-working",
    "st-asks",
    "st-review",
    "st-paused",
    "st-failed",
    "st-offline",
    "st-waiting",
    "st-idle",
    "st-landed",
  ],
  "Git and shipping": ["branch", "commit", "push", "pr", "merge", "ci", "diff"],
  Places: ["plus", "incoming", "send", "idea", "schedule", "shared", "attach", "gear", "help", "bell", "mic", "folder"],
  Actions: [
    "agent",
    "terminal",
    "search",
    "restart",
    "play",
    "pause",
    "stop",
    "copy",
    "edit",
    "trash",
    "more",
    "x",
    "chev-l",
    "chev-r",
    "chev-u",
    "chev-d",
    "check",
    "external",
    "pin",
    "star",
    "filter",
    "sort",
    "keyboard",
    "undo",
    "grip",
    "dot",
  ],
  "Bar pills and popovers": ["device", "phone", "queue", "port", "memory", "cpu", "update", "account", "flock", "cloud", "moon", "swap", "disk"],
  Decisions: [
    "send-back",
    "k-permission",
    "k-review",
    "k-stop",
    "k-failed",
    "k-paused",
    "k-plan",
    "k-question",
    "k-followup",
    "k-ship",
    "k-account",
    "k-move",
  ],
  "Route stops": [
    "stop-agent",
    "stop-task",
    "stop-session",
    "stop-ship",
    "stop-verify",
    "stop-wait",
    "stop-reviews",
    "stop-checks",
    "stop-command",
    "stop-ticket",
    "stop-notify",
    "stop-add",
    "stop-flown",
    "stop-split",
    "stop-join",
    "stop-test",
    "stop-sync",
    "stop-checkpoint",
    "stop-land",
    "stop-budget",
    "stop-review",
    "stop-judge",
    "stop-call",
    "stop-listen",
    "stop-someone",
    "stop-preview",
    "stop-loop",
    "stop-screenshot",
    "stop-you",
    "stop-other",
  ],
} as const;

export type IconFamily = keyof typeof ICON_FAMILIES;
export type IconName = (typeof ICON_FAMILIES)[IconFamily][number];

export const ICON_NAMES: readonly IconName[] = Object.values(ICON_FAMILIES).flat();

/** The sizes an icon is drawn at: 12 bar pills and dense chips, 14 tabs,
 * menus and pickers, 16 the default, 18 the sidebar row's status icon. */
export type IconSize = 12 | 14 | 16 | 18 | 24;

/** A status glyph's colour: one of the three state colours, or neutral. */
export type IconTone = "text" | "muted" | "attn" | "danger" | "done";

export type StateIconName = (typeof ICON_FAMILIES)["States"][number];

/** Working is the text colour (with the turning ring); everything that needs
 * you is amber, review included; failed and agent closed are red; waiting and
 * idle are muted; landed is green. */
export const STATE_TONE: Record<StateIconName, IconTone> = {
  "st-working": "text",
  "st-asks": "attn",
  "st-review": "attn",
  "st-paused": "attn",
  "st-failed": "danger",
  "st-offline": "danger",
  "st-waiting": "muted",
  "st-idle": "muted",
  "st-landed": "done",
};

/** Each state's word (SPEC §5.3), for its tooltip and screen-reader label.
 * `st-waiting` also stands for "Waits for memory", "Waits · 3:40 pm" and
 * "Asleep": the caller passes the exact word as the label. */
export const STATE_WORD: Record<StateIconName, string> = {
  // The words of the one table (words/words.json, SPEC §17.1).
  "st-working": stateWord("working"),
  "st-asks": stateWord("asks"),
  "st-review": stateWord("review"),
  "st-paused": stateWord("paused"),
  "st-failed": stateWord("failed"),
  "st-offline": stateWord("offline"),
  // Not yet the table's "Waits": the route views read this one (T-171 report).
  "st-waiting": "Waiting",
  "st-idle": stateWord("idle"),
  "st-landed": stateWord("landed"),
};

/** The route editor's stop kinds and the glyph each one draws. `you` and the
 * older `perch` are the stop that waits for you: a raised hand, never a bird.
 * A kind not listed here draws `stop-other`. */
/** A Ship stop's glyph by its lane: the app's own commit, push, pr and merge
 * glyphs (judge 8 finding 9: Commit, Push and Open PR shared one up-arrow
 * and read as three copies of one stop). */
const LANE_ICON: Readonly<Record<string, IconName>> = { commit: "commit", push: "push", pr: "pr", merge: "merge" };

/** The icon kind of a stop: a Ship stop's is "ship:<lane>" (its lane's
 * glyph, through stopIconName), any other's its kind. A Ship stop with no
 * lane is a Push (the server's default). */
export function stepIconKind(step: { kind: string; config?: Record<string, unknown> | null }): string {
  if (step.kind !== "ship") return step.kind;
  const lane = String(step.config?.lane ?? "push")
    .trim()
    .toLowerCase();
  return LANE_ICON[lane] ? "ship:" + lane : "ship";
}

/** The step kind behind an icon kind: "ship:push" → "ship". */
export function kindOfIcon(icon: string): string {
  return String(icon ?? "").startsWith("ship:") ? "ship" : icon;
}

export function stopIconName(kind: string): IconName {
  if (kind === "you" || kind === "perch") return "stop-you";
  if (typeof kind === "string" && kind.startsWith("ship:") && LANE_ICON[kind.slice(5)]) return LANE_ICON[kind.slice(5)];
  const name = "stop-" + kind;
  return (ICON_FAMILIES["Route stops"] as readonly string[]).includes(name) ? (name as IconName) : "stop-other";
}

export function isIconName(name: string): name is IconName {
  return (ICON_NAMES as readonly string[]).includes(name);
}
