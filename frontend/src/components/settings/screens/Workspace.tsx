/** Settings › Projects & git (SPEC §9.3), on ui/Card + ui/Row:
 *
 *   Folders   where every session's copy of the repo lives (the one answer
 *             to "where do my worktrees live?"), the ticket sessions' folder,
 *             how ticket sessions copy the repo (set in Incoming)
 *   Branches  default base · PR base · live branch, then each project's own
 *             (RepoBranches)
 *   Commits   your name and email for commits · retryable pre-commit hooks
 *
 * The Editor card is Ide.tsx, below this one in the section. The route rows
 * that lived here (default route for batches, Tell the agent when shipping
 * halts, PR review route) belong to Routes & checks (the registry's
 * `routes` section): they are defined here and drawn there (ROUTE_ROWS).
 *
 * The paths come from GET /api/settings/workspace-paths: absolute, for every
 * kind of session — the ones you start (always <config dir>/worktrees) and
 * ticket/PR sessions (the Workspace folder field) — and a typed folder is
 * checked as you type (missing → "will be created", unwritable → warned).
 *
 * PR review route (`flights.pr_review_plan`, 2026-11-11): which saved route
 * "Run PR review" runs on an open PR (lib/prReview.ts) — picked from the same
 * plans list the Canvas uses. Stored as the route's id; an older value saved
 * as a name still shows as that route. */

import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import { copyText } from "../../../lib/clipboard";
import { toast } from "../../../lib/toast";
import { useSettings } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { PathField } from "../../PathField";
import { RepoBranches } from "./RepoBranches";
import { openIntakeAt } from "./SetInIntake";
import { useFlightPlans } from "../../../state/queries";
import type { ReactNode } from "react";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Picker } from "../../ui/Picker";
import { Row } from "../../ui/Row";
import { SettingChoiceRow, SettingSwitchRow, SettingTextRow } from "../rows";

/** GET /api/settings/workspace-paths. */
export interface WorkspacePaths {
  sessions_dir: string;
  tickets_dir: string;
  tickets_default?: boolean;
  /** ok | create | not_dir | not_writable */
  tickets_state?: string;
  tickets_warning?: string;
  env_override?: string;
}

function pathsUrl(typed?: string): string {
  return "/api/settings/workspace-paths" + (typed === undefined ? "" : "?dir=" + encodeURIComponent(typed));
}

/** One absolute path, selectable as a whole, with a Copy button. */
function PathLine({ id, label, path, hint }: { id: string; label: string; path: string; hint: string }) {
  return (
    // The path goes under the label, not in the control column: an absolute
    // path is too long to share a line with the label.
    <Row
      id={id}
      className="ws-path-row"
      label={
        <>
          {label}
          <code className="ws-path ws-path-under">{path || "…"}</code>
        </>
      }
      help={hint}
    >
      <Button
        size="sm"
        variant="quiet"
        disabled={!path}
        onClick={() => void copyText(path).then((ok) => toast(ok ? "Path copied" : "Copy failed"))}
      >
        Copy
      </Button>
    </Row>
  );
}

/** "Where sessions keep their code": both locations, absolute, plus the folder
 * field for the second one, checked as you type. */
