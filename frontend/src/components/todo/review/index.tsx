/** Ready to check — the To-do dialog's check cards (docs/vision/todo.md
 * "Check cards"). STUB: the interface the dialog builds against; the
 * check-cards worker replaces this file with the real list, card and data. */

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
  verdict: { state: "open" | "looks_good" | "sent_back" | "dismissed"; at?: number; note?: string };
  check: { session: string; state: string } | null;
}

/** GET /api/todo/review, kept current (refreshes on the todo.review event). */
export function useReviewCards(): { cards: ReviewCard[]; loading: boolean } {
  return { cards: [], loading: false };
}

/** The "Ready to check" group of the dialog's list: one row per open card.
 * Draws nothing when there are none. */
export function ReadyToCheckGroup(_p: { selectedId: string | null; onSelect(id: string): void }) {
  return null;
}

/** The right-hand detail for a card: claims with proof, check-it-yourself
 * steps, the verdict bar. */
export function CheckCardDetail(_p: { id: string; onClose?(): void }) {
  return null;
}
