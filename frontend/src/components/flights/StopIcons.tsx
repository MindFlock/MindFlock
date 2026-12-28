/** Round 18: the icon a chain's tile draws (SkyChain) and the family colour it
 * wears. The stroke icons themselves are Bird.tsx's `StopIcon` (the palette,
 * the classic boxes, the inspector draw the same); this adds the glyphs only
 * a tile needs — the Handoff ("Start a chain") and a group — and the
 * kind → family map for a host that has no `kinds` list. */

import type { StepKindDef } from "../../lib/flights";
import type { DiagramNode } from "../../lib/flightDiagram";
import { Icon, kindOfIcon, type IconName } from "../../icons";
import { StopIcon, nearestIconSize } from "./Bird";

/** The palette's families (round 15) plus `flow` (one chain driving
 * another: the Handoff). A tile's icon is painted in its family's colour
 * (SkyChain.css `.sky-fam-*`). */
export type StopFamily = "work" | "ship" | "outside" | "people" | "flow";

/** The server's own families (backend/web/core/flights.py `_FAMILY` plus
 * each plug-in kind's `spec["family"]` in core/flight_kinds/, as
 * `GET /api/flights/kinds` sends them), for when no `kinds` list is at hand.
 * Keep it the server's word for word: Loop is work (it repeats earlier
 * stops), Checkpoint is ship. `perch` is the tile's name for `you`. Unknown
 * kinds are "outside", as the server says. */
const FAMILY: Record<string, StopFamily> = {
  agent: "work",
  task: "work",
  split: "work",
  join: "work",
  command: "work",
  test: "work",
  judge: "work",
  review: "work",
  loop: "work",
  ship: "ship",
  checks: "ship",
  reviews: "ship",
  land: "ship",
  sync: "ship",
  checkpoint: "ship",
  wait: "outside",
  notify: "outside",
  ticket: "outside",
  budget: "outside",
  call: "outside",
  listen: "outside",
  preview: "outside",
  screenshot: "outside",
  you: "people",
  perch: "people",
  verify: "people",
  behaviors: "people",
  someone: "people",
  handoff: "flow",
};

const FAMILIES: ReadonlySet<string> = new Set(["work", "ship", "outside", "people", "flow"]);

/** A kind's family: the server's word when `kinds` names it, else ours. */
export function kindFamily(kind: string, kinds?: readonly Pick<StepKindDef, "kind" | "family">[] | null): StopFamily {
  const f = kinds?.find((k) => k.kind === kind)?.family;
  if (f && FAMILIES.has(f)) return f as StopFamily;
  return FAMILY[kind] || "outside";
}

/** A node's family: a perch is people, a group takes its first sub-step's,
 * a session / branch tile is work. */
export function nodeFamily(n: Pick<DiagramNode, "kind" | "icon" | "perch" | "group">, kinds?: readonly Pick<StepKindDef, "kind" | "family">[] | null): StopFamily {
  if (n.perch) return "people";
  if (n.kind === "group") return n.group?.steps[0] ? kindFamily(n.group.steps[0].kind, kinds) : "work";
  if (n.kind === "session" || n.kind === "child" || n.kind === "branch" || n.kind === "parent") return "work";
  return kindFamily(kindOfIcon(n.icon), kinds);
}

/** The icon a tile shows for `kind` (`n.perch ? "perch" : n.icon`; the
 * Behaviors tile and a Verify stop standing in for it: "behaviors"). Every
 * tile draws a glyph of the set: a stop its `stop-*` glyph (Bird's
 * `StopIcon`), the Handoff the arrow out of a box (it starts another chain),
 * the Behaviors tile the shield with a check, a group the stacked lines. */
export function TileIcon({ kind, size = 24 }: { kind: string; size?: number }) {
  const name: IconName | null = kind === "handoff" ? "external" : kind === "behaviors" ? "stop-checks" : kind === "group" ? "queue" : null;
  if (name) return <Icon name={name} size={nearestIconSize(size)} className={"fl-stop-icon fl-tile-" + kind} />;
  return <StopIcon kind={kind} size={size} />;
}
