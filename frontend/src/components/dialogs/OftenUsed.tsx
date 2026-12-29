/** "Often used": the projects a person uses often, one compact row at the top
 * of Recently closed (lib/oftenUsed for what shows and why).
 *
 * Per project: its name, then its folder in grey — one click opens New on
 * that folder (nothing starts by itself); "2 open" when sessions are open
 * there, which goes to the newest; a filter that keeps only that project's
 * closed sessions in the list below; and ✕ "Don't show", remembered in this
 * browser, with Undo in the toast. A person with one project or none sees
 * nothing. The window never waits for it: the row lands when the route
 * answers, and an older server without the route shows no row.
 *
 * Keyboard: every button is a Tab stop; Left/Right (and Home/End) move along
 * the row, Down goes to the first row of the list. */

import { useEffect, useState, type KeyboardEvent } from "react";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { useConfig, useInstances } from "../../state/queries";
import { selectSession } from "../../lib/sessionActions";
import { toast } from "../../lib/toast";
import {
  fetchOftenUsed,
  hide,
  loadHidden,
  openIn,
  openNewIn,
  openText,
  projectAria,
  projectMatches,
  saveHidden,
  shownProjects,
  unhide,
  type OftenProject,
} from "../../lib/oftenUsed";
import "./OftenUsed.css";

/** Where an arrow key moves focus along the row's `count` buttons from
 * `index`: the next/previous one (wrapping), the first or last; "down" for
 * ArrowDown (into the list); null for any other key. */
export function arrowStep(key: string, index: number, count: number): number | "down" | null {
  if (count <= 0) return null;
  if (key === "ArrowRight") return (index + 1) % count;
  if (key === "ArrowLeft") return (index - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  if (key === "ArrowDown") return "down";
  return null;
}

function onRowKey(e: KeyboardEvent<HTMLDivElement>) {
  const buttons = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>("button:not([disabled])"));
  const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
  if (at < 0) return;
  const to = arrowStep(e.key, at, buttons.length);
  if (to === null) return;
  e.preventDefault();
  if (to === "down") {
    document.querySelector<HTMLElement>("#recent-list button, #recent-list input")?.focus();
    return;
  }
  buttons[to]?.focus();
}

export interface OftenUsedRowProps {
  /** What shows (lib/oftenUsed shownProjects, then the search). */
  projects: OftenProject[];
  instances: readonly Instance[];
  /** The project the list is filtered to; null for none. */
  filter: OftenProject | null;
  onOpen(p: OftenProject): void;
  onGoTo(p: OftenProject, open: Instance[]): void;
  onFilter(p: OftenProject | null): void;
  onHide(p: OftenProject): void;
}

/** The row itself, from props (what the tests render). Nothing for no
 * projects. */
export function OftenUsedRow({ projects, instances, filter, onOpen, onGoTo, onFilter, onHide }: OftenUsedRowProps) {
  if (!projects.length) return null;
  return (
    <div id="often-used" className="often-used" role="group" aria-label="Often used projects" onKeyDown={onRowKey}>
      <span className="often-head" aria-hidden="true">
        Often used
      </span>
      {projects.map((p) => {
        const open = openIn(p, instances);
        const on = !!filter && filter.path === p.path;
        return (
          <span className={"often-item" + (on ? " on" : "")} key={p.path}>
            <button
              type="button"
              className="often-open"
              title={"New session in " + p.path}
              aria-label={projectAria(p, open.length)}
              onClick={() => onOpen(p)}
            >
              <span className="often-name">{p.name}</span>
              <span className="often-path">{p.short}</span>
            </button>
            {open.length > 0 && (
              <button
                type="button"
                className="often-live"
                title={"Go to " + (open[0].title || "it")}
                aria-label={"Go to the " + openText(open.length) + " in " + p.name}
                onClick={() => onGoTo(p, open)}
              >
                {openText(open.length)}
              </button>
            )}
            <button
              type="button"
              className="often-icon often-filter"
              title={on ? "Show every closed session" : "Show only this project's closed sessions"}
              aria-label={"Show only " + p.name + "'s closed sessions"}
              aria-pressed={on}
              onClick={() => onFilter(on ? null : p)}
            >
              <Icon name="filter" size={12} />
            </button>
            <button
              type="button"
              className="often-icon often-hide"
              title="Don't show"
              aria-label={"Don't show " + p.name}
              onClick={() => onHide(p)}
            >
              <Icon name="x" size={12} />
            </button>
          </span>
        );
      })}
    </div>
  );
}

/** "Hidden acme-api from Often used", the toast with Undo. */
export function hiddenText(p: OftenProject): string {
  return "Hidden " + p.name + " from Often used";
}

/** The row with its data: fetched once per opening (never waited for), the
 * hidden list from this browser, the live sessions from the app's list. */
export function OftenUsed({
  query,
  filter,
  onFilter,
  onLeave,
}: {
  query: string;
  filter: OftenProject | null;
  onFilter(p: OftenProject | null): void;
  /** The window closes (a project opened New, or "2 open" went to it). */
  onLeave(): void;
}) {
  const config = useConfig().data as { guest?: unknown } | undefined;
  const instances = useInstances().data || [];
  const [all, setAll] = useState<OftenProject[] | null>(null);
  const [hidden, setHidden] = useState<string[]>(loadHidden);
  const guest = !!config?.guest;
  useEffect(() => {
    if (guest) return;
    let live = true;
    void fetchOftenUsed().then((r) => live && setAll(r));
    return () => {
      live = false;
    };
  }, [guest]);
  const shown = shownProjects(all, hidden);
  const matching = query.trim() ? shown.filter((p) => projectMatches(p, query)) : shown;
  // A project hidden (or gone) while its filter is on takes the filter with it.
  useEffect(() => {
    if (filter && all && !shown.some((p) => p.path === filter.path)) onFilter(null);
  });
  return (
    <OftenUsedRow
      projects={matching}
      instances={instances}
      filter={filter}
      {...rowActions({ onLeave, onFilter, setHidden })}
    />
  );
}

/** What the row's buttons do. `openNew`, `select` and `say` are the app's
 * own (New on a folder, go to a session, the toast) unless a test passes
 * others. */
export function rowActions(d: {
  onLeave(): void;
  onFilter(p: OftenProject | null): void;
  setHidden(list: string[]): void;
  openNew?: (p: OftenProject) => void;
  select?: (title: string) => void;
  say?: typeof toast;
}): Pick<OftenUsedRowProps, "onOpen" | "onGoTo" | "onFilter" | "onHide"> {
  const store = (list: string[]) => {
    saveHidden(list);
    d.setHidden(list);
  };
  return {
    onOpen: (p) => {
      d.onLeave();
      (d.openNew || openNewIn)(p);
    },
    onGoTo: (_p, open) => {
      if (!open.length) return;
      d.onLeave();
      (d.select || selectSession)(open[0].title);
    },
    onFilter: d.onFilter,
    onHide: (p) => {
      store(hide(loadHidden(), p.path));
      (d.say || toast)(hiddenText(p), {
        action: {
          label: "Undo",
          ariaLabel: "Show " + p.name + " in Often used again",
          onClick: () => store(unhide(loadHidden(), p.path)),
        },
      });
    },
  };
}
