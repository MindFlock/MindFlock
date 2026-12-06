/** followup — the Follow-ups extension's entry module (Addon API v3).
 *
 * The host imports this lazily and calls activate(api) once. The manifest
 * (backend/web/addons/followup) declares the bar, the badge, the commands
 * and the two surfaces; this module registers their renderers and the one
 * code-backed command:
 *
 *   followup.open          → the Follow-ups pane (surface "list"; declarative)
 *   followup.add           → the Add dialog (surface "add"; declarative)
 *   followup.for-session   → the Add dialog prefilled from the focused session
 *
 * The host level-2 members (api.ui.focusSession / focusedSession) are
 * feature-detected, as the To-do extension does.
 *
 * House idiom: default-export AND register on window.mindflockExtensions so
 * either loading path finds activate(). */

import { renderList } from "./view.js";
import { renderAdd } from "./add.js";
import { focusedSession } from "./ui.js";

const extension = {
  activate(api) {
    api.ui.registerSurface("list", (host) => renderList(api, host));
    api.ui.registerSurface("add", (host) => renderAdd(api, host));
    api.commands.register("followup.for-session", () => {
      // Read now: once the dialog opens it has the focus, not the session.
      const session = focusedSession(api);
      api.ui.openDialog("add", undefined, session ? { session, fromSession: true } : {});
    });
  },
};

window.mindflockExtensions = window.mindflockExtensions || {};
window.mindflockExtensions.followup = extension;
export default extension;
