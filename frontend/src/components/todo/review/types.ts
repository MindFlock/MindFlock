/** The check-card wire types: `GET /api/todo/review` → `{cards: ReviewCard[]}`
 * (docs/vision/todo.md "Check cards"). */

export interface ReviewEvidence {
  result: "pass" | "fail" | "none";
  how?: string;
  by?: "agent" | "independent" | "you";
  at?: number;
  link?: string;
  output?: string;
}
export interface ReviewClaim {
  text: string;
  evidence: ReviewEvidence;
}
export interface ReviewStep {
  text: string;
  expect: string;
  result: "works" | "doesnt" | null;
}
export interface ReviewCard {
  id: string;
  session: string;
  title: string;
  branch: string;
  base: string;
  ahead: number;
  diff: { files: number; added: number; removed: number };
  pr: { number: number; url: string; state: string } | null;
  finished_at: number;
  claims: ReviewClaim[];
  steps: ReviewStep[];
  /** `shipping`: the Fast-track rung a Looks good started ("" / null: it
   * shipped nothing). `outcome`: what that really did, once known ("PR #412
   * opened into main", "Marked reviewed — nothing ships"). */
  verdict: {
    state: "open" | "looks_good" | "sent_back" | "dismissed";
    at?: number;
    note?: string;
    shipping?: string | null;
    outcome?: string;
    /** A Looks good that stopped half way (backend core.carry): the card is
     * open again with only the rest on its button. */
    half?: { far: string; done: string[]; rest: string[]; reason: string; at: number } | null;
  };
  check: { session: string; state: string } | null;
  /** On an open card: how far a Looks good carries the work now, the
   * effect line and the button's words, computed by the server (backend
   * core.carry: the card's chip, the project's rule, or, before a rule is
   * set on an updated install, the session's own route). */
  ship?: { far: string; effect: string; label?: string; rule?: string };
}

/** What a verdict POST sends (`dismiss` is the card's quiet way out). */
/** "reopen" is Undo: a Dismiss, or a Looks good that shipped nothing, goes
 * back to waiting (the server refuses it for anything that left the card). */
export type ReviewVerdict = "looks_good" | "send_back" | "dismiss" | "reopen";
