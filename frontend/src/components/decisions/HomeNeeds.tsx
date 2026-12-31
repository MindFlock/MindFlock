/** What needs you, on Home's first screen (judge fault 1; the owner's pick:
 * "Home + what needs me").
 *
 * The server's one list (lib/oneList, `GET /api/decisions`): its count is
 * the number the lower bar's tab, the sidebar, the corner card and the
 * phone say, and its rows are the same cards Needs you lists — Home's own
 * questions ("Not sure where this goes", an interview waiting) among them,
 * as cards like any other (backend core.decisions_home). Nothing here
 * counts for itself.
 *
 *   Needs you 10 · 5 waiting · 2 stopped · 2 to check    Go through them
 *   ◔ Wants to run a command: uv add redis        billing-export   2m
 *   ◔ Look over the new guide                     docs-refresh     1m
 *   …                                             and 6 more
 *
 * A row opens its card in Needs you; "Go through them" opens Needs you at
 * the first. Folded (New session chosen) only the head line shows. Nothing
 * at all while nothing waits: Home is then its thread and its field. */

import { useEffect, useState } from "react";
import { useLiveCards, useOneCount, type ServerCard } from "../../lib/oneList";
import { windowName } from "../../lib/windowName";
import { useUi } from "../../state/store";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { rowGlyph, rowHead, rowSub, rowTone } from "./GroupedList";
import { queueAge } from "./Queue";
import "./HomeNeeds.css";

/** Rows shown before "and N more". */
export const HOME_NEEDS_ROWS = 5;

/** Where a row opens Needs you: its session's card, else the served card
 * itself (lib/waiting `startIndex` matches either). Pure. */
export function needsTarget(card: Pick<ServerCard, "id" | "session">): string {
  return card.session?.title || "card:" + card.id;
}

/** "and 3 more" under the rows, "" when every card is shown. Pure. */
export function moreWords(count: number, shown: number): string {
  const more = count - shown;
  return more > 0 ? "and " + more + " more" : "";
}

export function HomeNeeds({ compact = false }: { compact?: boolean }) {
  const count = useOneCount();
  const cards = useLiveCards();
  const openDecisions = useUi((s) => s.openDecisions);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(t);
  }, []);
  if (!count || !cards || count.count <= 0) return null;
  const rows = compact ? [] : cards.slice(0, HOME_NEEDS_ROWS);
  const more = compact ? "" : moreWords(count.count, rows.length);
  return (
    <section className="home-need" aria-label="Needs you" data-count={count.count}>
      <div className="home-need-head">
        <span className="home-need-dot" aria-hidden="true" />
        <b className="home-need-word">Needs you</b>
        <span className="home-need-n">{count.count}</span>
        {count.parts ? <span className="home-need-parts">{count.parts}</span> : null}
        <button type="button" className={btnClass("quiet", "sm") + " home-need-go"} onClick={() => openDecisions({})}>
          Go through them
        </button>
      </div>
      {rows.length ? (
        <ol className="home-need-list">
          {rows.map((c) => (
            <li key={c.id} className="home-need-row" data-tone={rowTone(c.band)} data-ref={c.ref}>
              <button type="button" className="home-need-btn" title={rowHead(c) + " \u2014 " + rowSub(c, windowName)} onClick={() => openDecisions({ target: needsTarget(c) })}>
                <span className="home-need-mark" aria-hidden="true">
                  <Icon name={rowGlyph(c.glyph)} size={14} />
                </span>
                <span className="home-need-what">{rowHead(c)}</span>
                <span className="home-need-who">{rowSub(c, windowName)}</span>
                <span className="home-need-age">{queueAge(c.since, now)}</span>
              </button>
            </li>
          ))}
        </ol>
      ) : null}
      {more ? (
        <button type="button" className="home-need-more" onClick={() => openDecisions({})}>
          {more}
        </button>
      ) : null}
    </section>
  );
}
