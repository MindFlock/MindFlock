/** One CLI account's surroundings, under its card in Settings → Accounts:
 * what it shares with the person's real CLI home, the copied-login warning,
 * and the history-sharing option. Small and calm: one line, one checkbox. */

import type { AccountHome as AccountHomeData } from "../../api/types";
import { copiedLoginWarning, homeSummary, shortHome } from "./accountHomeText";

export function AccountHome({
  id,
  home,
  onShareHistory,
}: {
  id: string;
  home: AccountHomeData | undefined;
  onShareHistory: (on: boolean, from: Element) => void;
}) {
  if (!home) return null;
  const warn = copiedLoginWarning(home);
  const where = shortHome(home);
  if (!home.supported) {
    return (
      <>
        {warn && <p className="error acct-copied-login">{warn}</p>}
        {home.reason && <p className="set-hint acct-home">Not linked to {where}: {home.reason}.</p>}
      </>
    );
  }
  const s = homeSummary(home);
  return (
    <>
      {warn && (
        <p className="error acct-copied-login" data-account-warning={id}>
          {warn}
        </p>
      )}
      <p className="set-hint acct-home" data-account-home={id}>
        {s.shared.length > 0 && (
          <>
            Shares with <code>{where}</code>: {s.shared.join(", ")}.{" "}
          </>
        )}
        {s.pending.length > 0 && <>Set up at its next start: {s.pending.join(", ")}. </>}
        {s.own.length > 0 && <>Keeps its own: {s.own.join(", ")}. </>}
        Its login stays its own.
        {home.relogin_staged && " Signing in again keeps the old login until the new one works."}
      </p>
      <div className="set-row set-switch-row" data-account-history={id}>
        <span className="notif-rule-text">
          <span className="set-label">Share conversation history with {where}</span>
          <span className="set-hint notif-rule-desc">
            Off: each account keeps its own conversations. On: both use one
            history, so resuming under this account also lists {where}'s
            conversations, and a resumed conversation continues on this
            account's plan.
          </span>
        </span>
        <label className="ca-switch">
          <input
            type="checkbox"
            checked={!!home.share_history}
            onChange={(e) => onShareHistory(e.target.checked, e.target)}
          />
          <span className="ca-slider" />
        </label>
      </div>
    </>
  );
}
