/** The whole-day judge's small joins (faults 13, 14, 18, 19, 20): each
 * wording rule held where a scan or a render can hold it.
 *
 *   14  Sleep tells one story: "Wakes on your next message" in the row menu,
 *       the action table, the pane, the words table and the phone; nothing
 *       says opening it wakes it.
 *   18  The row's ⋯ is twelve rows, not nineteen: the rare ones under More,
 *       the three moves as one "Move to ›"; no "Dock as a tile" in a narrow
 *       window; no "two answers" on a card that may have three.
 *   19  Said once: Home's computer in its header, a held choice's computer
 *       and its repeated why, a one-session offer.
 *   13  Projects: no finish line says so with its one press.
 *   20  A diff in a small tile: one toolbar row; the effect line never
 *       beside the button it names. */

/// <reference types="vite/client" />
import MENU_TS from "../lib/sessionMenu.ts?raw";
import TABLE_TS from "../lib/sessionActionTable.ts?raw";
import STATE_TS from "../lib/sessionState.ts?raw";
import GENERAL_TSX from "../components/settings/screens/General.tsx?raw";
import PANE_STATUS_TSX from "../components/grid/PaneStatus.tsx?raw";
import WORDS_JSON from "../words/words.json?raw";
import HOME_CSS from "../components/home/home.css?raw";
import DECISIONS_TSX from "../components/decisions/DecisionsView.tsx?raw";
import FIRST_SORT_TSX from "../components/projects/FirstSort.tsx?raw";
import PROJECT_VIEW_TSX from "../components/projects/ProjectView.tsx?raw";
import FINISH_LINE_TSX from "../components/projects/FinishLine.tsx?raw";
import DIFF_TAB_TSX from "../components/grid/DiffTab.tsx?raw";
import CARD_CSS from "../components/decisions/DecisionCard.css?raw";
import MOBILE_JS from "../../../backend/web/static/mobile.js?raw";
import SCHEMA_PY from "../../../backend/config/settings_schema.py?raw";
import HOME_AGENT_PY from "../../../backend/web/core/home_agent.py?raw";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Caps, Instance } from "../api/types";
import type { MenuEntry, MenuItem } from "../components/ui/Menu";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn(), confirmPop: vi.fn() }));
vi.mock("../lib/terminals", async (orig) => ({ ...((await orig()) as object), focusTerm: vi.fn(), releaseTerms: vi.fn() }));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: () => new Promise(() => {}),
}));

const { actionCtx, sessionAction } = await import("../lib/sessionActionTable");
const { STOP_LINES } = await import("../lib/sessionMenu");
const { sessionMenu } = await import("../components/sidebar/verifyMenu");
const { sessionMenuEntries } = await import("../components/sidebar/SessionMenu");
const { queryClient } = await import("../state/queries");
const { heldRows } = await import("../components/home/homeActs");
const { HomeTop } = await import("../components/home/HomePane");
const { offerHead } = await import("../components/projects/FirstSort");

const FILES: Record<string, string> = {
  "lib/sessionMenu.ts": MENU_TS,
  "lib/sessionActionTable.ts": TABLE_TS,
  "lib/sessionState.ts": STATE_TS,
  "components/settings/screens/General.tsx": GENERAL_TSX,
  "components/grid/PaneStatus.tsx": PANE_STATUS_TSX,
  "words/words.json": WORDS_JSON,
  "components/home/home.css": HOME_CSS,
  "components/decisions/DecisionsView.tsx": DECISIONS_TSX,
  "components/projects/FirstSort.tsx": FIRST_SORT_TSX,
  "components/projects/ProjectView.tsx": PROJECT_VIEW_TSX,
  "components/projects/FinishLine.tsx": FINISH_LINE_TSX,
  "components/grid/DiffTab.tsx": DIFF_TAB_TSX,
  "components/decisions/DecisionCard.css": CARD_CSS,
};
const REPO: Record<string, string> = {
  "backend/web/static/mobile.js": MOBILE_JS,
  "backend/config/settings_schema.py": SCHEMA_PY,
  "backend/web/core/home_agent.py": HOME_AGENT_PY,
};
const read = (rel: string) => FILES[rel] ?? "";
const repo = (rel: string) => REPO[rel] ?? "";

const CAPS: Caps = { git: true, tailscale: true, ticketing: true, github: true };
const items = (es: MenuEntry[]) => es.filter((e): e is MenuItem => e.kind !== "group");

/** A running session with a branch and work to ship: the judge's row. */
function rowEntries(o: Partial<Instance> = {}) {
  const inst = {
    title: "worker-api",
    status: "running",
    branch: "me/worker-api",
    path: "/w/acme-api/worker-api",
    git_repo: true,
    started: true,
    diff_stat: { files: 2, additions: 10, deletions: 1, uncommitted: { files: 0, additions: 0, deletions: 0 } },
    ...o,
  } as unknown as Instance;
  return sessionMenuEntries({ model: sessionMenu(inst, actionCtx(inst.title, { inst, caps: CAPS })), name: inst.title });
}

