/** One project's page (w200): the place you come back to. Arriving, two
 * lines say where it stands (THE MEASURE): what it is doing now, and what
 * finished since you last looked. Top to bottom:
 *
 *   1. its name, "needs you: N", ⋯ (rename, reports to, merge, a ticket, a
 *      finish line, the resume command, not a project); one line under it:
 *      the last change, who it reports to, what it is tied to (PRs, tickets)
 *   2. Now, ending in the page's one filled button ("Open billing-export");
 *      what moves meanwhile; Since you last looked; the steps
 *   3. Needs you: its cards answered in place (./CardInPlace)
 *   4. its sessions: a press goes to one; ⋯ moves it or splits it off
 *   5. what is left before it is done (and its finish line when it has one)
 *   6. History, folded
 *
 * Every word is the server's (core.project_rows): the same row the list,
 * Home and the phone show. Nothing is asked first; every change is a menu
 * entry, afterwards. */

import { Picker } from "../ui/Picker";
import { useEffect, useState } from "react";
import { Icon, type IconName } from "../../icons";
import { btnClass } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { toast } from "../../lib/toast";
import { openReports } from "../reports/address";
import { openProjects, openTell } from "./address";
import { FinishLine } from "./FinishLine";
import { LimitLine } from "./Limit";
import { openFact } from "./openFact";
import { andList, nowWord } from "./projectWords";
import { CardInPlace } from "./CardInPlace";
import { STATES, type StateId } from "../../words";
import { Steps, StateMark } from "./ProjectsList";
import { copyText } from "../../lib/clipboard";
import {
  addTicket,
  errorWords,
  markLooked,
  mergeProject,
  moveSession,
  notAProject,
  renameProject,
  setReportsTo,
  splitOut,
  type Delivered,
  type ListRow,
  type ProjectPage,
  type Row,
  type WorkRow,
} from "./projectsApi";

type Other = Pick<ListRow, "id" | "name">;

/** The row, from the page (an older server's page has none: the few words
 * it had stand in). */
export function rowOf(page: ProjectPage): Row {
  if (page.row) return page.row;
  return {
    id: page.id,
    name: page.name,
    hash: "#projects/" + page.id,
    kept: page.kept !== false,
    sessions: page.work.length,
    status: page.state?.label || "",
    steps: [],
    step: "",
    needs_you: 0,
    needs_you_hash: "",
    cards: [],
    reports_to: page.people.map((p) => p.name),
    touched_at: page.touched_at,
    touched_words: page.touched_words || "",
    group: "idle",
    done_at: 0,
    folded: false,
    live: true,
    now: { text: page.now?.text || "", kind: "idle" },
    since: { since_at: 0, since_words: "", text: "", count: 0, items: [] },
  };
}

/** Open a session's tile by lineage id (the grid; Projects is its own view). */
function openSessionOf(lineage_id: string, work: readonly WorkRow[]) {
  openFact({ id: "", kind: "session", text: "", at: 0, age_s: 0, device: null, open: { session: lineage_id } }, work);
}

// ---- 1. the head -------------------------------------------------------------------

function InlineForm({ label, start, button, onSave, onDone }: { label: string; start: string; button: string; onSave(v: string): Promise<void>; onDone(): void }) {
  const [v, setV] = useState(start);
  return (
    <form
      className="pj-rename"
      onSubmit={(e) => {
        e.preventDefault();
        const t = v.trim();
        if (t === start.trim()) return onDone();
        void onSave(t).then(onDone, (err) => toast(errorWords(err, "Couldn't save it."), { error: true }));
      }}>
      <input
        className="ui-field-input pj-rename-input"
        aria-label={label}
        placeholder={label}
        value={v}
        autoFocus
        onChange={(e) => setV(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            onDone();
          }
        }}
      />
      <button type="submit" className={btnClass("primary", "sm")}>
        {button}
      </button>
      <button type="button" className={btnClass("ghost", "sm")} onClick={onDone}>
        Cancel
      </button>
    </form>
  );
}

