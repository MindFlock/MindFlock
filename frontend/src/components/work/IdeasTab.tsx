/** Ideas, a section of Your list (SPEC §8.4.3, T-054; OD-87): thoughts you
 * parked for later. An idea waits until you start it, unless you turn on
 * "Start ideas by themselves when usage is low" (off for a new install).
 *
 * Where it lives: Needs you › Your list (`#your-list`, Alt+T), under your own
 * to-dos (decisions/DecisionsView mounts `IdeasSection` on that page). Every
 * old door to the Ideas window (the palette's "Ideas…", What's new, an
 * extension's `openDialogFor("ideas")`, `#new/ideas`) lands here
 * (`openIdeas`; ideas/IdeasDialog is now that redirect).
 *
 *   IdeasSection     the head (Ideas · N, the switch), the head line (off:
 *                    "Ideas wait here until you start one."; on: the usage
 *                    rule, its limits behind Change…), the add box (Enter
 *                    adds; a paste of several lines asks "Add as N ideas?"),
 *                    then the rows: grip (drag, or ↑ ↓ on it) · text ·
 *                    "added 2 days ago · acme-api" · its route chip (picks
 *                    the route it starts on) · its place in line (switch on)
 *                    · Start ▾ (another route · Schedule it… · Delete). A
 *                    started idea says "Running in <session>" (opens it); a
 *                    done one can go back in line (Again), under Done · N.
 *   IdeasAutoSwitch  the switch, also for Settings › New work › Ideas.
 *   IdeasRuleFields  5-hour window under [50] %, week under [80] %, at most
 *                    [1] at once: the same three for Settings › New work.
 *   IdeasRunningRow  Ideas' row in Routes › Running by itself while the
 *                    switch is on; its Stop turns the switch off.
 *
 * An idea that starts by itself makes no toast: the bell says "Started from
 * Ideas: …" (lib/quietNews). Everything goes through /api/ideas; a start
 * goes through the one start path with `from: "idea"` and the idea's route
 * as `plan` (backend core/idea_backlog.py start_idea). */

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import { laneOfRoute } from "../../lib/autopilot";
import { errorPop } from "../../lib/errorPop";
import { errMsg } from "../../lib/format";
import { selectSession } from "../../lib/sessionActions";
import { toast } from "../../lib/toast";
import { queryClient, useFlightKinds, useFlightPlans } from "../../state/queries";
import { displayName, useUi } from "../../state/store";
import {
  AUTO_LABEL,
  IDEAS_KEY,
  IDEAS_PATH,
  WAIT_LINE,
  WAIT_TAIL,
  autoLine,
  defaultWhen,
  dropId,
  folderName,
  holdLine,
  ideasRefreshOn,
  metaWords,
  moveId,
  onceOf,
  openCount,
  pasteSplitCount,
  placeWords,
  routeRows,
  routeWords,
  runningRow,
  scheduleBody,
  splitPaste,
  splitQuestion,
  startEntries,
  statusChip,
  whenProblem,
  whenWords,
  type Idea,
  type IdeaSettings,
  type IdeasListing,
} from "../ideas/ideaWords";
import { routePickerItems } from "../routes/RoutePicker";
import { btnClass } from "../ui/Button";
import { chipClass } from "../ui/Chip";
import { ChipPicker } from "../ui/ChipPicker";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Menu, useMenuTrigger } from "../ui/Menu";
import { Switch } from "../ui/Switch";
import { Tooltip } from "../ui/Tooltip";
import type { RepoSuggestion } from "../dialogs/newSession";
import { openIncoming } from "./IncomingTab";
import "./ideasTab.css";

const refresh = () => queryClient.invalidateQueries({ queryKey: IDEAS_KEY });

/** One call to /api/ideas: an error is a card, and the list refetches. */
async function call<T = unknown>(path: string, method: string, json?: unknown): Promise<T | null> {
  try {
    return await api<T>(path, { method, ...(json === undefined ? {} : { json }) });
  } catch (err) {
    errorPop("Ideas", errMsg(err));
    return null;
  } finally {
    void refresh();
  }
}

const ideaPath = (id: string) => IDEAS_PATH + "/" + encodeURIComponent(id);

/** GET /api/ideas, live: refetched on the bus's `ideas.changed`, and every
 * 30 s (the head line moves with usage, not only with edits). */
