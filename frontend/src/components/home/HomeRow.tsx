/** Home's row: the first row of the session list, above every computer's
 * sessions, on every computer (Home is one, wherever it lives). Its line is
 * what needs you and what is working ("1 needs you · 5 working"); a press
 * opens Home's pane in the grid, or brings it forward.
 *
 * In the lazy chunk, drawn into the list by HomeRowSlot once the app is
 * idle; opening and the open/closed choice are in app.js (./homeOpen).
 * Draws nothing on a server without Home. */

import { useUi } from "../../state/store";
import { Icon } from "../../icons";
import { NEED_YOU_COUNT_CLASS } from "../../lib/stateWords";
import { homeRowLine, needsYou } from "./homeApi";
import { useAnsweredHere } from "./homeActs";
import { useHome } from "./useHome";
import { HOME_WINDOW, openHome, useHomeOver } from "./homeOpen";
import { HomeRowWait } from "./HomeRowSlot";
import "./home.css";

export function HomeRow() {
  // Live even while the pane is closed: the line is what needs you now.
  const { data, isPending } = useHome();
  const answered = useAnsweredHere();
  const tile = useUi((s) => s.specialOpen.includes("home") && s.view === "grid" && s.mru[0] === HOME_WINDOW);
  const onScreen = useHomeOver() || tile;
  if (!data) return isPending ? <HomeRowWait /> : null;
  // An answer given here takes its question off at once, as on the strip,
  // the rail and Needs you (the same answer log).
  const needs = data.entries.reduce((n, e) => n + (needsYou(e, answered) ? 1 : 0), 0);
  const line = homeRowLine(data.entries, answered) || (data.host.on ? "Say what you want done" : data.host.computer + " is off");
  return (
    <li className={"inst home-row" + (onScreen ? " active" : "")} data-title={HOME_WINDOW}>
      <div
        className="inst-row"
        role="button"
        tabIndex={0}
        onClick={openHome}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            openHome();
          }
        }}
        title="Home: one place to tell any of your agents anything"
      >
        <span className="home-row-icon" aria-hidden="true">
          <Icon name="flock" size={14} />
        </span>
        <span className="meta">
          <span className="title">Home</span>
          <span className="home-row-line">{line}</span>
        </span>
        {needs ? <span className={"home-row-count " + NEED_YOU_COUNT_CLASS}>{needs}</span> : null}
      </div>
    </li>
  );
}
