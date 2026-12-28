/** A project's own Default route (Settings › a project's page, SPEC §9.3,
 * `repository.repo_routes`), for the folder in New's Folder field.
 *
 * GET /api/repos/project?path= answers the repo's slug and the route its page
 * picked ("" = your default); New starts on that route, else on Settings ›
 * Routes & checks' Default route for new sessions (`/api/config`
 * default_route). Asked again, debounced, when the folder changes; a folder
 * the server will not look in, or a failed ask, means your default. */

import { useEffect, useState } from "react";

/** How long the folder must sit still before it is asked about. */
export const PROJECT_ROUTE_DEBOUNCE_MS = 300;

type Fetch = <T>(path: string) => Promise<T>;

/** What a project's page picked for `repoPath`'s repo. */
export interface ProjectRoute {
  /** The route's id; "" for none (your default). */
  route: string;
  /** The project's short name, said when `route` is set ("acme-api"). */
  project: string;
  /** It has no remote (backend core.remote_gap): a route that pushes stops
   * at commit, and New's route line says so before Start (judge 7 daily 2). */
  gap?: { kind: string; says: string } | null;
}

const NONE: ProjectRoute = { route: "", project: "" };

/** The route a project's page picked for `repoPath`'s repo. */
export function useProjectRoute(open: boolean, repoPath: string, fetcher: Fetch): ProjectRoute {
  const [found, setFound] = useState<ProjectRoute>(NONE);
  useEffect(() => {
    const path = repoPath.trim();
    if (!open || !path || !/[/\\~]/.test(path)) {
      setFound(NONE);
      return;
    }
    let live = true;
    const h = setTimeout(async () => {
      try {
        const r = await fetcher<{ repo?: string; route?: string; gap?: { kind?: unknown; says?: unknown } | null }>("/api/repos/project?path=" + encodeURIComponent(path));
        const route = typeof r?.route === "string" ? r.route : "";
        const repo = typeof r?.repo === "string" ? r.repo : "";
        const gap = r?.gap && typeof r.gap.says === "string" ? { kind: String(r.gap.kind || ""), says: r.gap.says } : null;
        if (live) setFound({ ...(route ? { route, project: repo.replace(/[/\\]+$/, "").split(/[/\\]/).pop() || repo } : NONE), gap });
      } catch {
        if (live) setFound(NONE);
      }
    }, PROJECT_ROUTE_DEBOUNCE_MS);
    return () => {
      live = false;
      clearTimeout(h);
    };
  }, [open, repoPath, fetcher]);
  return found;
}

/** What New starts on: the project's own route, else your default. */
export function routeForNew(projectRoute: string, yourDefault: string | undefined): string | undefined {
  return projectRoute || yourDefault;
}
