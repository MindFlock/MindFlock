/** Projects' list (PROJECTS-DESIGN §3): "which one is slipping?" in five
 * seconds. One row a project, two lines:
 *
 *   ● Name  State word            4 of 6 true ●●●●○○     About 3 days
 *     the reason, who waits for it            2 of 6 points met in 4 days
 *     owed news
 *
 * The server sorts it (Stuck, then Waiting on you oldest first, …) and words
 * every reason; a row someone else must move carries the reminder ready to
 * copy. Under the rows: Done earlier, then the groups MindFlock offers as
 * projects. With no project yet the offers are the page (./FirstSort); with
 * nothing at all, one sentence and one button. */

import { useState } from "react";
import { Icon } from "../../icons";
import { Button, btnClass } from "../ui/Button";
import { toast } from "../../lib/toast";
import { copyText } from "../../lib/clipboard";
import { openHomeNew } from "../home/homeOpen";
import { openProjects } from "./address";
import { countParts, dotTone, forWords, stateLabel, summaryParts, toneOf, touchedWords } from "./projectWords";
import { type ListRow, type Offer, type ProjectsList as ListData } from "./projectsApi";
import { FirstSort, OfferCard } from "./FirstSort";

export function Dots({ states, label }: { states: readonly string[]; label?: string }) {
  if (!states.length) return null;
  return (
    <span className="pj-dots" aria-hidden={label ? undefined : true} aria-label={label} role={label ? "img" : undefined}>
      {states.map((s, i) => (
        <span key={i} className={"pj-dot is-" + dotTone(s)} />
      ))}
    </span>
  );
}

/** A project's state mark: a filled dot in its tone, a dashed ring while it
 * waits on someone else, an empty ring on track. */
export function StateMark({ word }: { word: string }) {
  const shape = word === "other" ? "wait" : word === "track" ? "ring" : "fill";
  return <span className={"pj-mark is-" + toneOf(word) + " is-" + shape} aria-hidden="true" />;
}

function CountCell({ row }: { row: Pick<ListRow, "count" | "statements_dots"> }) {
  const c = countParts(row.count);
  if (!c) return <span className="pj-count is-none">No finish line yet</span>;
  return (
    <span className="pj-count">
      <b>{c.n}</b> {c.rest}
      <Dots states={row.statements_dots} />
    </span>
  );
}

/** When it will be done, with its basis beside it; an older server's row
 * keeps its "last touched". */
export function EstimateCell({ row }: { row: Pick<ListRow, "estimate" | "touched_words" | "touched_age_s" | "touched_at"> }) {
  const e = row.estimate;
  if (!e) return <span className="pj-when">{touchedWords(row)}</span>;
  return (
    <span className={"pj-when pj-est is-" + e.kind} title={e.text}>
      <span className="pj-est-short">{e.short}</span>
      <span className="pj-est-basis">{e.basis}</span>
    </span>
  );
}

function Reminder({ who, text }: { who: string; text: string }) {
  return (
    <div className="pj-reminder">
      <span className="pj-reminder-head">Reminder, ready to copy:</span>
      <span className="pj-reminder-text">{text}</span>
      <Button size="sm" onClick={() => void copyText(text).then((ok) => toast(ok ? `Copied. Paste it to ${who}.` : "Couldn't copy: select the words instead."))}>
        Copy
      </Button>
    </div>
  );
}

