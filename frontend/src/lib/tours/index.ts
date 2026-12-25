/** The one tour (SPEC §10.3, decision 83): "Show me around (1 min)" from the
 * one welcome card in the corner after the first session starts
 * (components/onboarding/WelcomeTour). Nothing opens by itself over your
 * work: every per-surface tour that used to open on the first visit to New,
 * Settings, Incoming, Routes or the Canvas is gone, and so is every tour replay.
 * What explains a page now is its own "About this page", opened only when
 * asked for.
 *
 * THE CONTRACT — a step points at `target`, a CSS selector resolved in
 * `document` (a selector LIST is fine: the first match in the page wins). `""`,
 * or a target that isn't on screen, centres the card and still shows the
 * step. A target below the fold of a scrolling pane is scrolled into view by
 * the coach mark itself.
 *
 * Rendered by components/onboarding/CoachTour.tsx (CoachTourHost), opened by
 * the store's `openCoachTour` from the welcome card's "Show me around".
 * Esc ends it; closing it any way marks it seen (synced pref `tours_seen`).
 * Pure data: no React, no store. */

import { WELCOME_TOUR } from "./welcome";

export type TourId = "welcome";

export interface TourStep {
  /** CSS selector resolved in `document`; "" centres the card. */
  target: string;
  title: string;
  /** One plain sentence. */
  body: string;
}

export interface TourDef {
  id: TourId;
  title: string;
  steps: TourStep[];
}

export const TOURS: Record<TourId, TourDef> = {
  welcome: WELCOME_TOUR,
};

/** Every tour: there is one. */
export const TOUR_IDS: readonly TourId[] = ["welcome"];

export function isTourId(v: unknown): v is TourId {
  return typeof v === "string" && (TOUR_IDS as readonly string[]).includes(v);
}
