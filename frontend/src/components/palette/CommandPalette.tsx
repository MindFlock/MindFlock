/** J2 — command palette (port of app.js section 22): one fuzzy-filtered
 * entry point for every UI action. Arrow keys + Enter run, Esc closes,
 * typed text filters (substring beats subsequence).
 *
 * It is also the session finder (lib/sessionFinder): opened by "/" or the
 * rail's Find button — or switched to from "Find a session…" — it lists only
 * live sessions, matched on name, branch, task and device, and Enter opens
 * the one picked. */

import { useHubUi } from "../../lib/hub";
import { useEffect, useMemo, useRef, useState } from "react";
import { newSession, openRoutesView, setView } from "../../lib/viewMode";
import { useConfig, useExtensions } from "../../state/queries";
import { useUi } from "../../state/store";
import { Modal } from "../Modal";
import { runCommand } from "../../extensions/host";
import type { KeymapHost } from "../../lib/keymap";
import { dockView, instances, popOutView, selectSession, undoLastClose } from "../../lib/sessionActions";
import { isViewPoppedOut, viewPopoutSupported } from "../../lib/popout";
import { copyText } from "../../lib/clipboard";
import { toast } from "../../lib/toast";
import {
  actionCtx,
  actionHint,
  actionLabel,
  runChordAction,
  sessionAction,
  type SessionActionId,
} from "../../lib/sessionActionTable";
import { orderedInstances } from "../sidebar/ordering";
import { windowName } from "../../lib/windowName";
import { deriveSessionState } from "../../lib/sessionState";
import type { StateTone } from "../../lib/stateWords";
import { StateChip } from "../ui/StateChip";
import { headChip, type HeadChip } from "../flights/skyChip";
import { needsYouNow } from "../../lib/needsYou";
import { inRailOrder } from "../../lib/railSort";
import { openDevicesFor, routePastedCode } from "../../lib/deviceActions";
import { fuzzyScore, isKeyHint, newSessionRow, paletteCode, rankActions, type PaletteAction } from "./paletteRank";

export { fuzzyScore };
import { openSettings } from "../../lib/openSettings";
import { TEMPLATES_CHANGED, ensureTemplates, runProblem, templatesNow } from "../../lib/templates";
import { runTemplateNow } from "../../lib/templateRun";
import { settingsActions, settingsMatchStrong } from "./settingsSearch";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { TOURS, TOUR_IDS } from "../../lib/tours";
import { replayTour } from "../onboarding/replayTour";
import { openSkyGuide } from "../flights/SkyGuide";
import { replayPeopleTour } from "../settings/screens/peer/replayPeopleTour";
import { openWhatsNew } from "../whatsNew/WhatsNew";
import { openFeedback } from "../../lib/feedback";
import { openAskHelp } from "../../lib/helpAsk";
import { openRouter, ROUTER_BLURB } from "../../lib/promptRouter";
import { openTodo, YOUR_LIST } from "../../lib/todoHub";
import {
  MIN_QUERY,
  openPastSession,
  searchRows,
  searchSessions,
  setSearchEnabled,
  type SearchResponse,
} from "../../lib/sessionSearch";
import { PastSessionDialog } from "../sessionSearch/PastSessionDialog";
import { queryClient } from "../../state/queries";
import type { DevicesResponse } from "../../api/types";
import { taskLineOf } from "../sidebar/TaskLine";
import {
  findSessions,
  finderManyDevices,
  finderSub,
  resetPaletteScope,
  usePaletteScope,
  type FinderRow,
} from "../../lib/sessionFinder";

/** The finder's rows: every live session, in the order the rail shows them,
 * each with what it is searched by — the name its row reads, its branch, its
 * task line (the purpose summary first) and the device it is on. */
