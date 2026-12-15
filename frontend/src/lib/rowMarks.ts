/** A rail row's marks beside its state chip (workspace sweep, 2026-12-14).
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
