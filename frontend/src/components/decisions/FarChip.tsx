/** "After Yes: [commit, push, open PR ▾] · set for acme-api" — the line
 * under a check card's buttons (SPEC §6.1.1, T-177).
 *
 * The chip's words and the rule after it are the server's (GET
 * /api/decisions `review.far` / `far_rule`, backend core.carry), the same
 * code that carries the work out. Picking another end changes it for this
 * card only (POST /api/carry/cards/<id>); the server answers with the card's
 * new words, and the list refetches so the button says them before it can
 * be pressed again. "Change acme-api's rule…" goes to the setting
 * (Settings › the project › When you say it looks good).
 *
 * No chip on a card whose ends can't change (its session is closed, or it is
 * the rest of a run that stopped half way): the line then says only how far
 * it goes and why. */

import { useState } from "react";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import type { ServerReview } from "../../lib/oneList";
import { ONE_LIST_KEY } from "../../lib/oneList";
import { showSettingsPlace } from "../../lib/openSettings";
import { queryClient } from "../../state/queries";
import { chipClass } from "../ui/Chip";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";

/** The chip's words for an end ("" = mark it reviewed). */
export function farWords(review: Pick<ServerReview, "far" | "far_options">, far = review.far): string {
  const hit = (review.far_options || []).find((o) => o.id === far);
  if (hit) return hit.label;
  return FAR_FALLBACK[far] ?? far;
}

/** The five ends in words, for a card served without its options. */
export const FAR_FALLBACK: Readonly<Record<string, string>> = {
  "": "mark it reviewed",
  commit: "commit",
  push: "commit, push",
  pr: "commit, push, open PR",
  merge: "commit, push, open PR, merge when green",
};

/** The line's lead: how far the card's Yes carries the work ("How far it
 * goes" read as a riddle to a newcomer, judge 3; "Yes goes as far as:" and
 * "Yes also does:" were read twice by judges 5 and 7). mobile-stack.js and
 * cli_plain.py say the same. */
export const FAR_LEAD = "After Yes:";

/** "Change acme-api's rule…", or the project's own words when it has no
 * short name. */
export function ruleDoorLabel(review: Pick<ServerReview, "project_name">): string {
  return "Change " + (review.project_name ? review.project_name + "'s" : "the project's") + " rule…";
}

/** The menu: the five ends (the one in use checked), back to the rule when
 * this card has its own, and the door to the setting. Pure. */
export function farMenu(review: ServerReview, pick: (far: string | null) => void, openRule: (() => void) | null): MenuEntry[] {
  const out: MenuEntry[] = [{ kind: "group", label: "For this card only" }];
  for (const o of review.far_options || []) {
    out.push({ id: "far-" + (o.id || "reviewed"), label: o.label, checked: o.id === review.far, onSelect: () => pick(o.id) });
  }
  if (review.far_source === "card") out.push({ id: "far-rule", label: "Back to the project's rule", icon: "undo", onSelect: () => pick(null) });
  if (openRule && review.project) out.push({ kind: "group" }, { id: "far-setting", label: ruleDoorLabel(review), icon: "gear", onSelect: openRule });
  return out;
}

export interface FarChipProps {
  review: ServerReview;
  /** The served card's id (POST /api/carry/cards/<id>). */
  cardId: string;
  /** The person's own pick failed, or the card was answered meanwhile. */
  onError?(line: string): void;
  compact?: boolean;
}

/** The line under the buttons (see the header). */
export function FarChip({ review, cardId, onError, compact }: FarChipProps) {
  const m = useMenuTrigger();
  const [busy, setBusy] = useState(false);
  const words = farWords(review);
  const canPick = !!cardId && (review.far_options || []).length > 0;
  const pick = (far: string | null) => {
    if (busy || far === review.far) return;
    setBusy(true);
    api<{ ok?: boolean; card?: unknown }>("/api/carry/cards/" + encodeURIComponent(cardId), { method: "POST", json: { far } })
      .then(
        () => void queryClient.invalidateQueries({ queryKey: ONE_LIST_KEY }),
        (e) => onError?.(String((e as Error)?.message || "Couldn't change how far it goes"))
      )
      .finally(() => setBusy(false));
  };
  const openRule = review.project ? () => showSettingsPlace("projects/" + review.project) : null;
  return (
    <p className={"dc-far" + (compact ? " dc-far-compact" : "")} data-source={review.far_source || undefined}>
      <span className="dc-far-lead">{FAR_LEAD}</span>{" "}
      {canPick ? (
        <>
          <button
            type="button"
            {...m.triggerProps}
            className={chipClass({ outline: review.far_source === "card" }) + " dc-far-chip"}
            disabled={busy}
            aria-label={FAR_LEAD + " " + words + ". Change it for this card"}
            title="Change it for this card only"
          >
            <span className="ui-chip-label">{words}</span>
            <Icon name="chev-d" size={12} />
          </button>
          {m.open && <Menu {...m.menuProps} label="How far Yes goes" entries={farMenu(review, pick, openRule)} />}
        </>
      ) : (
        <b className="dc-far-words">{words}</b>
      )}
      {review.far_rule && <span className="dc-far-rule"> · {review.far_rule}</span>}
    </p>
  );
}
