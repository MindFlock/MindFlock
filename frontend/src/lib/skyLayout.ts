/** The Sky's geometry and its lines — pure, so the sky view (components/
 * flights/SkyView.tsx) and the tests read one rule (docs/flights.md "The Overview").
 *
 * The sky is one plane, panned and zoomed as a whole: a point on it maps to
 * the screen as `plane * z + (x, y)` (one `translate(x, y) scale(z)` on one
 * container). Every session is a LINE on it — its row of blocks — at a
 * position the owner dragged it to (pinned, in the per-device layout store
 * `mf_sky_layout` with the line's size and its open box, keyed by session
 * title) or, until then or after a Tidy, one `assignSpots` gives it ONCE when
 * it first appears: rows of lines left to right, newest first, wrapping at
 * the sky's width, never on top of another line. It keeps that spot while it
 * grows or shrinks; only Tidy places it again.
 *
 * Which sessions get a line is the view's (`skyLineTitles`): All and Mine
 * (every session), Perched on you (lines waiting on you), This session (the
 * focused session's line alone). In every view but This session a worker whose
 * lead has a line is drawn INSIDE that line (a branch, its own bird), never
 * as a line of its own (round 12). Hidden helpers (`hidden_by`, a verify run)
 * never get one. */

import type { Instance } from "../api/types";
import { isShown, rowWaitsOnYou, type Flight, type FlightRow, type StepKindDef } from "./flights";
import { deriveSessionState } from "./sessionState";

// --- Geometry ------------------------------------------------------------------

export interface Pos {
  x: number;
  y: number;
}

/** A line to place: its session title and its drawn size (plane px). */
export interface LineBox {
  id: string;
  w: number;
  h: number;
}

export interface Rect extends Pos {
  w: number;
  h: number;
}

/** Where auto-placed lines go: from (left, top), wrapping at `width`. */
export interface PlaceArea {
  width: number;
  left?: number;
  top?: number;
}

/** The space kept between two lines. */
export const SKY_GAP = 64;
/** The plane's margin, and the intake lane's width at its left edge. */
export const SKY_MARGIN = 40;
export const INTAKE_W = 240;
/** Where the first auto-placed line starts: right of the intake lane. */
export const LINES_LEFT = SKY_MARGIN + INTAKE_W + 48;

/** The intake lane is a sky object like a line (docs/flights.md "As built:
 * round 12 sky"): its layout entry is this key (x / y / pinned, `open` =
 * expanded), it is placed first, before every line, and drags by its head. */
export const INTAKE_KEY = "intake";
/** The expanded lane's width: every source's items in full. */
export const INTAKE_OPEN_W = 420;

/** The intake lane's size before it has measured itself: its width, folded
 * or expanded, and a guess at its height. Once measured, its measure. */
export const INTAKE_MIN_W = 200;
export const INTAKE_MIN_H = 160;
export const INTAKE_MAX_W = 1200;
export const INTAKE_MAX_H = 1600;

/** A sky object's frame when the owner dragged its corner (`w`/`h` on its
 * layout entry), clamped to `min`–`max`; null when it sizes itself. The
 * intake lane's and the floating palette's (docs/flights.md "As built:
 * round 13 sky"). */
export function objectFrame(
  stored: StoredLine | undefined,
  min: { w: number; h: number },
  max: { w: number; h: number }
): { w: number; h: number } | null {
  if (!stored || !Number.isFinite(stored.w) || !Number.isFinite(stored.h)) return null;
  return {
    w: Math.min(max.w, Math.max(min.w, Math.round(stored.w as number))),
    h: Math.min(max.h, Math.max(min.h, Math.round(stored.h as number))),
  };
}

/** The lane's frame when the owner dragged its corner, clamped; null when it
 * sizes itself. */
export function intakeFrame(stored: StoredLine | undefined): { w: number; h: number } | null {
  return objectFrame(stored, { w: INTAKE_MIN_W, h: INTAKE_MIN_H }, { w: INTAKE_MAX_W, h: INTAKE_MAX_H });
}

/** The floating palette (layout key "palette", SkyPalette): its size before
 * it measured itself, and the range its corner sizes it in. */
export const PALETTE_W = 360;
export const PALETTE_H = 300;
export const PALETTE_MIN = { w: 220, h: 140 };
export const PALETTE_MAX = { w: 1400, h: 1200 };
export const paletteFrame = (stored: StoredLine | undefined) => objectFrame(stored, PALETTE_MIN, PALETTE_MAX);

/** The room kept round a block placed by `spotNear`. */
export const PLACE_GAP = 24;

/** Round 14: "All blocks…" floats the palette LARGE when the owner never
 * sized it — about 60% of the screen's width × 70% of its height (`screen`,
 * px), in plane px at zoom `z`, held to the palette's limits and to the view
 * (`view`: the visible plane), its left edge right of the view's centre unless
 * that would push it out, centred top to bottom. `size`: the frame the owner
 * already gave it (kept; only the spot is chosen). `pad` is screen px. */
export function catalogFrame(view: Rect, screen: { w: number; h: number }, z: number, size?: { w: number; h: number } | null, pad = 16): Rect {
  const k = z > 0 ? z : 1;
  const m = pad / k;
  const fit = (want: number, room: number, lo: number, hi: number) => Math.round(Math.min(hi, Math.max(lo, Math.min(want, room))));
  // A frame the owner gave it stays; only where it sits is chosen.
  const w = size ? size.w : fit((screen.w * 0.6) / k, view.w - 2 * m, PALETTE_MIN.w, PALETTE_MAX.w);
  const h = size ? size.h : fit((screen.h * 0.7) / k, view.h - 2 * m, PALETTE_MIN.h, PALETTE_MAX.h);
  const x = Math.max(view.x + m, Math.min(view.x + view.w / 2 + PLACE_GAP, view.x + view.w - m - w));
  const y = Math.max(view.y + m, view.y + (view.h - h) / 2);
  return { x: Math.round(x), y: Math.round(y), w, h };
}

/** The Finished strip (LandingStrip, layout key "landing", docs/flights.md
 * "As built: round 15 objects"): hidden unless the Sky's ⋯ turns it on (the
 * view then leaves it out of the objects, so it is never placed and the
 * right column keeps no room for it); shown, it is placed right of every
 * line, dragged by its title bar, sized by its corner in this range; its
 * size before it measured itself. */
export const LANDING_KEY = "landing";
export const LANDING_W = 300;
export const LANDING_H = 240;
export const LANDING_MIN = { w: 220, h: 120 };
export const LANDING_MAX = { w: 1200, h: 1600 };
export const landingFrame = (stored: StoredLine | undefined) => objectFrame(stored, LANDING_MIN, LANDING_MAX);

/** A sticky note (StickyNote, layout key "note:<id>"): its size when made,
 * and the range its corner sizes it in. */
