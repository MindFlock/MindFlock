/** How far the project goes by itself: one line on its page.
 *
 *   How far it goes by itself: [As each route says ▾]
 *   Each route stops where its own steps say, as it always has. …
 *   csv-worker waits for your go before merging · 2 h ago   [Go ahead]
 *   ▸ Done without asking · 2
 *
 * Every word is the server's: what will and will not happen without asking,
 * why "All the way" is locked and what it still needs, each route stop it
 * holds, and each step taken without asking (Undo where undo is possible).
 * Choosing "All the way" asks for the production check and the way back.
 * A project starts with no level ("As each route says"): MindFlock adds no
 * stop of its own until the person picks one. */

import { useState } from "react";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { toast } from "../../lib/toast";
import { errorWords, goAhead, pageKey, setLimit, undoAlone, type Limit, type LimitTo, type ProjectPage } from "./projectsApi";
import { queryClient } from "../../state/queries";

function refetch(id: string) {
  void queryClient.invalidateQueries({ queryKey: pageKey(id) });
}

async function choose(page: ProjectPage, to: LimitTo, extra: { check?: string; rollback?: string; track?: number } = {}): Promise<boolean> {
  try {
    await setLimit(page.id, { to, ...extra });
    return true;
  } catch (e) {
    toast(errorWords(e, "Couldn't change it."), { error: true });
    refetch(page.id);
    return false;
  }
}

function AllTheWay({ page, limit, onDone }: { page: ProjectPage; limit: Limit; onDone(): void }) {
  const [check, setCheck] = useState(limit.check);
  const [rollback, setRollback] = useState(limit.rollback);
  const [track, setTrack] = useState(String(limit.track.need));
  const lock = limit.options.find((o) => o.to === "all");
  return (
    <form
      className="pj-limit-form"
      onSubmit={(e) => {
        e.preventDefault();
        void choose(page, "all", { check: check.trim(), rollback: rollback.trim(), track: Number(track) || undefined }).then((ok) => ok && onDone());
      }}>
      <p className="pj-quiet">
        All the way merges, waits for the deploy and runs your production check without asking. If the check fails, MindFlock runs your rollback by itself and tells you.
      </p>
      <label className="pj-limit-field">
        <span>Production check: a command that exits 0 when production is fine</span>
        <input className="ui-field-input" name="check" value={check} placeholder="curl -fsS https://shop.example.com/health" onChange={(e) => setCheck(e.target.value)} />
      </label>
      <label className="pj-limit-field">
        <span>The way back: a command that puts the previous version back</span>
        <input className="ui-field-input" name="rollback" value={rollback} placeholder="./deploy.sh rollback" onChange={(e) => setRollback(e.target.value)} />
      </label>
      <label className="pj-limit-field is-short">
        <span>Clean merges in a row before it unlocks (now {limit.track.clean})</span>
        <input className="ui-field-input" name="track" type="number" min={1} max={50} value={track} onChange={(e) => setTrack(e.target.value)} />
      </label>
      {lock?.locked && lock.why && <p className="pj-limit-lock">Locked. {lock.why}</p>}
      <span className="pj-limit-acts">
        <button type="submit" className={btnClass("primary", "sm")}>
          {lock?.locked ? "Save" : "Switch it on"}
        </button>
        <button type="button" className={btnClass("ghost", "sm")} onClick={onDone}>
          Cancel
        </button>
      </span>
    </form>
  );
}

function Alone({ page, limit }: { page: ProjectPage; limit: Limit }) {
  const [open, setOpen] = useState(false);
  if (!limit.alone.length) return null;
  return (
    <div className="pj-limit-alone">
      <button type="button" className={btnClass("quiet", "sm")} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? "chev-d" : "chev-r"} size={12} />
        Done without asking · {limit.alone.length}
      </button>
      {open && (
        <ul>
          {limit.alone.map((a) => (
            <li key={a.key}>
              <span>
                {a.text}
                {a.at_words && <span className="pj-quiet"> · {a.at_words}</span>}
              </span>
              {a.link && (
                <a className={btnClass("quiet", "sm")} href={a.link} target="_blank" rel="noreferrer">
                  Open
                </a>
              )}
              {a.undo ? (
                <button
                  type="button"
                  className={btnClass("secondary", "sm")}
                  onClick={() =>
                    void undoAlone(page.id, a.key).then(
                      () => toast("Stopped. The route asks you before it merges."),
                      (e) => toast(errorWords(e, "Couldn't undo it."), { error: true })
                    )
                  }>
                  Undo
                </button>
              ) : (
                a.cant_undo && <span className="pj-quiet pj-limit-cant">{a.cant_undo}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function LimitLine({ page }: { page: ProjectPage }) {
  const limit = page.limit;
  const m = useMenuTrigger();
  const [form, setForm] = useState(false);
  if (!limit) return null;
  const entries: MenuEntry[] = limit.options.map((o) => ({
    id: o.to || "unset",
    label: o.label,
    checked: o.to === limit.to,
    detail: o.locked ? "locked" : undefined,
    sub: o.why,
    onSelect: () => {
      if (o.to === "all") setForm(true);
      else void choose(page, o.to);
    },
  }));
  return (
    <section className="pj-limit" aria-label="How far it goes by itself" data-limit={limit.to}>
      <p className="pj-limit-line">
        <span className="pj-limit-head">How far it goes by itself:</span>
        <button type="button" className={btnClass("secondary", "sm") + " pj-limit-pick"} {...m.triggerProps}>
          {limit.label}
          <Icon name="chev-d" size={12} />
        </button>
        {m.open && <Menu {...m.menuProps} label="How far it goes by itself" entries={entries} />}
      </p>
      <p className="pj-limit-says">{limit.says}</p>
      {limit.held.map((h) => (
        <p key={h.key} className="pj-limit-held">
          <span>
            <b>{h.title}</b> waits for your go {h.what}
            {h.at_words && <span className="pj-quiet"> · {h.at_words}</span>}
          </span>
          <button
            type="button"
            className={btnClass("primary", "sm")}
            onClick={() =>
              void goAhead(page.id, h.key).then(
                () => toast(`${h.title} goes on.`),
                (e) => toast(errorWords(e, "Couldn't let it go on."), { error: true })
              )
            }>
            Go ahead
          </button>
        </p>
      ))}
      {form && <AllTheWay page={page} limit={limit} onDone={() => setForm(false)} />}
      <Alone page={page} limit={limit} />
    </section>
  );
}