export function useIdeas() {
  // The app's one client, named: Running by itself's row draws under no
  // provider of its own in its tests.
  const q = useQuery(
    {
      queryKey: IDEAS_KEY,
      queryFn: () => api<IdeasListing>(IDEAS_PATH),
      refetchInterval: 30_000,
      retry: false,
    },
    queryClient
  );
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    return ev.subscribe("*", (env) => {
      if (ideasRefreshOn(env?.event)) void refresh();
    });
  }, []);
  return q;
}

// ---- the doors ---------------------------------------------------------------------

/** A door asked for Ideas: Your list scrolls to it once it is drawn. */
let wantIdeas = false;

/** Your list, scrolled to Ideas, its add box focused (every old door to the
 * Ideas window). */
export function openIdeas() {
  wantIdeas = true;
  useUi.getState().openDecisions({ tab: "todo" });
  // Already on Your list: the section is drawn, so bring it forward now.
  requestAnimationFrame(() => focusIdeas());
}

function focusIdeas() {
  if (!wantIdeas) return;
  const sec = document.getElementById("ideas-section");
  if (!sec) return;
  wantIdeas = false;
  sec.scrollIntoView?.({ block: "start" });
  (document.getElementById("ideas-input") as HTMLTextAreaElement | null)?.focus();
}

// ---- the switch and its rule ---------------------------------------------------------

function putSettings(patch: Partial<IdeaSettings>) {
  return call<IdeaSettings>(IDEAS_PATH + "/settings", "PUT", patch);
}

/** "Start ideas by themselves when usage is low": the Ideas head's switch,
 * and Settings › New work › Ideas'. */
export function IdeasAutoSwitch({ id, withLabel = true }: { id?: string; withLabel?: boolean }) {
  const { data } = useIdeas();
  const [optimistic, setOptimistic] = useState<boolean | null>(null);
  const on = optimistic ?? !!data?.settings?.auto;
  const flip = async (next: boolean) => {
    setOptimistic(next);
    await putSettings({ auto: next });
    setOptimistic(null);
  };
  return (
    <Tooltip label="Off: an idea waits until you press Start. On: ideas start one at a time while usage is under the limits below">
      <span className="yl-auto">
        {withLabel && (
          <span className="yl-auto-label" aria-hidden="true">
            {AUTO_LABEL}
          </span>
        )}
        <Switch id={id} checked={on} disabled={!data} label={AUTO_LABEL} onChange={(v) => void flip(v)} />
      </span>
    </Tooltip>
  );
}

/** The rule's three numbers, saved as you leave each box. */
export function IdeasRuleFields() {
  const { data } = useIdeas();
  const s = data?.settings;
  if (!s) return null;
  const put = (patch: Partial<IdeaSettings>) => void putSettings(patch);
  return (
    <div className="yl-rule" id="ideas-settings">
      <NumberField label="5-hour window under" suffix="%" value={s.session_limit} min={1} max={100} onSave={(v) => put({ session_limit: v })} />
      <NumberField label="Week under" suffix="%" value={s.weekly_limit} min={1} max={100} onSave={(v) => put({ weekly_limit: v })} />
      <NumberField label="At most" suffix="at once" value={s.max_running} min={1} max={10} onSave={(v) => put({ max_running: v })} />
    </div>
  );
}

/** A small number box saved when you leave it (or press Enter); a value out
 * of range snaps back. */
function NumberField({ label, suffix, value, min, max, onSave }: { label: string; suffix?: string; value: number; min: number; max: number; onSave: (v: number) => void }) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  const commit = () => {
    const v = Math.round(Number(draft));
    if (!Number.isFinite(v) || v < min || v > max) {
      setDraft(String(value));
      return;
    }
    if (v !== value) onSave(v);
  };
  return (
    <label className="yl-num">
      {label}
      <input
        type="number"
        className="yl-num-input"
        min={min}
        max={max}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
      {suffix}
    </label>
  );
}

// ---- the section ---------------------------------------------------------------------

