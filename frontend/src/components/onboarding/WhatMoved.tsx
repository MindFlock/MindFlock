/** What moved — the one-time sheet for somebody updating from 0.x to 1.0
 * (SPEC §14.4; T-130 and T-185 share it). An M dialog: "MindFlock 1.0: what
 * moved", eight rows with an icon each, then up to two lines that apply only
 * to this person (their ideas still start by themselves; a key of theirs
 * whose action is gone), and two buttons: Show me (closes it and pulses the
 * bottom bar's usage and computers items and its session side, once) and
 * Got it.
 *
 * Who and when (lib/whatMoved): What's new decides at page load
 * (components/whatsNew/WhatsNew.tsx) and, for an updater, hands its turn to
 * this sheet (`moved: "due"`). It opens once the screen is free: never over
 * a question that waits (the corner card), Needs you, What's new, a dialog,
 * a menu or a tour; at load, or later only in a pause with no toast up
 * (lib/quietMoment movedMoment, daily judge D7). Closing it any way records it (the seen version at 1.0.0
 * or above, and `what-moved` in the synced `tours_seen`), so it shows once;
 * Help › What's new, the logo and the palette reopen it for this person
 * (whatsNew/open.ts). */

import { AT_LOAD_MS, movedMoment } from "../../lib/quietMoment";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import { cornerCard } from "../../lib/ask";
import { KEYMAP, overlayOpen } from "../../lib/keymap";
import { useOneList } from "../../lib/oneList";
import { onMac } from "../../lib/platform";
import { notePrefWrite } from "../../lib/prefs";
import {
  droppedKeyIds,
  droppedKeysLine,
  GOT_IT,
  MOVED_MARK,
  MOVED_ROWS,
  movedMayOpen,
  PULSE_CLASS,
  PULSE_MS,
  rowText,
  seenFloor,
  SHOW_ME,
  SHOW_ME_TARGETS,
  TIDY_OFF_LINE,
  WHAT_MOVED_PURPOSE,
  WHAT_MOVED_TITLE,
  type MovedRow,
} from "../../lib/whatMoved";
import { queryClient, useConfig } from "../../state/queries";
import { useUi } from "../../state/store";
import { IDEAS_KEY, IDEAS_PATH, movedLine, type IdeasListing } from "../ideas/ideaWords";
import { Dialog } from "../ui/Dialog";
import { saveSeen, useWhatsNew } from "../whatsNew/seen";
import "./WhatMoved.css";

export { openWhatMoved } from "../whatsNew/open";

/** Every action id 1.0's keymap has: a saved key under any other id binds
 * nothing (lib/whatMoved droppedKeyIds). */
const KNOWN_KEY_IDS: ReadonlySet<string> = new Set(KEYMAP.map((e) => e.id).filter((id): id is string => !!id));

/** After this long due, a list of what waits that never arrives (an older
 * server) no longer holds the sheet back. */
const LIST_WAIT_TICKS = 10;

/** Add the synced mark: What moved was shown to this person (the same write
 * the store's closeCoachTour makes for a tour). */
function markShown(): void {
  const seen = useUi.getState().toursSeen;
  if (seen.includes(MOVED_MARK)) return;
  const next = [...seen, MOVED_MARK];
  try {
    localStorage.setItem("mf_tours_seen", JSON.stringify(next));
  } catch {
    /* storage unavailable: the in-memory list still holds for this load */
  }
  notePrefWrite("mf_tours_seen");
  useUi.setState({ toursSeen: next });
}

/** Close it, by any exit (Got it, ×, Esc, the scrim, Show me): recorded, so
 * it never opens by itself again. */
export function closeWhatMoved(): void {
  const s = useWhatsNew.getState();
  const seen = seenFloor(s.running, s.seen);
  saveSeen(seen);
  useWhatsNew.setState({ seen, moved: "done" });
  markShown();
}

/** Pulse each place "Show me" names, once; returns how many were found. */
export function pulsePlaces(doc: Document = document): number {
  let found = 0;
  for (const sel of SHOW_ME_TARGETS) {
    const el = doc.querySelector<HTMLElement>(sel);
    if (!el) continue;
    found++;
    el.classList.remove(PULSE_CLASS);
    void el.offsetWidth; // restart the animation on a second Show me
    el.classList.add(PULSE_CLASS);
    window.setTimeout(() => el.classList.remove(PULSE_CLASS), PULSE_MS);
  }
  return found;
}

