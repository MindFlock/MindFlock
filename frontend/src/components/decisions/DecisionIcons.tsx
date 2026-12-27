/** Decisions — the glyph of a card's kind (SPEC §6.2's Glyph column), drawn
 * with <Icon> from the one icon set (icons/sprite.svg): no hand-drawn paths
 * here. The compact card's line 1, the Needs you list and the "Next:" line
 * use it; the full card's head never does (it shows the agent's logo).
 *
 * The glyph takes its colour from where it sits (`currentColor`): the card
 * and the list colour it by the card's tone (amber waits on you, red failed,
 * green finished), the only colour a card carries. */

import type { DecisionFamily, DecisionKind } from "../../lib/decisions";
import { Icon, type IconName, type IconSize } from "../../icons";

/** The glyph of each card kind (SPEC §6.2). */
export const KIND_GLYPH: Readonly<Record<DecisionKind, IconName>> = {
  permission: "k-permission",
  plan_prompt: "k-plan",
  choice: "k-question",
  question: "k-question",
  ready_to_check: "k-review",
  verify: "k-review",
  route_step: "k-stop",
  route_paused: "k-paused",
  halted: "k-failed",
  checks_failed: "k-failed",
  unattended: "k-failed",
  plan: "k-plan",
  team: "k-plan",
  ship: "k-ship",
  ready_for_pr: "k-ship",
  agent_stopped: "st-offline",
  usage_limit: "k-account",
  // T-165 (components/decisions/kinds/extra)
  setup: "k-permission",
  budget: "k-paused",
  scope: "k-permission",
  branch_moved: "k-ship",
  pr_checks: "k-failed",
  // T-178: two sessions change one file
  overlap: "merge",
  // A served card drawn from its copy: its own glyph is the server's
  // (DecisionCard's head, GroupedList's row); this is the fallback.
  ask: "k-question",
};

/** The glyph of each card family (lib/decisions FAMILY_OF), for a surface
 * that only knows the family. */
export const FAMILY_GLYPH: Readonly<Record<DecisionFamily, IconName>> = {
  permission: "k-permission",
  question: "k-question",
  check: "k-review",
  route: "k-stop",
  halted: "k-failed",
  ship: "k-ship",
  plan: "k-plan",
  team: "k-plan",
};

/** The glyph of a card: a to-do from Your list is a check (an approval). */
export function kindGlyph(kind: DecisionKind, todo = false): IconName {
  return todo ? "check" : KIND_GLYPH[kind] || "k-question";
}

/** The nearest size the icon set draws (12, 14, 16, 18, 24). */
function snap(size: number): IconSize {
  if (size <= 12) return 12;
  if (size <= 14) return 14;
  if (size <= 16) return 16;
  if (size <= 18) return 18;
  return 24;
}

type DecisionIconProps =
  | { kind: DecisionKind; todo?: boolean; family?: undefined; size?: number }
  | { family: DecisionFamily; kind?: undefined; todo?: undefined; size?: number };

export function DecisionIcon(p: DecisionIconProps) {
  const name = p.kind ? kindGlyph(p.kind, p.todo) : FAMILY_GLYPH[p.family];
  return <Icon name={name} size={snap(p.size ?? 16)} className="dc-icon" />;
}
