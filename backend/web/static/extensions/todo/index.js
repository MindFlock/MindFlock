/** todo — the To-do extension's entry module (Addon API v3).
 *
 * The host imports this lazily and calls activate(api) once. The manifest
 * (backend/web/addons/todo) declares the bar, the commands and the surfaces;
 * this module registers their renderers and the code-backed commands:
 *
 *   todo.open              → the To-do window (surface "list", a pane;
 *                            declarative). It holds the follow-ups too.
 *   todo.add               → the quick-add dialog (surface "add"; declarative)
 *   todo.history           → the To-do window on its History tab (the
 *                            To-do dialog's embedded list, when that is on
 *                            screen — no pane then)
 *   todo.followup-add      → the Add-a-follow-up dialog (surface
 *                            "followup-add"; declarative)
 *   todo.followups         → the To-do window, scrolled to its follow-ups
 *   todo.followup-session  → Add a follow-up, prefilled from the focused
 *                            session
 *
 * The follow-ups' code lives in ../followup/ (their own pure model and
 * views); the follow-up addon serves only the API, so there is one window
 * and one sidebar bar for both.
 *
 * The manifest stays at api_version 1: the host level-2 members
 * (api.ui.focusSession / focusedSession) are feature-detected.
 *
 * House idiom: default-export AND register on window.mindflockExtensions so
 * either loading path finds activate(). */

import { followupApi, renderList, requestTab } from "./view.js";
import { renderAdd } from "./add.js";
import { renderAdd as renderFollowupAdd } from "../followup/add.js";
import { focusedSession } from "../followup/ui.js";

const extension = {
  activate(api) {
    const fuApi = followupApi(api);
    api.ui.registerSurface("list", (host) => renderList(api, host));
    api.ui.registerSurface("add", (host) => renderAdd(api, host));
    api.ui.registerSurface("followup-add", (host) => {
      // The dialog's styles are scoped under .mfx-followup (its own root).
      host.el.classList.add("mfx-followup");
      const d = renderFollowupAdd(fuApi, host);
      return {
        dispose() {
          host.el.classList.remove("mfx-followup");
          if (d && typeof d.dispose === "function") d.dispose();
        },
      };
    });
    api.commands.register("todo.history", () => {
      // An open window only gets revealed (no re-render): tell it directly;
      // a new one reads the request (and the ctx) when it mounts. The To-do
      // dialog's own list (embedded) on screen takes it: no pane over it.
      if (requestTab("history")) return;
      api.ui.openPane("list", { ctx: { tab: "history" } });
    });
    api.commands.register("todo.followups", () => {
      if (requestTab("followups")) return;
      api.ui.openPane("list", { ctx: { tab: "followups" } });
    });
    api.commands.register("todo.followup-session", () => {
      // Read now: once the dialog opens it has the focus, not the session.
      const session = focusedSession(api);
      api.ui.openDialog("followup-add", undefined, session ? { session, fromSession: true } : {});
    });
  },
};

window.mindflockExtensions = window.mindflockExtensions || {};
window.mindflockExtensions.todo = extension;
export default extension;
