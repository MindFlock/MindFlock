/** Finish setting up (SPEC §10.2): one checklist for everything the first run
 * left for later, opened from two places that say the same count:
 *
 *   SetupChip          the sidebar footer's "Finish setting up · 3" chip
 *                      (SPEC §5.2): until nothing counted is left, or the
 *                      person hides it
 *   FinishSetupRow     Settings' nav row: the ring with the bird, "Finish
 *                      setting up · 3 left", what is left in words, and × to
 *                      hide it (SPEC §9.1)
 *   FinishSetupCount   once hidden, a small count by "Back to your flock"
 *                      that still opens the list; gone when done
 *
 * Each opens FinishSetupPopover (ui/Popover): the counted items (your agent
 * after Skip setup, GitHub, your tracker, your phone), then "When you want
 * them" (notifications, voice, people, another computer). Each row opens the
 * place where that thing is set up; nothing here marks an item done — the
 * server does for the counted ones (setupModel), and this computer's own state
 * ticks the others.
 *
 * The chip also asks for notifications the first time a session needs you
 * ("Want a nudge when this happens?"), once, and only while they are off.
 *
 * Once an agent is seen at work (setupModel agentWorked) the required steps
 * count as done and the checklist is re-read with a fresh doctor run, so the
 * agent row never sits beside a running agent. */

import { useDispatch } from "../dispatch/dispatchStore";
import { useEffect, useState, useSyncExternalStore, type CSSProperties } from "react";
import { Icon } from "../../icons";
import { useNeedsYouCount } from "../../lib/needsYou";
import { openConnectGitHub } from "../../lib/githubConnect";
import { openSettings } from "../../lib/openSettings";
import { openAddComputer } from "../devices/AddComputer";
import { loadVoicePrefs, voiceInUse } from "../../lib/voiceDesktop";
import { useDevices, useInstances, usePeerLinks } from "../../state/queries";
import { usePollWhileVisible } from "../../state/bars";
import { useUi } from "../../state/store";
import { CONNECTIONS_CHANGED_EVENT } from "../settings/screens/Connections";
import { btnClass } from "../ui/Button";
import type { MenuItem } from "../ui/Menu";
import { Popover, usePopoverTrigger } from "../ui/Popover";
import { toastStore } from "../ui/Toast";
import type { Align, Side } from "../ui/placement";
import {
  agentWorked,
  chipLabel,
  FINISH_HIDDEN_KEY,
  FINISH_LATER_WORDS,
  finishItems,
  finishLine,
  finishProgress,
  finishSub,
  NUDGE_ACTION,
  NUDGE_ASKED_KEY,
  NUDGE_BUTTON,
  NUDGE_MARK,
  nudgeAsked,
  NUDGE_TITLE,
  NUDGE_WORDS,
  setupLeft,
  shouldNudge,
  showFinish,
  type FinishFacts,
  type FinishId,
  type FinishItem,
} from "./setupModel";
import { refreshSetup, useSetup } from "./useSetup";
import { firstPrefsPull } from "../../lib/prefsSync";
import { notePrefWrite } from "../../lib/prefs";
import "./finishSetup.css";

// ---------------------------------------------------------------------------
// Hidden ("Hide this list"): this browser's, shared by every surface here.
// ---------------------------------------------------------------------------
const HIDDEN_EVENT = "mf:finish-setup-hidden";

