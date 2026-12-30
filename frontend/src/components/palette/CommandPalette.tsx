/** The commands: every UI action, as the top box lists them under
 * Commands (components/omnibox/TopBox, SPEC §5.6) and the voice assistant
 * reads them (lib/assistantHost). The command palette's own window retired
 * into the top box (T-020); this file is its catalogue: `buildPaletteActions`
 * (the rows, in order) and `finderRows` (every live session, as the top box
 * finds them). Ranking is palette/paletteRank.ts. */

import { useHubUi } from "../../lib/hub";
import { newSession, openRoutesView, setView, shownPage } from "../../lib/viewMode";
import { useConfig, useExtensions } from "../../state/queries";
import { useUi } from "../../state/store";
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
import { headChip, type HeadChip } from "../flights/skyChip";
import { needsYouNow } from "../../lib/needsYou";
import { inRailOrder } from "../../lib/railSort";
import { openDevicesFor } from "../../lib/deviceActions";
import { fuzzyScore, type PaletteAction } from "./paletteRank";

export { fuzzyScore };
import { openSettings } from "../../lib/openSettings";
import { runProblem, templatesNow } from "../../lib/templates";
import { runTemplateNow } from "../../lib/templateRun";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { SHOW_WELCOME_AGAIN, showWelcome } from "../onboarding/WelcomeTour";
import { openSkyGuide } from "../flights/SkyGuide";
import { openWhatsNew } from "../whatsNew/WhatsNew";
import { openFeedback } from "../../lib/feedback";
import { openAskHelp } from "../../lib/helpAsk";
import { openRecentlySent } from "../omnibox/placer";
import { openTodo, YOUR_LIST } from "../../lib/todoHub";
import { queryClient } from "../../state/queries";
import type { DevicesResponse } from "../../api/types";
import { taskLineOf } from "../sidebar/TaskLine";
import { usePaletteScope, type FinderRow } from "../../lib/sessionFinder";
import { reportsActions } from "../reports/actions";
import { projectsActions } from "../projects/actions";

/** The finder's rows: every live session, in the order the rail shows them,
 * each with what it is searched by — the name its row reads, its branch, its
 * task line (the purpose summary first) and the device it is on. */
export function finderRows(): (FinderRow & { state: HeadChip })[] {
  const ui = useUi.getState();
  const { rows: manual } = orderedInstances(instances(), ui.order);
  const byTitle = new Map(manual.map((r) => [r.title, r]));
  const rows =
    ui.railSort !== "manual" ? inRailOrder([...byTitle.keys()], ui.railOrder).map((t) => byTitle.get(t)!) : manual;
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
  "herdr",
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
    keywords: "search filter switch jump go to session name branch task computer device",
    keepOpen: true,
    run: () => usePaletteScope.setState({ scope: "sessions" }),
  });

  // --- Dialog openers ----------------------------------------------------
  // Each Intake tab gets its own entry: the queue you want is the thing you
  // have in mind, and typing "issues" should land on it directly rather than
  // on a dialog you then have to navigate.
  acts.push({
    label: "Incoming…",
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
  acts.push({ label: "Incoming: Tickets", keywords: "intake", run: () => ui.openDialogFor("intake", "tickets") });
  acts.push({ label: "Incoming: Pull requests", keywords: "intake", run: () => ui.openDialogFor("intake", "prs") });
  acts.push({ label: "Incoming: Issues", keywords: "intake", run: () => ui.openDialogFor("intake", "issues") });
  acts.push({
    label: "Incoming: Auto-start",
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
    label: "Go to the next Verify stop that needs you",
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
  // → Needs you): the ones you are not on, each on its own key. On Incoming
  // or Settings you are on none of them, even the one under the page.
  const shown = shownPage();
  if (shown !== "grid")
    acts.push({ label: "Go to Terminals", keywords: "view panes terminals grid tabs talk", run: () => setView("grid") });
  if (shown !== "routes" && shown !== "sky")
    acts.push({ label: "Go to Routes", hint: "Alt+R", keywords: "view routes saved running by itself flights chains stops", run: () => openRoutesView() });
  if (shown !== "sky")
    acts.push({ label: "Go to the Canvas (Routes)", keywords: "view overview sky canvas routes chains lines bird board flock map flights", run: () => setView("sky") });
  // Projects (components/projects): the list and each project; then its
  // Numbers tab, which is Reports (components/reports).
  acts.push(...projectsActions());
  acts.push(...reportsActions());
  // Decisions (lib/decisions): everything waiting on you, one card at a time.
  acts.push(
    shown === "decisions"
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
      const name = v === "sky" ? "the Canvas" : "Needs you";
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
    hint: "in Routes › Saved",
    keywords: "saved routes route saved chains chain stops shelf canvas new flights saved stops plan sky",
    run: () => ui.showFlyways(),
  });
  // The Sky's long-form guide (flights/SkyGuide): the sky shows it, so show
  // the sky first.
  acts.push({
    label: "Learn the Canvas",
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
  // A new schedule's form (every kind: daily, weekdays, once, cron). SPEC
  // §17.4: "templates" is no word of the UI, so it says task; the words
  // people learned (template, schedule a session) still find it.
  acts.push({
    label: "Schedule a task…",
    hint: "daily, weekdays, once or cron",
    keywords: "new scheduled template schedule a session recurring cron every day nightly weekly",
    run: () => ui.openDialogFor("schedule", "schedule"),
  });
  // Run now (SPEC §16's word on every schedule card): a fresh session from a
  // saved setup, its task already sent — one row per one that can start on
  // its own (it has a folder). "template" still finds them.
  for (const tpl of templatesNow()) {
    if (runProblem(tpl)) continue;
    acts.push({
      label: "Run now: " + tpl.name,
      hint: "fresh session, task sent",
      keywords: "run template saved setup",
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
  // What the top box and the work box sent (omnibox/placer), shown in the
  // top box itself: each with Send again and Wrong one?. Never for a guest
  // (the server refuses one too).
  if (!config?.guest)
    acts.push({
      label: "Recently sent…",
      hint: "what you sent to your sessions, to send again or elsewhere",
      keywords: "router route prompt send sent history chat which session dispatch wrong one again",
      keepOpen: true,
      run: () => openRecentlySent(),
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
  // Its keywords keep the old words findable (the screen was "Your devices").
  acts.push({
    label: "Your computers",
    hint: "add a computer you own, or join one; settings sync",
    keywords: "your devices device devices this device add a device computers" /*w:old*/,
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
  // The one welcome card (the only tour, SPEC §10.3), on the short menu.
  acts.push({
    label: SHOW_WELCOME_AGAIN,
    hint: "the first-session card and its one-minute look around",
    keywords: "tour help how guide tutorial walkthrough show me around welcome",
    top: TOP.tour,
    run: () => showWelcome(),
  });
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
  // Under any order but the drag order the Focus rows follow the rail as it
  // is on screen (railOrder), not the drag order behind it.
  const byTitle = new Map(manualRows.map((r) => [r.title, r]));
  const rows =
    ui.railSort !== "manual"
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
