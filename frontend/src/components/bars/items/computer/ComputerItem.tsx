/** The bottom bar's computer item, at its right (computerItemModel): the
 * computer you are working on, `▭ laptop`, and beside it only what is wrong
 * there, in words, amber or red (`· disk 6 GB`, `· memory tight`, `· CPU
 * busy`); a dot when another computer needs a look. A narrow window keeps the
 * name and drops the words (FOLD.computerWords).
 *
 * One click opens "Computers": the working computer first and open (memory,
 * CPU and free disk as three rows of one shape, and what uses the most),
 * every other computer as one line that opens to the same rows, the
 * "Takes sessions when another runs short" switch of each other computer
 * (the same tick as Settings › Your computers), then Clean up this computer,
 * This computer's details (the This computer popover, memory/MemoryPopover),
 * Add a computer… and Your phone….
 *
 * It took the place of four items: the disk item at the left, the devices
 * item, the memory item and the optional Memory and CPU item (their ids are
 * RETIRED_BAR_ITEMS; state/bars drops them from a saved layout). */

import { useState, type ReactNode } from "react";
import { buildWords, useBuild } from "../../../../lib/build";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import { useDevices, useInstances, useMemory, useMemoryDetail } from "../../../../state/queries";
import { RETIRED_BAR_ITEMS, useBarQuery } from "../../../../state/bars";
import { placementApi, type PlacementDevices } from "../../../../lib/placement";
import { openSettings } from "../../../../lib/openSettings";
import { OPEN_LEFT_OVER } from "../../../../lib/sessionActions";
import { useUi } from "../../../../state/store";
import { openAddComputer } from "../../../devices/AddComputer";
import { docsUrl, openInBrowser } from "../../../help/helpUi";
import { Icon } from "../../../../icons";
import { Popover } from "../../../ui/Popover";
import { Switch } from "../../../ui/Switch";
import type { MenuItem } from "../../../ui/Menu";
import type { MemoryDetail } from "../../../usage/memoryModel";
import { ThisComputerPopover } from "../memory/MemoryPopover";
import type { Targets } from "../memory/thisComputerModel";
import { TAKES_LABEL } from "../devices/devicesItemModel";
import { COMPACT_DOC } from "../disk/diskItemModel";
import { BarButton } from "../../BarItem";
import { FOLD, registerBarItem, type BarItemProps } from "../../registry";
import {
  allComputers,
  computerItemView,
  diskNotes,
  gaugeRows,
  topUsers,
  workingComputer,
  worstWords,
  type ComputerItemView,
  type ComputerState,
} from "./computerItemModel";
import "./computer.css";

/** "bottom.computer": the id the retired items' ticks move to (state/bars). */
export const COMPUTER_ITEM_ID = RETIRED_BAR_ITEMS.into;

/** How often the bar reads each computer's report while the window is seen
 * (each computer re-reads its disk every 45 s; the server pulls the others'
 * every 30 s). The menu reads them every 30 s while it is open. */
export const COMPUTER_EVERY_MS = 60_000;

/** The session in focus runs on this device ("" for this computer). */
export function useWorkingDevice(session: string | null): string {
  const rows = useInstances().data;
  const inst = session ? rows?.find((r) => r.title === session) : undefined;
  return inst?.device || "";
}

function useComputers(open: boolean): ComputerState[] {
  const resp = useDevices().data;
  const reading = useMemory().data;
  const placement = useBarQuery<PlacementDevices>(["placement-devices", "computer"], () => placementApi.devices(), open ? 30_000 : COMPUTER_EVERY_MS);
  return allComputers(resp, reading, placement.isError ? null : placement.data);
}

/** The words on the button: the name, then each thing wrong in its tone,
 * then the dot for another computer. Folded: the name and the dot. */
export function ComputerWords({ view, folded }: { view: ComputerItemView; folded: boolean }) {
  const worst = view.problems[0]?.tone;
  return (
    <>
      <span className="mf-cmp-name" data-tone={folded && worst ? worst : undefined}>
        {view.name}
      </span>
      {!folded &&
        view.problems.map((p) => (
          <span key={p.what} className="mf-cmp-wrong" data-tone={p.tone}>
            <span className="mf-cmp-sep" aria-hidden="true">·</span>
            {p.words}
          </span>
        ))}
      {view.elsewhere.length > 0 && <span className="mf-cmp-elsewhere" data-tone={view.elsewhereTone || undefined} aria-hidden="true" />}
    </>
  );
}

