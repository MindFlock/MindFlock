/** The top bar's "⧉ n" — what is in windows of its own (lib/popout): every
 * popped-out session and view, each with Show (its window to the front) and
 * Back (it closes; the session returns to the grid, the view to this
 * window), and "Bring all back". Nothing at all while nothing is out — the
 * rule every count on the bar keeps.
 *
 * The rail marks a popped-out session's row (⧉) too; this list is the one
 * place that names them all, views included, whichever screen they are on. */

import { useEffect, useRef, useState } from "react";
import { POP_VIEWS, VIEW_LABEL, focusPopout, focusViewPopout, usePopouts, type PopView } from "../lib/popout";
import { dockSession, dockView } from "../lib/sessionActions";
import { useUi } from "../state/store";
import "./PoppedOutMenu.css";
import { Icon } from "../icons";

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

export function PoppedOutMenu() {
  const titles = usePopouts((s) => s.titles);
  const views = usePopouts((s) => s.views);
  const aliases = useUi((s) => s.aliases);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const entries = poppedOutEntries(titles, views, (t) => aliases[t] || t);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey, true);
    };
  }, [open]);

  // Nothing out (or the last one came back while the list was open).
  useEffect(() => {
    if (!entries.length && open) setOpen(false);
  }, [entries.length, open]);

  if (!entries.length) return null;
  const n = entries.length;
  const words = n === 1 ? "1 window of its own" : n + " windows of their own";
  return (
    <div className="tb-popped" ref={ref}>
      <button
        type="button"
        id="popped-btn"
        className={"tb-item" + (open ? " active" : "")}
        aria-haspopup="true"
        aria-expanded={open}
        title={"In " + words + " — show one, or bring it back"}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="tb-popped-glyph" aria-hidden="true">
          <Icon name="popout" size={14} />
        </span>
        <span className="tb-count is-quiet">{n}</span>
      </button>
      {open && (
        <div className="tb-popped-menu" role="menu" aria-label="Windows of their own">
          <div className="tb-popped-head">In windows of their own</div>
          {entries.map((e) => (
            <div className="tb-popped-row" key={e.key} role="none">
              <button
                type="button"
                role="menuitem"
                className="tb-popped-name"
                title={"Bring " + e.name + "’s window to the front"}
                onClick={() => {
                  setOpen(false);
                  e.show();
                }}
              >
                <span className={"tb-popped-kind kind-" + e.kind} aria-hidden="true">
                  <Icon name={e.kind === "view" ? "v-terminals" : "popout"} size={14} />
                </span>
                {e.name}
              </button>
              <button
                type="button"
                role="menuitem"
                className="tb-popped-back"
                title={e.kind === "view" ? "Close its window and show it here" : "Close its window; back in Terminals"}
                onClick={() => e.back()}
              >
                Back
              </button>
            </div>
          ))}
          {n > 1 && (
            <button
              type="button"
              role="menuitem"
              className="tb-popped-all"
              onClick={() => {
                setOpen(false);
                for (const e of entries) e.back();
              }}
            >
              Bring all back
            </button>
          )}
        </div>
      )}
    </div>
  );
}
