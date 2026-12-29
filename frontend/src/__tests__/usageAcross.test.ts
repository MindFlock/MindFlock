/** One account is one line across your computers, and the bar shows the ones
 * in use and where. */
import { describe, expect, it } from "vitest";
import { accountsAcross, acrossItem, acrossPopover, quietWords, type UsageSource } from "../components/bars/items/usage/usageAcross";
import { agentItemText, usageItemModel } from "../components/bars/items/usage/usageItemModel";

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
const item = (s: UsageSource[]) => acrossItem(accountsAcross(s, NOW), usageItemModel(s[0].usage, { nowSec: NOW, rows: s[0].rows }), NOW);

describe("accounts across computers", () => {
  it("one account on two computers is one line with its newest reading and both names", () => {
    const list = accountsAcross(
      [
        src("", "laptop", [acct("default", "aa", "your own login", reading(40, undefined, undefined, NOW - 600), "me@x.io")], ["default"]),
        src("rig", "ml-rig", [acct("w", "aa", "Work", reading(55))], ["w", "w"]),
      ],
      NOW,
    );
    expect(list).toHaveLength(1);
    expect(list[0]).toMatchObject({ name: "Work", uses: [{ name: "laptop", sessions: 1 }, { name: "ml-rig", sessions: 2 }] });
    expect(acrossPopover(list, [], NOW)[0].accounts[0]).toMatchObject({ where: "In use on laptop (1), ml-rig (2)" });
    expect(acrossPopover(list, [], NOW)[0].accounts[0].bars[0].pct).toBe(55);
  });

  it("another account on another computer shows beside this one's, each with its computer", () => {
    const m = item([
      src("", "laptop", [acct("default", "aa", "your own login", reading(41), "me@x.io")], ["default"]),
      src("rig", "ml-rig", [acct("default", "bb", "your own login", reading(63), "work@x.io")], ["default"]),
    ]);
    expect(m.agents.map((a) => [agentItemText(a, NOW), a.where, a.account])).toEqual([
      ["63%", "ml-rig", "work@x.io"],
      ["41%", "laptop", "me@x.io"],
    ]);
    expect(m.title).toContain("Claude work@x.io on ml-rig (1 session): 63% used");
  });

  it("an older computer sends no mark: the same account by its windows, else its own line", () => {
    const here = src("", "laptop", [acct("default", "aa", "Work", reading(41))], ["default"]);
    expect(accountsAcross([here, src("rig", "ml-rig", null, ["default"], reading(42, NOW + 3630))], NOW)).toHaveLength(1);
    const two = accountsAcross([here, src("rig", "ml-rig", null, ["default"], reading(7, NOW + 9000, NOW + 100_000))], NOW);
    expect(two.map((x) => x.name)).toEqual(["Work", "Login on ml-rig"]);
  });

  it("two marks are two accounts even with the same windows; no reading never matches", () => {
    const a = src("", "laptop", [acct("default", "aa", "A", reading(1))], ["default"]);
    expect(accountsAcross([a, src("r", "rig", [acct("default", "bb", "B", reading(1))], ["default"])], NOW)).toHaveLength(2);
    expect(accountsAcross([a, src("r", "rig", [acct("default", "", "B", null)], ["default"])], NOW)).toHaveLength(2);
  });

  it("several accounts on the same computer are told apart by their names", () => {
    const two = [acct("a", "aa", "Work", reading(90)), acct("b", "bb", "your own login", reading(20), "me@x.io")];
    const one = src("", "laptop", two, ["a", "b"]);
    expect(item([one]).agents.map((x) => x.where)).toEqual(["Work", "me"]);
    const m = item([one, src("rig", "ml-rig", [acct("c", "cc", "Lab", reading(50))], ["c"])]);
    expect(m.agents.map((x) => x.where)).toEqual(["laptop · Work", "ml-rig", "laptop · me"]);
  });

  it("accounts signed in but not used are only in the pop-up; one used account needs no computer name", () => {
    const s = [src("", "laptop", [acct("default", "aa", "A", reading(20)), acct("b", "bb", "B", reading(90))], ["default"])];
    const m = item(s);
    expect(m.agents.map((a) => [a.account, a.where])).toEqual([["A", ""]]);
    expect(acrossPopover(accountsAcross(s, NOW), [], NOW)[0].accounts.map((a) => a.where)).toEqual(["In use on laptop (1)", "Not in use · signed in on laptop"]);
  });

  it("an account at its limit says out and when it is back", () => {
    const m = item([src("", "laptop", [acct("default", "aa", "A", reading(100))], ["default"])]);
    expect(agentItemText(m.agents[0], NOW)).toMatch(/^out · /);
  });

  it("says which computer is not answering", () => {
    expect(quietWords([{ name: "laptop", failed: false, asked: true }])).toBe("");
    expect(quietWords([{ name: "ml-rig", failed: true, asked: false }])).toBe("ml-rig isn't answering, so accounts used only there are missing.");
    expect(quietWords([{ name: "ml-rig", failed: true, asked: true }])).toBe("ml-rig isn't answering: last numbers shown.");
  });
});