function MergeForm({ page, projects, onDone }: { page: ProjectPage; projects: readonly Other[]; onDone(): void }) {
  const others = projects.filter((p) => p.id !== page.id);
  const [to, setTo] = useState(others[0]?.id || "");
  if (!others.length) {
    return (
      <p className="pj-quiet pj-form">
        There is no other project to merge it into.{" "}
        <button type="button" className={btnClass("ghost", "sm")} onClick={onDone}>
          Close
        </button>
      </p>
    );
  }
  const go = async () => {
    const target = others.find((p) => p.id === to);
    if (!target) return;
    try {
      const p = await mergeProject(page.id, target.id);
      toast(`Merged ${page.name} into ${target.name}.`);
      openProjects({ id: p.id });
    } catch (e) {
      toast(errorWords(e, "Couldn't merge them."), { error: true });
    }
  };
  return (
    <form
      className="pj-rename pj-form"
      onSubmit={(e) => {
        e.preventDefault();
        void go();
      }}>
      <span className="pj-quiet">Merge {page.name} into</span>
      <Picker
        id="pj-merge-to"
        label="Project"
        value={to}
        onChange={setTo}
        items={others.map((p) => ({ id: p.id, label: p.name }))}
      />
      <button type="submit" className={btnClass("primary", "sm")}>
        Merge
      </button>
      <button type="button" className={btnClass("ghost", "sm")} onClick={onDone}>
        Cancel
      </button>
    </form>
  );
}

type Form = "" | "rename" | "reports" | "merge" | "finish" | "limit" | "ticket";

function MoreMenu({ page, row, onForm }: { page: ProjectPage; row: Row; onForm(f: Form): void }) {
  const m = useMenuTrigger();
  const tellWho = row.reports_to[0] || "";
  const entries: MenuEntry[] = [
    { id: "rename", label: "Rename", icon: "edit", onSelect: () => onForm("rename") },
    { id: "reports", label: row.reports_to.length ? "Change who it reports to" : "Reports to…", icon: "account", onSelect: () => onForm("reports") },
    { id: "merge", label: "Merge into…", icon: "merge", onSelect: () => onForm("merge") },
    { id: "ticket", label: "Add a ticket…", icon: "stop-ticket", onSelect: () => onForm("ticket") },
    ...(page.statements.length ? [] : [{ id: "finish", label: "Add a finish line", icon: "check" as IconName, onSelect: () => onForm("finish") }]),
    ...(page.limit ? [{ id: "limit", label: "How far it goes by itself", icon: "route" as IconName, onSelect: () => onForm("limit") }] : []),
    ...(tellWho ? [{ id: "tell", label: `Tell ${tellWho} what changed`, icon: "send" as IconName, onSelect: () => openTell(tellWho) }] : []),
    ...(page.go?.resume
      ? [
          {
            id: "resume",
            label: "Copy resume command",
            icon: "copy" as IconName,
            detail: page.go.title,
            onSelect: () => void copyText(page.go!.resume!).then((ok) => toast(ok ? "Resume command copied" : "Couldn't copy")),
          },
        ]
      : []),
    { id: "numbers", label: "Numbers", icon: "queue", detail: "merged, sent back, time", onSelect: () => openReports() },
    { kind: "group" },
    {
      id: "not",
      label: "Not a project",
      icon: "x",
      danger: true,
      sub: "Its sessions stay; it is not shown here again.",
      onSelect: () =>
        void notAProject(page.id).then(
          () => {
            toast(`${page.name} is not shown as a project any more.`);
            openProjects({ id: "" });
          },
          (e) => toast(errorWords(e, "Couldn't do that."), { error: true })
        ),
    },
  ];
  return (
    <>
      <button type="button" className={btnClass("ghost", "sm") + " pj-more"} aria-label={"More for " + page.name} {...m.triggerProps}>
        <Icon name="more" size={14} />
      </button>
      {m.open && <Menu {...m.menuProps} label={page.name} entries={entries} />}
    </>
  );
}

