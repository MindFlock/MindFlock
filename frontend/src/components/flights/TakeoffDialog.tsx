/** "When <route> starts" — a saved route's trigger (the shelf chip's and a
 * catalog card's "What starts it…", and a scheduled one's **Edit** in Schedule):
 * what starts it by itself — **By hand**, **On a schedule** (THE schedule
 * editor, TemplateEditor's ScheduleWhen: Every day / Weekdays / Once / Custom
 * (cron), a 24-hour time, the server's preview of the next runs) or **When
 * something happens** (a ticket / pull request / issue from Incoming work,
 * main moves / main is red in a watched repository, or a hook is called at
 * an address it shows, with Copy, once saved) — whether it is on, and, for
 * the kinds that make their own session, the repository and agent it starts
 * with. Model, a schedule's Check first and spread, and a watcher's quiet
 * minutes fold under **More options**. A dialog (`Modal`), saved with
 * `savePlan`; a refusal stays in the dialog (Electron has no alert). */

import { useEffect, useState, type JSX, type ReactNode } from "react";
import { cronOf, cronPreview, onceOf, type CronPreview, type TemplateRunsStatus } from "../../lib/templates";
import { byJobId, fetchJobUsage, jobKey, type JobUsageSummary } from "../../lib/jobUsage";
import { JobUsageLine } from "../dialogs/JobUsageLine";
import {
  EVENT_LABEL,
  EVENT_GROUP_HINT,
  EVENT_TRIGGERS,
  MAIN_TRIGGERS,
  TRIGGER_GROUPS,
  TRIGGER_HINT,
  TRIGGER_LABEL,
  hookUrl,
  kindOfGroup,
  scheduleOfWhen,
  triggerGroup,
  triggerMakesSession,
  triggerPausable,
  whenFormOf,
  type FlightPlan,
  type TriggerGroup,
  type TriggerKind,
  type WhenForm,
} from "../../lib/flights";
import { savePlan } from "../../lib/flightsApi";
import { errMsg } from "../../lib/format";
import { toast } from "../../lib/toast";
import { Modal } from "../Modal";
import { PathField } from "../PathField";
import { useAgentChoices } from "../settings/screens/AgentPicker";
import { ScheduleExtrasBody, ScheduleWhen, extrasSet, extrasSummary } from "../dialogs/TemplateEditor";
import { AgentPick, useInstalledAgents } from "./AgentPick";
import { ChipRow, NumberField, Seg, TextField, Toggle } from "./controls";
import "./StopParts.css";
import "./TakeoffDialog.css";

/** The cron text the server previews for a schedule's fields. */
function whenCron(when: WhenForm): string {
  return (when.days === "cron" ? when.cron : when.days === "once" ? onceOf(when.date, when.at) : cronOf(when.at, when.days)).trim();
}

/** The cron text the server previews for a trigger ("" = not scheduled). */
export function triggerCron(plan: Pick<FlightPlan, "trigger">): string {
  if (plan.trigger.kind !== "schedule") return "";
  return whenCron(whenFormOf(plan.trigger.schedule));
}

/** The server's preview of a cron, fetched as it is typed (debounced). */
function useCronPreview(cron: string): CronPreview | null {
  const [preview, setPreview] = useState<CronPreview | null>(null);
  useEffect(() => {
    if (!cron) {
      setPreview(null);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      cronPreview(cron)
        .then((pv) => live && setPreview(pv))
        .catch(() => live && setPreview(null));
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [cron]);
  return preview;
}

/** The hook's address, read-only, with Copy (once the plan is saved: the
 * server mints the token then). */
export function HookUrlRow({ plan }: { plan: FlightPlan }): JSX.Element {
  const url = hookUrl(plan.trigger);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1500);
    return () => clearTimeout(t);
  }, [copied]);
  if (!url) {
    return <span className="fl-fld-hint fl-hook-pending">Save to get the address outside systems POST to.</span>;
  }
  const copy = () => {
    const p = typeof navigator !== "undefined" && navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject(new Error("no clipboard"));
    p.then(
      () => {
        setCopied(true);
        toast("Copied the hook address");
      },
      () => toast("Couldn't copy — select the address and copy it")
    );
  };
  return (
    <span className="fl-hook-url">
      <input type="text" className="fl-input fl-mono" aria-label="Hook address" value={url} readOnly onFocus={(e) => e.currentTarget.select()} />
      <button type="button" className="test-btn fl-hook-copy" onClick={copy} title="Copy the address">
        {copied ? "Copied" : "Copy"}
      </button>
    </span>
  );
}

/** One labelled row of the dialog: the label in a left column, the control
 * and its hint to the right (stacked under 560 px). */
function Row({ label, hint, children, id }: { label: string; hint?: ReactNode; children: ReactNode; id?: string }): JSX.Element {
  return (
    <div className="fl-row" role="group" aria-labelledby={id}>
      <span className="fl-row-label" id={id}>
        {label}
      </span>
      <div className="fl-row-ctl">
        {children}
        {hint && <p className="fl-row-hint">{hint}</p>}
      </div>
    </div>
  );
}

