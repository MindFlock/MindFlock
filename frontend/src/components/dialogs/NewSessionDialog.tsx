/** New-session dialog (ports section 16 + the new-form submit from section
 * 17 + the J4 preset row). Two pages, as in v0.7.
 *
 * Every opening lands on page 1, a compact card with one question — "What do
 * you want to work on?" — and three buttons in increasing order of
 * commitment: "Set it up myself instead" (the full form, empty, no model
 * turn), "Review details first ↵" (the model reads the sentence and fills the
 * form in for review; Enter in the box does this) and "Create session" (reads
 * it and creates straight away). Intake's "Start together…" opens the same
 * page as a list, one session per line or ticket.
 *
 * Page 2 is the full form, with ← Back to the sentence: the Templates strip
 * (one server-side list, managed in Incoming › Scheduled), Name pre-filled with the
 * template, agent and account the last session in that folder used (lib/store's
 * last-used memory) so Name → Enter creates with no model turn, then the folder
 * browser, Runs on, Fast-track, prompt presets, the Git & workspace fold with
 * its Base branch picker, and per-session launch flags behind progressive
 * disclosure. */

import { Icon } from "../../icons";
import { noteServerHome, pathLeaf, splitPath } from "../../lib/serverPaths";
import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";
import type { Config, PlanAnswer, RepoBranches } from "../../api/types";
import { routeForNew, useProjectRoute } from "../../lib/projectRoute";
import { dropLanding } from "./newSession/landing";
import {
  refreshConfig,
  queryClient,
  useAuthProfiles,
  useConfig,
  useDevices,
  useFlightKinds,
  useFlightPlans,
  useInstances,
} from "../../state/queries";
import { api } from "../../api/client";
import { RoutePickerView } from "../routes/RoutePicker";
import { NewWorkHead, NewWorkWindow, SHORT_HERE, type RecentSent } from "../work/NewWorkWindow";
import { overMaxWords, useManyLines, useRoom } from "../work/ManyLines";
import { BoxTools, SaveSetupRow, SavedSetupsChip, keepEntries, setupNameProblem } from "../work/SavedSetups";
import { NewTicketPane } from "./NewTicketPane";
import { Dialog, ModalFocus, trapTab } from "../ui/Dialog";
import { openFolderPicker } from "../../lib/folderPicker";
import { Picker } from "../ui/Picker";
import { hereSession } from "../bars/items/memory/MemoryPopover";
import { memoryConfirmDeps, sleptLine, type Elsewhere } from "../../lib/memoryConfirm";
import { accountFace, roomPickFor, shownProfile } from "../../lib/nextWithRoom";
import { scheduleName, type ScheduleFields } from "../work/WorkBox";
import { scheduleBody, scheduleFromText, scheduledLine } from "../work/quickSchedule";
import { scheduledActions } from "../work/scheduledToast";
import { loadSent, recentFirst } from "../omnibox/placer";
import type { MenuEntry } from "../ui/Menu";
import {
  NEW_PURPOSE,
  NEW_PURPOSE_PLAIN,
  NEW_TITLE,
  addressedAll,
  addressedBody,
  defaultRouteFor,
  newRouteWhy,
  routeName as routeNameOf,
  routeWhose,
  sendInsteadText,
  startNote,
  unknownName,
  sentToWords,
  type BoxMatch,
} from "./newSession/startWords";
import {
  deviceApi,
  deviceLabel,
  startableDevices,
} from "../../lib/devices";
import { AUTO, askedHereBody, autoLine, autoTaskText, placementApi, type PlacementDecision } from "../../lib/placement";
import { tokenize } from "./FlagChips";
import {
  forgetNewSessionProfile,
  lastNewSessionChoice,
  useUi,
} from "../../state/store";
import {
  PRESETS_CHANGED,
  loadUserPresets,
  type Preset,
} from "../../lib/presets";
import {
  ensureTemplates,
  saveTemplate,
  templatesNow,
  templatesTarget,
  type Template,
} from "../../lib/templates";
import { runTemplateNow } from "../../lib/templateRun";
import { SignInWindow } from "./AgentSignIn";
import { notifyConnectionsChanged } from "../settings/screens/Connections";
import { toast } from "../../lib/toast";
import { openSettings } from "../../lib/openSettings";
import { errMsg } from "../../lib/format";
import { useFileDropTextarea } from "../../lib/fileDropTextarea";
import { SplitCheck } from "./SplitCheck";
import { useRunDraft } from "./NewList";
import { LaneRoutePicker } from "../routes/LaneRoutePicker";
import { ASK_FIRST_DESC, ASK_FIRST_LABEL, askFirstApplies } from "../../lib/laneActions";
import { LANE_ORDER, laneOfRoute, routeOfLane } from "../../lib/autopilot";
import { MAX_TITLE_LEN, PR_FALLBACK_HINT, hasPrSupport } from "../../lib/sessionActions";
import { agentName } from "../../lib/agentNames";
import { splitGate } from "../../lib/playbooks";
import {
  SERVER_NO_SPLIT,
  teamRunCaps,
  type Lane,
} from "../../lib/laneActions";
import {
  SPLIT_DEFAULT,
  clampSplit,
  summarySentence,
} from "../../lib/runStart";
import { newSessionSubmit, type AtPress, type ManyStart } from "../../lib/newSessionSubmit";
import {
  GENERAL_SAYS,
  GUESS_DEBOUNCE_MS,
  guessMayApply,
  shouldGuess,
  type PlaceChip,
  type PlaceGuess,
} from "../../lib/placeGuess";
import { batchTasks, otherPlace, useLineGuesses, type LinePick } from "../../lib/linePlaces";
import { GeneralPlace, WhereRow } from "./newSession/WhereRow";
import {
  DESCRIBE_MAX_CHARS,
  FOLDER_INIT,
  SUBMIT_ARM_MS,
  leafName,
  advancedSummary,
  caretToEnd,
  keptStill,
  selectAllText,
  homeOrAbove,
  homeRelative,
  shortPath,
  prNeedsGithubReason,
  PLAN_FOLDER_NONE,
  cancelPlanRun,
  ctrlEnterAction,
  folderReducer,
  mayTakeOpeningFocus,
  newFolderBlockReason,
  newFolderGate,
  planFolderReducer,
  planGatePath,
  planNoteFor,
  provisionBlockReason,
  rememberedProfileVerdict,
  worktreeClampReason,
  agentMissingReason,
  agentPickNote,
  agentSignedOutLine,
  agentSwapLine,
  readyAgentFor,
  hasTypedDraft,
  newSessionResume,
  openingMode,
  plannedName,
  sessionsInRepo,
  takenNames,
  preferInstalled,
  agentModelChoices,
  effectiveProfileId,
  remoteBranchName,
  sessionsInFolder,
  templateFromForm,
  templateNameTaken,
  type InstalledMap,
  type PlanRun,
  type Provider,
  type RepoSuggestion,
} from "./newSession";
import { DescribeSection, describeFlow, useDescribeFocus } from "./newSession/DescribeSection";
import { TemplatesStrip, templateFiller } from "./newSession/TemplatesStrip";
import {
  FolderAids,
  FolderField,
  MissingFolderRow,
  matchPicker,
  useFolderLookups,
  type FolderCheck,
} from "./newSession/FolderPicker";
import { AgentFields, ModelRow, accountSetter } from "./newSession/AgentAccount";
import { GitOptions, PlainFolderAsk, WorksIn, nameClashText, useBaseBranches, type PlainAskProps } from "./newSession/WorkspaceFold";
import { PlanFirstRow, TaskField } from "./newSession/PromptFold";
import { LaunchFold } from "./newSession/LaunchFold";
import { ContinueThere, noteStartedAnyway } from "./newSession/ContinueThere";
import { FooterActions, SaveTemplateRow } from "./newSession/FooterActions";
import { folderErrorText } from "./newSession/folderErrors";
import { useExperiment } from "../../lib/experiments";
import { leavePageOver } from "../../lib/viewMode";

/** The full form's fold. The form is what New's "More options" opens, so
 * the fold inside it is named for what it holds, never a second "More
 * options" (first-time judge, finding 9); the Route row sits above it. */
export const FOLD_WORDS = "Name, model, templates and more";

// The pure half (reducers, gates, the fast path's Enter rule) lives in
// newSession.ts; re-exported so every name this module ever exported still is.
export * from "./newSession";

