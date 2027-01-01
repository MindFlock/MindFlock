/** The tile head's device chip (SPEC §5.4, §13.1.1): `mac-mini ▾` on a
 * session that runs on another computer, `to mac-mini ▾` on one whose move
 * waits or runs. Its menu: what is happening (a pending move: Cancel the
 * move), **Bring back to <this computer>** for a session moved from here,
 * and **Move to ›** (devices/MoveToMenu) for a session of this computer.
 * A session here, not moving, has no chip (nothing is not the default),
 * unless it is pinned: then the chip is this computer's name with a small
 * pin, and its menu says "Stays on this computer" over Move to › (whose
 * foot unpins it).
 *
 * The pane's one line after a move ("Moved to mac-mini with feat/x, 3
 * uncommitted files and …") is MovedLine, below. */

import { Icon } from "../../icons";
import { useRef, useState } from "react";
import type { Instance } from "../../api/types";
import { Chip } from "../ui/Chip";
import { Menu, type MenuEntry } from "../ui/Menu";
import { useDevices } from "../../state/queries";
import { isRemote } from "../../lib/playbooks";
import { selfName } from "../bars/items/devices/devicesItemModel";
import {
  BRING_BACK,
  MOVE_TO,
  STAYS_HERE,
  bringBack,
  cancelMove,
  isPinned,
  moveLineWords,
  moveOf,
  movedLine,
  moveToSubmenu,
  useMoveData,
  useMoveLine,
  useMoveRecords,
} from "../devices/MoveToMenu";
import { offersComeBack, useComeBack } from "../../lib/comeBack";
import "./DeviceChip.css";

/** The chip menu's rows. Pure over its inputs (the vitest pins it). */
export function deviceChipEntries(o: {
  inst: Partial<Instance>;
  here: string;
  /** The row's move line words, when it moves. */
  moving?: { text: string; cancel: boolean } | null;
  canBringBack: boolean;
  onCancel(): void;
  onBringBack(): void;
  moveTo?: MenuEntry[];
}): MenuEntry[] {
  const out: MenuEntry[] = [];
  if (!o.moving && !isRemote(o.inst) && isPinned(o.inst)) out.push({ kind: "group", label: STAYS_HERE });
  if (o.moving) {
    out.push({ kind: "group", label: o.moving.text });
    if (o.moving.cancel) out.push({ id: "move-cancel", label: "Cancel the move", icon: "x", onSelect: o.onCancel });
  }
  if (isRemote(o.inst)) {
    const where = o.inst.device_label || o.inst.device || "the other computer";
    out.push({
      id: "bring-back",
      label: BRING_BACK + " to " + o.here,
      icon: "undo",
      disabled: o.canBringBack ? undefined : "move it from " + where,
      onSelect: o.onBringBack,
    });
    return out;
  }
  if (o.moveTo) {
    if (out.length) out.push({ kind: "group" });
    out.push({ id: "move-to", label: MOVE_TO, icon: "k-move", submenu: o.moveTo });
  }
  return out;
}

export function DeviceChip({ inst, device }: { inst: Instance; device: string }) {
  const slot = useRef<HTMLSpanElement | null>(null);
  const [open, setOpen] = useState(false);
  const line = useMoveLine(inst);
  const remote = isRemote(inst);
  useMoveData(open, inst);
  const moves = useMoveRecords(open && remote);
  const here = selfName(useDevices().data);
  const pinned = !remote && isPinned(inst);
  if (!remote && !line && !pinned) return null;
  const words = moveLineWords(line, inst?.provider);
  const label = line && !line.back && line.stage !== "failed" ? "to " + (line.label || line.device) : remote ? device : here || device;
  const rec = moveOf(inst, moves);
  const entries = deviceChipEntries({
    inst,
    here,
    moving: words && line?.stage !== "failed" ? { text: words.text, cancel: words.cancel } : null,
    canBringBack: !!rec,
    onCancel: () => cancelMove(inst.title),
    onBringBack: () => void bringBack(inst),
    moveTo: remote ? undefined : moveToSubmenu(inst),
  });
  return (
    <span className="tile-chip-slot" ref={slot}>
      <Chip
        icon={line && !line.back ? "k-move" : pinned ? "pin" : "device"}
        title={
          words
            ? words.title
            : pinned
              ? "Stays on this computer: you pinned it (Never move this one)"
              : "Runs on " + device + (rec ? " · you moved it. Click to bring it back" : "")
        }
        className={"tile-chip tile-device" + (remote ? " tile-device-remote" : "")}
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
      >
        {label}
      </Chip>
      {open && entries.length > 0 && (
        <Menu label={"Where " + inst.title + " runs"} anchor={{ ref: slot }} entries={entries} onClose={() => setOpen(false)} />
      )}
    </span>
  );
}

/** The pane's one line after a move from here: "Moved to mac-mini with
 * feat/password-reset, 3 uncommitted files and the conversation." It reads
 * the finished move (GET /api/placement/moves), so what it says about the
 * conversation is what the server did. Nothing for any other session. */
export function MovedLine({ inst }: { inst: Instance }) {
  const remote = isRemote(inst);
  const moves = useMoveRecords(remote);
  const rec = remote ? moveOf(inst, moves) : null;
  if (!rec) return null;
  const where = inst.device_label || inst.device || rec.device || "the other computer";
  const text = movedLine(rec, where, inst.branch);
  return (
    <div className="pane-moved-line" role="note" title={rec.conversation_reason ? "The conversation: " + rec.conversation_reason : text}>
      {text}
    </div>
  );
}

/** "Bring back" on a row the ladder moved off this computer (SPEC §13.1
 * Coming back = Ask me), once this computer has been fine for 15 minutes.
 * A quiet link: the person decides; Automatically brings it back by itself
 * and Never offers nothing here (the chip's menu still has Bring back). */
export function ComeBackLink({ inst }: { inst: Instance }) {
  const remote = isRemote(inst);
  const q = useComeBack(remote);
  if (!remote || !offersComeBack(q.data, inst.title)) return null;
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm come-back-link"
      title={"This computer has had room for 15 minutes. " + BRING_BACK + " " + inst.title + " here"}
      onClick={(e) => {
        e.stopPropagation();
        void bringBack(inst);
      }}
    >
      <Icon name="undo" size={12} /> {BRING_BACK}
    </button>
  );
}
