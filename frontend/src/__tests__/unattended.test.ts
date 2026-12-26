/** Runs that started by themselves and didn't succeed (lib/unattended,
 * backend core/unattended.py): the reason's words, the one bell row and OS
 * notification per run, the Settings switch, Decisions' rows and cards for a
 * schedule that didn't start, the Schedule card's health, and To-do's row
 * words for a remote failed route. */

import { describe, expect, it } from "vitest";
import type { Instance, OutboxWaiting } from "../api/types";
import type { EventEnvelope } from "../state/queries";
import { ApiError } from "../api/client";
import {
  failureFacts,
  failureLine,
  healthFailing,
  healthLines,
  healthTellsLast,
  routeActionError,
  unattendedNote,
  type RunFailure,
} from "../lib/unattended";
import { notifFromEvent } from "../components/NotificationsBell";
import { code } from "./sourceText";
import { desktopNoteFor } from "../lib/desktopNotify";
import { waitingActions, waitingChip } from "../components/outbox/outbox";
import { cardSubject, decisionCards, typeWords } from "../lib/decisions";
import { rowAsk, rowChip } from "../components/todo/todoWords";

const AT = 1_765_800_000;
const SIGNED_OUT: RunFailure = {
  code: "signed_out",
  text: "Couldn't start: Claude is logged out on ethans-mac-mini",
  fix: "Log in there, then Run it again",
  retry: "Run it again starts the agent again with the same task",
  step: "Draft the post",
  at: AT,
  device: "ethans-mac-mini",
};

const env = (event: string, data: Record<string, unknown>, session = ""): EventEnvelope =>
  ({ seq: 1, event, session, old: null, new: null, ts: AT, data }) as EventEnvelope;

describe("the reason, in plain words", () => {
  it("one line: the reason, then the fix", () => {
    expect(failureLine(SIGNED_OUT)).toBe("Couldn't start: Claude is logged out on ethans-mac-mini — Log in there, then Run it again");
    expect(failureLine({ ...SIGNED_OUT, fix: "" })).toBe(SIGNED_OUT.text);
    expect(failureLine(null)).toBe("");
  });

  it("the detail pane lists what happened, the stop, when, the fix and what Retry does", () => {
    const facts = failureFacts(SIGNED_OUT, AT + 3 * 3600);
    expect(facts.map((f) => f.label)).toEqual(["What happened", "Stopped at", "When", "What to do", "Run it again"]);
    expect(facts[2].text).toContain("3h ago");
    expect(failureFacts({ ...SIGNED_OUT, step: "", fix: "", retry: "" }).map((f) => f.label)).toEqual(["What happened", "When"]);
  });

  it("a route action on another device that didn't land says why in words", () => {
    expect(routeActionError(new ApiError(502, "x", { error: "device 'mini' unreachable" }), "mini")).toBe(
      "Couldn't reach mini: it isn't answering. Try again when it's back"
    );
    expect(routeActionError(new ApiError(0, "x", null), "mini")).toContain("isn't answering");
    expect(routeActionError(new ApiError(404, "Not Found", { detail: "Not Found" }), "mini")).toBe(
      "mini needs updating before it can be moved on from here — open the session there for now"
    );
    // Our own 404 (no route there now) is the server's sentence.
    expect(routeActionError(new ApiError(404, "x", { error: "no_route", detail: "post isn't on a route now" }), "mini")).toBe(
      "post isn't on a route now"
    );
  });
});

describe("one notification per run", () => {
  const data = {
    key: "flight:f1",
    session: "ethans-mac-mini::are-drafting-week-s-post",
    reason: SIGNED_OUT,
    title: "Scheduled run of “Weekly blog post” didn't succeed",
    detail: "Couldn't start: Claude is logged out on ethans-mac-mini — Log in there, then Run it again",
  };

  it("the toast's words", () => {
    expect(unattendedNote(data)).toEqual({ title: data.title, body: data.detail });
    expect(unattendedNote({ key: "x" })).toBeNull();
  });

  it("the bell: one row per run, under its own switch, opening Decisions", () => {
    const n = notifFromEvent(env("run.unattended_failed", data));
    expect(n).toMatchObject({
      text: data.title + " — " + data.detail,
      rule: "unattended_failed",
      dedupe: "unattended:flight:f1",
      session: data.session,
      decisions: true,
    });
    // The older template row stays quiet when this one told it.
    expect(notifFromEvent(env("template.run_failed", { detail: "couldn't start", covered_by: "unattended_failed" }))).toBeNull();
    expect(notifFromEvent(env("template.run_failed", { detail: "couldn't start" }))?.rule).toBe("template_run_failed");
  });

  it("the desktop app's OS notification opens Decisions on it", () => {
    expect(desktopNoteFor("run.unattended_failed", data)).toEqual({
      title: data.title,
      body: data.detail,
      target: "decisions:" + data.session,
    });
    expect(desktopNoteFor("run.unattended_failed", { key: "x" })).toBeNull();
  });

  it("its switches are in Settings → Notifications' This computer group (the server's, notify.py NOTIFY_GROUPS)", () => {
    // The groups and their order are the server's now (T-065):
    // tests/unit/test_notify_groups.py and sweepSettingsFirstrun's
    // SERVER_GROUPS pin them; here, that the screen draws rules by group.
    expect(code("components/settings/screens/Notifications.tsx")).toContain("groupRules(rules, labels)");
  });
});

