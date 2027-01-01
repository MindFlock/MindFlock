/** Settings › MindFlock › Experimental (SPEC §9.7, OD-79; T-162): the last
 * section, always in the nav. What an expert needs and a new person should
 * not meet, each off until turned on, unless this computer already used it
 * before 1.0 (backend/web/core/experimental.py seeds that once; those rows
 * say "On: you used it before").
 *
 *   Extending MindFlock  Your own extensions · Shell hooks folder · Site
 *                        traffic (dev builds). Guard hooks are edited in
 *                        Agent teams only: a row here would only point there.
 *   Sessions and routes  Placement details · Picked routes wait for Run
 *                        (SPEC: "Wait for Run after picking a route") ·
 *                        Queue loops · Code tree · Engine tuning
 *   Windows and panes    Views in their own window · Logs as a pane · The
 *                        phone's classic layout (switched on the phone)
 *   Working with people  Tasks shared with a linked person · Session chat for
 *                        guests · People blocks on the Canvas · Other ways
 *                        to trust a computer
 *   Engine tuning        (while it is on) heavy commands at once, memory for
 *                        a starting agent, agent and helper memory allowances
 *   Cleanup              Automatic tidy (``cleanup.mode = auto``), not yet
 *                        proven: the one setting under which MindFlock
 *                        removes anything by itself ("List, one click")
 *
 * The switches are `ui.experimental` (lib/experiments.ts), per computer; the
 * Code tree keeps its own per-browser switch (experimental/CodeTree.tsx).
 * Each switch is read where its feature lives:
 *   own-ext        backend/web/addons discover_extensions (after a restart)
 *   shell-hooks    backend/web/core/events run_shell_hooks
 *   placement      the New dialog's fit scores, Your computers' device reports
 *   wait-run       backend flights.picked_start_on: a route picked on the
 *                  Canvas, in a tile's switch popover or in the selection bar
 *                  (`start_on: "picked"`) waits ready for Run instead of
 *                  starting at once; New's own route always starts at once
 *   loops          a session's Queue tab: Loop and "every N min"
 *   engine         the Engine tuning card below
 *   own-window     lib/popout viewPopoutSupported: the Canvas and Needs you
 *                  in a window of their own, dragged out or from a menu
 *   logs-pane      Health › System logs' "Open as pane"
 *   joint          People › a link's joint task and Mirror
 *   guest-chat     backend/web/routes/chat: a guest's message
 *   people-canvas  lib/skyObjects: a block per linked person on the Canvas
 *   start-branch   New › More options: the branch menu (WorkspaceFold)
 *   trust          Your computers' "Other ways to trust a computer"
 *
 * Never here (SPEC §9.7): Database, the Usage Optimizer, Reports, Sent back,
 * Couldn't do. */

import { useEffect, useState } from "react";
import { isDevShell } from "../../../lib/shell";
import { useExperiments, type ExperimentId } from "../../../lib/experiments";
import { setExperiment } from "../../../lib/experimentsSync";
import { showSettingsPlace } from "../../../lib/openSettings";
import type { ScreenProps } from "../SettingsDialog";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { CodeTreeRow } from "../experimental/CodeTree";
import { savedAt, SettingNumberRow } from "../rows";
import { AUTO_TIDY_CHIP, AUTO_TIDY_HELP, AUTO_TIDY_LABEL } from "../../../lib/cleanup";
import { useSettings } from "../useSettings";

/** The chip on a row the 1.0 update kept on. */
export const KEPT_CHIP = "On: you used it before";

/** One experiment: its label (≤ 6 words) and help (≤ 80 characters, says
 * what it is), SPEC §9.1. */
export type Experiment = { label: string; help: string };

export const EXPERIMENTS: Record<ExperimentId, Experiment> = {
  "own-ext": { label: "Your own extensions", help: "Loads code from ~/.mindflock/extensions after a restart. No sandbox" },
  "shell-hooks": { label: "Shell hooks folder", help: "Runs your scripts in ~/.mindflock/hooks when a session event happens" },
  placement: { label: "Placement details", help: "Each computer's fit score in New, and its report in Your computers" },
  "wait-run": { label: "Picked routes wait for Run", help: "A route picked for a session waits for you to press Run before it starts" },
  loops: { label: "Queue loops", help: "Keep re-running a queued prompt, or every N min. Can use a whole window" },
  engine: { label: "Engine tuning", help: "Heavy commands at once, and memory allowances for agents and helpers" },
  "own-window": { label: "Views in their own window", help: "The Canvas or Needs you in a window of its own, dragged out or from a menu" },
  "logs-pane": { label: "Logs as a pane", help: "System logs beside your sessions, from Health › System logs" },
  joint: { label: "Tasks shared with a linked person", help: "Split a task, agree what each side delivers, and copy their work into your repo" },
  "guest-chat": { label: "Session chat for guests", help: "A guest can send you messages in the session their link opens" },
  "people-canvas": { label: "People blocks on the Canvas", help: "A block per linked person on Routes › Canvas, to hand them a session" },
  "start-branch": { label: "Pick the starting branch", help: "New › More options lists your branches; off, work starts from main" },
  trust: { label: "Other ways to trust a computer", help: "Trusted Tailscale accounts, remote control, or a pasted token" },
};

/** One experiment's row: its switch, and "On: you used it before" while the
 * update's choice stands. `id` is the row's deep-link id, written out where
 * each row is placed (search and help land on it). */
function ExperimentRow({ id: rowId, x }: { id: string; x: ExperimentId }) {
  const flags = useExperiments();
  const on = flags.items[x] === true;
  const kept = on && flags.kept.includes(x);
  const { label, help } = EXPERIMENTS[x];
  return (
    <Row id={rowId} label={label} help={help} chips={kept ? [KEPT_CHIP] : undefined}>
      <Switch
        checked={on}
        onChange={(v) => {
          void setExperiment(x, v).then((ok) => ok && savedAt(rowId));
        }}
      />
    </Row>
  );
}

