/** To-dos that check themselves, in Your list (extensions/todo/waits.js, the
 * waits-place / waits-words / waits-approve studies in
 * ~/MindFlock/ux-lab/orla-ab/WAITS-REPORT.md): what sits under "For you"
 * (what only the person can do, an approval wanted first, a wait or check
 * that went wrong with its reason) and what under "Handled for you"
 * (waiting, its check running, checked and closed this week); each item's
 * one plain line; the approval card's three answers and their requests; the
 * wait suggestion and its remembered No; the counts. The phone's copy of the
 * rules (static/mobile-todo.js) is held to the same answers. Pure functions
 * plus source pins for the DOM node can't render. */

/// <reference types="vite/client" />
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
// @ts-ignore -- untyped ES module outside src/
import * as W from "../../../backend/web/static/extensions/todo/waits.js";
// @ts-ignore -- untyped ES module outside src/
import * as view from "../../../backend/web/static/extensions/todo/view.js";
import VIEW_JS from "../../../backend/web/static/extensions/todo/view.js?raw";
// @ts-ignore -- untyped ES module outside src/
import * as chat from "../../../backend/web/static/extensions/todo/chat.js";
import { todoTally, todoTallyLine } from "../lib/todoHub";

// This project installs no node types: the file read goes through a dynamic
// import the bundler leaves alone (as spokenText.test.ts does).
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, enc: string): string };
const ROOT = new URL("../../../", import.meta.url).pathname;

type Item = Record<string, unknown> & { id: string; text: string };

/** The phone page's copy of the rules (static/mobile-todo.js, a classic script). */
function phoneWaits(): { handledKind(t: Item, s: number): string; inTrouble(t: Item, s?: number): boolean; waitLine(t: Item, d: Date): string } {
  const win: Record<string, unknown> = {};
  new Function("window", fs.readFileSync(ROOT + "backend/web/static/mobile-todo.js", "utf8"))(win);
  return (win.MindFlockHomeTodo as { _waits: ReturnType<typeof phoneWaits> })._waits;
}

const PR = "https://github.com/example-org/storefront/pull/";
const NOW = new Date(2026, 11, 16, 14, 30); // Wed Dec 16 2026, 14:30 local
const NOW_S = NOW.getTime() / 1000;
const H = 3600;

/** The `waits` preview scenario's mix, as GET /api/todo sends it. */
const ITEMS: Item[] = [
  { id: "w1", text: "After it merges, confirm the nightly export finishes in under ten minutes", source: "agent", session: "export", wait: { on: "pr_merged", pr_url: PR + "3931", state: "waiting", since: NOW_S - 3 * H } },
  { id: "w2", text: "Confirm production serves the new rules", wait: { on: "live", pr_url: PR + "88", delay_min: 5, state: "waiting", since: NOW_S - H } },
  { id: "w3", text: "Put the dashboard on the production server", wait: { on: "pr_merged", pr_url: PR + "412", state: "waiting", since: NOW_S - H }, approval: { what: "put the dashboard on the production server", token: "t3" } },
  {
    id: "w4",
    text: "Re-run the brand check on production",
    kind: "needs_you",
    wait: { on: "live", pr_url: PR + "88", state: "met", since: NOW_S - 9 * H, met_at: NOW_S - 600, seen: "PR #88 merged 14:02, live from 14:07" },
    approval: { what: "run the brand check on production", token: "t4" },
  },
  {
    id: "w5",
    text: "Check the export page on a phone",
    done: true,
    done_at: NOW_S - 2 * H,
    wait: { on: "pr_merged", pr_url: PR + "390", state: "met", since: NOW_S - 9 * H },
    check: { session: "check-export", state: "done", at: NOW_S - 3 * H, reported_at: NOW_S - 2 * H },
    thread: [{ role: "agent", kind: "check", at: NOW_S - 2 * H, text: "Checked: Opens and scrolls at 390 px, screenshot attached. Nothing else changed." }],
  },
  { id: "w6", text: "Ask Dana about the notice wording", kind: "needs_you", source: "agent", session: "notices" },
  { id: "w7", text: "Send Mel last week's numbers" },
  { id: "w8", text: "Confirm the receipts page shows the tax line", kind: "needs_you", wait: { on: "pr_merged", pr_url: PR + "421", state: "waiting", since: NOW_S - 9 * H, error: "closed without merging", error_since: NOW_S - 3 * H, flagged_at: NOW_S - 3 * H } },
  {
    id: "w9",
    text: "Confirm the weekly digest goes out",
    wait: { on: "live", pr_url: PR + "402", state: "met", since: NOW_S - 9 * H, seen: "PR #402 merged 10:20, live from 10:35" },
    check: { session: "", state: "stopped", at: NOW_S - 90 * 60, error: "no folder to start a session in" },
  },
  { id: "w10", text: "Check the sitemap lists the new pages", wait: { on: "pr_merged", pr_url: PR + "427", state: "met", since: NOW_S - 9 * H }, check: { session: "check-sitemap", state: "working", at: NOW_S - 360 } },
  {
    id: "w11",
    text: "Once its PR merges, confirm the coupon field accepts lowercase codes",
    pr_url: PR + "433",
    suggest: { on: "pr_merged", pr_url: PR + "433", approval: false, why: "…" },
  },
  {
    id: "w12",
    text: "Old check from last month",
    done: true,
    done_at: NOW_S - 10 * 86400,
    check: { session: "c", state: "done", at: 1, reported_at: NOW_S - 10 * 86400 },
  },
];
const byId = (id: string) => ITEMS.find((t) => t.id === id)!;

