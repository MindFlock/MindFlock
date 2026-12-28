/** New's one screen (T-051, SPEC §8.4.1, decision 87): one dialog, one
 * screen, no tabs, for work you type and start now.
 *
 * What is pinned: the words (the title, the line under the box, whose
 * default route is preselected, the amber line that says what Start sends
 * out by itself, the start path's refusals and its route/account blocks in
 * plain words, the "Send it there instead" hint, a box addressed to a
 * running session); the markup (no tabs, the Route row on the first screen
 * with its picker, Start ↵ with ▾, More options, the chips hidden for a
 * send); and the wiring (the route rides on the create as `plan` with
 * `from: "new"`, no second call starts it, every saved route can be picked,
 * Settings' default is preselected and a repository's saved 0.x value never
 * is). The vitest environment is node: components render through
 * react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { NewWorkWindow, boxKey, boxRows, recentDetail, type NewWorkWindowProps } from "../components/work/NewWorkWindow";
import {
  BOX_HINT,
  BOX_HINT_LINES,
  BOX_HINT_NAME,
  NEW_PURPOSE,
  NEW_TITLE,
  ROUTE_SAYS,
  accountWords,
  addressed,
  addressedAll,
  addressedBody,
  frontNames,
  sentToWords,
  defaultRouteFor,
  matchHint,
  newRouteWhy,
  routeFailedWords,
  routeName,
  routeWhose,
  sendInsteadText,
  startNote,
  startRefusal,
  unknownName,
} from "../components/dialogs/newSession/startWords";
import { PLANS, SHIP_IT, TICKET, DOCS, plan, step } from "../components/routes/routePickerFixtures";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";
import SUBMIT from "../lib/newSessionSubmit.ts?raw";

const LANE_PR = plan("builtin:lane-pr", "Open a PR", [step("s1", "ship", "Open a PR", { lane: "pr" })], { builtin: true, lane: "pr" });
const LANE_MERGE = plan("builtin:lane-merge", "Merge when green", [], { builtin: true, lane: "merge" });
const LANE_COMMIT = plan("builtin:lane-commit", "Commit", [], { builtin: true, lane: "commit" });
const ALL = [...PLANS, LANE_PR, LANE_MERGE, LANE_COMMIT];

describe("the route New preselects, and whose it is", () => {
  it("is Settings' default for new sessions, else Just the agent", () => {
    expect(defaultRouteFor("p_ship", ALL)).toBe("p_ship");
    expect(defaultRouteFor("none", ALL)).toBe("none");
    expect(defaultRouteFor("", ALL)).toBe("none");
    expect(defaultRouteFor(undefined, ALL)).toBe("none");
    // A route deleted since: Just the agent, never a route that is not there.
    expect(defaultRouteFor("p_gone", ALL)).toBe("none");
    // The routes not loaded yet: the configured one is kept.
    expect(defaultRouteFor("p_ship", null)).toBe("p_ship");
  });

  it("names whose default is preselected on the Route row", () => {
    expect(routeWhose("p_ship", ALL)).toBe("Ship it is your default for new sessions.");
    expect(routeWhose("none", ALL)).toBe("You have no default route, so a new session starts with Just the agent.");
    expect(routeName("none", ALL)).toBe("Just the agent");
    expect(routeName("builtin:lane-pr", ALL)).toBe("Open a PR");
    // A project's page picked it: the project's default, never yours.
    expect(routeWhose("p_ship", ALL, "acme-api")).toBe("Ship it is acme-api's default.");
    expect(routeWhose("none", ALL, "acme-api")).toBe("Just the agent is acme-api's default.");
    expect(DIALOG).toContain('routeWhose={routeWhose(defaultRoute, plans.data, projectRoute ? routeProject : "")}');
  });

  it("never reads a repository's saved 0.x value: the dialog preselects the project's route, else config.default_route", () => {
    // The project's route is 1.0's own (a project's page, repository.repo_routes,
    // through /api/repos/project), never a 0.x per-repo value.
    expect(DIALOG).toContain(
      "const defaultRoute = defaultRouteFor(routeForNew(projectRoute, config?.default_route), plans.data);"
    );
    expect(DIALOG).toContain("const { route: projectRoute, project: routeProject, gap: repoGap } = useProjectRoute(open, repoPath, dapi);");
    expect(DIALOG).not.toMatch(/\.fasttrack_depth|repo_route|repository\.route|default_lane/);
    // The preselection holds until the person picks a route this opening.
    expect(DIALOG).toContain("if (!open || routeTouched.current) return;");
    expect(DIALOG).toContain("routeTouched.current = false;");
  });
});

describe("the amber line beside Start: what the route sends out by itself", () => {
  it("is empty for Just the agent and for a route that sends nothing out", () => {
    expect(startNote("none", ALL)).toBe("");
    expect(startNote("p_docs", ALL)).toBe("");
    expect(startNote("builtin:lane-commit", ALL)).toBe("");
    expect(startNote("p_unknown", ALL)).toBe("");
  });

  it("says push, open a PR, or open a PR and merge it, by the route's name", () => {
    expect(startNote("p_ship", ALL)).toBe("Ship it will open a PR by itself");
    expect(startNote("p_ticket", ALL)).toBe("Ticket to merge will push the branch by itself");
    expect(startNote("builtin:lane-pr", ALL)).toBe("Open a PR will open a PR by itself");
    expect(startNote("builtin:lane-merge", ALL)).toBe("Merge when green will open a PR and merge it by itself");
  });

  it("in a repository with no remote, says where it stops instead (judge 7 daily 2)", () => {
    const gap = { says: "acme-api has no remote, so it stops at commit" };
    expect(startNote("builtin:lane-pr", ALL, { gap })).toBe("Open a PR: acme-api has no remote, so it stops at commit");
    expect(startNote("p_ship", ALL, { gap })).toBe("Ship it: acme-api has no remote, so it stops at commit");
    // A route that sends nothing out says nothing, gap or not.
    expect(startNote("p_docs", ALL, { gap })).toBe("");
    expect(code("components/dialogs/NewSessionDialog.tsx")).toContain("startNote={startNote(route, plans.data, { askFirst: draft.askFirst, gap: general ? null : repoGap })}");
  });

  it("is quiet when every outward stop asks first or is a halt point", () => {
    const asks = plan("p_asks", "Careful", [step("s1", "agent", "Agent"), step("s2", "ship", "Open a PR", { lane: "pr", ask_first: true })]);
    const halt = plan("p_halt", "Halted", [step("s1", "agent", "Agent"), { ...step("s2", "ship", "Push", { lane: "push" }), halt: true }]);
    expect(startNote("p_asks", [asks])).toBe("");
    expect(startNote("p_halt", [halt])).toBe("");
  });

  it("is true to what the route does: it counts only what goes out before the first stop that waits for you", () => {
    // A Ship stop with no lane saved pushes (the server's default).
    const bare = plan("p_bare", "Bare", [step("s1", "agent", "Agent"), step("s2", "ship", "Ship")]);
    expect(startNote("p_bare", [bare])).toBe("Bare will push the branch by itself");
    // The PR opens by itself; the merge waits for "Approve the merge".
    const gated = plan("p_gated", "Fix to merge", [
      step("s1", "agent", "Agent"),
      step("s2", "ship", "Open PR", { lane: "pr" }),
      step("s3", "you", "Approve the merge"),
      step("s4", "ship", "Merge when green", { lane: "merge" }),
    ]);
    expect(startNote("p_gated", [gated])).toBe("Fix to merge will open a PR by itself");
    // A Verify stop that is yours too waits; one the agent does alone does not.
    const mine = plan("p_mine", "Checked", [step("s1", "agent", "Agent"), step("s2", "verify", "Verify", { who: "both" }), step("s3", "ship", "Push", { lane: "push" })]);
    const agents = plan("p_agents", "Checked alone", [step("s1", "agent", "Agent"), step("s2", "verify", "Verify", { who: "agent" }), step("s3", "ship", "Push", { lane: "push" })]);
    expect(startNote("p_mine", [mine])).toBe("");
    expect(startNote("p_agents", [agents])).toBe("Checked alone will push the branch by itself");
    // A halt point before a later stop: only what comes before it counts.
    const late = plan("p_late", "Late halt", [step("s1", "ship", "Push", { lane: "push" }), { ...step("s2", "ship", "Open PR", { lane: "pr" }), halt: true }]);
    expect(startNote("p_late", [late])).toBe("Late halt will push the branch by itself");
  });

  it("is quiet for a lane route while Ask me before it ships is ticked, and the dialog passes the tick", () => {
    expect(startNote("builtin:lane-pr", ALL, { askFirst: true })).toBe("");
    expect(startNote("builtin:lane-pr", ALL, { askFirst: false })).toBe("Open a PR will open a PR by itself");
    // A saved route's stops decide for themselves: the tick re-arms lanes only.
    expect(startNote("p_ship", ALL, { askFirst: true })).toBe("Ship it will open a PR by itself");
    expect(DIALOG).toContain("startNote={startNote(route, plans.data, { askFirst: draft.askFirst, gap: general ? null : repoGap })}");
  });
});

describe("every saved route can be picked in New (the one start path takes `plan`)", () => {
  const ok = { git: true, general: false, prOk: true };
  it("un-greys the saved routes; only the four lane routes keep needs of their own", () => {
    for (const p of [SHIP_IT, TICKET, DOCS]) expect(newRouteWhy(p.id, ALL, ok)).toBe("");
    expect(newRouteWhy("none", ALL, ok)).toBe("");
    expect(newRouteWhy("builtin:lane-pr", ALL, ok)).toBe("");
    expect(newRouteWhy("builtin:lane-pr", ALL, { ...ok, prOk: false, prWhy: "needs GitHub" })).toBe("needs GitHub");
    expect(newRouteWhy("builtin:lane-commit", ALL, { ...ok, prOk: false })).toBe("");
    expect(newRouteWhy("builtin:lane-commit", ALL, { ...ok, git: false })).toContain("Needs git");
    expect(newRouteWhy("builtin:lane-commit", ALL, { ...ok, general: true })).toContain("Needs a project");
  });

  it("no longer says a saved route waits 'until New can start them'", () => {
    // New's single session draws the full picker; the lane-only picker is
    // left for a split run, which carries a lane.
    expect(DIALOG).toContain("<RoutePickerView");
    expect(DIALOG).toContain("{splitOn ? (");
    expect(DIALOG).not.toContain("NOT_FROM_HERE");
  });
});

describe("the start path's answers, in plain words", () => {
  it("says each 400 code in words, and keeps the server's sentence otherwise", () => {
    expect(startRefusal({ error: "no such route: p_x", code: "unknown_plan", field: "plan" }, "x", "Nightly")).toBe(
      "The route Nightly no longer exists. Pick another route, or Just the agent."
    );
    expect(startRefusal({ error: "e", code: "unknown_step", field: "start_at" }, "x", "Ship it")).toContain("Ship it has no stop to start at");
    expect(startRefusal({ error: "e", code: "needs_project", field: "plan" }, "x", "Open a PR")).toBe(
      "Open a PR ships a branch, and a General session has none. Pick a project folder, or Just the agent."
    );
    expect(
      startRefusal(
        { error: "first", code: "preflight", field: "plan", problems: [{ detail: "GitHub is not connected" }, { detail: "no tests command." }] },
        "x",
        "Ship it"
      )
    ).toBe("Ship it can't start here: GitHub is not connected; no tests command. Nothing was started.");
    expect(startRefusal({ error: "plan is a saved route's id", code: "bad_plan" }, "x", "R")).toContain("Nothing was started.");
    expect(startRefusal({ error: "from must be one of: new", code: "bad_from", field: "from" }, "x", "R")).toContain(
      "The server didn't accept this start"
    );
    expect(startRefusal({ error: "Name taken" }, "fallback", "R")).toBe("Name taken");
    expect(startRefusal(null, "fallback", "R")).toBe("fallback");
  });

  it("says a route that didn't start, and the account the pool picked", () => {
    expect(routeFailedWords("health-endpoint", "Ship it", "GitHub is not connected.")).toBe(
      "health-endpoint started on Just the agent: Ship it didn't start (GitHub is not connected)."
    );
    expect(accountWords({ profile_id: "work", label: "Work", from: "Personal", why: "limit" })).toBe("Started on Work: Personal is at its limit");
    expect(accountWords({ label: "Spare", from: "Personal", why: "early" })).toBe("Started on Spare: Personal is past 90% of its 5-hour window");
    expect(accountWords({ label: "Work", why: "kept" })).toBe("Started on Work: your default account is kept for sessions you start");
    expect(accountWords(null)).toBe("");
    expect(accountWords({})).toBe("");
  });
});

describe("the create carries the route: no second call", () => {
  it("sends plan and from: new on POST /api/instances", () => {
    expect(SUBMIT).toContain('body.plan = route || "none";');
    expect(SUBMIT).toContain('body.from = "new";');
    expect(SUBMIT).toContain('deviceApi(target)<StartAnswer>("/api/instances"');
    expect(SUBMIT).not.toContain("/api/flights/start");
  });

  it("toasts the 202's route error and account, and words a refused route", () => {
    expect(SUBMIT).toContain("if (made.route?.error) toast(routeFailedWords(inst.title, routeName, made.route.error)");
    expect(SUBMIT).toContain("const moved = accountWords(made.account);");
    expect(SUBMIT).toContain("err instanceof ApiError ? startRefusal(err.body, err.message, routeName)");
  });

  it("reads the route at the press through a ref", () => {
    expect(DIALOG).toContain("route,\n    routeName: routeNameOf(route, plans.data),");
  });
});

describe("the box: a hint for the session already on it, and @name", () => {
  const MATCH = { title: "api-auth", agent: "claude", how: "words", why: "Matched on its task's words", confidence: "high" };
  it("hints only a confident match the box doesn't already name", () => {
    expect(matchHint(MATCH, "finish the password reset")).toEqual(MATCH);
    expect(matchHint({ ...MATCH, confidence: "low" }, "finish the password reset")).toBeNull();
    expect(matchHint({ ...MATCH, how: "name" }, "@api-auth finish it")).toBeNull();
    expect(matchHint(MATCH, "@api-auth finish it")).toBeNull();
    expect(matchHint(null, "x")).toBeNull();
  });

  it("Send it there instead writes the name in front", () => {
    expect(sendInsteadText("api-auth", "  finish the password reset")).toBe("@api-auth finish the password reset");
  });

  it("reads @name at the front as a send to that running session", () => {
    const live = ["api-auth", "flaky-ci"];
    expect(addressed(null, "@api-auth use the new error format", live)).toBe("api-auth");
    expect(addressed({ ...MATCH, how: "name" }, "@api-auth use it", live)).toBe("api-auth");
    expect(addressed(null, "use the new error format", live)).toBeNull();
    expect(addressed(null, "@api-uath use it", live)).toBeNull();
    expect(unknownName("@api-uath use it", live)).toBe("No session is called @api-uath. Nothing will be sent until the name matches.");
    expect(unknownName("@api-auth use it", live)).toBe("");
    expect(addressedBody("@api-auth, use the new error format")).toBe("use the new error format");
  });

  it("reads several @names at the front as a send to each of them (T-176)", () => {
    const live = ["api-auth", "flaky-ci", "worker-ui"];
    expect(frontNames("@api-auth @flaky-ci use the new error format")).toEqual(["api-auth", "flaky-ci"]);
    expect(frontNames("@api-auth, @flaky-ci, @api-auth go")).toEqual(["api-auth", "flaky-ci"]);
    // An @name later in the text is part of the words, not an address.
    expect(frontNames("tell @api-auth hi")).toEqual([]);
    expect(addressedAll(null, "@api-auth @flaky-ci use the new error format", live)).toEqual(["api-auth", "flaky-ci"]);
    expect(addressedAll(null, "@api-auth use it", live)).toEqual(["api-auth"]);
    expect(addressedAll(null, "use it", live)).toEqual([]);
    // Two names are never one send: `addressed` (one session) says null.
    expect(addressed(null, "@api-auth @flaky-ci use it", live)).toBeNull();
    // One name wrong: nothing to anyone, and the line names the wrong one.
    expect(addressedAll(null, "@api-auth @api-uath use it", live)).toEqual([]);
    expect(unknownName("@api-auth @api-uath use it", live)).toBe("No session is called @api-uath. Nothing will be sent until every name matches.");
    expect(unknownName("@api-auth @flaky-ci use it", live)).toBe("");
    expect(addressedBody("@api-auth @flaky-ci use the new error format")).toBe("use the new error format");
    expect(addressedBody("@api-auth, @flaky-ci, use it")).toBe("use it");
    expect(sentToWords(["api-auth", "flaky-ci"], [])).toBe("2 of 2 sessions got it");
    expect(sentToWords(["api-auth"], [{ title: "flaky-ci", error: "gone" }])).toBe("1 of 2 sessions got it. flaky-ci didn't: gone");
  });
});

describe("the box's keys and size, and Recently sent", () => {
  it("Enter starts, Shift+Enter is a new line, a composing IME keeps Enter", () => {
    expect(boxKey({ key: "Enter", shiftKey: false })).toBe("start");
    expect(boxKey({ key: "Enter", shiftKey: true })).toBeNull();
    expect(boxKey({ key: "Enter", shiftKey: false, isComposing: true })).toBeNull();
    expect(boxKey({ key: "a", shiftKey: false })).toBeNull();
  });

  it("is 2 lines, grows to 6", () => {
    expect(boxRows("")).toBe(2);
    expect(boxRows("a\nb\nc")).toBe(3);
    expect(boxRows("1\n2\n3\n4\n5\n6\n7\n8")).toBe(6);
  });

  it("says where each recent task went and when", () => {
    const now = Date.UTC(2026, 11, 24, 12, 0) ;
    expect(recentDetail({ id: "1", text: "t", target: "api-auth", isNew: false, at: now / 1000 - 120 * 60 }, now)).toBe("to api-auth · 2 h ago");
    expect(recentDetail({ id: "2", text: "t", target: "", isNew: true, at: now / 1000 - 10 }, now)).toBe("new session · just now");
  });
});

const base = (over: Partial<NewWorkWindowProps> = {}): NewWorkWindowProps => ({
  text: "add a /health endpoint",
  setText: () => {},
  onStart: () => {},
  sendTo: null,
  hint: null,
  onSendInstead: () => {},
  agent: { program: "claude", label: "Claude Code", entries: [] },
  account: { label: "@Personal", entries: [] },
  folder: { general: false, label: "acme-api", entries: [] },
  computer: null,
  route: "p_ship",
  onRoute: () => {},
  plans: ALL,
  routeWhose: "Ship it is your default for new sessions.",
  startNote: "Ship it will open a PR by itself",
  recent: [],
  onRecent: () => {},
  onMore: () => {},
  onCancel: () => {},
  onIdea: () => {},
  onSchedule: () => {},
  onClose: () => {},
  ...over,
});

describe("the one screen's markup", () => {
  it("has no tabs, says what it is, and shows the Route row on the first screen", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base()));
    expect(html).not.toMatch(/role="tab"|nf-tab/);
    expect(html).toContain(NEW_TITLE);
    expect(html).toContain(NEW_PURPOSE);
    expect(html).toContain('id="new-box"');
    // Under the empty box, from the first moment: Shift+Enter, one session
    // per line (SPEC §8.4.1; judge 8 daily, finding 3). The @name sentence
    // is there for screen readers until it matters.
    expect(html).toMatch(/<p class="nw-boxhint" id="new-box-hint">Shift\+Enter adds a line: each line starts its own session\. <span class="mf-sr-only">@name at the front/);
    expect(BOX_HINT).toBe(BOX_HINT_LINES + " " + BOX_HINT_NAME);
    expect(html).toContain('id="new-route-row"');
    expect(html).toContain(ROUTE_SAYS);
    expect(html).toContain("Ship it is your default for new sessions");
    // The picker itself: Just the agent and the starred routes as chips.
    expect(html).toContain("Just the agent");
    expect(html).toContain("Ticket to merge");
    // The chips row: agent, account, folder.
    expect(html).toContain('id="new-agent-chip"');
    expect(html).toContain("@Personal");
    expect(html).toContain('id="new-folder-chip"');
    // The footer: More options, the amber line, Cancel, Start ↵ and its ▾.
    expect(html).toContain("More options");
    expect(html).toContain('id="new-startnote"');
    expect(html).toContain("Ship it will open a PR by itself");
    expect(html).toContain("Cancel");
    expect(html).toMatch(/id="new-describe-start"[^>]*>Start /);
    expect(html).toContain('id="new-start-more"');
    // The × is an icon, never a "Close" word.
    expect(html).toContain('class="ui-dlg-x"');
    expect(html).not.toMatch(/>\s*Close\s*</);
  });

  it("says nothing amber for Just the agent, and Start waits for words", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ text: "", route: "none", startNote: "" })));
    expect(html).not.toContain('id="new-startnote"');
    expect(html).toMatch(/<button[^>]*id="new-describe-start"[^>]*disabled/);
  });

  it("hints the session already on it, with Send it there instead", () => {
    const html = renderToStaticMarkup(
      h(NewWorkWindow, base({ hint: { title: "api-auth", agent: "claude", how: "words", why: "Matched on its task's words", confidence: "high" } }))
    );
    expect(html).toContain('id="new-match"');
    expect(html).toContain("This looks like");
    expect(html).toContain("<b>api-auth</b>&#x27;s work");
    expect(html).toContain("Send it there instead");
  });

  it("with @name at the front it sends: no chips, no route, Send to api-auth", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ text: "@api-auth use the new error format", sendTo: "api-auth", sendToAgent: "claude" })));
    expect(html).toContain("Send to a session");
    expect(html).toContain("No new session starts.");
    expect(html).not.toContain('id="new-route-row"');
    expect(html).not.toContain('id="new-chips"');
    expect(html).not.toContain('id="new-startnote"');
    expect(html).toContain("Send to api-auth");
    expect(html).not.toContain('id="new-start-more"');
  });

  it("with several @names it says who gets it and sends to all: Send to 2 sessions", () => {
    const html = renderToStaticMarkup(
      h(NewWorkWindow, base({ text: "@api-auth @worker-ui use it", sendTo: "api-auth", sendToAgent: "claude", sendAlso: [{ title: "worker-ui", agent: "codex" }] })),
    );
    expect(html).toContain("Send to a session");
    expect(html).toContain("Send to 2 sessions");
    expect(html).not.toContain("Send to api-auth");
    const line = /id="new-sendto"[\s\S]*?<\/div>/.exec(html)?.[0] || "";
    expect(line.replace(/<[^>]+>/g, "").replace(/\s+/g, " ")).toContain("Goes to api-auth and worker-ui.");
    expect(line.match(/class="nw-logo"/g)?.length).toBe(2);
    expect(html).not.toContain('id="new-chips"');
    // The dialog sends to each one, and says how many got it.
    expect(DIALOG).toContain("addressedAll(boxMatch, describe, liveTitles)");
    expect(DIALOG).toContain("sendToSessions(sendAll, addressedBody(describe))");
    expect(DIALOG).toContain("toast(sentToWords(got, failed)");
  });

  it("a name that matches nothing holds Send and says why", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ text: "@api-uath x", unknownName: "No session is called @api-uath. Nothing will be sent until the name matches." })));
    expect(html).toContain("No session is called @api-uath.");
    expect(html).toMatch(/<button[^>]*id="new-describe-start"[^>]*disabled/);
  });

  it("lists Recently sent, collapsed, each with Send again", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ recent: [{ id: "r1", text: "bump the version", target: "release-notes", isNew: false, at: 0 }] })));
    expect(html).toMatch(/<details class="nw-recent" id="new-recent">/);
    expect(html).toContain("Recently sent · 1");
    expect(html).toContain("Send again");
  });
});

describe("the dialog: one screen first, the full form under More options", () => {
  it("draws New's one screen on page 1 (a batch from Intake keeps its list page)", () => {
    expect(DIALOG).toContain("const oneScreen = page === 1 && !batch;");
    expect(DIALOG).toContain("<NewWorkWindow");
    expect(DIALOG).toContain("onMore={setUpMyself}");
    // Start, Enter and Ctrl+Enter all start on page 1.
    expect(DIALOG).toContain("if (oneScreen) startNow();");
    expect(DIALOG).toMatch(/if \(oneScreen\) \{\s*startNow\(\);/);
  });

  it("keeps Start ▾'s two other ways: an idea in Your list, or a schedule", () => {
    // One idea or timer per line when several lines start several sessions.
    expect(DIALOG).toContain("const texts = manyOn ? many.tasks : [text];");
    expect(DIALOG).toContain('for (const t of texts) await api("/api/ideas", { json: { text: t } });');
    expect(DIALOG).toContain('"Saved as an idea in Your list"');
    // Each saved name is kept, for the toast's Undo (judge 7 newcomer 6).
    expect(DIALOG).toContain("for (const [i, body] of bodies.entries()) {");
    expect(DIALOG).toContain('const r = await dapi<{ template?: { name?: string } }>("/api/templates", { json: body });');
  });

  it("asks the work box for the session already on it, place new", () => {
    expect(DIALOG).toContain('api<{ match?: BoxMatch | null }>("/api/work/destinations", { json: { text, place: "new" } })');
  });
});

describe("Another folder… keeps New as it is (judge 9, finding 4)", () => {
  it("opens the folder picker over the same box; its pick sets the folder chip, nothing else", () => {
    const entry = DIALOG.slice(DIALOG.indexOf('id: "other",'), DIALOG.indexOf('id: "other",') + 400);
    expect(entry).toContain('label: "Another folder…"');
    expect(entry).toContain("onSelect: () => anotherFolder(),");
    // never the long form any more
    expect(entry).not.toContain("setUpMyself");
    const fn = DIALOG.slice(DIALOG.indexOf("const anotherFolder = () => {"), DIALOG.indexOf("const folderChip = {"));
    expect(fn).toContain("openFolderPicker({");
    expect(fn).toContain('document.getElementById("new-folder-chip")');
    expect(fn).toContain('onPick: (path) => pickPlace({ kind: "repo", path, label: leafName(path), why: "", guessed: false }),');
    expect(fn).not.toContain("setUpMyself");
  });
});

describe("New preselects an agent that can start (judge 9, finding 5)", () => {
  it("readyAgentFor: off a signed-out agent onto a signed-in one, the default first; else nothing", async () => {
    const { readyAgentFor, agentSwapLine } = await import("../components/dialogs/newSession");
    const names = ["claude", "codex", "aider"];
    const inst = { claude: true, codex: true, aider: true };
    const out = { codex: true };
    const inn = { claude: true };
    expect(readyAgentFor("codex", names, inst, out, inn)).toBe("claude");
    expect(readyAgentFor("codex", names, inst, out, { claude: true, aider: true }, "aider")).toBe("aider");
    // the current one is fine, or not known to be signed out: nothing to change
    expect(readyAgentFor("claude", names, inst, out, inn)).toBeNull();
    expect(readyAgentFor("aider", names, inst, out, inn)).toBeNull();
    // no other agent is known signed in (unknown is not ready), or installed
    expect(readyAgentFor("codex", names, inst, out, {})).toBeNull();
    expect(readyAgentFor("codex", names, { ...inst, claude: false }, out, inn)).toBeNull();
    expect(agentSwapLine("codex", "claude")).toBe("Codex isn't signed in, so New picked Claude Code, which is.");
  });

  it("a choice the person makes stands: their picks set agentChosen, and the swap never runs over it", () => {
    expect(DIALOG).toContain("onSelect: () => chooseAgent(p.name),");
    expect(DIALOG).toContain("setAgent={chooseAgent}");
    const fx = DIALOG.slice(DIALOG.indexOf("// The agent New preselected"), DIALOG.indexOf("if (!open) return null;"));
    expect(fx).toContain("if (!open || device || agentChosen.current) return;");
    expect(fx).toContain("setAgentSwap({ from: cur, to });");
    // each fresh opening starts unchosen, with no line
    expect(DIALOG).toContain("agentChosen.current = false;\n    setAgentSwap(null);");
    // one plain line says why, where the sign-in warning would be
    expect(DIALOG).toContain("swapNote || missingRow || plainNote");
  });
});
