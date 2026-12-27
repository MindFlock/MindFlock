/** The empty rail's one quiet line (no sessions open). With nothing closed:
 * "No sessions yet — New (Alt+N) starts one." With something in Recently
 * closed it says so and offers the way back first, "1 closed: Reopen", so a
 * session closed by mistake is found without knowing the footer's icon
 * (first-time judge, finding 2). One closed session reopens at the click;
 * several open Recently closed to pick from. */

import { reopenFromList } from "../../lib/sessionActions";
import { useUi } from "../../state/store";
import { btnClass } from "../ui/Button";
import { closedRows } from "../omnibox/omniModel";
import { RAIL_EMPTY_TEXT, railEmptyClosedWords } from "./railPin";

export function RailEmpty({ closed }: { closed: unknown }) {
  const openDialogFor = useUi((s) => s.openDialogFor);
  const rows = closedRows(closed, []);
  if (!rows.length)
    return (
      <p className="rail-empty" id="rail-empty">
        {RAIL_EMPTY_TEXT}
      </p>
    );
  const w = railEmptyClosedWords(rows.length);
  const only = rows.length === 1 && rows[0].exists ? rows[0] : null;
  return (
    <p className="rail-empty" id="rail-empty">
      {w.lead}
      <button
        type="button"
        id="rail-empty-reopen"
        className={btnClass("secondary", "sm") + " rail-empty-reopen"}
        onClick={() => (only ? void reopenFromList({ id: only.id, title: only.title }) : openDialogFor("recent"))}
      >
        {only ? w.one : w.many}
      </button>
      <br />
      {w.tail}
    </p>
  );
}
