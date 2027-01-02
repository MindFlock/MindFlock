/**
 * T-144 · Moving a session to another computer (SPEC §13.1.1, §5.2, OD-66):
 * the Move to › rows (room, or why a computer can't take it; what is set
 * up there first; what stops here), the row's line 2 while a move waits,
 * runs or fails ("To mac-mini at its next pause · Cancel"), the move held
 * in this window until the session's pause, Bring back, the receipt (which
 * says "the conversation" only when the server marked it so), the drop
 * lines while a row is dragged, the group ⋯ and the tile chip's menu.
 * No dialog. One toast per move, at the click, with Cancel (judge 2, D5:
 * a move gave five seconds of nothing where it was clicked).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: apiMock,
}));
const toastMock = vi.hoisted(() => vi.fn());
vi.mock("../lib/toast", () => ({ toast: toastMock, retractToast: vi.fn(), looksLikeError: () => false, setToastSink: vi.fn() }));

import { ApiError } from "../api/client";
import type { Instance, MoveWait } from "../api/types";
import { OLDER_MOVE_NOTE, otherComputers, type OtherComputer } from "../components/bars/items/memory/thisComputerModel";
import type { PlacementDecision } from "../lib/placement";
import { queryClient } from "../state/queries";
import { toastStore } from "../components/ui/Toast";
import {
  MOVE_TO,
  BRING_BACK,
  MoveRowLine,
  atPause,
  cancelMove,
  carriesConversation,
  hardReason,
  lineFor,
  moveLineWords,
  moveManyEntries,
  moveOf,
  moveTargets,
  moveToEntries,
  movedLine,
  requestMove,
  setNeverMove,
  shortError,
  staysHereNote,
  useMoves,
  offersBringBackAgain,
  type MoveLine,
  type MoveTarget,
} from "../components/devices/MoveToMenu";
import { draggedSession, dropMarks, dropTitles, idleHere, sessionsMenuEntries, sleepableHere } from "../components/sidebar/DeviceGroups";
import { deviceChipEntries } from "../components/grid/DeviceChip";
import { arrangeMenu, MenuRowContent, menuItemName, menuRowClass, type MenuItem } from "../components/ui/Menu";
import MOVE_SRC from "../components/devices/MoveToMenu.tsx?raw";
import GROUPS_SRC from "../components/sidebar/DeviceGroups.tsx?raw";
import APP_SRC from "../App.tsx?raw";
import POPOUT_SRC from "../popout/PopoutApp.tsx?raw";
import SIDEBAR_SRC from "../components/sidebar/Sidebar.tsx?raw";
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";
import BULK_SRC from "../components/sidebar/SelectionBar.tsx?raw";

const computer = (key: string, over: Partial<OtherComputer> = {}): OtherComputer => ({
  key,
  name: key,
  connected: true,
  word: "fine",
  free: "9.8 GB free",
  takes: true,
  alwaysOn: false,
  report: null,
  ...over,
});

const decision = (cands: Array<{ device: string; excluded?: string; always_on?: boolean }>): PlacementDecision => ({
  device: "",
  here: true,
  label: "",
  reason: "",
  why: "",
  blocked: false,
  candidates: cands.map((c) => ({ label: c.device, here: false, eligible: !c.excluded, excluded: c.excluded || "", score: null, ...c })),
});

const inst = (o: Partial<Instance> = {}) =>
  ({ title: "api-auth", status: "ready", branch: "feat/password-reset", path: "/w/acme-api/api-auth", git_repo: true, program: "claude", ...o }) as Instance;

describe("a computer's reason, as a Move to row says it", () => {
  it("greys with the spec's words; allows what a hand move may do", () => {
    expect(hardReason("codex is not signed in there")).toEqual({ why: "Codex isn't signed in there", note: "" });
    expect(hardReason("claude is not installed there").why).toBe("Claude Code isn't installed there");
    expect(hardReason("is offline or not answering").why).toBe("not connected");
    expect(hardReason("runs an older MindFlock without capability reports").why).toBe("runs an older MindFlock");
    // A hand move is not an automatic placement, and a project that isn't
    // there is copied over first: neither greys the row.
    expect(hardReason("takes no automatic placements")).toEqual({ why: "", note: "" });
    expect(hardReason("has no checkout of acme-api")).toEqual({ why: "", note: "acme-api isn't there yet · it is copied over first" });
    expect(hardReason("")).toEqual({ why: "", note: "" });
  });
});

describe("Move to › rows", () => {
  it("lists every other computer with its room, greyed with the reason when it can't take this session", () => {
    const rows = moveTargets({
      computers: [
        computer("mac-mini", { alwaysOn: true }),
        computer("work-pc"),
        computer("old-laptop", { connected: false }),
        computer("air", { report: { power: { battery: true, on_battery: true, percent: 40 }, headroom: {} } as never }),
        computer("full", { report: { headroom: { room_for: 0 } } as never }),
      ],
      decision: decision([{ device: "work-pc", excluded: "codex is not signed in there" }, { device: "mac-mini", excluded: "has no checkout of acme-api" }]),
    });
    const by = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect(by["mac-mini"]).toEqual({ key: "mac-mini", name: "mac-mini", room: "9.8 GB free · always on", why: "", note: "acme-api isn't there yet · it is copied over first" });
    expect(by["work-pc"].why).toBe("Codex isn't signed in there");
    expect(by["old-laptop"]).toMatchObject({ why: "not connected", room: "" });
    expect(by["air"].why).toBe("on battery");
    expect(by["full"].why).toBe("no room");
  });

  it("says why a computer has no room when it says so (u10: the reason sat in GET /api/launch-gate)", () => {
    const words = "one more agent needs about 2 GB; 6 GB is free, but 5 GB is held back: 3 GB kept free for the system, 2 GB for agents still starting";
    const rows = moveTargets({
      computers: [
        computer("full", { report: { headroom: { room_for: 0, room_words: words } } as never }),
        computer("older", { report: { headroom: { room_for: 0, room_words: "  " } } as never }),
      ],
      decision: decision([]),
    });
    const by = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect(by["full"].why).toBe("no room: " + words);
    expect(by["older"].why).toBe("no room");
  });

  it("says before the click what an older MindFlock there can't carry", () => {
    const rows = moveTargets({
      computers: [computer("mac-mini", { moveNote: OLDER_MOVE_NOTE }), computer("work-pc")],
      decision: decision([{ device: "mac-mini", excluded: "has no checkout of acme-api" }]),
    });
    const by = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect(by["mac-mini"]).toMatchObject({ why: "", note: "acme-api isn't there yet · it is copied over first · older MindFlock · the conversation goes as a summary" });
    expect(by["work-pc"].note).toBe("");
    expect(otherComputers(null, null, { devices: [{ device: "mac-mini", connected: true, has_token: true, move_note: "mac-mini runs an older MindFlock" }] } as never).find((c) => c.key === "mac-mini")?.moveNote).toBe(OLDER_MOVE_NOTE);
  });

  it("leaves out the computer the session is on", () => {
    expect(moveTargets({ computers: [computer("mac-mini"), computer("work-pc")], on: "mac-mini" }).map((t) => t.key)).toEqual(["work-pc"]);
  });

  it("says first what does not travel: a port it serves", () => {
    expect(staysHereNote(inst({ listening: [{ port: 5173, loopback: true, proc: "node" }] }))).toBe(
      "Its dev server on :5173 stops here. Start it again there."
    );
    expect(staysHereNote(inst())).toBe("");
  });

  const t = (key: string, why = "", note = ""): MoveTarget => ({ key, name: key, room: "9.8 GB free", why, note });
  const handlers = { onMove: vi.fn(), onCancel: vi.fn(), onBringBack: vi.fn() };

  it("draws the note, the computers (greyed with the reason) and Add a computer…", () => {
    const es = moveToEntries({
      inst: inst({ listening: [{ port: 5173, loopback: true, proc: "node" }] }),
      targets: [t("mac-mini", "", "acme-api isn't there yet · it is copied over first"), t("work-pc", "Codex isn't signed in there")],
      here: "studio-laptop",
      ...handlers,
    });
    expect(es[0]).toEqual({ kind: "group", label: "Its dev server on :5173 stops here. Start it again there.", wrap: true });
    const items = es.filter((e): e is MenuItem => e.kind !== "group");
    expect(items.map((i) => i.label)).toEqual(["mac-mini", "work-pc", "Add a computer…"]);
    expect(items[0]).toMatchObject({ detail: "9.8 GB free", sub: "acme-api isn't there yet · it is copied over first", disabled: undefined });
    expect(items[1].disabled).toBe("Codex isn't signed in there");
    items[0].onSelect!();
    expect(handlers.onMove).toHaveBeenCalledWith(expect.objectContaining({ key: "mac-mini" }));
    // No pin row: the server has no per-session pin yet (said in the report).
    expect(items.some((i) => /Never move/.test(i.label))).toBe(false);
  });

  it("leads with Cancel the move while one waits, and checks the computer it waits for", () => {
    const line: MoveLine = { title: "api-auth", device: "mac-mini", label: "mac-mini", stage: "waiting", at: 1 };
    const es = moveToEntries({ inst: inst(), targets: [t("mac-mini")], line, here: "studio-laptop", ...handlers });
    const items = es.filter((e): e is MenuItem => e.kind !== "group");
    expect(items[0].label).toBe("Cancel the move");
    expect(items[1]).toMatchObject({ label: "mac-mini", checked: true, detail: "at its next pause" });
  });

  it("a session that lives elsewhere leads with Bring back to this computer", () => {
    const remote = inst({ title: "mac-mini::api-auth", device: "mac-mini" });
    const yes = moveToEntries({ inst: remote, targets: [], here: "studio-laptop", canBringBack: true, ...handlers });
    const first = yes[0] as MenuItem;
    expect(first.label).toBe(BRING_BACK + " to studio-laptop");
    expect(first.disabled).toBeUndefined();
    const no = moveToEntries({ inst: remote, targets: [], here: "studio-laptop", canBringBack: false, ...handlers });
    expect((no[0] as MenuItem).disabled).toBe("move it from mac-mini");
  });

  it("with no other computer: one greyed line, then Add a computer…", () => {
    const items = moveToEntries({ inst: inst(), targets: [], here: "h", ...handlers }).filter((e): e is MenuItem => e.kind !== "group");
    expect(items.map((i) => [i.label, i.disabled])).toEqual([
      ["No other computer yet", "add one first"],
      ["Add a computer…", undefined],
    ]);
  });

  it("Move to's word is the words table's, without the menu's ›", () => {
    expect(MOVE_TO).toBe("Move to");
    expect(BRING_BACK).toBe("Bring back");
  });
});

describe("the row's line 2 while it moves", () => {
  const base: MoveLine = { title: "api-auth", device: "mac-mini", label: "mac-mini", stage: "waiting", at: 1 };
  it("waits for its pause, with Cancel; the tooltip has the whole sentence", () => {
    expect(moveLineWords(base)).toEqual({
      text: "To mac-mini at its next pause",
      title: "Moves to mac-mini at its next pause. It finishes its turn first so nothing is lost.",
      cancel: true,
      anyway: false,
    });
  });
  it("then Moving to mac-mini…, with Cancel only while the server says the session here can still be kept", () => {
    expect(moveLineWords({ ...base, stage: "moving" })).toMatchObject({ text: "Moving to mac-mini…", cancel: false });
    expect(moveLineWords({ ...base, stage: "moving", server: true, cancel: true })).toMatchObject({ cancel: true });
    const late = moveLineWords({
      ...base,
      stage: "moving",
      server: true,
      cancel: false,
      cancelWhy: "It is closing here and starting on mac-mini: too late to cancel.",
    })!;
    expect(late.cancel).toBe(false);
    expect(late.title).toContain("too late to cancel");
  });
  it("the tooltip says why it still waits", () => {
    expect(moveLineWords({ ...base, held: "it is mid-turn" })!.title).toBe(
      "Moves to mac-mini at its next pause. It finishes its turn first so nothing is lost. Waiting now: it is mid-turn."
    );
  });
  it("a failure says why and that it stayed", () => {
    expect(moveLineWords({ ...base, stage: "failed", error: "it went offline" })!.text).toBe("Couldn't move to mac-mini: it went offline. Still here.");
    expect(moveLineWords({ ...base, stage: "failed", back: true, from: "mac-mini", error: "no answer" })!.text).toBe(
      "Couldn't bring it back: no answer. Still on mac-mini."
    );
  });
  it("a failure is said in words, never a status number, and names the computer once", () => {
    const w = moveLineWords({ ...base, stage: "failed", error: "mac-mini refused the transfer (HTTP 501)" })!;
    expect(w.text).toBe("Couldn't move to mac-mini: it refused the transfer. Still here.");
    expect(w.title).not.toMatch(/HTTP|501/);
    expect(moveLineWords({ ...base, stage: "failed", error: "HTTP 502" })!.text).toBe("Couldn't move to mac-mini: it could not be reached. Still here.");
  });
  it("what the server couldn't check is asked on the line, with Move anyway and Cancel", () => {
    expect(moveLineWords({ ...base, stage: "failed", ask: "Couldn't check its prompt box. Move it anyway?" })).toMatchObject({
      anyway: true,
      cancel: true,
    });
  });
  it("draws as the row's lineage line with its link buttons", () => {
    const html = renderToStaticMarkup(createElement(MoveRowLine, { line: base }));
    expect(html).toContain('class="lineage closing-line move-line"');
    expect(html).toContain("To mac-mini at its next pause");
    expect(html).toContain(">Cancel</button>");
  });
  it("the server's reason loses the session's own name", () => {
    expect(shortError("api-auth can't move now: it is mid-turn — try again when it is idle", "api-auth")).toBe("it is mid-turn");
    expect(shortError("", "x")).toBe("it could not be reached");
    expect(shortError("mac-mini refused the transfer (HTTP 501)", "flaky-ci", "mac-mini")).toBe("it refused the transfer (HTTP 501)");
  });
});

describe("the server keeps the move; the row carries its line", () => {
  const set = (rows: Partial<Instance>[]) => queryClient.setQueryData(["instances"], rows.map((r) => inst(r)));
  const wait = (o: Partial<MoveWait> = {}): MoveWait => ({ device: "mac-mini", label: "mac-mini", stage: "waiting", at: 1, cancel: true, ...o });
  beforeEach(() => {
    apiMock.mockReset();
    toastMock.mockReset();
    useMoves.setState({ lines: {} });
  });
  afterEach(() => {
    useMoves.setState({ lines: {} });
    queryClient.removeQueries({ queryKey: ["instances"] });
  });

  it("Move to asks the server to keep it, even for a working session; one toast at the click, with Cancel", async () => {
    set([{ activity: "working" }]);
    apiMock.mockImplementation((path: string) =>
      path.endsWith("/move-to") ? Promise.resolve({ move: { pinned: false, wait: wait() } }) : Promise.resolve([])
    );
    requestMove("api-auth", "mac-mini", "mac-mini");
    // At once, before the server answers: the line, and the toast that says it.
    expect(useMoves.getState().lines["api-auth"].stage).toBe("waiting");
    const said = toastStore.shown().filter((t) => t.id === "move-failed:api-auth");
    expect(said).toHaveLength(1);
    expect(said[0].title).toBe("api-auth moves to mac-mini");
    expect(said[0].message).toBe("At its next pause, with its branch and changes.");
    expect(said[0].action?.label).toBe("Cancel");
    await vi.waitFor(() =>
      expect(apiMock).toHaveBeenCalledWith("/api/instances/api-auth/move-to", { json: { device: "mac-mini", label: "mac-mini" } })
    );
    await vi.waitFor(() => expect(queryClient.getQueryData<Instance[]>(["instances"])![0].move?.wait?.device).toBe("mac-mini"));
    const row = () => queryClient.getQueryData<Instance[]>(["instances"])![0];
    expect(lineFor(row(), useMoves.getState().lines["api-auth"])).toMatchObject({ server: true, stage: "waiting" });
    // A re-read that does not carry the move yet (the server republishes its
    // row seconds later) still shows the line, never nothing (judge 2, D5).
    queryClient.setQueryData<Instance[]>(["instances"], (old) => old!.map((r) => ({ ...r, move: null })));
    expect(lineFor(row(), useMoves.getState().lines["api-auth"])).toMatchObject({ stage: "waiting", label: "mac-mini" });
    expect(apiMock.mock.calls.filter(([p]) => p === "/api/instances").length).toBe(0); // no re-read raced the answer
    expect(toastMock).not.toHaveBeenCalled();
    expect(apiMock.mock.calls.some(([p]) => String(p).endsWith("/handoff"))).toBe(false);
  });

  it("the line is the row's, so every window shows the same; a closed window loses nothing", () => {
    const row = inst({ move: { pinned: false, wait: wait({ held: "it is mid-turn" }) } });
    expect(lineFor(row, null)).toMatchObject({ stage: "waiting", label: "mac-mini", server: true, held: "it is mid-turn" });
    expect(lineFor(inst(), null)).toBeNull();
    // A request just sent shows until the row carries it, for a moment only.
    const sent: MoveLine = { title: "api-auth", device: "mac-mini", label: "mac-mini", stage: "waiting", at: 1000 };
    expect(lineFor(inst(), sent, 2000)).toBe(sent);
    expect(lineFor(inst(), sent, 1000 + 60_000)).toBeNull();
    // A Bring back under way is this window's own.
    const back: MoveLine = { ...sent, stage: "moving", back: true };
    expect(lineFor(row, back)).toBe(back);
  });

  it("Cancel answers at once: the row's line goes before the server answers, then the server's word stands", async () => {
    set([{ move: { pinned: false, wait: wait() } }]);
    let answer: (v: unknown) => void = () => {};
    apiMock.mockReturnValue(new Promise((res) => (answer = res)));
    cancelMove("api-auth");
    const row = () => queryClient.getQueryData<Instance[]>(["instances"])![0];
    expect(lineFor(row(), useMoves.getState().lines["api-auth"])).toBeNull();
    // A re-read that still carries the cancelled move draws nothing either…
    queryClient.setQueryData<Instance[]>(["instances"], (old) => old!.map((r) => ({ ...r, move: { pinned: false, wait: wait() } })));
    expect(lineFor(row(), useMoves.getState().lines["api-auth"])).toBeNull();
    // …but a newer move does.
    queryClient.setQueryData<Instance[]>(["instances"], (old) => old!.map((r) => ({ ...r, move: { pinned: false, wait: wait({ at: 9e9 }) } })));
    expect(lineFor(row(), useMoves.getState().lines["api-auth"])).not.toBeNull();
    queryClient.setQueryData<Instance[]>(["instances"], (old) => old!.map((r) => ({ ...r, move: { pinned: false, wait: wait() } })));
    expect(toastStore.shown().find((t) => t.id === "move-failed:api-auth")?.title).toBe("api-auth stays here");
    answer({ move: null });
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("/api/instances/api-auth/move-to/cancel", { method: "POST" }));
    await vi.waitFor(() => expect(queryClient.getQueryData<Instance[]>(["instances"])![0].move).toBeNull());
  });

  it("Cancel while the request is on its way: nothing comes back, and the cancel follows the request", async () => {
    set([{}]);
    const order: string[] = [];
    let moved: (v: unknown) => void = () => {};
    apiMock.mockImplementation((path: string) => {
      order.push(path);
      if (path.endsWith("/move-to")) return new Promise((res) => (moved = res));
      return Promise.resolve({ move: null });
    });
    requestMove("api-auth", "mac-mini", "mac-mini");
    cancelMove("api-auth");
    const shown = () => lineFor(queryClient.getQueryData<Instance[]>(["instances"])![0], useMoves.getState().lines["api-auth"]);
    expect(shown()).toBeNull();
    expect(order).toEqual(["/api/instances/api-auth/move-to"]); // not sent ahead of the request
    // The server's live update brings the move before its answer does: still no line.
    queryClient.setQueryData<Instance[]>(["instances"], (old) => old!.map((r) => ({ ...r, move: { pinned: false, wait: wait() } })));
    expect(shown()).toBeNull();
    moved({ move: { pinned: false, wait: wait() } });
    await vi.waitFor(() => expect(order).toEqual(["/api/instances/api-auth/move-to", "/api/instances/api-auth/move-to/cancel"]));
    // The cancel landed; a stale row (republished late) still shows nothing.
    await vi.waitFor(() => expect(queryClient.getQueryData<Instance[]>(["instances"])![0].move).toBeNull());
    queryClient.setQueryData<Instance[]>(["instances"], (old) => old!.map((r) => ({ ...r, move: { pinned: false, wait: wait() } })));
    expect(shown()).toBeNull();
    // A move asked for again shows at once.
    let again: (v: unknown) => void = () => {};
    apiMock.mockImplementation(() => new Promise((res) => (again = res)));
    requestMove("api-auth", "mac-mini", "mac-mini");
    expect(shown()).not.toBeNull();
    again({ move: { pinned: false, wait: wait({ at: 9e9 }) } });
    await vi.waitFor(() => expect(queryClient.getQueryData<Instance[]>(["instances"])![0].move?.wait?.at).toBe(9e9));
    useMoves.setState({ lines: {} });
  });

  it("a cancel the server refuses puts the line back and says so", async () => {
    set([{ move: { pinned: false, wait: wait() } }]);
    apiMock.mockRejectedValue(new ApiError(409, "too late to cancel", { error: "too late to cancel" }));
    cancelMove("api-auth");
    await vi.waitFor(() => expect(lineFor(queryClient.getQueryData<Instance[]>(["instances"])![0], null)).not.toBeNull());
    const t = toastStore.shown().find((x) => x.id === "move-failed:api-auth");
    expect(t?.title).toBe("Couldn't stop the move of api-auth");
    expect(t?.icon).toBe("st-failed");
  });

  it("a request the server refuses stays on the line in its words", async () => {
    apiMock.mockRejectedValue(new ApiError(409, "x", { code: "pinned", error: "api-auth stays on this computer: you pinned it. Unpin it first" }));
    requestMove("api-auth", "mac-mini", "mac-mini");
    await vi.waitFor(() => expect(useMoves.getState().lines["api-auth"].stage).toBe("failed"));
    expect(moveLineWords(useMoves.getState().lines["api-auth"])!.text).toBe(
      "Couldn't move to mac-mini: stays on this computer: you pinned it. Unpin it first. Still here."
    );
  });

  it("Never move this one goes to the server", async () => {
    set([{}]);
    apiMock.mockResolvedValue({ move: { pinned: true, wait: null } });
    setNeverMove("api-auth", true);
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalledWith("/api/instances/api-auth/never-move", { json: { pinned: true } }));
    await vi.waitFor(() => expect(queryClient.getQueryData<Instance[]>(["instances"])![0].move?.pinned).toBe(true));
  });

  it("another computer's session is never asked to move from here", () => {
    requestMove("mac-mini::api-auth", "work-pc", "work-pc");
    expect(useMoves.getState().lines["mac-mini::api-auth"]).toBeUndefined();
    expect(apiMock).not.toHaveBeenCalled();
  });

  it("a session at a pause is told apart from a busy one", () => {
    expect(atPause(inst({ activity: "working" }))).toBe(false);
    expect(atPause(inst({ activity: "idle" }))).toBe(true);
  });
});

describe("Never move this one, in Move to ›", () => {
  const targets: MoveTarget[] = [{ key: "mac-mini", name: "mac-mini", room: "9.8 GB free", why: "", note: "" }];
  const h = { onMove: vi.fn(), onCancel: vi.fn(), onBringBack: vi.fn(), onPin: vi.fn() };
  const items = (es: ReturnType<typeof moveToEntries>) => es.filter((e): e is MenuItem => e.kind !== "group");
  it("a toggle row at the foot, before Add a computer…", () => {
    const es = items(moveToEntries({ inst: inst(), targets, here: "studio-laptop", ...h }));
    expect(es.map((e) => e.label)).toEqual(["mac-mini", "Never move this one", "Add a computer…"]);
    expect(es[1]).toMatchObject({ checked: false, icon: "pin" });
    es[1].onSelect!();
    expect(h.onPin).toHaveBeenCalledWith(true);
  });
  it("pinned: says Stays on this computer, greys the computers and offers to unpin", () => {
    h.onPin.mockReset();
    const es = moveToEntries({ inst: inst({ move: { pinned: true, wait: null } }), targets, here: "studio-laptop", ...h });
    expect(es[0]).toEqual({ kind: "group", label: "Stays on this computer · you pinned it", wrap: true });
    const rows = items(es);
    expect(rows[0]).toMatchObject({ label: "mac-mini", disabled: "unpin it first" });
    expect(rows[1]).toMatchObject({ label: "Never move this one", checked: true });
    rows[1].onSelect!();
    expect(h.onPin).toHaveBeenCalledWith(false);
  });
  it("under way: Cancel while it can still be kept here, greyed once it is too late", () => {
    const moving = (cancel: boolean): MoveLine => ({
      title: "api-auth",
      device: "mac-mini",
      label: "mac-mini",
      stage: "moving",
      at: 1,
      server: true,
      cancel,
      cancelWhy: cancel ? undefined : "too late",
    });
    const can = items(moveToEntries({ inst: inst(), targets, here: "x", line: moving(true), ...h }))[0];
    expect(can.id).toBe("move-cancel");
    expect(can.disabled).toBeUndefined();
    expect(can.onSelect).toBe(h.onCancel);
    expect(items(moveToEntries({ inst: inst(), targets, here: "x", line: moving(false), ...h }))[0]).toMatchObject({
      id: "move-cancel",
      disabled: "too late: it is closing here",
    });
  });
  it("several at once leave a pinned session out", () => {
    queryClient.setQueryData(["instances"], [inst({ move: { pinned: true, wait: null } })]);
    expect(items(moveManyEntries(["api-auth"]))[0]).toMatchObject({ label: "Nothing here to move", disabled: "you pinned it here" });
    queryClient.removeQueries({ queryKey: ["instances"] });
  });
  it("several at once leave out one in a shared folder (the server refuses it)", () => {
    queryClient.setQueryData(["instances"], [inst({ peer_share: true } as never)]);
    expect(items(moveManyEntries(["api-auth"]))[0]).toMatchObject({ label: "Nothing here to move", disabled: "it is in a shared folder" });
    queryClient.removeQueries({ queryKey: ["instances"] });
  });
});

describe("Bring back and the receipt", () => {
  const rec = { id: "m1", title: "api-auth", device: "mac-mini", state: "done", remote_title: "api-auth", namespaced: "mac-mini::api-auth", changed: ["a", "b", "c"] };
  it("finds the move that put a remote row there", () => {
    expect(moveOf(inst({ title: "mac-mini::api-auth", device: "mac-mini" }), [rec])?.id).toBe("m1");
    expect(moveOf(inst({ title: "mac-mini::other", device: "mac-mini" }), [rec])).toBeNull();
    expect(moveOf(inst(), [rec])).toBeNull();
    expect(moveOf(inst({ title: "mac-mini::api-auth", device: "mac-mini" }), [{ ...rec, state: "rolled_back" }])).toBeNull();
  });
  it("says the conversation only when the server marked it so (T-103)", () => {
    expect(movedLine(rec, "mac-mini", "feat/password-reset")).toBe(
      "Moved to mac-mini with feat/password-reset, 3 uncommitted files and a brief of where it stood."
    );
    expect(movedLine({ ...rec, conversation: "continued" }, "mac-mini", "feat/password-reset")).toBe(
      "Moved to mac-mini with feat/password-reset, 3 uncommitted files and the conversation."
    );
    expect(movedLine({ ...rec, conversation: "summary" }, "mac-mini", "feat/x")).toBe(
      "Moved to mac-mini with feat/x, 3 uncommitted files and a summary of the conversation."
    );
    expect(movedLine({ ...rec, changed: ["a"], auto: true }, "mac-mini")).toBe("Moved to mac-mini to free memory with 1 uncommitted file and a brief of where it stood.");
    expect(carriesConversation(rec)).toBe(false);
    expect(carriesConversation({ ...rec, conversation: "continued" })).toBe(true);
  });
});

describe("dragging a row onto a computer", () => {
  it("each computer is a drop line: its room, or why it can't take this one", () => {
    const m = dropMarks([
      { key: "mac-mini", name: "mac-mini", room: "9.8 GB free", why: "", note: "" },
      { key: "work-pc", name: "work-pc", room: "", why: "Codex isn't signed in there", note: "" },
    ]);
    expect(m.get("mac-mini")).toEqual({ can: true, info: "9.8 GB free" });
    expect(m.get("work-pc")).toEqual({ can: false, info: "Codex isn't signed in there" });
  });
  it("a selection moves with the row dragged; windows and other computers' rows don't", () => {
    expect(dropTitles("a", new Set(["b", "a", "mac::c"]))).toEqual(["a", "b"]);
    expect(dropTitles("a", new Set(["b"]))).toEqual(["a"]);
    expect(draggedSession("\u0000assistant")).toBe("");
    expect(draggedSession("mac::x")).toBe("");
    expect(draggedSession("api-auth")).toBe("api-auth");
  });
  it("a drop on a greyed line does nothing; the sidebar draws every computer while a row is dragged", () => {
    expect(GROUPS_SRC).toContain("if (!mark.can) return;");
    expect(SIDEBAR_SRC).toContain("const drag = useDropMarks(dragging, allRows);");
    expect(SIDEBAR_SRC).toContain("<DropLines");
    expect(SIDEBAR_SRC).toContain("drop={drag.marks.get(dkey) ?? null}");
  });
});

describe("a computer's group ⋯", () => {
  it("Move idle sessions to › and Sleep idle sessions, greyed when none is idle", () => {
    const es = sessionsMenuEntries(["a", "b"], true) as MenuItem[];
    expect(es.map((e) => e.label)).toEqual(["Move idle sessions to", "Sleep idle sessions"]);
    expect(es[0].submenu).toBeDefined();
    const none = sessionsMenuEntries([], true) as MenuItem[];
    expect(none.every((e) => e.disabled === "none is idle")).toBe(true);
    expect((sessionsMenuEntries(["a"], false) as MenuItem[]).map((e) => e.label)).toEqual(["Sleep idle sessions"]);
  });
  it("Sleep idle sessions leaves out the ones already asleep", () => {
    // The T-124 sweep pressed it with an asleep session among the idle: its
    // sleep came back 409 and the count (5) promised one more than it slept.
    const asleep = inst({ title: "z", activity: "idle", sleeping: { since: 1, reason: "idle", freed_mb: 0 } });
    const rows = [inst({ title: "a", activity: "idle" }), asleep];
    expect(idleHere(rows)).toEqual(["a", "z"]);
    expect(sleepableHere(rows)).toEqual(["a"]);
    const es = sessionsMenuEntries(idleHere(rows), true, sleepableHere(rows)) as MenuItem[];
    expect(es[1].detail).toBe("1");
    const all = sessionsMenuEntries(["z"], false, []) as MenuItem[];
    expect(all[0].disabled).toBe("they are asleep already");
  });
  it("idle means this computer's own idle sessions", () => {
    expect(idleHere([inst({ title: "a", activity: "idle" }), inst({ title: "b", activity: "working" }), inst({ title: "m::c", device: "m", activity: "idle" })])).toEqual(["a"]);
  });
  it("several at once: other computers' sessions are not moved from here", () => {
    expect((moveManyEntries(["m::a"])[0] as MenuItem).disabled).toBe("they run on other computers");
  });
});

describe("the tile's device chip", () => {
  const h = { onCancel: vi.fn(), onBringBack: vi.fn() };
  it("a session elsewhere: Bring back to this computer", () => {
    const es = deviceChipEntries({ inst: inst({ title: "mac-mini::api-auth", device: "mac-mini" }), here: "studio-laptop", canBringBack: true, ...h });
    expect((es[0] as MenuItem).label).toBe("Bring back to studio-laptop");
  });
  it("a pinned session here: Stays on this computer, then Move to › (whose foot unpins)", () => {
    const es = deviceChipEntries({ inst: inst({ move: { pinned: true, wait: null } }), here: "studio-laptop", canBringBack: false, moveTo: [], ...h });
    expect(es[0]).toEqual({ kind: "group", label: "Stays on this computer · you pinned it" });
    expect(es.filter((e): e is MenuItem => e.kind !== "group").map((e) => e.label)).toEqual(["Move to"]);
  });
  it("a pending move: what is happening, Cancel the move, then Move to ›", () => {
    const es = deviceChipEntries({
      inst: inst(),
      here: "studio-laptop",
      moving: { text: "To mac-mini at its next pause", cancel: true },
      canBringBack: false,
      moveTo: [],
      ...h,
    });
    expect(es[0]).toEqual({ kind: "group", label: "To mac-mini at its next pause" });
    expect(es.filter((e): e is MenuItem => e.kind !== "group").map((e) => e.label)).toEqual(["Cancel the move", "Move to"]);
  });
});

describe("ui/Menu: a row's second line and a note that wraps", () => {
  it("a row with `sub` grows a muted line; its name says it", () => {
    const item: MenuItem = { label: "mac-mini", detail: "9.8 GB free", sub: "acme-api isn't there yet · it is copied over first" };
    expect(menuRowClass(item)).toContain("has-sub");
    expect(menuItemName(item)).toBe("mac-mini, 9.8 GB free, acme-api isn't there yet · it is copied over first");
    expect(renderToStaticMarkup(createElement(MenuRowContent, { item }))).toContain('<span class="mf-mrow-sub2">acme-api');
  });
  it("a group label marked wrap is a note", () => {
    expect(arrangeMenu([{ kind: "group", label: "Its dev server…", wrap: true }, { label: "x" }])[0]).toMatchObject({ label: "Its dev server…", wrap: true });
    expect(arrangeMenu([{ kind: "group", label: "Work" }, { label: "x" }])[0].wrap).toBeUndefined();
  });
});

describe("the old Move dialog retires; no dialog and no toast", () => {
  it("no Move-to-device dialog is mounted anywhere", () => {
    expect(APP_SRC).not.toContain("MoveDeviceDialog");
    expect(POPOUT_SRC).not.toContain("MoveDeviceDialog");
  });
  it("the move code opens no dialog and raises no toast", () => {
    expect(MOVE_SRC).not.toMatch(/\btoast\(/);
    expect(MOVE_SRC).not.toMatch(/openDialog|<Modal|<Dialog|<Confirm/);
    expect(GROUPS_SRC).not.toMatch(/openDialog|<Modal/);
    // Its one question is Disconnect's (forgetting a computer), not a move's.
    expect(GROUPS_SRC.match(/<Confirm\b/g)).toHaveLength(1);
    expect(GROUPS_SRC).toContain('id="device-forget-confirm"');
  });
  it("the row shows the move on line 2 and keeps the menu's computers read while it is open", () => {
    expect(ROW_SRC).toContain("<MoveRowLine line={moveLine} provider={inst.provider} />");
    expect(ROW_SRC).toContain("useMoveData(!!menuAt, inst);");
  });
  it("the selection bar has Move to ▾ before Close", () => {
    const verbs = BULK_SRC.slice(BULK_SRC.indexOf('<div className="mf-selbar" role="toolbar"'));
    expect(verbs.indexOf("<MoveManyButton")).toBeGreaterThan(0);
    expect(verbs.indexOf("<MoveManyButton")).toBeLessThan(verbs.indexOf('id="selbar-close"'));
  });
});

describe("a failed Bring back can be tried again (judge 4, daily 3)", () => {
  const back: MoveLine = { title: "mac-mini::docs-search", device: "", label: "studio-laptop", stage: "failed", back: true, at: 1, from: "mac-mini", error: "mac-mini isn't answering" };
  it("keeps the row's Bring back link after one failed", () => {
    expect(offersBringBackAgain(null)).toBe(true);
    expect(offersBringBackAgain(back)).toBe(true);
    expect(moveLineWords(back)?.text).toBe("Couldn't bring it back: it isn't answering. Still on mac-mini.");
  });
  it("hides it while a move waits, runs or asks", () => {
    expect(offersBringBackAgain({ ...back, stage: "moving" })).toBe(false);
    expect(offersBringBackAgain({ ...back, ask: "Move anyway?" })).toBe(false);
    expect(offersBringBackAgain({ ...back, back: false })).toBe(false);
  });
  it("the sidebar row uses it", () => {
    expect(ROW_SRC).toContain("offersBringBackAgain(moveLine) && <ComeBackLink");
    expect(ROW_SRC).not.toContain("!moveLine && <ComeBackLink");
  });
});
