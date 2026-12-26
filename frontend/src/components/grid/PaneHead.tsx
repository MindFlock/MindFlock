/** The tile head (SPEC §5.4): 32 px, `--panel`, a hairline below. It says who
 * and where, and everything else is in ⋯:
 *
 *   title · branch · [chips] · tabs · ⋯
 *
 *  - title: 600, one line; the branch beside it in mono 11, muted, ellipsis
 *    (a General session, which has no branch, reads "General" there);
 *  - chips (`PaneChips`): only when something is not the default — the
 *    device it runs on when that is not this one, the account when it was
 *    switched, and who drives it when someone else is here;
 *  - tabs: [agent logo] Claude · Shell · Diff 3, then the contextual Queue,
 *    Map, Route and Team. The tab you are on has its word and a 2 px
 *    underline in `--text` (the accent underline is the lower bar's alone);
 *    on a narrow tile the tabs you are not on drop their word first;
 *  - buttons pinned back by Customize › Tile head (none by default), then ⋯.
 *
 * Words while they fit, icons once they don't, in steps (lib/paneHeader
 * `fitStep`): measured on the head itself before paint, again when it
 * resizes and when what it holds changes (its data-fit-key). */

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { Instance } from "../../api/types";
import { useAuthProfiles } from "../../state/queries";
import {
  BRANCH_ROOM_PX,
  FIT_START,
  TITLE_ROOM_PX,
  accountSwitched,
  fitForget,
  fitLevelOf,
  fitStep,
  type FitSteps,
  type PaneTabId,
} from "../../lib/paneHeader";
import { Tooltip } from "../ui/Tooltip";
import { AccountChip } from "./AccountChip";
import { DeviceChip } from "./DeviceChip";
import { WatchingChip } from "./TileMenuExtras";

/** One tab of the head, as the pane describes it. */
export interface PaneHeadTab {
  id: PaneTabId;
  /** Its word ("Claude", "Shell", "Diff 3"). */
  label: string;
  /** Its 14 px mark: the agent's logo, or a glyph of the icon set. */
  icon: ReactNode;
  /** The tooltip ("3 files changed"). */
  tip: string;
  ariaLabel?: string;
  /** A count or dot after the word. */
  badge?: ReactNode;
  className?: string;
  situation?: string;
  /** Drawn after the tab (the arrived Map's ×). */
  after?: ReactNode;
  onClick(): void;
}

export interface PaneHeadProps {
  /** The session's name (a MidName). */
  title: ReactNode;
  nameTip: string;
  /** The branch, or "General" for a session with no repo. */
  branch: string;
  /** `PaneChips`, or nothing. */
  chips?: ReactNode;
  tabs: PaneHeadTab[];
  active: string;
  /** Buttons pinned back by Customize › Tile head. */
  buttons?: ReactNode;
  /** The ⋯ (PaneMoreMenu). */
  menu: ReactNode;
  /** What makes the head's width change (a tab, a pinned button, a chip). */
  fitKey: string;
  /** The grid's drag wiring for the head (none in a Sky card). */
  drag?: Record<string, unknown>;
}

