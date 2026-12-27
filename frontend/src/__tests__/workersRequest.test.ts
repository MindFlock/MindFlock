/** Asking for MindFlock workers without typing it (lib/workersRequest): the
 * request text and its fallback, typing it into the terminal, the Flock
 * toggle, and the surfaces that reach them — the Alt+G / Alt+Shift+G keys,
 * the ONE "Workers…" entry (the pane's Workers control — the raven mask + the
 * word — and the row / pane menu's Workers… open the same picker), the palette
 * and Settings → Agent orchestration. */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import type { Config, Instance } from "../api/types";

const term = { paste: vi.fn(), focus: vi.fn() };
const handle = { term, send: vi.fn(() => true), state: "connected" };
let haveTerm = true;
vi.mock("../lib/terminals", async (orig) => ({
  ...(await orig<typeof import("../lib/terminals")>()),
  peekTerm: () => (haveTerm ? handle : undefined),
}));
const instApi = vi.fn();
vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  instApi: (...a: unknown[]) => instApi(...a),
}));
const toast = vi.fn();
vi.mock("../lib/toast", async (orig) => ({ ...(await orig<typeof import("../lib/toast")>()), toast: (...a: unknown[]) => toast(...a) }));

const W = await import("../lib/workersRequest");
const { queryClient } = await import("../state/queries");
const { KEYMAP, comboProblem, sameCombo, workersKeyAllowed } = await import("../lib/keymap");
const { actionCtx, actionLabel, SESSION_ACTIONS } = await import("../lib/sessionActionTable");
const { sessionMenu, workersModes } = await import("../lib/sessionMenu");
const { useUi } = await import("../state/store");

import PANE_SRC from "../components/grid/Pane.tsx?raw";
import PALETTE_SRC from "../components/palette/CommandPalette.tsx?raw";
import GENERAL_SRC from "../components/settings/screens/General.tsx?raw";
import ORCH_SRC from "../components/settings/screens/AgentOrchestration.tsx?raw";
import WK_MENU_SRC from "../components/grid/WorkersMenu.tsx?raw";
import KEYMAP_SRC from "../lib/keymap.ts?raw";
import TYPES_SRC from "../api/types.ts?raw";

const row = (o: Partial<Instance> = {}) => ({ title: "s", status: "ready", ...o }) as Instance;
const CAPS = { git: true, tailscale: true, ticketing: true };

beforeEach(() => {
  haveTerm = true;
  handle.state = "connected";
  term.paste.mockClear();
  term.focus.mockClear();
  handle.send.mockClear();
  instApi.mockReset();
  toast.mockClear();
  queryClient.setQueryData(["config"], undefined);
  queryClient.setQueryData(["instances"], [row()]);
});
afterEach(() => {
  useUi.setState({ focused: null } as never);
});

describe("the request text", () => {
  it("is the server's when it sends one", () => {
    expect(W.workersRequestText({ flock: { request: "  Fan it out.  ", model: "m" } })).toBe("Fan it out.");
  });

  it("falls back to the default, model filled in, on an older server", () => {
    const t = W.workersRequestText(undefined);
    expect(t).toContain("spawn as many MindFlock agents as the work needs (model claude-opus-5-5)");
    expect(t).not.toContain("{model}");
    expect(t.startsWith("Use MindFlock workers for this:")).toBe(true);
    expect(t.endsWith("Do the small connecting pieces yourself.")).toBe(true);
    // An empty request with a model: the default with that model.
    expect(W.workersRequestText({ flock: { request: "", model: "claude-sonnet-5-5" } })).toContain("(model claude-sonnet-5-5)");
  });

  it("says who decides: the agent places each prompt when the server says so", () => {
    // An older server sends no `decide`: it asks for workers every time.
    expect(W.flockDecides(undefined)).toBe(false);
    expect(W.flockDecides({ flock: { request: "r", model: "m" } })).toBe(false);
    expect(W.flockDecides({ flock: { request: "r", model: "m", decide: true } })).toBe(true);
    expect(W.flockModeNote(false, true)).toBe(
      "The agent places each prompt you send here: here, across workers, or on its own branch"
    );
    expect(W.flockModeNote(true, true)).toMatch(/^On — the agent places each prompt/);
    expect(W.flockModeNote(true, false)).toBe("On — everything you send asks for workers");
    expect(W.flockModeNote(false, false)).toBe("Adds the workers request to everything you send here");
  });

  it("fills every {model}, and a blank model is the default", () => {
    expect(W.fillWorkersTemplate("a {model} b {model}", "x")).toBe("a x b x");
    expect(W.fillWorkersTemplate("{model}", "  ")).toBe(W.DEFAULT_WORKERS_MODEL);
    expect(W.DEFAULT_WORKERS_MODEL).toBe("claude-opus-5-5");
  });
});

