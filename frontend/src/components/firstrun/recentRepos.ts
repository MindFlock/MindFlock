/** The folders GET /api/repos/recent offers: the git projects found on this
 * computer, most recently changed first. Home's plan cards pick a project
 * from it (../home/PlanCards). */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";

/** One folder GET /api/repos/recent offers. */
export interface RecentRepo {
  path: string;
  name: string;
  is_git: boolean;
  source: string;
  /** The checked-out branch ("" for a plain folder). */
  branch: string;
  /** Epoch seconds; 0 when unknown. */
  changed_at: number;
  /** Its origin is on github.com. */
  github: boolean;
}

export interface RecentRepos {
  repos: RecentRepo[];
  home: string;
  /** Whether git is installed. */
  git: boolean;
}

export const RECENT_KEY = ["repos-recent"] as const;

/** GET /api/repos/recent, shared and kept a minute. */
export function useRecentRepos() {
  return useQuery(
    { queryKey: RECENT_KEY, queryFn: () => api<RecentRepos>("/api/repos/recent"), staleTime: 60_000 },
    queryClient
  );
}