describe("a schedule that didn't start, in Decisions", () => {
  const w: OutboxWaiting = {
    key: "unattended::missed:plan:p1",
    title: "",
    kind: "unattended",
    reason: "Didn't start at Mon 09:00: ethans-mac-mini was offline then",
    since: AT,
    text: "Scheduled run of “Nightly” didn't start",
    actions: ["run_now", "dismiss"],
    unattended: {
      key: "missed:plan:p1",
      name: "Nightly",
      by: "schedule",
      device: "",
      reason: { ...SIGNED_OUT, code: "device_offline", text: "Didn't start at Mon 09:00: ethans-mac-mini was offline then", fix: "", step: "" },
      action: { kind: "run_plan", plan_id: "p1" },
    },
  };

  it("Run it now leads, then Dismiss; its chip says why", () => {
    expect(waitingActions(w, { row: false, run: false, task: false }).map((a) => [a.key, a.label, a.primary])).toEqual([
      ["run_now", "Run it now", true],
      ["dismiss", "Dismiss", false],
    ]);
    expect(waitingChip(w)).toEqual({ text: w.reason, cls: "bad" });
  });

  it("its card: why, Run it now / Dismiss, the failure facts", () => {
    const [c] = decisionCards({ instances: [], waiting: [w] });
    expect(c.kind).toBe("unattended");
    expect(c.chip).toEqual({ label: "Didn't start", tone: "failed" });
    expect(c.want).toBe("Scheduled run of “Nightly” didn't start");
    expect(c.approve.op).toEqual({ op: "wait", key: "run_now" });
    expect(c.reject.op).toEqual({ op: "wait", key: "dismiss" });
    expect(c.failure?.code).toBe("device_offline");
    // Its own badge, and no session to steer (not "the whole group").
    expect(typeWords(c, "halted")).toBe("Automatic run");
    expect(c.steer.op).toBeNull();
    expect(c.steer.why).toBe("No session to tell — this run never got one");
    // Its toast names the run, not "the team run".
    expect(cardSubject(c, (t) => t)).toBe("“Nightly”");
  });

  it("a scheduled route's halted card is headed like its notification", () => {
    const inst = {
      title: "flaky-ci",
      status: "Ready",
      flight: { id: "f1", plan_name: "Weekly blog post", state: "halted", by: "schedule", step: { id: "s1", title: "Run the tests", state: "failed" }, failure: { ...SIGNED_OUT, code: "step_failed", text: "Run the tests failed (exit 1)" } },
    } as unknown as Instance;
    const [c] = decisionCards({ instances: [inst], waiting: [] });
    expect(c.want).toBe("Scheduled run of “Weekly blog post” didn't succeed");
    expect(typeWords(c, "halted")).toBe("Route stopped");
  });

  it("its List row: the chip and the reason", () => {
    const r = { key: w.key!, title: "", kind: "approval" as const, waiting: w };
    expect(rowChip(r)).toEqual({ label: "Didn't start", tone: "failed" });
    expect(rowAsk(r).text).toBe(w.reason);
  });
});

