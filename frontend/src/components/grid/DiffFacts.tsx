/** A changed file's facts on the Diff tab (SPEC §5.4, OD-82): the two things
 * the Map knew that mattered, where people already look.
 *
 *   also changed by billing-export   amber, the merge icon: another session on
 *                                    this repo has its own uncommitted or
 *                                    unmerged change in the same file
 *   3 files import it                muted: a change here can break them
 *
 * The server works them out (`GET …/diff/facts`, backend/web/core/
 * file_facts.py) from each session's changed files and the repo's import
 * index. The Diff tab asks when it opens and again whenever a session of the
 * same repo moves its diff stats (a turn that ended with an edit, a commit, a
 * revert: `useRepoStamp`), so the name appears on both sides within one turn,
 * and no fact outlives the data it came from. An older server without the
 * route simply shows no facts. */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { instApi } from "../../api/client";
import type { Instance } from "../../api/types";
import { queryClient } from "../../state/queries";
import { Icon } from "../../icons";
import { Tooltip } from "../ui/Tooltip";
import "./DiffFacts.css";

export interface FileFact {
  path: string;
  status?: string;
  added?: number;
  removed?: number;
  also_changed_by?: string[];
  also_more?: number;
  imported_by?: number;
}

export interface DiffFactsPayload {
  files?: FileFact[];
  imports_partial?: boolean;
  at?: number;
}

/** The last facts each session's Diff tab loaded (a remount repaints them). */
const factsCache = new Map<string, Map<string, FileFact>>();
const FACTS_CACHE_MAX = 24;

export function factsByPath(p: DiffFactsPayload | null | undefined): Map<string, FileFact> {
  const out = new Map<string, FileFact>();
  for (const f of p?.files || []) if (f && f.path) out.set(f.path, f);
  return out;
}

/** "a", "a and b", "a, b and c", "a, b and 3 more". */
export function nameList(names: readonly string[], more = 0): string {
  const list = [...names];
  if (more > 0) list.push(`${more} more`);
  if (list.length <= 1) return list[0] || "";
  return list.slice(0, -1).join(", ") + " and " + list[list.length - 1];
}

export function alsoText(names: readonly string[], more = 0): string {
  return "also changed by " + nameList(names, more);
}

/** The amber fact's tooltip (SPEC §5.4). */
export function alsoTip(names: readonly string[], more = 0): string {
  return `${nameList(names, more)} changed this file too. Whichever is merged second has to be redone on top of the first`;
}

export function importsText(n: number): string {
  return n === 1 ? "1 file imports it" : `${n} files import it`;
}

export const IMPORTS_TIP = "A change here can break them";

/** What moves when any session of `title`'s repo moves its diff stats (or
 * joins or leaves the repo): the facts reload on it. Pure. */
export function repoStamp(title: string, rows: readonly Instance[] | undefined): string {
  if (!rows) return "";
  const me = rows.find((r) => r.title === title);
  const repo = me?.repo || "";
  const mine = (r: Instance) => (repo ? r.repo === repo : r.title === title);
  return rows
    .filter(mine)
    .map((r) => {
      const s = r.diff_stat;
      const u = s?.uncommitted;
      return [r.title, s?.files ?? "", s?.additions ?? "", s?.deletions ?? "", u?.files ?? "", u?.additions ?? "", u?.deletions ?? ""].join(",");
    })
    .sort()
    .join(";");
}

function subscribeInstances(cb: () => void): () => void {
  return queryClient.getQueryCache().subscribe((event) => {
    if (event.query.queryKey[0] === "instances") cb();
  });
}

/** `repoStamp` off the instances cache; a string, so a poll that moved
 * nothing in this repo re-renders nothing. */
export function useRepoStamp(title: string): string {
  const get = useCallback(() => repoStamp(title, queryClient.getQueryData<Instance[]>(["instances"])), [title]);
  return useSyncExternalStore(subscribeInstances, get, get);
}

/** The facts for `title`'s changed files, by path: loaded while the Diff tab
 * is `active`, again when `stamp` (this session's diff) or any session of
 * its repo moves. A failed load keeps what was shown (an older server has no
 * route: no facts). */
export function useDiffFacts(title: string, active: boolean, stamp: string): Map<string, FileFact> {
  const [facts, setFacts] = useState<Map<string, FileFact>>(() => factsCache.get(title) || new Map());
  const repo = useRepoStamp(title);
  const seq = useRef(0);
  useEffect(() => {
    setFacts(factsCache.get(title) || new Map());
  }, [title]);
  useEffect(() => {
    if (!active) return;
    const n = ++seq.current;
    instApi<DiffFactsPayload>(title, "/diff/facts")
      .then((p) => {
        if (n !== seq.current) return;
        const m = factsByPath(p);
        factsCache.delete(title);
        factsCache.set(title, m);
        while (factsCache.size > FACTS_CACHE_MAX) factsCache.delete(factsCache.keys().next().value!);
        setFacts(m);
      })
      .catch(() => {
        /* no facts is the quiet answer */
      });
  }, [title, active, stamp, repo]);
  return facts;
}

/** One file's facts, in its header row (nothing when neither is true). A
 * click on them is not the click that collapses the file. */
export function DiffFacts({ fact }: { fact?: FileFact | null }) {
  if (!fact) return null;
  const also = fact.also_changed_by || [];
  const more = fact.also_more || 0;
  const n = fact.imported_by || 0;
  if (!also.length && !more && n <= 0) return null;
  return (
    <span className="diff-facts" data-facts={fact.path} onClick={(e) => e.stopPropagation()}>
      {also.length > 0 || more > 0 ? (
        <Tooltip label={alsoTip(also, more)}>
          <span className="diff-fact diff-fact-also">
            <Icon name="merge" size={12} />
            <span className="diff-fact-text">{alsoText(also, more)}</span>
          </span>
        </Tooltip>
      ) : null}
      {n > 0 ? (
        <Tooltip label={IMPORTS_TIP}>
          <span className="diff-fact diff-fact-imports">
            <span className="diff-fact-text">{importsText(n)}</span>
          </span>
        </Tooltip>
      ) : null}
    </span>
  );
}
