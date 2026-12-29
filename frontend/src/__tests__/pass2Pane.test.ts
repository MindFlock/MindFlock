/** The second responsiveness pass, session pane and sidebar.
 *
 *  - Reopen from Recently closed, Favorites and a past session: the row shows
 *    at the click; a reopen the server refuses takes it back and says why
 *  - the row menu offers Pause, Resume, Sleep and Wake; Sleep shows on the
 *    row at the click, and a sleep the server refuses is taken back
 *  - a decided card leaves the top of the queue at once (struck through where it was)
 *  - the permission No says one thing on the card, the strip and the phone
 *  - counts of sessions are said in words, never "session(s)" */

/// <reference types="vite/client" />
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import MOBILE from "../../../backend/web/static/mobile.js?raw";
import MOBILE_CSS from "../../../backend/web/static/mobile.css?raw";
import QUEUE from "../components/decisions/Queue.tsx?raw";
import DECISIONS_CSS from "../components/decisions/Decisions.css?raw";
import ROW_CSS from "../components/sidebar/SidebarRow.css?raw";

const toast = vi.fn();
const errorPop = vi.fn();
const instApi = vi.fn();
const api = vi.fn();
const releaseTerms = vi.fn();
let open: string[] = [];
let parked: string[] = [];
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a), retractToast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: (...a: unknown[]) => errorPop(...a), confirmPop: vi.fn() }));
vi.mock("../lib/terminals", () => ({
  focusTerm: vi.fn(),
  focusTermAfterJump: vi.fn(),
  releaseTerms: (...a: unknown[]) => releaseTerms(...a),
  peekTerm: (t: string) => (open.includes(t) ? {} : undefined),
  parkedTitles: () => parked,
}));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  instApi: (...a: unknown[]) => instApi(...a),
  api: (...a: unknown[]) => api(...a),
}));

const { ApiError } = await import("../api/client");
const { queryClient } = await import("../state/queries");
const { reopenFromList, sessionsWord } = await import("../lib/sessionActions");
const { sleepSession, sleepWhy, sleepRefusedText, wakeSession, SLEEP_ON_SCREEN } = await import("../lib/wake");
const { sessionMenu } = await import("../lib/sessionMenu");
const { actionCtx, sessionAction } = await import("../lib/sessionActionTable");
const { cardFace, PERMISSION_NO_DOES } = await import("../lib/cardFace");
const { pairWords } = await import("../components/AnswerStrip");
const { queueGroups } = await import("../components/decisions/Queue");
const { bulkDoneText } = await import("../components/dialogs/RecentDialog");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

const row = (title: string, o: Partial<Instance> = {}) =>
  ({ title, status: "running", activity: "idle", branch: "me/" + title, path: "/w/" + title, folder: "/w/" + title, ...o }) as Instance;
const rows = () => queryClient.getQueryData<Instance[]>(["instances"]) || [];
const get = (t: string) => rows().find((r) => r.title === t);
function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => ((resolve = res), (reject = rej)));
  return { promise, resolve, reject };
}

beforeEach(() => {
  toast.mockReset();
  errorPop.mockReset();
  instApi.mockReset();
  api.mockReset();
  api.mockResolvedValue({});
  releaseTerms.mockReset();
  open = [];
  parked = [];
  queryClient.setQueryData<Instance[]>(["instances"], [row("a"), row("b")]);
});

describe("reopen from a list shows the row at the click", () => {
  it("draws the row before the server answers, then lands the real one", async () => {
    const d = deferred<Instance>();
    api.mockImplementation((path: string) => (path.endsWith("/reopen") ? d.promise : Promise.resolve([row("a"), row("b"), row("c")])));
    const done = reopenFromList({ id: "c-1", title: "c" });
    // At the click: nothing has answered yet.
    expect(rows().map((r) => r.title)).toEqual(["a", "b", "c"]);
    expect((get("c") as unknown as { pending_create?: boolean }).pending_create).toBe(true);
    expect(api).toHaveBeenCalledWith("/api/recently-closed/c-1/reopen", { method: "POST" });
    d.resolve(row("c"));
    expect((await done)?.title).toBe("c");
    expect(get("c")?.status).toBe("running");
    expect(toast).toHaveBeenCalledWith("Reopened c");
    expect(errorPop).not.toHaveBeenCalled();
  });

  it("takes the row back when the server refuses, and says why", async () => {
    const d = deferred<Instance>();
    api.mockImplementation((path: string) => (path.endsWith("/reopen") ? d.promise : Promise.resolve([row("a"), row("b")])));
    const failed = vi.fn();
    const done = reopenFromList({ id: "c-1", title: "c" }, failed);
    expect(rows().map((r) => r.title)).toContain("c");
    d.reject(new Error("its worktree is gone"));
    expect(await done).toBeNull();
    expect(rows().map((r) => r.title)).not.toContain("c");
    expect(errorPop).toHaveBeenCalledWith("Reopen failed", "its worktree is gone");
    expect(failed).toHaveBeenCalledTimes(1);
    expect(toast).not.toHaveBeenCalled();
  });
});