type Open = { what: "computers" | "details"; el: HTMLElement } | null;

export function ComputerItem({ ctx, folded }: BarItemProps) {
  const [open, setOpen] = useState<Open>(null);
  const list = useComputers(open?.what === "computers");
  const device = useWorkingDevice(ctx.session);
  const working = workingComputer(list, device);
  const view = computerItemView(working, list);
  // Which build this server runs, in the hover: readable off any window.
  const build = buildWords(useBuild());
  return (
    <>
      <BarButton
        label={build ? view.title + " · " + build : view.title}
        ariaLabel={view.title}
        icon="device"
        active={!!open}
        className="mf-computer-item"
        onClick={(el) => setOpen((o) => (o || !el ? null : { what: "computers", el }))}
      >
        <ComputerWords view={view} folded={folded === "short"} />
      </BarButton>
      {open?.what === "computers" && (
        <ComputersPopover
          anchor={open.el}
          list={list}
          workingKey={working.key}
          onDetails={() => setOpen({ what: "details", el: open.el })}
          onClose={() => setOpen((o) => (o?.what === "computers" ? null : o))}
        />
      )}
      {open?.what === "details" && <ThisComputerPopover anchor={open.el} onClose={() => setOpen(null)} />}
    </>
  );
}

// ---- the menu ---------------------------------------------------------------------

/** What the old disk, devices and memory menus offered, each once: Settings ›
 * Disk cleanup, the This computer popover, the Add a computer dialog and
 * Settings › Your phone; and Left over, where a deleted session's folder and
 * what cleanup moved wait (the desktop walk: without the Delete toast it
 * was three presses down in Needs you). (Each computer's switch sits above
 * them.) */
export function computerFooter(onDetails: () => void, close?: () => void): MenuItem[] {
  return [
    {
      id: "cleanup",
      label: "Clean up this computer",
      icon: "trash",
      onSelect: () => {
        close?.();
        openSettings("cleanup");
      },
    },
    {
      id: "left-over",
      label: OPEN_LEFT_OVER,
      icon: "folder",
      onSelect: () => {
        close?.();
        useUi.getState().openDecisions({ tab: "leftovers" });
      },
    },
    { id: "this-computer", label: "This computer's details", icon: "memory", onSelect: onDetails },
    { id: "add-computer", label: "Add a computer…", icon: "plus", onSelect: openAddComputer },
    { id: "phone", label: "Your phone…", icon: "phone", onSelect: () => openSettings("mobile") },
  ];
}

function ComputersPopover({
  anchor,
  list,
  workingKey,
  onDetails,
  onClose,
}: {
  anchor: HTMLElement;
  list: ComputerState[];
  workingKey: string;
  onDetails: () => void;
  onClose: () => void;
}) {
  // What this computer's memory goes to, read only while the menu is open.
  const detail = useMemoryDetail(true);
  // The person's switches, the query Settings › Your computers reads.
  const takes = useQuery({
    queryKey: ["placement-takes"],
    queryFn: () => api<{ targets?: Targets }>("/api/placement/takes"),
    staleTime: 30_000,
    retry: false,
  });
  const qc = useQueryClient();
  const setTakes = async (key: string, on: boolean) => {
    await placementApi.saveSettings({ targets: { [key]: { takes: on } } });
    void qc.invalidateQueries({ queryKey: ["placement-takes"] });
    void qc.invalidateQueries({ queryKey: ["placement-settings"] });
    void qc.invalidateQueries({ queryKey: ["placement-devices"] });
  };
  return (
    <Popover title="Computers" anchor={{ el: anchor }} side="top" align="end" width={360} footer={computerFooter(onDetails, onClose)} onClose={onClose}>
      <ComputersBody
        list={list}
        workingKey={workingKey}
        detail={detail.isError ? null : (detail.data ?? null)}
        targets={takes.isError ? null : (takes.data?.targets ?? null)}
        onTakes={(key, on) => void setTakes(key, on)}
      />
    </Popover>
  );
}

