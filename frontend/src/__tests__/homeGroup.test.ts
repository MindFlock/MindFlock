/** Several new lines in Home's field as one group (components/home/
 * groupPlan.ts, PlanCards' PlanGroup, NewStart): what New's batch list held
 * — one PR for all the lines, how many run at once, ticket IDs the server
 * couldn't find before Start — now under + New's cards, quiet until there
 * are several lines. */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("../api/client", () => ({ api: vi.fn() }));

const G = await import("../components/home/groupPlan");
const { canMove } = await import("../components/home/homeActs");
const { PlanGroup } = await import("../components/home/PlanCards");
const { code } = await import("./sourceText");
const { startTogetherText } = await import("../lib/runStart");

const here = { name: "laptop", this_computer: true };
const acme = { path: "/home/me/code/acme-api", name: "acme-api" };
const fresh = { action: "new" as const, repo: acme, computer: here };
const there = { action: "continue" as const, repo: acme, computer: here };

describe("when the group row shows", () => {
  it("only for two or more cards, all starting new, not folded into one session", () => {
    expect(G.groupShows(null, false)).toBe(false);
    expect(G.groupShows([fresh], false)).toBe(false);
    expect(G.groupShows([fresh, fresh], false)).toBe(true);
    expect(G.groupShows([fresh, there], false)).toBe(false);
    expect(G.groupShows([fresh, fresh, fresh], true)).toBe(false);
  });

  it("only on this computer and in one project: a group is one team run there", () => {
    expect(G.groupShows([fresh, { ...fresh, computer: { name: "mac-mini", this_computer: false } }], false)).toBe(false);
    expect(G.groupShows([fresh, { ...fresh, repo: { path: "/home/me/code/acme-web", name: "acme-web" } }], false)).toBe(false);
    expect(G.groupShows([{ ...fresh, repo: null }, { ...fresh, repo: null }], false)).toBe(true);
  });
});

describe("one PR for all, and how many at once", () => {
  it("the default is the plain start: each its own PR, all at once", () => {
    expect(G.GROUP_DEFAULT).toEqual({ grouping: "each", concurrency: 0 });
    expect(G.groupFor(G.GROUP_DEFAULT, 5)).toEqual({ grouping: "each", concurrency: 5 });
    expect(G.startsAsRun(G.GROUP_DEFAULT, 5, [])).toBe(false);
    expect(G.groupLine(G.GROUP_DEFAULT, 3)).toBe("Each its own PR · all at once");
  });

  it("one PR for all, or fewer at once than lines, starts the lines as one run", () => {
    expect(G.startsAsRun({ grouping: "together", concurrency: 0 }, 3, [])).toBe(true);
    expect(G.startsAsRun({ grouping: "each", concurrency: 2 }, 3, [])).toBe(true);
    expect(G.groupLine({ grouping: "together", concurrency: 2 }, 3)).toBe("One PR for all 3 · 2 at a time");
  });

  it("a limit of the line count or more is all at once; the limits offered are 1 up to one fewer", () => {
    expect(G.groupFor({ grouping: "each", concurrency: 6 }, 3).concurrency).toBe(3);
    expect(G.startsAsRun({ grouping: "each", concurrency: 6 }, 3, [])).toBe(false);
    expect(G.concurrencyChoices(2)).toEqual([1]);
    expect(G.concurrencyChoices(4)).toEqual([1, 2, 3]);
    expect(G.concurrencyChoices(1)).toEqual([]);
    expect(G.concurrencyChoices(20)).toHaveLength(8);
  });

  it("the row: a PR chip and an at-a-time chip, each a menu", () => {
    const html = renderToStaticMarkup(createElement(PlanGroup, { n: 3, choice: G.GROUP_DEFAULT, onChoice: () => {}, togetherOk: true }));
    expect(html).toContain('class="home-plan-group"');
    expect(html).toContain('aria-label="How the 3 start"');
    expect(html).toContain('title="Pull requests"');
    expect(html).toContain(">Each its own PR<");
    expect(html).toContain('title="How many at once"');
    expect(html).toContain(">All at once<");
    const two = renderToStaticMarkup(createElement(PlanGroup, { n: 3, choice: { grouping: "together", concurrency: 2 }, onChoice: () => {}, togetherOk: true }));
    expect(two).toContain(">One PR for all 3<");
    expect(two).toContain(">2 at a time<");
  });

  it("One PR for all says why it can't when the server can't make one", () => {
    const src = code("components/home/PlanCards.tsx");
    expect(src).toContain("disabled: togetherOk ? undefined : SERVER_NO_TOGETHER,");
    expect(code("components/home/NewStart.tsx")).toContain("const togetherOk = teamRunCaps(useConfig().data?.caps).together;");
  });
});