describe("the row menu stops and starts the agent", () => {
  const keys = (o: Partial<Instance> = {}) => {
    const inst = row("a", o);
    return sessionMenu(inst, actionCtx("a", { inst }))
      .groups.find((g) => g.id === "session")!
      .items.map((i) => i.key + (i.disabled ? ":off" : ""));
  };

  it("offers Pause and Sleep on a running session, Resume on a paused one, Wake on a sleeping one", () => {
    expect(keys()).toEqual(expect.arrayContaining(["pause", "sleep"]));
    expect(keys()).not.toContain("resume");
    expect(keys()).not.toContain("wake");
    expect(keys({ status: "paused" })).toContain("resume");
    expect(keys({ status: "paused" })).not.toContain("pause");
    expect(keys({ status: "paused" })).not.toContain("sleep");
    const asleep = keys({ sleeping: { since: 1, reason: "manual", freed_mb: 0 } });
    expect(asleep).toContain("wake");
    expect(asleep).not.toContain("sleep");
  });

  it("greys Sleep, saying why, for a session that is on screen here", () => {
    open = ["a"];
    expect(sleepWhy("a")).toBe(SLEEP_ON_SCREEN);
    expect(keys()).toContain("sleep:off");
    const inst = row("a");
    const item = sessionMenu(inst, actionCtx("a", { inst })).groups.find((g) => g.id === "session")!.items.find((i) => i.key === "sleep")!;
    expect(item.note).toBe(SLEEP_ON_SCREEN);
    // Only switched away from (its terminal kept off screen): it can sleep.
    parked = ["a"];
    expect(sleepWhy("a")).toBe("");
    expect(keys()).toContain("sleep");
  });

  it("is the palette's too", () => {
    expect(sessionAction("sleep").label).toBe("Sleep");
    expect(sessionAction("wake").label).toBe("Wake");
  });

  it("Sleep: the row says Sleeping at the click, and keeps the server's answer", async () => {
    const d = deferred<{ sleeping: { since: number; reason: string; freed_mb: number } }>();
    instApi.mockReturnValue(d.promise);
    api.mockResolvedValue([row("a"), row("b")]);
    const done = sleepSession("a");
    expect(get("a")?.sleeping?.reason).toBe("manual");
    expect(instApi).toHaveBeenCalledWith("a", "/sleep", { method: "POST" });
    d.resolve({ sleeping: { since: 5, reason: "manual", freed_mb: 310 } });
    expect(await done).toBe(true);
    expect(toast).not.toHaveBeenCalled();
  });

  it("Sleep the server refuses: the row is awake again and the toast says why", async () => {
    instApi.mockRejectedValue(new ApiError(409, "can't sleep a: not idle", { veto: "not idle" }));
    api.mockResolvedValue([row("a"), row("b")]);
    expect(await sleepSession("a")).toBe(false);
    expect(get("a")?.sleeping ?? null).toBeNull();
    expect(toast).toHaveBeenCalledWith("Couldn't put a to sleep: it is still working", { duration: 5000 });
  });

  it("Sleep lets go of a terminal kept off screen first, and tries once more if the server still saw it", async () => {
    open = ["a"];
    parked = ["a"];
    instApi
      .mockRejectedValueOnce(new ApiError(409, "x", { veto: "open in a terminal" }))
      .mockResolvedValueOnce({ sleeping: { since: 5, reason: "manual", freed_mb: 0 } });
    api.mockResolvedValue([row("a"), row("b")]);
    expect(await sleepSession("a")).toBe(true);
    expect(releaseTerms).toHaveBeenCalledWith("a", true);
    expect(instApi).toHaveBeenCalledTimes(2);
  });

  it("Wake: the row stops saying Sleeping at the click, and says it again if the wake fails", async () => {
    const asleep = { since: 1, reason: "manual", freed_mb: 0 };
    queryClient.setQueryData<Instance[]>(["instances"], [row("a", { sleeping: asleep }), row("b")]);
    const d = deferred<{ title: string; woke: boolean }>();
    instApi.mockReturnValue(d.promise);
    api.mockResolvedValue([row("a"), row("b")]);
    const done = wakeSession("a");
    expect(get("a")?.sleeping ?? null).toBeNull();
    d.resolve({ title: "a", woke: true });
    expect(await done).toBe(true);

    queryClient.setQueryData<Instance[]>(["instances"], [row("a", { sleeping: asleep }), row("b")]);
    instApi.mockRejectedValue(new Error("its workspace is gone"));
    expect(await wakeSession("a")).toBe(false);
    expect(get("a")?.sleeping).toEqual(asleep);
    expect(toast).toHaveBeenLastCalledWith("Couldn't wake a — its workspace is gone");
  });

  it("says a refusal in plain words", () => {
    expect(sleepRefusedText("x", "open in a terminal")).toBe("Couldn't put x to sleep: it is open in a terminal");
    expect(sleepRefusedText("x", "something new")).toBe("Couldn't put x to sleep: something new");
  });
});

