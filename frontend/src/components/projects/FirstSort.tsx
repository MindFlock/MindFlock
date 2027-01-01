/** The groups MindFlock offers as projects (PROJECTS-DESIGN §1): sessions
 * that share a lineage tree, a team run, a PR, a ticket or a branch prefix.
 *
 * The first time Projects opens with sessions but no project, the offers are
 * the page: each group with its name, its sessions and computers, why they
 * look like one piece of work and the proposed finish line, then Keep ·
 * Not one · Merge into…. About ten seconds a group; whatever is left stays
 * outside any project. Later, a new offer is one quiet card under the list
 * ("These 4 sessions look like one piece of work · Make it a project · Not
 * one"). */

import { useState } from "react";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { toast } from "../../lib/toast";
import { errorWords, makeFromOffer, moveSession, notOne, type ListRow, type Offer } from "./projectsApi";
import { openProjects } from "./address";
import { useInstances } from "../../state/queries";

function sessionsWords(o: Offer): string {
  const n = o.sessions.length;
  const devices = new Set(o.sessions.map((s) => s.device || "this computer"));
  return `${n} ${n === 1 ? "session" : "sessions"}` + (devices.size > 1 ? ` on ${devices.size} computers` : "");
}

/** The card's first words: "These 4 sessions look like one piece of work:",
 * and for one, "This session looks like a piece of work of its own:". */
export function offerHead(o: Pick<Offer, "sessions">): string {
  const n = o.sessions.length;
  return n === 1 ? "This session looks like a piece of work of its own:" : `These ${n} sessions look like one piece of work:`;
}

/** The first sort's first words. ``total``: the person's sessions; when
 * the offers cover fewer (only the newest sessions alone are offered), it
 * says so (the desktop walk: "Your sessions look like 3 pieces of work"
 * with 7 open). Pure. */
export function sortLede(offers: readonly Pick<Offer, "sessions">[], kept: number, total: number): string {
  const k = offers.length;
  const pieces = k + " " + (k === 1 ? "piece" : "pieces") + " of work";
  if (kept) return "Left to sort: " + pieces + ".";
  const covered = offers.reduce((n, o) => n + o.sessions.length, 0);
  if (total > covered) return "Of your " + total + " sessions, " + covered + (covered === 1 ? " looks like " : " look like ") + pieces + ".";
  return "Your sessions look like " + pieces + ".";
}

/** Keep · Not one · Merge into…, shared by the first sort and the card. */
function useOfferActions(o: Offer, projects: readonly Pick<ListRow, "id" | "name">[]) {
  const [busy, setBusy] = useState(false);
  const run = async (what: () => Promise<void>, fail: string) => {
    if (busy) return;
    setBusy(true);
    try {
      await what();
    } catch (e) {
      toast(errorWords(e, fail), { error: true });
    } finally {
      setBusy(false);
    }
  };
  // `quiet`: the first sort's own "Kept: …" line says it (with the way to
  // open it), so no toast says it a second time (whole-day judge, fault 19).
  const keep = (open: boolean, quiet = false) =>
    run(async () => {
      const p = await makeFromOffer(o.offer_id);
      if (!quiet) toast(`Made ${p.name || o.name} a project.`, open ? undefined : { link: { label: "Open it", onClick: () => openProjects({ id: p.id }) } });
      if (open) openProjects({ id: p.id });
    }, "Couldn't make it a project.");
  const no = () =>
    run(async () => {
      await notOne(o.offer_id);
      toast(`${o.name} won't be offered again.`);
    }, "Couldn't set it aside.");
  const merge = (to: Pick<ListRow, "id" | "name">) =>
    run(async () => {
      for (const s of o.sessions) await moveSession(to.id, s.lineage_id, to.id);
      await notOne(o.offer_id);
      toast(`Moved ${sessionsWords(o)} into ${to.name}.`);
    }, "Couldn't move them.");
  return { busy, keep, no, merge };
}

function MergeInto({ projects, onPick, disabled }: { projects: readonly Pick<ListRow, "id" | "name">[]; onPick(p: Pick<ListRow, "id" | "name">): void; disabled: boolean }) {
  const m = useMenuTrigger();
  if (!projects.length) return null;
  const entries: MenuEntry[] = projects.map((p) => ({ id: p.id, label: p.name, onSelect: () => onPick(p) }));
  return (
    <>
      <button type="button" className={btnClass("ghost", "sm")} disabled={disabled} {...m.triggerProps}>
        Merge into…
      </button>
      {m.open && <Menu {...m.menuProps} label="Merge into which project" entries={entries} />}
    </>
  );
}