describe("what the start sends", () => {
  it("nothing extra for the plain start; one run for a group choice or ticket IDs", () => {
    expect(G.runFor(G.GROUP_DEFAULT, 3, [], true)).toBeUndefined();
    expect(G.runFor(G.GROUP_DEFAULT, 3, [], false)).toBeUndefined();
    expect(G.runFor({ grouping: "together", concurrency: 0 }, 3, [], true)).toEqual({ grouping: "together", concurrency: 0 });
    expect(G.runFor({ grouping: "each", concurrency: 2 }, 3, [], true)).toEqual({ grouping: "each", concurrency: 2 });
    expect(G.runFor({ grouping: "each", concurrency: 5 }, 3, [], true)).toBeUndefined();
    // Ticket IDs: a run even with one line, all at once.
    expect(G.runFor(G.GROUP_DEFAULT, 1, ["SC-12"], false)).toEqual({ grouping: "each", concurrency: 0 });
    // A choice made while the row showed doesn't stick once it is gone.
    expect(G.runFor({ grouping: "together", concurrency: 1 }, 1, ["SC-12"], false)).toEqual({ grouping: "each", concurrency: 0 });
  });

  it("the start carries run only when there is one, and one session with all lines stays plain", () => {
    expect(code("components/home/newPlan.ts")).toContain("...(opts.run ? { run: opts.run } : {}),");
    const src = code("components/home/NewStart.tsx");
    expect(src).toContain("const run = together ? undefined : runFor(group, items.length, tickets.refs, grouped);");
    expect(src).toContain("startPlan(text.trim(), items, { start_anyway: anyway, ...(run ? { run } : {}) })");
  });
});

describe("ticket IDs among the lines", () => {
  it("a line of IDs only is tickets, each once; any other line is a task", () => {
    expect(G.ticketRefs("fix the invoice total\nSC-12\nSC-12, SC-14")).toEqual(["SC-12", "SC-14"]);
    expect(G.ticketRefs("fix SC-12 rounding")).toEqual([]);
    expect(G.startsAsRun(G.GROUP_DEFAULT, 2, ["SC-12"])).toBe(true);
  });

  it("the ones the server couldn't find, in New's words", () => {
    const preview = {
      items: [
        { kind: "ticket", ref: "SC-12", title: "Invoice rounding" },
        { kind: "ticket", ref: "SC-99", error: "not found" },
      ],
    };
    expect(G.missingRefs(preview)).toEqual(["SC-99"]);
    expect(G.missingWords(["SC-99"])).toBe("SC-99 couldn't be found — remove it or fix the ID first.");
    expect(G.missingWords(["SC-98", "SC-99"])).toBe("SC-98, SC-99 couldn't be found — remove them or fix the ID first.");
    expect(G.missingWords([])).toBe("");
    expect(G.missingRefs(null)).toEqual([]);
  });

  it("Start waits for the server's reading and holds while an ID is missing; the reason shows under the cards", () => {
    const src = code("components/home/NewStart.tsx");
    expect(src).toContain('api<PreviewResponse>("/api/runs/preview", { method: "POST", json: { text: text.trim(), repo_path: repo, program }, signal: ctl.signal })');
    expect(src).toContain("&& !tickets.pending && !ticketStop;");
    expect(src).toContain('<div className="home-plan-stop" role="alert" id="home-ticket-stop">');
    // No IDs, no read.
    expect(src).toContain('const key = refs.length ? text.trim() + "\\u0000" + repo : "";');
  });

  it("the row shows only when there are several lines, and resets when there aren't", () => {
    const src = code("components/home/NewStart.tsx");
    expect(src).toContain("const grouped = groupShows(items, together);");
    expect(src).toContain("if (!grouped) setGroup(GROUP_DEFAULT);");
    expect(src).toContain("{grouped && items ? <PlanGroup n={items.length} choice={group} onChoice={setGroup} togetherOk={togetherOk} /> : null}");
  });
});

describe("a line of a group in the thread", () => {
  it("stays in its group: no Move it…, Undo only where the server says it can", () => {
    expect(canMove({ state: "queued", kind: "new" })).toBe(true);
    expect(canMove({ state: "queued", kind: "new", run: "run-acme1" })).toBe(false);
    expect(canMove({ state: "failed", kind: "ticket", run: "run-acme1" })).toBe(false);
  });
});

describe("Incoming's Start together… (parity W13)", () => {
  it("opens Home's field with a line a ticket, so each is a card and the group row can show", () => {
    const text = startTogetherText([
      { slug: "jira-PAY-412", id: "PAY-412" },
      { slug: "sc-21", id: "21" },
      { slug: "sc-22", id: "22" },
    ]);
    expect(text.split("\n")).toEqual(["PAY-412", "sc-21", "sc-22"]);
    expect(G.ticketRefs(text)).toEqual(["PAY-412", "sc-21", "sc-22"]);
    // Three new cards in one project on this computer: the chips show, and a
    // choice there starts one run with the IDs.
    expect(G.groupShows([fresh, fresh, fresh], false)).toBe(true);
    expect(G.runFor({ grouping: "together", concurrency: 2 }, 3, G.ticketRefs(text), true)).toEqual({ grouping: "together", concurrency: 2 });
    expect(code("components/intake/TicketsTab.tsx")).toContain("openHomeNew({ text });");
  });
});
