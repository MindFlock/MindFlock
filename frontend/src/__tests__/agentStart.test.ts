/** An agent that could not START (backend core/start_guard, the row's
 * `agent_start`): never "Agent closed", "Awaiting task" or a Question as if
 * nothing was wrong. Retrying reads "Trying again" (quiet, out of the bell,
 * no Restart); given up reads "Couldn't start" (red, out of the bell — its
 * To-do is the one notice — with Restart as its Try again). The sentence the
 * server wrote is the tooltip. And the launch gate's "drive" wait has words
 * of its own on every surface. */

import { describe, expect, it } from "vitest";
import type { AgentStart, Instance } from "../api/types";
import { agentStartHint, deriveSessionState } from "../lib/sessionState";
import { chipOf } from "../lib/stateWords";
import {
  WAIT_WHYS,
  aboutMemory,
  gaugeOkWords,
  holdHead,
  runWaitBadge,
  runWaitLine,
  waitChip,
  waitClears,
  waitWhyOf,
  whyFromReason,
} from "../lib/waitWhy";

const start = (o: Partial<AgentStart>): AgentStart => ({
  state: "retrying",
  text: "Couldn't start: Windows drive not answering. Trying again…",
  detail:
    "It could not read /mnt/c/Program Files/ClaudeCode/managed-settings.json because the Windows drive isn't answering inside WSL.",
  cause: "io_error",
  retry: true,
  errno: "EIO",
  path: "/mnt/c/Program Files/ClaudeCode/managed-settings.json",
  tries: 1,
  max_tries: 4,
  next_at: 1_800_000_030,
  memory: false,
  ...o,
});
const inst = (o: Partial<Instance>): Partial<Instance> => ({ title: "w1", status: "running", ...o });

describe("deriveSessionState — agent_start", () => {
  it("retrying: Trying again, quiet, not restartable, out of the bell — over an offline reading", () => {
    const ss = deriveSessionState(inst({ activity: "offline", agent_start: start({}) }));
    expect([ss.state, ss.label, ss.tone, ss.inBell, ss.restartable]).toEqual(["starting", "Trying again", "muted", false, false]);
    expect(ss.hint).toContain("Couldn't start: Windows drive not answering. Trying again…");
    expect(ss.hint).toContain("Its task is kept");
    expect(chipOf(ss)).toEqual({ key: "trying_again", label: "Trying again", tone: "quiet" });
  });

  it("over the error dialog the CLI stays up on: never a Question", () => {
    const ss = deriveSessionState(inst({ activity: "clarify", agent_start: start({}) }));
    expect(ss.label).toBe("Trying again");
    expect(ss.state).not.toBe("needs_you");
  });

  it("over an idle reading: never Awaiting task", () => {
    const ss = deriveSessionState(inst({ activity: "idle", agent_start: start({}) }));
    expect(ss.label).not.toBe("Awaiting task");
  });

  it("gave up: Couldn't start, red, its Restart reads Try again, out of the bell", () => {
    const ss = deriveSessionState(
      inst({ activity: "offline", agent_start: start({ state: "gave_up", text: "Couldn't start: Windows drive not answering." }) })
    );
    expect([ss.state, ss.label, ss.tone, ss.inBell, ss.restartable]).toEqual(["offline", "Couldn't start", "broken", false, true]);
    expect(chipOf(ss)).toEqual({ key: "couldnt_start", label: "Couldn't start", tone: "failed" });
    expect(ss.restartLabel).toBe("Try again");
    expect(ss.hint).toContain("Try again starts it again");
    // A plain offline row keeps its Restart.
    expect(deriveSessionState(inst({ activity: "offline" })).restartLabel).toBeUndefined();
    // Another device's row: Restart follows the plain offline row's rule.
    const remote = deriveSessionState(inst({ activity: "offline", device: "mac", agent_start: start({ state: "gave_up" }) }));
    expect(remote.restartable).toBe(false);
  });

  it("without agent_start the row reads as before", () => {
    expect(deriveSessionState(inst({ activity: "offline" })).label).toBe("Agent closed");
  });

  it("the hint keeps the server's sentences, in order", () => {
    const hint = agentStartHint(start({ detail: "Means this." }));
    expect(hint.split("\n").slice(0, 2)).toEqual(["Couldn't start: Windows drive not answering. Trying again…", "Means this."]);
  });
});

describe("the launch gate's drive wait", () => {
  it("is a why of its own, with words everywhere, and never says memory", () => {
    expect(WAIT_WHYS).toContain("drive");
    expect(aboutMemory("drive")).toBe(false);
    expect(waitChip("drive")).toBe("Waiting for the drive");
    for (const words of [waitClears("drive"), holdHead("drive"), runWaitLine("drive"), gaugeOkWords("drive"), runWaitBadge("drive").title]) {
      expect(words).toBeTruthy();
      expect(words.toLowerCase()).not.toContain("memory");
    }
  });

  it("is read from the row's why, and from an older server's reason text", () => {
    expect(waitWhyOf({ why: "drive" })).toBe("drive");
    expect(whyFromReason("waiting: the Windows drive isn't answering inside WSL (/mnt/c/x)")).toBe("drive");
  });
});