/** Ideas on Your list. */
export function IdeasSection() {
  const { data, error, isLoading } = useIdeas();
  const plans = useFlightPlans().data;
  const [ruleOpen, setRuleOpen] = useState(false);
  const [doneOpen, setDoneOpen] = useState(false);
  const [scheduling, setScheduling] = useState<Idea | null>(null);
  useEffect(() => {
    if (data || error) focusIdeas();
  }, [data, error]);

  const ideas = data?.ideas ?? [];
  const on = !!data?.settings?.auto;
  const waiting = ideas.filter((i) => i.status === "waiting");
  const started = ideas.filter((i) => i.status === "started");
  const finished = ideas.filter((i) => i.status === "done" || i.status === "dropped");
  const waitingIds = waiting.map((i) => i.id);
  const n = openCount(ideas);
  const hold = holdLine(data);

  const reorder = (ids: string[]) => {
    if (ids.join() === waitingIds.join()) return;
    // Show the new order at once; the answer (and the bus) confirm it.
    queryClient.setQueryData<IdeasListing>(IDEAS_KEY, (old) =>
      old
        ? {
            ...old,
            ideas: [
              ...old.ideas.filter((i) => i.status === "started"),
              ...ids.map((id) => old.ideas.find((i) => i.id === id)).filter((i): i is Idea => !!i),
              ...old.ideas.filter((i) => i.status === "done" || i.status === "dropped"),
            ],
          }
        : old
    );
    void call(IDEAS_PATH + "/reorder", "POST", { ids });
  };

  return (
    <section className="yl-ideas" id="ideas-section" aria-labelledby="ideas-title" data-auto={on ? "on" : "off"}>
      <div className="yl-head">
        <Icon name="idea" size={14} />
        <h2 className="yl-title" id="ideas-title">
          Ideas
        </h2>
        {n > 0 && (
          <span className="yl-n" id="ideas-total">
            {n}
          </span>
        )}
        <span className="yl-grow" />
        <IdeasAutoSwitch id="ideas-auto" />
      </div>
      <div className="yl-hint" id="ideas-status" aria-live="polite">
        <Icon name="idea" size={14} />
        <span className="yl-hint-text">
          {isLoading ? (
            "Loading…"
          ) : on ? (
            <>
              {autoLine(data)} They are listed in Routes › Running by itself.{" "}
              <button type="button" className="linklike yl-rule-tog" id="ideas-rule-tog" aria-expanded={ruleOpen} onClick={() => setRuleOpen((v) => !v)}>
                {ruleOpen ? "Done" : "Change…"}
              </button>
              {hold && <span className="yl-hold">{hold}</span>}
            </>
          ) : (
            <>
              <b>{WAIT_LINE}</b> {WAIT_TAIL}
            </>
          )}
        </span>
      </div>
      {on && ruleOpen && <IdeasRuleFields />}
      {error && <p className="error">{(error as Error).message}</p>}
      <IdeaAddBox />
      <ul className="yl-rows" id="ideas-list" aria-label="Ideas">
        {started.map((idea) => (
          <StartedRow key={idea.id} idea={idea} />
        ))}
        {waiting.map((idea, i) => (
          <WaitingRow
            key={idea.id}
            idea={idea}
            waitingIds={waitingIds}
            place={placeWords(i, data)}
            routeName={routeWords(idea.route, plans)}
            onReorder={reorder}
            onSchedule={() => setScheduling(idea)}
          />
        ))}
      </ul>
      {!isLoading && !error && !waiting.length && !started.length && (
        <p className="yl-empty muted" id="ideas-empty">
          No ideas yet. Type one above: anything you would like built some day.
        </p>
      )}
      {finished.length > 0 && (
        <div className="yl-done">
          <button type="button" className={btnClass("ghost", "sm") + " yl-done-tog"} id="ideas-done-tog" aria-expanded={doneOpen} onClick={() => setDoneOpen((v) => !v)}>
            Done · {finished.length} <Icon name={doneOpen ? "chev-u" : "chev-d"} size={12} />
          </button>
          {doneOpen && (
            <ul className="yl-rows" aria-label="Done ideas">
              {finished.map((idea) => (
                <DoneRow key={idea.id} idea={idea} />
              ))}
            </ul>
          )}
        </div>
      )}
      {scheduling && <ScheduleIdeaDialog idea={scheduling} onClose={() => setScheduling(null)} />}
    </section>
  );
}

/** "An idea for later…": Enter adds it; Shift+Enter is a new line; a paste of
 * several lines asks inline (the desktop app has no window.confirm). */
