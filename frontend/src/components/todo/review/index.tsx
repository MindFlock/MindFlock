/** Ready to check — the To-do dialog's check cards (docs/vision/todo.md
 * "Check cards"). The dialog imports from here:
 *  - `useReviewCards()`: the open cards, kept current (GET /api/todo/review,
 *    refetched on the `todo.review` event);
 *  - `<ReadyToCheckGroup selectedId onSelect/>`: the list group;
 *  - `<CheckCardDetail id onClose? onOpened?/>`: the right-hand detail.
 * Pure rules in model.ts, fetches and actions in data.ts. */

import "./review.css";

export type { ReviewCard, ReviewClaim, ReviewEvidence, ReviewStep, ReviewVerdict } from "./types";
export { useReviewCards, useReviewQuery, refreshReviewCards, postCheck, postStep, postVerdict, REVIEW_KEY } from "./data";
export { ReadyToCheckGroup, ReadyToCheckList, StatusChip, SessChip } from "./ReadyToCheckGroup";
export type { ReadyToCheckGroupProps } from "./ReadyToCheckGroup";
export { CheckCardDetail, CheckCardView } from "./CheckCardDetail";
export type { CheckCardDetailProps, CheckCardViewProps } from "./CheckCardDetail";
export { cardStatus, isListed, listedCards, proofCount, looksGoodNote } from "./model";
export type { CardStatus, StatusKind } from "./model";
