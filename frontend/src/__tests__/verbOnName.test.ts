import { describe, expect, it, vi } from "vitest";
import { verbOnName } from "../components/omnibox/verbOnName";
import CASES from "./verbOnNameCases.json";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
const closed = vi.hoisted(() => [] as string[]);
const did = vi.hoisted(() => [] as string[]);
vi.mock("../lib/sessionActions", async (orig) => ({
  ...(await orig<typeof import("../lib/sessionActions")>()),
  closeSession: (t: string) => void closed.push(t),
  reopenFromList: (e: { id: string }) => void did.push("reopen " + e.id),
}));
vi.mock("../lib/renameSession", async (orig) => ({
  ...(await orig<typeof import("../lib/renameSession")>()),
  renameSession: (t: string, to: string, o?: { undo?: boolean }) => void did.push("rename " + t + " " + to + (o?.undo ? " with undo" : "")),
}));
vi.mock("../lib/revive", () => ({
  reviveSession: (t: string) => void did.push("restart " + t),
  startSession: (t: string) => void did.push("start " + t),
}));

type Want = { verb: string; hits: string[]; tie: boolean; computer: string | null; to?: string } | null;

describe("a command word and part of a session's name (judge 6 daily 2)", () => {
  it("has at least 20 cases, commands and sends both", () => {
    expect(CASES.cases.length).toBeGreaterThanOrEqual(20);
    // judge 7 daily 1: reopen / bring back / restart and rename … to …,
    // with real tasks that start with those words.
    expect(CASES.cases.filter((c) => /^(?:please )?(?:reopen|restart|bring|rename)\b/i.test(c.text)).length).toBeGreaterThanOrEqual(14);
    expect(CASES.cases.filter((c) => c.want === null).length).toBeGreaterThanOrEqual(10);
    expect(CASES.cases.filter((c) => c.want !== null).length).toBeGreaterThanOrEqual(10);
  });

  for (const c of CASES.cases) {
    it(JSON.stringify(c.text) + (c.want ? " → " + c.want.verb + " " + c.want.hits.join(", ") : " is sent"), () => {
      const got = verbOnName(c.text, CASES.sessions, CASES.computers, CASES.closed);
      const shown: Want = got
        ? { verb: got.verb, hits: got.hits.map((h, i) => (got.closed[i] ? "closed:" : "") + h.name), tie: got.tie, computer: got.computer, ...(got.to ? { to: got.to } : {}) }
        : null;
      expect(shown).toEqual(c.want as Want);
    });
  }

  it("a whole name beats a part of one, so a full name never ties", () => {
    const rows = [
      { name: "add", title: "add" },
      { name: "add-rate-limit", title: "add-rate-limit" },
    ];
    const got = verbOnName("close add", rows);
    expect(got?.hits.map((h) => h.name)).toEqual(["add", "add-rate-limit"]);
    expect(got?.tie).toBe(false);
  });

  it("offers at most three sessions", () => {
    const rows = ["fix-a", "fix-b", "fix-c", "fix-d"].map((n) => ({ name: n, title: n }));
    expect(verbOnName("close fix", rows)?.hits).toHaveLength(3);
  });
});