export function finderRows(): (FinderRow & { state: HeadChip })[] {
  const ui = useUi.getState();
  const { rows: manual } = orderedInstances(instances(), ui.order);
  const byTitle = new Map(manual.map((r) => [r.title, r]));
  const rows =
    ui.railSort === "needs_you" ? inRailOrder([...byTitle.keys()], ui.railOrder).map((t) => byTitle.get(t)!) : manual;
  const self = queryClient.getQueryData<DevicesResponse>(["devices"])?.self?.host || "";
  return rows.map((inst) => {
    const ss = deriveSessionState(inst);
    return {
      title: inst.title,
      name: windowName(inst.title),
      branch: inst.branch || "",
      task: taskLineOf(inst).text,
      device: inst.device ? inst.device_label || inst.device : self,
      here: !inst.device,
      // The table's word and tone (lib/stateWords via flights/skyChip), the
      // rail chip's own: "Offline", not "Not running".
      state: headChip(ss, inst),
    };
  });
}

/** The focused session's entries, in palette order (the table holds what
 * each one says and when it applies). Pause and Resume never both apply;
 * Merge is last — the most consequential, and deliberately unbound. */
const PALETTE_ACTIONS: SessionActionId[] = [
  "rename",
  "move",
  "moveToDevice",
  "message",
  "queue",
  "askWorkers",
  "flock",
  "fastTrack",
  "split",
  "thread",
  "commit",
  "push",
  "pr",
  "viewPr",
  "ide",
  "duplicate",
  "branch",
  "hide",
  "popout",
  "showWindow",
  "dock",
  "resume",
  "wake",
  "pause",
  "sleep",
  "couldntDo",
  "close",
  "delete",
  "map",
  "diff",
  "merge",
];

/** Words people type for a verb whose label doesn't hold them. */
const ACTION_KEYWORDS: Partial<Record<SessionActionId, string>> = {
  popout: "pop out tear off detach separate window screen monitor",
  couldntDo: "failed could not did not finish gave up stuck try again later list",
  dock: "dock attach back main window grid",
  showWindow: "focus raise window pop out",
  askWorkers: "mindflock agents workers spawn team parallel flock request",
  flock: "mindflock agents workers spawn team parallel flock every prompt sticky",
};

/** The verbs that act outside this screen — git, a remote, ending a session:
 * listed, but never the Enter default (palette/paletteRank.ts). */
const OUTWARD = new Set<SessionActionId>(["commit", "push", "pr", "merge", "close", "delete", "pause"]);

/** The empty-query menu's order (`top`): what a person reaches for — after
 * the sessions that need you (NEEDS_TOP, below zero: always listed first). */
const NEEDS_TOP = -1;
const TOP = {
  new: 0,
  recent: 1, // + 0.1 per place in the MRU (the last three looked at)
  intake: 2,
  todo: 2.5,
  verify: 3,
  schedule: 4,
  setup: 5,
  settings: 6,
  tour: 7,
  shortcuts: 8,
};

/** The folder a session's "Copy folder path" copies (the row menu's rule):
 * its folder, else its path; "" when it has neither. */
export function copyPathOf(inst: { folder?: string; path?: string } | undefined | null): string {
  return inst?.folder || inst?.path || "";
}

/** What builds the palette's rows: the store, the config and extensions
 * caches, the keymap host. */
export interface PaletteSources {
  config: ReturnType<typeof useConfig>["data"];
  host: KeymapHost;
  extensions: ReturnType<typeof useExtensions>["data"];
}

/** Every command the palette offers right now, in its order. The palette
 * builds them while open; the voice assistant (lib/assistantHost) reads the
 * same rows with the palette closed — `snapshot.commands`, and `{do:
 * "command", label}` runs one. */
