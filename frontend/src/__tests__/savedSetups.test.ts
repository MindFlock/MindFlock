/** Incoming and New keep every 0.24 option (T-166, SPEC §12.2).
 *
 * What is pinned: New's Saved setups ▾ (every template, a 0.24 one
 * included, with what it sets; picking one fills New and its task box, so
 * Start starts the same session), Save this setup… (the template store,
 * the task from the box), No project first in the folder chip, saved text
 * and shared files at the box, File it as a ticket… (the box's words as the
 * brief), and the Where chip's sleep-then-start. Incoming's Start 3 (each
 * ticked ticket through the row's own start, one click), Next up, Open on
 * the tracker, "Maya is on this · Start anyway", and Start ▾'s More for
 * this ticket… and a pull request's review. The vitest environment is node. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { Template } from "../lib/templates";
import { keepEntries, savedTextEntries, setupDetail, setupEntries, setupNameProblem, setupTimer, SaveSetupRow } from "../components/work/SavedSetups";
import {
  askedAlready,
  asked,
  claimTitle,
  moreEntry,
  nextUpNote,
  nextUpOf,
  NEXT_UP_SHOWN,
  pickedStartedWords,
  startEach,
  startPickedLabel,
  ticketStartBody,
  type StartableTicket,
} from "../components/intake/RowExtras";
import { claimedBy } from "../components/intake/TicketsTab";
import { src } from "./sourceText";
const DIALOG = src("components/dialogs/NewSessionDialog.tsx");
const WINDOW = src("components/work/NewWorkWindow.tsx");
const TICKETS = src("components/intake/TicketsTab.tsx");
const KIT = src("components/intake/kit.tsx");

/** A template as 0.24 wrote it: no autopilot, no schedule, its own fields. */
const OLD: Template = {
  name: "Docs fix",
  program: "claude",
  repo_path: "/Users/me/code/acme-api",
  prompt: "Fix the typos in docs/",
  provisioned: false,
  workspace_strategy: "worktree",
  in_place: false,
};

type Item = { id?: string; label?: string; detail?: string; sub?: string; checked?: boolean; disabled?: string; onSelect?: () => void; kind?: string };

describe("New › Saved setups ▾", () => {
  it("lists a 0.24 template with its folder and agent, and picking it hands it over whole", () => {
    const pick = vi.fn();
    const rows = setupEntries([OLD], "", pick, () => {}) as Item[];
    expect(rows[0]).toMatchObject({ id: "setup:Docs fix", label: "Docs fix", detail: "acme-api · claude", checked: false });
    rows[0].onSelect!();
    expect(pick).toHaveBeenCalledWith(OLD);
    expect(rows.at(-1)).toMatchObject({ id: "manage", label: "Manage saved setups…" });
  });

  it("checks the one in New; says how to make one when there are none", () => {
    expect((setupEntries([OLD], "Docs fix", () => {}, () => {}) as Item[])[0].checked).toBe(true);
    const none = setupEntries([], "", () => {}, () => {}) as Item[];
    expect(none[0]).toMatchObject({ label: "No saved setups yet", disabled: "Save this setup… (in the menu beside Start) keeps the one in New" });
  });

  it("names a setup with no folder and one on a timer", () => {
    expect(setupDetail({ name: "x", program: "codex" })).toBe("no project · codex");
    const timed = { name: "x", program: "claude", repo_path: "/a/b/", schedule: { at: "09:00" } } as Template;
    expect(setupDetail(timed)).toBe("b · claude");
    expect(setupTimer(timed)).toBeTruthy();
    expect(setupTimer(OLD)).toBeUndefined();
  });

  it("picking one fills New from the template AND puts its task in the box", () => {
    // The 0.24 filler sets the agent, folder, provisioning, strategy and
    // route; one-screen New starts from its box, so the task goes there too.
    const at = DIALOG.indexOf("const pickSetup = (t: Template) => {");
    const body = DIALOG.slice(at, DIALOG.indexOf("};", at));
    expect(body).toContain("fillFromTemplate(t);");
    expect(body).toContain("if (t.prompt) setDescribe(t.prompt);");
    expect(body).toContain("placePicked.current = true;");
    expect(DIALOG).toContain("<SavedSetupsChip");
    // In the chips row, after the agent and the account.
    expect(WINDOW).toMatch(/new-account-chip[^\n]*\n\s*\{p\.setups\}/);
  });
});

