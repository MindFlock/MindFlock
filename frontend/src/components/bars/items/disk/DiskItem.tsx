/** The bottom bar's disk item (diskItemModel): the first item at the left,
 * before the session's facts, so its place never moves. `⛁ This computer
 * 212 GB · mac-mini 35 GB`: each connected computer's free disk space where
 * MindFlock keeps its work, a low one amber and a nearly full one red, on
 * that computer's part only and in words too. It opens "Disk space" upward:
 * each computer with "35 GB free of 228 GB" and a thin meter, then "Clean up
 * this computer" (Settings › Disk cleanup).
 *
 * The numbers come from each computer's own report (GET
 * /api/placement/devices: `headroom.disk`), read once a minute while the
 * window is seen (state/bars useBarQuery). */

import { useDevices } from "../../../../state/queries";
import { useBarQuery } from "../../../../state/bars";
import { placementApi, type PlacementDevices } from "../../../../lib/placement";
import { openSettings } from "../../../../lib/openSettings";
import { docsUrl, openInBrowser } from "../../../help/helpUi";
import { Icon } from "../../../../icons";
import type { MenuItem } from "../../../ui/Menu";
import { BarButton } from "../../BarItem";
import { FOLD, registerBarItem, type BarItemProps, type BarPopoverFrame } from "../../registry";
import {
  COMPACT_DOC,
  cleanupElsewhere,
  diskItemView,
  diskLine,
  diskRows,
  diskTone,
  heldLine,
  partText,
  usedPct,
  whereLine,
  type DiskFold,
  type DiskItemView,
  type DiskRow,
} from "./diskItemModel";
import "./disk.css";

export const DISK_ITEM_ID = "bottom.disk";

/** How often the item reads the reports (each computer re-reads its disk
 * every 45 s; the server pulls the others' every 30 s). */
export const DISK_EVERY_MS = 60_000;

export function useDiskRows(): DiskRow[] {
  const resp = useDevices().data;
  const placement = useBarQuery<PlacementDevices>(["placement-devices", "disk"], () => placementApi.devices(), DISK_EVERY_MS);
  return diskRows(resp, placement.isError ? null : placement.data);
}

/** The fold the bar is at, in the model's words. */
export function diskFoldOf(step: number | null | undefined): DiskFold {
  if (step == null) return null;
  return step >= FOLD.diskLeast ? "least" : step >= FOLD.diskSome ? "some" : null;
}

/** Its name for a screen reader: the words on it first (so saying them
 * presses it), then the whole of it. */
export function diskAria(view: DiskItemView): string {
  return view.parts.map(partText).join(" · ") + (view.more > 0 ? " +" + view.more : "") + ". " + view.label;
}

/** The words, each computer's part in its own tone. */
export function DiskWords({ view }: { view: DiskItemView }) {
  return (
    <>
      {view.parts.map((p, i) => (
        <span key={p.key}>
          {i > 0 && <span className="mf-disk-sep"> · </span>}
          <span className="mf-disk-part" data-tone={p.tone || undefined}>
            {partText(p)}
          </span>
        </span>
      ))}
      {view.more > 0 && <span className="mf-disk-more"> +{view.more}</span>}
    </>
  );
}

export function DiskItem({ foldStep }: BarItemProps) {
  const view = diskItemView(useDiskRows(), diskFoldOf(foldStep));
  if (!view) return null;
  return (
    <BarButton label={view.label} ariaLabel={diskAria(view)} icon="disk" className="mf-disk-item">
      <DiskWords view={view} />
    </BarButton>
  );
}

// ---- the popover ------------------------------------------------------------------

/** Its one footer row: Settings › Disk cleanup. */
export function diskFooter(close?: () => void): MenuItem[] {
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
  ];
}

/** Each computer: its name, "35 GB free of 228 GB", a thin meter, which
 * drive limits it, or why there is no number. */
export function DiskPopoverBody({ rows }: { rows: DiskRow[] }) {
  return (
    <ul className="mf-disk-pop">
      {rows.map((r) => {
        const pct = usedPct(r);
        const tone = diskTone(r.level);
        const where = whereLine(r);
        const elsewhere = cleanupElsewhere(r);
        const held = heldLine(r);
        return (
          <li key={r.key} className="mf-disk-one" data-device={r.key} data-here={r.here || undefined} data-tone={tone || undefined}>
            <div className="mf-disk-head">
              <Icon name="device" size={14} />
              <span className="mf-disk-name">{r.name}</span>
              {r.here && <span className="mf-disk-tag">this one</span>}
              {!r.connected && <Icon name="st-offline" size={14} label="Not connected" />}
            </div>
            <div className={"mf-disk-line" + (r.freeMb == null ? " mf-disk-note" : "")}>{diskLine(r)}</div>
            {pct != null && (
              <span className="mf-disk-meter" aria-hidden="true">
                <span style={{ width: pct + "%" }} />
              </span>
            )}
            {where && <div className="mf-disk-line mf-disk-note">{where}</div>}
            {elsewhere && <div className="mf-disk-line mf-disk-note">{elsewhere}</div>}
            {held && (
              <div className="mf-disk-line mf-disk-note" data-held="">
                {held}{" "}
                <button type="button" className="linklike" onClick={() => openInBrowser(docsUrl(COMPACT_DOC))}>
                  How to compact it
                </button>
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function DiskPopover() {
  return <DiskPopoverBody rows={useDiskRows()} />;
}

function useDiskFrame({ close }: { close: () => void }): BarPopoverFrame {
  return { footer: diskFooter(close) };
}

registerBarItem({
  id: DISK_ITEM_ID,
  bar: "bottom",
  zone: "left",
  order: 5,
  label: "Disk space",
  optional: true,
  render: DiskItem,
  popover: { title: "Disk space", body: DiskPopover, useFrame: useDiskFrame, width: 320 },
  foldAs: [
    { step: FOLD.diskSome, to: "short" },
    { step: FOLD.diskLeast, to: "short" },
  ],
});