export function buildPaletteActions({ config, host, extensions }: PaletteSources): PaletteAction[] {
  const ui = useUi.getState();
  const caps = config?.caps ?? { git: true, tailscale: true, ticketing: true, github: true };
  const ideName = config?.ide_name || "Cursor";
  const acts: PaletteAction[] = [];
  // Order: New, then the places you open, then what acts on the focused
  // session, then Focus rows, then extensions — commands before sessions, so
  // an empty query reads as a menu rather than as the session list again.
  acts.push({ label: "New session…", hint: "Alt+N", top: TOP.new, run: () => newSession() });
  // The finder (lib/sessionFinder): this palette, sessions only.
  acts.push({
    label: "Find a session…",
    hint: "/",
    keywords: "search filter switch jump go to session name branch task device",
    keepOpen: true,
    run: () => usePaletteScope.setState({ scope: "sessions" }),
  });

  // --- Dialog openers ----------------------------------------------------
  // Each Intake tab gets its own entry: the queue you want is the thing you
  // have in mind, and typing "issues" should land on it directly rather than
  // on a dialog you then have to navigate.
  acts.push({
    label: "Incoming work…",
    hint: "Alt+I",
    top: TOP.intake,
    keywords: "intake sources tickets pull requests issues waiting to fly jira linear shortcut asana github",
    run: () => ui.openDialogFor("intake"),
  });
  // Your list (Decisions' tab; To-do folded into Decisions): your own
  // to-dos and notes. What waits on you is Decisions, below.
  acts.push({
    label: YOUR_LIST + "…",
    hint: "Alt+T",
    top: TOP.todo,
    keywords: "todo to do to-do list notes note my list your list add remind reminder follow-ups watching",
    run: () => openTodo(),
  });
  // Ideas (components/ideas): the backlog MindFlock starts by itself.
  acts.push({
    label: "Ideas…",
    keywords: "idea ideas backlog later someday dump free cycles pick up",
    run: () => ui.openDialogFor("ideas"),
  });
  acts.push({ label: "Incoming work: Tickets", keywords: "intake", run: () => ui.openDialogFor("intake", "tickets") });
  acts.push({ label: "Incoming work: GitHub PRs", keywords: "intake", run: () => ui.openDialogFor("intake", "prs") });
  acts.push({ label: "Incoming work: GitHub issues", keywords: "intake", run: () => ui.openDialogFor("intake", "issues") });
  acts.push({
    label: "Incoming work: Auto-start",
    hint: "what starts on its own",
    keywords: "intake",
    run: () => ui.openDialogFor("intake", "autostart"),
  });
  // Shared files: files, pictures and snippets every session can use
  // (components/hub). "hub" stays a keyword: its first name, still typed.
  acts.push({
    label: "Shared files…",
    hint: "Alt+H",
    keywords: "hub files share shared paste screenshot image picture snippet clipboard attach upload code reference",
    run: () => useHubUi.getState().setOpen(true),
  });
  // The other end of the same arc, so it sits with the Intake entries rather
  // than down among the settings screens.
  // Verify lives on the route now (docs/behaviors.md §4): both rows fly the
  // Sky; the words people learned still find them.
  acts.push({
    label: "Verify — next that needs you",
    hint: "Alt+V",
    top: TOP.verify,
    keywords: "verify behaviors check checklist test plan pushed changes work",
    run: () => openBehaviors({ next: true }),
  });
  acts.push({
    // The board's name is Verify's (its head, the Overview ⋯); the retired
    // word still finds it.
    label: "Show the Verify board",
    keywords: "verify behaviors board behaviors closed sessions other branches watched repositories",
    run: () => openBehaviors({ board: true }),
  });
  acts.push({
    label: "Schedule…",
    hint: "Alt+S",
    top: TOP.schedule,
    // "Templates…" was a second row for the same dialog; it is one name
    // now, and the word people learned still finds it (the keywords).
    keywords: "templates template cron recurring nightly timer daily weekly scheduled routes chains stops",
    run: () => ui.openDialogFor("schedule"),
  });
  // The lower bar's views (lib/viewMode; Ctrl+Y cycles Terminals → Routes
  // → Needs you): the ones you are not on, each on its own key.
  if (ui.view !== "grid")
    acts.push({ label: "Go to Terminals", keywords: "view panes terminals grid tabs talk", run: () => setView("grid") });
  if (ui.view !== "routes" && ui.view !== "sky")
    acts.push({ label: "Go to Routes", hint: "Alt+R", keywords: "view routes saved running by itself flights chains stops", run: () => openRoutesView() });
  if (ui.view !== "sky")
    acts.push({ label: "Go to the Canvas (Routes)", keywords: "view overview sky canvas routes chains lines bird board flock map flights", run: () => setView("sky") });
  // Decisions (lib/decisions): everything waiting on you, one card at a time.
  acts.push(
    ui.view === "decisions"
      ? { label: "Leave Needs you (back to Terminals)", hint: "Alt+J", keywords: "view decisions cards deck terminals grid", run: () => setView("grid") }
      : {
          label: "Needs you — everything waiting on you",
          hint: "Alt+J",
          keywords: "view decisions cards deck list approve reject steer swipe tinder needs you waiting inbox triage todo to do blocked answer check review ready",
          run: () => setView("decisions"),
        }
  );
  // Views in windows of their own (lib/popout), for another screen: out, or
  // (once out) back.
  if (viewPopoutSupported() || isViewPoppedOut("sky") || isViewPoppedOut("todo")) {
    for (const v of ["sky", "todo"] as const) {
      const name = v === "sky" ? "the Overview" : "Decisions";
      acts.push(
        isViewPoppedOut(v)
          ? { label: "Bring " + name + " back to the main window", keywords: "dock pop in window screen monitor" + (v === "sky" ? " sky" : ""), run: () => dockView(v) }
          : {
              label: "Open " + name + " in new window",
              hint: "Alt+O while it shows",
              keywords: "pop out tear off detach separate window screen monitor second display" + (v === "sky" ? " sky" : ""),
              run: () => popOutView(v),
            }
      );
    }
  }
  acts.push({
    label: "Saved routes…",
    hint: "on the Overview's shelf",
    keywords: "saved routes route saved chains chain stops shelf canvas new flights saved stops plan sky",
    run: () => ui.showFlyways(),
  });
  // The Sky's long-form guide (flights/SkyGuide): the sky shows it, so show
  // the sky first.
  acts.push({
    label: "Learn the Overview",
    hint: "the guide",
    keywords: "help how guide tutorial sky routes chains stops saved routes saved chains wait for me needs you bird keys",
    run: () => {
      setView("sky");
      openSkyGuide();
    },
  });
  // Customize and its tabs: the extras you opt into.
  acts.push({ label: "Customize…", hint: "choose sidebar bars and the pane header", run: () => ui.openDialogFor("customize") });
  acts.push({
    label: "Select sessions…",
    hint: "close, hide or delete several at once · Ctrl+click a row",
    run: () => ui.setBulkMode(true),
  });
  acts.push({ label: "Prompts…", hint: "manage saved prompts", run: () => ui.openDialogFor("prompts") });
  // A NEW template's form with its schedule on — it says template, because
  // that is what it makes ("Schedule a session…" still finds it).
  acts.push({
    label: "New scheduled template…",
    hint: "daily, weekdays, once or cron",
    keywords: "schedule a session recurring cron every day nightly weekly",
    run: () => ui.openDialogFor("schedule", "schedule"),
  });
  // Run now: a fresh session from a template, its task already sent —
  // one row per template that can start one on its own (it has a folder).
  for (const tpl of templatesNow()) {
    if (runProblem(tpl)) continue;
    acts.push({
      label: "Run template: " + tpl.name,
      hint: "fresh session, task sent",
      run: () => void runTemplateNow(tpl.name),
    });
  }
  acts.push({
    label: "Reopen last closed session",
    hint: "Ctrl+Shift+T",
    keywords: "undo close restore reopen recently closed",
    run: () => void undoLastClose(),
  });
  acts.push({ label: "Recently closed…", hint: "reopen or delete closed sessions", run: () => ui.openDialogFor("recent") });
  acts.push({ label: "Assistant instructions (agent file)…", run: () => ui.openDialogFor("assistant-agent") });
  if (caps.git)
    acts.push({
      label: "Zones…",
      hint: "keep-out paths per repo, and derived outputs",
      run: () => ui.openDialogFor("red-zones"),
    });
  acts.push({ label: "Open Settings", top: TOP.settings, run: () => openSettings() });
  acts.push({ label: "Open Doctor", run: () => host.openDoctor() });
  // The Router (lib/promptRouter): one box, each prompt to the right
  // session. Never for a guest (the server refuses one too).
  if (!config?.guest)
    acts.push({
      label: "Router…",
      hint: ROUTER_BLURB,
      keywords: "router route prompt send chat which session dispatch one box tell ask",
      run: () => openRouter(),
    });
  // Ask how something works (lib/helpAsk): the docs' answer and pointers at
  // the real UI. Never for a guest (the server refuses one too).
  if (!config?.guest)
    acts.push({
      label: "Ask how something works…",
      hint: "an answer from the docs, and where it is",
      keywords: "help how where question ask docs explain find learn what does",
      run: () => openAskHelp(),
    });
  acts.push({
    label: "Send feedback or report a problem…",
    hint: "to the MindFlock developers",
    keywords: "feedback bug issue report idea github problem broken suggest",
    run: () => openFeedback(),
  });
  acts.push({
    label: "Your devices",
    hint: "add a computer you own, or join one; settings sync",
    run: () => openSettings("devices"),
  });
  acts.push({
    label: "Your phone",
    hint: "the QR code and /m link",
    run: () => openSettings("mobile"),
  });
  acts.push({
    label: "People…",
    hint: "work with someone: invite them, or join their invite",
    run: () => openSettings("peer"),
    // The words a colleague uses ("let's pair", "join me") land here.
    keywords: "join pair pairing invite colleague teammate collaborate person someone peer share",
  });
  // ONE place for every code (lib/deviceActions.ts): Your devices'
  // paste box, which sends one of your devices' codes to Your devices and
  // someone's mfp1:/mfp2: invite to People. (A code typed
  // straight into this box gets its own entry at the top, below.)
  acts.push({
    label: "Paste a code…",
    hint: "join with a code from your other computer, or someone's invite",
    run: () => openDevicesFor({ focusPaste: true }),
  });
  acts.push({ label: "Open Setup checklist", top: TOP.setup, run: () => ui.openDialogFor("setup") });
  // One "Replay <X> tour" per tour (lib/tours); the Welcome one is on the
  // short menu. Found by "tour", "help", "how" or the surface's name.
  for (const id of TOUR_IDS) {
    const t = TOURS[id];
    acts.push({
      label: `Replay ${id === "welcome" ? "welcome" : t.title} tour`,
      hint: id === "welcome" ? "the three steps to your first session" : `how ${t.title} works`,
      keywords: "tour help how guide tutorial walkthrough show me around " + t.title.toLowerCase(),
      top: id === "welcome" ? TOP.tour : undefined,
      // People is a Settings screen, not a top-bar dialog: its own replay.
      run: () => (id === "people" ? replayPeopleTour() : replayTour(id)),
    });
  }
  acts.push({ label: "What's new", hint: "this release's new features", keywords: "release new features update version help", run: () => openWhatsNew() });
  acts.push({ label: "Toggle sidebar", hint: "Ctrl+B", run: () => ui.toggleSidebar() });
  acts.push({ label: "Keyboard shortcuts", hint: "?", top: TOP.shortcuts, run: () => host.toggleShortcuts() });

  // --- The focused session's verbs ---------------------------------------
  // Labels, shortcuts and enable rules come from the session action table
  // (lib/sessionActionTable) — the same rows the sidebar › menu and the
  // Ctrl+K chords read. Only what applies right now is listed: an entry
  // that only explains why not is noise in a launcher — except where the
  // table says the reason IS worth saying (`why`, e.g. Branch outside git):
  // listed with the reason as its hint, never the Enter default, and
  // running it raises that reason as an error card.
  const { rows: manualRows } = orderedInstances(instances(), ui.order);
  // Under the rail's "Needs you first" the Focus rows follow the rail as it is
  // on screen (railOrder), not the drag order behind it.
  const byTitle = new Map(manualRows.map((r) => [r.title, r]));
  const rows =
    ui.railSort === "needs_you"
      ? inRailOrder([...byTitle.keys()], ui.railOrder).map((t) => byTitle.get(t)!)
      : manualRows;
  const t = ui.focused;
  if (t) {
    // Every session is named the way its rail row reads (the rename, else
    // the ticket/PR label) — never its raw title.
    const name = windowName(t);
    const c = actionCtx(t, { inst: rows.find((r) => r.title === t), caps, ideName });
    for (const id of PALETTE_ACTIONS) {
      const why = sessionAction(id).enabled(c) ? "" : sessionAction(id).why?.(c) || "";
      if (why) {
        acts.push({
          label: `${actionLabel(id, c)} — ${name}`,
          hint: actionHint(id, c),
          outward: true,
          run: () => runChordAction(id, t),
        });
        continue;
      }
      if (!sessionAction(id).enabled(c)) continue;
      acts.push({
        label: `${actionLabel(id, c)} — ${name}`,
        hint: actionHint(id, c),
        keywords: ACTION_KEYWORDS[id],
        outward: OUTWARD.has(id),
        run: () => sessionAction(id).run(t),
      });
      // The Map's own way in to one file: open it on the focused session.
      // (Its find box takes "/" once the Map has the keyboard.)
      if (id === "map")
        acts.push({
          label: `Find file on map… — ${name}`,
          hint: "opens its Map's find box",
          keywords: "search file path locate code map",
          run: () => useUi.getState().openMap(t, { section: "search" }),
        });
    }
    // The row menu's Copy folder path, for the focused session.
    const folder = copyPathOf(c.inst);
    if (folder)
      acts.push({
        label: `Copy folder path — ${name}`,
        hint: folder,
        keywords: "copy path folder directory worktree clipboard",
        run: () =>
          void copyText(folder).then((ok) => {
            if (ok) toast("Copied path");
          }),
      });
  }

  // --- Focus rows: every session under the name its rail row shows, with
  // its state's own word. What needs you leads the empty-query menu, in the
  // bell's order (lib/needsYou).
  const needs = needsYouNow();
  for (const inst of rows) {
    const recent = ui.mru.indexOf(inst.title);
    const need = needs.indexOf(inst.title);
    const ss = deriveSessionState(inst);
    acts.push({
      label: "Focus: " + windowName(inst.title),
      state: headChip(ss, inst),
      top: need >= 0 ? NEEDS_TOP + need / 100 : recent >= 0 && recent < 3 ? TOP.recent + recent / 10 : undefined,
      run: () => selectSession(inst.title, { open: true }),
    });
  }
  // Extensions (Addon API v3): every command of every ENABLED extension,
  // under the manifest's palette title ("Database: Explorer" style). Listing
  // needs no extension code — a declarative command opens its surface from
  // the manifest alone, and the rest activate the module on first run.
  for (const ext of extensions || []) {
    if (!ext.enabled) continue;
    for (const cmd of ext.extension.commands) {
      acts.push({
        label: cmd.title || cmd.id,
        hint: ext.label,
        run: () => void runCommand(ext.id, cmd.id),
      });
    }
  }
  return acts;
}

