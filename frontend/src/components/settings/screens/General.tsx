/** Settings → General (partial 101 + the scroll-speed wiring from
 * section 20): the terminal scroll speed and the "Search past sessions"
 * switch (sessionSearch/SessionSearchSetting.tsx); in the Advanced fold, the
 * cost budget, what happens when usage runs out or MindFlock restarts, idle
 * sleep, the plan estimate and terminal scroll speed; then, last, Help — the tours (replay any of them) and the
 * hints switch. One plain line per control; the long why sits in a "Learn
 * more" fold. The comfort switches (Reduce motion, Take a break, Idle flock)
 * live on Appearance — they are about how the app looks and feels. The
 * workers request and model moved to Agent orchestration, beside the spawn
 * limits: one place for workers. */

import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import type { FairShareStatus, KeepAwakeStatus } from "../../../api/types";
import { pinFairShare } from "../../../lib/fairShare";
import { displayName } from "../../../state/store";
import { setWheelDamping } from "../../../lib/terminals";
import { toast } from "../../../lib/toast";
import { useConfig } from "../../../state/queries";
import { useUi } from "../../../state/store";
import { SettingField, useSettings } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { AdvancedFold } from "../settingsMode";
import { flashSaved } from "../savedCue";
import { TOURS, TOUR_IDS, type TourId } from "../../../lib/tours";
import { replayTour } from "../../onboarding/replayTour";
import { replayPeopleTour } from "./peer/replayPeopleTour";
import { openWhatsNew } from "../../whatsNew/WhatsNew";
import { HOW_IT_WORKS_TITLE, HowItWorks, openHowItWorks } from "../../onboarding/HowItWorks";
import { SessionSearchSetting } from "../../sessionSearch/SessionSearchSetting";
import "./General.css";

/** The power fold's name: what is in it, by the job (the 2026-12 settings
 * sweep; it was "Budgets, resume and sleep" over nine rows in no order, and
 * basic mode hid it). Search still finds the old words. */
export const GENERAL_FOLD_SUMMARY = "Cost, restarts, memory and sleep";

export function General(_: ScreenProps) {
  return (
    <>
      {/* Budgets, resuming, reviving and sleeping only mean something once
          sessions run, so they wait in a NAMED fold, closed until opened —
          the screen used to open on a bare "▼ Advanced" heading (the owner
          disliked that). Basic mode shows it closed too (settingsMode.tsx),
          under three small headings by job; their keys are unchanged. */}
      {/* The one everyday knob leads: the terminal's wheel speed (basic mode
          shows it too). */}
      <ScrollSpeedRow />
      {/* Opt-in, and a privacy choice: shown in basic mode too. */}
      <SessionSearchSetting />
      <AdvancedFold id="general-advanced" summary={GENERAL_FOLD_SUMMARY} defaultOpen={false}>
        <h4 className="set-subtitle" id="general-cost">Cost</h4>
        <label className="set-row">
          <span className="set-label">Per-session budget (USD, 0 = off)</span>
          <SettingField group="general" field="session_budget_usd" type="number" placeholder="0" />
          <span className="set-hint">One alert when a session's estimated cost passes this.</span>
        </label>
        <label className="set-row">
          <span className="set-label">Plan window budget (≈USD per window, 0 = off)</span>
          <SettingField group="general" field="window_budget_usd" type="number" placeholder="0" />
          <span className="set-hint">
            Powers the "% left" in the sidebar's Usage bar. An estimate, not billed dollars.
          </span>
        </label>
        <h4 className="set-subtitle" id="general-restarts">When usage runs out or MindFlock restarts</h4>
        <ResumeOnUsageResetRow />
        <ReviveOnStartRow />
        <SaveScrollbackRow />
        <h4 className="set-subtitle" id="general-computer">This computer</h4>
        <MultiplexerRow />
        <KeepAwakeRow />
        <FairShareRow />
        <SelfWatchRow />
        <LongCommandRow />
        <SleepIdleRow />
      </AdvancedFold>
      {/* Last, under Help: where to replay a tour is a help question, not the
          first thing General is for (the owner found it odd up top). Basic
          mode shows only this; the Settings tour's last step points here. */}
      <Tours />
    </>
  );
}

/** Auto-resume after a usage limit: nudge a session that ran out mid-task to
 * carry on once the provider's window reopens. The prompt queue has always done
 * this for sessions with something queued; this covers the ones with an empty
 * queue, which otherwise sit on the CLI's limit screen until someone comes
 * back. Unset reads as on (see settings.GeneralSettings). */