function WorktreeHome() {
  const s = useSettings();
  const stored = String(s.get("repository", "workspace_dir") ?? "");
  const [typed, setTyped] = useState(stored);
  const [paths, setPaths] = useState<WorkspacePaths | null>(null);
  useEffect(() => setTyped(stored), [stored]);

  // Re-resolve as the person types (debounced), so the absolute path and any
  // warning describe the folder in the box, before it is saved.
  useEffect(() => {
    let live = true;
    const t = setTimeout(
      () => {
        api<WorkspacePaths>(pathsUrl(typed === stored ? undefined : typed))
          .then((p) => live && setPaths(p))
          .catch(() => undefined);
      },
      typed === stored ? 0 : 300
    );
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [typed, stored]);

  const warn = paths?.tickets_warning || "";
  const bad = paths?.tickets_state === "not_dir" || paths?.tickets_state === "not_writable";
  return (
    <div className="ws-home" id="workspace-paths" data-tour="settings-worktrees">
      <Card title="Folders" sub="Where sessions keep their code">
        <PathLine
          id="workspace-sessions-dir"
          label="Sessions you start"
          path={paths?.sessions_dir || ""}
          hint="Each gets its own folder here, unless you pick “this folder directly”"
        />
        <PathLine
          id="workspace-tickets-dir"
          label="Ticket and PR sessions"
          path={paths?.tickets_dir || ""}
          hint={paths?.env_override ? "Set by " + paths.env_override + " on this computer" : "Change it with the folder below"}
        />
        <Row
          id="repository.workspace_dir"
          label="Folder for ticket and PR sessions"
          help={warn || "A full path like ~/mindflock/workspaces is clearest · Default: ./workspaces"}
        >
          <PathField
            data-group="repository"
            data-field="workspace_dir"
            id="workspace-dir-input"
            placeholder="./workspaces"
            value={typed}
            aria-invalid={bad ? true : undefined}
            aria-describedby="workspace-dir-check"
            pickerTitle="Pick the workspace folder"
            onChange={setTyped}
            onBlur={() => typed.trim() !== stored && s.saveField("repository", "workspace_dir", typed.trim())}
            // A pick never blurs the box (focus is in the picker), so it saves here.
            onPicked={(p) => p.trim() !== stored && s.saveField("repository", "workspace_dir", p.trim())}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            }}
          />
          {bad ? (
            <span id="workspace-dir-check" className="set-field-error" role="alert">
              {warn}
            </span>
          ) : (
            <span id="workspace-dir-check" hidden />
          )}
        </Row>
        <Row id="workspace-copy-mode" label="How ticket sessions copy the repo" help="Worktree or full clone, with the rest of ticket setup">
          <Button size="sm" variant="quiet" data-open-intake="autostart" onClick={() => openIntakeAt("autostart", "#ik-copy-mode")}>
            Set in Incoming ›
          </Button>
        </Row>
      </Card>
    </div>
  );
}

export function Workspace({ gotoScreen }: ScreenProps) {
  return (
    <>
      <div className="caps-gate" data-caps-gate="git">
        <p>
          Install <strong>Git</strong> to get access to these features — isolated worktree
          checkouts per session, base branches, diffs, commits and pull requests. Until then,
          sessions simply run in the folder you pick.
        </p>
        <p>
          Install it (e.g. <code>sudo apt install git</code> / <code>brew install git</code>),
          then reload this page.{" "}
          <button type="button" className="linklike" data-goto-screen="doctor" onClick={() => gotoScreen("doctor")}>
            Check in Doctor
          </button>
        </p>
      </div>
      <WorktreeHome />
      <Card title="Branches">
        <SettingTextRow
          id="repository.base_branch"
          group="repository"
          field="base_branch"
          placeholder="main"
          label="Default base branch"
          help="New session branches start here; blank uses the repo's default"
        />
        <SettingTextRow
          id="repository.pr_base_branch"
          group="repository"
          field="pr_base_branch"
          placeholder="the session's own base"
          label="Default PR base branch"
          help="Where Open PR points; blank is the branch the session started from"
        />
        <SettingTextRow
          id="workspace-live-branch"
          group="repository"
          field="live_branch"
          placeholder="main"
          label={
            <>
              Default live branch
              <InfoTip>
                The branch that means shipped. Verify asks you to check a change once it lands here. A repository can set
                its own in Incoming. Blank = the PR base branch, then the default base branch.
              </InfoTip>
            </>
          }
          help="The branch that means shipped to users"
        />
      </Card>
      <RepoBranches />
      <Card title="Commits">
        <SettingTextRow
          id="person.git_name"
          group="person"
          field="git_name"
          label="Your name for commits"
          help="The author on commits MindFlock makes; blank uses git's"
        />
        <SettingTextRow
          id="person.git_email"
          group="person"
          field="git_email"
          label="Your email for commits"
          help="The author email on commits MindFlock makes; blank uses git's"
        />
        <SettingTextRow
          id="workspace-retry-hooks"
          group="repository"
          field="precommit_retry_hooks"
          placeholder="e.g. black"
          label={
            <>
              Retryable pre-commit hooks
              <InfoTip>
                Comma-separated pre-commit hook IDs (not display names: Black format is the hook black). MindFlock
                retries the commit once, then re-runs it with SKIP=&lt;id&gt; and says which hook it skipped. Test and
                secret-scanning hooks are refused here.
              </InfoTip>
            </>
          }
          help="Hooks MindFlock may skip when they fail without changing files"
        />
      </Card>
    </>
  );
}

