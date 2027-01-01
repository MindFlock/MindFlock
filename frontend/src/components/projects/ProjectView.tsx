/** One project's page (PROJECTS-DESIGN §3), top to bottom:
 *
 *   1. name, state word, last touched, who it is for · Tell … · ⋯
 *   2. the lede: three sentences to read out loud, each opening its evidence,
 *      then when it will be done (the estimate with its basis)
 *   2½. how far it goes by itself (./Limit), one line
 *   3. three boxes: In the way (whose move, the answer right there, and what
 *      happens if you don't answer) · Happening now · Next
 *   4. the finish line with its proof (./FinishLine)
 *   5. who waits for it
 *   6. what was decided (when anything was)
 *   7. work in it, each row with Move…
 *
 * Everything is the server's words; what it does not know it says, in
 * italics (`unknown`), never a blank. */

import { useState } from "react";
import { Icon, type IconName } from "../../icons";
import { btnClass } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { toast } from "../../lib/toast";
import { copyText } from "../../lib/clipboard";
import { openReports } from "../reports/address";
import { openHash, openProjects, openTell } from "./address";
import { selectSession } from "../../lib/sessionActions";
import { useUi } from "../../state/store";
import { FinishLine } from "./FinishLine";
import { LimitLine } from "./Limit";
import { openFact, opens } from "./openFact";
import { deleteWithUndo } from "./pendingDelete";
import { andList, stateLabel, toneOf, touchedWords, ifNoAnswerWords } from "./projectWords";
import { errorWords, moveSession, renameProject, type ListRow, type Person, type ProjectPage, type WorkRow } from "./projectsApi";
import { StateMark } from "./ProjectsList";

// ---- 1. the head -------------------------------------------------------------------

function NameEdit({ page, onDone }: { page: ProjectPage; onDone(): void }) {
  const [name, setName] = useState(page.name);
  const save = async () => {
    const n = name.trim();
    if (!n || n === page.name) return onDone();
    try {
      await renameProject(page.id, n);
      onDone();
    } catch (e) {
      toast(errorWords(e, "Couldn't rename it."), { error: true });
    }
  };
  return (
    <form
      className="pj-rename"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}>
      <input
        className="ui-field-input pj-rename-input"
        aria-label="The project's name"
        value={name}
        autoFocus
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            onDone();
          }
        }}
      />
      <button type="submit" className={btnClass("primary", "sm")}>
        Rename
      </button>
      <button type="button" className={btnClass("ghost", "sm")} onClick={onDone}>
        Cancel
      </button>
    </form>
  );
}

