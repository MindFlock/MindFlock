/** One account is one line across your computers in the Usage pop-up; the
 * bar shows only the account in use on the computer you are working on, and
 * a dot (never a number) when another computer's account is nearly out. */
import { describe, expect, it } from "vitest";
import { accountsAcross, acrossPopover, elsewhereHot, quietWords, workingItem, type UsageSource } from "../components/bars/items/usage/usageAcross";
import { agentItemText } from "../components/bars/items/usage/usageItemModel";

const NOW = 1_800_000_000;
const reading = (pct: number, end = NOW + 3600, week = NOW + 400_000, at = NOW) => ({ session: { percent_used: pct, end }, weekly: { percent_used: 10, end: week }, fetched_at: at });
const claude = (window: unknown = null) => ({ name: "claude", label: "Claude Code", mode: "windowed", window });
const acct = (id: string, who: string, label: string, r: unknown, email = "") => ({ id, who, label, position: 1, reading: r, email });
const src = (device: string, name: string, accounts: unknown[] | null, on: string[], window: unknown = null): UsageSource => ({
  device,
  name,
  usage: { providers: [claude(window)], ...(accounts ? { pools: { claude: { agent: "claude", accounts } } } : {}) } as never,
  rows: on.map((id, i) => ({ title: name + i, provider: "claude", profile_effective: id === "default" ? "" : id })),
});
const item = (s: UsageSource[], device = "", agent: string | null = null) => workingItem(s, device, agent, NOW);