/** How far batches and ticket runs go by themselves (`repository.fasttrack_depth`):
 * drawn in Routes & checks. "" is Just the agent. */
export const FAST_TRACK_OPTIONS = [
  { value: "", label: "Just the agent" },
  { value: "commit", label: "Commit" },
  { value: "push", label: "Push" },
  { value: "pr", label: "Open a PR" },
  { value: "merge", label: "Merge when green" },
];

export function FastTrackRow() {
  return (
    <SettingChoiceRow
      id="workspace-goes-as-far"
      group="repository"
      field="fasttrack_depth"
      options={FAST_TRACK_OPTIONS}
      label={
        <>
          Default route for batches
          <InfoTip>
            New sessions start on Just the agent; batches and ticket runs start on this route. A batch is a list in the
            New dialog or Incoming's Start together. MindFlock waits for the agent to finish, then commits, pushes and
            carries on as far as this route goes. A ticket source keeps its own route, which never merges. Change one
            session any time in its Route tab.
          </InfoTip>
        </>
      }
      help="How far a batch or ticket run goes by itself"
    />
  );
}

/** The registry rows of Routes & checks that keep their own control here
 * (SectionRows `custom`). */
export const ROUTE_ROWS: Readonly<Record<string, () => ReactNode>> = {
  "repository.fasttrack_depth": () => <FastTrackRow />,
  "repository.fasttrack_failure_notes": () => <FailureNotesRow />,
  "flights.pr_review_plan": () => <PrReviewRoute />,
};

/** When fast-track stops on something the agent can fix (a pre-commit step or
 * the check failed, red CI, a conflicting PR), MindFlock types a short note
 * into that agent saying what failed (backend/web/core/autopilot_driver.py
 * `_autopilot_tell_agent`). Unset reads as on. */
export function FailureNotesRow() {
  return (
    <SettingSwitchRow
      id="workspace-failure-notes"
      group="repository"
      field="fasttrack_failure_notes"
      dflt={true}
      label={
        <>
          Tell the agent when shipping halts
          <InfoTip>
            When a pre-commit step or the verification check fails, CI goes red or the PR conflicts with its base,
            shipping halts and MindFlock leaves the agent a one-line note: what failed and to fix it — or, when it is
            a conflict with someone else's change, to stop and tell you. You still get the usual "shipping halted"
            notice.
          </InfoTip>
        </>
      }
      help="It gets a one-line note on what failed, and tries again"
    />
  );
}

/** Which saved route "Run PR review" runs (a session's ⋯ menu, Intake → GitHub
 * PRs). The plans are GET /api/flights/plans — the Sky's list. The setting
 * may hold a route's id or its name; it is shown as that route either way and
 * saved back as the id. A stored value no route matches any more stays
 * visible (and says so) rather than silently reading as None. */
export function PrReviewRoute() {
  const s = useSettings();
  const plans = useFlightPlans().data;
  const stored = String(s.get("flights", "pr_review_plan") ?? "");
  const match = (plans || []).find((p) => p.id === stored || p.name === stored);
  const value = match ? match.id : stored;
  const items = [{ id: "", label: "None" }, ...(plans || []).map((p) => ({ id: p.id, label: p.name || p.id }))];
  if (stored && !match && plans) items.push({ id: stored, label: stored + " (no longer saved)" });
  return (
    <Row
      id="workspace-pr-review-route"
      label="PR review route"
      help={plans === null ? "This server has no saved routes yet" : "The saved route Run PR review runs on an open PR"}
    >
      <span data-group="flights" data-field="pr_review_plan">
        <Picker
          value={value}
          items={items}
          disabled={plans === null}
          placeholder="None"
          onChange={(v) => void s.saveField("flights", "pr_review_plan", v)}
        />
      </span>
    </Row>
  );
}