function MoreMenu({ page, onRename }: { page: ProjectPage; onRename(): void }) {
  const m = useMenuTrigger();
  const entries: MenuEntry[] = [
    { id: "rename", label: "Rename", icon: "edit", onSelect: onRename },
    { id: "numbers", label: "Numbers", icon: "queue", detail: "merged, sent back, time", onSelect: () => openReports() },
    { id: "delete", label: "Delete project", icon: "trash", danger: true, sub: "Its sessions stay; only the project goes.", onSelect: () => {
      deleteWithUndo(page.id, page.name);
      openProjects({ id: "" });
    } },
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

/** The person Tell opens for: the first who cares about something that
 * changed, else the first named. */
function tellTarget(people: readonly Person[]): string {
  return people[0]?.name || "";
}

function Head({ page }: { page: ProjectPage }) {
  const [renaming, setRenaming] = useState(false);
  const who = page.people.map((p) => p.name);
  const target = tellTarget(page.people);
  const touched = touchedWords(page);
  return (
    <header className="pj-page-head">
      {renaming ? (
        <NameEdit page={page} onDone={() => setRenaming(false)} />
      ) : (
        <h1 className="pj-page-title" onDoubleClick={() => setRenaming(true)}>
          {page.name}
        </h1>
      )}
      <span className={"pj-word is-" + toneOf(page.state.word)}>
        <StateMark word={page.state.word} />
        {stateLabel(page.state)}
      </span>
      <span className="pj-quiet pj-page-meta">
        {touched && <>last touched {touched}</>}
        {touched && " · "}
        {who.length ? <>for {andList(who)}</> : <em className="pj-unknown">nobody named as waiting for it</em>}
      </span>
      <span className="pj-grow" />
      <span className="pj-head-acts">
        <button type="button" className={btnClass("secondary", "sm")} id="pj-tell" onClick={() => openTell(target)}>
          <Icon name="send" size={12} />
          {target ? `Tell ${target}…` : "Tell someone…"}
        </button>
        <MoreMenu page={page} onRename={() => setRenaming(true)} />
      </span>
    </header>
  );
}

// ---- 2. the lede -------------------------------------------------------------------

function Lede({ page, onPropose }: { page: ProjectPage; onPropose?(): void }) {
  const l = page.lede;
  // No finish line yet: the lede says so, with the one press that sets it
  // (fault 13); the When line ("no finish line to measure against") goes.
  const none = !page.statements.length;
  const text = l.sentences.map((s) => s.text).join(" ");
  // Only what a reader needs from the foot: how old it is when a computer
  // is not answering ("as of 3 h ago (mac-mini is off)").
  const foot = (l.foot || "").split(" · ").find((p) => p.startsWith("as of")) || "";
  return (
    <div className="pj-lede-wrap">
      <p className="pj-lede">
        {l.sentences.map((s, i) =>
          opens(s.opens) ? (
            // A span, not a button: a sentence must wrap like the text it is.
            <span
              key={i}
              role="link"
              tabIndex={0}
              className="pj-sentence"
              onClick={() => openFact(s.opens, page.work)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  openFact(s.opens, page.work);
                }
              }}>
              {s.text}
            </span>
          ) : (
            <span key={i}>{s.text}</span>
          )
        ).flatMap((el, i) => (i ? [" ", el] : [el]))}
      </p>
      {page.estimate && !(none && page.estimate.kind === "no_finish") && (
        <p className={"pj-estimate is-" + page.estimate.kind}>
          <span className="pj-estimate-head">When:</span> <b>{page.estimate.short}</b>: {page.estimate.basis}.
        </p>
      )}
      <p className="pj-lede-foot pj-quiet">
        <span>{foot && foot[0].toUpperCase() + foot.slice(1) + "."}</span>
        {none && onPropose && (
          <button type="button" className={btnClass("primary", "sm")} id="pj-propose" onClick={onPropose}>
            Propose a finish line
          </button>
        )}
        <button type="button" className={btnClass("secondary", "sm")} onClick={() => void copyText(text).then((ok) => toast(ok ? "Copied." : "Couldn't copy: select the words instead."))}>
          <Icon name="copy" size={12} />
          Copy
        </button>
      </p>
      {page.unknown
        .filter((u) => !/^Nobody named|^No finish line/.test(u))
        .map((u) => (
          <p key={u} className="pj-unknown-line">
            <em className="pj-unknown">{u}.</em>
          </p>
        ))}
    </div>
  );
}

// ---- 3. the three boxes ----------------------------------------------------------------

/** The server's action for the box, when it sent a usable one. */
export function wayAct(w: ProjectPage["in_the_way"]): { label: string; hash: string; ship?: string } | null {
  const a = w.act;
  if (!a || typeof a.label !== "string" || typeof a.hash !== "string") return null;
  const label = a.label.trim();
  const ship = typeof a.ship === "string" && a.ship.trim() ? { ship: a.ship.trim() } : {};
  return label && a.hash.startsWith("#") ? { label, hash: a.hash, ...ship } : null;
}

/** The box's button: a session's work waiting to ship opens its diff, where
 * it ships (the top box's "ship X" does the same); else its address. */
function doAct(act: { hash: string; ship?: string }) {
  if (act.ship) {
    // Projects is a view of its own: the session's tile is on the grid.
    useUi.getState().setView("grid");
    selectSession(act.ship, { open: true });
    useUi.getState().openDiff(act.ship);
    return;
  }
  openHash(act.hash);
}

export function InTheWay({ page }: { page: ProjectPage }) {
  const w = page.in_the_way;
  const act = wayAct(w);
  const who = w.whose_move?.who;
  const head = who === "you" ? "In the way · your move" : who ? `In the way · ${who}’s move` : "In the way · nobody’s move";
  const reminder = who && who !== "you" ? w.whose_move.reminder || "" : "";
  return (
    <div className={"pj-box is-way" + (who === "you" ? " is-you" : "")}>
      <p className="pj-box-head">{head}</p>
      <p className="pj-box-text">{w.text || <em className="pj-unknown">Nothing is in the way that MindFlock knows of.</em>}</p>
      {w.card && (
        <>
          <p className="pj-quiet">{ifNoAnswerWords(w.card.if_no_answer)}</p>
          <button type="button" className={btnClass("primary", "sm")} onClick={() => openHash(w.card!.hash)}>
            Answer
          </button>
        </>
      )}
      {act && (
        // The box's primary; with an Answer beside it, the second choice.
        <button type="button" className={btnClass(w.card ? "secondary" : "primary", "sm")} id="pj-way-act" onClick={() => doAct(act)}>
          {act.label}
        </button>
      )}
      {reminder && (
        <button type="button" className={btnClass("secondary", "sm")} onClick={() => void copyText(reminder).then((ok) => toast(ok ? `Copied a reminder for ${who}.` : "Couldn't copy."))}>
          <Icon name="copy" size={12} />
          Copy a reminder
        </button>
      )}
    </div>
  );
}