/** The working computer first, then the others as they are listed. */
export function menuOrder(list: readonly ComputerState[], workingKey: string): ComputerState[] {
  const w = list.find((c) => c.key === workingKey) ?? list[0];
  return w ? [w, ...list.filter((c) => c !== w)] : [];
}

/** The menu's inside: each computer (the working one open), then each other
 * computer's switch. */
export function ComputersBody({
  list,
  workingKey,
  detail,
  targets,
  onTakes,
}: {
  list: ComputerState[];
  workingKey: string;
  detail: MemoryDetail | null;
  targets: Targets | null;
  onTakes(key: string, on: boolean): void;
}) {
  const ordered = menuOrder(list, workingKey);
  const [opened, setOpened] = useState<ReadonlySet<string>>(() => new Set([ordered[0]?.key ?? ""]));
  const toggle = (key: string) =>
    setOpened((s) => {
      const next = new Set(s);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  return (
    <div className="mf-cmp-pop">
      <ul className="mf-cmp-list">
        {ordered.map((c) => (
          <ComputerLine
            key={c.key}
            c={c}
            working={c.key === ordered[0]?.key}
            open={opened.has(c.key)}
            onToggle={() => toggle(c.key)}
            top={topUsers(c, c.here ? detail : null)}
            take={
              !c.here && targets ? (
                <div className="mf-cmp-take" title="Also in Settings › Your computers.">
                  <span className="mf-cmp-take-name">{TAKES_LABEL}</span>
                  <Switch checked={!!targets[c.key]?.takes} onChange={(on) => onTakes(c.key, on)} label={TAKES_LABEL + ": " + c.name} />
                </div>
              ) : null
            }
          />
        ))}
      </ul>
    </div>
  );
}

/** One computer: a line that opens. Closed it says its name and only what is
 * wrong; open, the three rows, and for another computer its switch. */
function ComputerLine({
  c,
  working,
  open,
  onToggle,
  top,
  take,
}: {
  c: ComputerState;
  working: boolean;
  open: boolean;
  onToggle(): void;
  top: string;
  take: ReactNode;
}) {
  const worst = worstWords(c);
  const notes = diskNotes(c);
  return (
    <li className="mf-cmp-one" data-device={c.key} data-here={c.here || undefined} data-working={working || undefined}>
      <details
        open={open}
        onToggle={(e) => {
          if (e.currentTarget.open !== open) onToggle();
        }}
      >
        <summary className="mf-cmp-head">
          <Icon name={open ? "chev-d" : "chev-r"} size={12} />
          <span className="mf-cmp-head-name">{c.name}</span>
          {c.here && <span className="mf-cmp-tag">this computer</span>}
          {!open && worst.words && (
            <span className="mf-cmp-worst" data-tone={worst.tone || undefined}>
              {worst.words}
            </span>
          )}
        </summary>
      {open &&
        (c.connected && !c.note ? (
          <div className="mf-cmp-body">
            {gaugeRows(c).map((g) => (
              <div key={g.what} className="mf-cmp-gauge" data-gauge={g.what} data-tone={g.tone || undefined}>
                <span className="mf-cmp-gauge-label">{g.label}</span>
                <span className="mf-cmp-gauge-word">{g.word}</span>
                <span className="mf-cmp-gauge-num">{g.number}</span>
                <span className="mf-cmp-meter" aria-hidden="true">
                  {g.pct != null && <span style={{ width: g.pct + "%" }} />}
                </span>
              </div>
            ))}
            {top && <div className="mf-cmp-note">Uses the most: {top}</div>}
            {notes.where && <div className="mf-cmp-note">{notes.where}</div>}
            {notes.elsewhere && <div className="mf-cmp-note">{notes.elsewhere}</div>}
            {notes.held && (
              <div className="mf-cmp-note" data-held="">
                {notes.held}{" "}
                <button type="button" className="linklike" onClick={() => openInBrowser(docsUrl(COMPACT_DOC))}>
                  How to compact it
                </button>
              </div>
            )}
            {take}
          </div>
        ) : (
          <div className="mf-cmp-body">
            <div className="mf-cmp-note">{c.note || "Not reporting"}</div>
            {take}
          </div>
        ))}
      </details>
    </li>
  );
}

registerBarItem({
  id: COMPUTER_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 70,
  label: "Computers",
  optional: true,
  render: ComputerItem,
  foldAs: { step: FOLD.computerWords, to: "short" },
});
