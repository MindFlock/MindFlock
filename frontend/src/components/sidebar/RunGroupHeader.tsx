/** The rail's group header for a team run (sessions started together), its
 * queued tasks,
 * and the "On their own" divider (ship lanes, SPEC §7.C.2).
 *
 * Same component family as the device header (`li.device-group`): a click
 * folds the group, the name reads in small caps, badges sit on the right.
 * Neither a header nor a queued task is a rail ROW: no number, no drag, no
 * drop target, never in the saved order or railOrder (lib/runs.ts says why).
 *
 * The ⋯ menu is a ui/Menu (SPEC §4.7) and acts through the runs API at
 * once — never a `window.prompt` / `confirm` (Electron has neither): "Add
 * tasks…" opens a small ui/Dialog and "Cancel…" a ui/Confirm. It is the
 * group's one home: its queued tasks (each a submenu: Start now / Take out
 * of run), Pause, Cancel and, once it has finished, "Copy summary" — what
 * waits on you is the bell's. */

import { useRef, useState } from "react";
import type { RunTask } from "../../api/types";
import { api } from "../../api/client";
import { refreshRuns, useOutbox, useRun } from "../../state/runs";
import { useUi } from "../../state/store";
import { toast } from "../../lib/toast";
import { copyText } from "../../lib/clipboard";
import { errorPop } from "../../lib/errorPop";
import { errMsg } from "../../lib/format";
import { groupTitle, queuedLine, queuedTitle, shippedBadge, type RunGroup } from "../../lib/runs";
import { cancelRun, runAction as runAct, runPath, taskPath } from "../../lib/runsApi";
import { summaryFor, summaryText } from "../outbox/outbox";
import { useMemory } from "../../state/queries";
import { gateWhy, runWaitBadge } from "../../lib/waitWhy";
import { Icon } from "../../icons";
import { Menu, type MenuEntry } from "../ui/Menu";
import { Dialog } from "../ui/Dialog";
import { Confirm } from "../ui/Confirm";

export function RunGroupHeader({ group, repoPath }: { group: RunGroup; repoPath?: string }) {
  const toggle = useUi((s) => s.toggleRunCollapsed);
  // What is open from the ⋯: its menu, or what a row of it opened.
  const [open, setOpen] = useState<"" | "menu" | "add" | "cancel">("");
  const menu = open === "menu";
  const more = useRef<HTMLButtonElement | null>(null);
  // The run's `waiting_for_memory` is true whenever the launch gate holds
  // anything back — the agent limit and the spacing between starts too — so
  // the badge says what the gate's why is (lib/waitWhy), memory only when
  // it is memory. Nothing held at the gate: memory read low.
  const { data: mem } = useMemory();
  const why = gateWhy(mem?.gate) ?? "memory";
  const waitBadge = runWaitBadge(why);
  const cls =
    "device-group run-group-head" +
    (group.done ? " is-done" : "") +
    (group.paused ? " is-paused" : "") +
    (group.collapsed ? " is-folded" : "");
  return (
    <li
      className={cls}
      data-run={group.id}
      title={groupTitle(group, why)}
      onClick={() => toggle(group.id)}
    >
      {/* The fold toggle is a real button, like the device header's, so Tab
          reaches it and a screen reader hears whether the group is open. It
          has no handler of its own: its click (Enter and Space included)
          bubbles to the header's, so the whole header still folds. */}
      <button type="button" className="dev-toggle" aria-expanded={!group.collapsed}>
        <span className="dev-caret" aria-hidden="true">
          <Icon name={group.collapsed ? "chev-r" : "chev-d"} size={12} />
        </span>
        {group.done && !group.cancelled && <span className="rg-done">
            <Icon name="check" size={12} label="Done" />
          </span>}
        <span className="dev-name">{group.name}</span>
        {group.lane && !group.done && <span className="rg-lane">{group.lane}</span>}
      </button>
      <span className="rg-sp" />
      {group.needs > 0 && (
        <span className="dev-badge rg-needs" title={group.needs + (group.needs === 1 ? " needs you" : " need you")}>
          {group.needs}
        </span>
      )}
      {group.cancelled ? (
        <span className="dev-badge rg-paused rg-cancelled">cancelled</span>
      ) : group.paused ? (
        <span className="dev-badge rg-paused">paused</span>
      ) : group.waitingUsage && !group.done ? (
        <span className="dev-badge rg-usage">usage</span>
      ) : group.waitingMemory && !group.done ? (
        <span className="dev-badge rg-usage" title={waitBadge.title}>
          {waitBadge.label}
        </span>
      ) : null}
      <span className={"dev-badge rg-shipped" + (group.done && !group.cancelled ? " ok" : "")}>{shippedBadge(group)}</span>
      {group.failed > 0 && <span className="dev-badge rg-failed">{group.failed} failed</span>}
      <button
        ref={more}
        type="button"
        className="rg-more"
        title="Pause, add tasks, start the next one, cancel…"
        aria-label={"Actions for " + group.name}
        aria-haspopup="menu"
        aria-expanded={!!menu}
        onClick={(e) => {
          e.stopPropagation();
          setOpen(menu ? "" : "menu");
        }}
        onKeyDown={(e) => {
          if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
          e.preventDefault();
          setOpen("menu");
        }}
      >
        <Icon name="more" size={14} />
      </button>
      {/* The menu and what it opens are portalled, but React events still
          bubble through here: a press inside must not fold the group. */}
      <span className="rg-layers" onClick={(e) => e.stopPropagation()}>
        {menu && (
          <RunGroupMenu
            group={group}
            anchor={more}
            onPick={(m) => setOpen(m)}
            // A row that opens the dialog sets it in the same press: keep it.
            onClose={() => setOpen((o) => (o === "menu" ? "" : o))}
          />
        )}
        {open === "add" && <AddTasksDialog group={group} repoPath={repoPath} onDone={() => setOpen("")} />}
        {open === "cancel" && <CancelRunConfirm group={group} onDone={() => setOpen("")} />}
      </span>
    </li>
  );
}

