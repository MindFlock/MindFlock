/** T-145: Add a computer (one code, one question) and Join your flock (the
 * first run on a second computer). SPEC §13.1.2, §10.1. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import ADD_SRC from "../components/devices/AddComputer.tsx?raw";
import JOIN_SRC from "../components/firstrun/JoinFlock.tsx?raw";
import FIRSTRUN_SRC from "../components/firstrun/FirstRun.tsx?raw";
import GATE_SRC from "../components/firstrun/FirstRunGate.tsx?raw";
import COMPUTER_ITEM_SRC from "../components/bars/items/computer/ComputerItem.tsx?raw";
import MOVE_SRC from "../components/devices/MoveToMenu.tsx?raw";
import CHIP_SRC from "../components/setup/SetupChip.tsx?raw";
import MEMLOW_SRC from "../components/settings/screens/MemoryLow.tsx?raw";
import APP_SRC from "../App.tsx?raw";
import ADD_CSS from "../components/devices/addComputer.css?raw";
import JOIN_CSS from "../components/firstrun/joinFlock.css?raw";
import type { FleetStatus } from "../api/types";

vi.mock("../api/client", () => ({
  api: vi.fn(async () => ({})),
  ApiError: class ApiError extends Error {
    status = 0;
    body: unknown = null;
  },
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const J = await import("../lib/joinFlock");
const { AddComputer, AddComputerHost, openAddComputer } = await import("../components/devices/AddComputer");
const { default: JoinFlock } = await import("../components/firstrun/JoinFlock");
const { default: FirstRun } = await import("../components/firstrun/FirstRun");

const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
const noop = () => {};

describe("a typed code", () => {
  it("gets its dash, forgives look-alikes and drops what can't be in a code", () => {
    expect(J.formatTyped("4f7k92qd")).toBe("4F7K-92QD");
    expect(J.formatTyped("4F7")).toBe("4F7");
    expect(J.formatTyped("4F7K-92QD-EXTRA")).toBe("4F7K-92QD");
    expect(J.normalizeCode("ilou")).toBe("110V");
  });

  it("sorts what was pasted: one of your computers' codes, someone's peer invite, or nothing yet", () => {
    expect(J.codeKind("4F7K-92QD")).toBe("device");
    expect(J.codeKind("mindflock join 4F7K-92QD")).toBe("device");
    expect(J.codeToSend("mindflock join 4f7k92qd")).toBe("4F7K-92QD");
    const peer = "mfp1:" + "a".repeat(40) + "-abcd";
    expect(J.codeKind(peer)).toBe("peer");
    expect(J.codeKind("Join me: " + peer)).toBe("peer");
    // A peer invite is never sent as an own-computer code.
    expect(J.codeToSend(peer)).toBe("");
    expect(J.codeKind("4F7K")).toBe("");
    expect(J.codeToSend("4F7K")).toBe("");
  });

  it("a server's refusal is one sentence under the field", () => {
    expect(J.errorLine("that code is wrong or expired")).toBe("That code is wrong or expired.");
    expect(J.errorLine("too many wrong codes — wait a minute")).toBe("Too many wrong codes. wait a minute.");
    expect(J.errorLine("")).toMatch(/^That didn't work/);
  });
});

describe("what came along", () => {
  it("names what came and leaves out what did not", () => {
    expect(J.cameAlong({ projects: 3, routes: 4, agent: "claude" })).toBe(
      "3 projects, 4 routes and your settings came along."
    );
    expect(J.cameAlong({ projects: 1, routes: 0, agent: "" })).toBe("1 project and your settings came along.");
    expect(J.cameAlong(null)).toBe("Your settings came along.");
    // Joined, but settings sync didn't start: no count is claimed.
    expect(J.cameAlong({ projects: 3, routes: 4, agent: "claude" }, false)).toBe(J.NOT_YET);
    expect(J.NOT_YET).not.toMatch(/came along/);
  });
});

describe("the inviter: who joined", () => {
  const st = (admitted: FleetStatus["admitted"], members: string[]) =>
    ({ admitted, members: members.map((key) => ({ key })) }) as unknown as FleetStatus;

  it("is the computer admitted since the code was made AND on the roster", () => {
    const a = { device: "mac-b", host: "mac-b", at: 1000, state: "checking", reason: "" } as const;
    expect(J.joinedSince(st([a], ["mac-a"]), 990)).toBeNull(); // not on the roster yet
    expect(J.joinedSince(st([a], ["mac-a", "mac-b"]), 990)?.device).toBe("mac-b");
    expect(J.joinedSince(st([{ ...a, at: 900 }], ["mac-a", "mac-b"]), 990)).toBeNull(); // an older join
    expect(J.joinedSince(null, 0)).toBeNull();
  });

  it("joinable: answering, not in this group, new enough", () => {
    const c = (device: string, o: Record<string, unknown> = {}) =>
      ({ device, host: device, reachable: true, member: false, fleet_proto: 1, ...o }) as never;
    expect(
      J.joinable([c("a"), c("b", { member: true }), c("c", { reachable: false }), c("d", { fleet_proto: 0 })]).map(
        (x: { device: string }) => x.device
      )
    ).toEqual(["a"]);
  });
});

describe("Add a computer", () => {
  it("opens from every door: the bar's Computers menu, Settings › Your computers, Move to, Finish setting up", () => {
    expect(COMPUTER_ITEM_SRC).toContain('{ id: "add-computer", label: "Add a computer…", icon: "plus", onSelect: openAddComputer }');
    expect(MOVE_SRC).toContain('{ id: "add-computer", label: "Add a computer…", icon: "plus", onSelect: openAddComputer }');
    expect(CHIP_SRC).toMatch(/case "computer":[\s\S]{0,120}openAddComputer\(\);/);
    expect(MEMLOW_SRC).toMatch(/function addComputer\(\) \{\s+openAddComputer\(\);\s+\}/);
    expect(APP_SRC).toContain("<AddComputerHost />");
  });

  it("is drawn by the host only while open", () => {
    expect(renderToStaticMarkup(createElement(AddComputerHost))).toBe("");
    openAddComputer();
    const t = text(renderToStaticMarkup(createElement(AddComputerHost)));
    expect(t).toContain("Add a computer");
  });

  it("first makes a code, with the footer links Add over SSH… and Your phone…", () => {
    const t = text(renderToStaticMarkup(createElement(AddComputer, { onClose: noop, inline: true })));
    expect(t).toContain("Making a code…");
    expect(t).toContain("Add over SSH… for a server with no screen");
    expect(t).toContain("Your phone…");
  });

  it("shows `mindflock join CODE` with Copy, good for 10 minutes, and waits for the other computer", () => {
    expect(J.joinCommand("4F7K-92QD")).toBe("mindflock join 4F7K-92QD");
    expect(ADD_SRC).toContain("open MindFlock and choose <strong>Join your flock</strong>, or run");
    expect(ADD_SRC).toMatch(/onClick=\{\(\) => void copy\("code", joinCommand\(invite\.code\)\)\}/);
    expect(J.GOOD_FOR).toBe("Good for 10 minutes");
    expect(J.WAITING).toBe("Waiting for the other computer…");
    expect(J.NOT_INSTALLED).toBe("Not installed there yet? This installs MindFlock and joins:");
    // The code is the existing one, and the existing install-and-join line.
    expect(ADD_SRC).toContain('api<FleetInvite>("/api/fleet/invite", { json: {} })');
    expect(ADD_SRC).toContain('"/api/fleet/bootstrap", { json: { code: invite.code } }');
  });

  it("takes the code back when it closes before anyone joined, and never logs it", () => {
    expect(ADD_SRC).toMatch(/if \(!joinedRef\.current\) void api\("\/api\/fleet\/invite", \{ method: "DELETE" \}\)/);
    expect(ADD_SRC).not.toMatch(/console\./);
    expect(JOIN_SRC).not.toMatch(/console\./);
  });

  it("asks the one question in the same dialog; Not now is the default and nothing turns on without Yes", () => {
    expect(J.TAKES_QUESTION).toBe("Can it take sessions when this computer runs short of memory or CPU?");
    expect(ADD_SRC).toContain("<strong>{joined.host} joined.</strong>");
    expect(ADD_SRC).toContain('cancelLabel="Not now"');
    expect(ADD_SRC).toContain("verb={{ label: \"Yes, it can\", onRun: () => void answer(true), disabled: saving, noEnter: true }}");
    // ×, Esc and Not now all answer no: nothing is switched on.
    expect(ADD_SRC).toContain("onCancel={() => void answer(false)}");
    // Enter never says yes: no Enter on the verb, and the joined dialog is its own instance.
    expect(ADD_SRC).toMatch(/label: "Yes, it can", onRun: \(\) => void answer\(true\), disabled: saving, noEnter: true/);
    expect(ADD_SRC).toContain('key="joined"');
    // The answer is the per-computer switch (T-104): the question's own
    // route, else the switch itself.
    expect(ADD_SRC).toContain('api("/api/placement/takes/" + encodeURIComponent(device), { json: { answer: yes ? "yes" : "no" } })');
    expect(ADD_SRC).toContain("placementApi.saveSettings({ targets: { [device]: { takes: yes } } })");
  });

  it("says computer, never device, on screen", () => {
    const shown = [
      renderToStaticMarkup(createElement(AddComputer, { onClose: noop, inline: true })),
      renderToStaticMarkup(createElement(JoinFlock, { onBack: noop, onDone: noop })),
    ]
      .map(text)
      .join(" ");
    expect(shown).not.toMatch(/\bdevices?\b/i);
    expect(Object.values(J).filter((v) => typeof v === "string" && /\bdevices?\b/i.test(v as string))).toEqual([]);
  });

  it("uses tokens only", () => {
    for (const css of [ADD_CSS, JOIN_CSS]) expect(css).not.toMatch(/#[0-9a-f]{3,6}\b|rgb\(/i);
  });
});

describe("Join your flock (the first run on a second computer)", () => {
  it("holds the first run open until Start, Skip setup or Back, though the join brings sessions", () => {
    // Joined, this computer lists the other's sessions: firstRunDue alone
    // would close the card before the sign-in step.
    expect(JOIN_SRC).toMatch(/useEffect\(\(\) => \{\s+setHold\(true\);\s+return \(\) => setHold\(false\);/);
    expect(GATE_SRC).toContain("const open = (due === true || holding) && closed === null;");
  });

  it("step 1's footer has a bordered Join your flock… left of Continue, said for whom first (SPEC §13.1.2)", () => {
    expect(FIRSTRUN_SRC).toMatch(/<Button size="lg" className="fr-join-open"[\s\S]{0,200}?>\s+Join your flock…/);
    const t = text(renderToStaticMarkup(createElement(FirstRun, { initialStep: 1, onStep: noop, onClose: noop, inline: true })));
    expect(t).toMatch(/Skip setup Already use MindFlock on another computer\? Join your flock… Continue Enter$/);
  });

  it("asks for one code, says where to find it, and keeps Join off until it is a code", () => {
    const html = renderToStaticMarkup(createElement(JoinFlock, { onBack: noop, onDone: noop }));
    const t = text(html);
    expect(t).toContain("1 Code 2 Sign in");
    expect(t).toContain("Join your flock Your projects, routes and settings come along from your other computer.");
    expect(t).toContain("Find the code on your other computer: Settings › Your computers › Add a computer.");
    expect(html).toContain('placeholder="XXXX-XXXX"');
    expect(t).toMatch(/Back Join Enter$/);
    expect(html).toMatch(/<button[^>]*type="submit"[^>]*disabled=""/);
  });

  it("sends the code alone; several computers → which one; a wrong code is one line and the field keeps it", () => {
    expect(JOIN_SRC).toContain('api<FleetJoin>("/api/fleet/join", { json: device ? { code, device } : { code } })');
    expect(JOIN_SRC).toContain('if (body?.code === "choose" && body.choices?.length)');
    expect(JOIN_SRC).toContain("Which computer made the code?");
    expect(JOIN_SRC).toContain("setError(errorLine(err instanceof Error ? err.message : \"\"));");
    // The field's text is not cleared on an error.
    expect(JOIN_SRC).not.toMatch(/setText\(""\)/);
  });

  it("after the code: You're in, what came along, and only the agent's sign-in left (logins never travel)", () => {
    expect(JOIN_SRC).toContain("You're in.");
    expect(JOIN_SRC).toContain("{cameAlong(along, synced)}");
    expect(JOIN_SRC).toContain("synced={!joined.error}");
    expect(JOIN_SRC).toContain("`Sign in to ${name} on this computer to start.`");
    expect(J.LOGINS_STAY).toBe("A browser opens. Logins never travel between computers, so each one signs in once.");
    // Steps 2 and 3 are skipped: done lands on Terminals.
    expect(FIRSTRUN_SRC).toContain('<JoinFlock onBack={() => setJoining(false)} onDone={() => onClose("done")} />');
  });
});
