/** Settings › General (SPEC §9.3): four cards on ui/Card + ui/Row.
 *
 *   Help          What's new · Show the welcome again · How MindFlock works ·
 *                 Show hints · Show feature tips (no tour list: SPEC §10.3)
 *   Card buttons  Plain · Friendly · Casual, the words on Needs you cards
 *                 (OD-44: Friendly by default, and the switch ships)
 *   Sessions      Restart agents when MindFlock starts again · Keep earlier output
 *                 after a restart · Long-command alert after · Search past
 *                 sessions
 *   Start-up      Default folder for new sessions
 *
 * Moved out (T-061): the terminal's scroll speed to Appearance › Terminal;
 * the cost rows and Resume when usage comes back to Accounts & limits ›
 * Spending (screens/Spending.tsx); keep awake, make room when the CPU is
 * busy, keep helpers in check and sleep idle agents to Health › This
 * computer (screens/ThisComputer.tsx). Those four rows are still defined
 * here (ThisComputerRows) beside their words, which tests and the search
 * index read. */

import { useCallback, useEffect, useState } from "react";
import { api } from "../../../api/client";
import type { FairShareStatus, KeepAwakeStatus } from "../../../api/types";
import { pinFairShare } from "../../../lib/fairShare";
import { searchStatus, searchStatusText, setSearchEnabled, type SearchStatus } from "../../../lib/sessionSearch";
import { toast } from "../../../lib/toast";
import { useConfig } from "../../../state/queries";
import { displayName, useUi } from "../../../state/store";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { SHOW_WELCOME_AGAIN, showWelcome } from "../../onboarding/WelcomeTour";
import { openWhatsNew } from "../../whatsNew/WhatsNew";
import { HOW_IT_WORKS_TITLE, HowItWorks, openHowItWorks } from "../../onboarding/HowItWorks";
import { SEARCH_SETTING_LABEL, SEARCH_SETTING_NOTE } from "../../omnibox/SessionSearchSetting";
import { setCardWordSet, WORD_SET_LABELS, WORD_SETS, type WordSet } from "../../../lib/cardFace";
import { useCardWordSet } from "../../../lib/cardWords";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Segment } from "../../ui/Segment";
import { Switch } from "../../ui/Switch";
import { savedAt, SettingChoiceRow, SettingNumberRow, SettingSwitchRow, SettingTextRow, storedOn } from "../rows";
import { useSettings } from "../useSettings";
import "./General.css";

export function General(_: ScreenProps) {
  return (
    <>
      <Help />
      <CardWordsCard />
      <Card title="Sessions">
        <SettingSwitchRow
          id="general-revive-on-start"
          group="general"
          field="revive_on_start"
          label={
            <>
              {REVIVE_LABEL}
              <InfoTip>{REVIVE_NOTE} On: agents that were running start again, two at a time, and an agent the system killed for memory comes back once memory recovers, at most 3 times an hour.</InfoTip>
            </>
          }
          help="Off: they come back asleep, and a crashed one waits for Start"
        />
        <SettingSwitchRow
          id="general-save-scrollback"
          group="general"
          field="save_scrollback"
          dflt={true}
          label={
            <>
              {SCROLLBACK_LABEL}
              <InfoTip>{SCROLLBACK_NOTE} The text is saved on this computer (in ~/.mindflock/scrollback, readable only by you) and deleted with the session. It is shown, never sent to the agent.</InfoTip>
            </>
          }
          help="Shows the old output, dimmed, above the new"
        />
        <SettingNumberRow
          id="general-long-command"
          group="general"
          field="long_command_minutes"
          unit="min"
          default={10}
          label={
            <>
              Long-command alert after
              <InfoTip>A command an agent started that still uses CPU or disk after this long shows on its session's row and in a card, where you can stop it or leave it. Dev servers, watchers and jobs the agent said would take long are never counted. 0 turns it off.</InfoTip>
            </>
          }
          help="Says when an agent's command runs this long; 0 is off"
        />
        <SessionSearchRow />
      </Card>
      <Card title="Start-up">
        <SettingTextRow
          id="general.default_folder"
          group="general"
          field="default_folder"
          wide
          placeholder="~/.mindflock/default"
          label="Default folder for new sessions"
          help="Where a session starts when no project is picked"
        />
      </Card>
    </>
  );
}

