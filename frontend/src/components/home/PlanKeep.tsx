/** The panel Options opens under + New's cards (lazy chunk, with NewStart):
 * Schedule it instead… (how often, the day, the time; one timer a card),
 * Save this setup… (a name), File it as a ticket… (New's ticket pane, the
 * words as its brief). Nothing starts from here; the words stay in the
 * field until a schedule is saved, and stay whatever fails. What is saved
 * is keepPlan.ts's. */

import { useEffect, useState } from "react";
import { deviceApi } from "../../lib/devices";
import { errMsg } from "../../lib/format";
import { ensureTemplates, saveTemplate, templatesNow, type Template } from "../../lib/templates";
import { toast } from "../../lib/toast";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Kbd } from "../ui/Kbd";
import { NewTicketPane } from "../dialogs/NewTicketPane";
import { setupNameProblem } from "../work/SavedSetups";
import { ScheduleWhen } from "../work/WorkBox";
import { defaultSchedule, scheduledLine, scheduleProblem, scheduleWords, type ScheduleFields } from "../work/quickSchedule";
import { scheduledActions } from "../work/scheduledToast";
import type { PlanItem } from "./newPlan";
import { scheduleBodies, scheduleFirst, setupBody, type KeepBody, type PlanKeepKind } from "./keepPlan";

/** Templates saved on several computers, reached by name: Undo deletes
 * each on the computer it went to. */
function routedApi(saved: readonly KeepBody[]) {
  const where = new Map(saved.map((s) => [s.name.toLowerCase(), s.device]));
  return <T = unknown,>(path: string, opts?: { method?: string; json?: unknown }): Promise<T> => {
    const name = decodeURIComponent(path.split("/").pop() || "").toLowerCase();
    return deviceApi(where.get(name) || "")<T>(path, opts);
  };
}

/** Save every body on its computer → the names the servers really kept
 * (a taken name is kept apart as "<name> 2"). */
async function saveAll(bodies: readonly KeepBody[]): Promise<KeepBody[]> {
  const out: KeepBody[] = [];
  for (const b of bodies) {
    const r = await deviceApi(b.device)<{ template?: { name?: string } }>("/api/templates", { json: b.body });
    out.push({ ...b, name: String(r?.template?.name || b.name) });
  }
  if (bodies.some((b) => !b.device)) void ensureTemplates(true);
  return out;
}

export interface PlanKeepProps {
  kind: PlanKeepKind;
  words: string;
  items: PlanItem[] | null;
  /** Closes the panel; the words stay. */
  onClose(): void;
  /** Scheduled: the words are spent (the field clears). */
  onScheduled(): void;
  /** Hands the field its Enter while the panel is open: Schedule it, or
   * nothing (Save this setup's name box has its own Enter). Nothing starts
   * by mistake. */
  bind(f: (() => void) | null): void;
}

export function PlanKeep(p: PlanKeepProps) {
  if (p.kind === "ticket")
    return (
      <Dialog size="M" title="File it as a ticket" purpose="Your words become the ticket's brief, written into the tracker you pick." onCancel={p.onClose}>
        <NewTicketPane brief={p.words.trim()} onClose={p.onClose} />
      </Dialog>
    );
  return p.kind === "schedule" ? <SchedulePanel {...p} /> : <SetupPanel {...p} />;
}

/** The schedule panel's state; "Schedule it · Every weekday 09:00" is its
 * one primary. */
function useScheduleKeep(words: string, items: PlanItem[] | null, onScheduled: () => void) {
  const [sched, setSched] = useState<ScheduleFields>(() => scheduleFirst(words, defaultSchedule()));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const problem = !words.trim() ? "Write the task first." : !items?.length ? "Reading where it runs…" : scheduleProblem(sched);
  const go = () => {
    if (problem || busy || !items) return;
    const bodies = scheduleBodies(items, sched, templatesNow());
    setBusy(true);
    setError("");
    saveAll(bodies).then(
      (saved) => {
        setBusy(false);
        const name = saved.length > 1 ? saved.length + " tasks" : saved[0]?.name || "";
        toast(scheduledLine(sched), { message: name, ...scheduledActions(saved.map((s) => s.name), routedApi(saved), saved.some((s) => !s.device)) });
        onScheduled();
      },
      (err: unknown) => {
        setBusy(false);
        setError("Couldn't schedule it: " + errMsg(err));
      }
    );
  };
  return { sched, setSched, busy, error, problem, go, can: !problem && !busy };
}

function SchedulePanel({ words, items, onClose, onScheduled, bind }: PlanKeepProps) {
  const s = useScheduleKeep(words, items, onScheduled);
  useEffect(() => {
    bind(s.can ? s.go : null);
  });
  const several = (items?.length || 0) > 1;
  return (
    <div className="home-keep" id="home-schedule" role="group" aria-label="Schedule it">
      <ScheduleWhen value={s.sched} onChange={s.setSched} className="home-keep" />
      <span className="home-keep-grow" />
      <Button size="sm" variant="quiet" onClick={onClose}>
        Cancel
      </Button>
      <Button size="sm" variant="primary" id="home-schedule-go" disabled={!s.can} onClick={s.go}>
        {s.busy ? "Scheduling…" : (several ? "Schedule them" : "Schedule it") + " · " + scheduleWords(s.sched)} <Kbd>↵</Kbd>
      </Button>
      {s.error || (words.trim() && s.problem) ? <p className="home-keep-problem">{s.error || s.problem}</p> : null}
    </div>
  );
}

function SetupPanel({ words, items, onClose, bind }: PlanKeepProps) {
  // Braces: an effect may give React only a cleanup, never bind's answer.
  useEffect(() => {
    bind(null);
  });
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const first = items?.[0] || null;
  const here = !first || !first.computer || first.computer.this_computer;
  // The names on another computer aren't known here: its server keeps a
  // taken one apart as "<name> 2" (never replaced).
  const problem = (here ? setupNameProblem(name, templatesNow()) : name.trim() ? "" : "Give it a name.") || (!first ? "Reading where it runs…" : "");
  const save = () => {
    if (problem || busy || !first) return;
    const b = setupBody(first, words, name, templatesNow());
    setBusy(true);
    setError("");
    const done = b.device ? deviceApi(b.device)("/api/templates", { json: b.body }) : saveTemplate(b.body as unknown as Template);
    done.then(
      () => {
        setBusy(false);
        toast("Saved setup “" + b.name + "”: it is under Saved setups next time");
        onClose();
      },
      (err: unknown) => {
        setBusy(false);
        setError("Couldn't save the setup: " + errMsg(err));
      }
    );
  };
  return (
    <div className="home-keep" id="home-save-setup" role="group" aria-label="Save this setup">
      <Field
        label="Save this setup as"
        className="home-keep-name"
        value={name}
        onChange={setName}
        placeholder="e.g. Docs fix in acme-api"
        autoFocus
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            save();
          } else if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            onClose();
          }
        }}
      />
      <span className="home-keep-grow muted">{name.trim() ? problem : "The agent, the project, the task and the route"}</span>
      <Button size="sm" variant="quiet" onClick={onClose}>
        Cancel
      </Button>
      <Button size="sm" variant="primary" id="home-save-setup-go" disabled={!!problem || busy} onClick={save}>
        {busy ? "Saving…" : "Save setup"}
      </Button>
      {error ? <p className="home-keep-problem">{error}</p> : null}
    </div>
  );
}
