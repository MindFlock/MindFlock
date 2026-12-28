/** Judge 5 daily 4: three red toasts stayed, covering half a column, and
 * one push failure showed as two. One toast per failure; only the newest
 * is full size, the older ones fold into "2 more · see them", which opens
 * the bell, where each is a row with its button. */

import { describe, expect, it, vi } from "vitest";
import { createToastStore, moreLine } from "../components/ui/Toast";
import { showToast, toastInput } from "../lib/toastLook";
import { answerToastId } from "../lib/answerToast";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), instApi: vi.fn(), ApiError: class extends Error {} }));

describe("one failure, one toast; the older ones fold", () => {
  it("a new failure folds the older ones; they stay until dismissed and wait in the bell", () => {
    const store = createToastStore();
    const bell: string[] = [];
    store.onFold((t) => bell.push(t.title));
    showToast(toastInput("Couldn't push release-notes"), store);
    showToast(toastInput("Couldn't push api-auth"), store);
    showToast(toastInput("Couldn't move flaky-ci"), store);
    expect(store.shown().map((t) => t.title)).toEqual(["Couldn't move flaky-ci"]);
    expect(store.shown()[0].stays).toBe(true);
    expect(bell).toEqual(["Couldn't push release-notes", "Couldn't push api-auth"]);
    expect(moreLine(store.folded().length)).toBe("2 more · see them");
    // The bell opened: the line goes, the rows stay in the bell.
    store.clearFolded();
    expect(moreLine(store.folded().length)).toBe("");
  });

  it("a push failure is one toast: the ship failure and the answer's own line share its id", () => {
    const store = createToastStore();
    showToast(toastInput("Shipping failed on release-notes: no remote", { id: answerToastId("release-notes"), error: true }), store);
    showToast(toastInput("Committed and pushed. Not done: open the PR (no remote).", { id: answerToastId("release-notes") }), store);
    expect(store.shown()).toHaveLength(1);
    expect(store.shown()[0].title).toBe("Committed and pushed. Not done: open the PR (no remote).");
    expect(code("components/EventToasts.tsx")).toContain("error: true, id: answerToastId(env.session) }");
  });

  it("the stack ends in the line, which opens the bell; the bell lists the folded toasts", async () => {
    const stack = code("components/ui/Toast.tsx");
    expect(stack).toContain('className="ui-toast-more"');
    expect(stack).toContain('document.dispatchEvent(new CustomEvent("mf-open-bell"));');
    const bell = code("components/NotificationsBell.tsx");
    expect(bell).toContain("toastStore.onFold((t) => {");
    expect(bell).toContain("toastStore.clearFolded();");
    const { foldedToastRow } = await import("../components/NotificationsBell");
    const ran: string[] = [];
    const row = foldedToastRow(
      { id: "t1", title: "Couldn't move flaky-ci", message: "It's still here.", stays: true, action: { label: "Try again", onRun: () => ran.push("again") } },
      100
    );
    expect(row).toMatchObject({ name: "Notices", text: "Couldn't move flaky-ci — It's still here.", need: true });
    row.actions![0].run();
    expect(ran).toEqual(["again"]);
  });
});