describe("the words", () => {
  it("the control, its tooltip and the toggle's label", () => {
    // One word: "Workers", with a ✓ while every prompt asks for them.
    expect(W.flockChipLabel()).toBe("Workers");
    expect(W.flockChipLabel(true)).toBe("Workers");
    const tip = W.flockTooltip(false);
    expect(tip).toContain("Workers — let the agent split this now, ask for workers once, or on every prompt");
    expect(tip).toContain("(Alt+G asks once; Alt+Shift+G turns every prompt on or off)");
    expect(tip).not.toContain("on every prompt: on");
    expect(W.flockTooltip(true, ["F7", "F8"])).toContain("(F8 asks once; F7 turns every prompt on or off)");
    expect(W.flockTooltip(true)).toContain("Workers on every prompt: on");
    expect(W.flockActionLabel(false)).toBe("Workers on every prompt: turn on");
    expect(W.flockActionLabel(true)).toBe("Workers on every prompt: turn off");
    expect(W.flockToast("api", true)).toBe("api: Workers on every prompt — on");
    expect(W.flockToast("api", false)).toBe("api: Workers on every prompt — off");
    for (const t of [W.flockChipLabel(), W.flockTooltip(true), W.flockToast("a", true), W.flockToast("a", false)])
      expect(t).not.toMatch(/\bFlock\b/);
  });
});

describe("where Flock is offered", () => {
  it("this machine's and your other devices' settled sessions, never a peer's or a guest's", () => {
    expect(W.flockAvailable(row())).toBe(true);
    expect(W.flockAvailable(row({ status: "paused" }))).toBe(true);
    expect(W.flockAvailable(undefined)).toBe(false);
    expect(W.flockAvailable(row({ pending: true } as Partial<Instance>))).toBe(false);
    expect(W.flockAvailable(row({ peer_share: true }))).toBe(false);
    // Another of your devices: the toggle rides <device>::<title>/flock there.
    expect(W.flockAvailable(row({ title: "mac-mini::fix", device: "mac-mini" }))).toBe(true);
    // A peer's shared session is theirs, never toggled from here.
    expect(W.flockAvailable(row({ title: "ana::fix", device: "ana", remote_peer: true } as Partial<Instance>))).toBe(false);
    expect(W.flockAvailable(row({ title: "ana::fix" }))).toBe(false);
    expect(W.flockAvailable(row(), { guest: { label: "", name: "Bo", sessions: ["s"] } })).toBe(false);
  });
});

describe("insertWorkersRequest", () => {
  it("pastes the request as one chunk, then a space — no Enter — and focuses the terminal", () => {
    expect(W.insertWorkersRequest("s", { flock: { request: "Use workers.", model: "m" } } as Config)).toBe(true);
    expect(term.paste).toHaveBeenCalledWith("Use workers.");
    expect(handle.send).toHaveBeenCalledWith(" ");
    expect(handle.send.mock.calls.flat().join("")).not.toMatch(/[\r\n]/);
    expect(term.focus).toHaveBeenCalled();
  });

  it("reads the cached config when not given one", () => {
    queryClient.setQueryData(["config"], { flock: { request: "From config.", model: "m" } });
    W.insertWorkersRequest("s");
    expect(term.paste).toHaveBeenCalledWith("From config.");
  });

  it("says so, and types nothing, without a connected terminal", () => {
    handle.state = "disconnected";
    expect(W.insertWorkersRequest("s")).toBe(false);
    haveTerm = false;
    expect(W.insertWorkersRequest("s")).toBe(false);
    expect(term.paste).not.toHaveBeenCalled();
    expect(toast).toHaveBeenCalledTimes(2);
  });
});