export const NOTE_W = 200;
export const NOTE_H = 120;
export const NOTE_MIN = { w: 120, h: 70 };
export const NOTE_MAX = { w: 800, h: 800 };
export const noteFrame = (stored: StoredLine | undefined) => objectFrame(stored, NOTE_MIN, NOTE_MAX);

/** A people block's size (PeopleBlocks; the registry's device entry keeps
 * it too, though devices now show only as drop targets during a drag). */
export const BLOCK_W = 200;
export const BLOCK_H = 64;

/** Where the objects placed RIGHT of every line go (the Finished strip when
 * it is shown, then the people blocks): one column just right of everything already
 * placed (`placed`: every line and object with a spot, at its size), `gap`
 * clear of it, stacked from `top` with half a gap between. With nothing
 * placed, the column starts where the first line would. The column's x is
 * read once per newcomer — its spot is kept like a line's; only a line that
 * grows INTO it moves it (`clearRightColumn`). */
export function rightColumn(placed: readonly Rect[], items: readonly LineBox[], top = SKY_MARGIN, gap = SKY_GAP): Record<string, Pos> {
  const right = placed.reduce((m, r) => Math.max(m, r.x + r.w), 0);
  const x = placed.length ? right + gap : LINES_LEFT;
  const out: Record<string, Pos> = {};
  let y = top;
  for (const it of items) {
    out[it.id] = { x, y };
    y += it.h + gap / 2;
  }
  return out;
}

/** The right column kept clear of the lines: a line that GREW into an object
 * the sky placed right of every line (the Finished strip, the people blocks
 * — `column`: only the auto-placed ones, never one the owner
 * dragged) pushes the column right of everything again (`lines`: every line,
 * the lane and the palette at their sizes now), each keeping its height. The
 * objects make way, never the lines — a chain with a few stops on it used to
 * run under the landing strip (round-consolidate judge). A line closer than
 * half a gap counts as in the way. Nothing in the way: {}. */
export function clearRightColumn(column: readonly PlacedLine[], lines: readonly Rect[], gap = SKY_GAP): Record<string, Pos> {
  if (!column.length || !lines.length) return {};
  if (!column.some((c) => lines.some((l) => hits(c, l, gap / 2 - 1)))) return {};
  const x = lines.reduce((m, r) => Math.max(m, r.x + r.w), 0) + gap;
  return Object.fromEntries(column.map((c) => [c.id, { x, y: c.y }]));
}

/** Where a block of `size` lands when the palette places it (docs/flights.md
 * "Round 13": place, don't tack): the free spot nearest `want` (its top-left
 * with nothing in the way) that overlaps nothing `taken` (with PLACE_GAP
 * round it) and, when `within` is given (the view, plane px), fits inside it.
 * The search walks rings of PLACE_GAP steps out from `want`; with no free
 * spot in the view, the nearest free one anywhere; with none at all, `want`. */
export function spotNear(want: Pos, taken: readonly Rect[], size: { w: number; h: number }, within?: Rect | null): Pos {
  const step = PLACE_GAP;
  const free = (x: number, y: number) => !taken.some((t) => hits({ x, y, w: size.w, h: size.h }, t, PLACE_GAP - 1));
  const inside = (x: number, y: number) =>
    !within || (x >= within.x && y >= within.y && x + size.w <= within.x + within.w && y + size.h <= within.y + within.h);
  const search = (bounded: boolean): Pos | null => {
    for (let r = 0; r <= 80; r++) {
      let best: Pos | null = null;
      let bestD = Infinity;
      for (let i = -r; i <= r; i++)
        for (let j = -r; j <= r; j++) {
          if (Math.max(Math.abs(i), Math.abs(j)) !== r) continue;
          const x = Math.round(want.x + i * step);
          const y = Math.round(want.y + j * step);
          if (bounded && !inside(x, y)) continue;
          const d = Math.hypot(i, j);
          if (d < bestD && free(x, y)) {
            best = { x, y };
            bestD = d;
          }
        }
      if (best) return best;
    }
    return null;
  };
  return (within && search(true)) || search(false) || { x: Math.round(want.x), y: Math.round(want.y) };
}

/** What a sky object that GREW where it sits now covers: the placed lines
 * `movable` (the caller passes only lines it may move — auto-placed, never
 * pinned) that overlap it at its new size and did not at its old one. The
 * lane grows when a source or items arrive or the owner expands it (▸ / ▾);
 * those lines make way (they are placed again, clear of it). Moved (a drag,
 * a drop) or not grown: nothing — the sky never shoves a line for a move. */
export function grownOver(was: Rect | null, now: Rect | null, movable: readonly PlacedLine[]): string[] {
  if (!was || !now || was.x !== now.x || was.y !== now.y || (now.w <= was.w && now.h <= was.h)) return [];
  return movable.filter((p) => hits(p, now, 0) && !hits(p, was, 0)).map((p) => p.id);
}

/** The lane's room: the frame the owner gave it, else its measure (at full
 * detail — `FULL_DETAIL_LODS`), else a guess. */
export function intakeSize(stored: StoredLine | undefined, measured?: { w: number; h: number }): { w: number; h: number } {
  const frame = intakeFrame(stored);
  if (frame) return frame;
  if (measured && measured.w > 0 && measured.h > 0) return measured;
  return stored?.open ? { w: INTAKE_OPEN_W, h: 520 } : { w: INTAKE_W, h: 320 };
}

/** The zoom's range: near has more to show, so it goes past 200%. */
export const ZOOM_MIN = 0.1;
export const ZOOM_MAX = 3;
/** The room a fit keeps round what it shows (screen px). */
export const FIT_PAD = 56;

const hits = (a: Rect, b: Rect, gap: number) =>
  a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

/** Every line's position. A saved one stays where it was put; the rest are
 * packed in the order given (newest first, so the newest sit at the top),
 * each at the top-most, then left-most, spot that overlaps nothing and ends
 * inside the area's width: beside the lines already placed, or in the room
 * a tall line leaves under its shorter neighbours (a row is no longer as
 * tall as its tallest line — the Canvas filled half its window with those
 * gaps). A line wider than the area still gets a row of its own. */
export function placeLines(lines: readonly LineBox[], saved: Readonly<Record<string, Pos>>, area: PlaceArea): Record<string, Pos> {
  const out: Record<string, Pos> = {};
  const taken: Rect[] = [];
  for (const l of lines) {
    const s = saved[l.id];
    if (s && Number.isFinite(s.x) && Number.isFinite(s.y)) {
      out[l.id] = { x: s.x, y: s.y };
      taken.push({ x: s.x, y: s.y, w: l.w, h: l.h });
    }
  }
  const x0 = area.left ?? SKY_MARGIN;
  const y0 = area.top ?? SKY_MARGIN;
  const right = Math.max(area.width, x0 + 1);
  const full: Full = new Map();
  for (const l of lines) {
    if (out[l.id]) continue;
    const at = packSpot(taken, l.w, l.h, x0, y0, right, full);
    out[l.id] = at;
    taken.push({ ...at, w: l.w, h: l.h });
  }
  return out;
}