function ResumeOnUsageResetRow() {
  const s = useSettings();
  const stored = s.get("general", "resume_on_usage_reset");
  const on = stored !== false && stored !== "false" && stored !== "0";
  return (
    <div className="set-row set-switch-row">
      <span className="notif-rule-text">
        <span className="set-label">Resume sessions when usage comes back</span>
        <span className="set-hint notif-rule-desc">
          Tell a session that ran out of usage to carry on once your usage resets.
          <InfoTip>
            An agent that runs out of usage waits on its limit screen, even after the window
            resets. With this on, MindFlock tells it to continue the moment usage returns.
            Sessions with something queued resume either way.
          </InfoTip>
        </span>
      </span>
      {/* label wraps only the switch, so clicking the row text no longer flips it */}
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => {
            // saveField marks the row "✓ Saved" (savedCue.ts).
            s.saveField("general", "resume_on_usage_reset", e.target.checked);
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

/** Bring agents back after a shutdown or crash (backend/web/core/revive.py,
 * core/held.py, core/sleep.py). OFF by default (unset reads as off): after a
 * plain shutdown (the computer turned off, no sign of a crash) the sessions
 * come back ASLEEP — opening one wakes it — and a session whose agent
 * CRASHED (the OOM killer, a crash, a machine that went down short of
 * memory) is HELD offline and starts only when you press Start, so a crash
 * under memory pressure can't relaunch everything into the same pressure and
 * crash again. ON is the old behaviour: once the server has booted it
 * relaunches, two at a time, every session whose agent was running, and an
 * agent killed for memory comes back once memory recovers (a few times an
 * hour at most). */
/** The switch's words (exported for tests). */
export const REVIVE_LABEL = "Bring agents back by themselves after a shutdown or crash";
export const REVIVE_NOTE =
  "Off: after the computer was turned off, sessions come back asleep and wake when you open them; after a crash their agent stays closed until you press Start, so a crash can't refill memory.";

function ReviveOnStartRow() {
  const s = useSettings();
  const on = s.get("general", "revive_on_start") === true;
  return (
    <div className="set-row set-switch-row" id="general-revive-on-start">
      <span className="notif-rule-text">
        <span className="set-label">{REVIVE_LABEL}</span>
        <span className="set-hint notif-rule-desc">
          {REVIVE_NOTE}
          <InfoTip>
            On: after MindFlock restarts, agents that were running start again by themselves,
            two at a time, and an agent the system killed for memory comes back once memory
            recovers, at most 3 times an hour. Paused sessions and sessions out of usage are
            left alone either way.
          </InfoTip>
        </span>
      </span>
      {/* label wraps only the switch, so clicking the row text doesn't flip it */}
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => {
            s.saveField("general", "revive_on_start", e.target.checked);
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

/** Sleeping agents (backend/web/core/sleep.py): an agent whose turn ended
 * and that has sat idle, unwatched, with nothing queued or waiting for it
 * this many minutes has its CLI and MCP servers stopped to give their memory
 * back; opening it or sending it anything wakes it. Empty = 45, 0 = never. */
function SleepIdleRow() {
  return (
    <label
      className="set-row"
      id="general-sleep-idle"
      title="0 turns sleeping off. Empty = 45 minutes. While memory is low, idle agents sleep after 5 minutes."
    >
      <span className="set-label">Put idle agents to sleep after (minutes, 0 = never)</span>
      <SettingField group="general" field="sleep_idle_minutes" type="number" placeholder="45" />
      <span className="set-hint">
        An agent that finished its turn and sits unwatched, with nothing queued, stops its CLI and MCP
        servers to free their memory and shows Sleeping. Opening it or sending it anything wakes it, back
        in the same conversation. While memory is low this happens after 5 minutes.
      </span>
    </label>
  );
}

/** Long commands (backend/web/core/long_commands.py): a command an agent
 * started that runs this many minutes while still using CPU or disk is named
 * on its row and in a card, with Stop it / Leave it. Empty = 5, 0 = never. */
function LongCommandRow() {
  return (
    <label
      className="set-row"
      id="general-long-command"
      title="0 turns this off. Empty = 10 minutes. You are told only while the CPU is busy; otherwise the session's row shows a quiet ⏱. Dev servers, watchers and jobs the agent said would take long are never counted."
    >
      <span className="set-label">Tell me when an agent's command runs longer than (minutes, 0 = never)</span>
      <SettingField group="general" field="long_command_minutes" type="number" placeholder="10" />
      <span className="set-hint">
        A command an agent started that is still using CPU or disk after this long — a search over your whole
        home folder, say — shows on its session's row and in a card, where you can stop it or leave it.
      </span>
    </label>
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
  const stored = s.get("general", "fair_share");
  const on = stored !== false && stored !== "false" && stored !== "0";
  const [st, setSt] = useState<FairShareStatus | null>(null);
  const load = () =>
    api<FairShareStatus>("/api/fair-share")
      .then(setSt)
      .catch(() => setSt(null));
  useEffect(() => {
    void load();
  }, [on]);
  const pinned = st?.pinned ?? [];
  return (
    <div className="set-row set-switch-row" id="general-fair-share">
      <span className="notif-rule-text">
        <span className="set-label">{FAIR_SHARE_LABEL}</span>
        <span className="set-hint notif-rule-desc">
          {FAIR_SHARE_NOTE}
          {st?.mode === "unavailable" ? " Not available on this computer (it needs Linux with systemd user scopes)." : ""}
          {pinned.length > 0 && (
            <span className="fair-share-pins">
              {" "}Never slowed:{" "}
              {pinned.map((t) => (
                <span key={t} className="fair-share-pin">
                  {displayName(t)}{" "}
                  <button
                    type="button"
                    className="linklike"
                    title={"Let MindFlock slow " + displayName(t) + " again to make room"}
                    onClick={async () => {
                      await pinFairShare(t, false);
                      void load();
                    }}
                  >
                    allow
                  </button>{" "}
                </span>
              ))}
            </span>
          )}
          <InfoTip>
            On Linux each session runs in its own systemd scope; MindFlock lowers a heavy session's CPU weight
            (the one that started first keeps more) and gives a new session a higher one for its first minutes.
            Weights come back once the CPU has been calm for a minute, when you turn this off, and whenever
            MindFlock restarts. The slowed session's row says so; click it to give it full speed.
          </InfoTip>
        </span>
      </span>
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => {
            s.saveField("general", "fair_share", e.target.checked);
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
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
  const stored = s.get("general", "self_watch");
  const on = stored !== false && stored !== "false" && stored !== "0";
  return (
    <div className="set-row set-switch-row" id="general-self-watch">
      <span className="notif-rule-text">
        <span className="set-label">{SELF_WATCH_LABEL}</span>
        <span className="set-hint notif-rule-desc">
          {SELF_WATCH_NOTE}
          {on ? "" : " Off: MindFlock only measures. It restarts, caps and asks about nothing."}
        </span>
      </span>
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => {
            s.saveField("general", "self_watch", e.target.checked);
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

/** Saved scrollback (backend/web/core/scrollback_store.py): each agent pane's
 * text is saved when it changed and printed, dimmed under a dated divider,
 * into the pane the session next starts in (after a reboot or a sleep).
 * Unset reads as ON (see settings.GeneralSettings). */
export const SCROLLBACK_LABEL = "Keep each agent's earlier output after a restart";
export const SCROLLBACK_NOTE =
  "After a reboot or a sleep, the agent's new screen starts with what it showed before, dimmed and marked as earlier output.";

function SaveScrollbackRow() {
  const s = useSettings();
  const stored = s.get("general", "save_scrollback");
  const on = stored !== false && stored !== "false" && stored !== "0";
  return (
    <div className="set-row set-switch-row" id="general-save-scrollback">
      <span className="notif-rule-text">
        <span className="set-label">{SCROLLBACK_LABEL}</span>
        <span className="set-hint notif-rule-desc">
          {SCROLLBACK_NOTE}
          <InfoTip>
            The text of each agent's terminal is saved on this computer (in
            ~/.mindflock/scrollback, readable only by you) when it changes, and deleted with
            the session. It is shown, never sent to the agent. Off stops saving and showing it.
          </InfoTip>
        </span>
      </span>
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => {
            s.saveField("general", "save_scrollback", e.target.checked);
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

/** What sessions run in (backend/muxchoice.py): auto | tmux | herdr, unset =
 * auto. Native Windows has no choice, so no row. */
export const MULTIPLEXER_LABEL = "Run sessions in";
export const MULTIPLEXER_OPTIONS = [
  { value: "", label: "Automatic (tmux if installed, else herdr)" },
  { value: "tmux", label: "tmux" },
  { value: "herdr", label: "herdr" },
];

/** The line under the choice: what is in use now, and that a different choice
 * waits for a restart and leaves running sessions where they are. */
export function multiplexerLine(chosen: string, inUse: string): string {
  if ((chosen === "tmux" || chosen === "herdr") && chosen !== inUse)
    return (
      `Now: ${inUse}. ${chosen} is used after MindFlock restarts. Sessions running in ${inUse} ` +
      "are not moved: pause or close them first."
    );
  return `Now: ${inUse}. A change applies after MindFlock restarts and doesn't move running sessions.`;
}

function MultiplexerRow() {
  const s = useSettings();
  const { data: config } = useConfig();
  const inUse = config?.multiplexer;
  if (!inUse || inUse === "winmux") return null;
  const chosen = String(s.get("general", "multiplexer") ?? "");
  return (
    <label className="set-row" id="general-multiplexer">
      <span className="set-label">{MULTIPLEXER_LABEL}</span>
      <SettingField group="general" field="multiplexer" options={MULTIPLEXER_OPTIONS} />
      <span className="set-hint">
        {multiplexerLine(chosen, inUse)} herdr needs version 0.9.5 or newer: Settings → Doctor
        checks it.
      </span>
    </label>
  );
}

/** Keep-awake (backend/web/core/keep_awake.py): off | auto | on, unset = off.
 * The line under it is the server's own answer (GET /api/server/keep-awake):
 * whether the lock is held now, or why this computer can't hold one (inside
 * WSL the Windows host decides sleep — the desktop app's keep-awake works). */
export const KEEP_AWAKE_LABEL = "Keep this computer awake while agents work";
export const KEEP_AWAKE_OPTIONS = [
  { value: "", label: "Off" },
  { value: "auto", label: "While agents are working" },
  { value: "on", label: "Always, while MindFlock runs" },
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
    <label className="set-row" id="general-keep-awake">
      <span className="set-label">{KEEP_AWAKE_LABEL}</span>
      <SettingField group="general" field="keep_awake" options={KEEP_AWAKE_OPTIONS} />
      <span className="set-hint">
        Stops this computer from going to sleep in the middle of a run; it lets go a minute
        and a half after the last agent finishes, and at once if MindFlock stops. Closing the
        lid still sleeps.{line ? " " + line : ""}
      </span>
    </label>
  );
}

/** Help: one Replay per tour (lib/tours) — each opens its surface and walks
 * it — and the hints switch. Turning hints back on re-arms every hint the
 * user had dismissed; with hints off, no tour opens by itself either
 * (onboarding/useAutoTour), though every Replay still works. Keeps the id
 * `general-tours` (deep links, the search index) and carries the Settings
 * tour's `settings-tours` hook on the same element. */
function Tours() {
  const enabled = useUi((s) => s.hintsEnabled);
  const setHintsEnabled = useUi((s) => s.setHintsEnabled);
  const tipsOn = useUi((s) => s.tipsEnabled);
  const setTipsEnabled = useUi((s) => s.setTipsEnabled);
  return (
    <div className="onboarding-block general-help" id="general-tours" data-tour="settings-tours">
      <h3 className="set-section-title">Help</h3>
      <div className="set-row onboarding-action" id="general-whats-new">
        <div className="onboarding-action-text">
          <span className="set-label">What's new</span>
          <span className="set-hint">The new features in this release.</span>
        </div>
        <button type="button" className="test-btn" onClick={openWhatsNew}>
          Show
        </button>
      </div>
      {/* The welcome picture again, without re-running the checklist tour. */}
      <div className="set-row onboarding-action" data-help-row="how-it-works">
        <div className="onboarding-action-text">
          <span className="set-label">{HOW_IT_WORKS_TITLE}</span>
          <span className="set-hint">Sessions, routes, the Overview and what needs you, in one picture.</span>
        </div>
        <button type="button" className="test-btn" onClick={openHowItWorks}>
          Show
        </button>
      </div>
      <HowItWorks />
      <h4 className="set-subtitle">Tours</h4>
      {TOUR_IDS.map((id) => (
        <div className="set-row onboarding-action" key={id} data-tour-row={id}>
          <div className="onboarding-action-text">
            <span className="set-label">{id === "welcome" ? "Welcome tour" : TOURS[id].title}</span>
            <span className="set-hint">{TOUR_HINT[id]}</span>
          </div>
          <button type="button" className="test-btn" title={`Replay the ${TOURS[id].title} tour`} onClick={() => (id === "people" ? replayPeopleTour() : replayTour(id))}>
            Replay
          </button>
        </div>
      ))}
      <div
        className="set-row set-switch-row"
        title="Small inline 💡 tips that point out features around the app. Turn them back on any time to see the ones you dismissed again."
      >
        <span className="notif-rule-text">
          <span className="set-label">Show hints</span>
          <span className="set-hint notif-rule-desc">💡 tips around the app, and each tour the first time you open its menu.</span>
        </span>
        {/* label wraps only the switch, so clicking the row text no longer flips it */}
        <label className="ca-switch">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => {
              setHintsEnabled(e.target.checked);
              if (!flashSaved(e.currentTarget)) toast(e.target.checked ? "Hints re-enabled" : "Hints turned off");
            }}
          />
          <span className="ca-slider" />
        </label>
      </div>
      {/* Feature tips (lib/featureTips): their own switch, per browser. */}
      <div
        className="set-row set-switch-row"
        id="general-feature-tips"
        title="One short tip at a time beside a control you haven't used yet. A tip goes for good once you use its feature or dismiss it. Kept in this browser only."
      >
        <span className="notif-rule-text">
          <span className="set-label">Show feature tips</span>
          <span className="set-hint notif-rule-desc">Now and then, one line about something you haven't tried yet.</span>
        </span>
        <label className="ca-switch">
          <input
            type="checkbox"
            checked={tipsOn}
            onChange={(e) => {
              setTipsEnabled(e.target.checked);
              if (!flashSaved(e.currentTarget)) toast(e.target.checked ? "Feature tips on" : "Feature tips off");
            }}
          />
          <span className="ca-slider" />
        </label>
      </div>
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

/** Slider position = thirds of a line (1–9 → 0.33…3); tmux gets the whole-line
 * part and the fractional residue applies client-side (setWheelDamping). */
function ScrollSpeedRow() {
  const [pos, setPos] = useState(3);
  const fmt = (v: number) => String(Math.round(v * 100) / 100);
  // "1 line", "0.33 lines", "2 lines": the unit agrees with the number.
  const unit = (v: number) => (fmt(v) === "1" ? "line" : "lines");

  useEffect(() => {
    (async () => {
      try {
        const s = await api<{ speed?: number }>("/api/scroll-speed");
        if (s?.speed) {
          setPos(Math.round(s.speed * 3));
          setWheelDamping(s.speed);
        }
      } catch {
        /* keep the default */
      }
    })();
  }, []);

  const commit = async (p: number) => {
    const want = p / 3;
    try {
      const s = await api<{ speed?: number }>("/api/scroll-speed", { json: { speed: want } });
      if (s?.speed) {
        setPos(Math.round(s.speed * 3));
        setWheelDamping(s.speed);
      }
      // "Saved" by the row (the value already reads beside the slider).
      if (!flashSaved(document.getElementById("scroll-speed")))
        toast("Terminal scroll speed: " + fmt(s?.speed ?? want) + " " + unit(s?.speed ?? want));
    } catch (err) {
      const why = (err as Error)?.message;
      toast("Scroll speed change failed" + (why ? ": " + why : ""));
    }
  };

  return (
    <label
      className="set-row"
      title="How many lines the mouse wheel scrolls in the terminal, in thirds of a line (0.33–3). Below 1, wheel input is damped so a notch scrolls less than a line. Applies immediately to all open terminals. The phone has its own speed (⋯ → Scroll speed on /m)."
    >
      <span className="set-label">Terminal scroll speed (desktop)</span>
      <span className="ss-row">
        <input
          type="range"
          id="scroll-speed"
          min={1}
          max={9}
          step={1}
          value={pos}
          onChange={(e) => setPos(parseInt(e.target.value, 10))}
          onMouseUp={() => commit(pos)}
          onTouchEnd={() => commit(pos)}
          onKeyUp={(e) => {
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") commit(pos);
          }}
        />
        <span id="scroll-speed-val" className="ss-val">{fmt(pos / 3)}</span>
        <span className="set-hint">{unit(pos / 3)} per wheel notch</span>
      </span>
    </label>
  );
}