describe("toggleFlock", () => {
  it("POSTs the flip of the row's state and patches the row with the answer", async () => {
    instApi.mockResolvedValue({ flock: true });
    expect(await W.toggleFlock("s")).toBe(true);
    expect(instApi).toHaveBeenCalledWith("s", "/flock", { json: { on: true } });
    expect(queryClient.getQueryData<Instance[]>(["instances"])![0].flock).toBe(true);

    instApi.mockResolvedValue({ flock: false });
    expect(await W.toggleFlock("s")).toBe(false);
    expect(instApi).toHaveBeenLastCalledWith("s", "/flock", { json: { on: false } });
  });

  it("another of your devices' session: the same POST on its namespaced title (the proxy relays it there)", async () => {
    queryClient.setQueryData<Instance[]>(["instances"], [row({ title: "rig::fix", device: "rig" })]);
    instApi.mockResolvedValue({ flock: true });
    expect(await W.toggleFlock("rig::fix")).toBe(true);
    expect(instApi).toHaveBeenCalledWith("rig::fix", "/flock", { json: { on: true } });
    expect(queryClient.getQueryData<Instance[]>(["instances"])![0].flock).toBe(true);
  });

  it("a failure toasts and resolves null", async () => {
    instApi.mockRejectedValue(new Error("nope"));
    expect(await W.toggleFlock("s", true)).toBeNull();
    expect(String(toast.mock.calls.at(-1)?.[0])).toContain("nope");
  });
});

describe("the hotkeys", () => {
  const byId = (id: string) => KEYMAP.find((e) => e.id === id)!;

  it("Alt+G asks once, Alt+Shift+G toggles; both in the ? sheet and free of every other default", () => {
    expect(sameCombo(byId("workers"), { key: "g", alt: true })).toBe(true);
    expect(sameCombo(byId("flock"), { key: "g", alt: true, shift: true })).toBe(true);
    expect(byId("workers").help).toEqual(["Focused session", "Alt+G", expect.stringMatching(/^Ask for workers/)]);
    expect(byId("flock").help).toEqual(["Focused session", "Alt+Shift+G", expect.stringMatching(/^Workers on every prompt/)]);
    expect(comboProblem({ key: "g", alt: true }, "workers")).toBeNull();
    expect(comboProblem({ key: "g", alt: true, shift: true }, "flock")).toBeNull();
  });

  it("fire from a terminal, not from another text field or with no session focused", () => {
    // A fake document (the suite runs in node): the focused element is all
    // the guard reads, plus "no overlay on screen".
    const el = (tagName: string, inXterm: boolean) => ({
      tagName,
      closest: (sel: string) => (inXterm && sel.includes(".xterm") ? {} : null),
    });
    const fakeDoc = (active: unknown) => ({ activeElement: active, querySelectorAll: () => [], getElementById: () => null });
    useUi.setState({ focused: "s" } as never);
    vi.stubGlobal("document", fakeDoc(el("INPUT", false)));
    expect(workersKeyAllowed()).toBe(false);
    vi.stubGlobal("document", fakeDoc(el("TEXTAREA", true))); // xterm's helper textarea
    expect(workersKeyAllowed()).toBe(true);
    vi.stubGlobal("document", fakeDoc(el("BODY", false)));
    expect(workersKeyAllowed()).toBe(true);
    useUi.setState({ focused: null } as never);
    expect(workersKeyAllowed()).toBe(false);
    vi.unstubAllGlobals();
  });
});

