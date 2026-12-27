/** Where on the Reports page (SPEC §5.8): `#reports/<tab>`, with Work's
 * project after it (`#reports/work/<project>`). Kept apart from the page so
 * the URL code (lib/surfaceHash), the palette and every door can import it
 * without the page.
 *
 *   #reports                 Projects (the tab it opens on)
 *   #reports/<tab>           projects · work · sent-back · usage · couldnt-do
 *   #reports/work/<project>  Work narrowed to one project
 *
 * The tab is this module's `useReportsTab`, for the life of the page; the
 * view is the store's `reports` (state/store MainView). */

import { create } from "zustand";
import { useUi } from "../../state/store";
import { leavePageOver } from "../../lib/viewMode";

export type ReportsTab = "projects" | "work" | "sent-back" | "usage" | "couldnt-do";

export const REPORTS_TABS: readonly ReportsTab[] = ["projects", "work", "sent-back", "usage", "couldnt-do"];

export const REPORTS_TAB_LABEL: Record<ReportsTab, string> = {
  projects: "Projects",
  work: "Work",
  "sent-back": "Sent back",
  usage: "Usage",
  "couldnt-do": "Couldn't do",
};

/** The page's name and its lede (SPEC §5.8). */
export const REPORTS_TITLE = "Reports";
export const REPORTS_LEDE = "How the work and each project are doing. Counted across your computers and kept for 180 days.";

export type ReportsAddress = { tab: ReportsTab; project?: string };

type ReportsState = { tab: ReportsTab; project: string };

/** The tab on screen and Work's project ("" every project). */
export const useReportsTab = create<ReportsState>(() => ({ tab: "projects", project: "" }));

function decode(s: string | undefined): string {
  if (!s) return "";
  try {
    return decodeURIComponent(s);
  } catch {
    return "";
  }
}

/** `#reports[/<tab>[/<project>]]` → the address; anything else → null. An
 * unknown tab lands on Projects. */
export function parseReportsHash(hash: string): ReportsAddress | null {
  const m = /^#reports(?:\/([^/]*)(?:\/(.*))?)?$/.exec(hash || "");
  if (!m) return null;
  const tab = (REPORTS_TABS as readonly string[]).includes(m[1] || "") ? (m[1] as ReportsTab) : "projects";
  const project = tab === "work" ? decode(m[2]) : "";
  return project ? { tab, project } : { tab };
}

/** The address as a hash: the inverse of `parseReportsHash`. */
export function reportsHash(a: ReportsAddress): string {
  if (a.tab === "projects") return "#reports";
  return "#reports/" + a.tab + (a.tab === "work" && a.project ? "/" + encodeURIComponent(a.project) : "");
}

/** The hash of the page as it stands. */
export function reportsViewHash(): string {
  const { tab, project } = useReportsTab.getState();
  return reportsHash({ tab, project });
}

/** Open Reports on a tab (the one it was last on when left out); Work takes
 * a project ("" every project). */
export function openReports(tab?: ReportsTab, opts: { project?: string } = {}) {
  if (tab) {
    const project = tab === "work" ? (opts.project ?? useReportsTab.getState().project) : useReportsTab.getState().project;
    useReportsTab.setState({ tab, project });
  }
  // From Incoming or Settings too: the page on top is left (lib/viewMode).
  leavePageOver();
  useUi.getState().setView("reports");
}
