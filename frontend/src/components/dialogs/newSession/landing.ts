/** Where a session started from New lands on the Canvas.
 *
 * The Canvas (Routes › Canvas, SkyView) has no form of its own: + New, its
 * key, a double-click on empty space and the Session chip all open the one
 * New dialog (SPEC §7.8 retires the old card's "Then run"). The session still
 * lands where the person was looking: the Canvas registers a host while it is
 * on screen, and New's create path asks it at the press.
 *
 *  - `armLanding` — the Canvas, opening New from a point (a double-click, a
 *    drop): the spot under the pointer.
 *  - `takeLanding` — the create, at the press: the armed spot, else the
 *    middle of the Canvas's view; null when the Canvas is not showing.
 *  - `landingPending` / `landingCreated` / `landingFailed` — the optimistic
 *    row, the answer, a refusal: the Canvas pins the line there (and tidies a
 *    guessed title away), exactly as the old card's callbacks did.
 *  - `dropLanding` — New closed without starting anything.
 *
 * A refusal arms the spot again: the form comes back, and its next Start
 * lands in the same place. */

export interface LandingSpot {
  x: number;
  y: number;
}

export type Landing = LandingSpot;

export interface LandingHost {
  /** Where to land when nothing was armed (the middle of the view), or null
   * when the Canvas is not what the person is looking at. */
  here(): LandingSpot | null;
  pending(l: Landing, guess: string): void;
  created(l: Landing, title: string, guess: string): void;
  failed(l: Landing, guess: string): void;
}

let host: LandingHost | null = null;
let armed: Landing | null = null;

/** The Canvas, while mounted. */
export function registerLandingHost(h: LandingHost): () => void {
  host = h;
  return () => {
    if (host === h) host = null;
  };
}

export function armLanding(l: Landing): void {
  armed = { ...l };
}

export function dropLanding(): void {
  armed = null;
}

/** At the press: this create's landing, or null (no Canvas on screen). */
export function takeLanding(): Landing | null {
  const l = armed;
  armed = null;
  if (!host) return null;
  if (l) return l;
  const here = host.here();
  return here ? { x: here.x, y: here.y } : null;
}

export function landingPending(l: Landing | null, guess: string): void {
  if (l && guess) host?.pending(l, guess);
}

export function landingCreated(l: Landing | null, title: string, guess: string): void {
  if (l && title) host?.created(l, title, guess);
}

export function landingFailed(l: Landing | null, guess: string): void {
  if (!l) return;
  armed = l;
  if (guess) host?.failed(l, guess);
}
