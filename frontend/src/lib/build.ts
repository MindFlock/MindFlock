/** Which build this server is running (GET /api/version `{version, commit}`):
 * what Settings › Updates says after the version and what the bottom bar's
 * computer button says in its hover, so a person can read off any window
 * which build they are on. Read once; a new build restarts the page. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

export interface BuildInfo {
  version?: string;
  commit?: string;
}

/** A commit as people quote it: its first 7 characters ("" when unknown). */
export function shortCommit(commit: string | null | undefined): string {
  const c = (commit || "").trim();
  return /^[0-9a-f]{7,40}$/i.test(c) ? c.slice(0, 7).toLowerCase() : "";
}

/** "MindFlock 1.36.0, build 0123456" — what is known of it, "" for nothing. */
export function buildWords(b: BuildInfo | null | undefined): string {
  const v = (b?.version || "").trim();
  const c = shortCommit(b?.commit);
  if (!v && !c) return "";
  return "MindFlock" + (v ? " " + v : "") + (c ? ", build " + c : "");
}

export function useBuild(): BuildInfo | null {
  const q = useQuery({
    queryKey: ["version"],
    queryFn: () => api<BuildInfo>("/api/version"),
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  });
  return q.isError ? null : q.data || null;
}