/** The ⋯'s rows, as a ui/Menu: arrows, type-ahead, Esc, a press outside,
 * and focus back on the ⋯ all come from there. */
function RunGroupMenu({
  group,
  anchor,
  onPick,
  onClose,
}: {
  group: RunGroup;
  anchor: { current: HTMLButtonElement | null };
  onPick(mode: "add" | "cancel"): void;
  onClose(): void;
}) {
  // A finished group's summary — the same cached query the bell keeps warm.
  // It holds only the last week's: an older group's comes from its own record.
  const { data: outbox } = useOutbox();
  const kept = group.done ? summaryFor(outbox, group.id) : null;
  const { data: record, isFetched: recordRead } = useRun(group.done && !kept ? group.id : null);
  const summary = group.done ? summaryText(outbox, group.id, record) : "";
  const looking = group.done && !summary && !kept && !recordRead;
  return (
    <Menu
      label={"Actions for " + group.name}
      anchor={{ ref: anchor }}
      align="end"
      head={{ title: group.name }}
      onClose={onClose}
      entries={runGroupEntries(group, { summary, looking, onPick })}
    />
  );
}

/** The ⋯'s rows for `group`: Pause or Resume, Add tasks…, each queued task
 * (Start now / Take out of run), Copy summary once it has finished, and
 * Cancel… last (red, opening a Confirm). */
export function runGroupEntries(
  group: RunGroup,
  o: { summary: string; looking: boolean; onPick(mode: "add" | "cancel"): void },
): MenuEntry[] {
  const id = group.id;
  const out: MenuEntry[] = [];
  if (!group.done) {
    out.push(
      group.paused
        ? {
            id: "resume",
            label: "Resume",
            icon: "play",
            detail: "start and ship again",
            onSelect: () => void runAct("Resume", runPath(id, "/resume"), {}, group.name + " resumed"),
          }
        : {
            id: "pause",
            label: "Pause",
            icon: "pause",
            detail: "agents keep working",
            onSelect: () =>
              void runAct("Pause", runPath(id, "/pause"), { reason: "user" }, group.name + " paused — agents keep working; nothing new starts or ships"),
          },
      { id: "add", label: "Add tasks…", icon: "plus", onSelect: () => o.onPick("add") },
    );
  }
  if (group.queued.length > 0) {
    out.push({ kind: "group", label: "Queued · " + group.queued.length });
    for (const t of group.queued)
      out.push({
        id: "q-" + t.id,
        label: queuedTitle(t),
        submenu: [
          {
            id: "start-now",
            label: "Start now",
            sub: "Past the at-a-time limit, once",
            onSelect: () => void runAct("Start now", taskPath(id, t.id, "start-now"), {}, "Starting " + queuedTitle(t)),
          },
          {
            id: "skip",
            label: "Take out of run",
            sub: "It never starts",
            onSelect: () => void runAct("Take out of run", taskPath(id, t.id, "skip"), {}, "Took " + queuedTitle(t) + " out of the team run"),
          },
        ],
      });
  }
  if (group.done) {
    out.push({
      id: "copy-summary",
      label: "Copy summary",
      icon: "copy",
      detail: o.summary ? "as Markdown" : undefined,
      disabled: o.summary ? undefined : o.looking ? "Looking for this team run's summary…" : "MindFlock has no summary for this team run",
      onSelect: async () => {
        toast((await copyText(o.summary)) ? "Copied the summary as Markdown" : "Couldn't copy the summary");
      },
    });
  }
  if (!group.done) out.push({ id: "cancel", label: "Cancel…", danger: true, onSelect: () => o.onPick("cancel") });
  return out;
}

