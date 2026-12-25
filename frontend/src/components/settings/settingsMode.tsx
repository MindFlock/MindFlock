/** No basic or advanced mode (SPEC §9.1, T-061).
 *
 * Settings used to hide eleven screens until the person flipped "Show all
 * settings" at the foot of the nav, and every screen's power rows sat in an
 * "Advanced" fold that opened or stayed shut by that choice. Both are gone:
 * every section is always in the nav, and a card shows at most 6 rows with
 * the rest in its **More options** fold (ui/Card's `more`), closed until
 * asked for. Search, Changed from default and deep links open a fold by
 * themselves (ui/Card revealRow, palette/settingsSearch revealInSettings).
 *
 * The old synced pref (`prefs.settings_advanced`) is no longer read; the
 * server still accepts it so an older browser's write is not refused.
 *
 * `AdvancedFold` stays for the screens other tickets own that still fold rows
 * outside a ui/Card (Notifications, Connections, Voice, Agents): it is the
 * same More options fold, a native <details> so revealInSettings can open it,
 * closed unless `defaultOpen`, and it reads no mode. */

import { useEffect, useState, type ReactNode } from "react";
import { Icon } from "../../icons";
import { moreLabel, REVEAL_EVENT } from "../ui/Card";
import "./settingsMode.css";

/** The fold's head: "More options · <what is inside>". */
export function foldSummary(summary?: string): string {
  const s = String(summary || "").trim();
  if (!s || s === "Advanced") return moreLabel();
  return moreLabel() + " · " + s;
}

/** A More options fold for rows that do not sit in a ui/Card. */
export function AdvancedFold({
  id,
  summary,
  defaultOpen = false,
  children,
}: {
  id: string;
  /** One line on what is inside ("Phone alerts (ntfy)"). */
  summary?: string;
  /** Kept for callers; changes nothing (there is no basic mode). */
  basic?: boolean;
  /** Whether it starts open (default: closed). */
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  useEffect(() => setOpen(defaultOpen), [defaultOpen]);
  // revealRow(id) of a row inside opens it, as a ui/Card fold does.
  useEffect(() => {
    if (typeof document === "undefined") return;
    const onReveal = (e: Event) => {
      const rid = (e as CustomEvent<{ id: string }>).detail?.id;
      const el = rid ? document.getElementById(rid) : null;
      const me = document.getElementById(id);
      if (el && me && me.contains(el)) setOpen(true);
    };
    document.addEventListener(REVEAL_EVENT, onReveal);
    return () => document.removeEventListener(REVEAL_EVENT, onReveal);
  }, [id]);
  return (
    <details className="set-more-fold" id={id} data-more-fold="" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="set-more-fold-head">
        <Icon name="chev-r" size={12} />
        <span>{foldSummary(summary)}</span>
      </summary>
      <div className="set-more-fold-body">{children}</div>
    </details>
  );
}