/** The top-most, then left-most, spot for a w × h box clear of every taken
 * rect by the gap, its left at `x0` or after, its right inside `right`
 * (unless it starts at `x0`: a box wider than the area). Such a spot always
 * starts at `y0` or a gap under some rect, and at `x0` or a gap right of
 * one of the rects beside it — so only those are tried. `full` remembers
 * the tops where a box found no room: rects are only ever added, so a box at
 * least as wide and as tall finds none there either and skips them (a
 * whole `fillWidth` for 200 lines: 2.3 s without it, 0.4 s with it and
 * fewer widths). */
type Full = Map<number, Array<[number, number]>>;
function packSpot(taken: readonly Rect[], w: number, h: number, x0: number, y0: number, right: number, full: Full): Pos {
  const g = SKY_GAP - 1;
  const ys = [...new Set([y0, ...taken.map((t) => t.y + t.h + SKY_GAP).filter((y) => y > y0)])].sort((a, b) => a - b);
  for (const y of ys) {
    const failed = full.get(y);
    if (failed?.some(([fw, fh]) => fw <= w && fh <= h)) continue;
    // The rects this row of the box would meet, top to bottom.
    const band = taken.filter((t) => y < t.y + t.h + g && t.y < y + h + g);
    const xs = [...new Set([x0, ...band.map((t) => t.x + t.w + SKY_GAP).filter((x) => x > x0)])].sort((a, b) => a - b);
    for (const x of xs) {
      if (x > x0 && x + w > right) break;
      if (!band.some((t) => x < t.x + t.w + g && t.x < x + w + g)) return { x, y };
    }
    if (failed) failed.push([w, h]);
    else full.set(y, [[w, h]]);
  }
  // Unreachable (under the lowest rect is always free); kept for safety.
  return { x: x0, y: Math.max(y0, ...taken.map((t) => t.y + t.h + SKY_GAP)) };
}

/** A line that already has its spot: where it sits, at its size now. */
export interface PlacedLine extends Rect {
  id: string;
}

/** Spots for the lines that have none yet — and only for them. A line keeps
 * the spot it was given (its auto spot, or where it was dropped) for as long
 * as it is in the sky, whatever its size does later; a newcomer gets the
 * first free place by `placeLines`' rule, clear of every placed line at its
 * size now. Two placed lines may later grow into each other: the owner drags
 * one, or Tidies, rather than the sky shoving them about. */
export function assignSpots(existing: readonly PlacedLine[], newcomers: readonly LineBox[], area: PlaceArea): Record<string, Pos> {
  const saved: Record<string, Pos> = {};
  for (const e of existing) saved[e.id] = { x: e.x, y: e.y };
  const fresh = newcomers.filter((n) => !saved[n.id]);
  if (!fresh.length) return {};
  const all = placeLines([...existing, ...fresh], saved, area);
  return Object.fromEntries(fresh.map((n) => [n.id, all[n.id]]));
}

/** What `fillWidth` counts besides the lines: `flat` ids count for their
 * width and top only (the intake lane: its height is its own scroll's, as in
 * the toolbar's Fit), and `right` is the column placed right of every line
 * afterwards (the strip, the people) — its widest box plus a gap is added to
 * the width, wherever those objects sit now. `maxZ` is the fit's cap, and
 * `floor` the zoom a fit never goes under (glance.ts `FIT_MIN_Z`). */
export interface FillOpts {
  flat?: readonly string[];
  right?: readonly LineBox[];
  maxZ?: number;
  floor?: number;
}

/** The wrap width that best fills a vw × vh window: `assignSpots` is run at
 * a set of widths from the widest newcomer's (a tall column) up to every
 * newcomer on one row — about two dozen geometric steps, plus the window's
 * own width (`area.width`) and each width at which one more newcomer fits
 * on the first row. The width whose layout a fit shows largest wins (the
 * zoom capped at `maxZ`, 100 %): the rows wrap for the window's shape, so a
 * landscape window gets wide rows and a portrait one a tall column. A tie
 * (everything already fits at `maxZ`, say) goes to the width nearest the
 * window's own, so a few lines are placed in one row as they always were.
 * When even the best would need less than the `floor` (a fleet that truly
 * does not fit: the fit stops at the floor and shows the first ones), the
 * rows are as wide as the window holds at the floor, so the rest is below,
 * a scroll down, never off to the right as well.
 * With no newcomer (nothing to place) or no window, `area.width`. */
export function fillWidth(existing: readonly PlacedLine[], newcomers: readonly LineBox[], area: PlaceArea, vw: number, vh: number, opts: FillOpts = {}): number {
  const natural = area.width;
  const fresh = newcomers.filter((n) => !existing.some((e) => e.id === n.id));
  if (!fresh.length || !(vw > 0) || !(vh > 0)) return natural;
  const pad = FIT_PAD;
  const maxZ = opts.maxZ ?? 1;
  const flat = new Set(opts.flat || []);
  const aside = new Set((opts.right || []).map((r) => r.id));
  const rightW = (opts.right || []).reduce((m, r) => Math.max(m, r.w), 0);
  const x0 = area.left ?? SKY_MARGIN;
  // About two dozen widths, a dozen for a large fleet (each is one packing).
  const steps = fresh.length > 60 ? 12 : 24;
  // Breakpoints: the first row holding one more newcomer each time (at most
  // `steps` of them, spread over the run, for a large fleet).
  const stops: number[] = [];
  let run = x0;
  for (const n of fresh) {
    run += n.w;
    stops.push(run);
    run += SKY_GAP;
  }
  const every = Math.max(1, Math.ceil(stops.length / steps));
  const min = Math.min(natural, x0 + Math.max(...fresh.map((n) => n.w)));
  const max = Math.max(natural, run - SKY_GAP, ...existing.map((e) => e.x + e.w));
  const k = max > min ? (max / Math.max(1, min)) ** (1 / (steps - 1)) : 1;
  const widths = new Set<number>([min, natural]);
  if (max > min) for (let i = 1; i < steps; i++) widths.add(Math.min(max, Math.round(min * k ** i)));
  stops.forEach((s, i) => {
    if (s > min && s <= max && (i % every === 0 || i === stops.length - 1)) widths.add(s);
  });
  const counted = existing.filter((e) => !aside.has(e.id));
  let best = natural;
  let bestZ = -Infinity;
  // At the floor: the shortest layout whose width the window holds there.
  const floor = opts.floor ?? 0;
  let fitsAtFloor = 0;
  let fitsAtFloorH = Infinity;
  const nearer = (a: number, b: number) => Math.abs(Math.log(a / natural)) < Math.abs(Math.log(b / natural));
  for (const width of [...widths].sort((a, b) => a - b)) {
    const spots = assignSpots(existing, fresh, { ...area, width });
    const rects: Rect[] = [...counted, ...fresh.filter((n) => spots[n.id] && !aside.has(n.id)).map((n) => ({ id: n.id, ...spots[n.id], w: n.w, h: n.h }))].map(
      (r) => ({ x: r.x, y: r.y, w: r.w, h: flat.has(r.id) ? 1 : r.h })
    );
    const b = boundsOf(rects);
    if (!b) continue;
    const w = b.w + (rightW > 0 ? rightW + SKY_GAP : 0);
    const z = Math.min(maxZ, (vw - 2 * pad) / w, (vh - 2 * pad) / Math.max(1, b.h));
    if (z > bestZ + 1e-3 || (z > bestZ - 1e-3 && nearer(width, best))) {
      bestZ = Math.max(z, bestZ);
      best = width;
    }
    if (w * floor <= vw - 2 * pad && b.h < fitsAtFloorH) {
      fitsAtFloorH = b.h;
      fitsAtFloor = width;
    }
  }
  return bestZ < floor - 1e-9 && fitsAtFloor ? fitsAtFloor : best;
}

