/** The top box's Enter line names the place Enter really uses (judge 10
 * newcomer 1-2, daily 9). One decision, one source: the line and Enter both
 * take POST /api/dispatch/preview's pieces. fixtures/v1FleetPreviews.json
 * holds what the scratch app's server answered for the v1-fleet scenario
 * (worker-schema asks which database, billing-export asks to add redis;
 * acme-web and acme-api are its projects), paths shortened. */

import { describe, expect, it, vi } from "vitest";
import raw from "./fixtures/v1FleetPreviews.json?raw";
import destRaw from "./fixtures/v1FleetDestinations.json?raw";
import { code } from "./sourceText";

const calls: unknown[] = [];
let answer: (body: unknown) => Promise<unknown> = () => new Promise(() => {});
vi.mock("../api/client", () => ({
  api: vi.fn((path: string, opts: { json?: unknown }) => {
    calls.push([path, opts?.json]);
    return answer(opts?.json);
  }),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const S = await import("../components/omnibox/serverPlaces");
const TB = await import("../components/omnibox/TopBox");
const T = await import("../components/omnibox/thoughts");
const WB = await import("../components/work/WorkBox");

const SERVER: Record<string, unknown> = JSON.parse(raw);
const one = (text: string) => {
  const pieces = S.piecesOf(SERVER[text]);
  expect(pieces).toHaveLength(1);
  return pieces[0];
};
const line = (text: string) => TB.enterLine("one", one(text), true);

describe("the Enter line is the place Enter uses", () => {
  it("an answer to the open question says so, and Enter sends that answer", () => {
    const p = one("use postgres for the dashboard stats");
    expect(line("use postgres for the dashboard stats")).toBe("Goes to worker-schema · as its answer: Postgres");
    // Enter sends the server's own place back, as it showed.
    expect(TB.sendPlan("use postgres for the dashboard stats", {}, [p], new Set())).toEqual({
      go: true,
      pieces: [{ quote: p.quote, to: { kind: "session", title: "worker-schema", answer: true, choice: "Postgres" } }],
    });
  });

  it("a no to billing-export's permission names billing-export, never a new session", () => {
    expect(line("no, don't add redis, use the cache we already have")).toBe("Goes to billing-export · answers No, with your words");
  });

  it("a bare yes with two sessions asking asks which, and never leads with a setting", () => {
    const p = one("yes");
    expect(p.to).toBeNull();
    expect(p.choices.map((c) => T.choiceWords(c))).toEqual(["Send to worker-schema", "Send to billing-export"]);
    expect(line("yes")).toBe("worker-schema and billing-export wait on you. Which one is this for?");
    expect(T.isReply("yes")).toBe(true);
    expect(T.isReply("nope, not redis")).toBe(true);
    expect(T.isReply("yesterday's deploy broke the login")).toBe(false);
    expect(code("components/omnibox/TopBox.tsx")).toContain("(guest || (looksLikeFind(text) && !isReply(text)))");
  });

  it("a project named in the words stands on the line, for a start now and a scheduled one", () => {
    expect(line("update the README in acme-web")).toBe("Goes to New session · in acme-web");
    expect(line("tomorrow morning, bump the dependencies in acme-web")).toBe("Goes to Scheduled · Once tomorrow at 9:00 · in acme-web");
    const sched = one("tomorrow morning, bump the dependencies in acme-web");
    expect(S.seenPieces([sched])[0].to).toMatchObject({ kind: "schedule", repo_path: "/scratch/repos/acme-web" });
  });

  it("a repo task naming no project asks which project, never General", () => {
    const p = one("fix the typo in the README footer");
    expect(p.to).toBeNull();
    expect(p.choices.map((c) => T.placeWords(c))).toEqual(["New session · in acme-web", "New session · in acme-api"]);
    // Shown held, it is sent held.
    expect(S.seenPieces([p])).toEqual([{ quote: p.quote, held: true }]);
  });

  it("later: is kept as an idea", () => {
    expect(line("later: bump the node version in CI")).toBe("Goes to Saved as an idea");
  });
});

describe("Enter before the place is known", () => {
  it("the line says it is still looking", () => {
    expect(TB.enterLine("one", { ...T.waitingPiece("use postgres"), why: S.LOOKING }, false)).toBe(S.LOOKING);
    expect(TB.enterLine("many", null, false)).toBe(S.LOOKING);
  });

  it("Enter asks now and sends the answer that came", async () => {
    calls.length = 0;
    answer = async () => SERVER["use postgres for the dashboard stats"];
    const got = await S.piecesForEnter("use postgres for the dashboard stats", "billing-export", null);
    expect(calls).toEqual([["/api/dispatch/preview", { text: "use postgres for the dashboard stats", here: "billing-export" }]]);
    expect(got && got[0].to).toMatchObject({ kind: "session", title: "worker-schema", choice: "Postgres" });
  });

  it("no answer in time: the text goes alone (the trail then shows where it went)", async () => {
    answer = () => new Promise(() => {});
    expect(await S.piecesForEnter("use postgres", null, null, 20)).toBeNull();
    expect(TB.sendPlan("use postgres", {}, null, new Set())).toEqual({ go: true, pieces: null });
  });

  it("the line shown is never asked again on Enter", async () => {
    calls.length = 0;
    const shown = S.piecesOf(SERVER["yes"]);
    expect(await S.piecesForEnter("yes", null, shown)).toBe(shown);
    expect(calls).toEqual([]);
  });
});

describe("the four rows under the Enter line say what Enter says", () => {
  // fixtures/v1FleetDestinations.json: POST /api/work/destinations for the
  // same texts, from the same scratch server. Its own guess knows no answer
  // to a question and no "which project?".
  const DEST: Record<string, Parameters<typeof WB.destRows>[0]> = JSON.parse(destRaw);
  const rows = (text: string) => WB.destRows(DEST[text], { text, lead: S.leadOf(one(text)) });

  it("a no to billing-export: Send names billing-export, not \"No session matches\"", () => {
    const t = "no, don't add redis, use the cache we already have";
    expect(WB.destRows(DEST[t], { text: t })[0].detail).toBe("No session matches these words");
    const [send] = rows(t);
    expect(send.label).toBe("Send to billing-export");
    expect(send.session?.title).toBe("billing-export");
    expect(send.detail).toBe("It asked; this sends your words as a message");
  });

  it("a bare yes with two asking: Send asks which, the same two", () => {
    const [send] = rows("yes");
    expect(send.session).toBeNull();
    expect(send.detail).toBe("Which one? worker-schema or billing-export");
  });

  it("no project named, several projects: a new session asks where, never General", () => {
    const t = "fix the typo in the README footer";
    expect(DEST[t]!.repo?.name).toBe("General");
    const r = rows(t);
    expect(r[1].detail).toContain(WB.PICK_PROJECT);
    expect(r[1].detail).not.toContain("General");
    expect(WB.newRepo(DEST[t], S.leadOf(one(t)))).toBeNull();
    expect(code("components/work/WorkBox.tsx")).toContain("if (lead?.repo === null) askNewFolder();");
  });

  it("a project named in the words: the new session and the schedule run there", () => {
    const t = "tomorrow morning, bump the dependencies in acme-web";
    const lead = S.leadOf(one(t));
    expect(lead).toEqual({ repo: { path: "/scratch/repos/acme-web", name: "acme-web" } });
    expect(rows(t)[1].detail).toContain("in acme-web");
  });

  it("held for a session on another computer: Send offers no session here", () => {
    const t = "the docs search on the mac mini should index the changelog too";
    expect(one(t).why).toBe("docs-search is on mac-mini, not this computer.");
    // The work box's own guess still matches search-index on its words.
    expect(DEST[t]!.match?.title).toBe("search-index");
    expect(WB.destRows(DEST[t], { text: t })[0].label).toBe("Send to search-index");
    const [send] = rows(t);
    expect(send.session).toBeNull();
    expect(send.label).toBe("Send to a session");
    expect(send.detail).toBe("No session matches these words");
    // "fix the typo" (held for a project) keeps asking where
    expect(S.leadOf(one("fix the typo in the README footer"))).toEqual({ repo: null, choices: [] });
  });

  it("nothing known yet: the rows keep their own words", () => {
    expect(S.leadOf({ ...one("yes"), why: S.LOOKING, to: null, choices: [] })).toBeUndefined();
    expect(S.leadOf(null)).toBeUndefined();
  });
});

describe("the server's command, in words the top box reads", () => {
  it("a move names the computer; bring back on a moved session says bring back with its name alone", () => {
    expect(S.serverCommandText({ verb: "move", title: "flaky-ci", to: "mac-mini" })).toBe("move flaky-ci to mac-mini");
    expect(S.serverCommandText({ verb: "reopen", title: "mac-mini::ledger-sync", back: true })).toBe("bring back ledger-sync");
    expect(S.serverCommandText({ verb: "reopen", title: "flaky-ci" })).toBe("reopen flaky-ci");
    const p = S.pieceOf({ quote: "bring back ledger-sync", to: null, ask: "command", command: { verb: "reopen", title: "mac-mini::ledger-sync", back: true } });
    expect(p.command).toEqual({ verb: "reopen", title: "mac-mini::ledger-sync", back: true });
  });
});

describe("a task of its own a moment after a start: asked in the box, Enter takes the new session", () => {
  // The lead's router rule (b): the server holds it with a new session
  // first and the session just started second, and says Enter takes the
  // first (`enter_first`).
  const raw = {
    quote: "Speed up the login page",
    to: null,
    why: "add-dark-mode just started on other work, and this shares no words with it. Which is it?",
    choices: [
      { kind: "new", repo_path: "/w/shop", repo_name: "shop" },
      { kind: "session", title: "add-dark-mode" },
    ],
    enter_first: true,
  };

  it("the wire says so only for a new session first", () => {
    expect(S.pieceOf(raw).enterFirst).toBe(true);
    expect(S.pieceOf({ ...raw, choices: [...raw.choices].reverse() }).enterFirst).toBeUndefined();
    expect(S.pieceOf({ ...raw, enter_first: undefined }).enterFirst).toBeUndefined();
  });

  it("Enter's row starts the new session with the question; Send names the session just started", () => {
    const p = S.pieceOf(raw);
    expect(TB.oneSendWords(p)).toBe("Start a new session");
    expect(TB.enterLine("one", p, true)).toBe(raw.why);
    expect(TB.hiddenDest("one", p)).toBe("new");
    expect(S.leadOf(p)).toEqual({
      session: "add-dark-mode",
      why: "It just started; this sends your words there",
      repo: { path: "/w/shop", name: "shop" },
    });
  });
});
