/** Long-command card — shown while a command an agent started has run past
 * the threshold (general.long_command_minutes, default 5) and still uses CPU
 * or disk (GET /api/system/memory's `long_commands`; backend
 * core/long_commands.py). Incident 2026-12-14: a `grep -r` over the whole
 * home folder and a `find /` held the load at 34 on 8 cores for 20 minutes,
 * their shells long gone, and nothing on screen named them.
 *
 * One line per command — its session (a click shows it), the command, how
 * long and how hard — with **Stop it** (SIGTERM to it and its children,
 * SIGKILL after 5 s; the agent is told why) and **Leave it** (it is not
 * mentioned again). Sits above the memory notice in the bottom-right stack.
 *
 * When the fair-share scheduler (backend core/fair_share.py) has slowed the
 * command's session to make room, the row says so (the reason in its
 * tooltip) and offers **Full speed**. */

import { useState } from "react";
import { useInstances, useMemory } from "../state/queries";
import { displayName } from "../state/store";
import { selectSession } from "../lib/sessionActions";
import { leaveLongCommand, stopLongCommand } from "../lib/longCommands";
import { longSpan, longUse } from "../lib/longCommandWords";
import { fairShareOf, giveFullSpeed } from "../lib/fairShare";
import type { LongCommand } from "../api/types";

/** The card's heading. Exported for tests. */
export function longHead(n: number): string {
  return n === 1 ? "A command has run long" : n + " commands have run long";
}

function Row({ c }: { c: LongCommand }) {
  const [busy, setBusy] = useState(false);
  const { data: rows } = useInstances();
  const fair = fairShareOf((rows || []).find((i) => i.title === c.title));
  const slowed = fair?.slowed ? fair : null;
  const cmd = (c.command || "").replace(/\s+/g, " ").trim();
  return (
    <li className="lc-row">
      <div className="lc-top">
        <button type="button" className="linklike lc-session" title="Show this session" onClick={() => selectSession(c.title)}>
          {displayName(c.title)}
        </button>
        <span className="lc-numbers">
          {longSpan(c.elapsed_s)} · {longUse(c)}
          {slowed && (
            <span className="lc-slowed" title={slowed.why}>
              {" "}
              · slowed to make room
            </span>
          )}
        </span>
      </div>
      <code className="lc-cmd" title={cmd}>
        {cmd}
      </code>
      <div className="lc-actions">
        <button
          type="button"
          className="lc-btn lc-stop"
          disabled={busy}
          title="Stop it and what it started (SIGTERM, then SIGKILL after 5 s). The agent is told why."
          onClick={async () => {
            setBusy(true);
            await stopLongCommand(c.title, c.pid);
            setBusy(false);
          }}
        >
          Stop it
        </button>
        <button
          type="button"
          className="lc-btn"
          disabled={busy}
          title="Let it run and stop mentioning it"
          onClick={async () => {
            setBusy(true);
            await leaveLongCommand(c.title, c.pid);
            setBusy(false);
          }}
        >
          Leave it
        </button>
        {slowed && (
          <button
            type="button"
            className="lc-btn"
            disabled={busy}
            title="Stop slowing this session to make room for other work, for this run of its agent"
            onClick={async () => {
              setBusy(true);
              await giveFullSpeed(c.title);
              setBusy(false);
            }}
          >
            Full speed
          </button>
        )}
      </div>
    </li>
  );
}

/** Whether the bottom-right card shows for this CPU level. */
export function cardShows(level: string | undefined): boolean {
  return level === "busy" || level === "overloaded";
}

/** The commands the card names: the ones heavy enough that stopping them
 * would help, and not already slowed by fair share (the server's `card`; an
 * older server sends none, so every one counts). A `find` at 12% of a core
 * that fair share has already slowed is not worth a card: its row's ⏱ chip
 * still says it (owner, 2026-12-15: "these appear too much"). */
export function cardCommands(list: LongCommand[] | null | undefined): LongCommand[] {
  return (list || []).filter((c) => c.card !== false);
}

export function LongCommandNotice() {
  const { data, isError } = useMemory();
  const list = cardCommands(!isError && Array.isArray(data?.long_commands) ? data!.long_commands! : []);
  // The card speaks only while the machine struggles: on a calm one a long
  // command is just work, and its row's ⏱ chip (Stop it / Leave it) says so
  // quietly (owner, 2026-12-14: "popping up too much").
  if (!list.length || !cardShows(data?.cpu?.level)) return null;
  const hot = data?.cpu?.level === "overloaded";
  return (
    <div id="long-command-notice" role="status" className={hot ? "critical" : ""}>
      <div className="lc-head">⏱ {longHead(list.length)}</div>
      <div className="lc-what">
        {hot ? "The CPU is overloaded. " : ""}Started by an agent, running for minutes and still busy:
      </div>
      <ul className="lc-list">
        {list.slice(0, 4).map((c) => (
          <Row key={c.key} c={c} />
        ))}
      </ul>
      {list.length > 4 && <div className="lc-what">and {list.length - 4} more (see their sessions' rows)</div>}
    </div>
  );
}
