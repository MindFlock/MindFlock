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
    expect(row).toMatchObject({ name: "Didn't work", text: "Couldn't move flaky-ci — It's still here.", need: true });
    row.actions![0].run();
    expect(ran).toEqual(["again"]);
  });

  it("a folded row is headed by its session or its kind, never all “Notices” (judge 7 daily 8)", async () => {
    const { foldedHeading, foldedToastRow } = await import("../components/NotificationsBell");
    const sessions = ["search-index", "docs-refresh", "worker-schema", "api-auth"];
    // The reviewer's rows: the session's name heads it, the news is the line.
    expect(foldedHeading({ title: "Carry on: run “Push”", message: "search-index", icon: "check" }, sessions)).toEqual({ name: "search-index", text: "Carry on: run “Push”" });
    expect(foldedHeading({ title: "All good", message: "docs-refresh" }, sessions)).toEqual({ name: "docs-refresh", text: "All good" });
    expect(foldedHeading({ title: "Postgres", message: "worker-schema" }, sessions)).toEqual({ name: "worker-schema", text: "Postgres" });
    expect(foldedHeading({ title: "api-auth: Question", message: "“Which port?”" }, sessions)).toEqual({ name: "api-auth", text: "Question — “Which port?”" });
    // A gone session's name is just words.
    expect(foldedHeading({ title: "All good", message: "old-thing", icon: "check" }, sessions).name).toBe("Done");
    // Its kind.
    expect(foldedHeading({ title: "Route carrying on", icon: "check" }, sessions)).toEqual({ name: "Routes", text: "Route carrying on" });
    expect(foldedHeading({ title: "A session needs you", message: "Want a nudge?", icon: "bell" }, sessions).name).toBe("Notifications");
    expect(foldedHeading({ title: "There is no diff to open for this one", icon: "st-idle" }, sessions).name).toBe("Note");
    expect(foldedToastRow({ id: "t2", title: "All good", message: "docs-refresh" }, 1, sessions).name).toBe("docs-refresh");
    expect(code("components/NotificationsBell.tsx")).not.toContain('name: "Notices"');
  });
});

describe("an answer's one toast, for every ship, never under N more (update 5)", () => {
  const id = answerToastId("docs-refresh");

  it("the answer's id is the one ui/Toast keeps in place", async () => {
    const { isAnswerToast } = await import("../components/ui/Toast");
    expect(isAnswerToast(id)).toBe(true);
    expect(isAnswerToast("ev:docs-refresh|pushed")).toBe(false);
    expect(isAnswerToast(undefined)).toBe(false);
  });

  it("with the corner card up it still shows, and its steps update it", () => {
    const store = createToastStore();
    showToast(toastInput("Marked reviewed. Committing, pushing and opening a PR into main", { id }), store, true);
    expect(store.shown().map((t) => t.id)).toEqual([id]);
    expect(store.folded()).toEqual([]);
    showToast(toastInput("PR opened for docs-refresh", { id }), store, true);
    expect(store.shown().map((t) => t.title)).toEqual(["PR opened for docs-refresh"]);
    expect(store.folded()).toEqual([]);
  });

  it("a report never pushes it off; it goes to the bell itself", () => {
    const store = createToastStore();
    showToast(toastInput("Looks great: commit, push, open PR", { id }), store, false);
    showToast(toastInput("Saved the note"), store, false);
    expect(store.shown().map((t) => t.id)).toEqual([id]);
    expect(store.folded().map((t) => t.title)).toEqual(["Saved the note"]);
  });

  it("its next step after its first words went to the bell is one notice, not two", () => {
    const store = createToastStore();
    showToast(toastInput("Marked reviewed. Committing, pushing and opening a PR into main", { id }), store, false);
    store.fold(id, "expired");
    expect(moreLine(store.folded().length)).toBe("1 more · see them");
    showToast(toastInput("PR opened for docs-refresh", { id }), store, false);
    expect(store.shown().map((t) => t.title)).toEqual(["PR opened for docs-refresh"]);
    expect(store.folded()).toEqual([]);
    expect(moreLine(store.folded().length)).toBe("");
  });

  it("the second and third ships each keep their own one toast", () => {
    const store = createToastStore();
    for (const s of ["csv-polish", "release-notes", "docs-refresh"]) {
      const sid = answerToastId(s);
      // The press (the deck's toast says press), then its reply.
      showToast(toastInput("Looks great: commit, push, open PR", { id: sid, press: true }), store, true);
      showToast(toastInput("Marked reviewed. Committing, pushing and opening a PR into main", { id: sid }), store, true);
      showToast(toastInput("PR opened for " + s, { id: sid }), store, true);
      expect(store.shown().filter((t) => t.id === sid)).toHaveLength(1);
      expect(store.shown().filter((t) => t.title.includes(s) || t.title.startsWith("Marked"))).toHaveLength(1);
    }
  });

  it("its place waiting in the corner does not send it to the bell", () => {
    expect(code("components/ui/Toast.tsx")).toContain("if (onScreen || item.action || isAnswerToast(item.id) || !fold.current) return;");
  });
});