function readFlag(key: string): boolean {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function writeFlag(key: string, on: boolean): void {
  try {
    if (on) localStorage.setItem(key, "1");
    else localStorage.removeItem(key);
  } catch {
    /* private mode: it holds for this page life only through the event */
  }
}

export function setFinishHidden(on: boolean): void {
  writeFlag(FINISH_HIDDEN_KEY, on);
  window.dispatchEvent(new Event(HIDDEN_EVENT));
}

function subscribeHidden(cb: () => void): () => void {
  window.addEventListener(HIDDEN_EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(HIDDEN_EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

export function useFinishHidden(): boolean {
  return useSyncExternalStore(subscribeHidden, () => readFlag(FINISH_HIDDEN_KEY), () => false);
}

// ---------------------------------------------------------------------------
// Notifications on this computer (the notify addon, static/addons/notify.js;
// the same reading as Settings › Notifications).
// ---------------------------------------------------------------------------
interface NotifApi {
  state?: () => string;
  enable?: () => Promise<void> | void;
}

function notifApi(): NotifApi | null {
  const w = window as unknown as { mindflockAddons?: { notify?: NotifApi } };
  return w.mindflockAddons?.notify || null;
}

/** "on" | "off" | "blocked" | "unsupported". */
export function notifyState(): string {
  const a = notifApi();
  if (a && typeof a.state === "function") return a.state();
  if (typeof Notification === "undefined") return "unsupported";
  if (Notification.permission === "denied") return "blocked";
  return readFlag("mindflock.notify.enabled") ? "on" : "off";
}

/** Turn notifications on here (the browser asks for permission), or open
 * Settings › Notifications when this page cannot. */
export async function turnOnNotifications(): Promise<void> {
  const a = notifApi();
  if (a && typeof a.enable === "function") {
    try {
      await a.enable();
      return;
    } catch {
      /* fall through to the settings that explain why */
    }
  }
  openSettings("notifications");
}

function useNotifyState(): string {
  const [st, setSt] = useState(notifyState);
  useEffect(() => {
    const paint = () => setSt(notifyState());
    document.addEventListener("mf-notify-state", paint);
    return () => document.removeEventListener("mf-notify-state", paint);
  }, []);
  return st;
}

const NUDGE_TOAST = "notify-nudge";

/** Put the nudge's mark in the synced `tours_seen`, or take it out (the
 * same write What moved makes). */
function markNudged(on: boolean): void {
  const seen = useUi.getState().toursSeen;
  if (seen.includes(NUDGE_MARK) === on) return;
  const next = on ? [...seen, NUDGE_MARK] : seen.filter((x) => x !== NUDGE_MARK);
  try {
    localStorage.setItem("mf_tours_seen", JSON.stringify(next));
  } catch {
    /* storage unavailable: the in-memory list still holds for this load */
  }
  notePrefWrite("mf_tours_seen");
  useUi.setState({ toursSeen: next });
}

/** Ask once, the first time something needs you (SPEC §10.2) — on Needs you,
 * so the toast covers neither the Canvas's map, a pane's terminal nor a
 * Settings page (setupModel `shouldNudge`); elsewhere it waits until you get
 * there. */
function useNotifyNudge(): void {
  const needs = useNeedsYouCount();
  const view = useUi((s) => s.view);
  const openDialog = useUi((s) => s.openDialog);
  // Dispatch's docked panel has its writing box in the toast's corner.
  const panel = useDispatch((s) => s.panelOpen);
  const dialog = openDialog || (panel ? "dispatch" : null);
  const toursSeen = useUi((s) => s.toursSeen);
  // The person's synced prefs first: asked on another address already?
  const [pulled, setPulled] = useState(false);
  useEffect(() => {
    let live = true;
    void firstPrefsPull.then(() => live && setPulled(true));
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    if (!pulled) return;
    if (!shouldNudge({ needs, notif: notifyState(), asked: nudgeAsked(readFlag(NUDGE_ASKED_KEY), toursSeen), view, dialog })) return;
    writeFlag(NUDGE_ASKED_KEY, true);
    markNudged(true);
    toastStore.show({
      id: NUDGE_TOAST,
      icon: "bell",
      title: NUDGE_TITLE,
      message: NUDGE_WORDS + " " + NUDGE_ACTION + ".",
      action: { label: NUDGE_BUTTON, onRun: () => void turnOnNotifications() },
      duration: 15_000,
    });
  }, [needs, view, dialog, pulled, toursSeen]);
  // Showing already as the panel opens: it steps aside, and asks again once
  // the panel is closed.
  useEffect(() => {
    if (!panel || !toastStore.shown().some((t) => t.id === NUDGE_TOAST)) return;
    toastStore.dismiss(NUDGE_TOAST);
    writeFlag(NUDGE_ASKED_KEY, false);
    markNudged(false);
  }, [panel]);
}

// ---------------------------------------------------------------------------
// Whether an agent has been seen at work: the sidebar chip watches the
// sessions and says so here, so the Settings row (drawn while the chip sits
// under the page) counts the same.
// ---------------------------------------------------------------------------
const WORKED_EVENT = "mf:finish-setup-worked";

/** How often the shown chip re-reads the checklist on its own. */
const FINISH_REREAD_MS = 30_000;
let workedSeen = false;

function publishWorked(on: boolean): void {
  if (!on || workedSeen) return;
  workedSeen = true;
  window.dispatchEvent(new Event(WORKED_EVENT));
}

function subscribeWorked(cb: () => void): () => void {
  window.addEventListener(WORKED_EVENT, cb);
  return () => window.removeEventListener(WORKED_EVENT, cb);
}

// ---------------------------------------------------------------------------
// The shared reading: the checklist, whether it is hidden, the count.
// ---------------------------------------------------------------------------
function useFinish(enabled = true) {
  const { data: status } = useSetup(enabled);
  const hidden = useFinishHidden();
  const worked = useSyncExternalStore(subscribeWorked, () => workedSeen, () => false);

  // A connection made anywhere (Connect GitHub, a ticket source, an agent
  // sign-in) and coming back to the window re-read the checklist, so the count
  // drops within a few seconds of the thing being done.
  useEffect(() => {
    if (!enabled) return;
    const on = () => void refreshSetup();
    window.addEventListener(CONNECTIONS_CHANGED_EVENT, on);
    window.addEventListener("focus", on);
    return () => {
      window.removeEventListener(CONNECTIONS_CHANGED_EVENT, on);
      window.removeEventListener("focus", on);
    };
  }, [enabled]);

  return {
    status,
    hidden,
    worked,
    left: setupLeft(status, worked),
    show: showFinish({ status, dismissed: hidden, worked }),
  };
}

// ---------------------------------------------------------------------------
// The list
// ---------------------------------------------------------------------------

/** Where each item is set up. */
function goTo(id: FinishId): void {
  const ui = useUi.getState();
  switch (id) {
    case "agent":
      ui.openDialogFor("setup");
      return;
    case "github":
      openConnectGitHub();
      return;
    case "tracker":
      ui.openDialogFor("intake", "tickets");
      return;
    case "phone":
      openSettings("mobile");
      return;
    case "notifications":
      if (notifyState() === "off") void turnOnNotifications();
      else openSettings("notifications");
      return;
    case "voice":
      openSettings("voice");
      return;
    case "people":
      openSettings("peer");
      return;
    case "computer":
      // Another computer opens Add a computer (SPEC §10.2, §13.1.2).
      openAddComputer();
      return;
  }
}

/** This computer's own answers for the items the server does not track. */
function useFacts(): FinishFacts {
  const notif = useNotifyState();
  const peers = usePeerLinks().data;
  const devices = useDevices().data;
  const [mic, setMic] = useState(false);
  useEffect(() => {
    let live = true;
    const perms = typeof navigator !== "undefined" ? navigator.permissions : undefined;
    if (!perms?.query) return;
    perms
      .query({ name: "microphone" as PermissionName })
      .then((p) => live && setMic(p.state === "granted"))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  return {
    notifications: notif === "on",
    voice: mic || voiceInUse(loadVoicePrefs()),
    people: (peers?.links?.length ?? 0) > 0,
    computer: (devices?.devices?.length ?? 0) > 0,
  };
}

function FinishRow({ item, onPick }: { item: FinishItem; onPick: (id: FinishId) => void }) {
  const sub = finishSub(item);
  return (
    <button
      type="button"
      className="fs-row"
      title={sub === item.sub ? undefined : item.sub}
      data-item={item.id}
      data-state={item.state}
      onClick={() => onPick(item.id)}
    >
      <span className="fs-mark" aria-hidden="true">
        {item.state === "done" ? <Icon name="check" size={14} /> : <span className="fs-todo" />}
      </span>
      <span className="fs-words">
        <span className="fs-label">{item.label}</span>
        <span className="fs-sub">{sub}</span>
      </span>
      {item.state !== "done" ? <Icon name="chev-r" size={12} className="fs-go" /> : null}
    </button>
  );
}

/** The list's body: counted items, then the ones for when you want them. */
export function FinishList({ items, onPick }: { items: FinishItem[]; onPick: (id: FinishId) => void }) {
  const counted = items.filter((x) => x.counted);
  const later = items.filter((x) => !x.counted);
  return (
    <div className="fs-list" id="finish-setup-list">
      {counted.map((x) => (
        <FinishRow key={x.id} item={x} onPick={onPick} />
      ))}
      {later.length ? (
        <div className="fs-group" role="presentation">
          {FINISH_LATER_WORDS}
        </div>
      ) : null}
      {later.map((x) => (
        <FinishRow key={x.id} item={x} onPick={onPick} />
      ))}
    </div>
  );
}

function FinishSetupPopover({
  popoverProps,
  close,
  side,
  align,
}: {
  popoverProps: ReturnType<typeof usePopoverTrigger>["popoverProps"];
  close: () => void;
  side: Side;
  align: Align;
}) {
  const f = useFinish();
  const facts = useFacts();
  const items = finishItems(f.status, facts, f.worked);
  const footer: MenuItem[] = [
    f.hidden
      ? { id: "show", label: "Show it in the sidebar again", icon: "undo", onSelect: () => setFinishHidden(false) }
      : { id: "hide", label: "Hide this list", icon: "x", onSelect: () => setFinishHidden(true) },
  ];
  return (
    <Popover
      {...popoverProps}
      title="Finish setting up"
      status={f.left > 0 ? f.left + " left" : "All done"}
      side={side}
      align={align}
      width={320}
      className="fs-pop"
      footer={footer}
    >
      <FinishList
        items={items}
        onPick={(id) => {
          close();
          goTo(id);
        }}
      />
    </Popover>
  );
}

/** The progress ring: accent for the share done (SPEC §4.3: the progress of
 * Finish setting up is the accent's), the bird inside when there is room. */
function Ring({ progress, bird, className }: { progress: number; bird?: boolean; className?: string }) {
  const style = { "--fs-p": Math.round(progress * 100) + "%" } as CSSProperties;
  return (
    <span className={"fs-ring" + (className ? " " + className : "")} style={style} aria-hidden="true">
      <span className="fs-ring-in">{bird ? <Icon name="bird" size={12} /> : null}</span>
    </span>
  );
}

// ---------------------------------------------------------------------------
// The three doors
// ---------------------------------------------------------------------------

/** The sidebar footer's chip. Mounted always (the footer's slot draws
 * nothing while it returns null): it also carries the notifications nudge,
 * and watches the sessions for the first agent at work. */
export function SetupChip() {
  useNotifyNudge();
  const f = useFinish();
  const status = f.status;
  const { data: instances } = useInstances();
  const p = usePopoverTrigger();
  // -1 while the first snapshot is in flight: unknown, so nothing is drawn.
  const sessions = instances ? instances.length : -1;
  const haveSessions = sessions > 0;

  // The first session create marks "Start your first agent" on the server;
  // re-read when the grid goes from empty to not.
  useEffect(() => {
    if (haveSessions) void refreshSetup();
  }, [haveSessions]);

  // The first time an agent is seen working: sticky for this page, and one
  // re-read with a doctor re-probe (the sign-in may have happened in the
  // session's own terminal, which only a doctor run notices).
  const workingNow = agentWorked(instances);
  const [worked, setWorked] = useState(false);
  useEffect(() => {
    if (!workingNow || worked) return;
    setWorked(true);
    void refreshSetup(true);
  }, [workingNow, worked]);
  useEffect(() => publishWorked(worked || workingNow), [worked, workingNow]);

  // While the chip shows, a slow re-read: a connection made outside the app
  // (gh signed in from a terminal) still ticks without a reload.
  const shown = showFinish({ status, dismissed: f.hidden, worked: worked || workingNow });
  // Only while the window is seen: a hidden window re-reads on its return
  // (the "focus" listener above), not every 30 s behind the person's back.
  usePollWhileVisible(() => void refreshSetup(), FINISH_REREAD_MS, shown);

  if (sessions < 0) return null;
  if (!showFinish({ status, dismissed: f.hidden, worked: worked || workingNow })) return null;
  return (
    <>
      <button
        type="button"
        id="setup-chip"
        className="setup-chip"
        title={"Finish setting up: " + (finishLine(status, worked || workingNow)?.sub || "")}
        aria-label={chipLabel(status, worked || workingNow)}
        {...p.triggerProps}
      >
        <Ring progress={finishProgress(status, worked || workingNow)} />
        {/* Short, so it is never cut in the narrow footer; the tooltip and
            the list it opens say "Finish setting up". */}
        <span className="fs-chip-words">Setup</span>
        <span className="fs-chip-n">· {setupLeft(status, worked || workingNow)}</span>
      </button>
      {p.open ? <FinishSetupPopover popoverProps={p.popoverProps} close={p.close} side="top" align="start" /> : null}
    </>
  );
}

/** Settings' nav row (SPEC §9.1): ring + "Finish setting up · 3 left" + what
 * is left; × hides it to the small count by Back to your flock. */
export function FinishSetupRow({ open = true }: { open?: boolean }) {
  const f = useFinish(open);
  const p = usePopoverTrigger();
  const line = finishLine(f.status, f.worked);
  if (!f.show || !line) return null;
  return (
    <div className="fs-navrow">
      <button
        type="button"
        className="set-nav-finish"
        id="settings-finish"
        title="Open the setup checklist"
        {...p.triggerProps}
      >
        <Ring progress={finishProgress(f.status, f.worked)} bird className="set-nav-finish-ring" />
        <span className="set-nav-finish-title">{line.title}</span>
        {line.sub ? <span className="set-nav-finish-sub">{line.sub}</span> : null}
      </button>
      <button
        type="button"
        className={btnClass("ghost", "sm") + " fs-hide"}
        id="settings-finish-hide"
        aria-label="Hide Finish setting up"
        title="Hide it (a small count stays by Back to your flock)"
        onClick={() => setFinishHidden(true)}
      >
        <Icon name="x" size={12} />
      </button>
      {p.open ? <FinishSetupPopover popoverProps={p.popoverProps} close={p.close} side="right" align="start" /> : null}
    </div>
  );
}

/** Once hidden: a small count by Back to your flock that still opens the
 * list. Gone when nothing counted is left. */
export function FinishSetupCount({ open = true }: { open?: boolean }) {
  const f = useFinish(open);
  const p = usePopoverTrigger();
  if (!f.hidden || f.left <= 0) return null;
  return (
    <>
      <button
        type="button"
        className={btnClass("ghost", "sm") + " fs-count"}
        id="settings-finish-count"
        title={"Finish setting up · " + f.left + " left"}
        aria-label={"Finish setting up, " + f.left + " left"}
        {...p.triggerProps}
      >
        <Ring progress={finishProgress(f.status, f.worked)} />
        {f.left}
      </button>
      {p.open ? <FinishSetupPopover popoverProps={p.popoverProps} close={p.close} side="right" align="start" /> : null}
    </>
  );
}