function Boxes({ page }: { page: ProjectPage }) {
  return (
    <div className="pj-boxes">
      <InTheWay page={page} />
      <div className="pj-box">
        <p className="pj-box-head">Happening now</p>
        <p className="pj-box-text">{page.now.text || <em className="pj-unknown">Nothing is working on it right now.</em>}</p>
      </div>
      <div className="pj-box">
        <p className="pj-box-head">Next</p>
        <p className="pj-box-text">{page.next.text || <em className="pj-unknown">Not known yet.</em>}</p>
      </div>
    </div>
  );
}

// ---- 5. who waits for it -----------------------------------------------------------------

function People({ page }: { page: ProjectPage }) {
  return (
    <section className="pj-section" aria-labelledby="pj-people-h">
      <div className="pj-section-head">
        <h2 id="pj-people-h">Who waits for it</h2>
        <span className="pj-quiet">MindFlock never writes to them.</span>
      </div>
      {page.people.length ? (
        <ul className="pj-people">
          {page.people.map((p) => (
            <li key={p.name} className="pj-person">
              <span className="pj-avatar" aria-hidden="true">
                {p.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="pj-person-words">
                <b>{p.name}</b>
                {p.role && <span className="pj-quiet"> · {p.role}</span>}
                {p.from && <span className="pj-quiet"> · from {p.from === "you" ? "you" : "the " + p.from}</span>}
              </span>
              <span className="pj-quiet pj-person-told">{p.told_words ? `told ${p.told_words}` : p.told_at ? "told before" : "not told yet"}</span>
              <button type="button" className={btnClass("ghost", "sm")} onClick={() => openTell(p.name)}>
                What changed since you told {p.name}
                <Icon name="chev-r" size={12} />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p>
          <em className="pj-unknown">Nobody named as waiting for it.</em>{" "}
          <button type="button" className={btnClass("quiet", "sm")} onClick={() => openTell("")}>
            Tell someone…
          </button>
        </p>
      )}
    </section>
  );
}

// ---- 6. decisions --------------------------------------------------------------------------

function Decisions({ page }: { page: ProjectPage }) {
  if (!page.decisions.length) return null;
  return (
    <section className="pj-section" aria-labelledby="pj-dec-h">
      <div className="pj-section-head">
        <h2 id="pj-dec-h">What was decided</h2>
      </div>
      <ul className="pj-decisions">
        {page.decisions.map((d, i) => (
          <li key={d.id || i}>
            {d.asked && <p className="pj-quiet">{d.asked}</p>}
            <p>
              {d.said || d.text}
              <span className="pj-quiet">
                {" · "}
                {[d.by === "default" ? "nobody answered, so the default" : "you", d.at_words, d.statement ? `point ${d.statement.n}` : ""].filter(Boolean).join(" · ")}
              </span>
            </p>
            {d.why && <p className="pj-quiet">Why: {d.why}</p>}
            {d.others?.length ? <p className="pj-quiet">Also possible: {d.others.join("; ")}.</p> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---- 7. work in it ----------------------------------------------------------------------------

const ICON: Record<string, IconName> = {
  working: "st-working",
  asks: "st-asks",
  needs_input: "st-asks",
  review: "st-review",
  paused: "st-paused",
  failed: "st-failed",
  offline: "st-offline",
  waiting: "st-waiting",
  landed: "st-landed",
  done: "st-landed",
};

function workIcon(s: string): IconName {
  return ICON[s] || "st-idle";
}

function isDone(r: WorkRow): boolean {
  return ["closed", "gone", "deleted", "landed", "done"].includes(r.state_icon);
}

function MoveMenu({ page, row, projects }: { page: ProjectPage; row: WorkRow; projects: readonly Pick<ListRow, "id" | "name">[] }) {
  const m = useMenuTrigger();
  const name = row.title || "this session";
  const go = async (to: Pick<ListRow, "id" | "name"> | null) => {
    try {
      await moveSession(page.id, row.lineage_id, to ? to.id : null);
      toast(to ? `Moved ${name} to ${to.name}.` : `${name} is no longer in ${page.name}.`, to ? { link: { label: "Open " + to.name, onClick: () => openProjects({ id: to.id }) } } : undefined);
    } catch (e) {
      toast(errorWords(e, "Couldn't move it."), { error: true });
    }
  };
  const others = projects.filter((p) => p.id !== page.id);
  const entries: MenuEntry[] = [
    ...others.map((p) => ({ id: p.id, label: p.name, onSelect: () => void go(p) })),
    ...(others.length ? [{ kind: "group" as const }] : []),
    { id: "out", label: "Out of this project", onSelect: () => void go(null) },
  ];
  return (
    <>
      <button type="button" className={btnClass("quiet", "sm")} {...m.triggerProps} aria-label={"Move " + name + "…"}>
        Move…
      </button>
      {m.open && <Menu {...m.menuProps} label={"Move " + name} entries={entries} />}
    </>
  );
}

function KeepLink({ page, row }: { page: ProjectPage; row: WorkRow }) {
  return (
    <button
      type="button"
      className={btnClass("quiet", "sm")}
      onClick={() =>
        void moveSession(page.id, row.lineage_id, page.id).then(
          () => toast(`Kept ${row.title || "it"} in ${page.name}.`),
          (e) => toast(errorWords(e, "Couldn't keep it."), { error: true })
        )
      }>
      Keep
    </button>
  );
}

function WorkLine({ page, row, projects }: { page: ProjectPage; row: WorkRow; projects: readonly Pick<ListRow, "id" | "name">[] }) {
  const title = row.title || <em className="pj-unknown">a session no computer lists now</em>;
  return (
    <li className="pj-work-row" data-session={row.lineage_id}>
      <Icon name={workIcon(row.state_icon)} size={14} />
      {row.title ? (
        <button type="button" className={btnClass("quiet", "sm") + " pj-work-title"} onClick={() => openFact({ id: "", kind: "session", text: "", at: 0, age_s: 0, device: null, open: { session: row.lineage_id } }, page.work)}>
          {title}
        </button>
      ) : (
        <span className="pj-work-title">{title}</span>
      )}
      <span className="pj-work-line">
        {row.why ? row.why : row.line}
        {row.also_in?.length ? <span className="pj-quiet"> · also in {row.also_in.map((a) => a.name).join(", ")}</span> : null}
      </span>
      <span className="pj-work-acts">
        {row.why && <KeepLink page={page} row={row} />}
        <MoveMenu page={page} row={row} projects={projects} />
      </span>
      <span className="pj-quiet pj-work-device">{row.device || "this computer"}</span>
    </li>
  );
}

function Work({ page, projects }: { page: ProjectPage; projects: readonly Pick<ListRow, "id" | "name">[] }) {
  const [all, setAll] = useState(false);
  const live = page.work.filter((r) => !isDone(r));
  const done = page.work.filter(isDone);
  const fold = done.length > 0 && page.work.length > 5 && !all;
  const shown = fold ? live : page.work;
  const devices = new Set(page.work.map((r) => r.device || "this computer"));
  return (
    <section className="pj-section" aria-labelledby="pj-work-h">
      <div className="pj-section-head">
        <h2 id="pj-work-h">Work in it</h2>
        <span className="pj-quiet">
          {page.work.length} {page.work.length === 1 ? "session" : "sessions"}
          {devices.size > 1 ? ` on ${devices.size} computers` : ""}
        </span>
      </div>
      {page.work.length ? (
        <ul className="pj-work">
          {shown.map((r) => (
            <WorkLine key={r.lineage_id} page={page} row={r} projects={projects} />
          ))}
          {fold && (
            <li className="pj-work-row is-fold">
              <button type="button" className={btnClass("quiet", "sm")} onClick={() => setAll(true)}>
                <Icon name="chev-r" size={12} />
                {done.length} more, done
              </button>
            </li>
          )}
        </ul>
      ) : (
        <p>
          <em className="pj-unknown">No session is in it now.</em>
        </p>
      )}
    </section>
  );
}

// ---- the page ------------------------------------------------------------------------------

export function ProjectView({ page, projects }: { page: ProjectPage; projects: readonly Pick<ListRow, "id" | "name">[] }) {
  const [proposing, setProposing] = useState(false);
  return (
    <article className="pj-page" data-project={page.id} data-word={page.state.word} aria-label={page.name}>
      <Head page={page} />
      <Lede page={page} onPropose={proposing ? undefined : () => setProposing(true)} />
      <LimitLine page={page} />
      <Boxes page={page} />
      <FinishLine page={page} editing={proposing} onEditing={setProposing} />
      <People page={page} />
      <Decisions page={page} />
      <Work page={page} projects={projects} />
    </article>
  );
}
