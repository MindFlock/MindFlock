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
vi.mock("../lib/sessionActions", async (orig) => ({
  ...(await orig<typeof import("../lib/sessionActions")>()),
  closeSession: (t: string) => void closed.push(t),
}));

type Want = { verb: string; hits: string[]; tie: boolean; computer: string | null } | null;

describe("a command word and part of a session's name (judge 6 daily 2)", () => {
  it("has at least 20 cases, commands and sends both", () => {
    expect(CASES.cases.length).toBeGreaterThanOrEqual(20);
    expect(CASES.cases.filter((c) => c.want === null).length).toBeGreaterThanOrEqual(10);
    expect(CASES.cases.filter((c) => c.want !== null).length).toBeGreaterThanOrEqual(10);
  });

  for (const c of CASES.cases) {
    it(JSON.stringify(c.text) + (c.want ? " → " + c.want.verb + " " + c.want.hits.join(", ") : " is sent"), () => {
      const got = verbOnName(c.text, CASES.sessions, CASES.computers);
      const shown: Want = got ? { verb: got.verb, hits: got.hits.map((h) => h.name), tie: got.tie, computer: got.computer } : null;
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
    CASES.sessions.map((s) => ({ title: s.title, status: "running", path: "/w/" + s.name, branch: s.name }))
  );
  const ask = (text: string) => verbOnName(text, CASES.sessions, CASES.computers)!;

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

  it("the box puts these rows above Send it, and only for one thought", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain('const verbAsk = mode === "one" && !guest && !hit && !closedHit && !stopAsk && !unknownAt ? verbOnName(text, sessions, computers || []) : null;');
    expect(box).toContain('out.push({ id: "verb", label: verbAsk.hits.length > 1 ? "Sessions" : "Session", rows: verbRows(verbAsk, computers || [], () => setCursor(1)) });');
    expect(box.indexOf('id: "verb"')).toBeLessThan(box.indexOf('id: "dispatch",\n        label: "Dispatch",\n        rows: [{ key: "dispatch", kind: "dispatch", label: mode === "many"'));
  });
});
