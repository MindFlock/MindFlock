/** The top bar's sidebar button, per view (SPEC §5 "One content column":
 * one 264 px side column per view). On Needs you that column is its list of
 * what waits on you, in the sidebar's place (App's body.needs-you-rail), and
 * the button hides and shows it there. Pure. */

/** The sidebar button's words: on Needs you its side column is the list of
 * what waits on you, in the sidebar's place. Pure. */
export function sideColumnWords(needsYou: boolean): { tip: string; show: string; hide: string } {
  return needsYou
    ? { tip: "The list of what waits on you", show: "Show the list of what waits on you", hide: "Hide the list of what waits on you" }
    : { tip: "Sidebar", show: "Show the sidebar", hide: "Hide the sidebar" };
}
