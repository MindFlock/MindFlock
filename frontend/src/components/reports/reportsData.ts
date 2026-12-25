/** Reports' data: the queries the tabs (and the doors: the top box, the How
 * it's doing card) share, and Export — each tab says what its CSV is as it
 * draws, and the page's Export downloads the one on screen. */

import { useQuery } from "@tanstack/react-query";
import { create } from "zustand";
import { api } from "../../api/client";
import type { ReportsTab } from "./address";
import { toCsv, type OptSummary, type ProjectsAnswer, type SentBack } from "./reportsModel";

export const PROJECTS_KEY = ["reports", "projects"] as const;

export function projectsQuery() {
  return {
    queryKey: PROJECTS_KEY,
    queryFn: async () => {
      const r = await api<ProjectsAnswer>("/api/reports/projects");
      if (r && r.error) throw new Error(r.error);
      return r;
    },
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: false,
  };
}

/** One row per project (GET /api/reports/projects). */
export function useProjects(enabled = true) {
  return useQuery({ ...projectsQuery(), enabled });
}

/** The Sent back numbers (GET /api/workflow/sent-back). */
export function useSentBack() {
  return useQuery({
    queryKey: ["reports", "sent-back"],
    queryFn: async () => {
      const r = await api<SentBack>("/api/workflow/sent-back");
      if (r && r.error) throw new Error(r.error);
      return r;
    },
    refetchInterval: 60_000,
    retry: false,
  });
}

/** The Usage Optimizer (GET /api/optimizer/summary). */
export function useOptimizer(range: string) {
  return useQuery({
    queryKey: ["reports", "optimizer", range],
    queryFn: async () => {
      const r = await api<OptSummary>("/api/optimizer/summary?range=" + encodeURIComponent(range));
      if (r && r.error) throw new Error(r.error);
      return r;
    },
    refetchInterval: 60_000,
    retry: false,
  });
}

// ---- Export -----------------------------------------------------------------------

type Csv = { name: string; rows: string[][] };
export const useReportCsv = create<Partial<Record<ReportsTab, Csv>>>(() => ({}));

/** A tab's CSV as it stands (the page's Export reads it). */
export function setReportCsv(tab: ReportsTab, name: string, rows: string[][]) {
  useReportCsv.setState({ [tab]: { name, rows } });
}

/** "mindflock-work-2026-12-24.csv". */
export function csvFileName(name: string, now = new Date()): string {
  const day = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0") + "-" + String(now.getDate()).padStart(2, "0");
  return "mindflock-" + name.replace(/[^a-z0-9._-]+/gi, "-") + "-" + day + ".csv";
}

/** Download a tab's CSV. */
export function exportCsv(tab: ReportsTab): boolean {
  const csv = useReportCsv.getState()[tab];
  if (!csv || csv.rows.length < 2) return false;
  const blob = new Blob([toCsv(csv.rows)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = csvFileName(csv.name);
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return true;
}
