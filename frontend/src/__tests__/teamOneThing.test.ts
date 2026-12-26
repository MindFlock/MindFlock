/** A team is one thing (T-180, SPEC §5.2.2, OD-91; friction F13 and F21).
 *
 *  - the lead's chips: one per state, worst first, adding up to the workers;
 *    each chip opens the first worker in ITS state (the stopped chip opens
 *    the stopped worker, not the one that asks);
 *  - Close on a lead asks once, with two buttons that say what they do; the
 *    second closes the lead and its workers with one request and one Undo
 *    that reopens every one of them;
 *  - Pause team pauses at the end of each turn (the server's); Resume team is
 *    on the same menu;
 *  - Message the team… selects the team and opens the selection bar's line;
 *  - a team of four or fewer starts open on the rail, past four folded. */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import ROW from "../components/sidebar/SidebarRow.tsx?raw";
import TEAMTAB from "../components/grid/TeamTab.tsx?raw";
import PANE from "../components/grid/Pane.tsx?raw";

const toast = vi.fn();
const api = vi.fn();
const instApi = vi.fn();
vi.mock("../lib/toast", () => ({
  toast: (...a: unknown[]) => toast(...a),
  retractToast: vi.fn(),
}));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn(), confirmPop: vi.fn() }));
vi.mock("../lib/terminals", () => ({ focusTerm: vi.fn(), releaseTerms: vi.fn(), peekTerm: vi.fn() }));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: (...a: unknown[]) => api(...a),
  instApi: (...a: unknown[]) => instApi(...a),
}));

const { queryClient } = await import("../state/queries");
const { useUi } = await import("../state/store");
const TC = await import("../components/sidebar/TeamChips");
const TT = await import("../components/grid/TeamTab");
const SA = await import("../lib/sessionActions");
const { useSelectionPanel } = await import("../components/sidebar/SelectionBar");
const FF = await import("../lib/familyFold");
const { STATE_IDS } = await import("../words");

type StateId = import("../words").StateId;

const row = (title: string, o: Partial<Instance> = {}) => ({ title, status: "running", activity: "idle", ...o }) as Instance;

beforeEach(() => {
  toast.mockReset();
  api.mockReset();
  instApi.mockReset();
  useUi.setState({ bulkSelected: new Set(), bulkAnchor: null, bulkMode: false, railOrder: [], hidden: new Set(), ending: {} });
  queryClient.setQueryData(["instances"], []);
  SA.setTeamCloseAsk(null);
});

// ---- the lead's chips (F21) -----------------------------------------------------

describe("the lead's team chips", () => {
  const states: Record<string, StateId> = { "w-asks": "asks", "w-stop": "offline", "w-work": "working", "w-wait": "waiting" };
  const stateOf = (w: { title: string }) => states[w.title];

  it("1 stopped, 1 working and 1 waiting worker make three chips that add up to 3", () => {
    const workers = [row("w-work"), row("w-wait"), row("w-stop")];
    const chips = TC.teamChips(workers, stateOf);
    expect(chips.map((c) => c.state)).toEqual(["offline", "working", "waiting"]);
    expect(chips.reduce((n, c) => n + c.titles.length, 0)).toBe(3);
    // The stopped chip opens the stopped worker.
    expect(chips[0].titles[0]).toBe("w-stop");
  });

  it("each chip opens the first worker in its own state, never the one that asks", () => {
    const chips = TC.teamChips([row("w-asks"), row("w-stop")], stateOf);
    expect(chips.map((c) => [c.state, c.titles[0]])).toEqual([
      ["offline", "w-stop"],
      ["asks", "w-asks"],
    ]);
  });

  it("every state the table has lands in exactly one chip, so the counts always add up", () => {
    const workers = STATE_IDS.map((s) => row("w-" + s));
    const chips = TC.teamChips(workers, (w) => w.title.slice(2) as StateId);
    expect(chips.reduce((n, c) => n + c.titles.length, 0)).toBe(STATE_IDS.length);
    // Asleep and Moving share the Waits chip (and its icon).
    expect(chips.find((c) => c.state === "waiting")!.titles).toEqual(["w-waiting", "w-asleep", "w-moving"]);
    expect(chips.map((c) => c.state)).toEqual(["offline", "failed", "asks", "review", "paused", "working", "waiting", "idle", "landed"]);
  });

  it("a worker's chip state is its own row's state", () => {
    expect(TC.workerState(row("w", { activity: "working" }))).toBe("working");
  });

  it("draws one button per chip, its tooltip naming the sessions, its icon the state's", () => {
    const html = renderToStaticMarkup(
      createElement(TC.TeamChips, {
        workers: [row("w-work"), row("w-wait"), row("w-stop")],
        nameOf: (t: string) => t,
        onOpen: () => {},
        stateOf,
      }),
    );
    expect(html.match(/<button/g)).toHaveLength(3);
    expect(html).toContain('title="Agent closed · w-stop\nClick to open w-stop"');
    expect(html).toContain('data-icon="st-offline"');
    // Its own buttons, each a ui/Chip, never one target for all chips.
    expect(html.match(/class="ui-chip team-chip"/g)).toHaveLength(3);
  });

  it("sits on the lead row's line 1, before the fold, each chip opening its worker", () => {
    expect(ROW).toContain("<TeamChips workers={kids} nameOf={nameOf} onOpen={(t, e) => act(() => selectSession(t), e)} />");
    expect(ROW.indexOf("<TeamChips")).toBeLessThan(ROW.indexOf("{flockBtn}\n          <span className=\"row-end\">"));
  });

  it("a worker's card head names its lead", () => {
    expect(TC.inTeamWords("orchestrator")).toBe("in orchestrator\u2019s team");
  });
});