/** "Add tasks…": one line per task, or ticket IDs, parsed the way the New
 * dialog previews them (a ticket that can't be found is refused, not turned
 * into a task). */
function AddTasksDialog({ group, repoPath, onDone }: { group: RunGroup; repoPath?: string; onDone(): void }) {
  const [lines, setLines] = useState("");
  const [busy, setBusy] = useState(false);
  const addLines = async () => {
    const text = lines.trim();
    if (!text) return;
    setBusy(true);
    try {
      const pv = await api<{ items?: Array<Record<string, unknown>> }>("/api/runs/preview", {
        json: { text, repo_path: repoPath || "" },
      });
      const items = (pv?.items || []).filter((i) => !i.error);
      const bad = (pv?.items || []).filter((i) => i.error);
      if (!items.length) {
        errorPop("Nothing to add", bad.map((i) => String(i.ref || i.id || "") + ": " + String(i.error)).join("\n") || "no tasks");
        return;
      }
      await api(runPath(group.id, "/tasks"), {
        json: {
          items: items.map((i) =>
            i.kind === "ticket" ? { kind: "ticket", source: i.source, id: i.id } : { kind: "task", text: i.text }
          ),
        },
      });
      toast("Added " + items.length + (items.length === 1 ? " task" : " tasks") + " to " + group.name);
      if (bad.length) errorPop("Some tasks weren't added", bad.map((i) => String(i.ref || i.id || "") + ": " + String(i.error)).join("\n"));
      onDone();
    } catch (err) {
      errorPop("Add tasks failed", errMsg(err));
    } finally {
      setBusy(false);
      void refreshRuns();
    }
  };
  return (
    <Dialog
      size="S"
      title={"Add tasks to " + group.name}
      purpose="One line per task, or ticket IDs. They start as slots free up."
      onCancel={onDone}
      dirty={!!lines.trim()}
      verb={{ label: "Add", onRun: () => void addLines(), busy, disabled: !lines.trim(), title: lines.trim() ? undefined : "Type a task first" }}
    >
      <textarea
        className="rg-lines"
        rows={4}
        aria-label="Tasks, one per line"
        placeholder="One line per task, or ticket IDs"
        value={lines}
        onChange={(e) => setLines(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            void addLines();
          }
        }}
      />
    </Dialog>
  );
}

/** "Cancel…": asks first, with what is kept. */
function CancelRunConfirm({ group, onDone }: { group: RunGroup; onDone(): void }) {
  const [busy, setBusy] = useState(false);
  return (
    <Confirm
      title={"Cancel " + group.name + "?"}
      body="Stop starting new work and stop shipping? Sessions and branches are kept."
      verb="Cancel team run"
      keepLabel="Keep going"
      destructive
      busy={busy}
      onCancel={onDone}
      onConfirm={async () => {
        setBusy(true);
        try {
          await cancelRun(group.id, group.name);
        } finally {
          setBusy(false);
          onDone();
        }
      }}
    />
  );
}

/** A task still waiting for a slot: dim, hollow dot, no number, no ✕ (Take out of run
 * lives in the header's ⋯). Not a rail row — see the module comment. */
export function QueuedRow({ task, pos, groupName }: { task: RunTask; pos: number; groupName: string }) {
  const title = queuedTitle(task);
  return (
    <li
      className="inst run-queued"
      data-queued={task.id}
      title={title + "\nQueued in " + groupName + " — it starts as a slot frees up. Start it now or remove it from the team run's More menu."}
    >
      <div className="inst-row">
        <span className="idx" />
        <span className="dot queued" />
        <span className="meta has-lineage">
          <span className="title">{title}</span>
          <span className="lineage rep-idle">{queuedLine(pos)}</span>
        </span>
        <span className="stagechip s-queued">queued</span>
      </div>
    </li>
  );
}

/** The divider over sessions that aren't in any group — only drawn under at
 * least one group header. */
export function OwnHeader() {
  return (
    <li className="device-group run-group-head run-own" title="Sessions not started in a team run">
      <span className="dev-caret" />
      <span className="dev-name">On their own</span>
    </li>
  );
}