/** The switch's words (exported for tests). */
export const REVIVE_LABEL = "Restart agents when MindFlock starts again";
export const REVIVE_NOTE =
  "Off: after the computer was turned off, sessions come back asleep and wake when you open them; after a crash their agent stays closed until you press Start, so a crash can't refill memory.";

/** Saved scrollback (backend/web/core/scrollback_store.py): each agent pane's
 * text is saved when it changed and printed, dimmed under a dated divider,
 * into the pane the session next starts in (after a reboot or a sleep).
 * Unset reads as ON (see settings.GeneralSettings). */
export const SCROLLBACK_LABEL = "Keep earlier output after a restart";
export const SCROLLBACK_NOTE =
  "After a reboot or a sleep, the agent's new screen starts with what it showed before, dimmed and marked as earlier output.";

/** "Search past sessions" (backend/web/core/session_search.py), per device.
 * It goes through PUT /api/session-search/settings, not a plain settings
 * save, so turning it on starts indexing at once and turning it off deletes
 * the index there and then. Keeps the id the search index lands on. */
function SessionSearchRow() {
  const [st, setSt] = useState<SearchStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    searchStatus()
      .then(setSt)
      .catch(() => {});
  }, []);
  useEffect(() => load(), [load]);
  useEffect(() => {
    if (!st?.enabled) return;
    const t = window.setInterval(load, 10_000);
    return () => window.clearInterval(t);
  }, [st?.enabled, load]);
  const flip = (on: boolean) => {
    setBusy(true);
    setSearchEnabled(on)
      .then((next) => {
        setSt(next);
        toast(on ? "Session search is on. The first index takes a few minutes." : "Session search is off. Its copy was deleted.");
      })
      .catch((err: Error) => toast("Couldn't change session search: " + err.message))
      .finally(() => setBusy(false));
  };
  const unavailable = st !== null && !st.available;
  const status = st ? searchStatusText(st) : "";
  return (
    <Row
      id="general-session-search"
      label={
        <>
          {SEARCH_SETTING_LABEL}
          <InfoTip>{SEARCH_SETTING_NOTE}</InfoTip>
        </>
      }
      help={status || "Keeps a local copy of conversations so search can find them"}
    >
      <Switch checked={!!st?.enabled} disabled={busy || st === null || unavailable} onChange={flip} />
    </Row>
  );
}

/** Help: What's new, "Show the welcome again" (the one welcome card, in the
 * corner: the only tour, SPEC §10.3 — no tour list), the picture of how it
 * works, and the hints switches. Turning hints back on re-arms every hint the
 * person dismissed. Keeps the id `general-tours` (deep links, the search
 * index, the sidebar's Help menu). */