/** Where a saved route's runs come from, and the session they start in —
 * left-aligned labelled rows (the owner's screenshot: "looks bad"):
 *
 *  - **Starts**: By hand · On a schedule · When something happens; only the
 *    third asks which thing (a ticket, a pull request, an issue, main moves,
 *    main is red, a hook fires), and only the chosen kind's fields show.
 *  - **On** (a schedule or a watcher): a switch whose words say what ON
 *    means — "Starts by itself"; off is Paused (`trigger.paused`).
 *  - **Repository** and **Agent** (the kinds that start their own session):
 *    the agent as Default + the installed ones + More… (search).
 *  - **More options**, folded: Model, and a schedule's Check first and
 *    spread, or a watcher's quiet minutes. */
export function TakeoffFields({ plan, onChange }: { plan: FlightPlan; onChange(p: Partial<FlightPlan>): void }): JSX.Element {
  const agents = useAgentChoices();
  const installed = useInstalledAgents();
  // The schedule's fields are the form's own (seeded once from the stored
  // schedule): a half-typed cron or a cleared time is not a schedule yet,
  // and re-deriving the fields from what it saves would flip the mode back.
  const [when, setWhen] = useState<WhenForm>(() => whenFormOf(plan.trigger.schedule));
  const kind = plan.trigger.kind;
  const preview = useCronPreview(kind === "schedule" ? whenCron(when) : "");
  // A scheduled saved stop's run record (GET /api/flights/plans `runs`):
  // the zone its time is in, and where schedules fire.
  const runs = (plan as FlightPlan & { runs?: { tz?: string } & Partial<Pick<TemplateRunsStatus, "runs_here" | "runs_on">> }).runs;
  const group = triggerGroup(kind);
  const needsSession = triggerMakesSession(kind);
  const watchesMain = MAIN_TRIGGERS.includes(kind);
  const isHook = kind === "hook";
  const quiet = plan.trigger.quiet_minutes ?? 60;
  const setKind = (next: TriggerKind) =>
    onChange({
      trigger: {
        ...plan.trigger,
        kind: next,
        schedule: next === "schedule" ? plan.trigger.schedule || { at: "21:00", days: "daily" } : null,
      },
    });
  const setWhenForm = (patch: Partial<WhenForm>) => {
    const w = { ...when, ...patch };
    setWhen(w);
    onChange({ trigger: { ...plan.trigger, schedule: scheduleOfWhen(w) } });
  };
  // "More options" opens by itself when something in it is already set.
  const [more, setMore] = useState(
    () => !!plan.session.model || (kind === "schedule" && extrasSet(when)) || ((watchesMain || isHook) && quiet !== 60)
  );
  const moreOn = [
    plan.session.model ? "model " + plan.session.model : "",
    kind === "schedule" ? extrasSummary(when) : "",
    (watchesMain || isHook) && quiet !== 60 ? quiet + " min quiet" : "",
  ]
    .filter(Boolean)
    .join(", ");
  const hasMore = needsSession || kind === "schedule" || watchesMain || isHook;
  const repoEmpty = !plan.session.repo_path.trim();
  return (
    <section className="fl-trigger fl-rows" aria-label="What starts it">
      <Row label="Starts" id="fl-starts-label">
        <div className="fl-seg-host">
          <Seg
            label="Starts"
            value={group}
            options={TRIGGER_GROUPS.map((g) => ({ v: g.v, label: g.label }))}
            onChange={(g) => setKind(kindOfGroup(g as TriggerGroup, kind))}
          />
        </div>
        {group !== "event" && <p className="fl-row-hint fl-event-hint">{EVENT_GROUP_HINT}</p>}
        {group === "event" && (
          <ChipRow
            label="When this happens"
            className="fl-event-kinds"
            value={kind as (typeof EVENT_TRIGGERS)[number]}
            options={EVENT_TRIGGERS.map((k) => ({ value: k, label: EVENT_LABEL[k as keyof typeof EVENT_LABEL], title: TRIGGER_LABEL[k] }))}
            onChange={(k) => setKind(k)}
          />
        )}
        {TRIGGER_HINT[kind] && !isHook && <p className="fl-row-hint">{TRIGGER_HINT[kind]}</p>}
      </Row>
      {kind === "schedule" && (
        <Row label="When" id="fl-when-label">
          <div className="tpl-editor tpl-sched-editor fl-schedule-when">
            <ScheduleWhen
              form={when}
              cronPreview={preview}
              tz={runs?.tz || ""}
              runs={runs && typeof runs.runs_here === "boolean" ? { runs_here: runs.runs_here, runs_on: runs.runs_on || "" } : undefined}
              extras={false}
              onForm={setWhenForm}
            />
          </div>
        </Row>
      )}
      {watchesMain && (
        <Row label="Watches" id="fl-watches-label">
          <PathField
            id="fl-trigger-repo"
            className="fl-path"
            value={plan.trigger.repo || ""}
            placeholder="An absolute path to a git repository"
            pickerTitle="The repository whose main branch this watches"
            onChange={(v) => onChange({ trigger: { ...plan.trigger, repo: v } })}
          />
        </Row>
      )}
      {isHook && (
        <Row label="Address" id="fl-hook-label" hint={TRIGGER_HINT.hook}>
          <HookUrlRow plan={plan} />
        </Row>
      )}
      {triggerPausable(kind) && (
        <Row
          label="On"
          id="fl-on-label"
          hint={plan.trigger.paused ? "Paused: nothing is deleted, it just won't start until you switch this back on." : undefined}
        >
          <Toggle
            on={!plan.trigger.paused}
            onChange={(on) => onChange({ trigger: { ...plan.trigger, paused: !on } })}
            label="Starts by itself"
            title={plan.trigger.paused ? "Paused: switch on to let it start by itself" : "On: switch off to pause it"}
          />
        </Row>
      )}
      {needsSession && (
        <>
          <Row
            label="Repository"
            id="fl-repo-label"
            hint={repoEmpty && kind !== "manual" ? "Needed: without a folder it can't start by itself." : undefined}
          >
            <PathField
              id="fl-plan-repo"
              className="fl-path"
              value={plan.session.repo_path}
              placeholder={kind === "manual" ? "Ask when it starts" : "The repository its session works in"}
              pickerTitle="The repository these stops' sessions start in"
              onChange={(v) => onChange({ session: { ...plan.session, repo_path: v } })}
            />
          </Row>
          <Row label="Agent" id="fl-agent-label">
            <AgentPick
              value={plan.session.program}
              names={agents.names}
              fallback={agents.fallback}
              installed={installed}
              onChange={(program) => onChange({ session: { ...plan.session, program } })}
            />
          </Row>
        </>
      )}
      {hasMore && (
        <details className="fl-more" open={more} onToggle={(e) => setMore(e.currentTarget.open)}>
          <summary className="fl-more-sum">
            More options
            {!more && moreOn && <span className="fl-more-on"> · {moreOn}</span>}
          </summary>
          <div className="fl-more-body">
            {needsSession && (
              <Row label="Model" id="fl-model-label">
                <TextField
                  label="Model"
                  value={plan.session.model}
                  placeholder="The agent's default"
                  onChange={(model) => onChange({ session: { ...plan.session, model } })}
                />
              </Row>
            )}
            {kind === "schedule" && (
              <Row label="Before it runs" id="fl-extras-label">
                <div className="tpl-editor tpl-sched-editor fl-extras">
                  <ScheduleExtrasBody form={when} onForm={setWhenForm} />
                </div>
              </Row>
            )}
            {(watchesMain || isHook) && (
              <Row label="Quiet" id="fl-quiet-label" hint="No second start inside this many minutes.">
                <NumberField label="Quiet minutes" unit="min" value={quiet} onChange={(v) => onChange({ trigger: { ...plan.trigger, quiet_minutes: v === "" ? 0 : v } })} />
              </Row>
            )}
          </div>
        </details>
      )}
    </section>
  );
}