function showMe(): void {
  closeWhatMoved();
  // After the dialog has gone, so the places are not under its scrim.
  window.requestAnimationFrame(() => pulsePlaces());
}

/** The automatic opening: a due sheet opens when the screen is free. */
function useMovedTurn() {
  const stage = useWhatsNew((s) => s.moved);
  const whatsNewOpen = useWhatsNew((s) => !!s.shown && s.shown.length > 0);
  const dialog = useUi((s) => s.openDialog);
  const touring = useUi((s) => s.tourOpen || !!s.coachTour);
  const deciding = useUi((s) => s.view === "decisions");
  const list = useOneList();
  const [tick, setTick] = useState(0);
  // Whether the screen has been free for it once: that first look is the
  // load's own moment (lib/quietMoment movedMomentWhy, firstFree) — when it
  // comes within AT_LOAD_MS of the app's first screen being drawn (this
  // mounting), however late a slow computer drew it. A first look seconds
  // later (the seen version, the list still on their way) is over a Home
  // the person is reading: it waits for a pause like any other.
  const looked = useRef(false);
  const drawnAt = useRef(Date.now());

  // The corner card and menus are not in the store: look again each second.
  useEffect(() => {
    if (stage !== "due") return;
    const t = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(t);
  }, [stage]);

  useEffect(() => {
    if (stage !== "due") return;
    const screenFree = movedMayOpen({
      otherOpen: !!dialog || touring || overlayOpen(),
      whatsNewOpen,
      deciding,
      listLoaded: !!list || tick >= LIST_WAIT_TICKS,
      questionUp: cornerCard.up(),
    });
    if (!screenFree) return;
    const first = !looked.current && Date.now() - drawnAt.current <= AT_LOAD_MS;
    looked.current = true;
    if (movedMoment(Date.now(), first)) useWhatsNew.setState({ moved: "shown" });
  }, [stage, whatsNewOpen, dialog, touring, deciding, list, tick]);
}

/** The person's saved keys (`mf_keymap`, the synced `prefs.keymap`). */
function savedKeymap(): unknown {
  try {
    return JSON.parse(localStorage.getItem("mf_keymap") || "{}");
  } catch {
    return null;
  }
}

/** The lines that apply only to this person, each with its icon. */
function useOwnLines(open: boolean): MovedRow[] {
  const config = useConfig().data;
  const ideas = useQuery(
    {
      queryKey: IDEAS_KEY,
      queryFn: () => api<IdeasListing>(IDEAS_PATH),
      enabled: open,
      retry: false,
    },
    queryClient
  );
  if (!open) return [];
  const out: MovedRow[] = [];
  const kept = movedLine(ideas.data);
  if (kept) out.push({ icon: "idea", text: kept });
  const keys = droppedKeysLine(droppedKeyIds(savedKeymap(), KNOWN_KEY_IDS));
  if (keys) out.push({ icon: "keyboard", text: keys });
  // Its tidy removed by itself before 1.0 and is off now (core.tidy_default).
  if (config?.tidy_switched_off) out.push({ icon: "trash", text: TIDY_OFF_LINE });
  return out;
}

export function WhatMoved() {
  useMovedTurn();
  const open = useWhatsNew((s) => s.moved === "shown");
  const own = useOwnLines(open);
  if (!open) return null;
  const mac = onMac();
  return (
    <Dialog
      size="M"
      className="wm-dialog"
      title={WHAT_MOVED_TITLE}
      purpose={WHAT_MOVED_PURPOSE}
      onCancel={closeWhatMoved}
      verb={{ label: GOT_IT, onRun: closeWhatMoved }}
      noCancel
      quiet={{ label: SHOW_ME, onClick: showMe }}
    >
      <ul className="wm-rows" id="what-moved">
        {MOVED_ROWS.map((r) => (
          <li className="wm-row" key={r.icon}>
            <span className="wm-ic" aria-hidden="true">
              <Icon name={r.icon} size={14} />
            </span>
            <span className="wm-text">{rowText(r, mac)}</span>
          </li>
        ))}
        {own.map((r) => (
          <li className="wm-row wm-own" key={r.text}>
            <span className="wm-ic" aria-hidden="true">
              <Icon name={r.icon} size={14} />
            </span>
            <span className="wm-text">{r.text}</span>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
