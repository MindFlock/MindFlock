/** Failures never wear a success tick (judge 2: "No agent was idle and
 * unwatched…" showed a green check, so did "shipping halted on …"). A toast
 * that says something failed draws `st-failed`; one that says nothing
 * happened draws the muted open ring `st-idle`; one kept for later the
 * clock `st-waiting`. The plain check is for a toast that reports success.
 * (The toasts inside the fenced folders of wave 1.20 are listed for the
 * lead, not changed here.) */

import { describe, expect, it } from "vitest";
import { toastInput } from "../lib/toastLook";
import { sleptLine } from "../lib/memoryConfirm";
import { code } from "./sourceText";

describe("the sleep answer", () => {
  it("nothing put to sleep is a failure, whoever toasts it", () => {
    expect(toastInput(sleptLine({ slept: [], freed_mb: 0 })).icon).toBe("st-failed");
    expect(toastInput(sleptLine({ slept: [], freed_mb: 0, stays: { a: "open in a terminal" } })).icon).toBe("st-failed");
    expect(toastInput(sleptLine({ slept: ["a"], freed_mb: 300 })).icon).toBe("check");
  });
});

describe("a toast's kind follows what it says", () => {
  it("an option's icon reaches the toast", () => {
    expect(toastInput("Nothing to reopen", { icon: "st-idle" }).icon).toBe("st-idle");
    expect(toastInput("That line isn't in the diff on screen", { error: true }).icon).toBe("st-failed");
  });
  const calls: Array<[string, string]> = [
    ["components/EventToasts.tsx", '{ onClick: () => openSession(env.session), error: true, id: answerToastId(env.session) }'],
    ["components/EventToasts.tsx", "duration: 12000,\n          error: true,\n        });"],
    ["components/PeerSessionViewer.tsx", `toast(name + " isn't taking messages right now — it's in your log", { icon: "st-waiting" })`],
    ["components/flights/useSessionLine.tsx", `toast("That saved route isn't on this server any more", { error: true })`],
    ["components/diff/ReviewNotes.tsx", `toast("That line isn't in the diff on screen", { error: true })`],
    ["components/routes/RouteEditor.tsx", `toast(res.detail || "The route could not be saved.", { error: true })`],
    ["components/grid/QueueTab.tsx", `toast("No prompts found in the dropped file", { error: true })`],
    ["components/reports/ReportsPage.tsx", `toast("Nothing to export on this tab yet.", { icon: "st-idle" })`],
    ["state/store.ts", "already named “${alias}”`, { error: true })"],
    ["lib/renameSession.ts", "rename it to “${next}”`, { error: true })"],
    ["lib/sessionActions.ts", `toast("Nothing to reopen", { icon: "st-idle" })`],
    ["lib/keymap.ts", `toast("No focused session", { icon: "st-idle" })`],
    ["lib/paneHistory.ts", `toast("No history to copy", { icon: "st-idle" })`],
    ["lib/needsYou.ts", `toast("Nothing needs you right now", { icon: "st-idle" })`],
  ];
  it.each(calls)("%s gives its toast the right kind", (file, call) => {
    expect(code(file)).toContain(call);
  });
});
