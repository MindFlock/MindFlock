/** Settings → General → "Search past sessions": the switch for the session
 * search index (backend/web/core/session_search.py), stored as
 * `general.session_search` in settings.json — per device, never synced. It
 * goes through PUT /api/session-search/settings, not a plain settings save,
 * so turning it on starts indexing at once and turning it off deletes the
 * index file there and then. The palette's "Search past sessions for …" row
 * turns on the same switch. */

import { useCallback, useEffect, useState } from "react";
import { toast } from "../../lib/toast";
import { searchStatus, searchStatusText, setSearchEnabled, type SearchStatus } from "../../lib/sessionSearch";
import { InfoTip } from "../InfoTip";

/** The switch's words (exported for tests). */
export const SEARCH_SETTING_LABEL = "Search past sessions";
export const SEARCH_SETTING_NOTE =
  "Find old conversations from the command palette (Ctrl+P). Keeps a copy of your sessions' conversation text on this computer; turning it off deletes the copy.";

/** How often the status line refreshes while the switch is on. */
const POLL_MS = 10_000;

export function SessionSearchSetting() {
  const [st, setSt] = useState<SearchStatus | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    searchStatus()
      .then(setSt)
      .catch(() => {});
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!st?.enabled) return;
    const t = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(t);
  }, [st?.enabled, load]);

  const flip = (on: boolean) => {
    setBusy(true);
    setSearchEnabled(on)
      .then((next) => {
        setSt(next);
        toast(on ? "Session search is on. The first index takes a few minutes." : "Session search is off. Its copy was deleted.");
      })
      .catch((err: Error) => toast("Couldn't change session search: " + err.message))
      .finally(() => setBusy(false));
  };

  const unavailable = st !== null && !st.available;
  return (
    <div className="set-row set-switch-row" id="general-session-search">
      <span className="notif-rule-text">
        <span className="set-label">{SEARCH_SETTING_LABEL}</span>
        <span className="set-hint notif-rule-desc">
          {SEARCH_SETTING_NOTE}
          <InfoTip>
            Indexes what you typed and what the agent replied in Claude Code and Codex sessions on this
            computer, open or closed. Tool output and the agent&apos;s thinking are left out. The copy is a
            local file{st?.path ? " (" + st.path + ")" : ""}, read only by MindFlock; other devices keep their
            own switch.
          </InfoTip>
        </span>
        {st && <span className="set-hint muted session-search-status">{searchStatusText(st)}</span>}
      </span>
      {/* label wraps only the switch, so clicking the row text doesn't flip it */}
      <label className="ca-switch">
        <input
          type="checkbox"
          aria-label={SEARCH_SETTING_LABEL}
          checked={!!st?.enabled}
          disabled={busy || st === null || unavailable}
          onChange={(e) => flip(e.target.checked)}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}