export function PaneHead(p: PaneHeadProps) {
  const headRef = useRef<HTMLDivElement | null>(null);
  const [fit, setFit] = useState<FitSteps>(FIT_START);
  const fitRef = useRef(fit);
  fitRef.current = fit;
  const fitKey = useRef("");
  const measureFit = useCallback(() => {
    const el = headRef.current;
    if (!el) return;
    let cur = fitRef.current;
    // A render still on its way: the DOM isn't the state being judged yet.
    if (drawnFitLevel(el) !== fitLevelOf(cur)) return;
    const key = el.dataset.fitKey || "";
    if (key !== fitKey.current) {
      fitKey.current = key;
      cur = fitForget(cur);
    }
    const next = fitStep(cur, el.clientWidth, headNeed(el));
    const was = fitRef.current;
    if (next.some((x, i) => x.icons !== was[i].icons || x.textNeed !== was[i].textNeed)) {
      fitRef.current = next;
      setFit(next);
    }
  }, []);
  // Before paint, but only when what the head holds has changed: its fit
  // key, its words↔icons step or its text. Measuring runs getComputedStyle
  // over every child, and this used to run on every render of every pane.
  // Resizes are the ResizeObserver's below.
  const measuredSig = useRef<string | null>(null);
  useLayoutEffect(() => {
    const el = headRef.current;
    if (!el) return;
    const sig = headMeasureSig(el);
    if (sig === measuredSig.current) return;
    measuredSig.current = sig;
    measureFit();
  });
  useEffect(() => {
    const el = headRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measureFit());
    ro.observe(el);
    return () => ro.disconnect();
  }, [measureFit]);
  const level = fitLevelOf(fit);

  return (
    <div
      ref={headRef}
      className={"pane-head tile-head pane-head-fit" + FIT_CLASS[level]}
      data-fit-key={p.fitKey}
      {...p.drag}
    >
      <span className="title" title={p.nameTip}>
        {p.title}
      </span>
      {p.branch ? (
        <span className="branch tile-branch" title={p.nameTip}>
          {p.branch}
        </span>
      ) : null}
      {/* Free room sits here, so the chips, the tabs and ⋯ hold the right edge. */}
      <span className="head-spacer" aria-hidden="true" />
      {p.chips}
      <div className="tile-tabs" data-tour="pane-tabs" role="tablist" aria-label="Session views" onKeyDown={tabArrowKey}>
        {p.tabs.map((t) => {
          const on = t.id === p.active;
          return (
            <span key={t.id} className={"tile-tab-wrap" + (t.after ? " has-after" : "")}>
              <Tooltip label={t.tip}>
                <button
                  type="button"
                  data-tab={t.id}
                  role="tab"
                  aria-selected={on}
                  aria-label={t.ariaLabel ?? t.label}
                  data-situation={t.situation}
                  className={"tile-tab" + (on ? " active" : "") + (t.className ? " " + t.className : "")}
                  onClick={(e) => {
                    e.stopPropagation();
                    t.onClick();
                  }}
                >
                  <span className="tab-icon" aria-hidden="true">
                    {t.icon}
                  </span>
                  <span className="tab-label">{t.label}</span>
                  {t.badge}
                </button>
              </Tooltip>
              {t.after}
            </span>
          );
        })}
      </div>
      {p.buttons ? <div className="actions tile-pinned">{p.buttons}</div> : null}
      {/* Pinned right even when the head scrolls: ⋯ is always the last thing. */}
      <div className="head-tail">
        {/* The New tour's last step points here (and at the tabs). */}
        <span className="pane-menu-hook" data-tour="pane-menu">
          {p.menu}
        </span>
      </div>
    </div>
  );
}

/** The chips that show only when something is not the default (SPEC §5.4):
 * the device it runs on when that is not this computer, or where it is
 * moving (grid/DeviceChip: Bring back · Move to ›), the account when it was switched
 * (T-119's `@Work ▾`), and the keyboard's driver once someone else is here.
 * A session on this computer, on its usual account, alone, shows none. */
export function PaneChips({ inst, me, device }: { inst: Instance; me: string; device: string }) {
  const { data } = useAuthProfiles();
  const switched = accountSwitched(inst.profile_id, data?.default_profile);
  return (
    <>
      {/* Where it runs, when that is not this computer, or where it is
          moving: `mac-mini ▾` (Bring back · Move to ›, grid/DeviceChip). */}
      <DeviceChip inst={inst} device={device} />
      {switched ? <AccountChip inst={inst} /> : null}
      {/* The keyboard is one person's at a time (lib/presence): "Watching ▾ ·
          Take control" / "Driving ▾", only once someone else is here; its
          menu also follows a guest and opens the chat (grid/TileMenuExtras). */}
      <WatchingChip inst={inst} me={me} />
    </>
  );
}

