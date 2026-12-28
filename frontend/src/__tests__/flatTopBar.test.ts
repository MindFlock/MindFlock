/** Sky round 8 — flatten: the owner didn't love "sources (intake) schedule and
 * verify tabs within the flight thing" ("menus within menus within menus"),
 * so the top bar is flat again — New · Grid / Sky · Intake · Verify ·
 * Schedule · Settings — the Flights dialog is retired, its old addresses land
 * where they belong now, flyways live on the Sky's shelf, and the scheduled
 * ones also show in Schedule. */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";
import type { FlightPlan } from "../lib/flights";

/** A Map-backed localStorage, installed BEFORE the store module loads. */
const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { useUi } = await import("../state/store");
const { KEYMAP } = await import("../lib/keymap");
const { installSurfaceHash, hashFor, parseHash } = await import("../lib/surfaceHash");
const { useBehaviorsFocus } = await import("../lib/behaviorsFocus");
const { TEMPLATES_UI_INIT, formFromTemplate, scheduledFlyways, scheduleEntries, nextAcross, planWithSkip, planWithWhen, barePlan, planAsTemplate } = await import(
  "../components/dialogs/TemplatesDialog"
);
const { ScheduledTabView, timerMenu } = await import("../components/work/ScheduledTab");

const TOPBAR = code("components/TopBar.tsx");

afterEach(() => {
  useBehaviorsFocus.setState({ request: null, boardRequested: false });
  useUi.getState().closeDialog();
  useUi.getState().takeSkyShelf();
  useUi.getState().setView("grid");
});

const open = () => [useUi.getState().openDialog, useUi.getState().dialogTarget];

describe("the upper bar is what you do; the lower bar is where you are (SPEC §5.1)", () => {
  it("+ New, the top box, ⋯, ? and Settings — no Flights, Verify, Incoming work or Schedule button on it", () => {
    const at = ['id="new-btn"', "<TopBoxSlot", "<MoreMenu", '{showHelp && <HelpMenu />}', 'id="settings-btn"'].map((s) => TOPBAR.indexOf(s));
    expect(at.every((x, i) => x > 0 && (i === 0 || x > at[i - 1])), at.join(",")).toBe(true);
    for (const gone of ['id="flights-btn"', 'openDialogFor("flights"', 'id="verify-btn"', 'openDialogFor("verify")', 'id="intake-btn"', 'id="schedule-btn"'])
      expect(TOPBAR, gone).not.toContain(gone);
  });

  it("Incoming is the loop's first tab, opening today's dialog until it is a view of its own", () => {
    const lower = code("components/LowerBar.tsx");
    expect(lower).toContain('incoming: () => openDialogFor("intake"),');
    expect(lower).toContain('kbd: s.key("intake"),');
    // Open, or under a dialog opened over it (judge 7 newcomer 6).
    expect(lower).toContain('const incomingOpen = useUi((s) => pageShown(s)?.name === "intake");');
  });

  it("the Needs you tab counts what needs you — the server's one count (lib/oneList), else lib/needsYou, else the work to check", () => {
    const lower = code("components/LowerBar.tsx");
    expect(lower).toContain("const oneCount = useOneCount();");
    expect(lower).toContain("const tally = todoTally(oneCount ? oneCount.count : ownNeeds, useTodoBadge());");
    expect(lower).toContain("const ownNeeds = needsYouCount(useNeedsYou());");
    expect(lower).toContain(': placePill(tally);');
    // While the stack is open it says the number itself (T-034), unless the
    // server's count is there: then that is the one number (T-173).
    expect(lower).toContain("const shown = live === undefined || oneCount ? pill : live;");
    expect(lower).toContain("needs: shown ? shown.n : 0,");
    expect(TOPBAR).not.toContain("useNeedsYou");
  });
});

