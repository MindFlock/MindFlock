/**
 * The Sky's "glance" level (UX unity pass, 2026-12): under this zoom a route
 * card draws its plane-size type at under ~10px on screen (the All view's
 * first fit is 62 %: 11px labels came out at 6.8px). So a card at a glance
 * drops its detail — the branch, a stop's summary and reason, timers, the
 * return-loop labels — and counter-scales what stays (a stop's name, the
 * state chip, a stop's own buttons) to read ≥ ~10px. The card's geometry
 * never changes: only what is drawn inside it (SkyChain.css "Glance").
 *
 * Pure (no component, no stylesheet): SkyLine and GroundedLine both read it,
 * and neither may pull the other's CSS in earlier.
 */
export const GLANCE_BELOW = 0.9;

/** Whether a line at this zoom draws at a glance. */
export const atGlance = (z: number | undefined): boolean => (z || 1) < GLANCE_BELOW - 1e-9;