/** ←/→ (and Home/End) move between the head's tabs, as a tablist should;
 * Enter/Space on the focused tab opens it (it is a button). */
function tabArrowKey(e: React.KeyboardEvent<HTMLDivElement>) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
  const tabs = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]'));
  const i = tabs.indexOf(document.activeElement as HTMLElement);
  if (!tabs.length || i < 0) return;
  e.preventDefault();
  e.stopPropagation();
  const n = tabs.length;
  const j = e.key === "Home" ? 0 : e.key === "End" ? n - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + n) % n;
  tabs[j].focus();
}

/** Each fit step's class on the head (lib/paneHeader fitStep): every word ·
 * pinned buttons lose their words · only the tab you're on keeps its word ·
 * icons only. */
export const FIT_CLASS = [" head-words", " head-lean", " head-tight", " head-icons"] as const;

/** The step a head is drawn at now, read off its class. */
function drawnFitLevel(head: { classList: { contains(c: string): boolean } }): number {
  const i = FIT_CLASS.findIndex((c) => head.classList.contains(c.trim()));
  return i < 0 ? 1 : i;
}

/** What decides whether the head needs measuring again: its data-fit-key,
 * the step it is drawn at, how many children it has and its text. Cheap to
 * read (no layout); equal signatures mean the last measurement holds. */
export function headMeasureSig(head: {
  dataset: { fitKey?: string };
  classList: { contains(c: string): boolean };
  childElementCount: number;
  textContent: string | null;
}): string {
  return [
    head.dataset.fitKey || "",
    head.classList.contains("head-icons")
      ? "i"
      : head.classList.contains("head-words")
        ? "W"
        : head.classList.contains("head-tight")
          ? "t"
          : head.classList.contains("head-lean")
            ? "l"
            : "w",
    head.childElementCount,
    head.textContent || "",
  ].join("\u0001");
}

/** The width a head's items take as they are drawn now, with the session's
 * name at its reserved room (TITLE_ROOM_PX, or its own width when shorter)
 * and the branch at its own (BRANCH_ROOM_PX): every in-flow child's box and
 * margins, the gaps between them and the head's padding. The spacer is free
 * room, so it counts as nothing but its gaps; children that aren't drawn
 * (display: none) count as nothing at all. Read before paint by the
 * words↔icons fit (fitStep). */
function headNeed(head: HTMLElement): number {
  const cs = getComputedStyle(head);
  const px = (v: string) => parseFloat(v) || 0;
  let need = px(cs.paddingLeft) + px(cs.paddingRight);
  let drawn = 0;
  for (const el of Array.from(head.children) as HTMLElement[]) {
    if (!el.getClientRects().length) continue;
    const ecs = getComputedStyle(el);
    if (ecs.position === "absolute" || ecs.position === "fixed") continue;
    drawn++;
    if (el.classList.contains("head-spacer")) continue;
    need += px(ecs.marginLeft) + px(ecs.marginRight);
    // The name and the branch at their reserved room — but never less than
    // the box they can't shrink below (min-width). Counting the text alone
    // let the words stay with the row already overflowing.
    const room = el.classList.contains("title") ? TITLE_ROOM_PX : el.classList.contains("tile-branch") ? BRANCH_ROOM_PX : 0;
    if (room) need += Math.max(px(ecs.minWidth), Math.min(textWidth(el.textContent || "", ecs.font) + 2, room));
    else need += el.getBoundingClientRect().width;
  }
  return need + px(cs.columnGap) * Math.max(0, drawn - 1);
}

let measureCtx: CanvasRenderingContext2D | null | undefined;
/** A string's natural width in a font — the name's, which its own box can't
 * say once it has been squeezed. */
function textWidth(text: string, font: string): number {
  if (measureCtx === undefined) measureCtx = document.createElement("canvas").getContext("2d");
  if (!measureCtx) return text.length * 7;
  measureCtx.font = font;
  return measureCtx.measureText(text).width;
}