/** Whether two of the rects come closer than `gap`, one of them at least
 * among `movable` (indices; all of them when omitted): a box a flow placed
 * that has since grown into its neighbour. */
export function crowded(rects: readonly Rect[], gap: number, movable?: ReadonlySet<number>): boolean {
  for (let i = 0; i < rects.length; i++)
    for (let j = i + 1; j < rects.length; j++) {
      if (movable && !movable.has(i) && !movable.has(j)) continue;
      const a = rects[i];
      const b = rects[j];
      if (a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap) return true;
    }
  return false;
}

/** The smallest rectangle holding them all, or null for none. */
export function boundsOf(rects: readonly Rect[]): Rect | null {
  if (!rects.length) return null;
  const x = Math.min(...rects.map((r) => r.x));
  const y = Math.min(...rects.map((r) => r.y));
  const w = Math.max(...rects.map((r) => r.x + r.w)) - x;
  const h = Math.max(...rects.map((r) => r.y + r.h)) - y;
  return { x, y, w, h };
}

// --- Pan and zoom --------------------------------------------------------------

/** The camera: screen = plane * z + (x, y). */
export interface SkyCamera {
  x: number;
  y: number;
  z: number;
}

export const clampZoom = (z: number) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Number.isFinite(z) ? z : 1));

/** Zoom to `z` keeping the plane point under the screen point (px, py) where
 * it is — the wheel's and the pinch's zoom. */
export function zoomAt(c: SkyCamera, z: number, px: number, py: number): SkyCamera {
  const nz = clampZoom(z);
  const k = nz / c.z;
  return { z: nz, x: px - (px - c.x) * k, y: py - (py - c.y) * k };
}

/** The plane point under a screen point. */
export function toPlane(c: SkyCamera, px: number, py: number): Pos {
  return { x: (px - c.x) / c.z, y: (py - c.y) / c.z };
}

/** The camera that shows `b` whole in a vw × vh window, centred, never closer
 * than `maxZ` (a lone small line doesn't balloon) nor further than the
 * zoom floor. Nothing to show: the plane's origin at 100%. */
export function fitCamera(b: Rect | null, vw: number, vh: number, maxZ = 1.25, pad = FIT_PAD): SkyCamera {
  if (!b || b.w <= 0 || b.h <= 0 || vw <= 0 || vh <= 0) return { x: 0, y: 0, z: 1 };
  const z = clampZoom(Math.min(maxZ, (vw - 2 * pad) / b.w, (vh - 2 * pad) / b.h));
  // Wider than the window even at the zoom floor: start at its left edge (the
  // intake lane), not its middle — centring would cut both ends off.
  const x = b.w * z + 2 * pad <= vw ? (vw - b.w * z) / 2 - b.x * z : pad - b.x * z;
  // Taller than the window even at the floor: start at its top, not its middle.
  const y = b.h * z + 2 * pad <= vh ? (vh - b.h * z) / 2 - b.y * z : pad - b.y * z;
  return { x, y, z };
}

/** The first picture (a first visit, a new view, `0`): everything when it
 * fits at a legible zoom (no further than far), else the drawn content's
 * WIDTH at no less than `LOD_MID` — anchored top-left, so the intake lane and
 * the newest lines are on screen and the owner pans down to the rest. The
 * toolbar's Fit is the true fit (`fitCamera`): everything, at any zoom. */
export function firstFit(b: Rect | null, vw: number, vh: number, maxZ = 1, pad = FIT_PAD): SkyCamera {
  const all = fitCamera(b, vw, vh, maxZ, pad);
  if (!b || b.w <= 0 || b.h <= 0 || vw <= 0 || vh <= 0 || all.z >= LOD_MID) return all;
  const z = clampZoom(Math.min(maxZ, Math.max(LOD_MID, (vw - 2 * pad) / b.w)));
  return { z, x: pad - b.x * z, y: pad - b.y * z };
}

/** This session's fit (round 21): the focused route to the window's width
 * less `ROUTE_FIT_PAD` a side (and its height), the zoom clamped to
 * [ROUTE_FIT_MIN, ROUTE_FIT_MAX]. Centred; a route still wider (or taller)
 * than the window at the floor starts at its left (top) edge, so its head —
 * the session's name and agent — is never the part cut off. */
export const ROUTE_FIT_PAD = 48;
export const ROUTE_FIT_MIN = 0.6;
export const ROUTE_FIT_MAX = 1.5;
export function fitRoute(b: Rect | null, vw: number, vh: number): SkyCamera {
  if (!b || b.w <= 0 || b.h <= 0 || vw <= 0 || vh <= 0) return { x: 0, y: 0, z: 1 };
  const pad = ROUTE_FIT_PAD;
  const want = Math.min((vw - 2 * pad) / b.w, (vh - 2 * pad) / b.h);
  const z = Math.min(ROUTE_FIT_MAX, Math.max(ROUTE_FIT_MIN, Number.isFinite(want) ? want : 1));
  const x = b.w * z + 2 * pad <= vw ? (vw - b.w * z) / 2 - b.x * z : pad - b.x * z;
  const y = b.h * z + 2 * pad <= vh ? (vh - b.h * z) / 2 - b.y * z : pad - b.y * z;
  return { x, y, z };
}

/** Whether a screen box (the open minimap, viewport px) covers any of these
 * plane rects under camera `c` — the minimap folds to its glyph while it
 * would sit over a route (round 21). */
export function screenBoxCovers(box: Rect, rects: readonly Rect[], c: SkyCamera): boolean {
  return rects.some((r) => {
    const sx = c.x + r.x * c.z;
    const sy = c.y + r.y * c.z;
    return sx < box.x + box.w && sx + r.w * c.z > box.x && sy < box.y + box.h && sy + r.h * c.z > box.y;
  });
}