export function ProjectRow({ row }: { row: ListRow }) {
  const st = row.state;
  const who = forWords(row.who_waits);
  const wm = st.whose_move || { who: null };
  const reminder = wm.who && wm.who !== "you" && wm.reminder ? wm.reminder : "";
  const open = () => openProjects({ id: row.id });
  // "slipped, not told" / "owed news": Tell, in one click — for the one person
  // waiting, or with the pick of who when several are.
  const tellWho = row.who_waits.length === 1 ? row.who_waits[0] : "";
  // The whole row opens the project: the name's button stretches over it
  // (projects.css), and the owed words and the reminder sit above it.
  return (
    <li className="pj-row" data-project={row.id} data-word={st.word}>
      <span className="pj-row-a">
        <StateMark word={st.word} />
        <button type="button" className="pj-row-main" onClick={open} aria-label={`${row.name}: ${stateLabel(st)}`}>
          <span className="pj-name">{row.name}</span>
        </button>
        <span className={"pj-word is-" + toneOf(st.word)}>{stateLabel(st)}</span>
      </span>
      <CountCell row={row} />
      <EstimateCell row={row} />
      <span className="pj-row-b">
        {st.reason}
        {who ? <span className="pj-for"> {who}</span> : <em className="pj-unknown"> Nobody named as waiting for it.</em>}
      </span>
      {row.owed && (
        <button
          type="button"
          className={btnClass("quiet", "sm") + " pj-owed"}
          title={tellWho ? `Tell ${tellWho} what changed` : "Tell them what changed"}
          onClick={() => openProjects({ id: row.id, tell: tellWho })}>
          {row.owed}
        </button>
      )}
      {reminder && <Reminder who={wm.who as string} text={reminder} />}
    </li>
  );
}

function Summary({ data }: { data: ListData }) {
  const parts = summaryParts(data.summary);
  if (!parts.length) return null;
  return (
    <p className="pj-summary">
      {parts.map((p) => (
        <span key={p.key} className={"pj-sum is-" + p.tone}>
          <b>{p.n}</b> {p.words}
          {p.note && <span className="pj-quiet"> {p.note}</span>}
        </span>
      ))}
    </p>
  );
}

/** The foot when some facts are old: "As of 3 h ago (mac-mini is off)". */
export function AsOf({ quiet, words }: { quiet: string[]; words: string }) {
  if (!quiet.length) return null;
  return (
    <p className="pj-asof">
      As of {words} ({quiet.join(", ")} {quiet.length === 1 ? "is" : "are"} off).
    </p>
  );
}

/** Sorting the offered groups, for this visit: set on the first list with
 * offers and no project, kept while groups are left. */
let sortingVisit: boolean | null = null;

export function ProjectsList({ data }: { data: ListData | undefined }) {
  const [, redraw] = useState(0);
  if (!data) {
    // The first start ever, before the server answers: the frame, no table.
    return (
      <div className="pj-col">
        <h1 className="pj-title">Projects</h1>
        <p className="pj-quiet pj-loading">Reading your projects…</p>
      </div>
    );
  }
  const rows = data.projects;
  if (sortingVisit === null) sortingVisit = !rows.length && data.offers.length > 0;
  if (sortingVisit && data.offers.length)
    return (
      <FirstSort
        offers={data.offers}
        kept={rows}
        onDone={() => {
          sortingVisit = false;
          redraw((n) => n + 1);
        }}
      />
    );
  if (!rows.length) return <NoProjects />;
  return (
    <div className="pj-col">
      <div className="pj-head">
        <h1 className="pj-title">Projects</h1>
        <span className="pj-quiet">sorted by what is slipping</span>
      </div>
      <Summary data={data} />
      <ul className="pj-rows" aria-label="Projects">
        {rows.map((r) => (
          <ProjectRow key={r.id} row={r} />
        ))}
      </ul>
      {data.done_earlier > 0 && <p className="pj-earlier">Done earlier · {data.done_earlier}</p>}
      <AsOf quiet={data.devices_quiet} words={ageFoot(data.oldest_fact_age_s)} />
      {data.offers.map((o: Offer) => (
        <OfferCard key={o.offer_id} offer={o} projects={rows} />
      ))}
    </div>
  );
}

function ageFoot(s: number): string {
  if (s < 3600) return `${Math.max(1, Math.floor(s / 60))} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

function NoProjects() {
  return (
    <div className="pj-col pj-none">
      <h1 className="pj-title">Projects</h1>
      <p>A project is a finish line someone waits for. Start work from a prompt and MindFlock offers to make it one.</p>
      <button type="button" className={btnClass("primary", "md")} onClick={() => openHomeNew()}>
        <Icon name="plus" size={14} />
        Start work
      </button>
    </div>
  );
}
