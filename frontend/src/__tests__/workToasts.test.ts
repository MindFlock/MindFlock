/** A toast about work says what happened, with the work's name (judge 10,
 * newcomer 11): never the button's small print ("It runs here..."), and a
 * failure never only "Didn't work" in the bell. The answers are what the
 * server sends (backend routes/work_open `said`, routes/decisions). */
import { describe, expect, it, vi } from "vitest";

const calls: Array<{ path: string; json?: unknown }> = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return {
    ...real,
    api: vi.fn(async (path: string, opts?: { json?: unknown }) => {
      calls.push({ path, json: opts?.json });
      if (path === "/api/projects/production") return { ok: true, slug: "acme/web" };
      // POST /api/decisions/<id>/<op> on open work's card: what it did.
      return { ok: true, id: "lc1", op: "set_aside", steps: [], effect: "Ends it without a live check", outcome: "", said: "Set aside: rate-limits" };
    }),
  };
});

const { runExtraOp } = await import("../components/decisions/kinds/extraRun");
const { productionSaid, defaultAnswer } = await import("../lib/workOpen");
const { failedWords } = await import("../components/decisions/NotDone");
const { foldedHeading } = await import("../components/NotificationsBell");

describe("a work card's answer says what it did", () => {
  it("prints the server's said line, with the name, not the effect", async () => {
    const lines: string[] = [];
    await runExtraOp({ title: "" }, { op: "extra", act: "card", id: "lc1", answer: "set_aside" }, "", (d) => d.line && lines.push(d.line));
    expect(lines).toEqual(["Set aside: rate-limits"]);
  });

  it("saving where a project runs says where it will be checked, never It runs here...", async () => {
    const lines: string[] = [];
    const answer = { ...defaultAnswer("acme/web"), where: "https://web.acme.test/" };
    const card = { title: "", served: { production: { slug: "acme/web", project: "acme-web" } } } as never;
    await runExtraOp(card, { op: "extra", act: "production", id: "pp1", slug: "acme/web", kind: "runs", answer }, "", (d) => d.line && lines.push(d.line));
    expect(lines).toEqual(["acme-web: checks web.acme.test after each deploy"]);
    expect(lines.join(" ")).not.toMatch(/It runs here|\.\.\.|…/);
    expect(productionSaid("acme-web", { kind: "nothing", where: "" })).toBe("acme-web: nothing to deploy, merged is done");
    expect(productionSaid("acme-web", { kind: "later", where: "" })).toBe("acme-web: merged is done for now. Say where it runs from Settings");
  });
});

describe("a work action's line reads as what it is", () => {
  it("a done action is never drawn as a failure", async () => {
    const { looksLikeError } = await import("../lib/toast");
    for (const line of ["Reopened: rate-limits", "Set aside: rate-limits", "rate-limits is done: you said it works", "Checking rate-limits live now", "Gave rate-limits more time"])
      expect(looksLikeError(line), line).toBe(false);
    expect(looksLikeError(failedWords("reopen", "rate-limits"))).toBe(true);
  });
});

describe("a failed work action names the work", () => {
  it("so the bell heads its row with the name, not Didn't work", () => {
    expect(failedWords("set_aside", "rate-limits")).toBe("Couldn't set aside rate-limits");
    expect(failedWords("works", "rate-limits")).toBe("Couldn't mark rate-limits done");
    expect(failedWords("open", "rate-limits")).toBe("Couldn't do that for rate-limits");
    const t = { title: failedWords("check_now", "rate-limits") + ": it is not merged yet", icon: "st-failed" as const, stays: true };
    expect(foldedHeading(t, ["rate-limits"]).name).toBe("rate-limits");
  });
});
