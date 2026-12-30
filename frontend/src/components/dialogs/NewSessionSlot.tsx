/** New's full form's slot (app.js): the form is the lazy chunk's. It opens
 * from + New's Options, from a failed start, and from the doors that hand
 * it a task (Couldn't do's Try again); + New itself is Home's field. Kept
 * mounted once in, as before, so its draft and its reopen survive a close. */

import { useUi } from "../../state/store";
import { usePagesChunk } from "../../lib/pagesChunk";

export function NewSessionSlot() {
  const open = useUi((s) => s.openDialog === "new-session");
  const pages = usePagesChunk(open);
  return pages ? <pages.NewSessionDialog /> : null;
}
