/** + New's plan cards, under Home's field with "New session" chosen: one
 * card a line. A card the server is sure of says "Continue there" (the
 * session that already does this work), with "Start a new one" beside it;
 * a new one shows its chips, each pressed to change: project · computer ·
 * name · agent · route. What stops Start (a plain folder, an agent that
 * isn't installed) says so on its card. Everything else New offers is
 * under Options (New's full form). */

import { useRef, useState } from "react";
import { Button } from "../ui/Button";
import { chipClass } from "../ui/Chip";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Icon, type IconName } from "../../icons";
import { useAgentChoices, useFlightPlans } from "../../state/queries";
import { useRecentRepos } from "../firstrun/StepProject";
import { openFolderPicker } from "../../lib/folderPicker";
import { useUi } from "../../state/store";
import { toast } from "../../lib/toast";
import { baseName, fitPlace, saveIdeas, type PlanChange, type PlanItem } from "./newPlan";
import type { HomeComputer } from "./homeApi";
import { KEEP_LABELS, type PlanKeepKind } from "./keepPlan";
import { concurrencyChoices, groupFor, type GroupChoice } from "./groupPlan";
import { SERVER_NO_TOGETHER } from "../../lib/laneActions";

/** A chip that opens a menu of choices. */
function MenuChip({ icon, label, title, entries, ask }: { icon: IconName; label: string; title: string; entries: () => MenuEntry[]; ask?: boolean }) {
  const m = useMenuTrigger();
  return (
    <>
      <button type="button" className={chipClass({ outline: ask }) + " home-plan-chip" + (ask ? " is-ask" : "")} title={title} {...m.triggerProps}>
        <Icon name={icon} size={12} />
        <span className="ui-chip-label">{label}</span>
      </button>
      {m.open ? <Menu {...m.menuProps} label={title} side="bottom" align="start" entries={entries()} /> : null}
    </>
  );
}

/** The name chip: pressed, it becomes a one-line box; Enter or leaving it
 * keeps the name, Escape doesn't. */
function NameChip({ name, onName }: { name: string; onName: (n: string) => void }) {
  const [edit, setEdit] = useState(false);
  const [v, setV] = useState(name);
  const done = useRef(false);
  if (!edit)
    return (
      <button
        type="button"
        className={chipClass() + " home-plan-chip"}
        title="Change the session's name"
        onClick={() => {
          setV(name);
          done.current = false;
          setEdit(true);
        }}
      >
        <Icon name="edit" size={12} />
        <span className="ui-chip-label">{name}</span>
      </button>
    );
  const keep = () => {
    if (done.current) return;
    done.current = true;
    const n = v.trim().replace(/\s+/g, "-");
    if (n && n !== name) onName(n);
    setEdit(false);
  };
  return (
    <input
      className="home-plan-name"
      aria-label="The session's name"
      autoFocus
      value={v}
      onChange={(e) => setV(e.target.value)}
      onBlur={keep}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          e.stopPropagation();
          keep();
        } else if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          done.current = true;
          setEdit(false);
        }
      }}
    />
  );
}