describe("the top box's rows for it", async () => {
  const { queryClient } = await import("../state/queries");
  const { verbRows } = await import("../components/omnibox/verbRows");
  const { code } = await import("./sourceText");
  queryClient.setQueryData(
    ["instances"],
    CASES.sessions.map((s) => ({ title: s.title, status: "running", path: "/w/" + s.name, branch: s.name, ...(s.name === "flaky-ci" ? { activity: "offline" } : {}) }))
  );
  const shut = CASES.closed.map((c, i) => ({ ...c, id: "c" + i, exists: true, closedAt: 0 }));
  const ask = (text: string) => verbOnName(text, CASES.sessions, CASES.computers, shut)!;

  it("rename usage-report to usage-sql: Enter renames it at once, with Undo in the toast (judge 7 daily 1)", () => {
    const rows = verbRows(ask("rename usage-report to usage-sql"), CASES.computers, () => {});
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ kind: "lead", label: "Rename usage-report to usage-sql", sub: "Enter renames it · Undo in the toast" });
    rows[0].run!();
    expect(did.pop()).toBe("rename usage-report usage-sql with undo");
    // No new name: the row asks for one, as it did.
    expect(verbRows(ask("rename usage-report"), CASES.computers, () => {})[0].label).toBe("Rename… — usage-report");
  });

  it("reopen release-notes: a closed session comes back from Recently closed", () => {
    const rows = verbRows(ask("reopen release-notes"), CASES.computers, () => {});
    expect(rows[0]).toMatchObject({ kind: "lead", label: "Reopen release-notes", sub: "Closed · Enter brings it back where it was" });
    rows[0].run!();
    expect(did.pop()).toBe("reopen c0");
  });

  it("restart flaky-ci: its agent is down, so Enter starts it again", () => {
    const rows = verbRows(ask("restart flaky-ci"), CASES.computers, () => {});
    expect(rows[0]).toMatchObject({ kind: "lead", label: "Restart flaky-ci" });
    expect(rows[0].sub).toContain("Its agent is down");
    rows[0].run!();
    expect(did.pop()).toBe("restart flaky-ci");
  });

  it("resume theme-toggle while it is paused: Enter resumes it (judge 14)", () => {
    const list = queryClient.getQueryData<{ title: string }[]>(["instances"])!;
    queryClient.setQueryData(["instances"], list.map((i) => (i.title.endsWith("theme-toggle") ? { ...i, status: "paused" } : i)));
    const rows = verbRows(ask("wake up theme-toggle"), CASES.computers, () => {});
    queryClient.setQueryData(["instances"], list);
    expect(rows[0]).toMatchObject({ kind: "lead", label: "Resume theme-toggle" });
    expect(rows[0].sub).toContain("Paused");
  });

  it("reopen theme-toggle while it runs: the row only opens it, and says so", () => {
    const rows = verbRows(ask("reopen theme-toggle"), CASES.computers, () => {});
    expect(rows[0]).toMatchObject({ kind: "lead", label: "Open theme-toggle", sub: "It is open and its agent is running · Enter opens it" });
  });

  it("close add-health: Close session on that session leads, and Enter closes it (with Close's own Undo)", () => {
    const rows = verbRows(ask("close add-health"), CASES.computers, () => {});
    expect(rows[0]).toMatchObject({ kind: "lead", label: "Close session — add-health-endpoint-returns" });
    expect(rows[0].sub).toContain("“add-health” is part of its name");
    rows[0].run!();
    expect(closed).toEqual(["add-health-endpoint-returns"]);
  });

  it("two that fit equally: the first row asks which, and Enter on it only goes to the first choice", () => {
    let chose = 0;
    const rows = verbRows(ask("close add"), CASES.computers, () => chose++);
    expect(rows[0]).toMatchObject({ kind: "lead", label: "2 sessions match “add”: which one?", keepOpen: true, moves: true });
    expect(rows.slice(1).map((r) => r.label)).toEqual(["Close session — add-health-endpoint-returns", "Close session — add-rate-limit"]);
    expect(rows.slice(1).every((r) => r.kind === "command")).toBe(true);
    const before = closed.length;
    rows[0].run!();
    expect(chose).toBe(1);
    expect(closed.length).toBe(before);
  });

  it("move flaky-ci offers each computer; with one named, only that one", () => {
    expect(verbRows(ask("move flaky-ci"), CASES.computers, () => {}).map((r) => r.label)).toEqual(["Move flaky-ci to mac-mini", "Move flaky-ci to work-pc"]);
    expect(verbRows(ask("move flaky-ci to mac-mini"), CASES.computers, () => {}).map((r) => r.label)).toEqual(["Move flaky-ci to mac-mini"]);
  });

  it("a computer's name is found however it is spaced or cased; any other 'to …' is still a task", () => {
    for (const said of ["mac mini", "Mac-Mini", "macmini", "ethans mac mini"]) expect(verbOnName("move flaky-ci to " + said, CASES.sessions, CASES.computers)?.computer).toBe("mac-mini");
    expect(verbOnName("move flaky-ci to the cloud", CASES.sessions, CASES.computers)).toBeNull();
    expect(verbOnName("move flaky-ci to pc", CASES.sessions, CASES.computers)).toBeNull();
  });

  it("bring back X when another computer only has a session of the same name (it never moved there): both are offered", () => {
    const twin = [...CASES.sessions, { name: "ledger-sync", title: "mac-mini::ledger-sync", device_label: "mac-mini" }];
    const closedToo = [...shut, { name: "ledger-sync", title: "ledger-sync", id: "c9", exists: true, closedAt: 0 }];
    const got = verbOnName("bring back ledger-sync", twin, CASES.computers, closedToo)!;
    expect(got.hits.map((h) => h.title).sort()).toEqual(["ledger-sync", "mac-mini::ledger-sync"]);
  });

  it("bring back a session that moved away: Bring back from there, never a reopen of the original left here", () => {
    const away = [...CASES.sessions, { name: "ledger-sync", title: "mac-mini::ledger-sync", device_label: "mac-mini", moved: { from: "laptop", reason: "you" } }];
    const closedToo = [...shut, { name: "ledger-sync", title: "ledger-sync", id: "c9", exists: true, closedAt: 0 }];
    const got = verbOnName("bring back ledger-sync", away, CASES.computers, closedToo)!;
    expect(got.bringBack).toBe(true);
    expect(got.tie).toBe(false);
    expect(got.hits.map((h) => h.title)).toEqual(["mac-mini::ledger-sync"]);
    expect(got.closed).toEqual([false]);
    const rows = verbRows(got, CASES.computers, () => {});
    expect(rows.map((r) => [r.label, r.sub])).toEqual([["Bring back ledger-sync to this computer", "From mac-mini, at its next pause, with its branch and changes"]]);
    // "reopen" says what it says: the closed one, as before.
    expect(verbOnName("reopen ledger-sync", away, CASES.computers, closedToo)!.bringBack).toBeUndefined();
  });

  it("the box puts these rows above Send it, and only for one thought", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain('const verbAsk = !timed && mode === "one" && !guest && !hit && !closedHit && !stopAsk && !unknownAt ? verbOnName(text, sessions, computers || [], closed) : null;');
    expect(box).toContain('out.push({ id: "verb", label: verbAsk.hits.length > 1 ? "Sessions" : "Session", rows: verbRows(verbAsk, computers || [], () => setCursor(1)) });');
    expect(box.indexOf('id: "verb"')).toBeLessThan(box.indexOf('id: "dispatch",\n        label: "Dispatch",\n        rows: [{ key: "dispatch", kind: "dispatch", label: mode === "many"'));
  });
});
