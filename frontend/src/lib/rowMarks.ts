/** A rail row's marks at the end of its sub-line (workspace sweep,
 * 2026-12-14; moved off the name's line 2026-12-15).
 *
 * A row used to draw every mark it had — a stuck job, checks, Verify, a red
 * zone, a long command, slowed, a peer, ports, its own window, a shared
 * branch, guests, who else is watching — side by side, and six of them cut
 * the name to "billing…" and wrapped onto a second line. Now the name keeps
 * its first NAME_FLOOR characters and the state chip its whole words; the
 * marks show, most urgent first (SidebarRow draws them in that order), as
 * long as they fit on the name's line, and the rest fold into a "+N" chip
 * whose menu says each in words — except one that says something went
 * wrong (failed checks, a failing Verify, a stuck job): that never folds.
 * (The brief asked for at most one mark. Simulated programmers preferred the
 * old pile 9–0 to that, and 8–0 to a red "+4" holding a failed check: "the
 * +4 hides what went wrong".)
 *
 * The marks used to sit on the name's line beside the state chip. With a
 * cut name, the chip in words and the ⋮ ✕ there, that line was nearly always
 * full, so the row wrapped them onto a line of their own that started at the
 * row's left edge, under the number and over the rail's guide line. Now
 * they follow the row's sub-line words ("→ PR · 32m :33241 +8"), at the
 * name's left edge, where there is nearly always room (`marksToFold`).
 *
 * Pure decisions here; SidebarRow measures and applies them. */

/** Characters of the name that stay readable while marks are present. */
export const NAME_FLOOR = 12;

/** The order a row's present marks fold in, as they stop fitting: the least
 * urgent first (the last drawn), and never one that says something went
 * wrong (`bad`) — that one stays in view, under the name if it must. Indices
 * are into `present`, in drawing order. */
export function foldOrder(bad: boolean[]): number[] {
  const out: number[] = [];
  for (let i = bad.length - 1; i >= 0; i--) if (!bad[i]) out.push(i);
  return out;
}

/** What a folded mark says in the "+N" menu: its own tooltip (every mark has
 * one that says what it is in words), else its accessible name, else its
 * text. First line only, without a trailing "— click …" hint. */
export function markWords(m: { title?: string | null; label?: string | null; text?: string | null }): string {
  const raw = (m.title || m.label || m.text || "").trim();
  const first = raw.split("\n")[0].trim();
  return first.replace(/\s+[—-]\s+click\b.*$/i, "").trim() || "Mark";
}

/** Whether a mark says something went wrong (its classes: failed checks
 * "s-interrupt", a failing Verify, a stuck job, a red zone). The "+N" takes
 * that colour when it holds one, so a folded failure still reads red: in a
 * first-click test, 3 of 20 went straight to a red "Checks ✗" and none to a
 * grey "+4". */
export function markIsBad(classes: string): boolean {
  return /(^|[\s-])(interrupt|fail|failed|failing|stuck|error|danger|bad)([\s-]|$)/.test(classes);
}

/** What the sub-line holds, measured in px: its room, its words' natural
 * width and the narrowest they may get (`wordsFloor`, an ellipsis after
 * that), the gap between items, the "+N" chip's width, and each mark's
 * width in drawing order with whether it says something went wrong. */
export interface SubLineFit {
  room: number;
  words: number;
  wordsFloor: number;
  gap: number;
  more: number;
  marks: ReadonlyArray<{ w: number; bad: boolean }>;
}

/** Which marks (indices, ascending) fold into the "+N" so the rest fit on
 * the sub-line after its words. The words keep their whole width while
 * folding marks makes room for them; only when even folding every mark that
 * may fold can't, they shrink to their floor (and fewer marks fold). If the
 * marks still can't follow the words, they wrap under them, at the same left
 * edge, and fold only against that line of their own. The least urgent
 * folds first and a bad mark never does (`foldOrder`). A lone mark is drawn
 * as itself, never as a "+1" that costs the same. */
export function marksToFold(f: SubLineFit): number[] {
  const n = f.marks.length;
  if (!n) return [];
  const order = foldOrder(f.marks.map((m) => m.bad));
  const width = (words: number, folded: Set<number>) => {
    let w = words;
    let items = words > 0 ? 1 : 0;
    f.marks.forEach((m, i) => {
      if (folded.has(i)) return;
      w += m.w;
      items++;
    });
    if (folded.size) {
      w += f.more;
      items++;
    }
    return w + Math.max(0, items - 1) * f.gap;
  };
  const fold = (words: number) => {
    const folded = new Set<number>();
    let k = 0;
    while (k < order.length && width(words, folded) > f.room + 0.5) folded.add(order[k++]);
    return { folded, fits: width(words, folded) <= f.room + 0.5 };
  };
  let r = fold(f.words);
  if (!r.fits && f.wordsFloor < f.words) r = fold(Math.max(0, f.wordsFloor));
  // Still no room after the words: the marks wrap under them, onto a line
  // of their own, and fold only against that.
  if (!r.fits && f.words > 0) r = fold(0);
  if (n === 1) return [];
  return [...r.folded].sort((a, b) => a - b);
}

/** A row with no sub-line words: its marks (`width`, all of them, none
 * folded) go on the name's line, before the state chip, when they fit in the
 * room the whole name leaves there (`free`), so a row with one port isn't a
 * line taller for it; else they take the sub-line, at the name's edge. */
export function marksInline(width: number, free: number, gap: number): boolean {
  return width > 0 && width + gap <= free + 0.5;
}

/** Whether the state chip (with its companions, `chips` widths) leads the
 * sub-line instead of sitting on the name's line: when the name's line
 * (`line` wide, the name's box starting `lead` in) can't hold the name at
 * its floor (`name`) and the chips beside it. The name never goes below its
 * floor and the ⋮ ✕ keep their room, so on a narrow rail the chip moves —
 * to the head of the line under the name, at the name's edge. */
export function chipsUnder(f: { line: number; lead: number; name: number; gap: number; chips: ReadonlyArray<number> }): boolean {
  if (!f.chips.length) return false;
  const chips = f.chips.reduce((a, w) => a + w, 0) + f.gap * f.chips.length;
  return f.lead + f.name + chips > f.line + 0.5;
}

/** The width the ⋮ ✕ take at the right end of the name's line (two 24 px
 * targets, a 4 px gap, 4 px to the row's edge: SidebarRow.css
 * --row-act-w). */
export const ROW_ACTIONS_W = 56;

/** A rail is narrow when keeping the ⋮ ✕ room on the name's line would push
 * a row's state chip under its name (`drops`: each row's chipsUnder with
 * that room kept). Decided for the whole rail, so every row's chip stays in
 * one column. */
export function railNarrow(drops: Iterable<boolean>): boolean {
  for (const d of drops) if (d) return true;
  return false;
}

/** Where a row's ⋮ ✕ go. "reserve": their room on the name's line is kept
 * always, drawn or not, so nothing moves when they appear — on a wide rail,
 * and on the selected row, which shows them all the time. "over": on a
 * narrow rail a row that is not selected keeps no room, and on hover (or
 * keyboard focus) they are drawn over the right end of its name's line, on
 * a backing, without moving anything (Mindflock's call, 2026-12-15: kept
 * room made most rows three lines at the default 260 px). */
export function actionsMode(narrow: boolean, selected: boolean): "reserve" | "over" {
  return narrow && !selected ? "over" : "reserve";
}