describe("14: Sleep tells one story", () => {
  it("the row menu, the action table and the words table say your next message wakes it", () => {
    expect(STOP_LINES.sleep).toContain("Wakes on your next message");
    expect(sessionAction("sleep").note).toContain("your next message wakes it");
    const words = JSON.parse(read("words/words.json")) as { actions: Array<{ id: string; consequence: string | null }> };
    expect(words.actions.find((a) => a.id === "sleep")?.consequence).toContain("Wakes on your next message");
    // The pane says it once, in its status line (tileState), not again in the body.
    expect(read("components/grid/PaneStatus.tsx")).not.toContain('line={review ?');
  });

  it("no page, no phone file and no help says opening it wakes it", () => {
    const opening = /opening (it|the session)[^.\n]{0,40}wakes|wakes? (it )?when (you )?open|wake when you open/i;
    const files = [
      "lib/sessionMenu.ts",
      "lib/sessionActionTable.ts",
      "lib/sessionState.ts",
      "components/settings/screens/General.tsx",
      "components/grid/PaneStatus.tsx",
    ];
    for (const f of files) expect(read(f), f).not.toMatch(/Opening it wakes it|opening it or sending it anything|wakes when you open|wake when you open/);
    for (const f of ["backend/web/static/mobile.js", "backend/config/settings_schema.py", "backend/web/core/home_agent.py"])
      expect(repo(f), f).not.toMatch(opening);
  });

  it("the phone opens a sleeper without attaching its agent terminal, and attaches once it is awake", () => {
    const m = repo("backend/web/static/mobile.js");
    expect(m).toContain('var ASLEEP_LINE = "Asleep. Wakes on your next message";');
    expect(m).toContain("if (agentAsleep(current)) { awaitingReady = current; setStatus(ASLEEP_LINE); return; }");
    expect(m).toMatch(/function attachWhenReady\(\) \{[\s\S]*?if \(agentAsleep\(current\)\) return;[\s\S]*?connect\(\);/);
  });
});

describe("18: the row's ⋯ is short, one name per thing", () => {
  it("draws twelve rows or fewer with More, not nineteen", () => {
    queryClient.setQueryData(["devices"], { devices: [{ device: "mac-mini", connected: true }] });
    try {
      const top = items(rowEntries());
      expect(top.length).toBeLessThanOrEqual(13); // twelve and More
      const labels = top.map((i) => i.label);
      expect(labels).toContain("More");
      expect(labels).toContain("Sleep");
      for (const rare of ["Queue prompt…", "Pause session", "Open in new window", "Verify steps…", "Couldn’t do this…"])
        expect(labels, rare).not.toContain(rare);
      const more = top.find((i) => i.id === "more")!.submenu!;
      const inMore = items(more).map((i) => i.label);
      for (const rare of ["Queue prompt…", "Pause session", "Verify steps…"]) expect(inMore, rare).toContain(rare);
    } finally {
      queryClient.removeQueries({ queryKey: ["devices"] });
    }
  });

  it("draws the three moves as one Move to: your computers, then A folder… and Another project…", () => {
    queryClient.setQueryData(["devices"], { devices: [{ device: "mac-mini", connected: true }] });
    try {
      const top = items(rowEntries());
      const labels = top.map((i) => i.label);
      expect(labels.filter((l) => l.startsWith("Move to"))).toEqual(["Move to"]);
      expect(labels).not.toContain("Move to a folder…");
      expect(labels).not.toContain("Move to repo…");
      const sub = items(top.find((i) => i.id === "move-to")!.submenu!).map((i) => i.label);
      expect(sub.slice(-2)).toEqual(["A folder…", "Another project…"]);
      expect(sub.length).toBeGreaterThan(2); // a computer comes first
    } finally {
      queryClient.removeQueries({ queryKey: ["devices"] });
    }
  });

  it("Pause and Sleep each say what is different about them", () => {
    expect(STOP_LINES.pause).toMatch(/until you press Resume/);
    expect(STOP_LINES.sleep).toMatch(/free memory\. Wakes on your next message/);
  });

  it("a narrow window has no Dock as a tile", () => {
    expect(read("components/home/home.css")).toMatch(/@media \(max-width: 700px\) \{\s*\.home-place \{\s*display: none;/);
  });

  it("Needs you's help never counts a card's answers", () => {
    expect(read("components/decisions/DecisionsView.tsx")).not.toMatch(/two answers/);
  });
});

describe("19: said once", () => {
  const host = {
    computer: "studio",
    this_computer: true,
    on: true,
    computers: [
      { name: "studio", this_computer: true, on: true, can_host: true },
      { name: "mac-mini", this_computer: false, on: true, can_host: true },
    ],
  };
  it("Home's header names its own computer once", () => {
    const html = renderToStaticMarkup(createElement(HomeTop, { host: host as never, agent: { enabled: false } as never }));
    expect(html).toContain("Lives on this computer");
    expect(html.split(">studio<").length - 1).toBe(0);
    expect(html).toContain("mac-mini");
    // The other computers come after "Linked:", so "mac-mini" never reads as
    // the name of the computer Home lives on (second desktop walk).
    const text = html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
    expect(text).toMatch(/Lives on this computer .*Linked: .*mac-mini/);
    const alone = renderToStaticMarkup(
      createElement(HomeTop, { host: { ...host, computers: [] } as never, agent: { enabled: false } as never }),
    );
    expect(alone).not.toContain("Linked:");
  });

  it("a held choice drops the computer they all share and the why that repeats its label", () => {
    const rows = heldRows([
      { label: "orchestrator · studio", to: { kind: "session", why: "It is the session you have open" } },
      { label: "A new session · studio", to: { kind: "new", why: "A new session in acme-web" } },
    ] as never);
    expect(rows).toEqual([
      { label: "orchestrator", why: "It is the session you have open" },
      { label: "A new session", why: "in acme-web" },
    ]);
    const mixed = heldRows([
      { label: "api · studio", to: { kind: "session" } },
      { label: "api · mac-mini", to: { kind: "session" } },
    ] as never);
    expect(mixed.map((r) => r.label)).toEqual(["api · studio", "api · mac-mini"]);
  });

  it("the first sort says how many of your sessions its offers cover", async () => {
    // The desktop walk: "Your sessions look like 3 pieces of work" with 7
    // open (only the newest sessions alone are offered).
    const { sortLede } = await import("../components/projects/FirstSort");
    const one = { sessions: [{}] } as never;
    const two = { sessions: [{}, {}] } as never;
    expect(sortLede([one, one, one], 0, 7)).toBe("Of your 7 sessions, 3 look like 3 pieces of work.");
    expect(sortLede([two, one], 0, 3)).toBe("Your sessions look like 2 pieces of work.");
    expect(sortLede([one], 0, 4)).toBe("Of your 4 sessions, 1 looks like 1 piece of work.");
    expect(sortLede([one, one], 1, 9)).toBe("Left to sort: 2 pieces of work.");
    // Before the list has come: as before.
    expect(sortLede([one, one], 0, 0)).toBe("Your sessions look like 2 pieces of work.");
  });

  it("the finish line says who proposed it, truly", async () => {
    // The desktop walk: MindFlock's own line from the first prompt read
    // "proposed by fix-broken-footer-links’s agent".
    const { provenance } = await import("../components/projects/FinishLine");
    const page = (from: string[], session: string | null, agreed = false) =>
      ({ finish_line: { proposed_by: { session, from }, agreed, agreed_words: "" } }) as never;
    expect(provenance(page(["prompt"], "footer-links"))).toBe("proposed from your first prompt · not agreed yet");
    expect(provenance(page(["report"], "footer-links"))).toBe("proposed from footer-links’s reports · not agreed yet");
    expect(provenance(page(["prompt", "report"], "footer-links", true))).toBe(
      "proposed from your first prompt and from footer-links’s reports · agreed by you"
    );
    expect(provenance(page([], "footer-links"))).toBe("proposed by footer-links’s agent · not agreed yet");
    expect(provenance(page([], null))).toBe("not agreed yet");
  });

  it("an offer of one session reads right", () => {
    expect(offerHead({ sessions: [{}] } as never)).toBe("This session looks like a piece of work of its own:");
    expect(offerHead({ sessions: [{}, {}, {}] } as never)).toBe("These 3 sessions look like one piece of work:");
  });

  it("keeping a project in the first sort says so once: the Kept line, no toast", () => {
    const src = read("components/projects/FirstSort.tsx");
    expect(src).toContain("onClick={() => void a.keep(last, true)}");
    expect(src).toContain("if (!quiet) toast(");
  });

  it("keeping the last group opens its page, where its finish line asks", () => {
    const src = read("components/projects/FirstSort.tsx");
    expect(src).toContain("last={offers.length === 1}");
    expect(src).toContain("if (open) openProjects({ id: p.id });");
  });
});

describe("13: Projects, no finish line", () => {
  it("the lede carries the one press; the When line and the empty Finish line section go", () => {
    const view = read("components/projects/ProjectView.tsx");
    expect(view).toContain("Propose a finish line");
    expect(view).toContain('page.estimate && !(none && page.estimate.kind === "no_finish")');
    expect(read("components/projects/FinishLine.tsx")).toContain("if (none && !editing && onEditing) return null;");
  });
});

describe("20: a diff in a small tile", () => {
  it("draws no Split / Unified switch under Split's width, and Collapse all only for two files or more", () => {
    const src = read("components/grid/DiffTab.tsx");
    expect(src).toContain('const layoutShown = !(width > 0 && width < SPLIT_MIN_PX) || mode === "split";');
    expect(src).toContain("{segments.length > 1 && (");
  });

  it("the effect line has a row of its own above the answers on a mid-size tile", () => {
    expect(read("components/decisions/DecisionCard.css")).toMatch(
      /@container \(min-width: 460px\) \{\s*\.dcc \{\s*grid-template-areas:[^;]*"\. eff eff eff"\s*"\. acts acts acts"/,
    );
  });
});