describe("the row menu and the palette", () => {
  const menu = (o: Partial<Instance> = {}) => {
    const inst = row(o);
    return sessionMenu(inst, actionCtx("s", { inst, caps: CAPS as never }));
  };
  const workersItem = (o: Partial<Instance> = {}) =>
    menu(o).groups.find((g) => g.id === "session")?.items.find((i) => i.key === "workers");
  const allKeys = (o: Partial<Instance> = {}) => {
    const m = menu(o);
    return [...m.groups.flatMap((g) => g.items), ...m.more].map((i) => i.key);
  };

  it("ONE Workers… item under Session, no separate split / every-prompt rows", () => {
    expect(workersItem()).toMatchObject({ label: "Workers…" });
    expect(workersItem()?.note).toBeUndefined();
    expect(workersItem({ flock: true })).toMatchObject({ label: "Workers…", note: "on every prompt" });
    expect(workersItem({ peer_share: true })).toBeUndefined();
    // Another of your devices' session: offered (Flock rides its proxy).
    expect(workersItem({ title: "mac-mini::s", device: "mac-mini" })).toMatchObject({ label: "Workers…" });
    expect(workersItem({ title: "ana::s", device: "ana", remote_peer: true } as Partial<Instance>)).toBeUndefined();
    for (const gone of ["split", "flock", "askWorkers"]) expect(allKeys()).not.toContain(gone);
    expect(SESSION_ACTIONS.workers.label).toBe("Workers…");
  });

  it("the picker's three modes, in order, with their shortcuts", () => {
    const inst = row();
    const modes = workersModes(inst, actionCtx("s", { inst, caps: CAPS as never }));
    expect(modes.map((m) => m.label)).toEqual(["Let the agent split this now", "Ask for workers once", "Workers on every prompt"]);
    expect(modes.map((m) => m.keys)).toEqual([undefined, "Alt+G", "Alt+Shift+G"]);
    expect(modes.map((m) => m.letter)).toEqual(["S", "A", "E"]);
    expect(modes[2].checked).toBe(false);
    const on = row({ flock: true });
    expect(workersModes(on, actionCtx("s", { inst: on, caps: CAPS as never }))[2].checked).toBe(true);
    // Ask once needs a running agent; it says why instead of vanishing.
    const paused = row({ status: "paused" });
    expect(workersModes(paused, actionCtx("s", { inst: paused, caps: CAPS as never }))[1].why).toMatch(/paused/);
    // The split mode greys with the server's reason.
    const noSplit = { ...CAPS, team_runs: { split: false } };
    expect(workersModes(inst, actionCtx("s", { inst, caps: noSplit as never }))[0].why).not.toBe("");
  });

  it("the picker is a ui/Menu: body-mounted, keyboard-first, and guarded from Delete / Ctrl+W", () => {
    // T-024: ui/Menu portals and drives the keys; the keymap counts every
    // open ui/Menu (.mf-menu) as an overlay, as data-modal did.
    expect(WK_MENU_SRC).toContain('id="workers-menu"');
    expect(WK_MENU_SRC).toContain("<Menu");
    expect(KEYMAP_SRC).toMatch(/OVERLAY_SELECTOR = '[^']*\.mf-menu/);
    expect(WK_MENU_SRC).toContain("workersModes(inst, actionCtx(title, { inst }))");
    // Where the words and the workers' model are set: one row away.
    expect(WK_MENU_SRC).toContain('label: "Agent orchestration settings…", icon: "gear", onSelect: () => openSettings("orchestration")');
  });

  it("the table labels each mode with the word, and Ask for workers needs a running agent", () => {
    const at = (o: Partial<Instance>) => actionCtx("s", { inst: row(o), caps: CAPS as never });
    expect(actionLabel("flock", at({}))).toBe("Workers on every prompt: turn on");
    expect(actionLabel("flock", at({ flock: true }))).toBe("Workers on every prompt: turn off");
    expect(SESSION_ACTIONS.askWorkers.enabled(at({}))).toBe(true);
    expect(SESSION_ACTIONS.askWorkers.enabled(at({ status: "paused" }))).toBe(false);
    expect(SESSION_ACTIONS.askWorkers.label).toBe("Ask for workers once");
    expect(SESSION_ACTIONS.split.label).toBe("Workers: let the agent split this now");
  });

  it("the palette lists both", () => {
    const list = PALETTE_SRC.slice(PALETTE_SRC.indexOf("const PALETTE_ACTIONS"), PALETTE_SRC.indexOf("];", PALETTE_SRC.indexOf("const PALETTE_ACTIONS")));
    expect(list).toContain('"askWorkers"');
    expect(list).toContain('"flock"');
  });
});

