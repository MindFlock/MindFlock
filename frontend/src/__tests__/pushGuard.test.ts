/** Push and Open PR say what is true before and after (lib/pushGuard).
 *
 * A tester pushed a session with two untracked files: nothing was asked,
 * origin got the branch without them, and the header still read "pushing"
 * 80 s later. Open PR with no host failed only after its form was filled,
 * with a passing toast, and "opening PR" stood for minutes. */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { COMMIT_AND_PUSH, PUSH_COMMITTED_ONLY, prBlock, pushNoWord, pushWarning, pushedTail, PUSH_WAIT_MS } from "../lib/pushGuard";
import { clearStep, liveStep, markStep, stepInFlight, sweepSteps, takePushNoWord } from "../lib/stage";
import { pushFailedNote } from "../lib/onboarding";
import { code } from "./sourceText";

const dirty = (files: number) => ({ title: "flaky-ci", diff_stat: { files: 0, additions: 0, deletions: 0, uncommitted: { files, additions: 4, deletions: 0 } } }) as unknown as Partial<Instance>;

describe("Push with uncommitted work asks first", () => {
  it("says how many files would stay behind", () => {
    expect(pushWarning(dirty(2), "flaky-ci")).toEqual({
      title: "2 files aren't committed",
      detail: "flaky-ci: Push sends only what is committed. Those changes would stay behind on this computer.",
    });
    expect(pushWarning(dirty(1), "a")!.title).toBe("1 file isn't committed");
  });
  it("asks nothing when all is committed, or not known yet", () => {
    expect(pushWarning(dirty(0) && { diff_stat: { files: 3, additions: 9, deletions: 1, uncommitted: { files: 0, additions: 0, deletions: 0 } } } as never, "a")).toBeNull();
    expect(pushWarning({ title: "a" }, "a")).toBeNull();
    expect(pushWarning(undefined, "a")).toBeNull();
  });
  it("offers Commit and push, or the push of what is committed", () => {
    const act = code("lib/sessionActions.ts");
    expect(COMMIT_AND_PUSH).toBe("Commit and push");
    expect(PUSH_COMMITTED_ONLY).toBe("Push what is committed");
    expect(act).toContain("const warn = leaveUncommitted ? null : pushWarning(");
    expect(act).toContain('commitLaneHint.set(title, "push");');
    expect(act).toContain("run: () => void pushSession(title, force, overrideRedZones, true),");
    // The Commit dialog opens on "Commit & push" for that one use.
    const dlg = code("components/dialogs/CommitDialog.tsx");
    expect(dlg).toContain("const hint = target ? commitLaneHint.get(target) : undefined;");
    expect(dlg).toContain('setLane(hint || "leave");');
  });
  it("the Pushed line says what stayed", () => {
    expect(pushedTail(dirty(2))).toBe(". 2 uncommitted files stayed here");
    expect(pushedTail({})).toBe("");
  });
});

describe("\"pushing\" always ends", () => {
  it("on the server's word, whatever the stage reads", () => {
    const ev = code("components/EventToasts.tsx");
    const pushed = ev.slice(ev.indexOf('ev.subscribe("session.pushed"'));
    expect(pushed.slice(0, 400)).toContain("clearStep(env.session);");
    const failed = ev.slice(ev.indexOf('ev.subscribe("session.push_failed"'));
    expect(failed.slice(0, 300)).toContain("clearStep(env.session);");
  });
  it("and with a plain line when no word comes", () => {
    const now = Date.now();
    markStep("s-push", "push");
    expect(stepInFlight("s-push")).toBe("push");
    expect(liveStep({ title: "s-push", stage: "idle" } as never)?.label).toBe("pushing");
    sweepSteps(now + PUSH_WAIT_MS - 1000);
    expect(stepInFlight("s-push")).toBe("push");
    sweepSteps(now + PUSH_WAIT_MS + 1000);
    expect(stepInFlight("s-push")).toBeNull();
    expect(takePushNoWord()).toEqual(["s-push"]);
    expect(takePushNoWord()).toEqual([]);
    expect(pushNoWord("api")).toBe("No word on api's push. Look at its Shell tab for what git said, then press Push again.");
    clearStep("s-push");
  });
  it("a refused or lost push names where to look", () => {
    expect(pushFailedNote("api", { reason: "git", message: "! [rejected] HEAD -> fix (fetch first)", fix: "its Shell tab shows what git said" }).text).toBe(
      "Push failed on api: ! [rejected] HEAD -> fix (fetch first) — its Shell tab shows what git said"
    );
  });
});

describe("Open PR", () => {
  it("is refused before its form when there is no remote", () => {
    expect(prBlock({ has_origin: false }, "api")!.title).toBe("No remote to open a pull request on");
    expect(prBlock({ has_origin: true }, "api")).toBeNull();
    expect(prBlock(undefined, "api")).toBeNull();
    const act = code("lib/sessionActions.ts");
    const fn = act.slice(act.indexOf("export function makePrSession("));
    expect(fn.indexOf("prBlock(")).toBeLessThan(fn.indexOf('openDialogFor("make-pr", title)'));
  });
  it("\"opening PR\" ends when the server could not open it, with a card that stays", () => {
    const act = code("lib/sessionActions.ts");
    const fn = act.slice(act.indexOf("export async function submitMakePr("));
    const notOpened = fn.slice(fn.indexOf("if (r && r.ok === false) {"), fn.indexOf("} else {"));
    expect(notOpened).toContain("clearStep(title);");
    expect(notOpened).toContain('errorPop("Pull request not opened"');
    expect(notOpened).toContain('label: "Open Settings › Connections"');
    expect(notOpened).not.toContain("toast(msg, { duration: 9000 })");
  });
});