function Help() {
  const enabled = useUi((s) => s.hintsEnabled);
  const setHintsEnabled = useUi((s) => s.setHintsEnabled);
  const tipsOn = useUi((s) => s.tipsEnabled);
  const setTipsEnabled = useUi((s) => s.setTipsEnabled);
  return (
    <div className="general-help" id="general-tours">
      <Card title="Help">
        <Row id="general-whats-new" label="What's new" help="The new features in this release">
          <Button size="sm" variant="quiet" onClick={openWhatsNew}>
            Show
          </Button>
        </Row>
        {/* The one welcome card again, in the corner: Got it, or Show me around. */}
        <Row id="general-welcome" label={SHOW_WELCOME_AGAIN} help="The card from your first session, with its one-minute look around">
          <Button size="sm" variant="quiet" data-help-row="welcome" onClick={() => showWelcome()}>
            Show
          </Button>
        </Row>
        {/* The picture of how it fits together. */}
        <Row label={HOW_IT_WORKS_TITLE} help="Sessions, routes and what needs you, in one picture" className="general-how" >
          <Button size="sm" variant="quiet" data-help-row="how-it-works" onClick={openHowItWorks}>
            Show
          </Button>
        </Row>
        <Row id="general-hints" setting="prefs.hints" label="Show hints" help="Small tips beside the controls they explain">
          <Switch
            checked={enabled}
            onChange={(on) => {
              setHintsEnabled(on);
              if (!savedAt("general-hints")) toast(on ? "Hints re-enabled" : "Hints turned off");
            }}
          />
        </Row>
        {/* Feature tips (lib/featureTips): their own switch, per browser. */}
        <Row id="general-feature-tips" setting="browser.feature_tips" label="Show feature tips" help="One tip at a time about a feature you have not used yet" chips={["This browser"]}>
          <Switch
            checked={tipsOn}
            onChange={(on) => {
              setTipsEnabled(on);
              if (!savedAt("general-feature-tips")) toast(on ? "Feature tips on" : "Feature tips off");
            }}
          />
        </Row>
      </Card>
      <HowItWorks />
    </div>
  );
}

/** Card buttons (OD-44): which of the three word sets a decision card's two
 * buttons use (lib/cardFace CARD_WORDS). Kept in this browser, like the
 * theme; the line under each button, which says what it will do, is the
 * same in every set. */
/** "Friendly (Looks great / Not quite…)" → ["Friendly", "Looks great / Not quite…"]. */
function wordSetParts(label: string): [name: string, example: string] {
  const at = label.indexOf(" (");
  return at < 0 ? [label, ""] : [label.slice(0, at), label.slice(at + 2).replace(/\)$/, "")];
}

function CardWordsCard() {
  const set = useCardWordSet();
  const example = wordSetParts(WORD_SET_LABELS[set])[1];
  return (
    <Card title="Card buttons">
      <Row
        id="card-words"
        label="Words on the buttons"
        help={"The Yes and No on a Needs you card" + (example ? ": " + example : "")}
        chips={["This browser"]}
      >
        <Segment
          value={set}
          onChange={(v) => {
            setCardWordSet(v as WordSet);
            savedAt("card-words");
          }}
          options={WORD_SETS.map((k) => ({ value: k, label: wordSetParts(WORD_SET_LABELS[k])[0] }))}
        />
      </Row>
    </Card>
  );
}

/* ---- Health › This computer: the rows ThisComputer.tsx draws ---- */

/** What sessions run in, keep awake, make room when the CPU is busy, keep
 * helpers in check and sleep idle agents: one card's rows
 * (screens/ThisComputer.tsx). */
export function ThisComputerRows({ envChip = () => undefined }: { envChip?: EnvChip } = {}) {
  return (
    <>
      <MultiplexerRow chips={envChip("general.multiplexer")} />
      <KeepAwakeRow chips={envChip("general.keep_awake")} />
      <FairShareRow chips={envChip("general.fair_share")} />
      <SelfWatchRow chips={envChip("general.self_watch")} />
      <SleepIdleRow />
    </>
  );
}

/** The "Set by environment" chip a row carries when an environment variable
 * overrides its setting (SPEC §9.1), by registry id. */
export type EnvChip = (id: string) => string[] | undefined;

/** Sleeping agents (backend/web/core/sleep.py): an agent whose turn ended
 * and that has sat idle, unwatched, with nothing queued or waiting for it
 * this many minutes has its CLI and MCP servers stopped to give their memory
 * back; opening it or sending it anything wakes it. Empty = 45, 0 = never. */
function SleepIdleRow() {
  return (
    <SettingNumberRow
      id="general-sleep-idle"
      group="general"
      field="sleep_idle_minutes"
      unit="min"
      default={45}
      label={
        <>
          Put idle agents to sleep after
          <InfoTip>
            An agent that finished its turn and sits unwatched, with nothing queued, stops its CLI and MCP servers
            to free their memory and shows Sleeping. Opening it or sending it anything wakes it, back in the same
            conversation. While memory is low this happens after 5 minutes.
          </InfoTip>
        </>
      }
      help="Frees an unwatched agent's memory; it wakes when you open it. 0 is never"
    />
  );
}

