/** Home open large, over the grid (the lazy chunk's; HomeOver is its slot in
 * app.js): opening it never shrinks a terminal someone is typing in. "Dock
 * as a tile" gives it a place in the grid instead, from then on (homeOpen
 * keeps the choice). */

import { useEffect, useRef } from "react";
import { Icon } from "../../icons";
import { trapTab } from "../ui/Dialog";
import { focusBackTarget, openerBehind } from "../ui/focusBack";
import { closeHomeOver, dockHome, homeLeftAway } from "./homeOpen";
import { HomePane } from "./HomePane";

export function HomeOverView() {
  const box = useRef<HTMLElement | null>(null);
  // What had focus when Home opened (+ New, a key, a row's menu), read at
  // the first render, before the field takes it: closing gives it back, as
  // a dialog does. Not a modal: the sidebar stays in reach by the mouse.
  const opener = useRef<HTMLElement | null | undefined>(undefined);
  const behind = useRef<HTMLElement | null>(null);
  if (opener.current === undefined) {
    opener.current = typeof document === "undefined" ? null : (document.activeElement as HTMLElement | null);
    behind.current = openerBehind(opener.current);
  }
  useEffect(() => {
    const el = box.current;
    // The keyboard goes to Home's field, so typing starts at once.
    el?.querySelector<HTMLTextAreaElement>(".home-input")?.focus();
    return () => {
      // Closed with the focus in it (Escape, its ✕): back to the opener.
      // Closed by a click elsewhere: the focus stays where it went.
      const now = document.activeElement;
      if (now && now !== document.body && !(el && el.contains(now))) return;
      // Left by going elsewhere from inside it (a key typed in its field, its
      // Open): the place gone to takes the keyboard (a session's terminal),
      // never the opener left behind (lib/wentElsewhere).
      if (homeLeftAway()) {
        if (now instanceof HTMLElement && el && el.contains(now)) now.blur();
        return;
      }
      focusBackTarget(opener.current, behind.current)?.focus({ preventScroll: true });
    };
  }, []);
  return (
    <section
      ref={box}
      className="pane home-pane home-over"
      // A region, not a dialog: a dialog on screen holds back every
      // shortcut, the corner card and "What moved" (lib/keymap overlayOpen).
      role="region"
      aria-label="Home"
      onKeyDown={(e) => {
        if (e.key === "Escape" && !e.defaultPrevented) closeHomeOver();
        // Tab wraps inside it: the grid under it is covered, and a focus
        // that went there would be on nothing the person can see.
        // A menu drawn in a portal (its keys bubble here through React)
        // handles its own Tab.
        else if (e.key === "Tab" && box.current && box.current.contains(e.target as Node)) trapTab(e, box.current);
      }}
    >
      <div className="pane-head">
        <span className="title">Home</span>
        <div className="head-tail">
          <button type="button" className="act home-place" title="Give Home a place in the grid from now on" onClick={dockHome}>
            Dock as a tile
          </button>
          <button className="act pane-close" type="button" aria-label="Close Home" title="Close Home" onClick={closeHomeOver}>
            <Icon name="x" size={14} />
          </button>
        </div>
      </div>
      <div className="pane-body">
        <HomePane large />
      </div>
    </section>
  );
}