/** Site traffic (dev builds only): MindFlock's own reach. */
function TrafficRow() {
  return (
    <Row id="experimental-traffic" label="Site traffic" help="Stars, downloads and link clicks for MindFlock itself" chips={["Dev builds"]}>
      <Button size="sm" variant="quiet" onClick={() => showSettingsPlace("extensions/traffic")}>
        Open
      </Button>
    </Row>
  );
}

/** The phone's classic layout is the phone's own choice: it is switched on
 * the phone (mobile page ⋯ › Classic layout, or `?layout=classic`). */
function ClassicPhoneRow() {
  return (
    <Row
      id="experimental-classic-phone"
      label="The phone's classic layout"
      help="The phone page as it was before 1.0. Switch it in the phone's menu"
      chips={["On the phone"]}
    />
  );
}

/** A JSON object kept at `general.<field>` (the allowances have many keys;
 * settings.json's own form is the honest editor). Blank is the defaults. */
function JsonObjectRow({ field, label, help, placeholder }: { field: string; label: string; help: string; placeholder: string }) {
  const s = useSettings();
  const stored = s.get("general", field);
  const shown = stored && typeof stored === "object" && Object.keys(stored as object).length ? JSON.stringify(stored) : "";
  const [v, setV] = useState(shown);
  const [err, setErr] = useState("");
  useEffect(() => setV(shown), [shown]);
  const id = "general." + field;
  const commit = () => {
    const t = v.trim();
    if (t === shown) return;
    let val: unknown = {};
    if (t) {
      try {
        val = JSON.parse(t);
      } catch {
        val = null;
      }
      if (!val || typeof val !== "object" || Array.isArray(val)) {
        setErr("Write it as in settings.json, between { }");
        return;
      }
    }
    setErr("");
    void s.saveField("general", field, val);
  };
  return (
    <Row id={id} label={label} help={err || help}>
      <Field
        className="set-json"
        value={v}
        placeholder={placeholder}
        invalid={!!err}
        spellCheck={false}
        onChange={(x) => {
          setV(x);
          if (err) setErr("");
        }}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
    </Row>
  );
}

/** Automatic tidy: ``cleanup.mode`` auto ⇄ off. Off is the default; the
 * Left over list is the product, one press per folder. */
function AutoTidyRow() {
  const s = useSettings();
  const on = s.get("cleanup", "mode") === "auto";
  const id = "experimental-auto-tidy";
  return (
    <Row id={id} label={AUTO_TIDY_LABEL} help={AUTO_TIDY_HELP} chips={[AUTO_TIDY_CHIP]} setting="cleanup.mode">
      <Switch
        checked={on}
        onChange={(v) => void s.saveField("cleanup", "mode", v ? "auto" : "off").then((ok) => ok && savedAt(id))}
      />
    </Row>
  );
}

/** Engine tuning, shown while its switch is on: what had no UI in 0.x. How
 * many agents at once is in Health › This computer. */
function EngineCard() {
  return (
    <Card title="Engine tuning" sub="How many agents at once is in Health › This computer.">
      <SettingNumberRow
        id="general.heavy_slots"
        group="general"
        field="heavy_slots"
        label="Heavy commands at once"
        help="Builds and test runs allowed together; blank sizes it to this computer"
        min={1}
        placeholder="Auto"
      />
      <SettingNumberRow
        id="general.agent_warmup_mb"
        group="general"
        field="agent_warmup_mb"
        label="Memory for a starting agent"
        help="Memory counted for an agent that just started"
        unit="MB"
        default={700}
      />
      <JsonObjectRow
        field="agent_memory"
        label="Agent memory allowances"
        help="Memory limits for the agents MindFlock starts. Blank: the defaults"
        placeholder='{"fleet_high": "65%"}'
      />
      <JsonObjectRow
        field="self_watch_budgets_mb"
        label="Helper memory allowances"
        help="MB each kind of helper may use before it is restarted"
        placeholder='{"shared": 2048}'
      />
    </Card>
  );
}

export function Experimental(_: ScreenProps) {
  const flags = useExperiments();
  const dev = isDevShell();
  return (
    <>
      {/* Each card at most 6 rows (SPEC §9.1). */}
      <Card title="Extending MindFlock">
        <ExperimentRow id="experimental-own-ext" x="own-ext" />
        <ExperimentRow id="experimental-shell-hooks" x="shell-hooks" />
        {dev && <TrafficRow />}
      </Card>
      <Card title="Sessions and routes">
        <ExperimentRow id="experimental-placement" x="placement" />
        <ExperimentRow id="experimental-wait-run" x="wait-run" />
        <ExperimentRow id="experimental-loops" x="loops" />
        <CodeTreeRow />
        <ExperimentRow id="experimental-engine" x="engine" />
      </Card>
      <Card title="Windows and panes">
        <ExperimentRow id="experimental-own-window" x="own-window" />
        <ExperimentRow id="experimental-logs-pane" x="logs-pane" />
        <ClassicPhoneRow />
      </Card>
      <Card title="Working with people">
        <ExperimentRow id="experimental-joint" x="joint" />
        <ExperimentRow id="experimental-guest-chat" x="guest-chat" />
        <ExperimentRow id="experimental-people-canvas" x="people-canvas" />
        <ExperimentRow id="experimental-start-branch" x="start-branch" />
        <ExperimentRow id="experimental-trust" x="trust" />
      </Card>
      <Card title="Cleanup">
        <AutoTidyRow />
      </Card>
      {flags.items.engine === true && <EngineCard />}
    </>
  );
}