/** The camera that brings one rectangle to the middle of the window, at `z`. */
export function centerOn(r: Rect, vw: number, vh: number, z: number): SkyCamera {
  const nz = clampZoom(z);
  return { z: nz, x: vw / 2 - (r.x + r.w / 2) * nz, y: Math.max(24, vh / 2 - (r.h * nz) / 2) - r.y * nz };
}

/** The camera that shows a selection's bounds (lines and objects) whole,
 * centred, never closer than 100 % more than `fitCamera`'s own cap — Shift+2
 * and the zoom menu's "Fit selection". Nothing selected: null (the caller
 * leaves the camera be). */
export function fitSelection(rects: readonly Rect[], vw: number, vh: number, maxZ = 1.25): SkyCamera | null {
  const b = boundsOf(rects);
  return b ? fitCamera(b, vw, vh, maxZ) : null;
}

// --- The eased camera (round 17) ---------------------------------------------------

/** How long a fit, a focus or a jump glides (ms); none under reduced motion. */
export const CAM_EASE_MS = 220;

/** Ease-out (cubic): fast away, settling in. */
export const easeOut = (t: number): number => {
  const u = Math.min(1, Math.max(0, t));
  return 1 - (1 - u) ** 3;
};

/** The camera between `from` and `to` at `t` ∈ [0, 1] (already eased): the
 * zoom is interpolated in log space so a zoom-and-pan reads as one motion;
 * at 1 it is exactly `to`. */
export function lerpCamera(from: SkyCamera, to: SkyCamera, t: number): SkyCamera {
  if (t >= 1) return { x: to.x, y: to.y, z: to.z };
  if (t <= 0) return { x: from.x, y: from.y, z: from.z };
  const z = from.z > 0 && to.z > 0 ? Math.exp(Math.log(from.z) + (Math.log(to.z) - Math.log(from.z)) * t) : from.z + (to.z - from.z) * t;
  return { x: from.x + (to.x - from.x) * t, y: from.y + (to.y - from.y) * t, z };
}

export const sameCamera = (a: SkyCamera, b: SkyCamera): boolean => Math.abs(a.x - b.x) < 0.01 && Math.abs(a.y - b.y) < 0.01 && Math.abs(a.z - b.z) < 0.0001;

// --- Semantic zoom ----------------------------------------------------------------

/** How much a box shows at the camera's zoom (its level of detail). The
 * geometry never depends on it — a box and a line keep their plane size at
 * every zoom (the fit reads measured sizes) — only what is drawn inside, and
 * the type's size on screen: far = the icon and the title, large enough to
 * read; mid = today's box; near = the title, the summary, the detail, the
 * reason and the in-box parts, in small plane type so a zoomed-in box holds
 * more words in the same room. */
export type Lod = "far" | "mid" | "near";
/** Below this, far; from it, mid. */
export const LOD_MID = 0.62;
/** From this, near. */
export const LOD_NEAR = 1.15;

export const lodFor = (z: number): Lod => (!(z >= LOD_MID) ? "far" : z < LOD_NEAR ? "mid" : "near");

/** The intake lane's room, once measured, is its measure (unless the owner
 * sized its frame) — and that measure must be its FULL-detail size, whatever
 * the zoom draws now: the lane's level of detail (`.sky-intake[data-lod]`,
 * IntakeLane.css) hides its badges, chips and waiting items at far and grows
 * its type at mid, so the Fit lane is a fraction of the 100 % one. Lines are
 * placed once (`assignSpots`), so a lane measured compact would let lines
 * settle where the full lane later draws over them. The view measures the
 * lane at each of these (a hidden copy of its drawn lane, same width) and
 * keeps the tallest, with what it draws now: mid at the zoom its type grows
 * most, and plain near. */
export const FULL_DETAIL_LODS: ReadonlyArray<{ lod: Lod; z: number }> = [
  { lod: "mid", z: LOD_MID },
  { lod: "near", z: 1 },
];

/** The lines of a near box's longer texts (its summary, its detail): more the
 * closer the camera — the plane type shrinks as the zoom grows, so the box's
 * room holds more of them. 0 outside near. */
export const nearLines = (z: number): number => (lodFor(z) === "near" ? Math.max(2, Math.min(8, Math.floor(z * 2))) : 0);

// --- The drawer -------------------------------------------------------------------

// --- The Intake lane on a narrow Sky (round 5) ---------------------------------

/** Below this Sky width (screen px) the Intake lane folds to its rail by
 * itself: at 820 px it filled the first screen and pushed every route off
 * it (round 4). */
export const LANE_FOLD_BELOW = 900;

/** Whether the Sky is narrow enough to fold the lane (0 = not measured yet:
 * never fold on a guess). */
export const skyIsNarrow = (w: number): boolean => w > 0 && w < LANE_FOLD_BELOW;

/** The person's own say about the lane: "folded" (they folded it — kept per
 * browser, `mf_sky_lane_collapsed`), "open" (they opened it while the Sky
 * was narrow — kept while the Sky is shown), or null (nothing said: it
 * follows the width). */
export type LaneHand = "folded" | "open" | null;

/** The lane is folded when the person folded it, or when the Sky is narrow
 * and they have not opened it by hand — so it never re-folds under them,
 * and it opens again when there is room unless they folded it. */
export function laneFolded(hand: LaneHand, narrow: boolean): boolean {
  return hand === "folded" || (narrow && hand !== "open");
}

/** The say a fold / open press leaves: a fold is kept; an open on a narrow
 * Sky is the person overriding the auto-fold; an open on a wide one leaves
 * the lane to follow the width again. */
export function laneHandAfter(fold: boolean, narrow: boolean): LaneHand {
  return fold ? "folded" : narrow ? "open" : null;
}

/** The drawer at the sky's right edge folds to its tab (the perch count on
 * it) until opened, then remembers (`mf_sky_drawer`: "1" open, "0" folded). */
export const SKY_DRAWER_KEY = "mf_sky_drawer";
export const skyDrawerOpen = (pref: string | null | undefined): boolean => pref === "1";

// --- The layout store (per device) ----------------------------------------------

/** One line's layout: where it sits on the plane, how big its boxes are drawn
 * (`boxW` × `boxH`, plane px of one stop box, set by the line's corner handle
 * or a ◧ preset; `size` names the preset — compact → normal → wide,
 * `cycleSize` — and alone, in an older layout, stands for its numbers),
 * whether its session
 * box is opened into the session's pane (and that pane's size), and whether
 * the owner put it there by hand (`pinned`: Tidy forgets it). The shape
 * SkyLine (components/flights/SkyLine.tsx) takes as its `layout`. */
export interface SkyLineLayout {
  x: number;
  y: number;
  size: "compact" | "normal" | "wide";
  open: boolean;
  paneW?: number;
  paneH?: number;
  pinned?: boolean;
  boxW?: number;
  /** A sky object's own frame, dragged by its corner (the intake lane; a
   * line's boxes use boxW/boxH instead). Screen-independent plane px. */
  w?: number;
  h?: number;
  boxH?: number;
}