describe("a decided card leaves the top of the queue (T-034: struck through where it was)", () => {
  const card = (key: string, since: number, kind = "permission") => ({ key, kind, since, title: key, want: "w" }) as never;
  const done = (key: string, since: number) => ({ key, title: key, words: "All good", family: "ask", group: "waiting", since }) as never;
  it("a decided card stays in its group, by when it asked, struck through", () => {
    const g = queueGroups([card("b", 20), card("d", 40)], [done("a", 10), done("c", 30)]);
    expect(g).toHaveLength(1);
    expect(g[0].group).toBe("waiting");
    expect(g[0].waiting).toBe(2);
    expect(g[0].rows.map((r) => (r.live ? r.card.key : "✓" + r.done.key))).toEqual(["✓a", "b", "✓c", "d"]);
  });
  it("one the server still lists shows once, as waiting; nothing left but decided keeps its group", () => {
    const g = queueGroups([card("a", 10)], [done("a", 10)]);
    expect(g[0].rows).toHaveLength(1);
    expect(g[0].rows[0].live).toBe(true);
    const only = queueGroups([], [done("a", 10)]);
    expect(only[0].waiting).toBe(0);
    expect(only[0].rows[0].live).toBe(false);
  });
  it("the queue draws them struck through with a check, not under a Done heading", () => {
    const q = QUEUE;
    expect(q).toContain('<li key={"done:" + r.done.key} className="dc-q dc-q-done" data-tone="done">');
    expect(q).toContain('<Icon name="check" size={14} />');
    expect(q).not.toContain("Done ·");
    expect(DECISIONS_CSS).toMatch(/\.dc-q-done \.dc-q-name,\n\.dc-q-done \.dc-q-words \{\n  text-decoration: line-through;/);
  });
});

describe("one wording per button, everywhere", () => {
  const permission = {
    key: "k",
    kind: "permission",
    title: "a",
    want: "run a command",
    since: 0,
    chip: { label: "", tone: "attention" },
    prep: { command: "uv add redis", options: [{ key: "1", label: "Yes", kind: "yes" }, { key: "3", label: "No", kind: "no" }] },
    approve: { label: "Yes", op: { op: "answer", key: "1" } },
    reject: { label: "No", op: { op: "answer", key: "3" } },
    steer: { label: "Reply", op: { op: "send" }, placeholder: "" },
  };

  it("the permission No says the same on the card, the strip and the phone", () => {
    expect(PERMISSION_NO_DOES).toBe("Answers No and tells it why");
    expect(cardFace(permission as never).no?.effect).toBe(PERMISSION_NO_DOES);
    expect(pairWords({ command: "x" }).noDoes).toBe(PERMISSION_NO_DOES);
    // The phone asks why FIRST and sends nothing until then (a tester's No
    // went out before the reason was typed), so its line says that.
    expect(MOBILE).toContain('noDoes: "Asks why first. Nothing is sent yet"');
    // The phone's list uses the sheet's words (askPairWords), not its own.
    expect(MOBILE).toContain("twoLines(no, \"\\u270e \" + pw.no, pw.noDoes);");
    expect(MOBILE).toContain("twoLines(yes, pw.yes, pw.yesDoes);");
    for (const old of ["Then say why", "Say why, or pick another answer", "You can then tell it why", "Lets it go ahead this once"]) expect(MOBILE).not.toContain(old);
  });

  it("the permission Yes says the same on the card, the strip and the phone", () => {
    expect(cardFace(permission as never).yes?.effect).toBe("Runs this one command");
    expect(pairWords({ command: "x" }).yesDoes).toBe("Runs this one command");
    expect(pairWords({ command: "" }).yesDoes).toBe("Answers Yes, this once");
    expect(MOBILE).toContain('yesDoes: d && d.command ? "Runs this one command" : "Answers Yes, this once"');
  });

  it("counts sessions in words", () => {
    expect(sessionsWord(1)).toBe("1 session");
    expect(sessionsWord(3)).toBe("3 sessions");
    expect(bulkDoneText("Deleted", 3, 3)).toBe("Deleted 3 items");
    expect(bulkDoneText("Deleted", 1, 1)).toBe("Deleted 1 item");
    expect(bulkDoneText("Forgot", 2, 3)).toBe("Forgot 2 of 3 items");
  });
});

describe("the phone's permission card answers at the tap", () => {
  const fn = (name: string) => {
    const start = MOBILE.indexOf("  function " + name + "(");
    return MOBILE.slice(start, MOBILE.indexOf("\n  }\n", start));
  };

  it("Yes: the card leaves Needs you before the answer is sent, and comes back if it fails", () => {
    const yes = fn("flockAnswerYes");
    const cleared = yes.indexOf("flockCleared(title, true);");
    const post = yes.indexOf("askPostAnswer(");
    expect(cleared).toBeGreaterThan(0);
    expect(post).toBeGreaterThan(cleared);
    const failed = yes.slice(yes.indexOf("// Not answered"));
    expect(failed).toContain("flockUncleared(title);");
    expect(failed).toContain("delete ask.answered[e.key];");
    expect(failed).toContain("flockNote(failLine(\"Couldn't answer \"");
    const back = fn("flockUncleared");
    expect(back).toContain("delete flock.cleared[title];");
    expect(back).toContain("flockHome(true);");
  });

  it("the card folds away from the tap, with no wait for a sheet to close", () => {
    const cleared = fn("flockCleared");
    const now = cleared.slice(cleared.indexOf("if (now) {"), cleared.indexOf("// The sheet closes first"));
    expect(now).toContain('card.classList.add("fl-leaving-now");');
    expect(now).toContain("leave(FLOCK_LEAVE_NOW_MS);");
    expect(now).not.toContain("setTimeout(function () { leave(");
    expect(MOBILE).toContain("var FLOCK_LEAVE_NOW_MS = 240;");
    expect(MOBILE_CSS).toContain(".fl-card.fl-leaving.fl-leaving-now { animation-duration: 240ms; }");
  });

  it("No on the card is the sheet's No: it asks why, then answers", () => {
    expect(MOBILE).toContain('no.addEventListener("click", function () { flockAnswerNo(inst.title, yn); });');
    const no = fn("flockAnswerNo");
    expect(no).toContain('if (!askOpenFor(title, "row"))');
    expect(no).toContain("if (p) askWhyStart(p.no);");
    // A prompt that changed is shown, never answered blind.
    expect(no).toContain("String(d.id) === String(yn.d.id) ? askYesNoPair(d) : null");
  });
});

describe("a narrow rail: the hover ⋮ ✕ never sit on the route dots", () => {
  // The 1.0 row has no state chip (SPEC §5.2); the right end holds the route
  // dots, and they step aside (hidden, still in flow) while ⋮ ✕ show.
  it("the dots hide under them, and nothing reflows", () => {
    const when = ".inst-row:is(:hover, :has(:focus-visible), :has(.row-kebab.open)) .row-info {";
    expect(ROW_CSS).toContain(when + "\n  visibility: hidden;");
    const rule = ROW_CSS.slice(ROW_CSS.indexOf(when), ROW_CSS.indexOf("}", ROW_CSS.indexOf(when)));
    expect(rule).not.toMatch(/margin|padding|width:/);
  });
});

describe("the queue's headings", () => {
  const card = (key: string, kind: string, since: number, todo = false) => ({ key, kind, since, title: key, want: "w", ...(todo ? { todo: { id: key } } : {}) }) as never;
  it("one heading per group, in the stack's order, each with how many wait", () => {
    const g = queueGroups(
      [card("a", "permission", 1), card("b", "permission", 2), card("c", "agent_stopped", 3), card("d", "ready_to_check", 4), card("e", "team", 5, true)],
      []
    );
    expect(g.map((x) => [x.group, x.waiting])).toEqual([
      ["waiting", 2],
      ["stopped", 1],
      ["check", 1],
      ["yours", 1],
    ]);
  });
  it("a group with nothing has no heading", () => {
    expect(queueGroups([card("d", "ready_to_check", 4)], []).map((x) => x.group)).toEqual(["check"]);
    expect(queueGroups([], [])).toEqual([]);
  });
});