export function TiedTo({ page }: { page: ProjectPage }) {
  const t = page.tied_to;
  const prs = t?.prs || [];
  const tickets = t?.tickets || [];
  if (!prs.length && !tickets.length) return null;
  return (
    <span className="pj-tied">
      {prs.map((p) => (
        <a key={p.url} className="pj-link" href={p.url} target="_blank" rel="noopener noreferrer">
          <Icon name="pr" size={12} />
          {p.number ? `PR #${p.number}` : "pull request"}
          {p.merged ? " (merged)" : ""}
        </a>
      ))}
      {tickets.map((k) => {
        const words = (
          <>
            <Icon name={k.done ? "check" : "stop-ticket"} size={12} />
            {k.name && k.name !== k.id ? `${k.id.toUpperCase()} ${k.name}` : k.id.toUpperCase()}
          </>
        );
        return k.url ? (
          <a key={k.id} className={"pj-link" + (k.done ? " is-done" : "")} href={k.url} target="_blank" rel="noopener noreferrer">
            {words}
          </a>
        ) : (
          <span key={k.id} className={"pj-link" + (k.done ? " is-done" : "")}>
            {words}
          </span>
        );
      })}
    </span>
  );
}

function Head({ page, row, projects, needs }: { page: ProjectPage; row: Row; projects: readonly Other[]; needs: number }) {
  const [form, setForm] = useState<Form>("");
  const done = () => setForm("");
  return (
    <>
      <header className="pj-page-head">
        <StateMark needs={needs} />
        <h1 className="pj-page-title" onDoubleClick={() => setForm("rename")}>
          {page.name}
        </h1>
        {needs > 0 && <span className="pj-needs-n">needs you: {needs}</span>}
        <span className="pj-grow" />
        <span className="pj-head-acts">
          <MoreMenu page={page} row={row} onForm={setForm} />
        </span>
      </header>
      {/* One line: when it last changed, who it reports to, and what it is
          tied to (its pull requests, tickets). Its sessions are counted
          once, on their own heading. */}
      <p className="pj-page-meta">
        {row.touched_words && <span className="pj-quiet">last change {row.touched_words}</span>}
        {row.reports_to.length > 0 && <span className="pj-quiet">reports to {andList(row.reports_to)}</span>}
        <TiedTo page={page} />
      </p>
      {form === "ticket" && (
        <InlineForm label="The ticket's id, like SC-123" start="" button="Add" onSave={(v) => (v ? addTicket(page.id, v).then(() => undefined) : Promise.resolve())} onDone={done} />
      )}
      {form === "rename" && <InlineForm label="The project's name" start={page.name} button="Rename" onSave={(v) => renameProject(page.id, v).then(() => undefined)} onDone={done} />}
      {form === "reports" && (
        <InlineForm
          label="Reports to (names, with commas)"
          start={row.reports_to.join(", ")}
          button="Save"
          onSave={(v) =>
            setReportsTo(
              page.id,
              v
                .split(",")
                .map((x) => x.trim())
                .filter(Boolean)
            ).then(() => undefined)
          }
          onDone={done}
        />
      )}
      {form === "merge" && <MergeForm page={page} projects={projects} onDone={done} />}
      {form === "limit" && <LimitLine page={page} />}
      {form === "finish" && <FinishLine page={page} editing onEditing={(on) => !on && done()} />}
    </>
  );
}

// ---- 2. now · since you last looked --------------------------------------------------

function DeliveredList({ items }: { items: readonly Delivered[] }) {
  if (!items.length) return null;
  return (
    <ul className="pj-delivered">
      {items.map((d, i) => (
        <li key={i}>
          {d.link ? (
            <a className="pj-link" href={d.link} target="_blank" rel="noopener noreferrer">
              {d.text}
            </a>
          ) : (
            <span>{d.text}</span>
          )}
          {d.age_words && <span className="pj-quiet"> · {d.age_words}</span>}
        </li>
      ))}
    </ul>
  );
}

/** The two lines on arrival (THE MEASURE): the person's move, or what
 * moves, with the one filled button at its end ("Open billing-export");
 * then what changed since they last looked; then the steps. */