/** What a flyway chip on the sky's shelf carries while dragged (its
 * `dataTransfer`, the flyway's id): dropped on a line, that flyway flies on
 * that line's session. */
export const FLYWAY_MIME = "application/x-mindflock-flyway";

/** What the toolbar's + New session carries while dragged onto the sky:
 * dropped on empty sky, the new-session block opens there. */
export const NEW_SESSION_MIME = "application/x-mindflock-new-session";

export type SkyLineSize = SkyLineLayout["size"];
export const SKY_SIZES: readonly SkyLineSize[] = ["compact", "normal", "wide"];
export const cycleSize = (s: SkyLineSize | undefined): SkyLineSize => SKY_SIZES[(SKY_SIZES.indexOf(s || "normal") + 1) % SKY_SIZES.length];

// --- Box sizes (the corner handle and the ◧ presets) -------------------------------

/** One stop box's size on a line, in plane px: the range the corner handle
 * keeps to. */
export const BOX_W_MIN = 140;
export const BOX_W_MAX = 420;
export const BOX_H_MIN = 60;
export const BOX_H_MAX = 220;

/** What each ◧ preset sets: the sky's roomy tier of the canvas's sizes. */
export const BOX_PRESETS: Readonly<Record<SkyLineSize, { w: number; h: number }>> = {
  compact: { w: 150, h: 64 },
  normal: { w: 236, h: 100 },
  wide: { w: 330, h: 120 },
};

const clampTo = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Math.round(v)));

/** A box size inside the range. */
export const clampBox = (w: number, h: number): { w: number; h: number } => ({
  w: clampTo(w, BOX_W_MIN, BOX_W_MAX),
  h: clampTo(h, BOX_H_MIN, BOX_H_MAX),
});

/** A line's box size: its own `boxW` × `boxH`, else its preset's numbers. */
export function lineBox(l: { size?: SkyLineSize; boxW?: number; boxH?: number } | undefined): { w: number; h: number } {
  const p = BOX_PRESETS[l?.size || "normal"] || BOX_PRESETS.normal;
  return clampBox(Number.isFinite(l?.boxW) ? l!.boxW! : p.w, Number.isFinite(l?.boxH) ? l!.boxH! : p.h);
}

/** The preset a box width is nearest to: the tier the canvas draws (what a box
 * shows — compact the title alone, wide the detail line), before the line
 * scales it to the width asked for. */
export function boxTier(w: number): SkyLineSize {
  const { compact, normal, wide } = BOX_PRESETS;
  return w < (compact.w + normal.w) / 2 ? "compact" : w < (normal.w + wide.w) / 2 ? "normal" : "wide";
}

/** How a line draws boxes `w` wide: the canvas's `size` tier, scaled
 * uniformly by `k` (w over that tier's width) — 1 at every preset. */
export function boxScale(w: number): { size: SkyLineSize; k: number } {
  const size = boxTier(w);
  return { size, k: w / BOX_PRESETS[size].w };
}

/** What a device remembers per line: only what differs from "auto-placed,
 * normal, closed" — so a line nobody touched has no entry. */
export type StoredLine = Partial<SkyLineLayout>;
export type SkyLayoutMap = Record<string, StoredLine>;

export const SKY_LAYOUT_KEY = "mf_sky_layout";
/** The positions-only record it replaced (`{title: {x, y}}`): read once, as
 * pinned lines, when there is no layout yet. */
export const SKY_POS_KEY = "mf_sky_pos";
/** The most lines remembered; the oldest drop off past it. */
const LAYOUT_CAP = 400;
/** An opened box's pane, unless the owner resized it. */
export const PANE_W = 720;
export const PANE_H = 420;

type Store = Pick<Storage, "getItem" | "setItem">;
const local = (): Store | null => {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
};

const parseObj = (raw: string | null | undefined): Record<string, unknown> | null => {
  if (!raw) return null;
  try {
    const doc: unknown = JSON.parse(raw);
    return doc && typeof doc === "object" && !Array.isArray(doc) ? (doc as Record<string, unknown>) : null;
  } catch {
    return null;
  }
};

/** `{ [session title]: { x, y } }` (the old `mf_sky_pos`), cleaned of
 * anything that isn't a pair of finite numbers. */
export function readSkyPos(raw: string | null | undefined): Record<string, Pos> {
  const out: Record<string, Pos> = {};
  for (const [k, v] of Object.entries(parseObj(raw) || {})) {
    const p = v as Partial<Pos> | null;
    if (k && p && typeof p === "object" && Number.isFinite(p.x) && Number.isFinite(p.y)) out[k] = { x: Math.round(p.x!), y: Math.round(p.y!) };
  }
  return out;
}

/** One stored line, cleaned: a position only as a finite pair, a size only
 * as one of the three, pane sizes only positive; null when nothing is left. */
function cleanLine(v: unknown): StoredLine | null {
  if (!v || typeof v !== "object") return null;
  const p = v as Record<string, unknown>;
  const out: StoredLine = {};
  if (Number.isFinite(p.x) && Number.isFinite(p.y)) {
    out.x = Math.round(p.x as number);
    out.y = Math.round(p.y as number);
    if (p.pinned === true) out.pinned = true;
  }
  if (SKY_SIZES.includes(p.size as SkyLineSize) && p.size !== "normal") out.size = p.size as SkyLineSize;
  if (p.open === true) out.open = true;
  for (const k of ["paneW", "paneH", "w", "h"] as const) if (Number.isFinite(p[k]) && (p[k] as number) > 0) out[k] = Math.round(p[k] as number);
  // The boxes' own size, clamped — both numbers or neither, and neither when
  // they are just the preset's.
  if (Number.isFinite(p.boxW) || Number.isFinite(p.boxH)) {
    const b = lineBox({ size: out.size, boxW: p.boxW as number | undefined, boxH: p.boxH as number | undefined });
    const preset = BOX_PRESETS[out.size || "normal"];
    if (b.w !== preset.w || b.h !== preset.h) {
      out.boxW = b.w;
      out.boxH = b.h;
    }
  }
  return Object.keys(out).length ? out : null;
}

export function readSkyLayout(raw: string | null | undefined): SkyLayoutMap {
  const out: SkyLayoutMap = {};
  for (const [k, v] of Object.entries(parseObj(raw) || {})) {
    const line = k ? cleanLine(v) : null;
    if (line) out[k] = line;
  }
  return out;
}

/** The device's layout — or, on the first visit after the upgrade, the old
 * positions as pinned lines (written straight back as the new record). */
export function loadSkyLayout(store: Store | null = local()): SkyLayoutMap {
  try {
    const raw = store?.getItem(SKY_LAYOUT_KEY);
    if (raw != null) return readSkyLayout(raw);
    const old = readSkyPos(store?.getItem(SKY_POS_KEY));
    const out: SkyLayoutMap = {};
    for (const [k, p] of Object.entries(old)) out[k] = { x: p.x, y: p.y, pinned: true };
    if (Object.keys(out).length) saveSkyLayout(out, store);
    return out;
  } catch {
    return {};
  }
}