function IdeaAddBox() {
  const [text, setText] = useState("");
  const [split, setSplit] = useState<{ text: string; n: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLTextAreaElement | null>(null);

  const add = async (texts: string[]) => {
    const clean = texts.map((t) => t.trim()).filter(Boolean);
    if (!clean.length || busy) return;
    setBusy(true);
    const r = await call<{ ideas: Idea[] }>(IDEAS_PATH, "POST", clean.length === 1 ? { text: clean[0] } : { texts: clean });
    setBusy(false);
    if (r) {
      setText("");
      setSplit(null);
      ref.current?.focus();
    }
  };

  return (
    <div className="yl-add">
      <textarea
        ref={ref}
        id="ideas-input"
        className="yl-add-input"
        rows={1}
        value={text}
        placeholder="An idea for later…"
        aria-label="New idea (Enter adds it, Shift+Enter for a new line)"
        onChange={(e) => setText(e.target.value)}
        onPaste={(e) => {
          const pasted = e.clipboardData.getData("text");
          const n = pasteSplitCount(pasted);
          if (!n || text.trim()) return; // one line, or pasting into a draft: as typed
          e.preventDefault();
          setText(pasted);
          setSplit({ text: pasted, n });
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            if (split && split.text === text) void add(splitPaste(text));
            else void add([text]);
          }
        }}
      />
      {split && split.text === text && (
        <div className="yl-split-ask" role="group" aria-label="Pasted several lines">
          <span>{splitQuestion(split.n)}</span>
          <button type="button" className={btnClass("primary", "sm")} disabled={busy} onClick={() => void add(splitPaste(text))}>
            Add {split.n} ideas
          </button>
          <button type="button" className={btnClass("ghost", "sm")} disabled={busy} onClick={() => void add([text])}>
            Keep as one
          </button>
        </div>
      )}
    </div>
  );
}

/** Start now, on its route or on `route` for this start only. */
async function startIdea(idea: Idea, route?: string) {
  const r = await call<{ session: string }>(ideaPath(idea.id) + "/start", "POST", route === undefined ? undefined : { route });
  if (r?.session) toast("Started " + displayName(r.session), { action: { label: "Open it", onClick: () => selectSession(r.session) } });
}

/** The idea's route chip: the route it starts on; a pick saves it. */
function IdeaRouteChip({ idea, name }: { idea: Idea; name: string }) {
  const plans = useFlightPlans().data;
  const kinds = useFlightKinds().data;
  const m = useMenuTrigger();
  return (
    <>
      <button {...m.triggerProps} type="button" className={chipClass({ outline: true }) + " yl-route-chip"} title="The route this idea starts on">
        <Icon name="route" size={12} />
        <span className="ui-chip-label">{name}</span>
      </button>
      {m.open && (
        <Menu
          {...m.menuProps}
          label={"Route for " + idea.text}
          head={{ title: "Starts on", sub: "The route this idea takes when it starts." }}
          entries={routeRows(routePickerItems(plans, kinds), idea.route || "", (id) => void call(ideaPath(idea.id), "PATCH", { route: id }))}
          align="start"
        />
      )}
    </>
  );
}

/** Start ▾ on a waiting idea. */
function StartSplit({ idea, routeName, onSchedule }: { idea: Idea; routeName: string; onSchedule(): void }) {
  const plans = useFlightPlans().data;
  const kinds = useFlightKinds().data;
  const m = useMenuTrigger();
  const [busy, setBusy] = useState(false);
  const go = async (route?: string) => {
    if (busy) return;
    setBusy(true);
    await startIdea(idea, route);
    setBusy(false);
  };
  return (
    <span className="yl-split">
      <button type="button" className={btnClass("secondary", "sm") + " yl-start"} disabled={busy} title={"Start it now on " + routeName} onClick={() => void go()}>
        Start
      </button>
      <button {...m.triggerProps} type="button" className={btnClass("secondary", "sm") + " yl-start-more"} disabled={busy} aria-label={"More ways to start " + idea.text} title="Another route · Schedule it… · Delete">
        <Icon name="chev-d" size={12} />
      </button>
      {m.open && (
        <Menu
          {...m.menuProps}
          label={"Start " + idea.text}
          entries={startEntries({
            items: routePickerItems(plans, kinds),
            route: idea.route || "",
            routeName,
            start: (id) => void go(id),
            schedule: onSchedule,
            remove: () => void call(ideaPath(idea.id), "DELETE"),
          })}
          align="end"
        />
      )}
    </span>
  );
}

