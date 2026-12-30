/** Where on Projects: the store's view `projects`, and this module's
 * `useProjectsAt` for which project and which sheet. Kept apart from the
 * page so the URL code (lib/surfaceHash), the palette and every door can
 * import it without the page.
 *
 *   #projects                                  the list
 *   #projects/<id>                             one project's page
 *   #projects/<id>/finish-line/<statement id>  that page, at that point
 *   #projects/<id>/tell/<person>               that page with Tell open
 *
 * Numbers (what Reports was) is the store's view `reports`: the lower bar
 * draws it as Projects' second tab, and every `#reports…` link still lands
 * there (components/reports/address). */

import { create } from "zustand";
import { useUi } from "../../state/store";
import { leavePageOver } from "../../lib/viewMode";

export type ProjectsAddress = { id: string; point?: string; tell?: string };

type AtState = { id: string; point: string; tell: string | null };

/** The project on screen ("" the list), the point to show, and whom Tell is
 * open for (null: closed; "" open with nobody picked yet). */
export const useProjectsAt = create<AtState>(() => ({ id: "", point: "", tell: null }));

function decode(s: string | undefined): string {
  if (!s) return "";
  try {
    return decodeURIComponent(s);
  } catch {
    return "";
  }
}

/** `#projects[/<id>[/finish-line/<sid> | /tell/<person>]]` → the address;
 * anything else → null. */
export function parseProjectsHash(hash: string): ProjectsAddress | null {
  const m = /^#projects(?:\/([^/]*)(?:\/(finish-line|tell)(?:\/(.*))?)?)?$/.exec(hash || "");
  if (!m) return null;
  const id = decode(m[1]);
  if (!id) return { id: "" };
  if (m[2] === "finish-line" && m[3]) return { id, point: decode(m[3]) };
  if (m[2] === "tell") return { id, tell: decode(m[3]) };
  return { id };
}

/** The address as a hash: the inverse of `parseProjectsHash`. */
export function projectsHash(a: ProjectsAddress): string {
  if (!a.id) return "#projects";
  const base = "#projects/" + encodeURIComponent(a.id);
  if (a.tell !== undefined && a.tell !== null) return base + "/tell" + (a.tell ? "/" + encodeURIComponent(a.tell) : "");
  if (a.point) return base + "/finish-line/" + encodeURIComponent(a.point);
  return base;
}

/** The hash of the page as it stands. */
export function projectsViewHash(): string {
  const { id, point, tell } = useProjectsAt.getState();
  return projectsHash({ id, point, tell: tell ?? undefined });
}

/** Open Projects: the list, or one project (at a point, or with Tell open). */
export function openProjects(a: ProjectsAddress = { id: "" }) {
  useProjectsAt.setState({ id: a.id || "", point: a.point || "", tell: a.tell ?? null });
  leavePageOver();
  useUi.getState().setView("projects");
}

/** Open Tell on the project on screen, for `person` ("" pick one). */
export function openTell(person = "") {
  useProjectsAt.setState({ tell: person });
}

export function closeTell() {
  useProjectsAt.setState({ tell: null });
}

/** A hash a sentence or chip opens: a Projects one stays on this page. */
export function openHash(hash: string) {
  const at = parseProjectsHash(hash);
  if (at) {
    openProjects(at);
    return;
  }
  if (typeof window !== "undefined") window.location.hash = hash;
}