/** Write the whole map (oldest entries past the cap dropped). Never throws: a
 * private window just doesn't remember. */
export function saveSkyLayout(all: Readonly<SkyLayoutMap>, store: Store | null = local()): SkyLayoutMap {
  const next: SkyLayoutMap = { ...all };
  const keys = Object.keys(next);
  for (const k of keys.slice(0, Math.max(0, keys.length - LAYOUT_CAP))) delete next[k];
  try {
    store?.setItem(SKY_LAYOUT_KEY, JSON.stringify(next));
  } catch {
    /* storage full or blocked: the layout lasts this visit */
  }
  return next;
}

/** A session was renamed (lib/renameSession): its line's layout — keyed by
 * the session's title — moves to the new title, where it was in the map. The
 * same map back (identity) when there is nothing under `from`, so it is
 * idempotent and a setState with it re-renders nothing. Pure; the caller
 * saves. */
export function renameSkyLine(all: Readonly<SkyLayoutMap>, from: string, to: string): SkyLayoutMap {
  if (!from || !to || from === to || !(from in all)) return all as SkyLayoutMap;
  const next: SkyLayoutMap = {};
  for (const [k, v] of Object.entries(all)) {
    if (k === to) continue;
    next[k === from ? to : k] = v;
  }
  return next;
}

/** Change one line (a drop pins it, the size control, the box opening, a new
 * session made where its card was); returns the new map, remembered. The
 * line moves to the end, so the cap drops the least recently touched. */
export function patchSkyLine(all: Readonly<SkyLayoutMap>, title: string, patch: Partial<SkyLineLayout>, store: Store | null = local()): SkyLayoutMap {
  const next: SkyLayoutMap = { ...all };
  const merged = cleanLine({ ...next[title], ...patch });
  delete next[title];
  if (merged) next[title] = merged;
  return saveSkyLayout(next, store);
}

/** Tidy: forget where lines were put by hand — every line, or just `title`
 * — so the auto-layout places them again. Sizes and open boxes stay. */
export function tidySkyLayout(all: Readonly<SkyLayoutMap>, title?: string, store: Store | null = local()): SkyLayoutMap {
  const next: SkyLayoutMap = {};
  for (const [k, v] of Object.entries(all)) {
    if (title !== undefined && k !== title) {
      next[k] = v;
      continue;
    }
    const { x: _x, y: _y, pinned: _p, ...rest } = v;
    if (Object.keys(rest).length) next[k] = rest;
  }
  return saveSkyLayout(next, store);
}

/** Tidy's other half: every open session window on the sky minimised back to
 * its box — every line's, or just `titles`'. The pane's size is kept, so the
 * window opens again as it was; the intake lane is a drawer, not a window,
 * and stays as it is. */
export function closeSkyWindows(all: Readonly<SkyLayoutMap>, titles?: readonly string[], store: Store | null = local()): SkyLayoutMap {
  const next: SkyLayoutMap = {};
  let changed = false;
  for (const [k, v] of Object.entries(all)) {
    if (!v.open || k === INTAKE_KEY || (titles && !titles.includes(k))) {
      next[k] = v;
      continue;
    }
    changed = true;
    const { open: _o, ...rest } = v;
    if (Object.keys(rest).length) next[k] = rest;
  }
  return changed ? saveSkyLayout(next, store) : (all as SkyLayoutMap);
}

/** The positions placeLines keeps: the pinned lines'. */
export function pinnedPositions(all: Readonly<SkyLayoutMap>): Record<string, Pos> {
  const out: Record<string, Pos> = {};
  for (const [k, v] of Object.entries(all)) if (v.pinned && Number.isFinite(v.x) && Number.isFinite(v.y)) out[k] = { x: v.x!, y: v.y! };
  return out;
}

/** A line's whole layout: what is stored, at the spot it was placed. */
export function lineLayout(stored: StoredLine | undefined, at: Pos): SkyLineLayout {
  return {
    x: at.x,
    y: at.y,
    size: stored?.size || "normal",
    open: !!stored?.open,
    paneW: stored?.paneW,
    paneH: stored?.paneH,
    pinned: !!stored?.pinned,
    boxW: stored?.boxW,
    boxH: stored?.boxH,
  };
}

/** The line's title bar (plane px): the part of a line its boxes' size leaves
 * alone. */
const LINE_BAR_H = 42;

/** The room a line needs before it has been measured: its drawn size (at the
 * normal boxes) scaled by its boxes' size — `boxW` / `boxH` when set, else the
 * old factors of its `size` — and an opened box's pane below it. */
export function estimateLine(base: { w: number; h: number }, stored: StoredLine | undefined): { w: number; h: number } {
  let w: number;
  let h: number;
  if (Number.isFinite(stored?.boxW) || Number.isFinite(stored?.boxH)) {
    const b = lineBox(stored);
    const n = BOX_PRESETS.normal;
    w = Math.round(base.w * (b.w / n.w));
    h = Math.round(Math.min(base.h, LINE_BAR_H) + Math.max(0, base.h - LINE_BAR_H) * (b.h / n.h));
  } else {
    const k = stored?.size === "compact" ? 0.75 : stored?.size === "wide" ? 1.4 : 1;
    w = Math.round(base.w * k);
    h = Math.round(base.h * (stored?.size === "compact" ? 0.85 : 1));
  }
  if (stored?.open) {
    w = Math.max(w, (stored.paneW || PANE_W) + 24);
    h += (stored.paneH || PANE_H) + 12;
  }
  return { w, h };
}

// --- Which sessions get a line ------------------------------------------------------

export type SkyMode = "all" | "mine" | "perched" | "one";

export const SKY_MODES: ReadonlyArray<{ id: SkyMode; label: string; title: string }> = [
  { id: "one", label: "This session", title: "The session you're on: its route, filling the Canvas" },
  { id: "all", label: "All", title: "Every session — a worker inside its lead's route" },
  { id: "mine", label: "Mine", title: "Your top-level sessions, their workers folded into their route" },
  { id: "perched", label: "Needs you", title: "Only the routes that need you" },
];

/** A route with no session (a stop placed on the Sky, a source's default
 * stops) just made, and the view hiding such routes (This session, Needs
 * you): what the Sky does so it never vanishes without a word (polish pass 5).
 * "shown" — All / Mine draw it; "switch" — This session with no session at
 * all has nothing else to show, so the view moves to All; "say" — a toast
 * names where it went, with a Show all button. */
export function groundedLanding(mode: SkyMode, noSessions: boolean): "shown" | "switch" | "say" {
  if (mode === "all" || mode === "mine") return "shown";
  return mode === "one" && noSessions ? "switch" : "say";
}

/** The plain line for This session / Needs you on a sky whose only routes
 * have no session yet: where they are, instead of "Nothing in the Sky yet". */
