/** Presence on a session (lib/presence.ts): the rail row's dots; the tile
 * head's Watching ▾ chip is grid/TileMenuExtras WatchingChip. The dots
 * render nothing while you are alone on the session. Styles: `.presence` in
 * sidebar/SidebarRow.css. */

import type { Instance } from "../../api/types";
import { presenceDots } from "../../lib/presence";

type PresenceInst = Pick<Instance, "title" | "viewers" | "driver" | "driver_name">;

/** Up to three initials dots — the driver's ringed — plus "+N". */
export function PresenceDots({ inst, me }: { inst: PresenceInst; me: string }) {
  const { dots, more } = presenceDots(inst, me);
  if (!dots.length) return null;
  const tip = dots.map((d) => d.tip).join("\n") + (more ? `\n+${more} more` : "");
  return (
    <span className="presence" title={tip} aria-label={tip.replace(/\n/g, "; ")}>
      {dots.map((d) => (
        <span
          key={d.person}
          className={"presence-dot" + (d.driving ? " driving" : "") + (d.typing ? " typing" : "")}
          title={d.tip}
        >
          {d.initials}
        </span>
      ))}
      {more > 0 && <span className="presence-more">+{more}</span>}
    </span>
  );
}