describe("For you vs Handled for you", () => {
  const s = W.splitYourList(ITEMS, NOW_S);
  const ids = (xs: Item[]) => xs.map((t) => t.id);

  it("Handled holds the waiting ones, the running check, and this week's checked — nothing the person must act on", () => {
    expect(s.handled.map((h: { item: Item; kind: string }) => [h.item.id, h.kind])).toEqual([
      ["w10", "checking"],
      ["w1", "waiting"],
      ["w2", "waiting"],
      ["w3", "waiting"],
      ["w5", "checked"],
    ]);
  });
  it("an approval wanted leads For you, apart from the rest", () => {
    expect(ids(s.approvals)).toEqual(["w4"]);
  });
  it("the person-only items and every wait or check gone wrong stay the person's, marked for them", () => {
    expect(ids(s.mine)).toEqual(["w6", "w7", "w8", "w9", "w11", "w12"]);
    // The check that couldn't start had no kind: it is drawn under For you.
    expect(s.mine.find((t: Item) => t.id === "w9").kind).toBe("needs_you");
    expect(byId("w9").kind).toBeUndefined(); // a copy, the item itself untouched
    expect(W.inTrouble(byId("w8"), NOW_S)).toBe(true);
    expect(W.inTrouble(byId("w9"), NOW_S)).toBe(true);
    expect(W.handledKind(byId("w8"), NOW_S)).toBe("");
  });
  it("a check that came back needing the person, or a declined approval, is never handled", () => {
    expect(W.handledKind({ ...byId("w10"), check: { session: "x", state: "needs_you" } }, NOW_S)).toBe("");
    const declined = { ...byId("w3"), approval: { what: "x", declined_at: 1 }, wait: { ...(byId("w3").wait as object), state: "cancelled" } };
    expect(W.handledKind(declined, NOW_S)).toBe("");
    expect(W.wantsApproval(declined)).toBe(false);
  });
  it("a check the server is starting counts as running; a lookup error stays MindFlock's until it is flagged", () => {
    const met = { on: "pr_merged", pr_url: PR + "5", state: "met", since: NOW_S - H, met_at: NOW_S - 60 };
    const starting: Item = { id: "s1", text: "Confirm it", wait: met, check: { state: "starting", at: NOW_S - 5 } };
    expect(W.handledKind(starting, NOW_S)).toBe("checking");
    expect(W.waitLine(starting, NOW)).toBe("An agent is checking this now.");
    expect(W.inTrouble(starting, NOW_S)).toBe(false);
    const erring: Item = { id: "s2", text: "Confirm it", wait: { on: "pr_merged", pr_url: PR + "6", state: "waiting", since: NOW_S - H, error: "can't read the PR", error_since: NOW_S - 600 } };
    expect(W.handledKind(erring, NOW_S)).toBe("waiting");
    expect(W.inTrouble(erring, NOW_S)).toBe(false);
    const flagged: Item = { ...erring, wait: { ...(erring.wait as object), flagged_at: NOW_S - 60 } };
    expect(W.handledKind(flagged, NOW_S)).toBe("");
    expect(W.inTrouble(flagged, NOW_S)).toBe(true);
    expect(W.waitLine(flagged, NOW)).toBe("MindFlock can't read PR #6 right now, so nothing checks this yet.");
    const stopped: Item = { id: "s3", text: "Confirm it", wait: met, check: { state: "stopped", error: "no folder" } };
    expect(W.handledKind(stopped, NOW_S)).toBe("");
    expect(W.inTrouble(stopped, NOW_S)).toBe(true);
    const pw = phoneWaits();
    for (const t of [starting, erring, flagged, stopped]) {
      expect(pw.handledKind(t, NOW_S), t.id).toBe(W.handledKind(t, NOW_S));
      expect(pw.inTrouble(t, NOW_S), t.id).toBe(W.inTrouble(t, NOW_S));
      expect(pw.waitLine(t, NOW), t.id).toBe(W.waitLine(t, NOW));
    }
  });
  it("a checked item leaves Handled after seven days", () => {
    expect(W.handledKind(byId("w12"), NOW_S)).toBe("");
    expect(W.handledKind(byId("w5"), NOW_S + 6 * 86400)).toBe("checked");
    expect(W.handledKind(byId("w5"), NOW_S + 8 * 86400)).toBe("");
  });
});