describe("the keys", () => {
  const run = (id: string) => KEYMAP.find((k) => k.id === id)!.run({} as KeyboardEvent);

  it("Alt+I → Incoming › Arrived, Alt+S → Incoming › Scheduled, under their old ids (a rebind survives)", () => {
    for (const [id, key, help, target] of [
      ["intake", "i", "Incoming — tickets, PRs and issues that arrived (Arrived)", null],
      ["schedule", "s", "Incoming › Scheduled — everything on a timer", "scheduled"],
    ] as const) {
      const k = KEYMAP.find((e) => e.id === id)!;
      expect(k, id).toMatchObject({ key, alt: true });
      if (typeof help === "string") expect(k.help?.[2]).toBe(help);
      else expect(k.help?.[2]).toMatch(help);
      run(id);
      expect(open(), id).toEqual(["intake", target]);
    }
  });

  it("Alt+V (its old id) flies the Overview to the next behaviors that need you — no dialog", () => {
    useUi.getState().closeDialog();
    const k = KEYMAP.find((e) => e.id === "verify")!;
    expect(k).toMatchObject({ key: "v", alt: true });
    expect(k.help?.[2]).toBe("Go to the next Verify stop that needs you");
    run("verify");
    expect(open()).toEqual([null, null]);
    expect(useUi.getState().view).toBe("sky");
    expect(useBehaviorsFocus.getState().request).toMatchObject({ next: true });
  });
});

describe("the palette", () => {
  const p = code("components/palette/CommandPalette.tsx");
  it("Incoming work… / Schedule… open the dialogs; Behaviors fly the Canvas; Go to the Canvas / Terminals / Routes; Saved routes… is the shelf", () => {
    expect(p).toContain('run: () => ui.openDialogFor("intake"),');
    expect(p).not.toContain('label: "Verify…"');
    expect(p).toContain('label: "Go to the next Verify stop that needs you",');
    expect(p).toContain("run: () => openBehaviors({ next: true }),");
    // The board is named Verify now; the retired word still finds it.
    expect(p).toContain('label: "Show the Verify board",');
    expect(p).toMatch(/label: "Show the Verify board",\s*keywords: "[^"]*behaviors board/);
    expect(p).not.toContain('label: "Show the Behaviors board"');
    expect(p).toContain("run: () => openBehaviors({ board: true }),");
    expect(p).toContain('label: "Schedule…"');
    expect(p).toContain('label: "Go to the Canvas (Routes)",');
    expect(p).toContain('label: "Go to Terminals",');
    expect(p).toContain('label: "Go to Routes", hint: "Alt+R",');
    expect(p).toMatch(/label: "Saved routes…",[\s\S]{0,200}run: \(\) => ui\.showFlyways\(\),/);
    expect(p).not.toContain('label: "Flights…"');
    expect(p).not.toContain('"flights"');
  });
});

describe("the Flights dialog is retired", () => {
  it("nothing mounts it, nothing opens it, and the store never holds it", () => {
    expect(code("App.tsx")).not.toContain("FlightsDialog");
    for (const gone of ["components/flights/FlightsDialog.tsx", "components/flights/PlanEditor.tsx", "components/flights/FlightsDialog.css"])
      expect(() => code(gone), gone).toThrow();
    useUi.getState().openDialogFor("flights", "sources/prs");
    expect(open()).toEqual(["intake", "prs"]);
    expect(hashFor("flights", null)).toBe("");
    expect(parseHash("#flights")).toBeNull();
  });

  it("the two dialogs open standalone, on their own deep links; Verify is no dialog", () => {
    useUi.getState().openDialogFor("intake", "tickets:jira");
    expect(open()).toEqual(["intake", "tickets:jira"]);
    expect(hashFor("intake", "tickets:jira")).toBe("#incoming/tickets%3Ajira");
    // Its old address still lands (SPEC §14.1).
    expect(parseHash("#intake/tickets%3Ajira")).toEqual({ name: "intake", target: "tickets:jira" });
    // A Verify dialog is no surface: no hash of its own (#verify links land
    // on #behaviors — shellRound4.test.ts).
    expect(hashFor("verify", "feature/x")).toBe("");
    expect(parseHash("#verify")).toBeNull();
    // The Schedule window retired into Incoming › Scheduled (T-055).
    useUi.getState().openDialogFor("templates", "new");
    expect(open()).toEqual(["intake", "scheduled:new"]);
    expect(hashFor("intake", "scheduled:new")).toBe("#incoming/scheduled");
    expect(hashFor("schedule", "new")).toBe("#incoming/scheduled");
    // Nothing embeds them any more.
    for (const f of ["App.tsx", "components/flights/SkyView.tsx", "components/flights/SkyDrawer.tsx"]) expect(code(f), f).not.toContain("embedded");
  });
});

