/** Home open large, over the grid (the lazy chunk's; HomeOver is its slot in
 * app.js): opening it never shrinks a terminal someone is typing in. "Dock
 * as a tile" gives it a place in the grid instead, from then on (homeOpen
 * keeps the choice). */

import { useEffect, useRef } from "react";
import { Icon } from "../../icons";
import { closeHomeOver, dockHome } from "./homeOpen";
import { HomePane } from "./HomePane";

export function HomeOverView() {
  const box = useRef<HTMLElement | null>(null);
  useEffect(() => {
    // The keyboard goes to Home's field, so typing starts at once.
    box.current?.querySelector<HTMLTextAreaElement>(".home-input")?.focus();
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
        <HomePane />
      </div>
    </section>
  );
}