describe("the pane control and the settings", () => {
  it("the tile's ⋯ holds Workers ▸ with the picker's modes (SPEC §5.4), and the picker hangs from ⋯", () => {
    // The head says who and where; the Workers control is ⋯ → Workers ▸ (a
    // lead's is "Team · 3 workers ▸"), the same three modes as the picker.
    expect(PANE_SRC).not.toContain("nextstep nextstep-flock");
    expect(PANE_SRC).toMatch(/flockShown = flockAvailable\(inst, config\)/);
    expect(PANE_SRC).toContain("workers: flockShown ? workersModes(inst, menuCtx) : [],");
    // Opened from anywhere else (Alt+G, the palette, the row), the Workers…
    // picker hangs from the tile's ⋯, never a bare toggle.
    expect(PANE_SRC).toContain("setWkEl(el);");
    expect(PANE_SRC).toContain("<WorkersMenu");
    expect(PANE_SRC).not.toContain("toggleFlock(");
  });

  it("Agent teams › Workers has the request and the model in its More options, saved under general", () => {
    expect(ORCH_SRC).toContain('"workers_request"');
    expect(ORCH_SRC).toMatch(/<SettingTextRow\s+id="orch-workers-model"\s+group="general"\s+field="workers_model"/);
    expect(ORCH_SRC).toContain("Workers request");
    expect(ORCH_SRC).toContain("Workers model");
    // The Workers card (SPEC §9.3): the switch, two limits and the
    // auto-close switch open; the request, the model and how deep workers
    // nest in its More options (judge 2 N10).
    // The model downshift switch moved to Accounts & limits › Spending (T-073).
    expect(ORCH_SRC).toMatch(/children: \(\s*<>\s*<WorkersRows \/>\s*<CapRow\s+cap="max_spawn_depth"/);
    expect(ORCH_SRC).not.toContain("ModelDownshiftRow");
    expect(ORCH_SRC).toMatch(/<AgentMcpRows \/>\s*<CapRow cap="max_children"[^>]*\/>\s*<CapRow cap="max_spawned"[^>]*\/>\s*<AutoCloseRows \/>/);
    // "Workers on every prompt" lets the agent place each prompt, unless
    // this switch is off (general.workers_decide; unset reads as on).
    expect(ORCH_SRC).toContain('data-field="workers_decide"');
    expect(ORCH_SRC).toContain("Let the agent decide where each prompt goes");
    expect(ORCH_SRC).toMatch(/saveField\("general", "workers_decide", on\)/);
    expect(ORCH_SRC).not.toMatch(/\bFlock\b/);
    // A move, not a copy: General no longer has them.
    expect(GENERAL_SRC).not.toContain("workers_request");
    expect(GENERAL_SRC).not.toContain("workers_model");
    expect(GENERAL_SRC).not.toContain("WorkersRows");
  });

  it("the types carry the contract", () => {
    expect(TYPES_SRC).toContain("flock?: { request: string; model: string; decide?: boolean; every_prompt?: string };");
    expect(TYPES_SRC).toContain("flock?: boolean;");
  });
});