describe("the old #flights links land where they belong now", () => {
  const fakeWin = (hash: string) => {
    const loc = { pathname: "/", search: "", hash };
    const calls: string[] = [];
    const win = {
      location: loc,
      history: {
        pushState: (_d: unknown, _u: string, url: string) => {
          calls.push("push " + url);
          loc.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "";
        },
        replaceState: (_d: unknown, _u: string, url: string) => {
          calls.push("replace " + url);
          loc.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "";
        },
        back: () => {},
      },
      addEventListener: () => {},
      removeEventListener: () => {},
    } as unknown as Window;
    return { win, loc, calls };
  };

  /** [old link, what is open, the view, the shelf request, the URL after,
   * the behaviors request (docs/behaviors.md §4)] */
  type Behaviors = { board?: boolean; branch?: string } | null;
  const TABLE: Array<[string, [string | null, string | null], "grid" | "sky", string | null, string, Behaviors?]> = [
    ["#flights", [null, null], "sky", null, "#routes/canvas"],
    ["#flights/sky", [null, null], "sky", null, "#routes/canvas"],
    ["#flights/sky/fix-login", [null, null], "sky", null, "#routes/canvas/fix-login"],
    ["#flights/board", [null, null], "sky", null, "#routes/canvas"],
    ["#flights/flyways", [null, null], "sky", "", "#routes/canvas"],
    ["#flights/flyways/p_1", [null, null], "sky", "p_1", "#routes/canvas"],
    ["#flights/plans/builtin%3Aticket", [null, null], "sky", "builtin:ticket", "#routes/canvas"],
    ["#flights/sources", ["intake", null], "grid", null, "#incoming"],
    ["#flights/sources/tickets%3Ajira", ["intake", "tickets:jira"], "grid", null, "#incoming/tickets%3Ajira"],
    // Checklists are behaviors in the Sky now: the board, or that branch's.
    ["#flights/checklists", [null, null], "sky", null, "#behaviors", { board: true }],
    ["#flights/checklists/feature%2Fx", [null, null], "sky", null, "#routes/canvas", { branch: "feature/x" }],
    ["#flights/schedule", ["intake", "scheduled"], "grid", null, "#incoming/scheduled"],
  ];

  it.each(TABLE)("%s", (hash, dialog, view, shelf, after, behaviors = null) => {
    // Each link from a whole-sky pick (a This session pick would keep its
    // session's #routes/canvas/<title> address).
    useUi.setState({ skyMode: "mine", focused: null } as never);
    const w = fakeWin(hash);
    const off = installSurfaceHash(w.win);
    const s = useUi.getState();
    expect([s.openDialog, s.dialogTarget]).toEqual(dialog);
    expect(s.view).toBe(view);
    expect(s.skyShelf?.plan ?? null).toBe(shelf);
    // Rewritten in place, so Back from it closes rather than re-opens.
    expect(w.loc.hash).toBe(after);
    expect(w.calls.every((c) => c.startsWith("replace "))).toBe(true);
    const req = useBehaviorsFocus.getState().request;
    expect(req ? { ...req, n: undefined } : null).toEqual(behaviors ? { ...behaviors, n: undefined } : null);
    off();
  });

  it("a #behaviors link flies the Overview to the board or that plan, and keeps its address", () => {
    for (const [hash, want] of [
      ["#behaviors", { board: true }],
      ["#behaviors/fix-login", { planId: "fix-login" }],
    ] as const) {
      useUi.getState().setView("grid");
      const w = fakeWin(hash);
      const off = installSurfaceHash(w.win);
      expect(useUi.getState().view).toBe("sky");
      expect(useUi.getState().openDialog).toBeNull();
      expect({ ...useBehaviorsFocus.getState().request, n: undefined }).toEqual({ ...want, n: undefined });
      expect(w.loc.hash).toBe(hash);
      expect(w.calls).toEqual([]);
      off();
    }
  });

  it("an old caller's openDialogFor('flights', …) is routed the same way", () => {
    useUi.getState().openDialogFor("flights", "sky/second");
    expect([useUi.getState().view, useUi.getState().skyMode, useUi.getState().focused, useUi.getState().openDialog]).toEqual(["sky", "one", "second", null]);
    useUi.getState().setView("grid");
    useUi.getState().openDialogFor("flights", "checklists/feature/x");
    expect(open()).toEqual([null, null]);
    expect(useUi.getState().view).toBe("sky");
    expect(useBehaviorsFocus.getState().request).toMatchObject({ branch: "feature/x" });
  });
});

