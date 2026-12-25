/** Settings › General (SPEC §9.3): four cards on ui/Card + ui/Row.
 *
 *   Help          What's new · How MindFlock works · Show hints · Show
 *                 feature tips; the tours to replay in its More options
 *   Card buttons  Plain · Friendly · Casual, the words on Needs you cards
 *                 (OD-44: Friendly by default, and the switch ships)
 *   Sessions      Bring agents back after a crash · Keep earlier output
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
import { displayName, useUi } from "../../../state/store";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { TOURS, TOUR_IDS, type TourId } from "../../../lib/tours";
import { replayTour } from "../../onboarding/replayTour";
import { replayPeopleTour } from "./peer/replayPeopleTour";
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
      <Tours />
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
export const REVIVE_LABEL = "Bring agents back after a crash";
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

/** Help: What's new, the welcome picture, the hints switches; one Replay per
 * tour (lib/tours) in its More options. Turning hints back on re-arms every
 * hint the person dismissed; with hints off no tour opens by itself either
 * (onboarding/useAutoTour), though every Replay still works. Keeps the id
 * `general-tours` (deep links, the search index) and carries the Settings
 * tour's `settings-tours` hook. */
function Tours() {
  const enabled = useUi((s) => s.hintsEnabled);
  const setHintsEnabled = useUi((s) => s.setHintsEnabled);
  const tipsOn = useUi((s) => s.tipsEnabled);
  const setTipsEnabled = useUi((s) => s.setTipsEnabled);
  return (
    <div className="general-help" id="general-tours" data-tour="settings-tours">
      <Card
        title="Help"
        more={{
          summary: "Replay a tour",
          count: TOUR_IDS.length,
          children: TOUR_IDS.map((id) => (
            <Row key={id} label={id === "welcome" ? "Welcome tour" : TOURS[id].title} help={TOUR_HINT[id]}>
              <Button
                size="sm"
                variant="quiet"
                data-tour-row={id}
                title={`Replay the ${TOURS[id].title} tour`}
                onClick={() => (id === "people" ? replayPeopleTour() : replayTour(id))}
              >
                Replay
              </Button>
            </Row>
          )),
        }}
      >
        <Row id="general-whats-new" label="What's new" help="The new features in this release">
          <Button size="sm" variant="quiet" onClick={openWhatsNew}>
            Show
          </Button>
        </Row>
        {/* The welcome picture again, without re-running the checklist tour. */}
        <Row label={HOW_IT_WORKS_TITLE} help="Sessions, routes and what needs you, in one picture" className="general-how" >
          <Button size="sm" variant="quiet" data-help-row="how-it-works" onClick={openHowItWorks}>
            Show
          </Button>
        </Row>
        <Row id="general-hints" label="Show hints" help="Small tips around the app, and each tour the first time">
          <Switch
            checked={enabled}
            onChange={(on) => {
              setHintsEnabled(on);
              if (!savedAt("general-hints")) toast(on ? "Hints re-enabled" : "Hints turned off");
            }}
          />
        </Row>
        {/* Feature tips (lib/featureTips): their own switch, per browser. */}
        <Row id="general-feature-tips" label="Show feature tips" help="Now and then, one line about something you haven't tried" chips={["This browser"]}>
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

/** One line per tour: what it walks you through. */
const TOUR_HINT: Record<TourId, string> = {
  welcome: "The three steps to your first session.",
  new: "Starting a session: the task, the repo, Start.",
  sky: "What the Overview is for: each session's route, + to add a stop, the bird, Needs you.",
  intake: "Where work arrives by itself: tickets, pull requests and issues.",
  verify: "Checking that a change actually works.",
  schedule: "Templates, and sessions that start by themselves.",
  settings: "Where your connections and every setting live.",
  people: "Working with another person: invite, share a folder, a joint task.",
  voice: "Talking to sessions: the mic, the words that send and stop, the wake word.",
};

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

/** Keep awake, make room when the CPU is busy, keep helpers in check and
 * sleep idle agents: one card's rows (screens/ThisComputer.tsx). */
export function ThisComputerRows() {
  return (
    <>
      <KeepAwakeRow />
      <FairShareRow />
      <SelfWatchRow />
      <SleepIdleRow />
    </>
  );
}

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

function FairShareRow() {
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
        id="general-fair-share"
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
export const SELF_WATCH_LABEL = "Keep MindFlock's own helpers in check";
export const SELF_WATCH_NOTE =
  "MindFlock measures what its own helpers hold (its server, shared MCP servers, the ticket pipeline, tmux). A shared server holding far more memory than it should with nothing running is restarted; the next call brings it back. One that keeps growing back, one with a call running, or MindFlock itself is asked about instead. Sizes are in the Mem gauge.";

function SelfWatchRow() {
  const s = useSettings();
  const on = storedOn(s.get("general", "self_watch"), true);
  return (
    <SettingSwitchRow
      id="general-self-watch"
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
  if (st.holding) return "Holding the computer awake now.";
  if (st.mode === "auto") return "Not holding: no agent is working.";
  return "";
}

function KeepAwakeRow() {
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