/** Fair share of the CPU (backend/web/core/fair_share.py): while the CPU is
 * busy, a session whose commands kept it busy for minutes steps back (a
 * lower CPU weight, never a cap) so new and small work gets room. Unset reads
 * as ON (see settings.GeneralSettings). Lists the sessions marked "never slow
 * this session down", each with Allow. */
export const FAIR_SHARE_LABEL = "Make room for new work when the CPU is busy";
export const FAIR_SHARE_NOTE =
  "A session whose commands have kept the CPU busy for minutes steps back while the machine is busy, so a new or small job gets the CPU first. Nothing is stopped or capped: it still uses every idle cycle.";

function FairShareRow({ chips }: { chips?: string[] }) {
  const s = useSettings();
  const on = storedOn(s.get("general", "fair_share"), true);
  const [st, setSt] = useState<FairShareStatus | null>(null);
  const load = () =>
    api<FairShareStatus>("/api/fair-share")
      .then(setSt)
      .catch(() => setSt(null));
  useEffect(() => {
    void load();
  }, [on]);
  const pinned = st?.pinned ?? [];
  const help =
    st?.mode === "unavailable"
      ? "Not available here: it needs Linux with systemd user scopes"
      : "Busy sessions step back so a new or small job starts first";
  return (
    <>
      <Row
        setting="general.fair_share"
        id="general-fair-share"
        chips={chips}
        label={
          <>
            {FAIR_SHARE_LABEL}
            <InfoTip>
              {FAIR_SHARE_NOTE} On Linux each session runs in its own systemd scope; MindFlock lowers a heavy session's
              CPU weight and gives a new session a higher one for its first minutes. Weights come back once the CPU has
              been calm for a minute, when you turn this off, and whenever MindFlock restarts.
            </InfoTip>
          </>
        }
        help={help}
      >
        <Switch checked={on} onChange={(v) => void s.saveField("general", "fair_share", v)} />
      </Row>
      {pinned.map((t) => (
        <Row key={t} className="fair-share-pin" label={displayName(t)} help="Never slowed down">
          <Button
            size="sm"
            variant="quiet"
            title={"Let MindFlock slow " + displayName(t) + " again to make room"}
            onClick={async () => {
              await pinFairShare(t, false);
              void load();
            }}
          >
            Allow
          </Button>
        </Row>
      ))}
    </>
  );
}

/** MindFlock watches its own memory (backend/web/core/self_watch.py): the
 * processes MindFlock started itself, each against a budget for its kind; a
 * shared MCP server holding far too much with nothing running is restarted.
 * Unset reads as ON. The sizes are in the Mem gauge's popover. */
export const SELF_WATCH_LABEL = "Restart MindFlock's helpers using too much memory";
export const SELF_WATCH_NOTE =
  "MindFlock measures what its own helpers hold (its server, shared MCP servers, the ticket pipeline, tmux). A shared server holding far more memory than it should with nothing running is restarted; the next call brings it back. One that keeps growing back, one with a call running, or MindFlock itself is asked about instead. Sizes are in the Mem gauge.";

function SelfWatchRow({ chips }: { chips?: string[] }) {
  const s = useSettings();
  const on = storedOn(s.get("general", "self_watch"), true);
  return (
    <SettingSwitchRow
      id="general-self-watch"
      chips={chips}
      group="general"
      field="self_watch"
      dflt={true}
      label={
        <>
          {SELF_WATCH_LABEL}
          <InfoTip>{SELF_WATCH_NOTE}</InfoTip>
        </>
      }
      help={on ? "Restarts a shared helper that holds far too much memory" : "Off: MindFlock only measures, and restarts nothing"}
    />
  );
}

