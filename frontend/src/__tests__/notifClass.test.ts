/** The bell's number means something (lib/notifClass): it counts only the
 * unread rows that need you; the news is listed after them, dimmed, never
 * counted. Every row kind the bell makes is classified here by name, so a new
 * kind cannot reach the bell without someone deciding which it is. */

import { describe, expect, it } from "vitest";
import { NOTIF_CLASS, bellCount, bellOrder, notifClass, type NotifClass, type NotifEnvelope } from "../lib/notifClass";
import { code, css, fn, has } from "./sourceText";

const N: NotifClass = "needs_you";
const I: NotifClass = "info";

/** Every bell row kind, with each field that changes its class said
 * separately. A row added to the bell needs a line here. */
const EXPECTED: ReadonlyArray<[string, NotifClass, Partial<NotifEnvelope>?]> = [
  ["run.needs_you", N],
  ["run.task_shipped", I],
  ["run.finished", I, { data: { shipped: 3, failed: 0 } }],
  ["run.finished", N, { data: { shipped: 2, failed: 1 } }],
  ["session.created", I],
  ["session.create_failed", N],
  ["session.deleted", I],
  ["session.activity_changed", N, { new: "clarify" }],
  ["session.activity_changed", N, { new: "offline" }],
  ["session.activity_changed", I, { new: "idle" }],
  ["session.activity_changed", I, { new: "working" }],
  ["session.turn_ended", I],
  ["session.job_past_expected", I],
  ["session.long_command", N],
  ["session.stage_changed", I, { new: "committed" }],
  ["session.stage_changed", I, { new: "pushed" }],
  ["session.stage_changed", I, { new: "pr" }],
  ["session.stage_changed", I, { new: "merged" }],
  ["session.stage_changed", I, { new: "precommit" }],
  ["session.stage_changed", N, { new: "interrupt" }],
  ["session.budget_exceeded", N],
  ["session.prompt_sent", I],
  ["session.setup_finished", I, { new: "ok" }],
  ["session.setup_finished", N, { new: "failed" }],
  ["session.setup_finished", I, { new: "failed", data: { hold: false } }],
  ["session.check_finished", I, { new: "ok" }],
  ["session.check_finished", N, { new: "failed" }],
  ["session.red_zone_blocked", I],
  ["session.red_zone_breached", N],
  ["session.red_zone_tampered", N],
  ["session.test_plan_due", N],
  ["session.test_plan_failed", N],
  ["session.test_plan_checked", N, { new: "failed" }],
  ["session.test_plan_checked", I, { new: "ok" }],
  ["session.test_plan_step_failed", I],
  ["session.message", I],
  ["flight.notified", I],
  ["template.run_failed", N],
  ["run.unattended_failed", N],
  ["session.autopilot_changed", N],
  ["template.run_skipped", I],
  ["device.join_requested", N],
  ["device.joined", I],
  ["device.removed", I],
  ["device.pair_unfinished", N],
  ["settings.sync_paused", N],
  ["peer.link_added", I],
  ["peer.link_removed", I],
  ["peer.state", N],
  ["peer.message", N],
  ["peer.relay_changed", N],
  ["peer.joint_proposed", N],
  ["peer.joint_state", I],
  ["peer.joint_contract", N],
  ["peer.mirror_updated", I],
  ["peer.mirror_failed", N],
  ["peer.session_shared", I],
  ["peer.session_unshared", I],
  ["update.available", I],
  ["update.done", I],
  ["update.failed", N],
];

describe("which bell rows need you", () => {
  it.each(EXPECTED.map(([k, c, extra]) => [k + (extra ? " " + JSON.stringify(extra) : ""), k, c, extra] as const))(
    "%s",
    (_label, event, want, extra) => {
      expect(notifClass({ event, ...(extra || {}) })).toBe(want);
    }
  );

  it("the table names exactly the kinds listed above", () => {
    expect(Object.keys(NOTIF_CLASS).sort()).toEqual([...new Set(EXPECTED.map(([k]) => k))].sort());
  });

  it("every kind the bell turns into a row is classified, and nothing else is", () => {
    // notifFromEvent's own case labels (comments dropped): a new `case` with
    // no line in NOTIF_CLASS fails here.
    const body = fn("components/NotificationsBell.tsx", "notifFromEvent");
    const cases = [...body.matchAll(/case "([a-z_]+\.[a-z_]+)":/g)].map((m) => m[1]);
    expect(cases.length).toBeGreaterThan(40);
    expect([...new Set(cases)].sort()).toEqual(Object.keys(NOTIF_CLASS).sort());
  });

  it("an unknown kind is news: an unclassified row never inflates the number", () => {
    expect(notifClass({ event: "session.something_new" })).toBe("info");
  });

  it("went idle, finished, started, put to sleep, woke, committed, pushed, merged: never counted", () => {
    for (const env of [
      { event: "session.turn_ended" },
      { event: "session.created" },
      { event: "session.deleted" },
      { event: "session.activity_changed", new: "idle" },
      { event: "session.stage_changed", new: "committed" },
      { event: "session.stage_changed", new: "pushed" },
      { event: "session.stage_changed", new: "merged" },
      { event: "run.task_shipped" },
      { event: "session.prompt_sent" },
    ])
      expect(notifClass(env), JSON.stringify(env)).toBe("info");
  });
});

describe("the bell's number and list", () => {
  const rows = [
    { ts: 10, need: false, id: "a" },
    { ts: 20, need: true, id: "b" },
    { ts: 30, need: false, id: "c" },
    { ts: 40, need: true, id: "d" },
    { ts: 50, need: false, id: "e" },
  ];
  it("counts only unread rows that need you", () => {
    expect(bellCount(rows, 0)).toBe(2);
    expect(bellCount(rows, 25)).toBe(1);
    expect(bellCount(rows, 40)).toBe(0);
    expect(bellCount([], 0)).toBe(0);
  });
  it("lists the rows that need you first, then the news, each newest first", () => {
    const { needs, news } = bellOrder(rows);
    expect(needs.map((r) => r.id)).toEqual(["d", "b"]);
    expect(news.map((r) => r.id)).toEqual(["e", "c", "a"]);
  });
  it("is wired: the badge reads bellCount, each row carries its class, news is dimmed", () => {
    const bell = code("components/NotificationsBell.tsx");
    expect(has(bell, "const needCount = bellCount(notifs, seenTs);")).toBe(true);
    expect(has(bell, 'const need = notifClass(env) === "needs_you";')).toBe(true);
    expect(has(bell, '{needCount > 99 ? "99+" : String(needCount)}')).toBe(true);
    expect(has(bell, '(n.need ? " is-need" : " is-news")')).toBe(true);
    expect(has(bell, "{needRows.map(renderRow)}")).toBe(true);
    expect(has(bell, "{newsRows.map(renderRow)}")).toBe(true);
    const sheet = css("components/NotificationsBell.css");
    expect(sheet).toContain(".notif-item.is-news {");
    // The two runs' heads are ui/Menu group labels (T-024).
    expect(has(bell, '<div className="mf-mlabel" id="notif-group-news">')).toBe(true);
  });
  it("heads the counted rows Alerts, as the badge says, never Needs you", () => {
    const bell = code("components/NotificationsBell.tsx");
    const head = bell.slice(bell.indexOf('id="notif-group-need"'), bell.indexOf("</div>", bell.indexOf('id="notif-group-need"')));
    expect(head).toContain("Alerts");
    expect(head).not.toContain("Needs you");
  });
});