export function NewSessionDialog() {
  const open = useUi((s) => s.openDialog === "new-session");
  // Incoming › Scheduled's "+ Schedule a task": New with "Schedule it
  // instead…" already chosen.
  const scheduleFirst = useUi((s) => s.openDialog === "new-session" && s.dialogTarget === "schedule");
  const closeDialog = useUi((s) => s.closeDialog);

  // The route the session starts on (SPEC §8.4.1): a saved route's id,
  // builtin:* or builtin:lane-*, "none" = Just the agent. Preselected from
  // Settings' "Default route for new sessions" (config.default_route) on
  // every fresh opening until the person picks one — never a repository's
  // saved 0.x value. It rides on the create (`plan`), so there is no second
  // call after it.
  const [route, setRouteState] = useState("none");
  const routeTouched = useRef(false);
  /** The running session the box's words match with confidence (POST
   * /api/work/destinations, place "new"), for "This looks like …'s work". */
  const [boxMatch, setBoxMatch] = useState<BoxMatch | null>(null);
  /** "Recently sent": the last tasks sent (GET /api/router's history). */
  const [recent, setRecent] = useState<RecentSent[]>([]);
  /** A send, an idea or a schedule from page 1 is on its way. */
  const [keeping, setKeeping] = useState(false);

  const [title, setTitle] = useState("");
  const [program, setProgram] = useState("");
  const [providers, setProviders] = useState<Provider[]>([]);
  const [prompt, setPrompt] = useState("");
  // WHERE, beside the folder: a General session (no repo, no git — "Ask or do
  // anything on this computer") and the place MindFlock guessed from the task
  // (lib/placeGuess). `placePicked`: the person chose a place themselves (a
  // Where chip, the General door), so the guess stops moving the form.
  const [general, setGeneral] = useState(false);
  const [placeGuess, setPlaceGuess] = useState<PlaceGuess | null>(null);
  const [guessing, setGuessing] = useState(false);
  const placePicked = useRef(false);
  /** The form's guess moved the folder (or to General): where it was
   * before, so the next opening puts it back (a guess never sticks). */
  const guessMoved = useRef<{ path: string; general: boolean } | null>(null);
  /** Lines the person put in a project of their own (lib/linePlaces), by
   * the line's words. */
  const [linePicks, setLinePicks] = useState<Record<string, LinePick>>({});
  // Drop a file on the prompt box and its uploaded path is spliced in at the
  // caret. No session exists yet on this form, so the bytes land in
  // ~/.mindflock/pastes and the agent is handed an absolute path.
  //
  // The drop zone is the dialog CARD, and the same ref goes on both of them —
  // they are mutually exclusive, and each contains exactly one textarea for the
  // helper to find (the prompt here, the brief on the ticket tab). A callback
  // ref, not a useRef object, because the cards mount and unmount as the tab
  // changes and an effect bound once would bind to whichever was showing first.
  const dropZoneRef = useFileDropTextarea({
    // Only reached when the card holds no textarea — page 1, where the only
    // field is the one-sentence describe box and the prompt fold does not exist
    // yet. The path goes into THAT box, because it is the one on screen: an
    // earlier version appended to the prompt instead, which was correct and
    // completely invisible — you dropped a file, the cue flashed, and the
    // sentence field sat there empty as though nothing had happened.
    onInsert: (text) =>
      setDescribe((prev) => {
        const next = (prev && !/\s$/.test(prev) ? prev + " " : prev) + text + " ";
        return next.length > DESCRIBE_MAX_CHARS ? next.slice(0, DESCRIBE_MAX_CHARS) : next;
      }),
  });
  const [launchArgs, setLaunchArgs] = useState("");
  const [provision, setProvision] = useState(false);
  const [strategy, setStrategy] = useState("worktree");
  // A separate worktree is the default: a session on its own branch can't
  // overwrite another's edits. "This folder directly" is one click away.
  const [inPlace, setInPlace] = useState(false);
  const [initRepo, setInitRepo] = useState(false);
  // The box holds a draft kept from the last opening (a Cancel, Esc, ×): one
  // small line says so, with Clear (wave 1.20, N8).
  const [keptLine, setKeptLine] = useState(false);
  // That draft's words, and whether this opening selects them (judge 4
  // daily 9: typing replaces a kept draft instead of running onto it).
  const keptText = useRef("");
  const keptSelect = useRef(false);
  // A folder that is not a git project, gone on with anyway ("Go on anyway",
  // wave 1.20 N5): the folder it was said for. Another folder asks again.
  const [plainOk, setPlainOk] = useState("");
  // Plan first: the launch prompt also asks the agent to list every file it
  // means to touch (with intent) and wait — the Map tab turns that list into
  // ghost tiles and blast arms you can red-zone before a single edit.
  const [planFirst, setPlanFirst] = useState(false);
  // "Let it split into up to N workers if it's worth it" (page 1 only): the
  // start becomes an optional split run — MindFlock creates one session whose
  // agent decides; a split's workers are proposed, approved, started and
  // merged back by the server. See SplitCheck.
  const [split, setSplit] = useState(false);
  const [maxPieces, setMaxPieces] = useState(SPLIT_DEFAULT);
  // Opened as a BATCH (Intake's "Start together…"): the box is a list, one
  // session per line or ticket. Typing never makes one — every other box is
  // one prompt.
  const [batch, setBatch] = useState(false);
  /** The list mode's "tasks start in" browser is open (page 1). */
  const [runBrowse, setRunBrowse] = useState(false);
  const [error, setError] = useState("");
  // "Git & workspace" starts OPEN — hiding those choices behind a click had
  // people launch with the wrong strategy rather than discover it, and they
  // are the settings this dialog exists to set. Launch flags stay
  // CLOSED: extra CLI flags are a per-session rarity, and the card is sized
  // for the form without them. Either fold's state is remembered for the life
  // of the dialog.
  const [advancedOpen, setAdvancedOpen] = useState(true);
  const [launchOpen, setLaunchOpen] = useState(false);
  /** More options → "Advanced": what a first-hour session can't use yet
   * (ask-first, auto-split, provisioning, plan first, base branch, launch
   * flags). Shut by default, its own summary naming what is inside. */
  const [deepOpen, setDeepOpen] = useState(false);
  /** "Create this folder": in flight, and why the last one failed. */
  const [mkBusy, setMkBusy] = useState(false);
  const [mkError, setMkError] = useState("");
  // The Task box is always on the form now (it is what a session is for), so
  // the plan and submit code's "open the Prompt fold" has nothing to open.
  const setPromptOpen: Dispatch<SetStateAction<boolean>> = () => {};
  const [templates, setTemplates] = useState<Template[]>([]);
  const [activeTemplate, setActiveTemplate] = useState("");
  /** Base branch for a NEW WORKTREE: "" = whatever the server would pick (the
   * folder's checked-out branch — shown in the picker's first row). Sent as
   * base_ref + base_branch only when chosen, and only for a plain worktree
   * session: the server refuses it for in-place and provisioned ones. */
  const [baseBranch, setBaseBranch] = useState("");
  /** The remote-tracking base for which "Work on x itself" was chosen ("" =
   * a new branch). Keyed by the pick, so any other pick reads as the default
   * without a reset of its own. */
  const [continueOn, setContinueOn] = useState("");
  /** GET /api/repos/branches for the folder in the field; null until asked. */
  const [branches, setBranches] = useState<RepoBranches | null>(null);
  // The one-sentence door at the top of the body: what the user typed, whether
  // a model turn is in flight, and whether that turn has gone on long enough
  // that the ring alone stops reading as progress. Deliberately NOT wired to
  // anything the form submits — the sentence's only output is the fields
  // applyPlan writes, and it is kept only so the box still shows it afterwards.
  /** Which of the two pages is on screen: 1 the sentence, 2 the form.
   *
   * An opening lands on 1, the compact card with the sentence box (as v0.7
   * did — the owner: "I like how it used to look in v0.7"). Page 1 carries an
   * explicit way through to the form that costs one click and no model turn
   * ("Set it up myself instead"), and a failed create reopens on page 2, where
   * the fields to fix it are. */
  const [page, setPage] = useState(1);
  /** The page this opening meant to land on — read by the focus effect, which
   * runs before the setPage above has rendered. */
  const openedPage = useRef(1);
  /** Where this opening puts the caret: the describe box, or Name for a failed
   * create's reopen (the form is what needs fixing then). */
  const openedFocus = useRef<"describe" | "title">("describe");
  /** The opening's target was not on screen yet (page 2 still mounted from
   * the last opening): focus it once it is. */
  const focusOpeningNext = useRef(false);
  // The task typed in the box outlives a reload, as Home's and the top box's
  // words do (lib/topBoxOpen topBoxDraft): a reload no longer opens New again
  // (lib/surfaceHash), and the next + New finds the sentence where it was.
  // Emptied by Start, Clear or a fresh opening (resetForm), it goes.
  const [describe, setDescribe] = useState(readNewDraft);
  useEffect(() => keepNewDraft(describe), [describe]);
  const [describing, setDescribing] = useState(false);
  const [describeSlow, setDescribeSlow] = useState(false);
  // When page 1's Start began the read (the wait line carries the clock), and
  // whether it failed or ran out of time (the form is offered instead).
  const [describeSince, setDescribeSince] = useState(0);
  const [describeFailed, setDescribeFailed] = useState(false);
  /** Agent name → installed on THIS device (GET /api/providers/status); null
   * = unknown (another device, an older server, still loading). */
  const [installed, setInstalled] = useState<InstalledMap | null>(null);
  /** "Save as template…": the inline name row (null = closed). */
  const [saveTplName, setSaveTplName] = useState<string | null>(null);
  const [saveTplBusy, setSaveTplBusy] = useState(false);
  // The server-composed sentence about what it chose and why, and the inline
  // failure. Two states rather than one because they are different registers
  // in the same place: the note is muted, the error is red, and a run that
  // fails must not leave the previous run's note underneath claiming a folder.
  const [planNote, setPlanNote] = useState("");
  const [planError, setPlanError] = useState("");
  // The folder the last plan was about — always its repo_path, existing or not
  // — and whether the user has said yes to making it. Both the gate and the
  // note are derived by comparing that path against the Folder field (see
  // newFolderGate / planNoteFor), which is why the plan is kept whole and why
  // its transitions live in a reducer that can be replayed in a test.
  const [planFolder, planFolderDo] = useReducer(planFolderReducer, PLAN_FOLDER_NONE);
  const [newFolderOk, setNewFolderOk] = useState(false);
  /** The last plan and the sentence it answered, so page 1's "Start session"
   * can be pressed twice without paying for a second model turn.
   *
   * It needs two presses whenever the plan lands on a folder that does not
   * exist: the first shows the question, the second acts on the answer. Without
   * this the second press would re-run the CLI and could come back with a
   * different folder than the one the user just agreed to — a confirmation for
   * one directory spent on another. */
  const lastAnswer = useRef<{ sentence: string; answer: PlanAnswer } | null>(null);
  /** Set when a fill has just moved to page 2 and the Folder field, which only
   * exists on that page, still has to take the caret. */
  const focusFolderNext = useRef(false);
  /** Set when applyPlan is about to open the Prompt fold, so that fold's
   * onToggle can tell a programmatic open from a click.
   *
   * A <details> fires `toggle` whichever way it was opened — React setting the
   * `open` attribute counts — and that handler scrolls the fold to the bottom
   * of the scroll region. So a plan that filled in a prompt scrolled page 2
   * down the moment it arrived, undoing the "land at the top of the form" the
   * focus effect had just done and cutting Name and Folder off above the view.
   * (The launch fold's own comment claims an open-by-default fires no toggle;
   * that is true of the initial render and not of this.) */
  const foldOpenedByPlan = useRef(false);
  const [provisioningAvailable, setProvisioningAvailable] = useState(false);
  const [homePath, setHomePath] = useState("");
  const [suggestions, setSuggestions] = useState<RepoSuggestion[]>([]);
  // The server's verdict on the folder in the field, stamped with the path we
  // asked about — see the debounce effect for why the stamp is load-bearing.
  const [folderCheck, setFolderCheck] = useState<FolderCheck | null>(null);
  // What /api/repos/search last answered, stamped with the query it answers.
  // Same trick as folderCheck, load-bearing for the same reason: a walk started
  // three keystrokes ago must not drop its matches under a field that has moved
  // on. `home` rides along so the rows can shorten their paths against the
  // server's idea of home rather than the config's.
  const [search, setSearch] = useState<{
    asked: string;
    matches: RepoSuggestion[];
    truncated: boolean;
    home: string;
  } | null>(null);
  // Whether the match list is on screen. Escape closes it and touches nothing
  // else: the list is a suggestion, not a modal, and dismissing it must not also
  // throw away the query the user typed to summon it.
  const [searchOpen, setSearchOpen] = useState(true);
  // Which match Enter takes. Always a real row rather than "nothing selected",
  // so what Enter will do is visible before it is pressed — the alternative is a
  // key that either fills the field or creates a session depending on state the
  // user can't see.
  const [searchSel, setSearchSel] = useState(0);
  const [presetValue, setPresetValue] = useState("");
  const [savedPresets, setSavedPresets] = useState<Preset[]>([]);
  // Auth profile pin: "" = inherit the app-wide default account; "default" =
  // explicitly the CLI's own login; anything else = a configured profile id.
  const [profileId, setProfileId] = useState("");
  // This session's model override of the account's own pin ("" = the pin).
  const [profileModel, setProfileModel] = useState("");
  // Model ids the selected OpenRouter key can reach, per profile id — fetched
  // lazily on selection so the Model field is a picker, not a guess.
  const [profileModels, setProfileModels] = useState<Record<string, string[]>>({});
  const authProfiles = useAuthProfiles().data;
  /** A remembered account waiting for the profile list to land before it is
   * applied or forgotten (rememberedProfileVerdict). */
  const pendingProfile = useRef<{ repo: string; id: string; program?: string } | null>(null);
  const selectedProfile = (authProfiles?.profiles || []).find((p) => p.id === profileId);
  const launchDefaults = useRef<Record<string, string>>({});
  const titleRef = useRef<HTMLInputElement | null>(null);
  const describeRef = useRef<HTMLTextAreaElement | null>(null);
  // #new-repo-path, so a landed plan can put the caret on the one field most
  // likely to be wrong — and, because focusing scrolls, actually on screen.
  const repoRef = useRef<HTMLInputElement | null>(null);
  /** The in-flight plan request: a seq bumped by every run, every open and
   * every CLOSE, so an answer that belonged to a sentence the user has moved on
   * from can never land on the form, plus the controller that drops its socket.
   * Same job as the `live` flags in the check and search effects below, and
   * needed for the same reason: this component never unmounts (it returns null
   * when shut), so a promise started before a close is still running after the
   * reopen. One object rather than two refs because every bug here has been one
   * of the two moving without the other — see startPlanRun / cancelPlanRun. */
  const planRun = useRef<PlanRun>({ seq: 0, abort: null });
  /** Epoch after which Create is armed again. See submitHoldReason. */
  const submitArmAt = useRef(0);
  // The match list's scroll box, so the keyboard highlight can be scrolled into
  // it — see useFolderLookups for why nothing else will do that.
  const searchListRef = useRef<HTMLDivElement | null>(null);
  // The modal's own element, so the opening focus can tell "nothing in here has
  // the caret yet" from "the user is already typing in one of these fields".
  const rootRef = useRef<HTMLDivElement | null>(null);
  // Armed by a failed create, for the reopen it is about to trigger. See the
  // reset effect, which is the thing that has to know.
  const failedReopen = useRef(false);
  /** The last close was a Create (or a run's start): the next opening starts
   * fresh. Any other close keeps what was typed — see openingMode. */
  const draftSpent = useRef(false);
  /** The text "Set it up myself" last carried from the sentence into Task:
   * a Task still holding exactly that is the sentence's, so a changed
   * sentence replaces it — a Task edited since is the user's and is kept. */
  const carried = useRef("");
  /** A Try again's agent and model (the "Couldn't do" list), applied once
   * this opening's agent list has loaded. */
  const formAgent = useRef<{ program: string; model: string } | null>(null);
  /** The Task the opening's last-used template wrote by itself (not typed). */
  const prefilledPrompt = useRef("");
  /** This opening's prefill is Intake's list (a batch), not one sentence
   * (the palette's "New session: <text>"). See resetForm. */
  const prefillBatch = useRef(true);
  /** Silences the open's loads when the dialog closes (see loadFor). */
  const loadCleanup = useRef<(() => void) | null>(null);
  /** The open's main load (agents, defaults, templates) has landed. A draft
   * kept from an opening closed before it did loads again on reopen. */
  const loadDone = useRef(false);
  /** Agents installed here but known NOT signed in (GET /api/setup). */
  const [signedOut, setSignedOut] = useState<Record<string, boolean>>({});
  /** Agents known signed in (the same read): what New may switch to. */
  const [signedIn, setSignedIn] = useState<Record<string, boolean>>({});
  /** The person picked the agent this opening: New never changes it. */
  const agentChosen = useRef(false);
  /** New moved off an agent that isn't signed in (judge 9, finding 5):
   * from and to, for the one line that says why. */
  const [agentSwap, setAgentSwap] = useState<{ from: string; to: string } | null>(null);
  /** The agent whose sign-in window is open over the dialog ("" = none). */
  const [signInFor, setSignInFor] = useState("");
  // The Folder field and the browser's visibility travel together: see
  // folderReducer for the two orderings that forced them into one value. These
  // aliases keep the form's many readers reading a plain value, while every
  // write goes through the reducer.
  const [folder, folderDo] = useReducer(folderReducer, FOLDER_INIT);
  const repoPath = folder.path;
  const browserOpen = folder.browsing;

  // WHERE the session will live: "" is this device, anything else a connected
  // tailnet device (sessions are equal wherever they run — the picker only
  // shows up once a second device is there to pick). Kept across openings
  // like the folder is. A batch from Intake always starts here: runs are
  // driven by the server that starts them.
  const { data: devicesResp } = useDevices();
  const startable = useMemo(() => startableDevices(devicesResp), [devicesResp]);
  const [devicePick, setDevicePick] = useState("");
  // Auto placement (lib/placement, docs/placement.md): offered while more
  // than one device answers and Auto is on; the default pick then. The
  // dialog's folders and agents are this device's — the server maps the
  // repo to the picked device's own checkout at Create.
  const [autoActive, setAutoActive] = useState(false);
  const [autoPicked, setAutoPicked] = useState(true);
  const [decision, setDecision] = useState<PlacementDecision | null>(null);
  const [deciding, setDeciding] = useState(false);
  // This computer was short for a start and another of yours has room (SPEC
  // §13.1 step 1, OD-64): Where is preset there and says why; one click on
  // it starts here anyway, with no question (startAnyway, once).
  const [shortThere, setShortThere] = useState<Elsewhere | null>(null);
  const shortReopen = useRef(false);
  const startAnyway = useRef(false);
  const placementDetails = useExperiment("placement");
  const device =
    batch || (autoActive && autoPicked) || !startable.some((d) => d.device === devicePick) ? "" : devicePick;
  const auto = !batch && autoActive && autoPicked;
  const autoRef = useRef(auto);
  autoRef.current = auto;
  const dapi = useMemo(() => deviceApi(device), [device]);
  // Read by the loads, whose answers may land after the user picked another
  // device: an answer about the old device's disk must not fill the form.
  const deviceRef = useRef(device);
  deviceRef.current = device;
  // Is Auto on offer? Asked once per opening (the reports move slowly).
  useEffect(() => {
    if (!open) return;
    let live = true;
    placementApi
      .devices()
      .then((r) => live && setAutoActive(!!r?.active))
      .catch(() => live && setAutoActive(false));
    return () => {
      live = false;
    };
  }, [open]);
  // The pick and its one sentence, re-asked as the task, the folder or the
  // agent change (debounced: the server decides again at Create anyway).
  //
  // These effects run on every letter typed, so each sets only what changes:
  // setting the same value again still schedules a render, React counts them
  // as nested updates, and after 50 in one breath (dictation, a text expander)
  // it refuses the next one, which was a typed letter.
  useEffect(() => {
    if (!open || !auto) {
      if (decision) setDecision(null);
      return;
    }
    let live = true;
    if (!deciding) setDeciding(true);
    const t = setTimeout(() => {
      placementApi
        .decide({
          prompt: autoTaskText(prompt, describe),
          repo_path: general ? "" : repoPath,
          general,
          program,
          ...askedHereBody({
            launchArgs: tokenize(launchArgs),
            profileId,
            profileModel,
            general,
            provision,
            inPlace,
            initRepo,
            baseBranch,
          }),
        })
        .then((d) => live && setDecision(d))
        .catch(() => live && setDecision(null))
        .finally(() => live && setDeciding(false));
    }, 500);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [open, auto, prompt, describe, repoPath, general, program, launchArgs, profileId, profileModel, provision, inPlace, initRepo, baseBranch]);
  const loadedDevice = useRef<string | null>(null);

  /** Which agents this device has installed and signed in to, asked again.
   * An opening that keeps the form (a typed draft, a hand-back) skips the
   * full load — and so kept saying "not installed" / "isn't signed in" after
   * the person fixed it in Settings → Agents and came back. This device
   * only, like the load's own copies of these two. */
  const refreshAgentState = () => {
    if (deviceRef.current) return;
    const here = () => !deviceRef.current;
    deviceApi("")<{ logins?: Array<{ name: string; logged_in: boolean | null }> }>("/api/setup")
      .then((st) => {
        if (!here()) return;
        const out: Record<string, boolean> = {};
        const yes: Record<string, boolean> = {};
        for (const l of st.logins || []) if (l.logged_in === false) out[l.name] = true;
        else if (l.logged_in === true) yes[l.name] = true;
        setSignedOut(out);
        setSignedIn(yes);
      })
      .catch(() => {});
    deviceApi("")<{ providers?: Array<{ name: string; installed?: boolean }> }>("/api/providers/status")
      .then((d) => {
        if (!here()) return;
        const have: InstalledMap = {};
        for (const x of d.providers || []) if (typeof x.installed === "boolean") have[x.name] = x.installed;
        setInstalled(have);
      })
      .catch(() => {});
  };

  /** Load what the form offers from the device the session will live on:
   * folder suggestions, config (home, default agent), launch-flag defaults,
   * templates and the agent list. Returns the cleanup that silences answers
   * nobody is waiting for any more. */
  const loadFor = (dev: string) => {
    const dapi = deviceApi(dev);
    let live = true;
    loadDone.current = false;
    const here = () => live && deviceRef.current === dev;
    // The folder suggestions get a request of their own rather than a place in
    // the barrier below, because the endpoint walks the filesystem: hundreds of
    // listdir/stat probes under $HOME plus a git rev-parse per surviving
    // candidate, which is milliseconds warm and seconds on a cold or
    // network-mounted home. Behind the barrier that walk would hold the agent
    // list, the launch flags and the templates hostage to it as well.
    (async () => {
      try {
        const d = await dapi<{ suggestions?: RepoSuggestion[] }>("/api/repos/suggest");
        if (!here()) return;
        const sug = d.suggestions || [];
        setSuggestions(sug);
        // Start on the best-ranked one — normally the folder the last session
        // used — so the common case needs no Browse trip at all. Unless the user
        // has already said where they want to work: see folderReducer.
        folderDo({ t: "suggested", path: sug[0]?.path || "" });
      } catch {
        // Suggestions are sugar. The field, the browser and Create all work
        // without them, so a failed walk must not cost the dialog anything.
        if (here()) setSuggestions([]);
      }
    })();
    // Which agents are signed in — this device only, and never in the way:
    // its own request, a note under the Agent field when one is not.
    if (!dev)
      (async () => {
        try {
          const st = await dapi<{ logins?: Array<{ name: string; logged_in: boolean | null }> }>("/api/setup");
          if (!here()) return;
          const out: Record<string, boolean> = {};
          const yes: Record<string, boolean> = {};
          for (const l of st.logins || []) if (l.logged_in === false) out[l.name] = true;
          else if (l.logged_in === true) yes[l.name] = true;
          setSignedOut(out);
          setSignedIn(yes);
        } catch {
          if (here()) {
            setSignedOut({});
            setSignedIn({});
          }
        }
      })();
    (async () => {
      // Config, settings and templates all answer out of memory, so waiting for
      // the slowest of the three costs the dialog nothing.
      const [cfgR, setR, tplR] = await Promise.allSettled([
        dev
          ? dapi<Config>("/api/config")
          : refreshConfig().then(() => queryClient.getQueryData<Config>(["config"])),
        dapi<{ settings?: { coding_cli?: { default_launch_args?: Record<string, string> } } }>(
          "/api/settings"
        ),
        // This device's list is the shared cache (one fetch, then the one-time
        // saved-prompt migration); another device's is its own.
        dev
          ? dapi<{ templates?: Template[] }>("/api/templates").then((d) => d.templates || [])
          : ensureTemplates(true),
      ]);
      if (!here()) return;
      const cfg = cfgR.status === "fulfilled" ? cfgR.value : undefined;
      setHomePath(cfg?.home || "");
      // The server this dialog creates on (this device or another) decides
      // what a full path looks like (lib/serverPaths: C:\… on Windows).
      noteServerHome(cfg?.home);
      // $HOME is the fallback it always was: almost never what the user wants,
      // but a place the browser can start from when the suggestions had nothing
      // to offer (or failed, or are still walking).
      folderDo({ t: "fallback", path: cfg?.home || "" });
      setProvisioningAvailable(!!cfg?.provisioning_available);
      let provs: Provider[] = [];
      let have: InstalledMap | null = null;
      const [manageR, statusR] = await Promise.allSettled([
        dapi<{ providers?: Provider[] }>("/api/providers/manage"),
        // Which agents are installed — this device only: another device's
        // agents are its own business, and unknown never blocks.
        dev
          ? Promise.reject(new Error("remote"))
          : dapi<{ providers?: Array<{ name: string; installed?: boolean }> }>("/api/providers/status"),
      ]);
      if (manageR.status === "fulfilled") provs = manageR.value.providers || [];
      if (statusR.status === "fulfilled") {
        have = {};
        for (const p of statusR.value.providers || [])
          if (typeof p.installed === "boolean") have[p.name] = p.installed;
      }
      if (!here()) return;
      setProviders(provs);
      setInstalled(have);
      // Map the saved default (name / alias / raw command) to the provider NAME.
      const prev = cfg?.default_program || "";
      const lower = prev.toLowerCase();
      const match = provs.find(
        (p) =>
          (p.name || "").toLowerCase() === lower ||
          (p.aliases || []).some((a) => String(a).toLowerCase() === lower) ||
          String(p.command || "").toLowerCase() === lower
      );
      const agent = preferInstalled(
        match ? match.name : prev,
        provs.map((p) => p.name),
        have
      );
      setProgram(agent);
      // Per-provider default launch flags pre-fill the field so the default
      // chips start ON; the field is sent explicitly, so toggling one off
      // for this session is honored server-side.
      const raw =
        (setR.status === "fulfilled" && setR.value?.settings?.coding_cli?.default_launch_args) ||
        {};
      launchDefaults.current = {};
      for (const k of Object.keys(raw))
        launchDefaults.current[k.toLowerCase()] = String(raw[k] || "");
      setLaunchArgs((launchDefaults.current[agent.trim().toLowerCase()] || "").trim());
      const tpls = tplR.status === "fulfilled" ? tplR.value || [] : [];
      setTemplates(tpls);
      // The fast path's pre-fill: the template, agent and account the last
      // session in this folder was started with (lib/store, per browser).
      // After the defaults above, so a remembered agent outranks the config's
      // default — and only for this device: another device's agents and
      // accounts are its own.
      if (!dev) applyLastUsed.current(tpls, provs);
      // A Try again's agent and model outrank the folder's last-used pick.
      const fa = formAgent.current;
      formAgent.current = null;
      if (fa && !dev && fa.program && provs.some((p) => p.name === fa.program)) {
        // Asked for by name (Try again): it stands, like a pick.
        agentChosen.current = true;
        setAgent(fa.program);
        if (fa.model) setProfileModel(fa.model);
      }
      loadDone.current = true;
    })();
    return () => {
      // Answers for a dialog that has since been closed (or closed and reopened)
      // have nothing to say about this opening, and the suggestion walk is slow
      // enough to still be running when that happens.
      live = false;
    };
  };

  /** Empty the form for a fresh start and load what it offers: every
   * opening that keeps nothing, and Clear. `prefill` is Intake's "Start
   * together…" list (a batch), the palette's "New session: <text>" (one
   * sentence: prefillBatch false), "" otherwise. */
  const resetForm = (prefill: string) => {
    newSessionResume.keep = false;
    newSessionResume.prompt = undefined;
    draftSpent.current = false;
    carried.current = "";
    prefilledPrompt.current = "";
    openedFocus.current = "describe";
    // Back to the default route on every fresh open (the route effect
    // below fills it in once the config and the routes have landed).
    routeTouched.current = false;
    agentChosen.current = false;
    setAgentSwap(null);
    setBoxMatch(null);
    setKeeping(false);
    setTitle("");
    setError("");
    setPrompt("");
    setGeneral(false);
    setPlaceGuess(null);
    setGuessing(false);
    placePicked.current = false;
    guessMoved.current = null;
    setLinePicks({});
    setLaunchArgs("");
    // The Describe box and everything it leaves behind. Each of these is here
    // because a useState without a reset line leaks from one opening to the
    // next (`strategy` and `continueOn` did, until they got theirs) — and a leaked note is
    // worse than a leaked field: it is a sentence about a folder the form is no
    // longer showing.
    // Intake's "Start together…" hands its ticked tickets over as the box's
    // text, once, and that opening is a batch; every other starts empty.
    setDescribe(prefill);
    setBatch(!!prefill && prefillBatch.current);
    setBaseBranch("");
    // ...and what goes with the base branch: "continue on it" and how the
    // workspace is copied were the two that still leaked.
    setContinueOn("");
    setStrategy("worktree");
    setBranches(null);
    setDescribing(false);
    setDescribeSlow(false);
    setDescribeFailed(false);
    setSaveTplName(null);
    setSaveTplBusy(false);
    setPlanNote("");
    setPlanError("");
    // The tick, and ONLY the tick. Last opening's "yes, make that folder" is
    // consent to one sentence's folder and must never carry over, so it dies
    // here — but the question it answered does not, because the field the
    // question is about survives: the folder reducer's "reopen" deliberately
    // KEEPS folder.path. Clearing the plan alongside the tick is what disarmed
    // the gate over a Folder field still holding the model's not-yet-existing
    // folder, and Create then made a directory nobody confirmed. See
    // planFolderReducer's "reopen" for the asymmetry and why keeping it is
    // safe: the gate is derived from the live field, so a retained plan
    // self-clears the moment that field moves off it.
    // A fresh opening starts at the sentence (a batch at its list). An
    // opening that keeps a typed draft keeps its page too (see openingMode).
    openedPage.current = 1;
    setPage(1);
    setNewFolderOk(false);
    planFolderDo({ t: "reopen" });
    // An answer for last opening's sentence has nothing to say about this one,
    // and a model turn is slow enough to still be running when the dialog is
    // closed and reopened. Bumping the seq is what makes the late one a no-op;
    // the abort is the courtesy of not waiting for it.
    cancelPlanRun(planRun.current);
    // ...and the plan last opening's Start read is no plan for this one: a
    // retyped sentence must not send Start straight to a form that has since
    // been emptied (startReview).
    lastAnswer.current = null;
    // Nothing has been filled in yet, so nothing is holding Create — a hold
    // carried over from last opening would refuse the first Enter of this one.
    submitArmAt.current = 0;
    setProvision(false);
    setInPlace(false);
    setInitRepo(false);
    setPlainOk("");
    setKeptLine(false);
    setPlanFirst(false);
    setSplit(false);
    setMaxPieces(SPLIT_DEFAULT);
    // "Git & workspace" starts SHUT, and its summary line says what it holds
    // (where the work happens, and the base branch), so the choice is read
    // without a click and changed with one. Set here, not only in useState:
    // this reset runs on every fresh open.
    setAdvancedOpen(false);
    setLaunchOpen(false);
    setDeepOpen(false);
    setMkBusy(false);
    setMkError("");
    folderDo({ t: "reopen" });
    // Last opening's matches answered last opening's query, and the reducer's
    // "reopen" keeps the folder itself — so the list would come back up over a
    // field nobody has typed into yet.
    setSearch(null);
    setSearchOpen(true);
    setSearchSel(0);
    setActiveTemplate("");
    setPresetValue("");
    setProfileId("");
    setProfileModel("");
    // Refetched per open: the dialog outlives the page's whole session, and a
    // rotated OpenRouter key must not keep offering the old key's catalog.
    setProfileModels({});
    setSavedPresets(loadUserPresets());
    // How far it goes and "Ask me before it ships" start over here and only
    // here: a refused create's reopen and a kept draft keep both, so Start
    // again never silently drops the Open PR the user chose.
    draft.reset();
    loadedDevice.current = deviceRef.current;
    loadCleanup.current?.();
    loadCleanup.current = loadFor(deviceRef.current);
  };

  // What each opening does with the form (openingMode): a failed create's
  // own reopen and a hand-back from Templates/Prompts keep it exactly; so
  // does any opening while something TYPED is still in it — closing New,
  // or a trip to Intake or Settings, never throws a sentence away. Only a
  // Create, Clear or Intake's "Start together…" starts it fresh.
  //
  // The failed-create path arrives here a tick after `submit` set the error,
  // so a reset would wipe the only report of the failure the user ever gets,
  // along with the name, the prompt and the Provision tick they would have
  // had to retype. Nothing needs redoing on the keeping paths either: the
  // component never unmounts, so every list the open loaded is still in state.
  useEffect(() => {
    if (!open) {
      // A CLOSE cancels the plan too, and nothing used to do it. The reset
      // below was the only thing that bumped the seq, and it runs on OPEN — so
      // closing the dialog registered no cleanup at all, and since this
      // component never unmounts the answer landed ~15s later with its
      // staleness check still passing, writing the model's folder into a form
      // that was not on screen. Cancel first, return second.
      cancelPlanRun(planRun.current);
      loadCleanup.current?.();
      loadCleanup.current = null;
      return;
    }
    if (failedReopen.current && shortReopen.current) {
      // Back from a start this computer was short for: page 1, the task in
      // the box, Where on the computer with room. Nothing failed.
      failedReopen.current = false;
      shortReopen.current = false;
      newSessionResume.keep = false;
      openedPage.current = 1;
      openedFocus.current = "describe";
      refreshAgentState();
      return;
    }
    if (failedReopen.current) {
      failedReopen.current = false;
      newSessionResume.keep = false;
      // failCreate has already put the form (page 2) back on screen. Name
      // lives under More options, so open it for the caret to land there.
      openedPage.current = 2;
      openedFocus.current = "title";
      setAdvancedOpen(true);
      refreshAgentState();
      return;
    }
    // Last opening's guess does not stick: a folder only the form's guess
    // put there goes back to what it was (a kept draft keeps the folder).
    const moved = guessMoved.current;
    guessMoved.current = null;
    if (moved && !placePicked.current && !folderTouched.current) {
      setGeneral(moved.general);
      folderDo({ t: "suggested", path: moved.path });
    }
    keptSelect.current = false;
    // A fresh opening: no short-memory preset, no armed start-here.
    setShortThere(null);
    startAnyway.current = false;
    // Read before the take, which clears it with the text.
    prefillBatch.current = useUi.getState().newPrefillBatch;
    const prefill = useUi.getState().takeNewPrefill();
    const form = useUi.getState().takeNewPrefillForm();
    if (form && prefill) {
      // The "Couldn't do" list's Try again: a fresh form on its folder with
      // the text as the TASK (page 2), its agent and model applied once the
      // agent list has loaded (loadFor) — over the folder's last-used pick.
      resetForm("");
      formAgent.current = { program: form.program, model: form.model };
      if (form.repo) folderDo({ t: "user-set", path: form.repo });
      setPrompt(prefill);
      carried.current = prefill;
      openedPage.current = 2;
      openedFocus.current = "title";
      setPage(2);
      return;
    }
    if (form?.repo) {
      // A project with no task yet (Recently closed › Often used): that
      // folder, the caret in the box. Words typed earlier stay.
      if (!hasTypedDraft({ describe, title, prompt, prefilledPrompt: prefilledPrompt.current })) resetForm("");
      newSessionResume.keep = false;
      setGeneral(false);
      folderDo({ t: "user-set", path: form.repo });
      placePicked.current = true;
      openedPage.current = 1;
      openedFocus.current = "describe";
      setPage(1);
      refreshAgentState();
      return;
    }
    const mode = openingMode({
      failedReopen: false,
      resume: newSessionResume.keep,
      prefill: !!prefill,
      draft: hasTypedDraft({ describe, title, prompt, prefilledPrompt: prefilledPrompt.current }),
      spent: draftSpent.current,
    });
    if (mode === "resume") {
      // The form exactly as it was left, with the lists it reads fetched
      // again (Templates/Prompts are where they get edited). A prompt picked
      // in Prompts (New → Manage…) lands in the Task box.
      // Kept from a Cancel (not a trip to Templates and back): said, once,
      // on the box (N8). Once per opening, never per letter.
      setKeptLine(!newSessionResume.keep && !!describe.trim());
      keptSelect.current = !newSessionResume.keep && !!describe.trim();
      keptText.current = keptSelect.current ? describe : "";
      newSessionResume.keep = false;
      const picked = newSessionResume.prompt;
      newSessionResume.prompt = undefined;
      if (picked !== undefined) {
        setPrompt(picked);
        setPresetValue("");
      }
      openedPage.current = page;
      openedFocus.current = page === 2 ? "title" : "describe";
      // The close cancelled any read in flight; its spinner goes with it.
      setDescribing(false);
      setDescribeSlow(false);
      setSaveTplName(null);
      setSavedPresets(loadUserPresets());
      if (!loadDone.current) {
        // Closed before its first load landed: load now (it never writes
        // over what was typed — see applyLastUsed).
        loadCleanup.current = loadFor(deviceRef.current);
        return;
      }
      if (!deviceRef.current)
        void ensureTemplates(true)
          .then((list) => setTemplates(list))
          .catch(() => {});
      refreshAgentState();
      return;
    }
    resetForm(prefill);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // The saved-prompt list is the templates list: repaint it when the fetch
  // lands or anything (this dialog, the Templates dialog, a sync pull)
  // changes it while the form is open.
  useEffect(() => {
    if (!open) return;
    const reload = () => {
      setSavedPresets(loadUserPresets());
      // The strip too (Save as template…, the Templates dialog, a sync pull)
      // — for this device's list; another device's is its own.
      if (!deviceRef.current) setTemplates(templatesNow());
    };
    document.addEventListener(PRESETS_CHANGED, reload);
    return () => document.removeEventListener(PRESETS_CHANGED, reload);
  }, [open]);

  // A different device picked while the dialog is open: its folders, its
  // agents, its defaults. The opening's own load (above) covers the device
  // the dialog opened on, which is what loadedDevice records.
  useEffect(() => {
    if (!open || loadedDevice.current === device) return;
    loadedDevice.current = device;
    folderDo({ t: "device" });
    setSuggestions([]);
    setSearch(null);
    setFolderCheck(null);
    // Accounts are this device's settings; the other device has its own.
    setProfileId("");
    setProfileModel("");
    return loadFor(device);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, device]);

  // The opening focus belongs to the opening itself, not to the back of the
  // loads above: the dialog paints and is typeable the moment `open` flips, and
  // a focus() that waits for a filesystem walk lands seconds later, yanking the
  // caret out of the Prompt box mid-sentence so the rest of the sentence goes
  // into Name. Even at this range something can get there first — a click that
  // beats this effect's commit — and whatever did keeps the caret.
  useEffect(() => {
    if (!open) return;
    // Page 1's sentence box — or Name after a failed create. Only once this
    // render is showing the page the opening asked for: an opening that
    // focused nothing would leave the caret wherever the app last had it,
    // outside the modal.
    const toTitle = openedFocus.current === "title";
    const shown = page === openedPage.current;
    const el = shown ? (toTitle ? titleRef.current : describeRef.current) : null;
    const active = document.activeElement;
    if (!el) {
      // Not on screen yet (the previous opening ended on page 2, which is what
      // this render still shows): focus it once it is.
      focusOpeningNext.current = true;
      return;
    }
    if (
      mayTakeOpeningFocus({
        activeIsTarget: active === el,
        activeInsideDialog: !!active && !!rootRef.current?.contains(active),
      })
    ) {
      el.focus();
      // A kept draft comes back selected, so typing replaces it (judge 4
      // daily 9); anything else goes on where it stopped (N8).
      if (keptSelect.current && el === describeRef.current) selectAllText(el);
      else caretToEnd(el);
      keptSelect.current = false;
    }
    // `page` is deliberately NOT a dependency: this is the OPENING's focus, and
    // re-running it on every page change would fight the two focus moves that
    // belong to the flow itself — the Folder field after a fill, and whatever
    // the user had clicked before pressing Back.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useFolderLookups({
    open,
    repoPath,
    dapi,
    setFolderCheck,
    setSearch,
    setSearchSel,
    searchListRef,
    searchSel,
    search,
    searchOpen,
  });

  const setAgent = useCallback((value: string) => {
    const v = (value || "").trim();
    setProgram(v);
    // Switching agents resets the flags to that provider's saved default.
    setLaunchArgs((launchDefaults.current[v.toLowerCase()] || "").trim());
    // And the model: Opus means nothing to another CLI, and a pick that
    // outlived the agent it was made for is a pin nobody chose.
    setProfileModel("");
  }, []);
  /** The person's own pick of an agent (the chip's menu, the Agent field):
   * it stands — New never moves it off again this opening. */
  const chooseAgent = useCallback(
    (value: string) => {
      agentChosen.current = true;
      setAgentSwap(null);
      setAgent(value);
    },
    [setAgent]
  );

  /** The canonical provider name behind whatever is in the Agent field —
   * mirrors the backend's resolve(): basename of the executable token,
   * matched against each provider's name/aliases/command. Without this a
   * path ("/usr/local/bin/claude") or an alias ("agy") the backend routes
   * fine would trip the no-route warning and get auto-overwritten. */
  const canonAgent = useCallback(
    (raw: string): string => {
      const tok = (raw.trim().split(/\s+/)[0] || "").toLowerCase();
      // `C:\…\claude.exe` too: either separator, and Windows' .exe/.cmd/
      // .bat/.com dropped as the backend's provider matching drops them.
      const base = pathLeaf(tok).replace(/\.(exe|cmd|bat|com)$/, "") || tok;
      const m = providers.find(
        (p) =>
          p.name.toLowerCase() === base ||
          (p.aliases || []).some((a) => String(a).toLowerCase() === base) ||
          String(p.command || "").toLowerCase() === base
      );
      return m ? m.name : base;
    },
    [providers]
  );

  /** Plan first needs a CLI that can declare a plan the Map shows with a Go
   * button (Claude). Any other CLI would list its files and then wait on a Go
   * the UI can't send, so the option is off for it. An unknown agent (or an
   * older server without the field) keeps the option. */
  const planOk = useMemo(() => {
    const name = canonAgent(program);
    const prov = providers.find((p) => p.name === name);
    return !prov || prov.plan_supported !== false;
  }, [canonAgent, program, providers]);

  /** Split across workers needs an agent that gets the MindFlock tools. The
   * cap missing (an older server, config not loaded yet) is "unknown", not
   * "off": the box stays usable and the server's 400 is the backstop. */
  const { data: config } = useConfig();
  const mcpOk = useMemo(
    () =>
      device
        ? { ok: false, reason: "Splitting into workers only starts sessions on this computer" }
        : teamRunCaps(config?.caps).split
          ? splitGate(config?.caps, canonAgent(program))
          : { ok: false, reason: SERVER_NO_SPLIT },
    [config?.caps, canonAgent, program, device]
  );
  const togetherOk = teamRunCaps(config?.caps).together;
  const splitLimit = teamRunCaps(config?.caps).maxPieces;
  const plans = useFlightPlans();
  const kinds = useFlightKinds();
  /** What New preselects: the project's own Default route (its page in
   * Settings, for the folder in the field), else Settings' default route for
   * new sessions. */
  const { route: projectRoute, project: routeProject, gap: repoGap } = useProjectRoute(open, repoPath, dapi);
  const defaultRoute = defaultRouteFor(routeForNew(projectRoute, config?.default_route), plans.data);

  /** A batch's box read as a list, and every choice about how the things in
   * it ship. Any other box is one prompt: unticked, the single-session flow
   * below runs exactly as it always has. */
  const draft = useRunDraft({
    open,
    // Page 1's box is a batch's list; on the form, the Prompt is what an
    // auto-split's lead is given.
    text: page === 1 ? describe : prompt,
    repoPath,
    program: canonAgent(program),
    // What a BATCH starts on (Settings → Workspace; Off when unset). Never
    // the resolved `fasttrack_depth`, which reads "pr" when nothing is set.
    fasttrackDefault: config?.fasttrack_default,
    // What ONE session starts on: the project's own Default route (its page
    // in Settings), else Settings' default route for new sessions.
    defaultRoute: routeForNew(projectRoute, config?.default_route),
    // Where "Ask me before it ships" starts (Settings › Routes & checks).
    askFirstDefault: config?.ship_ask_first,
    // The "Set it up myself" form makes ONE session: it starts Off.
    single: page !== 1,
    batch: page === 1 && batch,
    split: page === 2 && split && mcpOk.ok,
    togetherOk,
  });
  /** An auto-split run: ticked on the form (page 2) with an agent that has
   * the tools. Page 1 is only the prompt — the owner's rule: "I should be
   * able to just prompt and it fills out the second menu" — so the box, like
   * Fast-track, lives with the rest of the details. The Prompt is the task. */
  const splitOn = page === 2 && split && mcpOk.ok;
  /** Create starts a RUN (POST /api/runs) rather than one session: a batch
   * (Intake's tickets, page 1) or an auto-split (the form). */
  const runMode = (page === 1 && draft.listMode) || splitOn;
  /** New's one screen (SPEC §8.4.1): page 1 of one session. A batch from
   * Intake keeps the list page; More options is the full form (page 2). */
  const oneScreen = page === 1 && !batch;
  /** What a ticked Auto-split will do, in a sentence, under the box. */
  const splitSum = splitOn
    ? summarySentence({
        n: 1,
        concurrency: draft.concurrency,
        lane: draft.lane,
        askFirst: draft.askFirst,
        grouping: draft.grouping,
        split: true,
        maxPieces: clampSplit(maxPieces, splitLimit),
      })
    : null;
  const toggleSplit = (on: boolean) => setSplit(on);
  useEffect(() => {
    if (!open) setRunBrowse(false);
  }, [open]);
  // Closed without a start: the Canvas's spot is no one's any more (a start
  // took it at the press — dialogs/newSession/landing).
  useEffect(() => {
    if (!open) dropLanding();
  }, [open]);
  /** Pick a route: the session's route, and the lane a run (a batch, a
   * split) carries out when it is one of the four lane routes. */
  const setRoute = useCallback(
    (id: string, touched = true) => {
      if (touched) routeTouched.current = true;
      setRouteState(id);
      draft.setLane(laneOfRoute(id) || "leave");
    },
    // draft.setLane is a state setter's wrapper: stable for the dialog's life.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    []
  );
  // The preselection: Settings' default, as soon as the config and the
  // routes are known, until the person picks one this opening.
  useEffect(() => {
    if (!open || routeTouched.current) return;
    setRouteState(defaultRoute);
  }, [open, defaultRoute]);
  // A General session has no branch to ship: a lane route can't be its route.
  useEffect(() => {
    if (general && laneOfRoute(route) && laneOfRoute(route) !== "leave") setRoute("none", false);
  }, [general, route, setRoute]);
  const laneAtPress = useRef<AtPress>({ lane: "leave", askFirst: false, route: "none", routeName: "" });
  laneAtPress.current = {
    lane: draft.lane,
    askFirst: draft.askFirst,
    // A run's split carries its own lane; a session carries its route.
    route,
    routeName: routeNameOf(route, plans.data),
  };
  // Fast-track COMMITS for this session: it never drives a checkout other
  // sessions share (two in-place sessions on main had one approval card, and
  // approving it committed both sessions' files). With fast-track on, the
  // session gets its own worktree.
  const laneNeedsWorktree = draft.lane !== "leave";

  /** Picking an account steers the Agent field: with an OpenRouter (or any
   * key) account the identity is the choice that matters, so an agent the
   * account can't route is auto-swapped to one it can — the alternative is a
   * session that silently launches on the CLI's own login. A profile with raw
   * env overrides applies to every CLI, so it never steers. */
  const setAccount = accountSetter({
    authProfiles,
    program,
    profileModels,
    canonAgent,
    setAgent,
    setProfileId,
    setProfileModel,
    setProfileModels,
  });

  /** Put a template into the form. `quiet` is the opening's own pre-fill
   * (the last-used template): the fields change, nothing else does — no
   * caret move, no fold opened, no title written over the one the person is
   * about to type. A click on a chip is the loud version. */
  const fillFromTemplate = templateFiller({
    setAgent,
    folderDo,
    setPrompt,
    setProvision,
    setStrategy,
    setInPlace,
    setInitRepo,
    setActiveTemplate,
    setAdvancedOpen,
    // A template carries its lane: the session's route follows it.
    setLane: (l: Lane) => setRoute(routeOfLane(l)),
    setAskFirst: draft.setAskFirst,
  });

  /** The opening's pre-fill from the last session started in this folder:
   * its template (quietly), its agent (if still installed) and its account.
   * Through a ref because loadFor, which calls it once the lists have
   * landed, is declared above the setters this needs. */
  const applyLastUsed = useRef<(tpls: Template[], provs: Provider[]) => void>(() => {});
  applyLastUsed.current = (tpls, provs) => {
    const { choice } = lastNewSessionChoice(repoPath);
    if (!choice) return;
    // A kept draft's late load: what was typed outranks the memory.
    if (prompt.trim() || title.trim()) return;
    const t = choice.template ? tpls.find((x) => x.name === choice.template) : null;
    if (t) {
      fillFromTemplate(t, { quiet: true });
      prefilledPrompt.current = t.prompt || "";
    }
    if (choice.program && provs.some((p) => p.name === choice.program)) setAgent(choice.program);
    // Carry the agent being applied this tick: setAccount would otherwise read
    // the previous render's `program` and could swap the remembered agent away.
    pendingProfile.current = choice.profile_id
      ? { repo: repoPath, id: choice.profile_id, program: choice.program || undefined }
      : null;
    settleProfile.current();
  };

  /** Apply a remembered account only while it still exists — through
   * setAccount, like a pick — and forget one that was removed. */
  const settleProfile = useRef<() => void>(() => {});
  settleProfile.current = () => {
    const pend = pendingProfile.current;
    if (!pend) return;
    const verdict = rememberedProfileVerdict(pend.id, authProfiles ? authProfiles.profiles || [] : null);
    if (verdict === "wait") return;
    pendingProfile.current = null;
    if (verdict === "apply") setAccount(pend.id, pend.program);
    else if (verdict === "drop") forgetNewSessionProfile(pend.repo);
  };
  useEffect(() => {
    settleProfile.current();
  }, [authProfiles]);
  useDescribeFocus({
    open,
    page,
    focusFolderNext,
    focusOpeningNext,
    openedFocus,
    openedPage,
    repoRef,
    titleRef,
    describeRef,
  });

  // Base branch menu data for the folder in the field: see useBaseBranches.
  useBaseBranches({ open, page, repoPath, dapi, setBaseBranch, setBranches });

  /** The git nudge's action drives the real "Create a git repo in this folder"
   * checkbox instead of a flag of its own — two switches for one behaviour is
   * how a submitted form ends up disagreeing with what the user was shown. The
   * fold is opened at the same time so the box it just ticked is visible and
   * untickable, rather than changing state out of sight.
   *
   * It pointedly does NOT touch "work directly in this folder" any more. It used
   * to have to: the two boxes disabled each other, so arming one meant clearing
   * the other or leaving the form in a state its own controls forbade. They are
   * combinable now — `git init` here and then work here is the ordinary reading
   * of both boxes together, and the server does exactly that — so silently
   * turning in-place off would be the nudge changing a mode nobody asked it to
   * change. */
  const armInitRepo = () => {
    setInitRepo(true);
    setAdvancedOpen(true);
  };

  // Live sessions, for "is anyone already editing this folder directly?",
  // "who else works in this repo?" and the names a new one can't take.
  const { data: liveRows } = useInstances();
  const aliases = useUi((s) => s.aliases);

  // The guess: asked again whenever the task settles (debounced), on page 2
  // while the dialog is open. It pre-selects its pick only while nobody has
  // chosen a place (no chip, no typed or browsed folder) — General only when
  // it is sure, a repo whenever it found one — and the Where row says it,
  // with its reason. Page 1 never: the folder chip there is the person's,
  // and each line says its own guess (lib/linePlaces, judge 4 daily 1).
  // Read when the answer lands, not when the ask went out: a folder typed
  // during the wait is the person's pick.
  const folderTouched = useRef(false);
  folderTouched.current = folder.touched;
  const folderNow = useRef({ path: "", general: false });
  folderNow.current = { path: folder.path, general };
  useEffect(() => {
    if (!open || runMode || batch || page === 1) return;
    const text = prompt;
    if (!shouldGuess(text)) {
      if (guessing) setGuessing(false);
      return;
    }
    let live = true;
    const t = window.setTimeout(() => {
      setGuessing(true);
      dapi<PlaceGuess>("/api/repo-guess", { json: { prompt: text } })
        .then((g) => {
          if (!live) return;
          setPlaceGuess(g);
          if (guessMayApply(placePicked.current || folderTouched.current, g)) {
            if (!guessMoved.current) guessMoved.current = { ...folderNow.current };
            if (g.kind === "general") setGeneral(true);
            else {
              setGeneral(false);
              folderDo({ t: "suggested", path: g.path });
            }
          }
        })
        .catch(() => undefined)
        .finally(() => live && setGuessing(false));
    }, GUESS_DEBOUNCE_MS);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
    // The picks are read through refs at answer time; a typed folder re-runs
    // nothing (it is already the person's pick).
  }, [open, page, prompt, dapi, runMode, batch]);

  // "This looks like api-auth's work": the work box's own answer for the
  // box's words (POST /api/work/destinations, place "new"), on page 1 only.
  useEffect(() => {
    if (!open || page !== 1 || batch || device) {
      if (boxMatch) setBoxMatch(null);
      return;
    }
    const text = describe.trim();
    if (text.length < 8 && !text.startsWith("@")) {
      if (boxMatch) setBoxMatch(null);
      return;
    }
    let live = true;
    const t = window.setTimeout(() => {
      api<{ match?: BoxMatch | null }>("/api/work/destinations", { json: { text, place: "new" } })
        .then((d) => live && setBoxMatch(d.match || null))
        .catch(() => live && setBoxMatch(null));
    }, GUESS_DEBOUNCE_MS);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
  }, [open, page, batch, device, describe]);

  // "Recently sent": the router's history (every task sent from the top
  // box and the work box), newest first, once per opening.
  useEffect(() => {
    if (!open) return;
    let live = true;
    loadSent()
      .then((st) => {
        if (!live) return;
        // The same list, in the same order, as the top box's Recently sent.
        const rows = recentFirst(st.items.filter((i) => i.text.trim())).map((i) => ({ id: i.id, text: i.text, target: i.target, isNew: i.new, at: i.at }));
        setRecent(rows);
      })
      .catch(() => live && setRecent([]));
    return () => {
      live = false;
    };
  }, [open]);

  // Several lines are several sessions (work/ManyLines, SPEC §8.4.1): the
  // box's tasks and the switch, page 1 of one session only; this computer's
  // room for them, read when the switch first shows; and the id that makes
  // a second press of Start answer the first (a new id for new tasks).
  const many = useManyLines(describe, !open || page !== 1 || batch);
  const readRoom = useCallback(() => dapi<{ room?: number | null }>("/api/memory/capacity"), [dapi]);
  const manyRoom = useRoom(open && many.shown, readRoom);
  const manyRequest = useRef({ key: "", id: "" });
  // Each line's own guess (lib/linePlaces): the top box's placement, asked
  // per line, said on that line; never moves the chip by itself.
  const boxLines = many.shown ? many.tasks : describe.trim() ? [describe.trim()] : [];
  const askPlace = useCallback((t: string) => dapi<PlaceGuess>("/api/repo-guess", { json: { prompt: t } }), [dapi]);
  const lineGuesses = useLineGuesses(boxLines, open && page === 1 && !batch && !describe.trimStart().startsWith("@"), askPlace);
  // What 0.24's New kept on its first screen (work/SavedSetups): Save this
  // setup's name (null: closed), File it as a ticket's brief (null: closed),
  // and the Where chip's "Start here after sleeping idle sessions", which
  // starts once this computer is the one chosen.
  const [setupName, setSetupName] = useState<string | null>(null);
  const [setupBusy, setSetupBusy] = useState(false);
  const [ticketBrief, setTicketBrief] = useState<string | null>(null);
  const startAfterSleep = useRef(false);
  const startNowRef = useRef<() => void>(() => {});
  useEffect(() => {
    if (!startAfterSleep.current || device || auto) return;
    startAfterSleep.current = false;
    startNowRef.current();
  }, [device, auto]);
  useEffect(() => {
    if (open) return;
    setSetupName(null);
    setTicketBrief(null);
  }, [open]);

  // The agent New preselected (the last used, the default) isn't signed in
  // and another here is: New starts on the ready one and says why (judge 9,
  // finding 5). Never over the person's own pick, never for another device.
  useEffect(() => {
    if (!open || device || agentChosen.current) return;
    const cur = canonAgent(program);
    const to = readyAgentFor(cur, providers.map((p) => p.name), installed, signedOut, signedIn, canonAgent(config?.default_program || ""));
    if (!to) return;
    setAgent(to);
    setAgentSwap({ from: cur, to });
  }, [open, device, program, providers, installed, signedOut, signedIn]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!open) return null;

  const folderPath = repoPath.trim();
  const offerProvision = provisioningAvailable || !!folderPath;
  // Only an answer about the path now in the field earns a line on screen; a
  // reply for an older path is stale by definition, whether it arrived late or
  // is simply what we last learned before the current keystrokes.
  const plainFolder = folderCheck?.asked === folderPath && !!folderCheck?.plain;
  // Its question (PlainFolderAsk): answered by making it a project (initRepo)
  // or by going on anyway for this very folder; until then Start waits.
  const plainAnswer: "" | "make" | "direct" = !plainFolder ? "" : initRepo ? "make" : plainOk === folderPath ? "direct" : "";
  const plainAsk = plainFolder && !general && !plainAnswer;
  // The matches that are actually on screen: only for the text now in the field
  // (an answer to an older query is stale by definition), only while the user
  // hasn't dismissed them, and never underneath the folder browser — that is a
  // folder picker too, and two of them stacked under one field, both answering
  // Escape, is one picker too many.
  const searchHits =
    search && search.asked === folderPath && searchOpen && !browserOpen ? search : null;
  // Clamped rather than stored clamped, because the list it indexes into is
  // replaced whole every time an answer lands. -1 when there is nothing to
  // highlight, which is also what tells Enter to fall through to the form.
  const selIndex =
    searchHits && searchHits.matches.length
      ? Math.min(searchSel, searchHits.matches.length - 1)
      : -1;
  // Provisioning and working in place are the two that cannot both be true —
  // provisioning builds a separate worktree or clone, so there is no "this
  // folder" left to work in, and the server enforces exactly that
  // (`in_place = … and not is_provisioned`). Read through offerProvision so a
  // provision box that is not on screen cannot disable a box that is: an
  // in-place checkbox greyed out by an invisible control is unfixable from the
  // dialog.
  const provisionOn = offerProvision && provision;
  /** A plain new worktree: the one mode a Base branch applies to. */
  const worktreeMode = (!inPlace || laneNeedsWorktree) && !provisionOn;
  /** The Base branch pick is a remote-tracking name: the one that offers
   * "Work on x itself". */
  const baseIsRemote = !!(branches?.branches || []).find((b) => b.name === baseBranch)?.remote;
  /** "Work on x itself" is offered for origin's branches only: push, the
   * divergence check and the rebase all go through origin. */
  const canContinue = baseIsRemote && baseBranch.startsWith("origin/");
  /** The folder in the field is a git repo (as the server last said). */
  const isGit = folderCheck?.asked === folderPath && !!folderCheck?.isGit;
  /** Sessions on this device already editing the folder directly. */
  const sharers = device
    ? []
    : sessionsInFolder(liveRows || [], [folderPath, folderCheck?.asked === folderPath ? folderCheck.resolved || "" : ""]);
  const continueBranch =
    !!baseBranch && continueOn === baseBranch && canContinue ? remoteBranchName(baseBranch) : "";
  /** What Create will call the session — numbered past the names already
   * taken, as the server does — and the branch it cuts. */
  const planned = plannedName({
    prefix: (folderCheck?.asked === folderPath && folderCheck?.branchPrefix) || "",
    title,
    prompt,
    taken: device ? new Set<string>() : takenNames(liveRows || [], aliases),
    folder: folderPath,
  });
  const branchKnown = isGit && folderCheck?.branchPrefix !== undefined;
  /** Sessions on this device already working in this repo, any way. */
  const others = device
    ? []
    : sessionsInRepo(liveRows || [], [folderPath, folderCheck?.asked === folderPath ? folderCheck.resolved || "" : ""]);
  const baseLabel = baseBranch;
  /** Why Create must not launch the agent in the field ("" = go ahead). */
  const agentMissing = device ? "" : agentMissingReason(canonAgent(program), installed);
  // The account the server would start this agent on when none is picked
  // ("Next with room (Work)", lib/nextWithRoom). Several lines send it.
  const roomPick = device ? null : roomPickFor(authProfiles, canonAgent(program));
  /** The account this session will run as: the pick, or the app default it
   * inherits. Accounts are this device's; another device signs in with its
   * own, which this form knows nothing about. */
  const effectiveProfile = device
    ? undefined
    : (authProfiles?.profiles || []).find(
        (p) => p.id === effectiveProfileId(shownProfile(profileId, roomPick), authProfiles?.default_profile)
      );
  /** The agent's Model picker (Fable, Opus…): [] = no picker. */
  const agentModels = agentModelChoices(providers, canonAgent(program), effectiveProfile?.kind || "");
  /** Installed but known not signed in: it would stop at its sign-in. */
  const agentSignedOut = !device && !agentMissing && !!signedOut[canonAgent(program)];
  /** The one line under the agent while New's own swap stands. */
  const agentSwapped = !device && agentSwap && canonAgent(program) === agentSwap.to ? agentSwap : null;
  const swapNote = agentSwapped ? (
    <p className="nf-git-nudge nf-agent-swap" id="new-agent-swap" role="status">
      {agentSwapLine(agentSwapped.from, agentSwapped.to)}
    </p>
  ) : null;
  /** More options' summary line: what in it is NOT the default. */
  const moreBits: string[] = [];
  if (title.trim()) moreBits.push("named " + title.trim());
  if (splitOn) moreBits.push("split into workers");
  if (provisionOn) moreBits.push("provisioned");
  if (baseBranch) moreBits.push("from " + baseBranch);
  if (planFirst && planOk) moreBits.push("plan first");
  if (launchArgs.trim()) moreBits.push("flags");
  // The model lives in More options too (workspace sweep): a pick says so here.
  if (profileModel) moreBits.unshift("model " + profileModel);
  // Nothing changed: the fold's own words say what is in it.
  const moreSummary = moreBits.join(" · ");
  // A General session has no repo: every git choice of the form rests.
  const gitOn = config?.caps?.git !== false && !general;
  /** Open PR / Merge can be done for you (GitHub connected) — another
   * device's session is that device's business, so never greyed there. */
  const prOk = !!device || hasPrSupport(config?.caps);
  const prWhy = prNeedsGithubReason(PR_FALLBACK_HINT);
  /** Why a lane route can't be picked here ("" = it can). */
  const laneWhy = (lane: string): string =>
    plainFolder && !initRepo && lane !== "leave"
      ? "Not a git project, so nothing to commit — pick “Make it a project” to go further than Just the agent"
      : splitOn && lane === "leave"
      ? "Splitting into workers commits each worker into its branch — Commit keeps it all on this machine"
      : !prOk && (lane === "pr" || lane === "merge")
      ? prWhy
      : "";
  /** Why "Ask me before it ships" can't be used ("" = it can). */
  const askWhy = splitOn
    ? "Splitting into workers always asks you before anything leaves this machine"
    : askFirstApplies(draft.lane)
    ? ""
    : "Just the agent: nothing is committed, pushed or merged for you";
  const deepSummary = advancedSummary([
    ["ask me first", gitOn],
    ["workers", gitOn && mcpOk.reason !== SERVER_NO_SPLIT],
    ["provisioning", gitOn && offerProvision],
    // Only while the picker is (or is about to be) drawn: a repo whose one
    // branch is the checked-out one has nothing to pick.
    ["base branch", gitOn && worktreeMode && isGit && (branches === null || (!!branches.is_git && branches.branches.length > 0))],
    ["plan first", true],
    ["launch flags", true],
  ]);
  // Computed once for both readers: the aside inside the Git & workspace fold,
  // and submit's refusal to post a create the server is certain to refuse.
  const provisionBlocked = provisionBlockReason({
    provision: provisionOn,
    plainFolder,
    initRepo,
    folderPath,
  });
  // Why the selected "New worktree" will not survive the create, or "" when it
  // will. Derived beside provisionBlocked because it is the same kind of fact
  // about the same folder, and because the radio above it is now a positive
  // claim that has to be honest.
  const worktreeClamped = worktreeClampReason({
    inPlace,
    provisionOn,
    plainFolder,
    initRepo,
  });
  // Recomputed from the Folder field on every render rather than remembered, so
  // there is no state to forget to clear: see newFolderGate for the six writers
  // that would each have had to remember. Both readers come off the one value —
  // the confirm row (newFolderRow, below), and submit's refusal.
  const newFolderAsk = newFolderGate({
    // planGatePath answers the "is it already there" half, so the gate itself
    // only ever compares paths — one place for that question, so the confirm
    // row and submit's refusal cannot come to different conclusions about it.
    planPath: planGatePath(planFolder),
    planDisplay: planFolder.display,
    folderPath,
  });
  const newFolderBlocked = newFolderBlockReason({
    gate: newFolderAsk,
    confirmed: newFolderOk,
  });
  // The note is derived from the same fact as the gate above, and for the same
  // reason: nothing cleared it when the Folder field moved off the plan's path,
  // so a suggestion chip clicked after a `new:` plan left a muted line still
  // saying "Using ~/code/invoice-parser — a new folder" over a form whose
  // field, git nudge and Create had all moved on to somewhere else.
  const planNoteShown = planNoteFor({
    note: planNote,
    planPath: planFolder.path,
    folderPath,
  });

  const pickMatch = matchPicker(folderDo, setSearchOpen);

  /** The Folder field names a path that is not there (the server's check, for
   * the text now in the field). Start stays off until "Create this folder"
   * makes it — a mistyped path must never quietly become a new repo. */
  const folderMissing = folderCheck?.asked === folderPath && !!folderCheck?.missing;
  const missingLabel = homeRelative(
    (folderCheck?.asked === folderPath && folderCheck?.resolved) || folderPath,
    homePath
  );
  /** A plan's proposed folder still waiting to be made reads the same way. */
  const askFolder = newFolderAsk && !newFolderOk ? newFolderAsk : folderMissing ? missingLabel : "";
  // A typed name another session has: the server would refuse it, after the
  // dialog closed — so Start stays off, with the clash line as the reason.
  const startBlocked = runMode
    ? ""
    : askFolder && !general
    ? "No folder at " + askFolder + " — press “Create this folder”, or pick a folder that already exists."
    : plainAsk
    ? "This folder is not a git project. Pick another folder, make it a project, or go on anyway."
    : planned.clash
    ? nameClashText(planned.title)
    : agentMissing
    ? // The why (and Open Setup) is the note under the box on page 1 and
      // under the Agent field on the form; this is what the off Start says.
      "Can't start yet — pick an agent that's installed."
    : "";
  const createFolder = async () => {
    const full = (folderCheck?.asked === folderPath && folderCheck?.resolved) || folderPath;
    // Cut where the SERVER's OS cuts: `C:\Users\me\app` → `C:\Users\me` +
    // `app` (a "/"-only cut sent the whole path as the name, and /api/mkdir
    // refused it — "Create this folder" never worked on native Windows).
    const { parent, name } = splitPath(full.trim());
    if (!parent || !name || mkBusy) return;
    setMkBusy(true);
    setMkError("");
    try {
      const r = await dapi<{ path: string }>("/api/mkdir", { json: { path: parent, name } });
      // Exactly that folder now exists, empty and without git: the form reads
      // it as one (the non-git question appears), and a plan that proposed it
      // has had its yes.
      setFolderCheck({ asked: folderPath, plain: true, isGit: false, missing: false, resolved: r.path || full });
      if (newFolderAsk) setNewFolderOk(true);
      setError("");
      setPlanError("");
      // The button that had the caret is gone with the question: keep the
      // caret in the dialog (Esc, Enter) — on the field it was about, or on
      // page 1's sentence box.
      (page === 2 ? repoRef.current : describeRef.current)?.focus({ preventScroll: true });
    } catch (err) {
      setMkError(folderErrorText(errMsg(err), "field"));
    } finally {
      setMkBusy(false);
    }
  };
  const missingRow = askFolder ? (
    <MissingFolderRow label={askFolder} onCreate={() => void createFolder()} busy={mkBusy} error={mkError} />
  ) : null;
  /** The plain folder's answers (PlainFolderAsk, page 1 and the form). */
  const plainAskProps: PlainAskProps = {
    answer: plainAnswer,
    top: homeOrAbove(folderPath, homePath) || (folderCheck?.asked === folderPath && !!folderCheck.resolved && homeOrAbove(folderCheck.resolved, homePath)),
    onAnother: () => {
      setPlainOk("");
      setError("");
      // The Folder field, its text selected: type or Browse… another.
      if (page !== 2) setPage(2);
      setTimeout(() => {
        const el = document.getElementById("new-repo-path") as HTMLInputElement | null;
        el?.focus();
        el?.select();
      }, 0);
    },
    onMake: () => {
      setInitRepo(true);
      setInPlace(false);
      setError("");
    },
    onDirect: () => {
      setInitRepo(false);
      setInPlace(true);
      setPlainOk(folderPath);
      setError("");
      // A lane route commits, and a folder with no repo has nothing to
      // commit to.
      if (laneNeedsWorktree) draft.setLane("leave");
    },
    onChange: () => {
      setInitRepo(false);
      setPlainOk("");
    },
  };
  const plainNote = plainFolder && !general ? <PlainFolderAsk {...plainAskProps} /> : null;

  const {
    buildBody,
    postCreate,
    startRun,
    submit: submitRaw,
  } = newSessionSubmit({
    title,
    repoPath,
    general,
    prompt,
    program,
    planFirst,
    planOk,
    launchArgs,
    profileId,
    roomProfileId: roomPick?.profile_id || "",
    profileModel,
    strategy,
    inPlace,
    initRepo,
    provision,
    baseBranch,
    baseIsRemote,
    continueOn,
    activeTemplate,
    maxPieces,
    splitLimit,
    runMode,
    splitOn,
    laneNeedsWorktree,
    newFolderBlocked,
    provisionBlocked,
    draft,
    laneAtPress,
    deviceRef,
    autoRef,
    failedReopen,
    submitArmAt,
    setError,
    setPlanError,
    setPromptOpen,
    setPage,
    planFolderDo,
    startAnywayRef: startAnyway,
    onNoFolder: (path) => {
      // Not for a typed name or a run: those have their own form.
      if (!folderPath || general) return false;
      const gone = { asked: folderPath, plain: false, isGit: false, missing: true, resolved: path || folderPath };
      setFolderCheck(gone);
      shortReopen.current = true;
      return true;
    },
    onShort: (there) => {
      if (!startable.some((d) => d.device === there.device)) return false;
      shortReopen.current = true;
      setAutoPicked(false);
      setDevicePick(there.device);
      setShortThere(there);
      return true;
    },
    // A create (or a run's start) closes the dialog: the draft it was made
    // from is spent, so the next opening starts fresh. A session started
    // goes to its work: the page New was opened over goes too.
    closeDialog: () => {
      draftSpent.current = true;
      closeDialog();
      leavePageOver();
    },
  });
  // Never launch an agent this device doesn't have: the session would sit
  // "Idle" on "command not found". Said where the button was pressed.
  /** Page 1's General door: no folder to pick — the form, on the task. */
  const openGeneral = () => {
    placePicked.current = true;
    setGeneral(true);
    setError("");
    if (describe.trim() && !prompt.trim()) setPrompt(describe.trim());
    setPage(2);
    setTimeout(() => (document.getElementById("new-prompt") as HTMLTextAreaElement | null)?.focus(), 0);
  };
  /** A Where chip: the person's own pick, which the guess never overrides. */
  const pickPlace = (c: PlaceChip) => {
    placePicked.current = true;
    if (c.kind === "general") {
      setGeneral(true);
      return;
    }
    setGeneral(false);
    folderDo({ t: "user-set", path: c.path });
  };

  const submit = (over: { prompt?: string; many?: ManyStart } = {}) => {
    if (startBlocked) {
      setError(startBlocked);
      return;
    }
    if (agentMissing && !runMode) {
      // The why is already under the Agent field; this says it was Create
      // that refused.
      setError("Can't start yet — pick an agent that's installed.");
      return;
    }
    noteStartedAnyway(over.prompt ?? prompt);
    void submitRaw(over);
  };
  /** Several sessions from New's lines: the same checks as one start, then
   * one POST /api/instances/batch (lib/newSessionSubmit postMany). */
  const submitMany = async (m: ManyStart): Promise<boolean> => {
    if (startBlocked) {
      setError(startBlocked);
      return false;
    }
    if (agentMissing && !runMode) {
      setError("Can't start yet — pick an agent that's installed.");
      return false;
    }
    return submitRaw({ many: m });
  };

  /** Save as template…: the whole form, under the typed name. */
  // Another template's name is refused, not saved over: the server upserts
  // by name, so it would silently replace that one.
  const saveTplBlocked = !(saveTplName || "").trim()
    ? "Give it a name."
    : templateNameTaken(saveTplName || "", device ? templates : templatesNow()) ||
      (!folderPath && !prompt.trim() ? "Pick a folder or write a task first." : "");
  const saveAsTemplate = async () => {
    if (saveTplBlocked || saveTplName === null) return;
    const body = templateFromForm(
      {
        name: saveTplName,
        program: canonAgent(program),
        repoPath: folderPath,
        prompt,
        inPlace: inPlace && !laneNeedsWorktree,
        provision: provisionOn,
        strategy,
        initRepo,
        lane: draft.lane,
        askFirst: draft.askFirst,
      },
      device ? templates : templatesNow()
    );
    setSaveTplBusy(true);
    try {
      if (device) {
        const d = await dapi<{ templates?: Template[] }>("/api/templates", { json: body });
        setTemplates(d.templates || []);
      } else {
        setTemplates(await saveTemplate(body as unknown as Template));
      }
      setActiveTemplate(String(body.name));
      setSaveTplName(null);
      // Points at the strip it just appeared in (▶ / ⏰ on its chip); a click
      // opens Templates itself. Up for 6s — a link needs time to be read.
      toast(
        `Saved template “${body.name}” — Run on its chip at the top of New runs it, Schedule schedules it. Click to open Schedule.`,
        {
          onClick: () =>
            useUi.getState().openDialogFor("templates", templatesTarget({ fromNew: true, schedule: null })),
        }
      );
    } catch (err) {
      setError("Couldn't save the template: " + errMsg(err));
    } finally {
      setSaveTplBusy(false);
    }
  };

  /** Clear: the explicit way to throw a draft away (Create is the other). */
  const clearDraft = () => {
    resetForm("");
    window.setTimeout(() => describeRef.current?.focus(), 0);
  };
  const draftTyped = hasTypedDraft({ describe, title, prompt, prefilledPrompt: prefilledPrompt.current });

  /** Page 1's instant match landed (DescribeSection's startReview): the
   * sentence named exactly ONE folder this dialog knows, so no model turn.
   *
   * A git repo with an agent ready starts NOW, as the form's defaults would
   * start it: its own worktree on a new branch, the sentence as its task, a
   * name made from the task, the form's agent and account, and the agent's
   * own model (no profile_model — the Default). Where it started is said in
   * a toast, so it is never silent. The create's own guards still apply
   * (memory's Start anyway, a refusal reopening the form).
   *
   * Anything that would want a look first opens the form on that folder
   * instead, sentence as the task: a folder with no git repo (it would run
   * in the folder itself), or an agent that isn't installed or signed in. */
  const startFromMatch = (f: RepoSuggestion, text: string) => {
    setPlanNote("");
    setError("");
    // Into the form first, so the review, or a refused create's reopen,
    // lands on a form that holds the folder and the task.
    folderDo({ t: "user-set", path: f.path });
    setPrompt(text);
    carried.current = text;
    const label = f.name || leafName(f.path);
    if (!f.is_git || agentMissing || agentSignedOut) {
      setPage(2);
      // The same breath of hold as a plan's landing: the Enter that pressed
      // Start must not also press the form's.
      submitArmAt.current = Date.now() + SUBMIT_ARM_MS;
      focusFolderNext.current = true;
      return;
    }
    const body = buildBody({
      title: "",
      repoPath: f.path,
      prompt: text,
      inPlace: false,
      initRepo: false,
      provisioned: false,
    });
    delete body.profile_model;
    void postCreate(body).then((made) => {
      if (made) toast(`Started in ${label} on a new branch`, { duration: 5000 });
    });
  };

  const { startReview, cancelDescribe, setUpMyself } = describeFlow({
    describe,
    prompt,
    carried,
    describing,
    suggestions,
    startFromMatch,
    dapi,
    planRun,
    lastAnswer,
    submitArmAt,
    focusFolderNext,
    foldOpenedByPlan,
    folderDo,
    planFolderDo,
    setError,
    setTitle,
    setPrompt,
    setInPlace,
    setInitRepo,
    setNewFolderOk,
    setProvision,
    setAdvancedOpen,
    setPromptOpen,
    setPlanError,
    setPlanNote,
    setDescribing,
    setDescribeSlow,
    setDescribeSince,
    setDescribeFailed,
    setPage,
  });

  // ---- Page 1: New's one screen (components/work/NewWorkWindow) ----------
  // (Not a hook: this runs below the dialog's closed-state return.)
  const liveTitles = (liveRows || []).map((r) => r.title);
  /** `@name …` at the front: the running session it goes to; with several
   * names (`@a @b …`, T-176), each of them, once every name matches. */
  const sendAll = page === 1 && !batch ? addressedAll(boxMatch, describe, liveTitles) : [];
  const sendTo = sendAll[0] || null;
  const agentOf = (t: string) => (liveRows || []).find((r) => r.title === t)?.program || "";
  const sendToAgent = sendTo ? agentOf(sendTo) || boxMatch?.agent || "" : "";
  const sendAlso = sendAll.slice(1).map((t) => ({ title: t, agent: agentOf(t) }));
  const badName = page === 1 && !batch && !sendTo ? unknownName(describe, liveTitles) : "";
  /** Start makes several sessions: the switch shows and its first side is
   * chosen (never for a box addressed to a running session). */
  const manyOn = many.many && !sendTo && !badName;
  const manyOver = manyOn ? overMaxWords(many.tasks.length) : "";
  /** Each task's branch (or, outside a git folder, its name), numbered past
   * the names already taken and past the ones before it, as the server
   * names them. */
  const manyNames = (() => {
    if (!many.shown) return [];
    const taken = new Set<string>(device ? [] : takenNames(liveRows || [], aliases));
    const prefix = (folderCheck?.asked === folderPath && folderCheck?.branchPrefix) || "";
    const git = isGit && !general;
    return many.tasks.map((task) => {
      const nm = plannedName({ prefix, title: "", prompt: task, taken, folder: general ? "" : folderPath });
      taken.add(nm.title);
      return git ? nm.branch : nm.title;
    });
  })();

  /** Each line's place, in task order: the other project its words point
   * at (unless it is the chip's), and the one the person put it in. */
  const linePlaces = boxLines.map((t) => ({ other: otherPlace(lineGuesses[t], folderPath, general), picked: linePicks[t] || null }));
  const placeLine = (i: number, pick: LinePick | null) => {
    const t = boxLines[i];
    if (!t) return;
    setLinePicks((m) => {
      const next = { ...m };
      if (pick) next[t] = pick;
      else delete next[t];
      return next;
    });
  };
  /** One line: its other project, said under the box; "Use acme-api" moves
   * the chip (the line is the whole start) and puts the caret back in the
   * box, so Enter starts it there. It starts nothing itself. */
  const onePlace =
    !many.shown && !sendTo && !badName && linePlaces[0]?.other
      ? {
          name: linePlaces[0].other.name,
          onPick: () => {
            const o = linePlaces[0].other!;
            pickPlace({ kind: "repo", path: o.path, label: o.name, why: "", guessed: false });
            describeRef.current?.focus();
          },
        }
      : null;

  /** Start (Enter, Ctrl+Enter, the button): one session, through the one
   * start path, with the chips' agent, account, folder and computer and the
   * Route row's route — or, with `@name` at the front, a send. */
  const startNow = () => {
    const text = describe.trim();
    if (!text || keeping) return;
    if (sendAll.length > 1) {
      void sendToSessions(sendAll, addressedBody(describe));
      return;
    }
    if (sendTo) {
      void sendToSession(sendTo, addressedBody(describe));
      return;
    }
    if (badName) {
      setError(badName);
      return;
    }
    setError("");
    noteStartedAnyway(text);
    // Into the form too, so a refused create reopens on a form that holds it.
    setPrompt(text);
    carried.current = text;
    if (manyOn) {
      if (manyOver) {
        setError(manyOver);
        return;
      }
      // Several sessions, one per task, as the rows show them. The same
      // tasks keep the same request id, so a second press starts nothing.
      const tasks = batchTasks(many.tasks, linePicks);
      const key = JSON.stringify([device, tasks]);
      if (manyRequest.current.key !== key)
        manyRequest.current = { key, id: "new-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10) };
      setKeeping(true);
      void submitMany({ tasks, requestId: manyRequest.current.id }).finally(() => setKeeping(false));
      return;
    }
    submit({ prompt: text });
  };
  startNowRef.current = startNow;
  /** `@api-auth …`: typed into that session (queued if it is busy). */
  const sendToSession = async (target: string, words: string) => {
    if (!words) {
      setError("Write what " + target + " should do after its name.");
      return;
    }
    setKeeping(true);
    setError("");
    try {
      const r = await api<{ item?: { status?: string } }>("/api/router/send", {
        json: { text: words, target, how: "name", reason: "You named it", confidence: "high" },
      });
      toast((r.item?.status === "queued" ? "Queued for " : "Sent to ") + target);
      draftSpent.current = true;
      closeDialog();
    } catch (err) {
      setError("Couldn't send it to " + target + ": " + errMsg(err));
    } finally {
      setKeeping(false);
    }
  };
  /** `@api-auth @worker-ui …`: the same words typed into each (queued where
   * one is busy); the toast says how many got it, and who didn't. */
  const sendToSessions = async (targets: string[], words: string) => {
    if (!words) {
      setError("Write what " + targets.join(" and ") + " should do after their names.");
      return;
    }
    setKeeping(true);
    setError("");
    // All at once: each send waits for its session to take the words.
    const outcomes = await Promise.allSettled(
      targets.map((target) => api("/api/router/send", { json: { text: words, target, how: "name", reason: "You named them", confidence: "high" } })),
    );
    const got = targets.filter((_, i) => outcomes[i].status === "fulfilled");
    const failed = outcomes.flatMap((o, i) => (o.status === "rejected" ? [{ title: targets[i], error: errMsg(o.reason) }] : []));
    setKeeping(false);
    if (!got.length) {
      setError(sentToWords(got, failed));
      return;
    }
    toast(sentToWords(got, failed), failed.length ? { error: true } : undefined);
    draftSpent.current = true;
    closeDialog();
  };
  /** Start ▾ › Save as an idea in Your list instead: nothing starts. */
  const keepAsIdea = async () => {
    const text = describe.trim();
    if (!text || keeping) return;
    setKeeping(true);
    setError("");
    try {
      // Several lines: one idea per line, as Start would start them.
      const texts = manyOn ? many.tasks : [text];
      for (const t of texts) await api("/api/ideas", { json: { text: t } });
      toast(texts.length > 1 ? "Saved " + texts.length + " ideas in Your list" : "Saved as an idea in Your list");
      draftSpent.current = true;
      closeDialog();
    } catch (err) {
      setError("Couldn't save it: " + errMsg(err));
    } finally {
      setKeeping(false);
    }
  };
  /** Start ▾ › Schedule it instead…: a template with the dialog's whole
   * setup (agent, folder, route as far as a template carries one) and the
   * schedule, as Scheduled runs it. */
  const keepScheduled = async (sched: ScheduleFields) => {
    const raw = describe.trim();
    if (!raw || keeping) return;
    // Several lines: one timer per line, each under its own name (the server
    // keeps templates by name, so two the same would be one).
    const used = new Set<string>();
    const bodies = (manyOn ? many.tasks : [raw]).map((said) => {
      // The words that said when ("tonight", "every Friday") set the
      // schedule; the task goes without them.
      const task = scheduleFromText(said)?.prompt || said;
      let name = scheduleName(task);
      for (let k = 2; used.has(name); k++) name = scheduleName(task) + " " + k;
      used.add(name);
      return {
        ...templateFromForm(
          {
            name,
            program: canonAgent(program),
            repoPath: general ? "" : folderPath,
            prompt: task,
            inPlace: false,
            provision: false,
            strategy,
            initRepo: false,
            lane: draft.lane,
            askFirst: draft.askFirst,
          },
          device ? templates : templatesNow()
        ),
        schedule: scheduleBody(sched),
      };
    });
    const name = bodies.length > 1 ? bodies.length + " tasks" : [...used][0];
    setKeeping(true);
    setError("");
    try {
      // The names the server really saved them under (a taken name is kept
      // apart as "<name> 2"): Undo removes exactly these.
      const saved: string[] = [];
      const asked = [...used];
      for (const [i, body] of bodies.entries()) {
        const r = await dapi<{ template?: { name?: string } }>("/api/templates", { json: body });
        saved.push(String(r?.template?.name || asked[i] || ""));
      }
      if (!device) void ensureTemplates(true);
      toast(scheduledLine(sched), { message: name, ...scheduledActions(saved, dapi, !device) });
      draftSpent.current = true;
      // Back to the page it was opened over (Incoming stays Incoming).
      closeDialog();
    } catch (err) {
      setError("Couldn't schedule it: " + errMsg(err));
    } finally {
      setKeeping(false);
    }
  };

  /** The chips row's menus: agent, account, folder, computer. */
  const agentEntries: MenuEntry[] = (() => {
    const shown = providers.filter((p) => !installed || installed[p.name] !== false || p.name === program);
    const rows: MenuEntry[] = shown.map((p) => ({
      id: p.name,
      label: agentName(p.name),
      checked: canonAgent(program) === p.name,
      detail: agentPickNote(p.name, installed, device ? null : signedOut) || undefined,
      onSelect: () => chooseAgent(p.name),
    }));
    return rows.length ? rows : [{ label: "No agent found", disabled: "install one in Setup" }];
  })();
  const accountChip =
    !device && (authProfiles?.profiles || []).length > 0
      ? (() => {
          const profs = authProfiles?.profiles || [];
          // "Next with room (Work)" when the server names one and the
          // person picked none; else as it always read (lib/nextWithRoom).
          const { label, title, nowOn } = accountFace(profs, authProfiles?.default_profile, profileId, roomPick);
          const roomRow = (id: string) => (!profileId && roomPick?.profile_id === id ? "next with room" : undefined);
          const entries: MenuEntry[] = [
            { id: "", label: "The next one with room", detail: nowOn ? "now " + nowOn : undefined, checked: !profileId, onSelect: () => setAccount("") },
            { id: "default", label: "CLI's own login", detail: roomRow("default"), checked: profileId === "default", onSelect: () => setAccount("default") },
            { kind: "group" },
            ...profs.map((p) => ({ id: p.id, label: p.label || p.id, detail: roomRow(p.id), checked: profileId === p.id, onSelect: () => setAccount(p.id) })),
          ];
          return { label, entries, title };
        })()
      : null;
  /** "Another folder…": the floating folder picker, started where the chip
   * is; its pick sets the folder chip, nothing else changes. */
  const anotherFolder = () => {
    openFolderPicker({
      title: "Where should it start?",
      device: device || "",
      start: (!general && folderPath) || homePath || "",
      anchor: typeof document !== "undefined" ? document.getElementById("new-folder-chip") : null,
      onPick: (path) => pickPlace({ kind: "repo", path, label: leafName(path), why: "", guessed: false }),
    });
  };
  const folderChip = {
    general,
    label: general ? "General, no project" : leafName(folderPath) || "Pick a folder",
    title: general ? "No folder, no git: ask or do anything on this computer" : folderPath,
    entries: [
      // "No project" first (0.24's General, ledger W4): no folder, no git.
      { id: "general", label: "No project", detail: "no folder, no git", icon: "terminal" as const, checked: general, onSelect: () => pickPlace({ kind: "general", path: "", label: GENERAL_SAYS, why: "", guessed: false }) },
      { kind: "group" as const },
      // The name first, the path under it (shortened in the middle), the
      // full path as the row's tooltip (D10: two long paths read the same).
      ...suggestions.slice(0, 8).map((f) => ({
        id: f.path,
        label: f.name || leafName(f.path),
        sub: shortPath(f.path, homePath),
        title: f.path,
        checked: !general && f.path === folderPath,
        onSelect: () => pickPlace({ kind: "repo", path: f.path, label: f.name || leafName(f.path), why: "", guessed: false }),
      })),
      ...(folderPath && !general && !suggestions.some((f) => f.path === folderPath)
        ? [{ id: folderPath, label: leafName(folderPath), sub: shortPath(folderPath, homePath), title: folderPath, checked: true }]
        : []),
      { kind: "group" as const },
      {
        id: "other",
        label: "Another folder…",
        icon: "folder" as const,
        // The folder picker over the same box (judge 9, finding 4: it used to
        // open the long form, with other words): pick one and New stays as
        // it was, the chip on the folder picked.
        onSelect: () => anotherFolder(),
      },
    ] as MenuEntry[],
  };
  /** This computer's idle sessions (awake, waiting for a task): what "Start
   * here after sleeping idle sessions" puts to sleep first (0.24's "Sleep
   * idle agents first", ledger D5). */
  const idleHere = (liveRows || []).filter((r) => !r.title.includes("::") && hereSession(r).state === "idle").map((r) => r.title);
  const sleepThenStart = async () => {
    // The server's own "idle and unwatched" (the memory question's "Put
    // idle agents to sleep first"), then the start, here.
    try {
      toast(sleptLine(await memoryConfirmDeps.sleepIdle()));
    } catch (err) {
      setError("Couldn't put idle sessions to sleep: " + errMsg(err));
      return;
    }
    if (!device && !auto) {
      startNow();
      return;
    }
    startAfterSleep.current = true;
    setAutoPicked(false);
    setDevicePick("");
  };
  /** Saved setups ▾: a template into New (its agent, folder, route), its
   * task into the box. */
  const pickSetup = (t: Template) => {
    fillFromTemplate(t);
    // Its folder is this start's folder (not a guess, and not No project);
    // a setup without one keeps the folder New has.
    if (t.repo_path) {
      placePicked.current = true;
      setGeneral(false);
    }
    if (t.prompt) setDescribe(t.prompt);
    setError("");
    window.setTimeout(() => describeRef.current?.focus(), 0);
  };
  const setupTemplates = device ? templates : templatesNow();
  const setupProblem =
    setupName === null
      ? ""
      : setupNameProblem(setupName, setupTemplates) || (!folderPath && !general && !describe.trim() ? "Pick a folder or write a task first." : "");
  /** Start ▾ › Save this setup…: the chips, the folder, the task and the
   * route's lane, kept as a template (the store Templates and 0.24 use). */
  const saveSetup = async () => {
    if (setupName === null || setupProblem || setupBusy) return;
    const lane = laneOfRoute(route);
    const body = templateFromForm(
      {
        name: setupName.trim(),
        program: canonAgent(program),
        repoPath: general ? "" : folderPath,
        prompt: describe.trim(),
        inPlace: inPlace && !laneNeedsWorktree,
        provision: provisionOn,
        strategy,
        initRepo,
        lane: lane || draft.lane,
        askFirst: draft.askFirst,
      },
      setupTemplates
    );
    setSetupBusy(true);
    try {
      if (device) {
        const d = await dapi<{ templates?: Template[] }>("/api/templates", { json: body });
        setTemplates(d.templates || []);
      } else {
        setTemplates(await saveTemplate(body as unknown as Template));
      }
      setActiveTemplate(String(body.name));
      setSetupName(null);
      toast("Saved setup “" + body.name + "”: it is under Saved setups next time");
    } catch (err) {
      setError("Couldn't save the setup: " + errMsg(err));
    } finally {
      setSetupBusy(false);
    }
  };
  const short = shortThere && !auto && device === shortThere.device ? shortThere : null;
  /** Where's "start here anyway" (OD-64): this computer, past the memory
   * question, and started now when the task is written. */
  const startHereAnyway = () => {
    setShortThere(null);
    startAnyway.current = true;
    if (describe.trim()) startAfterSleep.current = true;
    setAutoPicked(false);
    setDevicePick("");
  };
  const computerChip =
    startable.length > 0 || autoActive
      ? {
          short: short ? { why: SHORT_HERE, onHere: startHereAnyway } : undefined,
          label: auto
            ? "Auto"
            : device
              ? (short ? "on " : "") + deviceLabel(startable.find((d) => d.device === device)!, startable, devicesResp?.self?.host || "")
              : "this computer",
          title: auto ? autoLine(decision, deciding) : "The computer the session lives on: its folders, its agents, its accounts",
          entries: [
            ...(autoActive ? [{ id: AUTO, label: "Auto", detail: "the computer with the most room", checked: auto, onSelect: () => setAutoPicked(true) }] : []),
            {
              id: "here",
              label: "This computer",
              detail: devicesResp?.self?.host || undefined,
              checked: !auto && !device,
              onSelect: () => {
                setAutoPicked(false);
                setDevicePick("");
              },
            },
            ...startable.map((d) => ({
              id: d.device,
              label: deviceLabel(d, startable, devicesResp?.self?.host || ""),
              checked: !auto && device === d.device,
              onSelect: () => {
                setAutoPicked(false);
                setDevicePick(d.device);
              },
            })),
            ...(idleHere.length
              ? [
                  { kind: "group" as const },
                  {
                    id: "sleep-start",
                    label: "Start here after sleeping idle sessions",
                    icon: "moon" as const,
                    disabled: describe.trim() ? undefined : "write the task first",
                    onSelect: () => void sleepThenStart(),
                  },
                ]
              : []),
          ] as MenuEntry[],
        }
      : null;
  const routeWhy = (id: string) => newRouteWhy(id, plans.data, { git: config?.caps?.git !== false, general, prOk, prWhy });

  /** The agent would stop at its own sign-in: said before Create, with the
   * way to fix it. Sign in… opens the sign-in window OVER the dialog (as the
   * pane's AgentBlocked banner does), so the form and its draft stay put;
   * closing it re-reads which agents are signed in. */
  const signedOutNote = (
    <p className="nf-git-nudge nf-agent-missing" id="new-agent-signin" role="status">
      {agentSignedOutLine(canonAgent(program))}{" "}
      <button
        type="button"
        className="linklike"
        id="new-agent-signin-btn"
        onClick={() => setSignInFor(canonAgent(program))}
      >
        Sign in…
      </button>
    </p>
  );
  /** Not installed: the sentence names Setup, and this opens it. */
  const missingNote = (
    <p className="nf-git-nudge nf-agent-missing" id="new-agent-missing" role="status">
      {agentMissing}{" "}
      <button
        type="button"
        className="linklike"
        id="new-agent-open-setup"
        onClick={() => {
          closeDialog();
          useUi.getState().openDialogFor("setup");
        }}
      >
        Open Setup
      </button>
    </p>
  );

  /** Page 1's sentence box. */
  const describeProps = {
    batch,
    describe,
    setDescribe,
    describing,
    describeRef,
    runMode,
    cancelDescribe,
    draft,
    planNoteShown,
    planError,
    setPlanError,
    describeFailed,
    // Every way out of a read that failed or ran out of time: the form, with
    // the sentence as its Task — never a start in a folder nobody was shown.
    fillFormInstead: setUpMyself,
    newFolderRow: missingRow,
    runBrowse,
    setRunBrowse,
    repoPath,
    folderDo,
    suggestions,
    device,
    homePath,
    onClear: draftTyped ? clearDraft : undefined,
    // Page 1 says why Start is off when the agent isn't installed, as the
    // form does — not only after a press lands on page 2.
    agentNote: agentMissing ? missingNote : agentSignedOut ? signedOutNote : null,
    agentLabel: agentName(canonAgent(program)),
    describeSince,
    onEnterStart: startReview,
  };

  /** The template strip's ▶ and ⏰ (this device's list only — another
   * device's template runs there). ▶ starts it now; New steps aside and
   * keeps what was typed for next time. */
  const runTpl = device
    ? undefined
    : (t: Template) => {
        closeDialog();
        void runTemplateNow(t.name);
      };
  const scheduleTpl = device
    ? undefined
    : (t: Template) =>
        useUi.getState().openDialogFor("templates", templatesTarget({ fromNew: true, schedule: t.name }));
  /** A template's name: fill the form from it (on page 1, then show it). */
  const pickTpl = (t: Template) => {
    fillFromTemplate(t);
    if (page === 1) {
      // Its own task wins; a template without one takes the sentence.
      if (!t.prompt && describe.trim()) {
        setPrompt(describe.trim());
        carried.current = describe.trim();
      }
      setPage(2);
    }
  };

  return (
    <div
      id="new-dialog"
      // Every pane — page 1, the full form and the Ticket tab — hangs from
      // the top-bar dialogs' one fixed top edge at its own natural height
      // (.top-dialog, Modal.css), so neither a tab click nor More options
      // ever moves the card's top, and New opens where Intake, Verify and
      // Schedule do.
      className="modal top-dialog"
      ref={rootRef}
      onClick={(e) => {
        if (e.target === e.currentTarget) closeDialog();
      }}
      onKeyDown={(e) => {
        // Tab stays inside the dialog (ui/Dialog's rules, SPEC §15.1).
        if (e.key === "Tab" && rootRef.current) trapTab(e, rootRef.current);
        if (e.key === "Escape") {
          e.preventDefault();
          // Escape out of the browser is a cancel, not merely a close: browsing
          // writes each selected row into the Folder field, so leaving it has to
          // hand the field back the way the browser found it.
          if (browserOpen) folderDo({ t: "browse-cancel" });
          else closeDialog();
        } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          // Page 1 (one session): Start, as Enter and the button do.
          if (oneScreen) {
            startNow();
            return;
          }
          // Page 1 has no visible form to submit: Start, as Enter does — the
          // agent reads the sentence and the form opens for review (see
          // ctrlEnterAction), never an unseen "untitled" session.
          if (ctrlEnterAction({ page, runMode }) === "start") startReview();
          else submit();
        }
      }}
    >
      {/* Focus: into the box on open, back to what opened New on close. */}
      <ModalFocus panel={rootRef} />
      <form
        id="new-form"
        ref={dropZoneRef}
        className={"ta-drop" + (oneScreen ? " nw-form" : "")}
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-dialog-title"
        onSubmit={(e) => {
          e.preventDefault();
          if (oneScreen) startNow();
          else submit();
        }}
      >
        {oneScreen ? (
          <>
          <NewWorkWindow
            titleId="new-dialog-title"
            text={describe}
            setText={(t) => {
              setDescribe(t);
              if (error) setError("");
            }}
            boxRef={describeRef}
            onStart={startNow}
            busy={keeping || error === "Creating…"}
            sendTo={sendTo}
            sendToAgent={sendToAgent}
            sendAlso={sendAlso}
            unknownName={badName}
            // The line above Start (ContinueThere) says who is on it now,
            // with Continue there: the older "Send it there instead" line
            // would say it twice.
            hint={null}
            many={sendTo || badName ? undefined : many}
            manyNames={manyNames}
            manyRoom={manyRoom}
            linePlaces={linePlaces}
            onPlaceLine={placeLine}
            onePlace={onePlace}
            setups={
              <SavedSetupsChip
                templates={setupTemplates}
                active={activeTemplate}
                onPick={pickSetup}
                onManage={() => useUi.getState().openDialogFor("templates", templatesTarget({ fromNew: true, schedule: null }))}
              />
            }
            boxTools={<BoxTools boxRef={describeRef} text={describe} setText={setDescribe} saved={savedPresets} onInserted={many.keepOne} />}
            kept={
              keptLine && keptStill(describe, keptText.current) ? (
                <p className="nw-kept" id="new-kept">
                  <Icon name="undo" size={14} />
                  <b>Kept from last time</b> · typing replaces it ·{" "}
                  <button type="button" className="linklike" id="new-kept-clear" title="Empty the box and start again" onClick={clearDraft}>
                    Clear
                  </button>
                </p>
              ) : null
            }
            keepMore={keepEntries({ onSaveSetup: () => setSetupName(""), onFileTicket: () => setTicketBrief(describe.trim()), several: manyOn })}
            below={
              setupName !== null ? (
                <SaveSetupRow name={setupName} setName={setSetupName} problem={setupProblem} busy={setupBusy} onSave={() => void saveSetup()} onCancel={() => setSetupName(null)} />
              ) : !sendTo && !badName && !many.shown ? (
                // "billing-export is on this: …" [Continue there], above
                // Start (wave 1.36). Start stays as it is.
                <ContinueThere
                  text={describe}
                  repoPath={general ? "" : repoPath}
                  rows={liveRows || []}
                  onDone={() => {
                    draftSpent.current = true;
                    closeDialog();
                  }}
                />
              ) : null
            }
            onSendInstead={(t) => {
              setDescribe(sendInsteadText(t, describe));
              describeRef.current?.focus();
            }}
            agent={{
              program: canonAgent(program),
              label: program ? agentName(canonAgent(program)) : "Pick an agent",
              title: "The agent that does the work",
              entries: agentEntries,
            }}
            account={accountChip}
            folder={folderChip}
            computer={computerChip}
            note={agentMissing ? missingNote : agentSignedOut ? signedOutNote : swapNote || missingRow || plainNote}
            purpose={plainFolder && !general && !initRepo ? NEW_PURPOSE_PLAIN : undefined}
            route={route}
            onRoute={(id) => setRoute(id)}
            plans={plans.data}
            kinds={kinds.data}
            routeWhy={routeWhy}
            routeWhose={routeWhose(defaultRoute, plans.data, projectRoute ? routeProject : "")}
            startNote={startNote(route, plans.data, { askFirst: draft.askFirst, gap: general ? null : repoGap })}
            recent={recent}
            onRecent={(r) => {
              setDescribe(r.isNew || !r.target ? r.text : sendInsteadText(r.target, r.text));
              describeRef.current?.focus();
            }}
            error={error === "Creating…" ? "" : error}
            onMore={setUpMyself}
            onCancel={closeDialog}
            onClose={closeDialog}
            onIdea={() => void keepAsIdea()}
            onSchedule={(sc) => void keepScheduled(sc)}
            scheduleFirst={scheduleFirst}
          />
          {ticketBrief !== null ? (
            <Dialog size="M" title="File it as a ticket" purpose="Your words become the ticket's brief, written into the tracker you pick." onCancel={() => setTicketBrief(null)}>
              <NewTicketPane brief={ticketBrief} onClose={() => setTicketBrief(null)} />
            </Dialog>
          ) : null}
          </>
        ) : (
        <>
        <NewHead onClose={closeDialog} plain={plainFolder && !general && !initRepo} />

        <div className="nf-body">
          {(startable.length > 0 || autoActive) && !batch && (
            // Only once a second device is there to pick: with one device
            // there is nothing to choose and nothing worth saying.
            <div id="new-device-row" className="rt-row rt-row-top">
              <span className="rt-label">Runs on</span>
              <div className="rt-ctl">
                <Picker
                  id="new-device"
                  label="Runs on"
                  value={auto ? AUTO : device}
                  onChange={(v) => {
                    setAutoPicked(v === AUTO);
                    if (v !== AUTO) setDevicePick(v);
                  }}
                  title="The computer the session lives on — its folders, its agents, its accounts"
                  items={[
                    ...(autoActive ? [{ id: AUTO, label: "Auto" }] : []),
                    {
                      id: "",
                      label: devicesResp?.self?.host ? devicesResp.self.host + " (this computer)" : "This computer",
                    },
                    ...startable.map((d) => ({
                      id: d.device,
                      label: deviceLabel(d, startable, devicesResp?.self?.host || ""),
                    })),
                  ]}
                />
                {auto && (
                  <span
                    id="new-auto-line"
                    className={"nf-auto-line muted" + (decision && !decision.here ? " nf-auto-away" : "")}
                    // Each computer's fit score: Settings › Experimental ›
                    // Placement details (lib/experiments).
                    title={
                      placementDetails
                        ? (decision?.candidates || []).map((c) => `${c.label}: ${c.eligible ? "score " + c.score : c.excluded}`).join("\n")
                        : undefined
                    }
                  >
                    {autoLine(decision, deciding)}
                  </span>
                )}
              </div>
            </div>
          )}
          {page === 1 ? (
            <>
              <DescribeSection {...describeProps} />
              {/* The one-click door to a General session: no folder to pick,
                  straight to the task. */}
              {!batch && (
                <button type="button" id="new-general-door" className="nf-general-door" onClick={openGeneral}>
                  <span className="nf-general-door-title">{GENERAL_SAYS}</span>
                  <span className="nf-general-door-says muted">
                    General — no project needed: no repo, no git. Type what you want and go.
                  </span>
                </button>
              )}
              {/* The second door, under the first: a saved setup, run now,
                  scheduled, or filled in. Not for a batch (that is a list). */}
              {!batch && (
                <TemplatesStrip
                  landing
                  templates={templates}
                  activeTemplate={activeTemplate}
                  onPick={pickTpl}
                  onRun={runTpl}
                  onSchedule={scheduleTpl}
                />
              )}
            </>
          ) : (
            <>
              {/* The form reads in the order a person thinks (workspace sweep,
                  pass 2): what (the task), where (the place, the folder and
                  how it works in it), who (the agent, beside the folder),
                  then the extras under More options — the model, templates,
                  a name, how far it goes. "Runs on" stays above it all. */}
              <TaskField
                prompt={prompt}
                setPrompt={setPrompt}
                presetValue={presetValue}
                setPresetValue={setPresetValue}
                savedPresets={savedPresets}
              />

              <WhereRow
                guess={placeGuess}
                general={general}
                folder={repoPath}
                guessing={guessing}
                onPick={pickPlace}
              />

              <div className="nf-quick">
                {general ? (
                  <GeneralPlace
                    onChange={() => {
                      placePicked.current = true;
                      setGeneral(false);
                    }}
                  />
                ) : (
                <FolderField
                  device={device}
                  repoRef={repoRef}
                  repoPath={repoPath}
                  folderPath={folderPath}
                  folderDo={folderDo}
                  search={search}
                  searchHits={searchHits}
                  searchSel={searchSel}
                  setSearchSel={setSearchSel}
                  setSearchOpen={setSearchOpen}
                  selIndex={selIndex}
                  browserOpen={browserOpen}
                  pickMatch={pickMatch}
                />
                )}
                <AgentFields
                  program={program}
                  providers={providers}
                  installed={installed}
                  signedOut={device ? null : signedOut}
                  setAgent={chooseAgent}
                  device={device}
                  authProfiles={authProfiles}
                  profileId={profileId}
                  pendingProfile={pendingProfile}
                  setAccount={setAccount}
                  closeDialog={closeDialog}
                  foldMissing
                />
              </div>
              {agentMissing && missingNote}
              {agentSignedOut && signedOutNote}
              {!agentMissing && !agentSignedOut && swapNote}

              {!general && (
              <FolderAids
                searchHits={searchHits}
                selIndex={selIndex}
                searchListRef={searchListRef}
                setSearchSel={setSearchSel}
                pickMatch={pickMatch}
                homePath={homePath}
                newFolderRow={missingRow}
                gitAsked={config?.caps?.git !== false}
                plainFolder={plainFolder}
                initRepo={initRepo}
                armInitRepo={armInitRepo}
                suggestions={suggestions}
                folderPath={folderPath}
                folderDo={folderDo}
                browserOpen={browserOpen}
                device={device}
              />
              )}

              {gitOn && (
                <WorksIn
                  inPlace={inPlace}
                  setInPlace={setInPlace}
                  setProvision={setProvision}
                  provisionOn={provisionOn}
                  laneNeedsWorktree={laneNeedsWorktree}
                  draft={draft}
                  splitOn={splitOn}
                  setSplit={setSplit}
                  worktreeClamped={worktreeClamped}
                  isGit={isGit}
                  name={branchKnown ? planned : null}
                  prefix={(folderCheck?.branchPrefix as string) || ""}
                  baseLabel={baseLabel}
                  continueBranch={continueBranch}
                  sharers={sharers}
                  others={others}
                  plainFolder={plainFolder}
                  plain={plainAskProps}
                />
              )}

              {/* Everything a first session doesn't need: shut by default,
                  with a summary of anything in it that is not the default. */}
              {gitOn && (
                // The route of a single session (SPEC §7.3), on the form
                // itself and never under the fold (SPEC §7.3 "never under
                // More options"; first-time judge, finding 9): Just the
                // agent or one of the four lane routes. Open a PR / Merge
                // need GitHub: greyed, with the sentence as the reason,
                // until it is connected.
                <div id="new-ft-row" className="rt-row rt-row-top" data-caps="git">
                  <span className="rt-label">Route</span>
                  <div className="rt-ctl">
                    {splitOn ? (
                      // A split run carries a lane: the four lane routes.
                      <LaneRoutePicker
                        id="new-lane-form"
                        label="Route"
                        value={draft.lane}
                        onChange={(l) => setRoute(routeOfLane(l))}
                        disabledReason={Object.fromEntries(LANE_ORDER.map((l) => [l, laneWhy(l)]).filter(([, w]) => w))}
                      />
                    ) : (
                      // One session: every saved route (the one start path takes `plan`).
                      <div id="new-lane-form" className="lane-route-picker">
                        <RoutePickerView
                          label="Route"
                          value={route}
                          onChange={(id) => setRoute(id)}
                          plans={plans.data}
                          kinds={kinds.data}
                          why={(id) => routeWhy(id) || (laneOfRoute(id) ? laneWhy(laneOfRoute(id)) : "")}
                        />
                      </div>
                    )}
                    {!prOk && (
                      <p className="nf-opt-help muted" id="new-ft-github" title={prWhy}>
                        Open a PR and Merge when green need GitHub — connect it in{" "}
                        <button
                          type="button"
                          className="linklike"
                          id="new-ft-github-connect"
                          title="Open Settings → Connections (what you typed here stays)"
                          onClick={() => {
                            // The draft survives the close (openingMode keeps
                            // anything typed), as Agent → Manage relies on.
                            closeDialog();
                            openSettings("connections");
                          }}
                        >
                          Settings → Connections
                        </button>
                        .
                      </p>
                    )}
                  </div>
                </div>
              )}

              <details
                id="new-advanced"
                className="nf-advanced"
                open={advancedOpen}
                onToggle={(e) => {
                  const el = e.target as HTMLDetailsElement;
                  setAdvancedOpen(el.open);
                  // Opened: bring what it holds on screen, rather than leave
                  // it below the fold of the scrolling body.
                  if (el.open && typeof el.scrollIntoView === "function")
                    el.scrollIntoView({ behavior: "smooth", block: "start" });
                }}
              >
                <summary>
                  {FOLD_WORDS}
                  {moreSummary ? (
                    <span className="nf-fold-sum" id="new-advanced-sum">
                      — {moreSummary}
                    </span>
                  ) : null}
                </summary>
                <div className="nf-advanced-body">
                  <TemplatesStrip
                    templates={templates}
                    activeTemplate={activeTemplate}
                    onPick={pickTpl}
                    onRun={runTpl}
                    onSchedule={scheduleTpl}
                  />
                  <p className="nf-tpl-hint muted" id="new-templates-hint">
                    Templates save this whole form (folder, agent, task, how far it goes) to run again or schedule.
                  </p>

                  {/* The model: most sessions keep the agent's own (a rare
                      choice, so it lives here). */}
                  <ModelRow
                    agentModels={agentModels}
                    accountPin={(!device && effectiveProfile?.model) || ""}
                    selectedProfile={selectedProfile}
                    profileId={profileId}
                    profileModel={profileModel}
                    setProfileModel={setProfileModel}
                    profileModels={profileModels}
                    program={program}
                    canonAgent={canonAgent}
                  />

                  <label>
                    <span>
                      Name{" "}
                      <span className="muted">
                        — optional; empty names it from the task
                      </span>
                    </span>
                    <input
                      id="new-title"
                      ref={titleRef}
                      autoComplete="off"
                      maxLength={MAX_TITLE_LEN}
                      placeholder={planned.from === "none" ? "named from the task" : planned.title}
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                    />
                  </label>

                  <SaveTemplateRow
                    saveTpl={{
                      name: saveTplName,
                      setName: setSaveTplName,
                      busy: saveTplBusy,
                      save: () => void saveAsTemplate(),
                      blocked: saveTplBlocked,
                    }}
                  />

                  {/* What a first-hour session can't use yet, folded once
                      more. The summary names only what is inside. */}
                  <details
                    id="new-deep"
                    className="nf-advanced nf-deep"
                    open={deepOpen}
                    onToggle={(e) => {
                      const el = e.target as HTMLDetailsElement;
                      // A <details> inside a <details>: the inner one's
                      // toggle bubbles to the outer handler, so only ours.
                      e.stopPropagation();
                      setDeepOpen(el.open);
                      if (el.open && typeof el.scrollIntoView === "function")
                        el.scrollIntoView({ behavior: "smooth", block: "nearest" });
                    }}
                  >
                    <summary>
                      Advanced
                      <span className="nf-fold-sum" id="new-deep-sum">
                        — {deepSummary}
                      </span>
                    </summary>
                    <div className="nf-advanced-body">
                      {gitOn && (
                        <label
                          className={"check rt-ask" + (askWhy ? " disabled" : "")}
                          id="new-ask-row"
                          title={askWhy || ASK_FIRST_DESC}
                        >
                          <input
                            type="checkbox"
                            id="new-lane-form-ask"
                            checked={!askWhy && draft.askFirst}
                            disabled={!!askWhy}
                            onChange={(e) => draft.setAskFirst(e.target.checked)}
                          />
                          {ASK_FIRST_LABEL}
                          {askWhy && !splitOn && <span className="muted"> (needs Commit or further)</span>}
                        </label>
                      )}

                      {gitOn && (
                        // "Let it split into up to N workers if it's worth it":
                        // the form's folder and Task become the lead's.
                        <div id="new-split-row" data-caps="git">
                          <SplitCheck
                            id="new-split"
                            split={split}
                            onSplit={toggleSplit}
                            gate={mcpOk}
                            maxPieces={clampSplit(maxPieces, splitLimit)}
                            onMaxPieces={(n) => setMaxPieces(clampSplit(n, splitLimit))}
                            limit={splitLimit}
                            text={prompt || describe}
                          />
                          {!splitOn && mcpOk.reason !== SERVER_NO_SPLIT && (
                            <p className="nf-opt-help muted" id="new-split-help">
                              Lets the agent break a big task into up to {clampSplit(maxPieces, splitLimit)} parallel
                              workers — you approve the split first.
                            </p>
                          )}
                          {splitSum && (
                            <p className="rt-sum" aria-live="polite">
                              {splitSum.lead} {splitSum.tail && <span className="muted">{splitSum.tail}</span>}{" "}
                              <span className="muted">
                                The account, plan-first, launch flags and git options don't apply to a split.
                              </span>
                            </p>
                          )}
                        </div>
                      )}

                      {gitOn && (
                        <GitOptions
                          provision={provision}
                          setProvision={setProvision}
                          setInPlace={setInPlace}
                          provisionOn={provisionOn}
                          offerProvision={offerProvision}
                          provisionBlocked={provisionBlocked}
                          armInitRepo={armInitRepo}
                          strategy={strategy}
                          setStrategy={setStrategy}
                          worktreeMode={worktreeMode}
                          branches={branches}
                          baseBranch={baseBranch}
                          setBaseBranch={setBaseBranch}
                          canContinue={canContinue}
                          continueOn={continueOn}
                          setContinueOn={setContinueOn}
                          initRepo={initRepo}
                          setInitRepo={setInitRepo}
                          isGit={isGit}
                          plainFolder={plainFolder}
                        />
                      )}

                      <PlanFirstRow
                        prompt={prompt}
                        planOk={planOk}
                        planFirst={planFirst}
                        setPlanFirst={setPlanFirst}
                      />

                      <LaunchFold
                        launchOpen={launchOpen}
                        setLaunchOpen={setLaunchOpen}
                        launchArgs={launchArgs}
                        setLaunchArgs={setLaunchArgs}
                        program={program}
                      />
                    </div>
                  </details>
                </div>
              </details>
            </>
          )}
        </div>
        {/* "billing-export is on this: …" [Continue there] — what is typed
            continues work a session already has (wave 1.36). Start below
            stays as it is. */}
        {!runMode && open && page === 2 ? (
          <ContinueThere
            text={prompt}
            repoPath={general ? "" : repoPath}
            rows={liveRows || []}
            onDone={() => {
              draftSpent.current = true;
              closeDialog();
            }}
          />
        ) : null}
        <FooterActions
          error={error}
          page={page}
          setPage={setPage}
          runMode={runMode}
          describing={describing}
          describeSlow={describeSlow}
          draft={draft}
          startRun={startRun}
          startReview={startReview}
          setUpMyself={setUpMyself}
          startBlocked={startBlocked}
        />
        </>
        )}
      </form>
      {/* Portalled over the dialog. Its keys stop here: the dialog's own
          Escape / Ctrl+Enter must not see what is typed into the login. */}
      {signInFor && (
        <div className="nf-signin-host" onKeyDown={(e) => e.stopPropagation()}>
          <SignInWindow
            provider={signInFor}
            onClose={() => {
              setSignInFor("");
              notifyConnectionsChanged();
              refreshAgentState();
            }}
          />
        </div>
      )}
    </div>
  );
}

/** The full form's head (More options, and a batch from Intake): the same
 * title and line as New's one screen, the ×. No tabs (decision 87). */
function NewHead({ onClose, help, plain }: { onClose(): void; help?: ReactNode; plain?: boolean }) {
  // "It starts on its own branch" only while it is true (wave 1.20, N5).
  return <NewWorkHead title={NEW_TITLE} purpose={plain ? NEW_PURPOSE_PLAIN : NEW_PURPOSE} onClose={onClose} titleId="new-dialog-title" help={help} />;
}

/** New's typed task, kept for the next opening after a reload. */
const NEW_DRAFT_KEY = "mf.new.draft";

function readNewDraft(): string {
  try {
    return localStorage.getItem(NEW_DRAFT_KEY) || "";
  } catch {
    return "";
  }
}

function keepNewDraft(text: string): void {
  try {
    if (text.trim()) localStorage.setItem(NEW_DRAFT_KEY, text);
    else localStorage.removeItem(NEW_DRAFT_KEY);
  } catch {
    /* private mode: the draft lives as long as the page */
  }
}
