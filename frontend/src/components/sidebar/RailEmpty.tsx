/** The empty rail's one quiet line (no sessions open). With nothing closed:
 * "No sessions yet — New (Alt+N) starts one." With something in Recently
 * closed it says so and offers the way back first, "1 closed: Recently
 * closed", so a session closed by mistake is found without knowing the
 * footer's icon (first-time judge, finding 2). The button always OPENS
 * Recently closed: a session reopens only from its row there (or Cmd+Z),
 * never at this click (newcomer walk, N2: a click here reopened one). */

import { useUi } from "../../state/store";
import { btnClass } from "../ui/Button";
import { closedRows } from "../omnibox/omniModel";
import { RAIL_EMPTY_TEXT, railEmptyClosedWords } from "./railPin";
import { withoutKeys } from "../../lib/touch";

export function RailEmpty({ closed }: { closed: unknown }) {
  const openDialogFor = useUi((s) => s.openDialogFor);
  const rows = closedRows(closed, []);
  if (!rows.length)
    return (
      <p className="rail-empty" id="rail-empty">
        {withoutKeys(RAIL_EMPTY_TEXT)}
      </p>
    );
  const w = railEmptyClosedWords(rows.length);
  return (
    <p className="rail-empty" id="rail-empty">
      {w.lead}
      <button
        type="button"
        id="rail-empty-reopen"
        className={btnClass("secondary", "sm") + " rail-empty-reopen"}
        onClick={() => openDialogFor("recent")}
      >
        {w.open}
      </button>
      <br />
      {withoutKeys(w.tail)}
    </p>
  );
}