/** One group under the list, after the first sort. */
export function OfferCard({ offer, projects }: { offer: Offer; projects: readonly ListRow[] }) {
  const a = useOfferActions(offer, projects);
  return (
    <section className="pj-offer" data-offer={offer.offer_id} aria-label={"Offered: " + offer.name}>
      <Icon name="flock" size={16} />
      <div className="pj-offer-words">
        <p className="pj-offer-head">
          {offerHead(offer)} <b>{offer.name}</b>.
        </p>
        <p className="pj-quiet">
          {offer.why}
          {offer.proposed_statement ? ` Proposed finish line: “${offer.proposed_statement}”.` : ""}
        </p>
      </div>
      <div className="pj-offer-acts">
        <button type="button" className={btnClass("primary", "sm")} disabled={a.busy} onClick={() => void a.keep(false)}>
          Make it a project
        </button>
        <button type="button" className={btnClass("ghost", "sm")} disabled={a.busy} onClick={() => void a.no()}>
          Not one
        </button>
        <MergeInto projects={projects} onPick={(p) => void a.merge(p)} disabled={a.busy} />
      </div>
    </section>
  );
}

/** `last`: the one group left. Kept, the sort is over and its "Kept: …"
 * line goes with it, so its page opens: the finish line it proposed asks
 * "Is this the finish line?" there (whole-day walk: Keep under "Proposed
 * finish line" left a list that said "No finish line yet" and nothing
 * else). */
function SortGroup({ offer, kept, last }: { offer: Offer; kept: readonly Pick<ListRow, "id" | "name">[]; last: boolean }) {
  const a = useOfferActions(offer, kept);
  return (
    <li className="pj-group" data-offer={offer.offer_id}>
      <div className="pj-group-head">
        <span className="pj-name">{offer.name}</span>
        <span className="pj-quiet">{sessionsWords(offer)}</span>
      </div>
      <p className="pj-quiet pj-group-why">{offer.why}</p>
      <ul className="pj-group-sessions" aria-label={"Sessions in " + offer.name}>
        {offer.sessions.map((s) => (
          <li key={s.lineage_id}>
            {s.title}
            {s.device && <span className="pj-quiet"> · {s.device}</span>}
          </li>
        ))}
      </ul>
      <p className="pj-group-finish">
        <span className="pj-quiet">Proposed finish line: </span>
        {offer.proposed_statement ? `“${offer.proposed_statement}”` : <em className="pj-unknown">none yet; you can add one on its page</em>}
      </p>
      <div className="pj-offer-acts">
        <button type="button" className={btnClass("primary", "sm")} disabled={a.busy} onClick={() => void a.keep(last, true)}>
          Keep
        </button>
        <button type="button" className={btnClass("ghost", "sm")} disabled={a.busy} onClick={() => void a.no()}>
          Not one
        </button>
        <MergeInto projects={kept} onPick={(p) => void a.merge(p)} disabled={a.busy} />
      </div>
    </li>
  );
}

/** The first visit: no project yet, and groups to offer. It stays the page
 * while groups are left (a kept one joins "Merge into…" for the next), until
 * "Done sorting". */
export function FirstSort({ offers, kept, onDone }: { offers: readonly Offer[]; kept: readonly Pick<ListRow, "id" | "name">[]; onDone(): void }) {
  const sessions = useInstances().data?.length ?? 0;
  return (
    <div className="pj-col">
      <div className="pj-head">
        <h1 className="pj-title">Projects</h1>
      </div>
      <p className="pj-sort-lede">
        {sortLede(offers, kept.length, sessions)} Keep the ones you'd call a project; the rest stay outside any project.
      </p>
      <ul className="pj-groups" aria-label="Groups to sort">
        {offers.map((o) => (
          <SortGroup key={o.offer_id} offer={o} kept={kept} last={offers.length === 1} />
        ))}
      </ul>
      <p className="pj-sort-foot">
        {kept.length > 0 && (
          <span className="pj-quiet">
            Kept:{" "}
            {kept.map((k, i) => (
              <span key={k.id}>
                {i ? ", " : ""}
                <button type="button" className="linklike" onClick={() => openProjects({ id: k.id })}>
                  {k.name}
                </button>
              </span>
            ))}
            .{" "}
          </span>
        )}
        <button type="button" className={btnClass(kept.length ? "primary" : "ghost", "sm")} onClick={onDone}>
          {kept.length ? "Done sorting" : "Not now"}
        </button>
      </p>
    </div>
  );
}