describe("flyways live in the Overview", () => {
  it("showFlyways opens the Overview with a shelf request; the Overview takes it once", () => {
    useUi.getState().openDialogFor("schedule");
    useUi.getState().showFlyways("p_1");
    expect(useUi.getState().openDialog).toBeNull();
    expect(useUi.getState().view).toBe("sky");
    expect(useUi.getState().skyShelf?.plan).toBe("p_1");
    useUi.getState().takeSkyShelf();
    expect(useUi.getState().skyShelf).toBeNull();
  });

  it("the Overview opens its shelf and the saved stop's Takes off dialog on the request; the drawer lists no waiting work (Incoming starts it)", () => {
    const sky = code("components/flights/SkyView.tsx");
    expect(sky).toContain("const shelfAsk = useUi((s) => s.skyShelf);");
    expect(sky).toContain("useUi.getState().takeSkyShelf();");
    expect(sky).toContain("if (plan) setTakeoff(plan);");
    expect(sky).not.toContain("onTab=");
    const drawer = code("components/flights/SkyDrawer.tsx");
    // SPEC §7.8: the drawer's "Waiting to start" list retires (Incoming's Start ▾).
    expect(drawer).not.toContain("Waiting to start");
    expect(drawer).not.toContain("useWaiting(");
  });

  it("a saved stop's chip menu resets a built-in or deletes yours (asked in a ui/Confirm); Takes off… opens the route's Starts row", () => {
    const shelf = code("components/flights/StopShelf.tsx");
    expect(shelf).toContain('label: "Reset to default"');
    expect(shelf).toContain('label: "Delete"');
    expect(shelf).toMatch(/<Confirm\s+title=\{"Delete the saved route “" \+ deleting\.name \+ "”\?"\}/);
    expect(shelf).not.toMatch(/\bconfirm\(/);
    expect(code("components/flights/TakeoffDialog.tsx")).toContain('openRoutes("saved", { id: plan.id });');
    expect(code("components/routes/RouteEditor.tsx")).toContain("<RouteStarts");
  });
});

describe("Schedule lists the scheduled chains", () => {
  const NOW = new Date(2026, 9, 14, 9, 0);
  const at = (h: number) => new Date(2026, 9, 14, h, 0).getTime() / 1000;
  const plan = (over: Partial<FlightPlan> & { runs?: Record<string, unknown> }): FlightPlan =>
    ({
      id: "p",
      name: "P",
      description: "",
      builtin: false,
      trigger: { kind: "schedule", schedule: { at: "21:00", days: "daily" }, paused: false },
      session: { repo_path: "/home/me/app", program: "claude", model: "", in_place: false },
      steps: [
        { id: "s1", kind: "agent", title: "Work", config: {}, on_fail: "halt" },
        { id: "s2", kind: "ship", title: "Push", config: {}, on_fail: "halt" },
      ],
      updated: 0,
      ...over,
    }) as FlightPlan;
  const FLYWAYS = [
    plan({ id: "p_manual", name: "By hand", trigger: { kind: "manual", schedule: null, paused: false } }),
    plan({ id: "p_late", name: "Nightly deps", runs: { next_at: at(21), schedule_label: "Every day at 21:00", last_at: at(8), last_session: "nightly-oct14" } }),
    plan({ id: "p_soon", name: "Standup notes", runs: { next_at: at(11), schedule_label: "Weekdays at 11:00", last_error: "repo moved", last_status: "failed" } }),
    plan({ id: "p_held", name: "Held", trigger: { kind: "schedule", schedule: { at: "08:00", days: "daily" }, paused: true }, runs: { paused: true, schedule_label: "Every day at 08:00" } }),
  ];
  const view = (flyways: FlightPlan[] | null) =>
    renderToStaticMarkup(
      createElement(ScheduledTabView, {
        templates: [],
        ui: TEMPLATES_UI_INIT,
        form: formFromTemplate(null),
        busy: false,
        loaded: true,
        onForm: () => {},
        dispatch: () => {},
        onSave: () => {},
        onDelete: () => {},
        now: NOW,
        flyways,
      })
    );

  it("only the flyways with a schedule trigger, soonest first, paused last", () => {
    expect(scheduledFlyways(FLYWAYS).map((p) => p.id)).toEqual(["p_soon", "p_late", "p_held"]);
  });

  it("ONE list: templates and saved stops on a schedule side by side, soonest first, paused last", () => {
    const tpl = { name: "nightly", repo_path: "/home/me/app", prompt: "x", schedule: { at: "12:00", days: "daily" as const } };
    const status = { runs: { nightly: { next_at: at(12) } }, runs_here: true, runs_on: "" };
    const unset = plan({ id: "p_unset", name: "No time yet", trigger: { kind: "schedule", schedule: null, paused: false } });
    const order = scheduleEntries([tpl], status, [...FLYWAYS, unset]).map((e) => (e.kind === "template" ? "t:" + e.t.name : e.f.id));
    expect(order).toEqual(["p_soon", "t:nightly", "p_late", "p_held"]);
    expect(nextAcross([tpl], status, FLYWAYS)).toEqual({ name: "Standup notes", at: at(11) });
  });

  it("each saved route on a timer is a row with a setup's verbs: Run now ▾ (Edit schedule…, Skip next, Pause, Delete…)", () => {
    const html = view(FLYWAYS);
    const sec = html.slice(html.indexOf('id="schedule-scheduled"'));
    expect(sec).not.toContain("Scheduled stops");
    expect(html).not.toContain('id="schedule-flyways"');
    expect([...sec.matchAll(/data-plan="([^"]+)"/g)].map((m) => m[1])).toEqual(["p_soon", "p_late", "p_held"]);
    const late = sec.slice(sec.indexOf('data-plan="p_late"'), sec.indexOf('data-plan="p_held"'));
    expect(late).toContain("Nightly deps");
    expect(late).toContain("Saved route · 2 stops · app · claude");
    expect(late).toContain('<span class="scd-when">Every day at 21:00 · next today 21:00</span>');
    expect(late).toContain("Ran today 08:00 · nightly-oct14");
    expect(late).toContain(">Run now</button>");
    expect(late).toContain('aria-label="More for “Nightly deps”"');
    expect(late).not.toContain("Fly now");
    expect(late).not.toContain("Edit in the Overview");
    const { t, info } = planAsTemplate(FLYWAYS[1] as never);
    const acts = { onSchedule() {}, onSkip() {}, onPause() {}, onDelete() {}, busy: false };
    const words = timerMenu(t, info, acts, NOW).flatMap((e) => (e.kind === "group" ? [] : [e.label + (e.detail ? " (" + e.detail + ")" : "")]));
    // A route's schedule is set in its Starts row (SPEC §7.6); it has no Edit… of its own.
    expect(words).toEqual(["Edit schedule… (in Routes)", "Skip next (today 21:00)", "Pause", "Delete…"]);
    const soon = sec.slice(sec.indexOf('data-plan="p_soon"'), sec.indexOf('data-plan="p_late"'));
    expect(soon).toContain('data-icon="st-failed"');
    expect(soon).toContain("repo moved");
    const held = sec.slice(sec.indexOf('data-plan="p_held"'));
    expect(sec).toContain('class="scd-row is-paused" data-plan="p_held"');
    expect(held).toContain(">Paused<");
    const heldInfo = planAsTemplate(FLYWAYS[3] as never);
    expect(timerMenu(heldInfo.t, heldInfo.info, acts, NOW).some((e) => "label" in e && e.label === "Resume")).toBe(true);
  });

  it("a saved route's Delete… asks first in a ui/Confirm; a built-in has none", () => {
    const html = view(FLYWAYS);
    expect(html).not.toContain("ui-confirm");
    const asking = (ask: { id: string; busy: boolean; error: string }) =>
      renderToStaticMarkup(
        createElement(ScheduledTabView, {
          templates: [],
          ui: TEMPLATES_UI_INIT,
          form: formFromTemplate(null),
          busy: false,
          loaded: true,
          onForm: () => {},
          dispatch: () => {},
          onSave: () => {},
          onDelete: () => {},
          now: NOW,
          flyways: FLYWAYS,
          planDelete: ask,
        })
      );
    const open = asking({ id: "p_late", busy: false, error: "" });
    expect(open).toContain("Delete the route “Nightly deps”?");
    expect(open).toContain(">Delete route<");
    expect(open).toContain(">Keep it<");
    expect(open.match(/ui-confirm/g)?.length).toBeGreaterThan(0);
    expect(asking({ id: "p_late", busy: true, error: "" })).toContain("Deleting…");
    expect(asking({ id: "p_late", busy: false, error: "Could not delete: gone" })).toContain("Could not delete: gone");
    const builtin = plan({ id: "builtin:nightly", name: "Built in", builtin: true, runs: { next_at: at(22) } });
    expect(view([builtin])).toContain('data-plan="builtin:nightly"');
    const b = planAsTemplate(builtin as never);
    const del = timerMenu(b.t, b.info, { onSchedule() {}, onSkip() {}, onPause() {}, onDelete: null, busy: false }, NOW).find(
      (e) => "id" in e && e.id === "delete"
    );
    expect(del && "disabled" in del && del.disabled).toBe("built in: Pause stops it");
  });

  it("a saved stop on a schedule with no time set is Not scheduled yet, with Pick a time", () => {
    const unset = plan({ id: "p_unset", name: "No time yet", trigger: { kind: "schedule", schedule: null, paused: false } });
    const html = view([FLYWAYS[0], unset]);
    const saved = html.slice(html.indexOf('id="schedule-saved"'));
    expect(saved).toContain('data-plan="p_unset"');
    expect(saved).toContain(">Pick a time</button>");
    expect(saved).toContain("Not scheduled yet");
    expect(saved).not.toContain("On a schedule");
    expect(view([FLYWAYS[0]])).not.toContain("data-plan=");
  });

  it("a saved stop with no repository says it needs a folder of its own, and its folder row offers the picker", () => {
    const bare = plan({ id: "p_bare", name: "Bare", session: { repo_path: "", program: "", model: "", in_place: false }, runs: { next_at: at(21) } });
    const html = view([bare]);
    expect(html).toContain("This one needs a folder of its own to run.");
    expect(html).toContain(">Pick one</button>");
    const open = renderToStaticMarkup(
      createElement(ScheduledTabView, {
        templates: [],
        ui: TEMPLATES_UI_INIT,
        form: formFromTemplate(null),
        busy: false,
        loaded: true,
        onForm: () => {},
        dispatch: () => {},
        onSave: () => {},
        onDelete: () => {},
        now: NOW,
        flyways: [bare],
        planFolder: { id: "p_bare", path: "/home/me/app", keep: true },
      })
    );
    expect(open).toContain("Which folder should it start in?");
    expect(open).toContain('value="/home/me/app"');
    expect(open).toContain("Browse…");
    expect(open).toContain("Keep it for its scheduled runs too");
    expect(open).not.toContain("This one needs a folder of its own to run.");
  });

  it("Skip next / Pause write the plan's own trigger; a changed cadence drops a skip", () => {
    const p0 = plan({});
    // The schedule's optional check / spread, unset (lib/flights extrasFormOf).
    const NO_EXTRAS = { precheck: "", precheckTimeout: 0, spread: false };
    const future = Date.now() / 1000 + 3600;
    expect((planWithSkip(p0, future).trigger.schedule as { skip_until?: number }).skip_until).toBe(future);
    expect("skip_until" in (planWithSkip(planWithSkip(p0, future), 0).trigger.schedule as object)).toBe(false);
    const skipped = planWithSkip(p0, future);
    const same = planWithWhen(skipped, { days: "daily", at: "21:00", date: "", cron: "", seeded: "", ...NO_EXTRAS })!;
    expect((same.trigger.schedule as { skip_until?: number }).skip_until).toBe(future);
    const moved = planWithWhen(skipped, { days: "weekdays", at: "21:00", date: "", cron: "", seeded: "", ...NO_EXTRAS })!;
    expect(moved.trigger.schedule).toEqual({ at: "21:00", days: "weekdays" });
    expect(planWithWhen(p0, { days: "cron", at: "", date: "", cron: "  ", seeded: "", ...NO_EXTRAS })).toBeNull();
    expect("runs" in barePlan({ ...p0, runs: {} } as never)).toBe(false);
  });

  it("Run now takes off (a folder first when it has none); Edit schedule… opens the route's Starts row", () => {
    const src = code("components/dialogs/TemplatesDialog.tsx");
    expect(src).toContain("const flight = await takeOff(path ? { plan_id: f.id, repo_path: repo } : { plan_id: f.id });");
    expect(src).toContain("setPlanFolder({ id: f.id, path: defaultFolder(folderSuggestions), keep: true });");
    expect(src).toContain("onEditPlan: (f) => editRouteStarts(f.id),");
    expect(src).toContain('openRoutes("saved", { id });');
    expect(src).toContain("(b) => ({ ...b, trigger: { ...b.trigger, paused } })");
    expect(src).not.toContain("showFlyways(");
  });
});