describe("schedules missed while this device was away", () => {
  // Backend core/unattended `_report_away`: ONE quiet item for the gap, its
  // runs listed, Open Schedule (each schedule's own Run now is there).
  const item = {
    key: "missed:away:1765790000",
    kind: "missed",
    name: "",
    by: "schedule",
    push: false,
    quiet: true,
    reason: { ...SIGNED_OUT, code: "missed", text: "MindFlock wasn't running from 23:10 to 07:02", fix: "", step: "" },
    action: { kind: "schedule" },
    runs: [
      { kind: "plan", key: "p1", name: "Hourly sync", due: AT - 3600 },
      { kind: "template", key: "nightly", name: "Nightly", due: AT - 7200 },
    ],
    title: "2 scheduled runs didn't start",
    detail: "MindFlock wasn't running from 23:10 to 07:02",
  };
  const w: OutboxWaiting = {
    key: "unattended::" + item.key,
    title: "",
    kind: "unattended",
    reason: item.reason.text,
    since: AT,
    text: item.title,
    actions: ["schedule", "dismiss"],
    unattended: { ...item, device: "" },
  };

  it("is never a toast or an OS notification", () => {
    expect(unattendedNote(item)).toBeNull();
    expect(desktopNoteFor("run.unattended_failed", item)).toBeNull();
    // The same item, not quiet, is announced: the flag is what holds it back.
    expect(unattendedNote({ ...item, quiet: false })).not.toBeNull();
  });

  it("Open Schedule leads, then Dismiss", () => {
    expect(waitingActions(w, { row: false, run: false, task: false }).map((a) => [a.key, a.label, a.primary])).toEqual([
      ["schedule", "Open Schedule", true],
      ["dismiss", "Dismiss", false],
    ]);
  });

  it("its card's main button opens Schedule", () => {
    const [c] = decisionCards({ instances: [], waiting: [w] });
    expect(c.kind).toBe("unattended");
    expect(c.approve.label).toBe("Open Schedule");
    expect(c.approve.op).toEqual({ op: "wait", key: "schedule" });
    expect(c.reject.op).toEqual({ op: "wait", key: "dismiss" });
  });
});

describe("a remote failed route's List row says why", () => {
  it("the reason and the fix, not just Step failed", () => {
    const inst = {
      title: "ethans-mac-mini::post",
      flight: { id: "f1", state: "halted", reason: "Halted at Draft the post", failure: SIGNED_OUT },
    } as unknown as Instance;
    const r = { key: inst.title, title: inst.title, kind: "halted" as const };
    expect(rowAsk(r, inst).text).toBe(failureLine(SIGNED_OUT));
    // Without a failure the route's own reason still shows (it used to be
    // blank for another device's route: no waiting row here).
    const plain = { ...inst, flight: { ...inst.flight!, failure: null, reason: "Run the tests: exited 1" } } as Instance;
    expect(rowAsk(r, plain).text).toBe("Run the tests: exited 1");
  });
});

describe("the Schedule card's health", () => {
  const now = new Date(AT * 1000);

  it("a failed last run says why and the fix, and marks the card", () => {
    const h = { state: "failed", at: AT - 3600, text: "Failed: …", reason: SIGNED_OUT, missed: 0 };
    const [line] = healthLines(h, now);
    expect(line.tone).toBe("failed");
    expect(line.text).toMatch(/^Last run failed today \d\d:\d\d: Couldn't start: Claude is logged out on ethans-mac-mini — Log in there, then Run it again$/);
    expect(healthFailing(h)).toBe(true);
    expect(healthTellsLast(h)).toBe(true);
  });

  it("a run that didn't start, a good one, and missed due times", () => {
    expect(healthLines({ state: "did_not_start", at: AT, text: "Didn't start: the folder /gone is not there", missed: 0 }, now)[0].text).toMatch(
      /^Last run didn't start today \d\d:\d\d: the folder \/gone is not there$/
    );
    const ok = healthLines({ state: "succeeded", at: AT, text: "Succeeded", missed: 0 }, now);
    expect(ok).toEqual([{ text: expect.stringMatching(/^Last run succeeded today /), tone: "ok" }]);
    expect(healthFailing({ state: "succeeded", at: AT, text: "", missed: 0 })).toBe(false);
    const missed = healthLines(
      {
        state: "none",
        at: null,
        text: "",
        missed: 2,
        missed_at: AT - 60,
        reason: { ...SIGNED_OUT, code: "missed", text: "MindFlock wasn't running then", fix: "" },
      },
      now
    );
    expect(missed).toEqual([{ text: expect.stringMatching(/^2 due times passed with no run \(last today \d\d:\d\d\): MindFlock wasn't running then$/), tone: "failed" }]);
    expect(healthFailing({ state: "none", at: null, text: "", missed: 1 })).toBe(true);
    expect(healthTellsLast({ state: "skipped", at: AT, text: "", missed: 0 })).toBe(false);
  });
});

describe("the rail chip's tooltip", () => {
  it("a failed scheduled route's chip says why and the fix", async () => {
    const { haltedHint } = await import("../lib/sessionState");
    const hint = haltedHint({ plan_name: "Weekly blog post", reason: "Halted at Draft the post", step: { title: "Draft the post" }, failure: SIGNED_OUT });
    expect(hint.split("\n")[0]).toBe("Step failed at Draft the post — " + failureLine(SIGNED_OUT));
  });
});
