/** Settings › Health › Tools on this computer (SPEC §9.3; the screen key
 * stays "doctor"): the same checks as the setup checklist's step ①, on one
 * card. Its first row says whether everything MindFlock needs is here, with
 * Re-check; the checks that need you (missing, or worth a look) follow as
 * their own rows, each with its fix, Copy, a sign-in button or the git
 * name/email form; every other check is in the card's More options fold, so
 * each one is still a click away. "Install everything missing" is on Health's
 * summary line, above this card (Connections.tsx HealthSummary). */

import { useState } from "react";
import type { DoctorCheckItem } from "../../../api/types";
import { reprobeDoctor, useDoctor } from "../../../state/queries";
import { CheckRow } from "../../setup/DoctorList";
import { checkLabel, isRequiredCheck } from "../../setup/setupModel";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import type { ScreenProps } from "../SettingsDialog";
import "./connections.css";

/** A check that needs you: a missing tool, or one worth a look. */
export function needsLook(c: DoctorCheckItem): boolean {
  return c.status === "fail" || c.status === "warn";
}

/** The summary row's help: "All 9 found", "2 of 9 missing: tmux, uv". */
export function toolsLine(checks: readonly DoctorCheckItem[]): string {
  const required = checks.filter(isRequiredCheck);
  const missing = required.filter((c) => c.status === "fail");
  if (missing.length) return `${missing.length} of ${required.length} missing: ${missing.map(checkLabel).join(", ")}`;
  const look = checks.filter((c) => c.status === "warn").length;
  return `All ${required.length} found` + (look ? ` · ${look} to look at` : "");
}

/** Rows the card shows before its fold: the summary and five problems. */
export const PROBLEM_ROWS = 5;

export function Doctor(_: ScreenProps) {
  const { data: doctor, error } = useDoctor();
  const [checking, setChecking] = useState(false);
  const [failed, setFailed] = useState(false);
  const recheck = () => {
    setChecking(true);
    reprobeDoctor()
      .then(
        () => setFailed(false),
        () => setFailed(true)
      )
      .finally(() => setChecking(false));
  };
  const checks = doctor?.checks || [];
  const problems = checks.filter(needsLook);
  const shown = problems.slice(0, PROBLEM_ROWS);
  const rest = [...problems.slice(PROBLEM_ROWS), ...checks.filter((c) => !needsLook(c))];
  const onFixed = () => void reprobeDoctor().catch(() => undefined);
  const help = !doctor
    ? error
      ? "Couldn't run the checks. Try again."
      : "Checking what's installed…"
    : !checks.length
      ? "No checks to show yet. Try again."
      : failed
        ? "Couldn't re-check. This is the last result."
        : toolsLine(checks);
  return (
    <Card
      id="settings-doctor"
      className="health-tools"
      title="Tools on this computer"
      more={
        rest.length
          ? {
              count: rest.length,
              summary: problems.length > PROBLEM_ROWS ? "More to look at, and every other check" : "Every other check, all fine",
              children: (
                <>
                  <ul className="doctor-list health-checks">
                    {rest.map((c, i) => (
                      <CheckRow key={c.id || i} c={c} onSignedIn={onFixed} />
                    ))}
                  </ul>
                  <p className="set-hint health-probes">
                    Probes git, tmux (or herdr, when sessions run in it), your agent CLI, uv, tailscale, and the peer sandbox and cloudflared when peer
                    links use them — plus gh, which is optional (pushing uses plain git over your own remote).
                  </p>
                </>
              ),
            }
          : undefined
      }
    >
      <Row id="settings-doctor-summary" label="Tools MindFlock needs" help={help}>
        <Button size="sm" id="settings-doctor-recheck" disabled={checking} onClick={recheck}>
          {checking ? "Checking…" : "Re-check"}
        </Button>
      </Row>
      {shown.length ? (
        <ul className="doctor-list health-checks health-problems">
          {shown.map((c, i) => (
            <CheckRow key={c.id || i} c={c} onSignedIn={onFixed} />
          ))}
        </ul>
      ) : null}
    </Card>
  );
}
