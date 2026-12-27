/**
 * T-119 (SPEC §13.2, §5.5, §5.5.1): which account is in use and what
 * happens when it runs out. The Usage pill's switch flash ("⇄ Work" for
 * 10 s, its tooltip, no toast), the popover's Today and tags, the tile
 * chip's continued line and its refusal sentence, and the all-out banner
 * (calm, named accounts, the reset, the fixed reasons, Codex only when
 * offered and Codex has room).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import { ApiError } from "../api/client";
import {
  FLASH_MS,
  accountTag,
  clockAt,
  flashTitle,
  flashingBatch,
  switchOf,
  switchesOf,
  todayLines,
  usageItemModel,
  type SwitchBatch,
  type UsageAnswer,
} from "../components/bars/items/usage/usageItemModel";
import { UsagePill, mergeSwitchEvent, pillTitle } from "../components/bars/items/usage/UsagePill";
import { chipRefusal } from "../components/grid/AccountChip";
import { allOutViews, hasRoom, namesList, offerWords, waitingAtLimit } from "../components/banners/allOutModel";

const NOW = 1_800_000_000;
const H = 3600;
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, enc: string): string };
const src = (p: string) => fs.readFileSync(decodeURIComponent(new URL("../" + p, import.meta.url).pathname), "utf8");

const batch = (over: Partial<SwitchBatch> = {}): SwitchBatch => ({
  batch: "b1",
  agent: "claude",
  at: NOW - 2,
  from: "personal",
  from_label: "Personal",
  to: "work",
  to_label: "Work",
  reset_at: NOW + 2 * H,
  titles: ["api-auth", "flaky-ci", "search-index", "docs-site"],
  ...over,
});

const acct = (id: string, label: string, pct: number | null, end = NOW + 2 * H, extra: object = {}) => ({
  id,
  label,
  position: 1,
  reading: pct == null ? null : { session: { percent_used: pct, end } },
  ...extra,
});

const usageWith = (accounts: object[], extra: object = {}): UsageAnswer =>
  ({
    providers: [
      { name: "claude", label: "Claude", mode: "windowed", window: { percent_used: 100, end: NOW + 2 * H } },
      { name: "codex", label: "Codex", mode: "windowed", window: { percent_used: 20, end: NOW + 3 * H } },
    ],
    pools: { claude: { agent: "claude", accounts } },
    ...extra,
  }) as unknown as UsageAnswer;

describe("the switch flash on the Usage pill", () => {
  it("shows ⇄ Work for 10 s with the sentence of who continued and when the spent account is back", () => {
    const b = batch();
    expect(flashingBatch([b], NOW * 1000)).toBe(b);
    expect(flashingBatch([b], (b.at * 1000) + FLASH_MS + 1)).toBeNull();
    expect(FLASH_MS).toBe(10_000);
    expect(flashTitle(b, NOW)).toBe("4 sessions continued on Work · Personal back " + clockAt(NOW + 2 * H));
    const m = usageItemModel(usageWith([acct("personal", "Personal", 100), acct("work", "Work", 41)]), { nowSec: NOW });
    const html = renderToStaticMarkup(createElement(UsagePill, { m, flash: b, nowSec: NOW }));
    expect(html).toContain('data-flash="switch"');
    expect(html).toContain("Work");
    expect(html).toContain('data-icon="swap"');
    expect(pillTitle(m, b, NOW)).toBe(flashTitle(b, NOW));
  });

  it("one session is named; an unknown reset is left out", () => {
    expect(flashTitle(batch({ titles: ["api-auth"], reset_at: null }), NOW)).toBe("api-auth continued on Work");
  });

  it("a live event joins the server's batch", () => {
    const prev = batch({ titles: ["api-auth"] });
    const env = { session: "flaky-ci", data: { batch: "b1", from: "personal", from_label: "Personal", to: "work", to_label: "Work", reset_at: NOW + 2 * H } };
    const merged = mergeSwitchEvent(prev, env as never, NOW * 1000);
    expect(merged.titles).toEqual(["api-auth", "flaky-ci"]);
  });

  it("never toasts a switch", () => {
    for (const f of ["components/bars/items/usage/UsagePill.tsx", "components/bars/items/usage/UsageItem.tsx", "components/banners/AllOutBanner.tsx"]) {
      expect(src(f)).not.toMatch(/\btoast\(/);
    }
  });

  it("unknown numbers stay unknown in the pill, never 0%", () => {
    const m = usageItemModel(usageWith([acct("personal", "Personal", null), acct("work", "Work", null)]), { nowSec: NOW });
    const html = renderToStaticMarkup(createElement(UsagePill, { m, flash: null, nowSec: NOW }));
    const claude = html.slice(html.indexOf('data-agent="claude"'));
    expect(claude).toContain('data-unknown="true"');
    expect(claude).toMatch(/<span>–<\/span>/);
    expect(claude).not.toMatch(/<span>0%<\/span>/);
  });
});

describe("Today and the tags in the Usage popover", () => {
  it("lists today's switches with their time", () => {
    const b = batch();
    expect(todayLines([b], NOW)).toEqual([clockAt(b.at) + " · 4 sessions continued on Work"]);
    expect(todayLines([batch({ at: NOW - 3 * 86_400 })], NOW)).toEqual([]);
  });

  it("tags an account in use, next, out until, needs sign-in", () => {
    expect(accountTag(acct("work", "Work", 41) as never, NOW, 5)).toBe("in use · 5");
    expect(accountTag(acct("spare", "Spare", 12) as never, NOW, 0, true)).toBe("next");
    expect(accountTag(acct("p", "Personal", 100, NOW + H, { cooling_until: NOW + H }) as never, NOW)).toBe("out until " + clockAt(NOW + H));
    expect(accountTag(acct("p", "Personal", 10, NOW + H, { signed_in: false }) as never, NOW)).toBe("needs sign-in");
  });

  it("drops malformed switches and keeps the newest first", () => {
    const u = { switches: [batch({ at: NOW - 100, batch: "old" }), { at: "x" }, batch()] } as unknown as UsageAnswer;
    expect(switchesOf(u).map((b) => b.batch)).toEqual(["b1", "old"]);
  });
});

describe("the tile's account chip", () => {
  it("knows the switch that put this session on its account", () => {
    expect(switchOf([batch()], "api-auth", "work")?.to_label).toBe("Work");
    // Moved again since: not this switch any more.
    expect(switchOf([batch()], "api-auth", "spare")).toBeNull();
  });

  it("says the server's sentence when a choice is busy or the session is switching", () => {
    const busy = new ApiError(503, "busy", { error: "MindFlock couldn't record this choice just now. Try again in a moment.", code: "busy" });
    expect(chipRefusal(busy)).toBe("MindFlock couldn't record this choice just now. Try again in a moment.");
    const sw = new ApiError(409, "x", { error: "api-auth is switching to another account — move it once the switch is done", code: "switching" });
    expect(chipRefusal(sw)).toContain("is switching to another account");
    expect(chipRefusal(new Error("boom"))).toMatch(/^Couldn't switch: /);
  });

  it("keeps the menu answerable instead of toasting a refusal", () => {
    const chip = src("components/grid/AccountChip.tsx");
    expect(chip).toContain("setSaid(chipRefusal(err))");
    expect(chip).not.toContain('toast("Swap failed');
  });
});

describe("an answer the server could not record", () => {
  it("the corner card says the server's busy sentence on the card and keeps it answerable", () => {
    const cc = src("components/decisions/CornerCard.tsx");
    // `cornerSays`: busy (and an answer that went nowhere: gone, changed).
    expect(cc).toContain('return body.code === "busy" || body.code === "gone" || body.code === "changed" || body.dialog_changed === true;');
    expect(cc).toContain("if (cornerSays(body)) setLine(String(body?.error));");
    // The card is un-answered first, so its buttons work again.
    expect(cc.indexOf("unnoteAnswered(refs)")).toBeLessThan(cc.indexOf("setLine(String(body?.error))"));
  });
});

describe("the all-out banner", () => {
  const three = [
    acct("personal", "Personal", 100, NOW + 2 * H),
    acct("work", "Work", 100, NOW + 3 * H),
    acct("spare", "Spare", 100, NOW + 4 * H),
  ];
  const rows = ["api-auth", "flaky-ci", "search-index", "docs-site"].map((title) => ({
    title,
    provider: "claude",
    activity: "limit",
    queue: { limited_until: NOW + 2 * H },
  }));

  it("names every account, the waiting sessions and the first reset, calmly", () => {
    const [v] = allOutViews(usageWith(three), rows, { claude: { all_out: "wait" } }, NOW);
    expect(v.head).toBe("Every Claude account is at its limit: Personal, Work and Spare.");
    expect(v.line).toBe("4 sessions wait and carry on by themselves at " + clockAt(NOW + 2 * H) + ", when Personal resets.");
    expect(v.offer).toBe("");
    expect(v.reasons).toEqual([]);
  });

  it("is not shown while any account has room or its numbers are unknown", () => {
    expect(allOutViews(usageWith([three[0], acct("work", "Work", 40)]), rows, {}, NOW)).toEqual([]);
    expect(allOutViews(usageWith([three[0], acct("work", "Work", null)]), rows, {}, NOW)).toEqual([]);
  });

  it("offers Codex only when the pool says so and Codex has room, naming up to two", () => {
    const two = rows.slice(0, 2);
    const [v] = allOutViews(usageWith(three), two, { claude: { all_out: "offer" } }, NOW);
    expect(v.offer).toBe("Move api-auth and flaky-ci to Codex…");
    expect(v.offerTo).toBe("codex");
    expect(offerWords(rows.map((r) => r.title), "codex")).toBe("Move 4 sessions to Codex…");
    const full = usageWith(three);
    (full.providers as { name: string; window: { percent_used: number } }[])[1].window.percent_used = 100;
    expect(hasRoom(full, "codex", NOW)).toBe(false);
    expect(allOutViews(full, two, { claude: { all_out: "offer" } }, NOW)[0].offer).toBe("");
  });

  it("says the fixed reason: one account; the others left out; one needs signing in", () => {
    const one = allOutViews(usageWith([three[0]]), rows, {}, NOW)[0];
    expect(one.reasons).toEqual(["Only one Claude account here, so there's nothing to switch to. Add one in Accounts & limits."]);
    expect(one.head).toBe("Your Claude account Personal is at its limit.");
    const left = allOutViews(usageWith([three[0], { ...three[1], left_out: true }]), rows, {}, NOW)[0];
    expect(left.reasons).toEqual(["Your other accounts are left out of rotation."]);
    const signIn = allOutViews(usageWith([three[0], acct("work", "Work", 10, NOW + H, { signed_in: false })]), rows, {}, NOW)[0];
    expect(signIn.reasons).toEqual(["Work needs signing in again."]);
  });

  it("counts only this agent's sessions that wait at the limit", () => {
    const mixed = [...rows, { title: "x", provider: "codex", activity: "limit" }, { title: "y", provider: "claude", activity: "running" }];
    expect(waitingAtLimit("claude", mixed, NOW)).toEqual(["api-auth", "docs-site", "flaky-ci", "search-index"]);
    expect(namesList(["A", "B", "C"])).toBe("A, B and C");
  });

  it("draws a muted clock, no blue, and sits first in the grid", () => {
    const b = src("components/banners/AllOutBanner.tsx");
    expect(b).toContain('<Icon name="st-waiting"');
    expect(src("components/banners/allOutBanner.css")).not.toMatch(/--(blue|accent|info)/);
    const grid = src("components/grid/TerminalGrid.tsx");
    expect(grid).toContain("<AllOutBanner />");
  });
});