function Chips({ item, computers, change }: { item: PlanItem; computers: HomeComputer[]; change: (c: PlanChange) => void }) {
  const recent = useRecentRepos();
  const agents = useAgentChoices();
  const plans = useFlightPlans();
  const project = (): MenuEntry[] => {
    const repos = (recent.data?.repos || []).filter((r) => r.path !== item.repo?.path).slice(0, 8);
    return [
      ...(item.repo ? [{ id: "now", label: item.repo.name, checked: true, sub: item.repo.why || undefined, onSelect: () => {} }] : []),
      ...repos.map((r) => ({ id: "r:" + r.path, label: r.name, sub: r.path, onSelect: () => change({ repo: { path: r.path, name: r.name } }) })),
      { kind: "group" as const },
      { id: "none", label: "No project", checked: !item.repo && !!item.repo_picked, onSelect: () => change({ repo: null }) },
      {
        id: "other",
        label: "Another folder…",
        onSelect: () =>
          openFolderPicker({
            title: "Pick a project",
            start: item.repo?.path || recent.data?.home || "",
            onPick: (p) => change({ repo: { path: p, name: baseName(p) } }),
          }),
      },
    ];
  };
  const computer = (): MenuEntry[] =>
    computers
      .filter((c) => c.can_host !== false)
      .map((c) => ({
        id: "c:" + c.name,
        label: c.this_computer ? "This computer" : c.name,
        checked: c.name === item.computer.name,
        disabled: c.on ? undefined : "off now",
        onSelect: () => change({ computer: { name: c.name, this_computer: c.this_computer } }),
      }));
  const agent = (): MenuEntry[] =>
    (agents.data?.names || [item.agent]).map((a) => ({ id: "a:" + a, label: a, checked: a === item.agent, onSelect: () => change({ agent: a }) }));
  const route = (): MenuEntry[] => [
    { id: "r:", label: "Just the agent", checked: !item.route.id, onSelect: () => change({ route: { id: "", label: "Just the agent" } }) },
    ...(plans.data || []).map((p) => ({ id: "r:" + p.id, label: p.name, checked: p.id === item.route.id, onSelect: () => change({ route: { id: p.id, label: p.name } }) })),
  ];
  return (
    <div className="home-plan-chips">
      <MenuChip
        icon="folder"
        label={item.repo ? item.repo.name : item.repo_picked ? "No project" : "Pick a project"}
        title="Project"
        entries={project}
        ask={!item.repo && !item.repo_picked}
      />
      <MenuChip icon="device" label={item.computer.this_computer ? "This computer" : item.computer.name} title="Computer" entries={computer} />
      <NameChip name={item.name} onName={(name) => change({ name })} />
      <MenuChip icon="agent" label={item.agent || "Agent"} title="Agent" entries={agent} />
      <MenuChip icon="route" label={item.route.label || "Just the agent"} title="Route" entries={route} />
    </div>
  );
}

/** Several new lines, as one group: one PR for all of them or each its
 * own, and how many run at once. Quiet until there are several lines (the
 * caller draws it only then, groupShows). `togetherOk`: the server can
 * make one PR for a group (caps.team_runs.together). */
export function PlanGroup({ n, choice, onChoice, togetherOk }: { n: number; choice: GroupChoice; onChoice: (c: GroupChoice) => void; togetherOk: boolean }) {
  const g = groupFor(choice, n);
  const pr = (): MenuEntry[] => [
    { id: "g:each", label: "Each its own PR", checked: g.grouping === "each", onSelect: () => onChoice({ ...choice, grouping: "each" }) },
    {
      id: "g:together",
      label: "One PR for all " + n,
      checked: g.grouping === "together",
      disabled: togetherOk ? undefined : SERVER_NO_TOGETHER,
      onSelect: () => onChoice({ ...choice, grouping: "together" }),
    },
  ];
  const pace = (): MenuEntry[] => [
    { id: "c:all", label: "All at once", checked: g.concurrency >= n, onSelect: () => onChoice({ ...choice, concurrency: 0 }) },
    ...concurrencyChoices(n).map((k) => ({ id: "c:" + k, label: k + " at a time", checked: g.concurrency === k, onSelect: () => onChoice({ ...choice, concurrency: k }) })),
  ];
  return (
    <div className="home-plan-group" aria-label={"How the " + n + " start"}>
      <MenuChip icon="pr" label={g.grouping === "together" ? "One PR for all " + n : "Each its own PR"} title="Pull requests" entries={pr} />
      <MenuChip icon="queue" label={g.concurrency >= n ? "All at once" : g.concurrency + " at a time"} title="How many at once" entries={pace} />
    </div>
  );
}