export function CommandPalette({ host }: { host: KeymapHost }) {
  const open = useUi((s) => s.openDialog === "palette");
  const closeDialog = useUi((s) => s.closeDialog);
  const { data: config } = useConfig();
  // Same cache the sidebar bars and Settings → Extensions read; no fetch of
  // its own.
  const { data: extensions } = useExtensions();
  const [query, setQuery] = useState("");
  const [sel, setSel] = useState(0);
  // "sessions": opened as the session finder (lib/sessionFinder) — back to
  // the full palette whenever it closes, so Ctrl+P is always all of it.
  const scope = usePaletteScope((s) => s.scope);
  const finding = scope === "sessions";
  // The empty query is a short menu; "All commands…" opens the full index.
  const [showAll, setShowAll] = useState(false);
  // Bumped when the Templates list lands or changes, so "Run template: …"
  // rows follow it (the first paint uses the cached/mirrored list).
  const [tplVersion, setTplVersion] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  // Past sessions matching the query (lib/sessionSearch.ts): fetched after a
  // pause in typing, only for MIN_QUERY+ characters; `searchFor` is the query
  // the answer belongs to, so a late reply for an older query is dropped.
  const [searched, setSearched] = useState<{ q: string; res: SearchResponse } | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchTick, setSearchTick] = useState(0);

  useEffect(() => {
    const q = query.trim();
    if (!open || finding || q.length < MIN_QUERY) {
      setSearched(null);
      setSearching(false);
      return;
    }
    let live = true;
    setSearching(true);
    const t = setTimeout(() => {
      searchSessions(q)
        .then((res) => live && setSearched({ q, res }))
        .catch(() => live && setSearched(null))
        .finally(() => live && setSearching(false));
    }, 250);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [open, finding, query, searchTick]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setSel(0);
      setShowAll(false);
      setTimeout(() => inputRef.current?.focus(), 0);
    } else resetPaletteScope();
  }, [open]);
  // Switched to the finder while open ("Find a session…"): a fresh box.
  useEffect(() => {
    if (!open || !finding) return;
    setQuery("");
    setSel(0);
    inputRef.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finding]);

  useEffect(() => {
    if (!open) return;
    const bump = () => setTplVersion((v) => v + 1);
    document.addEventListener(TEMPLATES_CHANGED, bump);
    void ensureTemplates().catch(() => {});
    return () => document.removeEventListener(TEMPLATES_CHANGED, bump);
  }, [open]);

  // The finder's rows, built when it opens (the instances cache).
  const sessions = useMemo(() => (open && finding ? finderRows() : []), [open, finding]);

  const actions = useMemo<PaletteAction[]>(() => {
    if (!open || finding) return [];
    return buildPaletteActions({ config, host, extensions });
    // tplVersion: the Templates list landed or changed (templatesNow()).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, finding, config, host, extensions, tplVersion]);

  const filtered = useMemo(() => {
    // The finder: live sessions only, best match first — the ones that need
    // you first while nothing is typed (the bell's order).
    if (finding) {
      // More than one device: every row names its own ("This device" too).
      const many = finderManyDevices(sessions);
      return findSessions(sessions, query, needsYouNow()).map(
        (r): PaletteAction => ({
          label: r.name,
          sub: finderSub(r, many) || undefined,
          state: r.state,
          run: () => selectSession(r.title, { open: true }),
        })
      );
    }
    const out = rankActions(actions, query, {
      showAll,
      allRow: (n) => ({
        label: "All commands…",
        hint: n + " — or type to search",
        keepOpen: true,
        run: () => setShowAll(true),
      }),
    });
    // What the commands and sessions themselves matched (before the Settings
    // rows and the code row join): "New session: <text>" leads when it is 0.
    const commandHits = out.length;
    // Settings rows ("Settings → GitHub") go right after the commands whose
    // own names contain what was typed, before looser matches.
    if (query.trim()) {
      const direct = out.filter((a) => {
        const s = fuzzyScore(query, a.label);
        return s >= 0 && s < 1000;
      }).length;
      out.splice(direct, 0, ...settingsActions(query));
    }
    // The query IS a code (pasted straight into the palette): joining with
    // it is the first thing offered, routed by its format.
    // Second, not first, when a command's own name contains the query: "run
    // template" reads as a device name + an 8-letter code too, and Enter must
    // run the command that was typed, not try to join.
    const code = paletteCode(query);
    const named = out.some((a) => fuzzyScore(query, a.label) >= 0 && fuzzyScore(query, a.label) < 1000);
    if (code.kind)
      out[named ? "push" : "unshift"]({
        label:
          code.kind === "anywhere"
            ? "Join your devices with this code"
            : "Join with " + (code.kind === "peer" ? "invite " : "code ") + code.code,
        hint: code.kind === "peer" ? "another person · People" : "your devices",
        run: () => void routePastedCode(query),
      });
    // "New session: <text>" after everything that matched — first when no
    // command or session did and Settings only found a term inside the
    // sentence ("retry logic" holds "log"), so Enter on a task nothing knows
    // opens New with it — and before the past sessions, so their late answer
    // never moves it. (A code gets no create row: newSessionRow.)
    const create = newSessionRow(query, (text) => useUi.getState().openNewWith(text, { batch: false }));
    if (create) {
      if (!commandHits && !settingsMatchStrong(query)) out.unshift(create);
      else out.push(create);
    }
    // Past sessions go last: commands and live sessions answer first, and a
    // search that is still on its way never moves the highlighted row.
    const res = searched && searched.q === query.trim() ? searched.res : null;
    for (const row of searchRows(query, res, searching)) {
      out.push({
        label: row.label,
        sub: row.sub,
        hint: row.hint,
        keepOpen: row.keepOpen,
        run: () => {
          if (row.kind === "enable")
            void setSearchEnabled(true)
              .then(() => {
                toast("Session search is on. The first index takes a few minutes.");
                setSearchTick((n) => n + 1);
              })
              .catch((err) => toast("Couldn't turn on session search: " + (err as Error).message));
          else if (row.kind === "hit" && row.hit) openPastSession({ target: { key: row.hit.key }, hit: row.hit });
          else setSearchTick((n) => n + 1);
        },
      });
    }
    return out;
  }, [actions, finding, sessions, query, showAll, searched, searching]);

  useEffect(() => {
    if (sel >= filtered.length) setSel(Math.max(0, filtered.length - 1));
  }, [filtered.length, sel]);

  // ↑/↓ past the list's edge: keep the highlighted row in view.
  const listRef = useRef<HTMLUListElement | null>(null);
  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>("#palette-opt-" + sel)?.scrollIntoView?.({ block: "nearest" });
  }, [sel]);

  // The Past session dialog lives here because the palette is always
  // mounted; it draws in a portal, so it outlives the palette closing.
  // Same position (a fragment's first child) open or closed, so React keeps
  // the dialog's state when the palette closes under it.
  if (!open)
    return (
      <>
        <PastSessionDialog />
      </>
    );

  const run = (a: PaletteAction | undefined) => {
    if (!a) return;
    if (a.keepOpen) {
      a.run();
      setSel(0);
      return;
    }
    closeDialog();
    a.run();
  };

  return (
    <>
      <PastSessionDialog />
      <Modal id="palette" onClose={closeDialog}>
        <div id="palette-panel">
          <input
            id="palette-input"
            ref={inputRef}
            type="text"
            role="combobox"
            aria-label={finding ? "Find a session" : "Command or session"}
            aria-expanded="true"
            aria-controls="palette-list"
            aria-autocomplete="list"
            aria-activedescendant={filtered.length ? "palette-opt-" + sel : undefined}
            placeholder={finding ? "Find a session — name, branch, task or device…" : "Type a command or session name…"}
            autoComplete="off"
            spellCheck={false}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSel(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setSel((s) => Math.min(filtered.length - 1, s + 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setSel((s) => Math.max(0, s - 1));
              } else if (e.key === "Enter") {
                e.preventDefault();
                run(filtered[sel]);
              }
            }}
          />
          <ul id="palette-list" role="listbox" aria-label={finding ? "Sessions" : "Commands"} ref={listRef}>
            {filtered.map((a, i) => (
              <li
                key={a.label + i}
                id={"palette-opt-" + i}
                role="option"
                aria-selected={i === sel}
                className={"palette-item" + (i === sel ? " selected" : "")}
                onMouseMove={() => setSel(i)}
                onClick={() => run(a)}
              >
                {a.sub ? (
                  <span className="palette-text">
                    <span className="palette-label">{a.label}</span>
                    <span className="palette-sub">{a.sub}</span>
                  </span>
                ) : (
                  <span className="palette-label">{a.label}</span>
                )}
                {a.state && (
                  <StateChip
                    label={a.state.label}
                    tone={a.state.tone as StateTone}
                    size="sm"
                    title={a.state.title || undefined}
                    className="palette-state"
                  />
                )}
                {a.hint && <span className={"palette-hint" + (isKeyHint(a.hint) ? "" : " is-desc")}>{a.hint}</span>}
              </li>
            ))}
            {!filtered.length && (
              <li className="palette-empty muted" role="option" aria-disabled="true" aria-selected={false}>
                {finding ? "No session matches" : "No matching commands"}
              </li>
            )}
          </ul>
        </div>
      </Modal>
    </>
  );
}