// ---- the fold: open at four or fewer ---------------------------------------------

describe("the fold", () => {
  it("is open at four workers or fewer, folded past that, the person's choice kept per team", () => {
    const none = new Set<string>();
    expect(FF.isFamilyFolded("lead", none, 3, none)).toBe(false);
    expect(FF.isFamilyFolded("lead", none, 4, none)).toBe(false);
    expect(FF.isFamilyFolded("lead", none, 5, none)).toBe(true);
    expect(FF.isFamilyFolded("lead", new Set(["lead"]), 9, none)).toBe(false);
    expect(FF.isFamilyFolded("lead", none, 2, new Set(["lead"]))).toBe(true);
    // An older caller with no count keeps the old rule.
    expect(FF.isFamilyFolded("lead", none)).toBe(true);
  });

  it("toggling a small team folds it and remembers that; toggling again opens it", () => {
    FF.useFamilyOpen.setState({ opened: new Set(), folded: new Set() });
    FF.useFamilyOpen.getState().toggle("lead", 3);
    expect(FF.useFamilyOpen.getState().folded.has("lead")).toBe(true);
    expect(FF.isFamilyFolded("lead", FF.useFamilyOpen.getState().opened, 3, FF.useFamilyOpen.getState().folded)).toBe(true);
    FF.useFamilyOpen.getState().toggle("lead", 3);
    expect(FF.isFamilyFolded("lead", FF.useFamilyOpen.getState().opened, 3, FF.useFamilyOpen.getState().folded)).toBe(false);
  });

  it("a folded team keeps its chips: they are drawn whatever the fold", () => {
    expect(ROW).toMatch(/\{kids\.length > 0 && !pending && !editing && \(\s*<TeamChips/);
  });
});

// ---- Close on a lead (F13) ----------------------------------------------------------

describe("Close on a lead", () => {
  const team = () => [row("orch"), row("w1", { parent: "orch" }), row("w2", { parent: "orch" }), row("w3", { parent: "orch" }), row("other")];

  it("asks once instead of closing, and closes a session with no workers at once", async () => {
    queryClient.setQueryData(["instances"], team());
    await SA.closeSession("orch");
    expect(SA.teamCloseAsk()).toBe("orch");
    expect(instApi).not.toHaveBeenCalled();
    SA.setTeamCloseAsk(null);
    instApi.mockResolvedValue({ title: "other", wiped: false, children: [] });
    await SA.closeSession("other");
    expect(SA.teamCloseAsk()).toBe(null);
    expect(instApi.mock.calls[0].slice(0, 2)).toEqual(["other", "/close"]);
  });

  it("says what each button does", () => {
    expect(TT.closeAskWords("orchestrator", 3)).toEqual({
      title: "Close orchestrator, and its 3 workers?",
      only: { label: "Close the lead only", sub: "Its 3 workers keep running as sessions of their own" },
      all: { label: "Close the lead and its 3 workers", sub: "All 4 close. One Undo brings them back" },
    });
  });

  it("neither button is Enter's target: the dialog has no verb", () => {
    const dlg = TEAMTAB.slice(TEAMTAB.indexOf("export function TeamCloseDialog"), TEAMTAB.indexOf("// ---- the Team tab"));
    expect(dlg).toContain("<Dialog");
    expect(dlg).not.toContain("verb=");
    expect(dlg).toContain("closeSession(lead, { leadOnly: true })");
    expect(dlg).toContain("closeTeam(lead)");
  });

  it("the tile's Close session… on a lead opens the same question, never a Confirm first", () => {
    expect(PANE).toContain("onClose: liveWorkersOf(title).length ? () => setTeamCloseAsk(title) : ask.onClose,");
  });

  it("Close the lead only closes the lead alone", async () => {
    queryClient.setQueryData(["instances"], team());
    instApi.mockResolvedValue({ title: "orch", wiped: false, children: ["w1", "w2", "w3"] });
    await SA.closeSession("orch", { leadOnly: true });
    expect(instApi.mock.calls.map((c) => c.slice(0, 2))).toEqual([["orch", "/close"]]);
  });

  it("Close the lead and its 3 workers closes 4 with one request, and one Undo reopens 4", async () => {
    queryClient.setQueryData(["instances"], team());
    let answer!: (v: unknown) => void;
    instApi.mockImplementation((_t: string, path: string) => {
      if (path === "/team/close") return new Promise((r) => (answer = r));
      return Promise.resolve({});
    });
    api.mockImplementation((path: string) => {
      if (path === "/api/recently-closed")
        return Promise.resolve(["orch", "w1", "w2", "w3"].map((t, i) => ({ id: "id-" + t, title: t, closed_at: i, exists: true })));
      if (path.endsWith("/reopen")) return Promise.resolve({ title: path.split("/")[3].replace(/^id-/, "") });
      return Promise.resolve([]);
    });
    const done = TT.closeTeam("orch");
    // At the click: the four rows are gone, one request is on its way.
    const titles = () => (queryClient.getQueryData<Instance[]>(["instances"]) || []).map((i) => i.title);
    expect(titles()).toEqual(["other"]);
    expect(instApi.mock.calls.filter((c) => c[1] === "/team/close")).toHaveLength(1);
    const [said, opts] = toast.mock.calls[0];
    expect(said).toBe("Closed 4 sessions");
    expect(opts.action.label).toBe("Undo");
    answer({ ok: true, team: ["orch", "w1", "w2", "w3"], ended: ["orch", "w1", "w2", "w3"].map((t) => ({ title: t, wiped: false, children: [] })), in_use: {}, failed: {}, left: [] });
    await done;
    opts.action.onClick();
    await vi.waitFor(() => expect(api.mock.calls.filter((c) => String(c[0]).endsWith("/reopen"))).toHaveLength(4));
    const reopened = api.mock.calls.map((c) => String(c[0])).filter((p) => p.endsWith("/reopen")).sort();
    expect(reopened).toEqual(["id-orch", "id-w1", "id-w2", "id-w3"].map((id) => "/api/recently-closed/" + id + "/reopen"));
  });

  it("a worker left alone is named, with why", async () => {
    queryClient.setQueryData(["instances"], team());
    instApi.mockResolvedValue({
      ok: true,
      ended: ["orch", "w1", "w2"].map((t) => ({ title: t, wiped: false, children: [] })),
      failed: {},
      in_use: {},
      left: [{ title: "w3", why: "is being moved to mac-mini, so it is left alone" }],
    });
    api.mockResolvedValue([]);
    await TT.closeTeam("orch");
    const said = toast.mock.calls.map((c) => String(c[0]));
    expect(said).toContain("w3 is being moved to mac-mini, so it is left alone");
    expect(said.join(" ")).not.toMatch(/\bdevice\b/);
  });
});

// ---- Pause team, Resume team, Message the team… ---------------------------------------

describe("the lead's menu: Team · N workers ›", () => {
  it("has Pause team, Message the team…, The team's result and Close the team…", () => {
    const list = [row("orch"), row("w1", { parent: "orch", activity: "working" }), row("w2", { parent: "orch" })];
    const ids = TT.teamMenuEntries("orch", list).map((e) => ("id" in e ? e.id : "|"));
    expect(ids).toEqual(["team-pause", "team-message", "team-result", "|", "team-close"]);
    const pause = TT.teamMenuEntries("orch", list)[0] as { label: string; disabled?: string; sub?: string };
    expect(pause.label).toBe("Pause team");
    expect(pause.disabled).toBeUndefined();
    expect(pause.sub).toContain("end of its turn");
  });

  it("offers Resume team on the same menu once one is paused or about to pause", () => {
    const list = [row("orch"), row("w1", { parent: "orch", status: "paused" }), row("w2", { parent: "orch", activity: "working" })];
    const entries = TT.teamMenuEntries("orch", list, { pausing: new Set(["w2"]) });
    const ids = entries.map((e) => ("id" in e ? e.id : "|"));
    expect(ids.slice(0, 2)).toEqual(["team-pause", "team-resume"]);
    // Nobody left working once w2 is about to pause.
    expect((entries[0] as { disabled?: string }).disabled).toBe("nobody is working");
  });

  it("a guest gets the team's result and nothing that acts", () => {
    const list = [row("orch"), row("w1", { parent: "orch", activity: "working" })];
    const ids = TT.teamMenuEntries("orch", list, { guest: true }).map((e) => ("id" in e ? e.id : "|"));
    expect(ids).toEqual(["team-open"]);
  });

  it("Pause team asks the server to pause each working one at the end of its turn", async () => {
    queryClient.setQueryData(["instances"], [row("orch"), row("w1", { parent: "orch", activity: "working" })]);
    instApi.mockResolvedValue({ pausing: ["w1"], left: [], not_working: ["orch"], failed: [] });
    api.mockResolvedValue([]);
    await TT.pauseTeam("orch");
    expect(instApi.mock.calls[0]).toEqual(["orch", "/team/pause", { method: "POST" }]);
    expect(String(toast.mock.calls[0][0])).toBe("w1 pauses at the end of its turn. Nothing is lost");
    expect(TT.useTeamPausing.getState().pausing.has("w1")).toBe(true);
    instApi.mockResolvedValue({ resumed: [], kept_going: ["w1"], left: [], failed: [] });
    await TT.resumeTeam("orch");
    expect(instApi.mock.calls[1]).toEqual(["orch", "/team/resume", { method: "POST" }]);
    expect(TT.useTeamPausing.getState().pausing.has("w1")).toBe(false);
  });

  it("Message the team… selects the lead and its workers and opens the selection bar's line", () => {
    queryClient.setQueryData(["instances"], [row("orch"), row("w1", { parent: "orch" }), row("w2", { parent: "orch" }), row("x")]);
    TT.messageTeam("orch");
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["orch", "w1", "w2"]);
    expect(useSelectionPanel.getState().panel).toBe("message");
  });

  it("the rail row's menu gets the Team item on a lead, and only on a lead", () => {
    queryClient.setQueryData(["instances"], [row("orch"), row("w1", { parent: "orch" }), row("w2", { parent: "orch" }), row("w3", { parent: "orch" })]);
    const model = { groups: [{ id: "session" as const, label: "Session", items: [] }], more: [] };
    const got = TT.withTeamItem(model, row("orch"));
    const item = got.groups[0].items[0];
    expect(item.label).toBe("Team \u00b7 3 workers");
    expect((item.submenu || []).map((e) => ("id" in e ? e.id : "|"))).toContain("team-close");
    expect(TT.withTeamItem(model, row("w1", { parent: "orch" }))).toBe(model);
  });
});

// ---- the Team tab's change list ----------------------------------------------------

describe("the team's changes", () => {
  it("a file two workers changed is marked as changed by both", () => {
    expect(TT.changedByWords(["worker-ui", "worker-api"], (t) => t)).toBe("changed by worker-ui and worker-api");
    expect(TT.changedByWords(["worker-ui"], (t) => t)).toBe("");
  });

  it("says the workers by state with the table's words", () => {
    const line = TT.teamStatesLine([row("a"), row("b"), row("c")], (w) => (w.title === "a" ? "offline" : w.title === "b" ? "working" : "waiting"));
    expect(line).toBe("1 agent closed, 1 working, 1 waits");
  });
});