/** What sessions run in (backend/muxchoice.py, docs/herdr.md): auto | tmux
 * | herdr, unset = auto. Native Windows has its own session host and no
 * choice, so no row there. */
export const MULTIPLEXER_LABEL = "Run sessions in";
export const MULTIPLEXER_OPTIONS = [
  { value: "", label: "Automatic" },
  { value: "tmux", label: "tmux" },
  { value: "herdr", label: "herdr" },
];

/** The line under the choice: what is in use now, and that a different choice
 * waits for a restart and leaves running sessions where they are. */
export function multiplexerLine(chosen: string, inUse: string): string {
  if ((chosen === "tmux" || chosen === "herdr") && chosen !== inUse)
    return `Now ${inUse}. ${chosen} after MindFlock restarts; sessions running in ${inUse} stay there`;
  return `Now ${inUse}. A change applies after MindFlock restarts`;
}

function MultiplexerRow({ chips }: { chips?: string[] }) {
  const s = useSettings();
  const { data: config } = useConfig();
  const inUse = config?.multiplexer;
  if (!inUse || inUse === "winmux") return null;
  const chosen = String(s.get("general", "multiplexer") ?? "");
  return (
    <SettingChoiceRow
      id="general-multiplexer"
      chips={chips}
      group="general"
      field="multiplexer"
      options={MULTIPLEXER_OPTIONS}
      label={
        <>
          {MULTIPLEXER_LABEL}
          <InfoTip>
            Automatic uses tmux when it is installed, otherwise herdr (version 0.9.5 or newer). A running session stays
            in the program it started in: pause or close sessions before you switch. Doctor checks the program you
            choose.
          </InfoTip>
        </>
      }
      help={multiplexerLine(chosen, inUse)}
    />
  );
}

/** Keep-awake (backend/web/core/keep_awake.py): off | auto | on, unset = off.
 * The help line is the server's own answer (GET /api/server/keep-awake):
 * whether the lock is held now, or why this computer can't hold one (inside
 * WSL the Windows host decides sleep — the desktop app's keep-awake works). */
export const KEEP_AWAKE_LABEL = "Keep this computer awake";
export const KEEP_AWAKE_OPTIONS = [
  { value: "", label: "Off" },
  { value: "auto", label: "While agents work" },
  { value: "on", label: "Always" },
];

/** The status line for a keep-awake reading (exported for tests). */
export function keepAwakeLine(st: KeepAwakeStatus | null): string {
  if (!st) return "";
  if (!st.supported) return st.note;
  if (st.note) return st.note;
  // The same words as the desktop app's tray (electron/presence.js awakeLine).
  if (st.holding) return "Keeping this computer awake now.";
  if (st.mode === "auto") return "Nothing working — sleep is allowed.";
  return "";
}

function KeepAwakeRow({ chips }: { chips?: string[] }) {
  const s = useSettings();
  const mode = String(s.get("general", "keep_awake") ?? "");
  const [st, setSt] = useState<KeepAwakeStatus | null>(null);
  useEffect(() => {
    let live = true;
    // The server applies a change within its 5 s tick: read again after it.
    const t = window.setTimeout(() => {
      api<KeepAwakeStatus>("/api/server/keep-awake")
        .then((r) => live && setSt(r))
        .catch(() => live && setSt(null));
    }, mode ? 6000 : 0);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
  }, [mode]);
  const line = keepAwakeLine(st);
  return (
    <SettingChoiceRow
      id="general-keep-awake"
      chips={chips}
      group="general"
      field="keep_awake"
      options={KEEP_AWAKE_OPTIONS}
      label={
        <>
          {KEEP_AWAKE_LABEL}
          <InfoTip>
            Stops this computer from going to sleep in the middle of a run; it lets go a minute and a half after the
            last agent finishes, and at once if MindFlock stops. Closing the lid still sleeps.
          </InfoTip>
        </>
      }
      help={line || "Stops sleep in the middle of a run; closing the lid still sleeps"}
    />
  );
}