describe("accounts across computers", () => {
  it("one account on two computers is one line with its newest reading and both names", () => {
    const list = accountsAcross(
      [
        src("", "laptop", [acct("default", "aa", "your own login", reading(40, undefined, undefined, NOW - 600), "me@x.io")], ["default"]),
        src("rig", "rig", [acct("w", "aa", "Work", reading(55))], ["w", "w"]),
      ],
      NOW,
    );
    expect(list).toHaveLength(1);
    expect(list[0]).toMatchObject({ name: "Work", uses: [{ name: "laptop", sessions: 1 }, { name: "rig", sessions: 2 }] });
    expect(acrossPopover(list, [], NOW)[0].accounts[0]).toMatchObject({ where: "In use on laptop (1), rig (2)" });
    expect(acrossPopover(list, [], NOW)[0].accounts[0].bars[0].pct).toBe(55);
  });

  it("the bar shows the working computer's account alone: one logo, one share", () => {
    const s = [
      src("", "laptop", [acct("default", "aa", "your own login", reading(41), "me@x.io")], ["default"]),
      src("rig", "rig", [acct("default", "bb", "your own login", reading(63), "work@x.io")], ["default"]),
    ];
    const here = item(s);
    expect(here.agents.map((a) => agentItemText(a, NOW))).toEqual(["41%"]);
    expect(here.dot).toBe(false);
    expect(here.elsewhere).toEqual([]);
    expect(here.title).toMatch(/^Usage \(on laptop\): Claude 41%/);
    // Working on a session that runs on rig: rig's account, not this one's.
    const there = item(s, "rig");
    expect(there.agents.map((a) => agentItemText(a, NOW))).toEqual(["63%"]);
    expect(there.title).toMatch(/^Usage \(on rig\): Claude 63%/);
  });

  it("its own dot at 80%; another computer's account nearly out is a dot of its own, never its number", () => {
    const s = [
      src("", "laptop", [acct("default", "aa", "Personal", reading(85))], ["default"]),
      src("rig", "rig", [acct("default", "bb", "Work", reading(92))], ["default"]),
      src("mac-mini", "mac-mini", [acct("default", "cc", "Lab", reading(30))], ["default"]),
    ];
    const m = item(s);
    expect(m.agents).toHaveLength(1);
    expect(m.dot).toBe(true);
    expect(m.elsewhere).toEqual([{ key: "claude:bb", name: "Claude Work", where: "rig", words: "is nearly out" }]);
    expect(m.title).toContain("Claude Work on rig is nearly out.");
    expect(m.title).not.toContain("92");
    // From rig the other way round: laptop's Personal at 85% is the dot.
    expect(item(s, "rig").elsewhere.map((e) => e.where)).toEqual(["laptop"]);
  });

  it("an account in use on the working computer too is its own, not another computer's", () => {
    const shared = [
      src("", "laptop", [acct("default", "aa", "Work", reading(95))], ["default"]),
      src("rig", "rig", [acct("w", "aa", "Work", reading(95))], ["w"]),
    ];
    expect(elsewhereHot(accountsAcross(shared, NOW), "", NOW)).toEqual([]);
  });

  it("another computer's account that is out says waiting, and when", () => {
    const s = [
      src("", "laptop", [acct("default", "aa", "A", reading(10))], ["default"]),
      src("rig", "rig", [acct("default", "bb", "B", reading(100))], ["default"]),
    ];
    expect(item(s).elsewhere[0].words).toMatch(/^is waiting until /);
  });

  it("every account of the working computer out still says all waiting", () => {
    const m = item([src("", "laptop", [acct("a", "aa", "A", reading(100)), acct("b", "bb", "B", reading(100))], ["a"])]);
    expect(m.agents[0].allOut).toBe(true);
    expect(agentItemText(m.agents[0], NOW)).toMatch(/^all waiting · /);
  });

  it("two agents on the working computer: the focused session's agent first, else the one with least room", () => {
    const two = {
      device: "",
      name: "laptop",
      usage: {
        providers: [claude(), { name: "codex", label: "Codex", mode: "windowed", window: null }],
        pools: { claude: { agent: "claude", accounts: [acct("default", "aa", "A", reading(20))] }, codex: { agent: "codex", accounts: [acct("default", "cc", "C", reading(20))] } },
      } as never,
      rows: [],
    } as UsageSource;
    expect(item([two], "", "codex").agents.map((a) => a.agent)).toEqual(["codex"]);
    expect(item([two], "", "claude").agents.map((a) => a.agent)).toEqual(["claude"]);
  });

  it("a working computer with no numbers draws nothing of its own", () => {
    const m = item([src("", "laptop", [acct("default", "aa", "A", reading(10))], ["default"])], "gone");
    expect(m.agents).toEqual([]);
  });

  it("a computer not read yet shows its session's agent as not known, so the Usage menu is still one click away", () => {
    const m = item([src("", "laptop", [acct("default", "aa", "A", reading(10))], ["default"])], "mac-mini", "claude");
    expect(m.agents.map((a) => [a.agent, a.pct])).toEqual([["claude", null]]);
    expect(agentItemText(m.agents[0])).toBe("–");
    expect(m.title).toBe("Usage: Claude not read yet");
  });

  it("an older computer sends no mark: the same account by its windows, else its own line", () => {
    const here = src("", "laptop", [acct("default", "aa", "Work", reading(41))], ["default"]);
    expect(accountsAcross([here, src("rig", "rig", null, ["default"], reading(42, NOW + 3630))], NOW)).toHaveLength(1);
    const two = accountsAcross([here, src("rig", "rig", null, ["default"], reading(7, NOW + 9000, NOW + 100_000))], NOW);
    expect(two.map((x) => x.name)).toEqual(["Work", "Login on rig"]);
  });

  it("two marks are two accounts even with the same windows; no reading never matches", () => {
    const a = src("", "laptop", [acct("default", "aa", "A", reading(1))], ["default"]);
    expect(accountsAcross([a, src("r", "rig", [acct("default", "bb", "B", reading(1))], ["default"])], NOW)).toHaveLength(2);
    expect(accountsAcross([a, src("r", "rig", [acct("default", "", "B", null)], ["default"])], NOW)).toHaveLength(2);
  });

  it("accounts signed in but not used are only in the pop-up", () => {
    const s = [src("", "laptop", [acct("default", "aa", "A", reading(20)), acct("b", "bb", "B", reading(90))], ["default"])];
    const m = item(s);
    expect(m.agents.map((a) => a.account)).toEqual(["A"]);
    expect(acrossPopover(accountsAcross(s, NOW), [], NOW)[0].accounts.map((a) => a.where)).toEqual(["In use on laptop (1)", "Not in use · signed in on laptop"]);
  });

  it("the only account at its limit: all waiting, and when it is back", () => {
    const m = item([src("", "laptop", [acct("default", "aa", "A", reading(100))], ["default"])]);
    expect(agentItemText(m.agents[0], NOW)).toMatch(/^all waiting · /);
  });

  it("says which computer is not answering", () => {
    expect(quietWords([{ name: "laptop", failed: false, asked: true }])).toBe("");
    expect(quietWords([{ name: "rig", failed: true, asked: false }])).toBe("rig isn't answering, so accounts used only there are missing.");
    expect(quietWords([{ name: "rig", failed: true, asked: true }])).toBe("rig isn't answering: last numbers shown.");
  });
});