export const GROUNDED_HIDDEN_LINE = "Your routes with no session yet show under All.";

/** Drawn in the sky at all: not a hidden helper (a verify run), nor a quiet
 * session (an agent checking a to-do or a follow-up: lib/quietSession). */
export const inSky = (r: Pick<Instance, "hidden_by" | "quiet">) => !r.hidden_by && !r.quiet;

/** The line waits on you: its flight is perched on you or halted, or the
 * session itself needs you (a question, a failed hook). */
export function linePerched(r: Instance): boolean {
  const fl = r.flight as FlightRow | null | undefined;
  if (rowWaitsOnYou(fl) || fl?.state === "halted") return true;
  return deriveSessionState(r).state === "needs_you";
}

/** The sessions that get a line, newest first (the rows' own order is oldest
 * first). `focus` is This session's title; `query` filters by name or task.
 *
 * A worker whose parent is itself a line is not one: it is drawn inside its
 * parent's line, beside the others (a line always draws its family). A worker
 * whose parent is gone, hidden, filtered out, or itself folded into a line
 * (a worker's worker) keeps a line of its own, its parent's box above it. This
 * session shows its title's line alone, a worker's too. */
export function skyLineTitles(rows: readonly Instance[], mode: SkyMode, opts: { query?: string; focus?: string } = {}): string[] {
  const shown = rows.filter(inSky);
  if (mode === "one") return shown.some((r) => r.title === opts.focus) ? [opts.focus!] : [];
  let pick = mode === "perched" ? shown.filter(linePerched) : shown;
  const q = String(opts.query || "").trim().toLowerCase();
  if (q) pick = pick.filter((r) => r.title.toLowerCase().includes(q) || String(r.task_headline || r.task || "").toLowerCase().includes(q));
  const byTitle = new Map(pick.map((r) => [r.title, r]));
  const isLine = new Map<string, boolean>();
  const lineOf = (r: Instance, seen: Set<string>): boolean => {
    const known = isLine.get(r.title);
    if (known !== undefined) return known;
    const up = r.parent && r.parent !== r.title ? byTitle.get(r.parent) : undefined;
    // A cycle of parents (never meant to happen) draws them all.
    const out = !up || seen.has(up.title) || !lineOf(up, new Set(seen).add(r.title));
    isLine.set(r.title, out);
    return out;
  };
  return pick.filter((r) => lineOf(r, new Set())).map((r) => r.title).reverse();
}

/** What This session shows with NOTHING focused (round 21): shown, never
 * selected. The first session that needs you, in the bell's own order
 * (`needsYou`, lib/needsYou `needsYouTitles`: asking, waiting on you...),
 * then any other route waiting on you or halted (`linePerched`); else the
 * most recent WORKING session (the MRU's order, then the latest to start
 * working); else the MRU head; else the rail's #1 (`railOrder`, useUi);
 * else the newest row. Only rows the sky draws (`inSky`) count; "" for none. */
export function pickThisSession(
  rows: readonly Instance[],
  o: { needsYou?: readonly string[]; mru?: readonly string[]; railOrder?: readonly string[] } = {}
): string {
  const shown = rows.filter(inSky);
  if (!shown.length) return "";
  const has = new Set(shown.map((r) => r.title));
  const firstOf = (ts: readonly string[] | undefined) => (ts || []).find((t) => has.has(t)) || "";
  const needs = firstOf(o.needsYou) || shown.find(linePerched)?.title;
  if (needs) return needs;
  const mru = o.mru || [];
  const recency = (r: Instance) => {
    const at = mru.indexOf(r.title);
    return at < 0 ? mru.length : at;
  };
  const working = shown
    .filter((r) => deriveSessionState(r).state === "working")
    .sort((a, b) => recency(a) - recency(b) || (Number(b.activity_since) || 0) - (Number(a.activity_since) || 0));
  if (working.length) return working[0].title;
  return firstOf(mru) || firstOf(o.railOrder) || shown[shown.length - 1].title;
}

// --- Rows the sky draws ----------------------------------------------------------

/** The rows as the sky draws them: each row's own `flight` field, or — when
 * a row has none yet but `/api/flights` already holds a flight its line draws
 * (`isShown`: in the air, or built and ready) for that session — one read off
 * that flight, the newest. GET /api/instances serves the last tick's snapshot
 * (~4 s), so a chain just built on a session (its first stop from the + or
 * the shelf) is in the flights list before its row says so; without this its
 * tiles stayed missing until a later tick or a reload (round-consolidate
 * judge). Nothing to add: the same array back, so nothing redraws. */
export function withLiveFlights<R extends Pick<Instance, "title" | "flight">>(rows: R[], flights: readonly Flight[] | null | undefined, kinds?: readonly Pick<StepKindDef, "kind" | "actor">[]): R[] {
  if (!flights?.length) return rows;
  const newest = new Map<string, Flight>();
  for (const f of flights) {
    if (!f.session || f.free || !isShown(f)) continue;
    const had = newest.get(f.session);
    if (!had || (f.started || 0) > (had.started || 0)) newest.set(f.session, f);
  }
  if (!newest.size) return rows;
  let out: R[] | null = null;
  rows.forEach((r, i) => {
    const f = newest.get(r.title);
    if (!f || r.flight?.id) return;
    const step = f.steps[Math.min(f.cursor, f.steps.length - 1)];
    const row = {
      ...r.flight,
      id: f.id,
      plan_name: f.plan_name,
      cursor: f.cursor,
      total: f.steps.length,
      state: f.state,
      step: step
        ? {
            id: step.id,
            kind: step.kind,
            title: step.title,
            state: f.step_states?.[step.id]?.state || "pending",
            actor: kinds?.find((k) => k.kind === step.kind)?.actor || (step.kind === "you" ? "you" : "robot"),
          }
        : null,
    } as FlightRow;
    (out ??= rows.slice())[i] = { ...r, flight: row };
  });
  return out ?? rows;
}

/** The right-click "Add a stop…" box's size (Sky.css `.sky-quick-add`). */
export const QUICK_ADD_SIZE = { w: 280, h: 380 };

/** Where a pop-up opened at a pointer (`x`, `y` in the viewport's own px)
 * sits so it is wholly inside the room it has (`room` px wide and tall —
 * the viewport down to the shelf): beside the pointer when it fits, else
 * flipped left of / above it, else held against the edge. A click low on the
 * sky used to open a list that ran under the shelf. */
export function menuSpot(x: number, y: number, size: { w: number; h: number }, room: { w: number; h: number }, margin = 8): { x: number; y: number } {
  const fit = (at: number, len: number, max: number) => {
    if (at + len + margin <= max) return Math.max(margin, at);
    if (at - len >= margin) return at - len;
    return Math.max(margin, max - len - margin);
  };
  return { x: fit(x, size.w, room.w), y: fit(y, size.h, room.h) };
}
