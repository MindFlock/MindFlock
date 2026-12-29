/** T-084: Finish setting up (SPEC §10.2, §5.2, §9.1). One checklist for
 * everything the first run left for later; the same "N left" in the sidebar
 * chip, the Settings nav row and the list; items tick from real state;
 * hideable; notifications asked the first time a session needs you; no theme
 * or bird item. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import CHIP_SRC from "../components/setup/SetupChip.tsx?raw";
import CHIP_CSS from "../components/setup/finishSetup.css?raw";
import NAV_SRC from "../components/settings/SettingsNav.tsx?raw";
import SIDEBAR_SRC from "../components/sidebar/Sidebar.tsx?raw";
import type { SetupStatus, SetupStepId } from "../api/types";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
};
const events = new EventTarget();
(globalThis as Record<string, unknown>).window = Object.assign(events, { localStorage: globalThis.localStorage });

const M = await import("../components/setup/setupModel");
const { FinishList, setFinishHidden } = await import("../components/setup/SetupChip");

const IDS: SetupStepId[] = ["tools", "agent_login", "repo", "github", "tracker", "phone"];

function status(
  done: string[],
  opts: { skipped?: string[]; first_run?: SetupStatus["first_run"] } = {}
): SetupStatus {
  const steps = IDS.map((id) => {
    const isDone = done.includes(id);
    const skipped = !isDone && (opts.skipped || []).includes(id);
    return {
      id,
      title: M.STEP_TITLES[id],
      required: M.REQUIRED_STEPS.includes(id),
      group: M.STEP_GROUP[id],
      done: isDone,
      at: null,
      skipped,
      status: isDone ? "done" : skipped ? "skipped" : "todo",
    };
  });
  return {
    steps,
    summary: { done: 0, total: 5, required_done: false, complete: false, next: "" },
    doctor: null,
    tailscale: null,
    logins: [],
    default_provider: "claude",
    report: "",
    first_run: opts.first_run,
  } as SetupStatus;
}

const READY = ["tools", "agent_login", "repo"];

describe("the list (SPEC §10.2)", () => {
  it("has GitHub, your tracker, your phone, then notifications, voice, people, another computer", () => {
    const ids = M.finishItems(status(READY)).map((x) => x.id);
    expect(ids).toEqual(["github", "tracker", "phone", "notifications", "voice", "people", "computer"]);
    expect(M.finishItems(status(READY)).filter((x) => x.counted).map((x) => x.id)).toEqual(["github", "tracker", "phone"]);
  });

  it("has no theme or bird item", () => {
    const words = [M.FINISH_AGENT, ...M.FINISH_ITEMS].map((x) => (x.id + " " + x.label + " " + x.sub + " " + x.word).toLowerCase());
    for (const w of words) {
      expect(w).not.toMatch(/theme|bird|appearance|swallow/);
    }
  });

  it("ticks the counted items from the server's steps; a skipped one is settled", () => {
    const items = M.finishItems(status([...READY, "github"], { skipped: ["phone"] }));
    const by = Object.fromEntries(items.map((x) => [x.id, x.state]));
    expect(by).toMatchObject({ github: "done", tracker: "todo", phone: "skipped" });
    expect(M.setupLeft(status([...READY, "github"], { skipped: ["phone"] }))).toBe(1);
  });

  it("ticks the others from this computer's facts, and never counts them", () => {
    const facts = { notifications: true, voice: false, people: true, computer: true };
    const by = Object.fromEntries(M.finishItems(status(READY), facts).map((x) => [x.id, x.state]));
    expect(by).toMatchObject({ notifications: "done", voice: "todo", people: "done", computer: "done" });
    expect(M.setupLeft(status(READY))).toBe(3);
  });

  it("lists your agent only after Skip setup left a required step, named by the next one", () => {
    const skipped = status(["tools"], { first_run: { step: 1, done: true, skipped: true } });
    const agent = M.finishItems(skipped)[0];
    expect(agent).toMatchObject({ id: "agent", counted: true, state: "todo", sub: "Sign in to your agent" });
    expect(M.setupLeft(skipped)).toBe(4);
    // An agent seen at work, or a first run finished with Start: no agent row.
    expect(M.finishItems(skipped, {}, true)[0].id).toBe("github");
    expect(M.finishItems(status(["tools"], { first_run: { step: 3, done: true, skipped: false } }))[0].id).toBe("github");
    expect(M.finishItems(status(READY))[0].id).toBe("github");
  });
});

describe("one count, three places", () => {
  it("connecting GitHub takes 'Finish setting up · 3' to '· 2' in the chip and the Settings row alike", () => {
    const before = status(READY);
    const after = status([...READY, "github"]);
    expect(M.chipLabel(before)).toBe("Setup · 3: finish setting up");
    expect(M.finishLine(before)).toEqual({ title: "Finish setting up · 3 left", sub: "GitHub, your tracker, phone" });
    expect(M.chipLabel(after)).toBe("Setup · 2: finish setting up");
    expect(M.finishLine(after)).toEqual({ title: "Finish setting up · 2 left", sub: "Your tracker, phone" });
    expect(M.finishProgress(before)).toBe(0);
    expect(M.finishProgress(after)).toBeCloseTo(1 / 3);
  });

  it("the chip, the row and the list's head all read setupLeft", () => {
    expect(CHIP_SRC).toContain("chipLabel(status, worked || workingNow)");
    expect(CHIP_SRC).toContain('status={f.left > 0 ? f.left + " left" : "All done"}');
    expect(CHIP_SRC).toContain("left: setupLeft(status, worked)");
    // A connection made anywhere re-reads the checklist at once.
    expect(CHIP_SRC).toContain("window.addEventListener(CONNECTIONS_CHANGED_EVENT, on);");
  });

  it("shows until nothing counted is left, or until it is hidden", () => {
    expect(M.showFinish({ status: status(READY), dismissed: false })).toBe(true);
    expect(M.showFinish({ status: status(READY), dismissed: true })).toBe(false);
    expect(M.showFinish({ status: status([...READY, "github", "tracker", "phone"]), dismissed: false })).toBe(false);
    expect(M.showFinish({ status: undefined, dismissed: false })).toBe(false);
    expect(M.finishLine(status([...READY, "github", "tracker"], { skipped: ["phone"] }))).toBeNull();
  });

  it("Hide this list is kept in this browser", () => {
    setFinishHidden(true);
    expect(storage.get(M.FINISH_HIDDEN_KEY)).toBe("1");
    setFinishHidden(false);
    expect(storage.has(M.FINISH_HIDDEN_KEY)).toBe(false);
  });
});

describe("the doors", () => {
  it("the sidebar footer's slot always holds the chip, which decides itself", () => {
    expect(SIDEBAR_SRC).toContain("setupChip={<SetupChip />}");
    expect(CHIP_SRC).toContain('id="setup-chip"');
  });

  it("Settings' nav: the row with its ×, and the small count by Back once hidden", () => {
    expect(NAV_SRC).toContain("<FinishSetupRow open={open} />");
    expect(NAV_SRC.indexOf("<FinishSetupCount open={open} />")).toBeGreaterThan(NAV_SRC.indexOf('id="settings-back"'));
    expect(CHIP_SRC).toContain('id="settings-finish-hide"');
    expect(CHIP_SRC).toContain("if (!f.hidden || f.left <= 0) return null;");
  });

  it("the ring's colour is the accent's, the done check the done tone's", () => {
    expect(CHIP_CSS).toContain("conic-gradient(var(--accent) 0 var(--fs-p, 0%), var(--press) 0)");
    expect(CHIP_CSS).toMatch(/\.fs-row\[data-state="done"\] \.fs-mark \{\s*color: var\(--done\);/);
    expect(CHIP_CSS).not.toMatch(/#[0-9a-f]{3,6}\b|rgba?\(/i);
  });

  it("draws counted rows, then 'When you want them', each row a door with its state", () => {
    const items = M.finishItems(status([...READY, "github"]), { voice: true });
    const html = renderToStaticMarkup(createElement(FinishList, { items, onPick: () => {} }));
    const at = ['data-item="github"', 'data-item="tracker"', 'data-item="phone"', M.FINISH_LATER_WORDS, 'data-item="notifications"', 'data-item="computer"'].map((k) =>
      html.indexOf(k)
    );
    expect(at.every((i) => i >= 0), html).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(html).toMatch(/data-item="github" data-state="done">.*?Done/);
    expect(html).toMatch(/data-item="voice" data-state="done"/);
    // newcomer judge 4, finding 6: a counted item still to do is "Not set up
    // yet" (what it gives rides the row's tooltip), never "Skipped for now"
    expect(html).toMatch(/title="Tickets start work by themselves" data-item="tracker" data-state="todo">.*?Not set up yet/);
    expect(html).not.toContain("Skipped for now");
    // one for when you want it still says what it gives
    expect(html).toMatch(/data-item="notifications" data-state="todo">.*?A nudge when a session needs you/);
  });

  it("says Skipped for now only for what the person skipped", () => {
    const items = M.finishItems(status(READY, { skipped: ["phone"] }));
    const sub = Object.fromEntries(items.map((x) => [x.id, M.finishSub(x)]));
    expect(sub.phone).toBe("Skipped for now");
    expect(sub.github).toBe(M.FINISH_NOT_YET);
    expect(sub.tracker).toBe("Not set up yet");
    // the agent row names the step to do next
    const agent = M.finishItems(status(["tools"], { first_run: { step: 3, done: true, skipped: true } }))[0];
    expect(agent.id).toBe("agent");
    expect(M.finishSub(agent)).toBe(agent.sub);
  });
});

describe("notifications, asked the first time a session needs you", () => {
  it("asks once, only while they are off", () => {
    expect(M.shouldNudge({ needs: 1, notif: "off", asked: false })).toBe(true);
    expect(M.shouldNudge({ needs: 0, notif: "off", asked: false })).toBe(false);
    expect(M.shouldNudge({ needs: 2, notif: "on", asked: false })).toBe(false);
    expect(M.shouldNudge({ needs: 2, notif: "blocked", asked: false })).toBe(false);
    expect(M.shouldNudge({ needs: 2, notif: "unsupported", asked: false })).toBe(false);
    expect(M.shouldNudge({ needs: 2, notif: "off", asked: true })).toBe(false);
  });

  it("says SPEC §10.2's words, and remembers it asked", () => {
    expect(M.NUDGE_WORDS).toBe("Want a nudge when this happens?");
    expect(M.NUDGE_ACTION).toBe("Turn on notifications");
    expect(CHIP_SRC).toMatch(/writeFlag\(NUDGE_ASKED_KEY, true\);\s*markNudged\(true\);\s*toastStore\.show\(\{/);
    expect(CHIP_SRC).toContain('message: NUDGE_WORDS + " " + NUDGE_ACTION + ".",');
    expect(CHIP_SRC).toContain("action: { label: NUDGE_BUTTON, onRun: () => void turnOnNotifications() }");
    // The chip is always mounted, so the nudge runs even while it is hidden.
    expect(CHIP_SRC.indexOf("useNotifyNudge();")).toBeLessThan(CHIP_SRC.indexOf("if (sessions < 0) return null;"));
  });

  it("once per person, not once per address: the mark is in the synced prefs (newcomer judge 3)", () => {
    // A new address (another port, 127.0.0.1 for localhost, the desktop app)
    // starts with empty browser storage: the synced mark still says asked.
    expect(M.nudgeAsked(false, [])).toBe(false);
    expect(M.nudgeAsked(true, [])).toBe(true);
    expect(M.nudgeAsked(false, ["welcome", M.NUDGE_MARK])).toBe(true);
    expect(CHIP_SRC).toContain("asked: nudgeAsked(readFlag(NUDGE_ASKED_KEY), toursSeen)");
    expect(CHIP_SRC).toContain('notePrefWrite("mf_tours_seen");');
    // Decided only once this page's first pull of the prefs is in.
    expect(CHIP_SRC).toContain("void firstPrefsPull.then(() => live && setPulled(true));");
    expect(CHIP_SRC).toMatch(/if \(!pulled\) return;\s*if \(!shouldNudge/);
  });
});
