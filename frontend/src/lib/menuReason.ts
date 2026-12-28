/** A dimmed row's reason sits in the same detail column, so a sentence
 * ("Not while it is on screen. Sleep is for a session you are not looking at")
 * would push the label out: its first clause, if that is short enough. */
const REASON_MAX = 32;
export function shortReason(why: string): string {
  const first = why.split(/[.;:—]\s/)[0].trim();
  if (!first) return "not now";
  if (first.length <= REASON_MAX) return first;
  const cut = first.slice(0, REASON_MAX);
  return cut.slice(0, cut.lastIndexOf(" ") > 0 ? cut.lastIndexOf(" ") : REASON_MAX) + "…";
}
