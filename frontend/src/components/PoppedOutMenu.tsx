/** The top bar's "⧉ n" — what is in windows of its own (lib/popout): every
 * popped-out session and view, each with Show (its window to the front) and
 * Back (it closes; the session returns to the grid, the view to this
 * window), and "Bring all back". Nothing at all while nothing is out — the
 * rule every count on the bar keeps.
 *
 * The rail marks a popped-out session's row too; this list is the one place
 * that names them all, views included, whichever screen they are on. Drawn
 * by ui/Menu (SPEC §4.7). */

import { useEffect } from "react";
import { POP_VIEWS, VIEW_LABEL, focusPopout, focusViewPopout, usePopouts, type PopView } from "../lib/popout";
import { dockSession, dockView } from "../lib/sessionActions";
import { useUi } from "../state/store";
import "./PoppedOutMenu.css";
import { Icon } from "../icons";
import { Menu, useMenuTrigger, type MenuEntry } from "./ui/Menu";

export interface PoppedOutEntry {
  /** "s:<title>" or "v:<view>": React's key. */
  key: string;
  name: string;
  kind: "session" | "view";
  show(): void;
  back(): void;
}

/** The list, views first (there are at most two, and they are the big
 * ones), then sessions by name. Pure but for the actions. */
export function poppedOutEntries(
  titles: ReadonlySet<string>,
  views: ReadonlySet<PopView>,
  nameOf: (title: string) => string
): PoppedOutEntry[] {
  const out: PoppedOutEntry[] = [];
  for (const v of POP_VIEWS) {
    if (!views.has(v)) continue;
    out.push({ key: "v:" + v, name: VIEW_LABEL[v], kind: "view", show: () => void focusViewPopout(v), back: () => dockView(v) });
  }
  const sessions = [...titles].map((t) => ({ t, name: nameOf(t) })).sort((a, b) => a.name.localeCompare(b.name));
  for (const { t, name } of sessions)
    out.push({ key: "s:" + t, name, kind: "session", show: () => void focusPopout(t), back: () => dockSession(t) });
  return out;
}

/** The list as ui/Menu entries: each window a row whose submenu shows it or
 * brings it back; "Bring all back" last when there is more than one. */
export function poppedOutMenuEntries(entries: PoppedOutEntry[]): MenuEntry[] {
  const out: MenuEntry[] = [{ kind: "group", label: "In windows of their own" }];
  for (const e of entries)
    out.push({
      id: e.key,
      label: e.name,
      icon: e.kind === "view" ? "v-terminals" : "popout",
      submenu: [
        { id: "show", label: "Show its window", onSelect: e.show },
        { id: "back", label: e.kind === "view" ? "Show it here" : "Back to Terminals", onSelect: e.back },
      ],
    });
  if (entries.length > 1) {
    out.push({ kind: "group" });
    out.push({ id: "all", label: "Bring all back", icon: "undo", onSelect: () => entries.forEach((e) => e.back()) });
  }
  return out;
}

export function PoppedOutMenu() {
  const titles = usePopouts((s) => s.titles);
  const views = usePopouts((s) => s.views);
  const aliases = useUi((s) => s.aliases);
  const m = useMenuTrigger();
  const entries = poppedOutEntries(titles, views, (t) => aliases[t] || t);
  const { open, close } = m;

  // Nothing out (or the last one came back while the list was open).
  useEffect(() => {
    if (!entries.length && open) close();
  }, [entries.length, open, close]);

  if (!entries.length) return null;
  const n = entries.length;
  const words = n === 1 ? "1 window of its own" : n + " windows of their own";
  return (
    <div className="tb-popped">
      <button
        {...m.triggerProps}
        type="button"
        id="popped-btn"
        className={"tb-item" + (open ? " active" : "")}
        title={"In " + words + " — show one, or bring it back"}
      >
        <span className="tb-popped-glyph" aria-hidden="true">
          <Icon name="popout" size={14} />
        </span>
        <span className="tb-count is-quiet">{n}</span>
      </button>
      {open && <Menu {...m.menuProps} label="Windows of their own" align="end" entries={poppedOutMenuEntries(entries)} />}
    </div>
  );
}