describe("New › Save this setup…", () => {
  it("refuses an empty name and one another setup has (case ignored)", () => {
    expect(setupNameProblem("  ", [OLD])).toBe("Give it a name.");
    expect(setupNameProblem("docs FIX", [OLD])).toBe("Another saved setup has that name.");
    expect(setupNameProblem("Release notes", [OLD])).toBe("");
  });

  it("saves the box's task, the folder (none for No project) and the route through the template store", () => {
    const at = DIALOG.indexOf("const saveSetup = async () => {");
    const body = DIALOG.slice(at, DIALOG.indexOf("const computerChip", at));
    expect(body).toContain("prompt: describe.trim(),");
    expect(body).toContain('repoPath: general ? "" : folderPath,');
    expect(body).toContain("lane: lane || draft.lane,");
    expect(body).toContain("await saveTemplate(body as unknown as Template)");
    expect(body).toContain('dapi<{ templates?: Template[] }>("/api/templates", { json: body })');
  });

  it("its row has a name field and Save setup, disabled while the name is wrong", () => {
    const html = renderToStaticMarkup(h(SaveSetupRow, { name: "Docs fix", setName: () => {}, problem: "Another saved setup has that name.", onSave: () => {}, onCancel: () => {} }));
    expect(html).toContain('id="new-save-setup"');
    expect(html).toMatch(/id="new-save-setup-go"[^>]*disabled/);
    expect(html).toContain("Another saved setup has that name.");
  });

  it("Start ▾ gains Save this setup… and File it as a ticket… (not for several lines)", () => {
    const one = keepEntries({ onSaveSetup: () => {}, onFileTicket: () => {}, several: false }) as Item[];
    expect(one.map((e) => e.label).filter(Boolean)).toEqual(["Save this setup…", "File it as a ticket…"]);
    const many = keepEntries({ onSaveSetup: () => {}, onFileTicket: () => {}, several: true }) as Item[];
    expect(many.map((e) => e.label).filter(Boolean)).toEqual(["Save this setup…"]);
    expect(WINDOW).toContain("...(p.keepMore || []),");
  });
});

describe("New › the rest of 0.24's first screen", () => {
  it("No project is the folder chip's first row", () => {
    const at = DIALOG.indexOf("const folderChip = {");
    const chip = DIALOG.slice(at, DIALOG.indexOf("const computerChip", at));
    expect(chip.indexOf('id: "general", label: "No project"')).toBeGreaterThan(-1);
    expect(chip.indexOf('id: "general"')).toBeLessThan(chip.indexOf("suggestions.slice(0, 8)"));
    expect(chip.match(/id: "general"/g)).toHaveLength(1);
  });

  it("saved text: yours first, then the built-in ones, each inserted at the caret", () => {
    const got: string[] = [];
    const rows = savedTextEntries([{ name: "Mine", prompt: "Run the tests first." }], (p) => got.push(p.prompt)) as Item[];
    expect(rows[0]).toMatchObject({ label: "Mine", sub: "Run the tests first." });
    rows[0].onSelect!();
    expect(got).toEqual(["Run the tests first."]);
    expect(src("components/work/SavedSetups.tsx")).toContain("setText(insertSaved(text, words, caret));");
  });

  it("a shared file goes in as the words a send would paste for it", () => {
    const tools = src("components/work/SavedSetups.tsx");
    expect(tools).toContain('api<{ text: string }>("/api/hub/expand", { json: { text: ref } })');
    expect(DIALOG).toContain("boxTools={<BoxTools boxRef={describeRef} text={describe} setText={setDescribe} saved={savedPresets} onInserted={many.keepOne} />}");
    // An inserted file's line is part of the task, never a second session.
    expect(tools).toContain("onInserted?.();\n    setText(insertSaved(text, words, caret));");
  });

  it("File it as a ticket… opens the ticket pane with the box's words as its brief", () => {
    expect(DIALOG).toContain("onFileTicket: () => setTicketBrief(describe.trim())");
    expect(DIALOG).toContain("<NewTicketPane brief={ticketBrief} onClose={() => setTicketBrief(null)} />");
    expect(src("components/dialogs/NewTicketPane.tsx")).toContain("const [brief, setBrief] = useState(firstBrief);");
  });

  it("the Where chip: Start here after sleeping idle sessions sleeps them, then starts here", () => {
    expect(DIALOG).toContain('label: "Start here after sleeping idle sessions"');
    const at = DIALOG.indexOf("const sleepThenStart = async () => {");
    const body = DIALOG.slice(at, DIALOG.indexOf("};", DIALOG.indexOf("setDevicePick", at)));
    expect(body).toContain("toast(sleptLine(await memoryConfirmDeps.sleepIdle()));");
    expect(body).toContain("startNow();");
    expect(body).toContain("startAfterSleep.current = true;");
  });
});