describe("each item's one plain line", () => {
  const line = (t: Item) => W.waitLine(t, NOW);
  it("waiting on a merge, on live, on a time", () => {
    expect(line(byId("w1"))).toBe("An agent checks this when PR #3931 merges. Nothing for you to do.");
    expect(line(byId("w2"))).toBe("An agent checks this when it is live (about 5 min after PR #88 merges). Nothing for you to do.");
    const at = (d: Date) => d.getFullYear() + "-12-" + String(d.getDate()).padStart(2, "0") + "T15:00";
    expect(line({ id: "t", text: "x", wait: { on: "time", at: at(new Date(2026, 11, 22)), state: "waiting" } })).toBe("An agent checks this on Tue 3:00 pm. Nothing for you to do.");
    expect(line({ id: "t", text: "x", wait: { on: "time", at: at(NOW), state: "waiting" } })).toBe("An agent checks this today at 3:00 pm. Nothing for you to do.");
  });
  it("with an approval: when it happens you're asked, then an agent does the one thing", () => {
    expect(line(byId("w3"))).toBe("When PR #412 merges, you're asked to approve this; then an agent does it.");
  });
  it("while the check runs, and after it closed the to-do", () => {
    expect(line(byId("w10"))).toBe("An agent is checking this now.");
    expect(line(byId("w5"))).toBe("Checked for you: opens and scrolls at 390 px, screenshot attached.");
  });
  it("a wait or check gone wrong says why", () => {
    expect(line(byId("w8"))).toBe("PR #421 was closed without merging.");
    expect(line(byId("w9"))).toBe("The check couldn't start: no folder to start a session in.");
    expect(line({ ...byId("w9"), check: { session: "c", state: "stopped" } })).toBe("The check never reported.");
  });
  it("a plain to-do has no line", () => {
    expect(line(byId("w6"))).toBe("");
    expect(line(byId("w7"))).toBe("");
  });
  it("no setting or field names on screen", () => {
    for (const t of ITEMS) expect(line(t)).not.toMatch(/pr_merged|delay_min|wait\.|approval\.|needs_you|_/);
  });
});

