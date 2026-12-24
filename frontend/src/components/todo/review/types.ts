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
  };
  check: { session: string; state: string } | null;
  /** On an open card: how far a Looks good carries the work now and the
   * effect line in words, computed by the server from the session's
   * Fast-track (which a route's ship stop arms too). */
  ship?: { far: string; effect: string };
}

/** What a verdict POST sends (`dismiss` is the card's quiet way out). */
/** "reopen" is Undo: a Dismiss, or a Looks good that shipped nothing, goes
 * back to waiting (the server refuses it for anything that left the card). */
export type ReviewVerdict = "looks_good" | "send_back" | "dismiss" | "reopen";