function WaitingRow({
  idea,
  waitingIds,
  place,
  routeName,
  onReorder,
  onSchedule,
}: {
  idea: Idea;
  waitingIds: string[];
  place: string;
  routeName: string;
  onReorder(ids: string[]): void;
  onSchedule(): void;
}) {
  const [over, setOver] = useState(false);
  return (
    <li
      className={"yl-row yl-idea idea-waiting" + (over ? " is-over" : "")}
      data-id={idea.id}
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData("text/x-idea", idea.id);
        e.dataTransfer.effectAllowed = "move";
      }}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes("text/x-idea")) return;
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        setOver(false);
        const id = e.dataTransfer.getData("text/x-idea");
        if (id) onReorder(dropId(waitingIds, id, idea.id));
      }}
    >
      <button
        type="button"
        className="yl-grip"
        aria-label={"Move " + idea.text + ": drag it, or press ↑ or ↓"}
        title="Drag to reorder (or ↑ ↓)"
        onKeyDown={(e) => {
          if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
          e.preventDefault();
          onReorder(moveId(waitingIds, idea.id, e.key === "ArrowUp" ? -1 : 1));
        }}
      >
        <Icon name="grip" size={14} />
      </button>
      <span className="yl-main">
        <span className="yl-text">{idea.text}</span>
        <span className="yl-meta">
          <span>{metaWords(idea)}</span>
          <IdeaRouteChip idea={idea} name={routeName} />
          {place && <span className="yl-place">{place}</span>}
        </span>
        {idea.note && <span className="yl-note">{idea.note}</span>}
      </span>
      <span className="yl-acts">
        <StartSplit idea={idea} routeName={routeName} onSchedule={onSchedule} />
      </span>
    </li>
  );
}

/** A row's ⋯ with Delete (a started or done idea; its session is not touched). */
function RowMore({ idea }: { idea: Idea }) {
  const m = useMenuTrigger();
  return (
    <>
      <button {...m.triggerProps} type="button" className={btnClass("ghost", "sm") + " yl-more"} aria-label={"More for " + idea.text} title="More">
        <Icon name="more" size={14} />
      </button>
      {m.open && (
        <Menu
          {...m.menuProps}
          label={"More for " + idea.text}
          entries={[{ id: "delete", label: "Delete", icon: "trash", danger: true, detail: idea.session ? "its session stays" : undefined, onSelect: () => void call(ideaPath(idea.id), "DELETE") }]}
          align="end"
        />
      )}
    </>
  );
}

function StartedRow({ idea }: { idea: Idea }) {
  const chip = statusChip(idea, displayName);
  return (
    <li className="yl-row yl-idea idea-started" data-id={idea.id}>
      <span className="yl-grip is-still" aria-hidden="true" />
      <span className="yl-main">
        <span className="yl-text">{idea.text}</span>
        <span className="yl-meta">
          <span>{metaWords(idea)}</span>
          {chip.kind === "running" && idea.session_open ? (
            <button type="button" className="linklike yl-running" title="Open this session" onClick={() => selectSession(idea.session)}>
              {chip.label}
            </button>
          ) : (
            <span className="yl-running">{chip.label}</span>
          )}
        </span>
      </span>
      <span className="yl-acts">
        <RowMore idea={idea} />
      </span>
    </li>
  );
}

function DoneRow({ idea }: { idea: Idea }) {
  const chip = statusChip(idea, displayName);
  return (
    <li className={"yl-row yl-idea idea-" + idea.status} data-id={idea.id}>
      <span className="yl-grip is-still" aria-hidden="true" />
      <span className="yl-main">
        <span className="yl-text">{idea.text}</span>
        <span className="yl-meta">
          <span>{metaWords(idea)}</span>
          <span>{chip.label}</span>
        </span>
      </span>
      <span className="yl-acts">
        <button type="button" className={btnClass("ghost", "sm") + " idea-again"} title="Put it back in line" onClick={() => void call(ideaPath(idea.id), "PATCH", { status: "waiting" })}>
          Again
        </button>
        <RowMore idea={idea} />
      </span>
    </li>
  );
}