describe("Incoming › Start 3", () => {
  const T = (id: string): StartableTicket => ({ source: "sc", source_label: "Shortcut", id, slug: "sc-" + id });

  it("three ticked tickets: three starts through the row's start, one after another", async () => {
    const calls: string[] = [];
    const post = vi.fn(async (t: StartableTicket) => {
      calls.push(t.id);
      return { title: "sc-" + t.id + "-fix" };
    });
    const r = await startEach([T("1"), T("2"), T("3")], claimedBy, post);
    expect(calls).toEqual(["1", "2", "3"]);
    expect(r.titles).toEqual(["sc-1-fix", "sc-2-fix", "sc-3-fix"]);
    expect(pickedStartedWords(r.titles)).toBe("Started 3 sessions: sc-1-fix, sc-2-fix, sc-3-fix");
    expect(startPickedLabel(3)).toBe("Start 3");
  });

  it("one a teammate holds is asked about; one that fails says why; the rest still start", async () => {
    const claim = { kind: "tracker", name: "Maya", why: "started" };
    const post = async (t: StartableTicket) => {
      if (t.id === "2") throw new ApiError(409, "sc-2: Maya is on this", { claimed_by: claim });
      if (t.id === "3") throw new ApiError(409, "session sc-3 already exists — close it to re-run", {});
      return { title: t.slug };
    };
    const r = await startEach([T("1"), T("2"), T("3")], claimedBy, post);
    expect(r.titles).toEqual(["sc-1"]);
    expect(r.claimed.map((c) => c.c.name)).toEqual(["Maya"]);
    expect(r.failed.map((f) => f.t.id)).toEqual(["3"]);
  });

  it("the body is the row's own: from incoming, the choices, the override only after Start anyway", () => {
    expect(ticketStartBody(T("7"))).toEqual({ source: "sc", id: "7", from: "incoming" });
    expect(ticketStartBody(T("7"), { agent: "codex", repo: "r" }, true)).toEqual({ source: "sc", id: "7", from: "incoming", agent: "codex", repo: "r", override_claim: true });
  });

  it("the pick bar: Start 3, Start together… under its ▾; pressed twice it starts once", () => {
    expect(TICKETS).toContain("<StartPicked");
    expect(TICKETS).toContain("startTogetherText(pickedNow)");
    const extras = src("components/intake/RowExtras.tsx");
    expect(extras).toContain("if (going.current || !n) return;");
    expect(extras).toContain('label: "Start together…"');
  });
});

describe("Incoming › rows", () => {
  it('"Maya is on this" is asked once, with Start anyway, and the row draws no failure card on top', () => {
    expect(claimTitle("sc-2", { kind: "tracker", name: "Maya", why: "started" })).toBe("sc-2: Maya is on this");
    const extras = src("components/intake/RowExtras.tsx");
    expect(extras).toContain('label: "Start anyway",');
    expect(TICKETS).toContain("askClaim(t, claim, () => start(true), () => setTimeout(onStarted, 5000));");
    expect(TICKETS).toContain("throw asked(err);");
    expect(KIT).toContain("if (askedAlready(err)) {");
    expect(askedAlready(asked(new Error("x")))).toBe(true);
    expect(askedAlready(new Error("x"))).toBe(false);
  });

  it("Open on the tracker sits under the row's Options, beside Combine…", () => {
    expect(TICKETS).toContain("<TrackerLink url={t.url} where={t.source_label || t.source} />");
    expect(TICKETS).toContain("canMerge || t.url ? (");
  });

  it("Start ▾ › More for this ticket… opens the row's repo, agent and effort; a PR's has Review this pull request", () => {
    const more = moreEntry(() => {}) as Item;
    expect(more).toMatchObject({ label: "More for this ticket…", detail: "repo, agent, effort" });
    expect(KIT).toContain("startMenu((c) => void run(c), { openOptions: () => setOptsOpen(true) })");
    expect(TICKETS).toContain("moreEntry(more.openOptions),");
    expect(src("components/intake/PullRequestsTab.tsx")).toContain("startMenu={(_start, more) => prStartEntries(p.url, more.openOptions)}");
    expect(src("components/intake/RowExtras.tsx")).toContain('label: "Review this pull request"');
  });

  it("Next up: the first three that start by themselves, at the top of Arrived", () => {
    const items = Array.from({ length: 5 }, (_, i) => ({ key: String(i) })) as never[];
    expect(nextUpOf(items)).toHaveLength(NEXT_UP_SHOWN);
    expect(src("components/intake/IntakeDialog.tsx")).toContain("<NextUp onAll={() => setAutoStart(true)} sourceName={sourceName} autoOn={autoOn} />");
    expect(nextUpNote(true)).toBe("start by themselves, in this order");
    expect(nextUpNote(false)).toBe("wait for auto-start, in this order");
  });
});