describe("the approval card", () => {
  const t = byId("w4");
  it("says what happened, why it waits, and exactly what Approve does", () => {
    expect(W.wantsApproval(t)).toBe(true);
    expect(W.approvalWords(t)).toEqual({
      seen: "It's live (PR #88 merged 14:02, live from 14:07). This changes something outside the code, so it waits for you.",
      ask: "If you approve, an agent does this once and reports what it did. Nothing else:",
      action: "run the brand check on production",
    });
  });
  it("offers three answers, each with its request", () => {
    expect(W.approvalActions(t)).toEqual([
      { key: "approve", label: "Approve", primary: true, method: "POST", path: "/api/todo/items/w4/approve", body: { what: "run the brand check on production", seen: "t4" } },
      { key: "decline", label: "I'll do it myself", method: "POST", path: "/api/todo/items/w4/decline", body: {} },
      { key: "notneeded", label: "Not needed", quiet: true, method: "PATCH", path: "/api/todo/items/w4", body: { done: true } },
    ]);
  });
  it("Approve now (before it happened) asks once in place, then sends what it showed, its token and now: true", () => {
    expect(W.canApproveNow(byId("w3"))).toBe(true);
    expect(W.canApproveNow(t)).toBe(false);
    expect(W.waitRequest("approve_now", byId("w3"))).toEqual({ method: "POST", path: "/api/todo/items/w3/approve", body: { what: "put the dashboard on the production server", seen: "t3", now: true } });
    expect(W.approveNowLine(byId("w3"), NOW)).toBe("Approve now? An agent does this right away instead of when PR #412 merges:");
    expect(W.waitRequest("stop", byId("w1"))).toEqual({ method: "POST", path: "/api/todo/items/w1/wait", body: { cancel: true } });
    expect(W.waitRequest("take_back", byId("w8"))).toEqual({ method: "POST", path: "/api/todo/items/w8/wait", body: { cancel: true } });
    // With an action nobody answered, "I'll do it" declines it (which also cancels the wait).
    expect(W.waitRequest("take_back", { ...byId("w8"), approval: { what: "ship it", token: "t" } })).toEqual({ method: "POST", path: "/api/todo/items/w8/decline", body: {} });
  });
  it("an answer is read from the item that came back, never from what was sent", () => {
    const approved = { ...t, approval: { what: "run the brand check on production", token: "t5", approved_at: NOW_S } };
    expect(W.approveResult(200, { todo: approved, detail: "started" })).toEqual({ todo: approved, approved: true, stale: false, error: "" });
    expect(W.approveResult(200, { todo: { ...t, check: { state: "working" } } }).approved).toBe(true);
  });
  it("a 409 changed redraws from the action and token it sends back", () => {
    expect(W.approveResult(409, { error: "the action changed", code: "changed", what: "run the brand check on staging", token: "t9" })).toEqual({
      todo: null,
      approved: false,
      stale: true,
      error: "This changed since you looked. Read it again before you approve.",
      what: "run the brand check on staging",
      token: "t9",
    });
    const redrawn = W.withApproval(t, "run the brand check on staging", "t9");
    expect(W.approvalActions(redrawn)[0].body).toEqual({ what: "run the brand check on staging", seen: "t9" });
    expect(W.approvalWords(redrawn).action).toBe("run the brand check on staging");
  });
  it("a start that failed or was busy is not approved and keeps Approve", () => {
    const failed = W.approveResult(502, { error: "Couldn't start the check: no repo", code: "start_failed", todo: t });
    expect(failed).toEqual({ todo: t, approved: false, stale: false, error: "Not approved yet: the agent didn't start (no repo). Try Approve again." });
    expect(W.approveResult(409, { error: "Couldn't start the check: ", code: "busy", todo: t }).error).toBe("Not approved yet: the agent didn't start (an agent is busy with it). Try Approve again.");
    expect(W.approveResult(200, { todo: t }).approved).toBe(false);
    expect(W.wantsApproval(failed.todo)).toBe(true);
  });
  it("any other refusal approves nothing and says why", () => {
    expect(W.approveResult(409, { error: "the wait has not happened yet: send now: true" })).toEqual({
      todo: null,
      approved: false,
      stale: false,
      error: "Not approved: the wait has not happened yet: send now: true.",
    });
  });
  it("a 403 person_only says where to approve it", () => {
    const body = { error: "Only you can approve this, from the MindFlock window: another computer can't.", reason: "person_only" };
    expect(W.approveResult(403, body).error).toBe("Approve this on the computer the to-do lives on.");
    expect(W.refusalLine(403, body)).toBe(W.PERSON_ONLY_LINE);
  });
  it("a 400 on a PR link says what one looks like", () => {
    expect(W.refusalLine(400, { error: "a wait on a merge or a deploy needs a GitHub pull-request link, not 'x'" })).toBe(W.PR_LINK_LINE);
    expect(W.refusalLine(400, { error: "wait.at goes with on: time only" })).toBe("Pick a day and time.");
  });
  it("the list sends Approve through approveResult and re-reads on a 409", () => {
    expect(VIEW_JS).toMatch(/approveResult\(err\.status, err\.body\)/);
    expect(VIEW_JS).toMatch(/if \(res\.stale\) await load\(\)/);
  });
  it("the list draws its buttons from that table, never a window.confirm", () => {
    const src = VIEW_JS;
    expect(src).toMatch(/approvalActions\(t\)\.map/);
    expect(src).not.toMatch(/window\.(confirm|prompt|alert)\(/);
  });
});

describe("the wait suggestion", () => {
  const t = byId("w11");
  it("is offered once in plain words, and Let an agent check it then sends the suggested wait", () => {
    expect(W.offersSuggest(t, new Set())).toBe(true);
    expect(W.suggestLine(t)).toBe("This reads like something an agent could check when pull request (PR) #433 merges.");
    expect(W.suggestBody(t)).toEqual({ on: "pr_merged", pr_url: PR + "433" });
    const outward = { ...t, text: "Publish the rules once it is live", suggest: { on: "live", pr_url: PR + "9", approval: true } };
    expect(W.suggestLine(outward)).toBe("This reads like something an agent could do when it is live, after pull request (PR) #9 merges, after you approve.");
    expect(W.suggestBody(outward)).toEqual({ on: "live", pr_url: PR + "9", approval: { what: "publish the rules" } });
  });
  it("No is remembered: never offered again for that item", () => {
    expect(W.offersSuggest(t, new Set(["w11"]))).toBe(false);
    expect(W.offersSuggest(t, ["w11"])).toBe(false);
    expect(W.SUGGEST_NO_KEY).toBe("mf_todo_suggest_no");
    const src = VIEW_JS;
    expect(src).toMatch(/writeLocal\(SUGGEST_NO_KEY/);
  });
  it("is not offered on a waiting, done or handled item", () => {
    expect(W.offersSuggest({ ...t, wait: byId("w1").wait }, new Set())).toBe(false);
    expect(W.offersSuggest({ ...t, done: true }, new Set())).toBe(false);
    expect(W.offersSuggest(byId("w6"), new Set())).toBe(false);
  });
  it("with no PR named, the in-place form asks for a link or a time", () => {
    const noPr = { id: "n", text: "Check it after it merges", suggest: { on: "pr_merged", approval: false } };
    expect(W.suggestBody(noPr)).toBeNull();
    expect(W.suggestLine(noPr)).toBe("This reads like something an agent could check once its pull request (PR) merges.");
    const f = W.formStart(noPr);
    expect(f).toMatchObject({ on: "pr_merged", pr: "", approve: false });
    expect(W.formBody(f, noPr)).toEqual({ error: "Paste the pull request's link, like https://github.com/org/repo/pull/123." });
    expect(W.formBody({ ...f, pr: PR + "7" }, noPr)).toEqual({ on: "pr_merged", pr_url: PR + "7" });
    expect(W.formBody({ ...f, on: "time", at: "" }, noPr)).toEqual({ error: "Pick a day and time." });
    expect(W.formBody({ ...f, on: "time", at: "2026-12-22T15:00", approve: true }, noPr)).toEqual({ on: "time", at: "2026-12-22T15:00", approval: { what: "check it" } });
  });
});

describe("counts leave out what is handled for you", () => {
  it("the list's For you and open counts", () => {
    // Open, own: w1 w2 w3 w4 w6 w7 w8 w9 w10 w11 (10); handled: w1 w2 w3 w10.
    expect(view.listCounts(ITEMS, NOW_S)).toEqual({ open: 6, forYou: 4, handled: 4 });
  });
  it("the tab count and the tooltip (the badge's waiting)", () => {
    const t = todoTally(0, { count: 12, open: 12, needs_you: 4, waiting: 4, ready: 0 });
    expect(t.open).toBe(8);
    expect(t.handled).toBe(4);
    expect(todoTallyLine(t)).toBe("8 open to-dos, 4 marked for you · 4 handled for you");
    // An older server (no waiting) is read as before.
    expect(todoTally(0, { open: 3 })).toMatchObject({ open: 3, handled: 0 });
  });
  it("the tab count reads the tally's open, which leaves the handled ones out", () => {
    expect(code("components/todo/TodoDialog.tsx")).toMatch(/const open = todoTally\(0, useTodoBadge\(\)\)\.open;/);
  });
});

describe("the folded variant behind a switch", () => {
  it("reads localStorage mf_todo_handled: open by default, folded on request", () => {
    expect(W.HANDLED_KEY).toBe("mf_todo_handled");
    expect(W.handledMode(null)).toBe("open");
    expect(W.handledMode("folded")).toBe("folded");
    expect(W.handledMode("anything")).toBe("open");
    expect(W.handledCounts(W.splitYourList(ITEMS, NOW_S).handled)).toEqual({ waiting: 4, checked: 1 });
    const src = VIEW_JS;
    expect(src).toContain('"Waiting on something"');
    expect(src).toContain('"An agent checks each of these when the time comes."');
    expect(src).toContain('"Checked for you"');
    expect(src).toContain('"Handled for you"');
  });
});

describe("the phone list keeps the same rules", () => {
  const src = fs.readFileSync(ROOT + "backend/web/static/mobile-todo.js", "utf8");
  const win: Record<string, unknown> = {};
  new Function("window", src)(win);
  const phone = win.MindFlockHomeTodo as {
    _waits: { handledKind(t: Item, s: number): string; wantsApproval(t: Item): boolean; inTrouble(t: Item, s?: number): boolean; waitLine(t: Item, d: Date): string; approvalWords(t: Item): { seen: string; ask: string }; approveBody(t: Item): unknown; approveResult(status: number, body: unknown): unknown };
  };
  it("says every line, groups every item and words the approval card like the desktop", () => {
    for (const t of ITEMS) {
      expect(phone._waits.handledKind(t, NOW_S), t.id).toBe(W.handledKind(t, NOW_S));
      expect(phone._waits.wantsApproval(t), t.id).toBe(W.wantsApproval(t));
      expect(phone._waits.inTrouble(t), t.id).toBe(W.inTrouble(t, NOW_S));
      expect(phone._waits.waitLine(t, NOW), t.id).toBe(W.waitLine(t, NOW));
      if (W.wantsApproval(t)) {
        expect(phone._waits.approvalWords(t)).toEqual(W.approvalWords(t));
        expect(phone._waits.approveBody(t)).toEqual(W.approvalActions(t)[0].body);
      }
    }
  });
  it("reads an approve answer like the desktop", () => {
    const t = byId("w4");
    const cases: Array<[number, unknown]> = [
      [200, { todo: { ...t, approval: { what: "x", token: "t", approved_at: 1 } } }],
      [200, { todo: t, code: "busy" }],
      [200, { todo: t }],
      [409, { error: "the action changed", code: "changed", what: "y", token: "t2" }],
      [409, { error: "Couldn't start the check: ", code: "busy", todo: t }],
      [409, { error: "already approved" }],
      [403, { error: "no", reason: "person_only" }],
      [502, { error: "Couldn't start the check: boom", todo: t }],
    ];
    for (const [status, body] of cases) expect(phone._waits.approveResult(status, body), String(status)).toEqual(W.approveResult(status, body));
  });
  it("has the card's three answers and the same requests", () => {
    expect(src).toContain('"Approve"');
    expect(src).toContain(`"I'll do it myself"`);
    expect(src).toContain('"Not needed"');
    expect(src).toMatch(/approve\(t\); \}/);
    expect(src).not.toMatch(/act\(t, "\/approve"/);
    expect(src).toMatch(/act\(t, "\/decline"/);
    expect(src).toMatch(/var r = W.takeBack\(t\); act\(t, r.path, r.body\)/);
    expect(src).not.toMatch(/wait: "", approval: ""/);
    expect(src).toContain('"Handled for you"');
  });
});

describe("second review", () => {
  const met = { on: "pr_merged", pr_url: PR + "405", state: "met", since: NOW_S - 9 * H, met_at: NOW_S - 600, seen: "PR #405 merged 14:20" };
  const waitingFlagged = { on: "pr_merged", pr_url: PR + "421", state: "waiting", since: NOW_S - 9 * H, error: "closed without merging", flagged_at: NOW_S - H };
  const unanswered = { what: "deploy build 9 to production", token: "t1" };
  const pw = () => {
    const win: Record<string, unknown> = {};
    new Function("window", fs.readFileSync(ROOT + "backend/web/static/mobile-todo.js", "utf8"))(win);
    return (win.MindFlockHomeTodo as { _waits: Record<string, (...a: unknown[]) => unknown> })._waits;
  };

  it("1. no agent check starts on an item whose approval nobody answered", () => {
    const asked: Item = { id: "a1", text: "Deploy build 9", wait: waitingFlagged, approval: unanswered };
    expect(chat.canCheck(asked)).toBe(false);
    expect(chat.canCheck({ ...asked, approval: { ...unanswered, approved_at: NOW_S } })).toBe(true);
    // Declined counts too (store.approval_unanswered): only Approve starts one.
    expect(chat.canCheck({ ...asked, approval: { ...unanswered, declined_at: NOW_S } })).toBe(false);
    expect(chat.canCheck({ id: "p", text: "plain" })).toBe(true);
    // A wait gone wrong with an unanswered approval offers the card's answers, not a check.
    expect(W.inTrouble(asked, NOW_S)).toBe(true);
    expect(W.troubleActions(asked, NOW_S)).toEqual(["approve_now", "decline", "notneeded"]);
    expect(W.troubleActions(byId("w8"), NOW_S)).toEqual(["recheck", "take_back"]);
    // A PR closed unmerged never merges: Approve now doesn't say "instead of when it merges".
    expect(W.approveNowLine(asked, NOW)).toBe("Approve now? An agent does this right away:");
    expect(VIEW_JS).toMatch(/troubleActions\(t, /);
  });

  it("2. a check still \"starting\" after five minutes did not start", () => {
    const fresh: Item = { id: "s1", text: "Confirm it", wait: met, check: { session: "", state: "starting", at: NOW_S - 60 } };
    const stale: Item = { ...fresh, id: "s2", check: { session: "", state: "starting", at: NOW_S - 6 * 60 } };
    expect(W.STARTING_STALE_S).toBe(300);
    expect(W.checkBusy(fresh, NOW_S)).toBe(true);
    expect(W.checkBusy(stale, NOW_S)).toBe(false);
    expect(W.handledKind(fresh, NOW_S)).toBe("checking");
    expect(W.handledKind(stale, NOW_S)).toBe("");
    expect(W.inTrouble(stale, NOW_S)).toBe(true);
    expect(W.waitLine(stale, NOW)).toBe("The check didn't start.");
    expect(W.troubleActions(stale, NOW_S)).toEqual(["recheck", "take_back"]);
    expect(chat.checking(fresh, NOW_S)).toBe(true);
    expect(chat.checking(stale, NOW_S)).toBe(false);
    const split = W.splitYourList([fresh, stale], NOW_S);
    expect(split.handled.map((h: { item: Item }) => h.item.id)).toEqual(["s1"]);
    expect(split.mine.map((t: Item) => [t.id, t.kind])).toEqual([["s2", "needs_you"]]);
    const phone = pw();
    for (const t of [fresh, stale]) {
      expect(phone.handledKind(t, NOW_S), t.id).toBe(W.handledKind(t, NOW_S));
      expect(phone.waitLine(t, NOW), t.id).toBe(W.waitLine(t, NOW));
    }
  });

  it("3. the approval's words are the action, not the whole to-do, and only sent when the person changed them", () => {
    expect(W.actionWords("After it merges, restart the worker fleet")).toBe("restart the worker fleet");
    expect(W.actionWords("Once PR #9 merges, Kick off the backfill job")).toBe("kick off the backfill job");
    expect(W.actionWords("When it is live, the dashboard goes to production")).toBe("the dashboard goes to production");
    expect(W.actionWords("Rotate the production keys")).toBe("rotate the production keys");
    const long = W.actionWords("Do " + "something rather long ".repeat(30));
    expect(long.length).toBeLessThanOrEqual(300);
    expect(long.endsWith(" ")).toBe(false);
    expect("Do " + "something rather long ".repeat(30)).toContain(long.slice(3));
    // Creating one from the form: the action words.
    const plain: Item = { id: "f1", text: "After it merges, restart the worker fleet" };
    const f = { ...W.formStart(plain), pr: PR + "77", approve: true };
    expect(W.formBody(f, plain)).toEqual({ on: "pr_merged", pr_url: PR + "77", approval: { what: "restart the worker fleet" } });
    // Editing a wait that has one: left out unless the box changed; unticked sends "".
    const has: Item = { ...plain, wait: { on: "pr_merged", pr_url: PR + "77", state: "waiting", since: NOW_S }, approval: { what: "restart the worker fleet", token: "t" } };
    const g = W.formFor(has);
    expect(g.approve).toBe(true);
    expect(W.formBody(g, has)).toEqual({ on: "pr_merged", pr_url: PR + "77" });
    expect(W.formBody({ ...g, approve: false }, has)).toEqual({ on: "pr_merged", pr_url: PR + "77", approval: "" });
    // The suggestion: the action words too.
    const sug: Item = { id: "s", text: "Once PR #9 merges, Restart the workers", suggest: { on: "pr_merged", pr_url: PR + "9", approval: true, why: "" } };
    expect(W.suggestBody(sug)).toEqual({ on: "pr_merged", pr_url: PR + "9", approval: { what: "restart the workers" } });
    // A 400 reads in plain words, never the field's message.
    for (const err of ["wait.at goes with on: time only", "approval.what must say the one action, in plain words", "wait.delay_min must be whole minutes"]) {
      const line = W.refusalLine(400, { error: err });
      expect(line, err).not.toMatch(/wait\.|approval\.|_min|_url/);
    }
    expect(VIEW_JS).not.toMatch(/f\.approve = !!approvalOf\(t\)/);
  });

  it("4. the card quotes the action on its own line, and the lines read right for any action", () => {
    const t: Item = { id: "c", text: "Deploy build 9", wait: met, approval: { what: "Deploy build 9 to production after it merges", token: "t" } };
    expect(W.approvalWords(t)).toEqual({
      seen: "PR #405 merged 14:20. This changes something outside the code, so it waits for you.",
      ask: "If you approve, an agent does this once and reports what it did. Nothing else:",
      action: "Deploy build 9 to production after it merges",
    });
    const waitingAsk: Item = { id: "w", text: "x", wait: { on: "pr_merged", pr_url: PR + "405", state: "waiting", since: NOW_S - H }, approval: { what: "Deploy build 9", token: "t" } };
    expect(W.waitLine(waitingAsk, NOW)).toBe("When PR #405 merges, you're asked to approve this; then an agent does it.");
    expect(W.approveNowLine(waitingAsk, NOW)).toBe("Approve now? An agent does this right away instead of when PR #405 merges:");
    const orphan: Item = { id: "o", text: "x", wait: met, check: { session: "", state: "stopped", error: "the check didn't start (the server restarted)" } };
    expect(W.waitLine(orphan, NOW)).toBe("The check didn't start (the server restarted).");
    expect(W.suggestLine({ id: "s", text: "x", suggest: { on: "pr_merged", pr_url: PR + "433" } })).toBe("This reads like something an agent could check when pull request (PR) #433 merges.");
    expect(VIEW_JS).toContain('"when a pull request (PR) merges"');
    expect(VIEW_JS).toMatch(/mfx-todo-approval-what/);
    const phone = pw();
    expect(phone.approvalWords(t)).toEqual(W.approvalWords(t));
    expect(phone.waitLine(waitingAsk, NOW)).toBe(W.waitLine(waitingAsk, NOW));
    expect(phone.waitLine(orphan, NOW)).toBe(W.waitLine(orphan, NOW));
  });
});

describe("the backend's second round", () => {
  const pw = () => {
    const win: Record<string, unknown> = {};
    new Function("window", fs.readFileSync(ROOT + "backend/web/static/mobile-todo.js", "utf8"))(win);
    return (win.MindFlockHomeTodo as { _waits: Record<string, (...a: unknown[]) => unknown> })._waits;
  };

  it("a check refused for an unanswered approval says so and goes to its card", () => {
    const out = chat.checkOutcome([{ id: "a", ok: false, code: "needs_approval", error: "this to-do waits for the person's approval" }, { id: "b", ok: true }]);
    expect(out.needsApproval).toEqual(["a"]);
    expect(out.errors).toEqual([]);
    expect(W.NEEDS_APPROVAL_LINE).toBe("This one waits for your approval.");
    expect(VIEW_JS).toMatch(/needsApproval/);
    expect(VIEW_JS).toMatch(/NEEDS_APPROVAL_LINE/);
    expect(pw().checkRefusal(409, { code: "needs_approval" })).toBe("This one waits for your approval.");
  });

  it("an approve that started a check but approved nothing says it changed and redraws", () => {
    const todo = { id: "x", text: "t", approval: { what: "deploy", token: "t2" }, check: { state: "working", session: "s" } };
    const res = W.approveResult(200, { todo, approved: false });
    expect(res).toMatchObject({ approved: false, stale: true, error: "It changed while the agent was starting, so nothing was approved. Read it again." });
    expect(W.approveResult(200, { todo, approved: true }).approved).toBe(true);
    // needs_approval at approve time: it changed between the check and the claim.
    expect(W.approveResult(409, { code: "needs_approval", error: "Couldn't start the check: …", todo })).toMatchObject({ stale: true, error: "It changed while the agent was starting, so nothing was approved. Read it again." });
    expect(pw().approveResult(200, { todo, approved: false })).toEqual(W.approveResult(200, { todo, approved: false }));
  });

  it("a wait change while a check runs says to wait for it", () => {
    expect(W.refusalLine(409, { error: "an agent check of this to-do is running: set the wait after it reports" })).toBe("An agent is checking this right now. Change it when the check is done.");
    expect(VIEW_JS).toMatch(/st === 409 && path === "wait"/);
  });

  it("an Approve now whose start failed leaves the wait waiting: no card, never \"It's live\"", () => {
    const waitingLive = { id: "e", text: "Publish it", wait: { on: "live", pr_url: PR + "9", state: "waiting", since: NOW_S - H }, approval: { what: "publish it", token: "t" } };
    const res = W.approveResult(502, { error: "Couldn't start the check: claude isn't installed", code: "start_failed", todo: waitingLive });
    expect(res.approved).toBe(false);
    expect(W.wantsApproval(res.todo, NOW_S)).toBe(false);
    expect(W.approvalWords(waitingLive).seen).not.toMatch(/It's live/);
    expect(W.approvalWords(waitingLive).seen).toBe("It hasn't happened yet: you're asked when it is live (a few minutes after PR #9 merges). This changes something outside the code, so it waits for you.");
    expect(pw().approvalWords(waitingLive)).toEqual(W.approvalWords(waitingLive));
  });

  it("the server's approval words are drawn, and a kept approval is said under the box", () => {
    const sug = { id: "s", text: "After it merges, deploy it", suggest: { on: "pr_merged", pr_url: PR + "9", approval: true, why: "" } };
    expect(W.formFor(sug).approve).toBe(true);
    const has = { id: "h", text: "x", approval: { what: "deploy", token: "t" } };
    expect(W.formFor(has).approve).toBe(true);
    const f = { ...W.formFor(sug), approve: false };
    const back = { ...sug, wait: { on: "pr_merged", pr_url: PR + "9", state: "waiting", since: NOW_S }, approval: { what: "deploy it to production", token: "t" } };
    expect(W.keptApproval(f, back)).toBe(true);
    expect(W.keptApproval({ ...f, approve: true }, back)).toBe(false);
    expect(W.keptApproval(f, { ...back, approval: undefined })).toBe(false);
    expect(W.KEPT_APPROVAL_LINE).toBe("This still asks you first, because it changes something outside the code.");
    expect(VIEW_JS).toMatch(/keptApproval\(/);
  });
});

describe("Handled for you agrees with the server's store.handled", () => {
  // tests/unit/test_todo_handled_agreement.py writes this table from
  // store.handled(item, now) and fails when the server's rule changes.
  type Row = { case: unknown[]; now: number; item: Item; handled: boolean };
  const rows = JSON.parse(fs.readFileSync(ROOT + "frontend/src/__tests__/fixtures/todoHandledCases.json", "utf8")) as Row[];
  const win: Record<string, unknown> = {};
  new Function("window", fs.readFileSync(ROOT + "backend/web/static/mobile-todo.js", "utf8"))(win);
  const phone = (win.MindFlockHomeTodo as { _waits: Record<string, (...a: unknown[]) => unknown> })._waits;

  it("all 168 combinations, and a starting check fresh, stale and with no time", () => {
    expect(rows.length).toBe(224);
    const bad: string[] = [];
    for (const r of rows) {
      const k = W.handledKind(r.item, r.now);
      const s = W.splitYourList([r.item], r.now);
      const placed = s.approvals.length + s.mine.length + s.handled.length;
      if (!!k !== r.handled || placed !== 1 || !!phone.handledKind(r.item, r.now) !== r.handled) bad.push(r.case.join("/"));
    }
    expect(bad).toEqual([]);
  });

  it("a stale claim is the person's, with its reason, until the watcher stops it", () => {
    const stale = rows.find((r) => r.case.join("/") === "met/starting/none/false/stale")!;
    expect(W.waitLine(stale.item, new Date(stale.now * 1000))).toBe("The check didn't start.");
    const swept: Item = { ...stale.item, check: { session: "", state: "stopped", error: "the check didn't start (nothing reported back within 5 minutes)" } };
    expect(W.waitLine(swept, new Date(stale.now * 1000))).toBe("The check didn't start (nothing reported back within 5 minutes).");
    expect(phone.waitLine(swept, new Date(stale.now * 1000))).toBe(W.waitLine(swept, new Date(stale.now * 1000)));
  });
});

describe("third review", () => {
  const win: Record<string, unknown> = {};
  new Function("window", fs.readFileSync(ROOT + "backend/web/static/mobile-todo.js", "utf8"))(win);
  const phone = (win.MindFlockHomeTodo as { _waits: Record<string, (...a: unknown[]) => unknown> })._waits;
  const pr = PR + "1";
  const flagged: Item = { id: "g", text: "Deploy after it merges", wait: { on: "pr_merged", state: "waiting", since: NOW_S - 9000, pr_url: pr, flagged_at: NOW_S - 10, error: "closed without merging" }, approval: { what: "deploy build 9", token: "abc" } };
  const declined: Item = { id: "d", text: "Deploy after it merges", kind: "needs_you", wait: { on: "pr_merged", state: "cancelled", since: NOW_S - 9000, pr_url: pr }, approval: { what: "deploy build 9", declined_at: NOW_S - 5, token: "abc" } };

  it("1. the phone's Approve now sends now: true, and both copies give the same answers", () => {
    expect(phone.approveBody(flagged, true)).toEqual({ what: "deploy build 9", seen: "abc", now: true });
    // One table, both copies: they cannot drift again.
    const items: Item[] = [...ITEMS, flagged, declined, { ...declined, wait: { ...(declined.wait as object), state: "met", met_at: NOW_S - 100, seen: "PR #1 merged" } }];
    for (const t of items) {
      for (const now of [false, true]) expect(phone.approveBody(t, now), t.id).toEqual(W.approveBody(t, now));
      const req = W.waitRequest("take_back", t);
      expect(phone.takeBack(t), t.id).toEqual({ path: req.path.replace("/api/todo/items/" + encodeURIComponent(String(t.id)), ""), body: req.body });
      expect(phone.handledKind(t, NOW_S), t.id).toBe(W.handledKind(t, NOW_S));
      expect(phone.wantsApproval(t, NOW_S), t.id).toBe(W.wantsApproval(t, NOW_S));
      expect(phone.inTrouble(t, NOW_S), t.id).toBe(W.inTrouble(t, NOW_S));
      expect(phone.waitLine(t, NOW), t.id).toBe(W.waitLine(t, NOW));
      if (W.approvalOf(t)) {
        expect(phone.approvalWords(t), t.id).toEqual(W.approvalWords(t));
        expect(phone.approveNowLine(t, NOW), t.id).toBe(W.approveNowLine(t, NOW));
      }
    }
  });

  it("2. a declined to-do is the person's own: no plain check, a quiet line, and 'Have an agent do it after all…'", () => {
    expect(chat.canCheck(declined, NOW_S)).toBe(false);
    expect(chat.canCheck({ ...declined, approval: { ...(declined.approval as object), approved_at: NOW_S } }, NOW_S)).toBe(true);
    expect(W.waitLine(declined, NOW)).toBe("You said you'd do this yourself.");
    expect(W.canApproveAfterAll(declined)).toBe(true);
    expect(W.canApproveAfterAll({ ...declined, done: true })).toBe(false);
    expect(W.canApproveAfterAll(flagged)).toBe(false);
    expect(W.approveNowLine(declined, NOW)).toBe("Approve now? An agent does this right away:");
    expect(W.waitRequest("approve_now", declined).body).toEqual({ what: "deploy build 9", seen: "abc", now: true });
    const split = W.splitYourList([declined], NOW_S);
    expect(split.mine.map((t: Item) => [t.id, t.kind])).toEqual([["d", "needs_you"]]);
    expect(VIEW_JS).toContain("Have an agent do it after all…");
    expect(VIEW_JS).toMatch(/canApproveAfterAll\(t\)/);
  });

  it("3. the action words drop an event clause at the end too", () => {
    expect(W.actionWords("Restart the workers after it merges")).toBe("restart the workers");
    expect(W.actionWords("Deploy build 9 to production, once it is live")).toBe("deploy build 9 to production");
    expect(W.actionWords("Cron (PR #1): after it merges, restart the workers")).toBe("restart the workers");
    expect(W.actionWords("Rotate the keys when the PR merges")).toBe("rotate the keys");
    expect(W.actionWords("Ping Sam when ready")).toBe("ping Sam when ready");
  });
});
