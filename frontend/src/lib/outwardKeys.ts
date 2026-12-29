/** Which key may press a card's Yes — the server says it (SPEC §6.3, OD-85,
 * OD-99, T-179).
 *
 * Every card `GET /api/decisions` serves carries `yes.outward` (its Yes
 * sends work out of this computer) and `yes.careful` (no key at all); the
 * server's `decisions.YES_KEYS` names every kind, pinned by
 * tests/unit/test_yes_keys.py. This file finds the server's card for a card
 * of the web's own (lib/decisions) and hands lib/cardFace those two flags:
 *
 *   plain    Y presses it.
 *   outward  plain Y does nothing but say why (OUTWARD_LINE) and Enter never
 *            presses it; on a clean card (not careful, no failed check) the
 *            button shows ⇧Y and Shift+Y presses it.
 *   careful  no key: the button says "no key" and is clicked (CAREFUL_LINE).
 *
 * The match is the same session AND a kind that can be the same ask (one
 * card per session on the server; the web may hold another kind for that
 * session, and its flags must not borrow the wrong card's). With no match
 * (an older server, a card only the web has) lib/cardFace keeps its old
 * reading of the label, so nothing gets a key it did not have. Pure, but
 * for `useServerCards`. */

import type { DecisionKind } from "./decisions";
import { useSyncExternalStore } from "react";
import { queryClient } from "../state/queries";
import { ONE_LIST_KEY, refsOf, type Matchable, type OneList, type ServerCard } from "./oneList";

/** The server's key flags for one card. */
export interface ServerKeys {
  outward: boolean;
  careful: boolean;
  /** Extras' ops that send work out (their R/key is off: "run_again"). */
  outwardOps: string[];
  /** The served card itself: a card to check takes its words, its review
   * block and how far its Yes goes from here (backend core.carry); every
   * card takes its headline (lib/cardFace servedHeadline). */
  served?: ServerCard;
  /** The served card has no Yes: these flags say nothing about the web
   * card's own Yes (lib/cardFace guardOutward leaves it alone); it is here
   * for its headline only. */
  headlineOnly?: boolean;
}

/** The server kinds a web card kind can be (lib/decisions `DecisionKind` →
 * backend decisions GLYPHS' kinds). A kind missing here is taken out of the
 * stack and the server's bare copy is drawn, so the compiler asks for every
 * kind (the plan card was missing once: a plan nobody could read). Left out:
 * a usage limit is never counted; an overlap and an ask are the copies. */
const KINDS = {
  permission: ["permission"],
  plan_prompt: ["plan"],
  choice: ["choice"],
  question: ["question"],
  ship: ["ship"],
  team: ["team_step", "plan", "ready_for_pr", "approval", "memory"],
  route_step: ["stop", "verify_stop"],
  route_paused: ["paused"],
  halted: ["failed_stop"],
  plan: ["plan"],
  ready_to_check: ["review"],
  ready_for_pr: ["ready_for_pr"],
  unattended: ["scheduled_failure"],
  agent_stopped: ["agent_closed"],
  checks_failed: ["checks"],
  verify: ["verify"],
  budget: ["budget"],
  scope: ["scope"],
  branch_moved: ["branch_moved"],
  pr_checks: ["pr_checks"],
} satisfies Record<Exclude<DecisionKind, "usage_limit" | "overlap" | "ask" | "setup">, readonly string[]>;
export const SERVER_KINDS: Readonly<Record<string, readonly string[]>> = KINDS;

/** The server's flags for `card` from the served list, or null (no card of
 * a kind it could be, or one without a Yes). */
export function serverKeysFor(card: Matchable & { kind: string }, cards: readonly ServerCard[] | null | undefined): ServerKeys | null {
  if (!cards?.length) return null;
  // A served copy (kind "ask", kinds/served) is its server card: its own
  // flags, never its label read as words ("Commit it" commits here only).
  const copyOf = (card as { served?: { id?: string } }).served?.id;
  const kinds = SERVER_KINDS[card.kind];
  if (!kinds && !copyOf) return null;
  const refs = new Set(refsOf(card));
  const hit = copyOf ? cards.find((c) => "id" in c && c.id === copyOf) : cards.find((c) => refs.has(c.ref) && kinds!.includes(c.kind));
  if (!hit) return null;
  // A card with no Yes still gives its headline: the phone, the bell and
  // the corner card print the server's, so the big card does too (judge
  // finding 3: two headlines for one card).
  return keysOf(hit) ?? { outward: false, careful: false, outwardOps: [], served: "id" in hit ? hit : undefined, headlineOnly: true };
}

/** A server card's own flags (the corner card reads them directly). */
export function keysOf(c: Pick<ServerCard, "yes" | "extras"> & Partial<ServerCard>): ServerKeys | null {
  if (!c.yes) return null;
  return {
    outward: !!c.yes.outward,
    careful: !!c.yes.careful,
    outwardOps: (c.extras || []).filter((x) => x.outward).map((x) => x.op),
    served: "id" in c ? (c as ServerCard) : undefined,
  };
}

/** The server's cards as last read (lib/oneList's query, which the lower
 * bar keeps live); null before the first read. Reads the cache only, so a
 * tile never starts a fetch of its own. */
export function useServerCards(): readonly ServerCard[] | null {
  return useSyncExternalStore(subscribeList, listCards, () => null);
}

function subscribeList(fn: () => void): () => void {
  return queryClient.getQueryCache().subscribe(fn);
}

function listCards(): readonly ServerCard[] | null {
  return queryClient.getQueryData<OneList | null>(ONE_LIST_KEY)?.cards ?? null;
}

/** What plain Y says on a card whose Yes sends work out (SPEC §6.3). */
export const OUTWARD_LINE = "Plain Y is off on this card because its Yes sends work out of this computer. Press Shift+Y, or click the button.";
/** What a key says on a careful card, or an outward one whose check failed. */
export const CAREFUL_LINE = "No key presses this Yes: a check failed or it is marked careful. Click the button.";
/** The button's mark where its key would be: no key at all. */
export const NO_KEY = "no key";
/** The chord shown on a clean outward Yes. */
export const SHIFT_Y = "⇧Y";