export function Arrival({ row, go, work = [] }: { row: Row; go?: ProjectPage["go"]; work?: readonly WorkRow[] }) {
  // With cards the line is their count ("3 things need you"): the first
  // card, open right under it, says what it is, so it is said once.
  const n = row.cards.length;
  const word = n ? "" : nowWord(row.now.kind) || "Now";
  const text = n ? (n === 1 ? "1 thing needs you" : `${n} things need you`) : row.now.text || row.status;
  return (
    <section className="pj-arrive" aria-label="Where it stands">
      <p className={"pj-now is-" + row.now.kind}>
        {word && <span className="pj-now-word">{word}</span>}
        <span className="pj-now-text">{text}</span>
        {go && (
          <button type="button" className={btnClass("primary", "sm") + " pj-go"} id="pj-go" onClick={() => openSessionOf(go.lineage_id, work)}>
            Open {go.title}
            <Icon name="chev-r" size={12} />
          </button>
        )}
      </p>
      {row.now.moving && <p className="pj-moving">{row.now.moving}</p>}
      <p className="pj-since">
        <span className="pj-quiet">{row.since.text}</span>
      </p>
      <p className="pj-status">
        <Steps steps={row.steps} />
      </p>
    </section>
  );
}

// ---- 3. needs you ----------------------------------------------------------------------------

/** Its Needs you cards, answered in place (./CardInPlace): one a session,
 * the first one's button the only filled one. */