/** The dialog: the saved route's "When … starts", Save / Cancel. Its head
 * and footer stay put while the rows scroll between them (the footer used to
 * scroll off under a long agent list). */
export function TakeoffDialog({ plan, onClose }: { plan: FlightPlan; onClose(): void }): JSX.Element {
  const [draft, setDraft] = useState<FlightPlan>(() => JSON.parse(JSON.stringify(plan)) as FlightPlan);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const dirty = JSON.stringify({ ...draft, updated: 0 }) !== JSON.stringify({ ...plan, updated: 0 });
  // What its runs cost so far (GET /api/job-usage): said under the title
  // once it lands, for a scheduled route or one that has run.
  const [usage, setUsage] = useState<JobUsageSummary | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    fetchJobUsage()
      .then((list) => live && setUsage(byJobId(list)[jobKey("route", plan.id)] || null))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [plan.id]);
  const showUsage = usage !== undefined && (plan.trigger.kind === "schedule" || !!usage?.runs);

  const save = async () => {
    if (!dirty) return onClose();
    setBusy(true);
    setError("");
    try {
      const saved = await savePlan(draft);
      toast("Saved “" + saved.name + "”");
      onClose();
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };

  return (
    <Modal id="takeoff-dialog" portal onClose={onClose}>
      <form
        className="fl-takeoff"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <header className="fl-takeoff-head">
          <h2>When “{plan.name}” starts</h2>
          <p className="muted fl-takeoff-lede">What starts it by itself, and the session it runs in.</p>
          {showUsage && <JobUsageLine summary={usage} />}
        </header>
        <div className="fl-takeoff-body fl-form">
          <TakeoffFields plan={draft} onChange={(p) => setDraft((d) => ({ ...d, ...p }))} />
        </div>
        <div className="modal-actions fl-takeoff-foot">
          {error && (
            <p className="error fl-error" role="alert">
              {error}
            </p>
          )}
          <button type="button" className="test-btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={busy}>
            {busy ? "Saving…" : "Save"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
