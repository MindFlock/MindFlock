/** The empty Grid, once setup is done (SPEC §3.1 "Empty states"): the
 * resting flock, "No sessions yet", the loop in one line, the loop as three
 * cards (Comes in › Flies a route › Stops at Needs you, each with its
 * button; T-053), and New session —
 * ui/Empty, the one empty-state look. TerminalGrid mounts it inside its
 * clickable `#empty` (the whole area still opens New session); the button's
 * tooltip names the keys that work here (a browser tab keeps Ctrl+N for a new
 * window). */

import type { MouseEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import { closedRows } from "../omnibox/omniModel";
import { Icon, type IconName } from "../../icons";
import { openWaiting } from "../../lib/todoHub";
import { newSession, openRoutesView } from "../../lib/viewMode";
import { useUi } from "../../state/store";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { Empty } from "../ui/Empty";
import { shownKey } from "../../lib/platform";
import { Button } from "../ui/Button";
import { openHome } from "../home/homeOpen";
import "./gridEmpty.css";

/** The empty main window's one line (SPEC §3.1). */
export const GRID_EMPTY_LINE = "Work comes in, flies a route, and stops at Needs you when it needs you.";

/** The loop as three cards (SPEC §3.1 "The empty main window"): what each
 * step is, and the one button that goes there. */
export const LOOP_CARDS: ReadonlyArray<{ id: string; icon: IconName; title: string; line: string; button: string; go: () => void }> = [
  {
    id: "comes-in",
    icon: "incoming",
    title: "Comes in",
    line: "A task you type, or tickets, issues and PRs from where you already track work",
    button: "Connect a source",
    go: () => useUi.getState().openDialogFor("intake"),
  },
  {
    id: "flies",
    icon: "route",
    title: "Flies a route",
    line: "The agent works, the tests run, a second opinion, a PR. You pick the stops",
    button: "See the routes",
    go: () => openRoutesView(),
  },
  {
    id: "needs-you",
    icon: "st-asks",
    title: "Stops at Needs you",
    line: "Each stop that needs you asks once, with two buttons that say what happens",
    button: "Open Needs you",
    go: () => openWaiting(),
  },
];

/** A new install's empty Grid (Home closed before anything started): one
 * line and the way back to Home's box, never the loop's three cards. */
export const GRID_FIRST_LINE = "Say what you want done in Home, and an agent starts on it.";

/** The empty Grid's heading: "No sessions yet" only while nothing was
 * ever closed here. With a session in Recently closed there were sessions,
 * and "yet" read as if the one just closed was gone (whole-day walk); the
 * rail beside it offers it back ("1 closed: Reopen", sidebar/RailEmpty). */
export function gridEmptyTitle(closedCount: number): string {
  return closedCount > 0 ? "No open sessions" : "No sessions yet";
}

export function GridEmpty({ firstDay = false }: { firstDay?: boolean }) {
  // The rail's query (sidebar/Sidebar): the same key, one fetch; the app's
  // own client, so the empty Grid needs no provider of its own.
  const { data: closed } = useQuery(
    {
      queryKey: ["recently-closed"],
      queryFn: () => api<unknown[]>("/api/recently-closed"),
      staleTime: 30_000,
      retry: false,
    },
    queryClient
  );
  const title = gridEmptyTitle(closedRows(closed, []).length);
  if (firstDay)
    return (
      <Empty
        flock
        className="grid-empty"
        title={title}
        line={GRID_FIRST_LINE}
        action={
          <Button
            variant="primary"
            className="grid-empty-home"
            onClick={(e) => {
              e.stopPropagation();
              openHome();
            }}
          >
            Open Home
          </Button>
        }
      />
    );
  return (
    <Empty
      flock
      className="grid-empty"
      title={title}
      line={GRID_EMPTY_LINE}
      action={
        <>
        <div className="loop-cards" role="list" aria-label="How work moves">
          {LOOP_CARDS.map((c, i) => (
            <div key={c.id} className="loop-card-wrap" role="listitem">
              {i > 0 ? (
                <span className="loop-arrow" aria-hidden="true">
                  <Icon name="chev-r" size={14} />
                </span>
              ) : null}
              <div className="loop-card" data-loop={c.id}>
                <b className="loop-card-title">
                  <Icon name={c.icon} size={14} /> {c.title}
                </b>
                <span className="loop-card-line">{c.line}</span>
                <Button
                  size="sm"
                  className="loop-card-btn"
                  onClick={(e: MouseEvent) => {
                    // The empty area under the cards opens New session.
                    e.stopPropagation();
                    c.go();
                  }}
                >
                  {c.button}
                </Button>
              </div>
            </div>
          ))}
        </div>
        <Button
          variant="primary"
          icon="plus"
          className="grid-empty-new"
          title={"New session · " + usableShortcuts("new").map((k) => shownKey(k)).join(" / ")}
          onClick={(e) => {
            e.stopPropagation();
            newSession();
          }}
        >
          New session
        </Button>
        </>
      }
    />
  );
}
