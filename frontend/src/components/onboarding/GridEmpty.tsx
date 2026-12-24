/** The empty Grid, once setup is done (SPEC §3.1 "Empty states"): the
 * resting flock, "No sessions yet", the loop in one line, and New session —
 * ui/Empty, the one empty-state look. TerminalGrid mounts it inside its
 * clickable `#empty` (the whole area still opens New session); the button's
 * tooltip names the keys that work here (a browser tab keeps Ctrl+N for a new
 * window). */

import { useUi } from "../../state/store";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { Empty } from "../ui/Empty";
import { Button } from "../ui/Button";

/** The empty main window's one line (SPEC §3.1). */
export const GRID_EMPTY_LINE = "Work comes in, flies a route, and stops at Needs you when it needs you.";

export function GridEmpty() {
  return (
    <Empty
      flock
      className="grid-empty"
      title="No sessions yet"
      line={GRID_EMPTY_LINE}
      action={
        <Button
          variant="primary"
          icon="plus"
          className="grid-empty-new"
          title={"New session · " + usableShortcuts("new").join(" / ")}
          onClick={(e) => {
            e.stopPropagation();
            useUi.getState().openDialogFor("new-session");
          }}
        >
          New session
        </Button>
      }
    />
  );
}