export function PlanCard({
  item,
  computers,
  thisComputer,
  change,
  lone,
}: {
  item: PlanItem;
  computers: HomeComputer[];
  thisComputer: string;
  change: (c: PlanChange) => void;
  /** The only card: its "Start a new one" sits by the field's button. */
  lone: boolean;
}) {
  const fit = item.fits[0];
  if (item.action === "continue" && fit)
    return (
      <div className="home-plan is-continue">
        <div className="home-plan-line">{item.line}</div>
        <div className="home-plan-fit">
          <span>
            Continue in <b>{fitPlace(fit, thisComputer)}</b>
            {fit.why ? " · " + fit.why : ""}
          </span>
          {lone ? null : (
            <Button size="sm" variant="quiet" onClick={() => change({ action: "new" })}>
              Start a new one
            </Button>
          )}
        </div>
      </div>
    );
  return (
    <div className="home-plan">
      <div className="home-plan-line">{item.line}</div>
      <Chips item={item} computers={computers} change={change} />
      {fit ? (
        <div className="home-plan-fit is-maybe">
          <span>
            {fitPlace(fit, thisComputer)} may do this already{fit.why ? " · " + fit.why : ""}
          </span>
          <Button size="sm" variant="quiet" onClick={() => change({ action: "continue" })}>
            Continue there
          </Button>
        </div>
      ) : null}
      {item.stops.map((s) => (
        <div key={s.kind} className="home-plan-stop">
          {s.words}
        </div>
      ))}
    </div>
  );
}

/** Options, under the plan: New's full form (the same controls in the same
 * order: folder, branch, model, account, plan first, launch flags…), and
 * what New's Start ▾ offered instead of starting: Save as an idea, and the
 * panels under the cards (PlanKeep: Schedule it instead…, Save this
 * setup…, File it as a ticket… for one line). */
export function PlanOptions({
  text,
  first,
  onSaved,
  onKeep,
  several = false,
}: {
  text: string;
  first: PlanItem | null;
  onSaved: () => void;
  /** Opens one of the panels under the cards (PlanKeep). */
  onKeep: (k: PlanKeepKind) => void;
  several?: boolean;
}) {
  const m = useMenuTrigger();
  const words = text.trim();
  const ui = () => useUi.getState();
  const entries = (): MenuEntry[] => [
    {
      id: "form",
      label: "All of New's choices…",
      sub: "Folder, branch, model, account, plan first, launch flags",
      icon: "gear",
      onSelect: () => ui().openNewWith(words, { repo: first?.repo?.path || "", program: first?.agent || "", model: "" }),
    },
    {
      id: "idea",
      label: "Save as an idea",
      sub: "In Your list; nothing starts",
      icon: "idea",
      onSelect: () =>
        void saveIdeas(words).then(
          (n) => {
            toast(n > 1 ? "Saved " + n + " ideas in Your list" : "Saved as an idea in Your list");
            onSaved();
          },
          (err: unknown) => toast("Couldn't save it: " + (err instanceof Error ? err.message : String(err)), { error: true })
        ),
    },
    { kind: "group" },
    { id: "schedule", label: several ? "Schedule them instead…" : KEEP_LABELS.schedule, sub: "At a time you pick; nothing starts now", icon: "schedule", onSelect: () => onKeep("schedule") },
    { id: "save-setup", label: KEEP_LABELS.setup, sub: "The agent, the project and the route, for next time", icon: "star", onSelect: () => onKeep("setup") },
    ...(several ? [] : [{ id: "ticket", label: KEEP_LABELS.ticket, sub: "Your words as its brief, in the tracker you pick", icon: "incoming" as const, onSelect: () => onKeep("ticket") }]),
  ];
  return (
    <>
      <Button size="sm" variant="quiet" disabled={!words} title={words ? "New's other choices" : "Write the task first"} {...m.triggerProps}>
        Options
      </Button>
      {m.open ? <Menu {...m.menuProps} label="Options" side="top" align="end" entries={entries()} /> : null}
    </>
  );
}