function NeedsYouCards({ row }: { row: Row }) {
  if (!row.cards.length) return null;
  const seen = new Set<string>();
  const cards = row.cards.filter((c) => {
    const k = c.title || c.id;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
  return (
    <section className="pj-section" aria-labelledby="pj-wait-h">
      <div className="pj-section-head">
        <h2 id="pj-wait-h">Needs you</h2>
        <span className="pj-quiet">{row.cards.length}</span>
      </div>
      <ul className="pj-cards">
        {cards.map((c, i) => (
          <li key={c.id || c.hash}>
            <CardInPlace card={c} first={i === 0} />
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---- 4. its sessions -----------------------------------------------------------------------

/** A session's mark: the same marks the sessions list uses (words STATES). */
const STATE_OF: Record<string, StateId> = {
  working: "working",
  running: "working",
  asks: "asks",
  waiting: "asks",
  paused: "paused",
  failed: "failed",
  offline: "offline",
  gone: "offline",
  closed: "idle",
  landed: "landed",
  done: "landed",
  idle: "idle",
};

function SessionMenu({ page, row, projects }: { page: ProjectPage; row: WorkRow; projects: readonly Other[] }) {
  const m = useMenuTrigger();
  const name = row.title || "this session";
  const move = async (to: Other | null) => {
    try {
      await moveSession(page.id, row.lineage_id, to ? to.id : null);
      toast(to ? `Moved ${name} to ${to.name}.` : `${name} is no longer in ${page.name}.`);
    } catch (e) {
      toast(errorWords(e, "Couldn't move it."), { error: true });
    }
  };
  const split = async () => {
    try {
      const p = await splitOut(page.id, row.lineage_id);
      toast(`${name} is a project of its own now.`, { link: { label: "Open it", onClick: () => openProjects({ id: p.id }) } });
    } catch (e) {
      toast(errorWords(e, "Couldn't split it off."), { error: true });
    }
  };
  const others = projects.filter((p) => p.id !== page.id);
  const entries: MenuEntry[] = [
    ...(page.work.length > 1 ? [{ id: "split", label: "Make it a project of its own", onSelect: () => void split() }] : []),
    ...others.map((p) => ({ id: p.id, label: "Move to " + p.name, onSelect: () => void move(p) })),
    ...(others.length ? [{ kind: "group" as const }] : []),
    { id: "out", label: "Out of this project", onSelect: () => void move(null) },
  ];
  return (
    <>
      <button type="button" className={btnClass("quiet", "sm")} {...m.triggerProps} aria-label={"Move " + name + "…"}>
        <Icon name="more" size={12} />
      </button>
      {m.open && <Menu {...m.menuProps} label={name} entries={entries} />}
    </>
  );
}

function Sessions({ page, projects }: { page: ProjectPage; projects: readonly Other[] }) {
  if (!page.work.length) {
    return (
      <section className="pj-section" aria-labelledby="pj-work-h">
        <div className="pj-section-head">
          <h2 id="pj-work-h">Sessions</h2>
        </div>
        <p className="pj-quiet">No session is open in it now.</p>
      </section>
    );
  }
  return (
    <section className="pj-section" aria-labelledby="pj-work-h">
      <div className="pj-section-head">
        <h2 id="pj-work-h">Sessions</h2>
        <span className="pj-quiet">{page.work.length}</span>
      </div>
      {/* Pressing a row goes to that session (its name's button stretches
          over the row); the ⋯ keeps the rest. */}
      <ul className="pj-work">
        {page.work.map((r) => (
          <li key={r.lineage_id} className={"pj-work-row" + (r.title ? " is-open" : "")} data-session={r.lineage_id}>
            <Icon name={STATES[STATE_OF[r.state_icon] || "idle"].icon as IconName} size={16} />
            {r.title ? (
              <button type="button" className="pj-work-title pj-work-open" onClick={() => openSessionOf(r.lineage_id, page.work)}>
                {r.title}
              </button>
            ) : (
              <span className="pj-work-title pj-quiet">a session no computer lists now</span>
            )}
            <span className="pj-work-line">{r.line}</span>
            <span className="pj-quiet pj-work-device">{r.device ? "on " + r.device : ""}</span>
            <span className="pj-work-acts">
              <SessionMenu page={page} row={r} projects={projects} />
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---- 5. what is left --------------------------------------------------------------------------

function Left({ page }: { page: ProjectPage }) {
  const left = page.left || [];
  const held = (page.limit?.held?.length || 0) + (page.limit?.alone?.length || 0) > 0;
  if (!left.length && !page.statements.length && !held) return null;
  return (
    <section className="pj-section" aria-labelledby="pj-left-h">
      <div className="pj-section-head">
        <h2 id="pj-left-h">Left before it is done</h2>
      </div>
      {left.length > 0 ? (
        <ul className="pj-left">
          {left.map((t, i) => (
            <li key={i}>{t}</li>
          ))}
        </ul>
      ) : (
        <p className="pj-quiet">Nothing: it is done.</p>
      )}
      {page.statements.length > 0 && <FinishLine page={page} onEditing={() => undefined} />}
      {held && <LimitLine page={page} />}
    </section>
  );
}

// ---- 6. history -------------------------------------------------------------------------------

function History({ page }: { page: ProjectPage }) {
  const [open, setOpen] = useState(false);
  const items = page.history || [];
  if (!items.length && !page.decisions.length) return null;
  return (
    <section className="pj-section pj-history" aria-label="History">
      <button type="button" className={btnClass("quiet", "sm") + " pj-fold-head"} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? "chev-d" : "chev-r"} size={12} />
        History · {items.length + page.decisions.length}
      </button>
      {open && (
        <>
          <DeliveredList items={items} />
          {page.decisions.length > 0 && (
            <ul className="pj-decisions">
              {page.decisions.map((d, i) => (
                <li key={d.id || i}>
                  {d.asked && <span className="pj-quiet">{d.asked} </span>}
                  {d.said || d.text}
                  {d.at_words && <span className="pj-quiet"> · {d.at_words}</span>}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

// ---- the page ------------------------------------------------------------------------------

export function ProjectView({ page, projects }: { page: ProjectPage; projects: readonly Other[] }) {
  const row = rowOf(page);
  const n = row.needs_you;
  // "Since you last looked" counts from when the person leaves the page:
  // what they read here stays on screen while they are on it.
  useEffect(() => () => markLooked(page.id), [page.id]);
  return (
    <article className="pj-page" data-project={page.id} data-group={row.group} aria-label={page.name}>
      <Head page={page} row={row} projects={projects} needs={n} />
      <Arrival row={row} go={page.go} work={page.work} />
      <NeedsYouCards row={row} />
      <Sessions page={page} projects={projects} />
      <Left page={page} />
      <History page={page} />
    </article>
  );
}
