/** Why a run that started by itself didn't succeed, whole: what happened,
 * the stop it failed at, when, what to do, and what Retry does
 * (lib/unattended failureFacts). The Decisions card's details and To-do's
 * detail pane draw it. */

import type { RunFailure } from "../../lib/unattended";
import { failureFacts } from "../../lib/unattended";
import "./FailureFacts.css";

export function FailureFacts({ failure, now }: { failure: RunFailure | null | undefined; now?: number }) {
  const facts = failureFacts(failure, now);
  if (!facts.length) return null;
  return (
    <dl className="mf-failure mf-tone-failed" data-code={failure?.code || undefined} aria-label="Why it didn't succeed">
      {facts.map((f) => (
        <div key={f.label} className="mf-failure-row">
          <dt>{f.label}</dt>
          <dd>{f.text}</dd>
        </div>
      ))}
    </dl>
  );
}