// ---- Schedule it… ------------------------------------------------------------------

/** The project chips: the idea's own folder first, then recent ones (one
 * per path, at most six). */
function projectChips(own: string, suggestions: readonly RepoSuggestion[]): { id: string; label: string; detail: string }[] {
  const out: { id: string; label: string; detail: string }[] = [];
  const seen = new Set<string>();
  const add = (path: string, name?: string) => {
    if (!path || seen.has(path) || out.length >= 6) return;
    seen.add(path);
    out.push({ id: path, label: name || folderName(path) || path, detail: path });
  };
  add(own);
  for (const s of suggestions) add(s.path, s.name);
  return out;
}

/** Schedule it…: the idea runs once at the time you pick; it moves to
 * Incoming › Scheduled (a schedule with a one-off, POST /api/templates) and
 * leaves Ideas. */
function ScheduleIdeaDialog({ idea, onClose }: { idea: Idea; onClose(): void }) {
  const start = defaultWhen();
  const [date, setDate] = useState(start.date);
  const [time, setTime] = useState(start.time);
  const [folder, setFolder] = useState(idea.repo || "");
  const [busy, setBusy] = useState(false);
  const { data: suggest } = useQuery({
    queryKey: ["repos", "suggest"],
    queryFn: () => api<{ suggestions?: RepoSuggestion[] }>("/api/repos/suggest"),
    staleTime: 60_000,
  });
  const chips = projectChips(idea.repo, suggest?.suggestions || []);
  const once = onceOf(date, time);
  const problem = whenProblem(once) || (folder ? "" : "Pick a project for it to run in");
  const save = async () => {
    if (problem || busy) return;
    setBusy(true);
    try {
      await api("/api/templates", { json: scheduleBody(idea, folder, once, laneOfRoute(idea.route)) });
    } catch (err) {
      setBusy(false);
      errorPop("Couldn't schedule it", errMsg(err));
      return;
    }
    // It moved: Scheduled holds it now.
    await call(ideaPath(idea.id), "DELETE");
    onClose();
    toast("Scheduled for " + whenWords(once) + ". It is in Incoming › Scheduled.", {
      action: { label: "Open Scheduled", onClick: () => openIncoming("scheduled") },
    });
  };
  return (
    <Dialog
      size="S"
      title="Schedule this idea"
      purpose="It starts once, at the time you pick, and moves to Incoming › Scheduled."
      onCancel={onClose}
      verb={{ label: busy ? "Scheduling…" : "Schedule", onRun: () => void save(), disabled: !!problem || busy }}
    >
      <p className="yl-sched-text">{idea.text}</p>
      <div className="yl-sched-when">
        <Field type="date" label="Day" value={date} onChange={setDate} />
        <Field type="time" label="At" value={time} onChange={setTime} />
      </div>
      <ChipPicker label="Project" chips={chips} value={folder || null} onChange={setFolder} />
      {problem && <p className="yl-sched-problem muted">{problem}</p>}
    </Dialog>
  );
}

// ---- Routes › Running by itself ----------------------------------------------------

/** Ideas' row under Running by itself › Starts by itself, while the switch
 * is on. Stop turns the switch off; nothing else is touched. */
export function IdeasRunningRow() {
  const { data } = useIdeas();
  const row = runningRow(data);
  if (!row) return null;
  return (
    <div className="rl-group yl-starts" data-group="starts">
      <h2 className="rp-group">
        Starts by itself <span className="rp-count">1</span>
      </h2>
      <ul className="rl-rows">
        <li className="rl-row yl-starts-row" id="ideas-running-row">
          <Icon name="idea" size={14} />
          <span className="yl-starts-name">{row.name}</span>
          <span className="yl-starts-what">{row.what}</span>
          <button type="button" className={btnClass("secondary", "sm") + " yl-starts-open"} onClick={openIdeas}>
            Open
          </button>
          <button
            type="button"
            className={btnClass("secondary", "sm") + " yl-starts-stop"}
            id="ideas-running-stop"
            title="Turn off Start ideas by themselves: ideas wait in Your list until you start one"
            onClick={() => void putSettings({ auto: false }).then((s) => s && toast("Ideas wait in Your list now"))}
          >
            Stop
          </button>
        </li>
      </ul>
    </div>
  );
}
