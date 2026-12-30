/**
 * Reports (T-160, SPEC §5.8): `#reports/<tab>`, five tabs, the Projects
 * table (a row opens Work narrowed to it; without GitHub the checks column
 * says "Connect GitHub to see checks"), Sent back, Export (CSV), and the old
 * doors — the Workflow and Usage Optimizer commands — opening the tabs. The
 * markup is SSR (vitest runs in node).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import { useUi } from "../state/store";
import { queryClient } from "../state/queries";
import { REPORTS_TABS, REPORTS_TAB_LABEL, openReports, parseReportsHash, reportsHash, useReportsTab } from "../components/reports/address";
import { checksCell, csvField, prsFailingCell, projectsCsv, sbShare, sentBackCell, toCsv, verifyCell, type ProjectRow, type ProjectsAnswer, type SentBack } from "../components/reports/reportsModel";
import { PROJECTS_KEY, csvFileName } from "../components/reports/reportsData";
import { ProjectsBody } from "../components/reports/ProjectsTab";
import { SentBackBody } from "../components/reports/SentBackTab";
import { accountChoices } from "../components/reports/UsageTab";
import { reportsActions } from "../components/reports/actions";
import { parseViewHash, viewHash } from "../lib/surfaceHash";
import { runCommand } from "../extensions/host";
import "../components/reports/ReportsDoor";

const NOW = 1_766_000_000;

function row(over: Partial<ProjectRow> = {}): ProjectRow {
  return {
    name: "acme-api",
    github: { state: "no_token", why: "Connect GitHub to see checks", url: "", slug: "" },
    branch: "",
    checks: null,
    checks_why: "",
    last_merge: { at: NOW - 3 * 86400, number: null, url: null },
    merged_week: 1,
    merged_weeks: [0, 0, 0, 0, 0, 0, 0, 1],
    merges_from: "mindflock",
    sent_back: { rejected: 2, judged: 8 },
    median_to_commit: 2100,
    p90_to_commit: 3000,
    median_active_to_commit: 1500,
    committed: 4,
    in_progress: 1,
    prs_open: null,
    prs_failing: null,
    verify: { passed: 3, failed: 1 },
    couldnt_do: 2,
    ...over,
  };
}

beforeEach(() => {
  useReportsTab.setState({ tab: "projects", project: "" });
  useUi.getState().setView("grid");
});

describe("the address", () => {
  it("has five tabs, Projects first", () => {
    expect(REPORTS_TABS).toEqual(["projects", "work", "sent-back", "usage", "couldnt-do"]);
    expect(REPORTS_TABS.map((t) => REPORTS_TAB_LABEL[t])).toEqual(["Repositories", "Work", "Sent back", "Usage", "Couldn't do"]);
  });

  it("round-trips #reports/<tab>, Work's project included", () => {
    for (const tab of REPORTS_TABS) expect(parseReportsHash(reportsHash({ tab }))).toEqual({ tab });
    expect(reportsHash({ tab: "work", project: "acme api" })).toBe("#reports/work/acme%20api");
    expect(parseReportsHash("#reports/work/acme%20api")).toEqual({ tab: "work", project: "acme api" });
    expect(parseReportsHash("#reports/nonsense")).toEqual({ tab: "projects" });
    expect(parseReportsHash("#routes")).toBeNull();
  });

  it("is the main view's own address", () => {
    openReports("sent-back");
    expect(useUi.getState().view).toBe("reports");
    expect(viewHash({ view: "reports", skyMode: useUi.getState().skyMode, focused: null })).toBe("#reports/sent-back");
    expect(parseViewHash("#reports/usage")).toMatchObject({ view: "reports", at: { tab: "usage" } });
  });
});

describe("Projects", () => {
  it("without GitHub, the checks column says so and nothing errors", () => {
    expect(checksCell(row()).text).toBe("Connect GitHub to see checks");
    expect(checksCell(row({ github: { state: "no_remote", why: "", url: "", slug: "" } })).text).toBe("Not on GitHub");
    expect(checksCell(row({ github: { state: "no_copy", why: "", url: "", slug: "" } })).text).toBe("Not on this computer");
    expect(prsFailingCell(row())).toBe("—");
    const html = renderToStaticMarkup(createElement(ProjectsBody, { data: { now: NOW, devices: ["here"], weeks: 8, projects: [row()] }, open: () => {} }));
    expect(html).toContain("Connect GitHub to see checks");
    expect(html).toContain("25% · 2 of 8");
  });

  it("shows one row per project, and a row opens Work narrowed to it", () => {
    const data: ProjectsAnswer = { now: NOW, devices: ["here"], weeks: 8, projects: [row(), row({ name: "acme-web" })] };
    const html = renderToStaticMarkup(createElement(ProjectsBody, { data, open: () => {} }));
    expect(html.match(/<tr[^>]*rpt-click/g)?.length).toBe(2);
    // The page's own open: the Work tab, narrowed.
    openReports("work", { project: "acme-web" });
    expect(useReportsTab.getState()).toMatchObject({ tab: "work", project: "acme-web" });
    expect(useUi.getState().view).toBe("reports");
  });

  it("with GitHub, takes its checks and failing pull requests", () => {
    const gh = row({ github: { state: "connected", why: "", url: "https://github.com/acme/acme-api", slug: "acme/acme-api" }, checks: "failed", prs_failing: 1, prs_open: 4 });
    expect(checksCell(gh)).toEqual({ text: "failing", tone: "danger" });
    expect(prsFailingCell(gh)).toBe("1");
  });

  it("words its cells plainly", () => {
    expect(sentBackCell(row({ sent_back: { rejected: 0, judged: 0 } }))).toBe("—");
    expect(verifyCell(row({ verify: { passed: 0, failed: 1 } }))).toEqual({ passed: "", failed: "1 failed" });
    expect(verifyCell(row({ verify: { passed: 0, failed: 0 } }))).toEqual({ passed: "—", failed: "" });
  });
});

describe("Sent back", () => {
  it("keeps the old card's numbers and words", () => {
    const span = (rejected: number, judged: number) => ({ end: NOW, rejected, judged, rate: judged ? rejected / judged : null, enough: judged >= 5 });
    const sb: SentBack = {
      weeks: [span(1, 6), span(2, 9)],
      current: span(2, 9),
      previous: span(1, 6),
      total: span(3, 15),
      trend: "up",
      advise: false,
      min_sample: 5,
      repos: [{ repo: "/src/acme-api", name: "acme-api", rejected: 3, judged: 15 }],
      notes: [{ note: "Add a test for it.", kind: "sent_back", session: "s1", repo: "/src/acme-api", surface: "check", ts: NOW }],
    };
    expect(sbShare(sb.current)).toBe("2 of 9 sent back (22%)");
    const html = renderToStaticMarkup(createElement(SentBackBody, { sb }));
    expect(html).toContain("2 of 9 sent back (22%)");
    expect(html).toContain("Up from last week.");
    expect(html).toContain("acme-api");
    expect(html).toContain("Add a test for it.");
  });
});

describe("Usage", () => {
  it("offers an account switch: every account of every agent", () => {
    const agents = [
      { agent: "claude", name: "Claude", accounts: [{ key: "personal", name: "Personal" }, { key: "work", name: "Work" }] },
      { agent: "codex", name: "Codex", accounts: [{ key: "default", name: "" }] },
    ] as unknown as Parameters<typeof accountChoices>[0];
    expect(accountChoices(agents)).toEqual([
      { value: "claude:personal", label: "Personal (Claude)", agent: "claude", account: "personal" },
      { value: "claude:work", label: "Work (Claude)", agent: "claude", account: "work" },
      { value: "codex", label: "Codex", agent: "codex", account: "" },
    ]);
  });
});

describe("Export (CSV)", () => {
  it("guards spreadsheet formulas and quotes what needs it", () => {
    expect(csvField("=HYPERLINK(1)")).toBe("'=HYPERLINK(1)");
    expect(csvField('a "b", c')).toBe('"a ""b"", c"');
    expect(toCsv([["a", 1], [null, "x"]])).toBe("a,1\r\n,x\r\n");
  });

  it("writes one row per project under a header", () => {
    const rows = projectsCsv([row(), row({ name: "acme-web" })]);
    expect(rows[0][0]).toBe("Project");
    expect(rows.slice(1).map((r) => r[0])).toEqual(["acme-api", "acme-web"]);
    expect(rows[1][1]).toBe("Connect GitHub to see checks");
    expect(csvFileName("projects", new Date(2026, 11, 24))).toBe("mindflock-projects-2026-12-24.csv");
  });
});

describe("the doors", () => {
  it("the old Workflow and Usage Optimizer commands open the Work and Usage tabs", async () => {
    await runCommand("workflow", "workflow.open");
    expect(useUi.getState().view).toBe("reports");
    expect(useReportsTab.getState().tab).toBe("work");
    useUi.getState().setView("grid");
    await runCommand("optimizer", "optimizer.open");
    expect(useUi.getState().view).toBe("reports");
    expect(useReportsTab.getState().tab).toBe("usage");
  });

  it("the top box finds Numbers (Reports, now Projects' Numbers tab), its tabs and 'How is <project> doing'", () => {
    queryClient.setQueryData(PROJECTS_KEY, { now: NOW, devices: [], weeks: 8, projects: [row()] });
    const labels = reportsActions().map((a) => a.label);
    expect(labels).toEqual(expect.arrayContaining(["Numbers", "Numbers: Sent back", "Numbers: Usage", "How is acme-api doing"]));
    reportsActions()
      .find((a) => a.label === "How is acme-api doing")!
      .run();
    expect(useReportsTab.getState()).toMatchObject({ tab: "work", project: "acme-api" });
    queryClient.removeQueries({ queryKey: PROJECTS_KEY });
  });

  it("are wired where the ticket puts them", () => {
    expect(code("components/palette/CommandPalette.tsx")).toContain("reportsActions()");
    expect(code("components/usage/UsagePopover.tsx")).toMatch(/Am I using my plan well\?[\s\S]{0,120}openReports\("usage"\)/);
    expect(code("components/decisions/DecisionsView.tsx")).toContain('<ReportsLink tab="sent-back"');
    expect(code("App.tsx")).toContain("<ReportsSlot />");
    // The one lazy chunk stays the Canvas: Reports is imported statically.
    expect(code("App.tsx")).not.toMatch(/lazy\([^)]*reports/i);
  });
});
