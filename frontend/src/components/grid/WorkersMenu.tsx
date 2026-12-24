/** The Workers… picker — the ONE entry for workers (sessions a session
 * starts). The pane head's Workers control opens it, and so do the row / pane
 * ⋯ menu's "Workers…" and the palette, on the same control:
 *
 *   Let the agent split this now   a split team run: it proposes workers,
 *                                  you approve them on its Team run tab
 *   Ask for workers once           Alt+G — types the workers request
 *   Workers on every prompt        Alt+Shift+G — a switch (checked when on)
 *
 * The modes are lib/sessionMenu `workersModes`; each acts right away. A
 * ui/Menu (SPEC §4.7) under its control; a mode that doesn't apply now is
 * dimmed with the reason as its detail. While it is open a Delete or Ctrl+W
 * is about it, never the session behind it (the keymap counts every ui/Menu
 * as an overlay). */

import { useMemo } from "react";
import { useInstances } from "../../state/queries";
import { useUi } from "../../state/store";
import { actionCtx } from "../../lib/sessionActionTable";
import { workersModes, type WorkersMode } from "../../lib/sessionMenu";
import { openSettings } from "../../lib/openSettings";
import { Menu, type MenuEntry } from "../ui/Menu";

/** The modes as ui/Menu entries, then the settings that shape them. */
export function workersMenuEntries(modes: WorkersMode[]): MenuEntry[] {
  return [
    ...modes.map(
      (m): MenuEntry => ({
        id: m.key,
        label: m.label,
        icon: m.key === "split" ? "flock" : m.key === "ask" ? "agent" : undefined,
        checked: m.key === "flock" ? !!m.checked : undefined,
        shortcut: m.keys,
        disabled: m.why || undefined,
        onSelect: () => void m.run(),
      }),
    ),
    { kind: "group" },
    { id: "settings", label: "Agent orchestration settings…", icon: "gear", onSelect: () => openSettings("orchestration") },
  ];
}

export function WorkersMenu({
  title,
  anchor,
  keys,
  onClose,
}: {
  title: string;
  anchor: HTMLElement;
  /** The live shortcuts for [ask once, every prompt] (rebinds included). */
  keys?: [string, string];
  /** `refocus`: give the keyboard back to the pane's terminal (Esc). */
  onClose(refocus: boolean): void;
}) {
  const { data: rows } = useInstances();
  const name = useUi((s) => s.aliases[title]) || title;
  const inst = (rows || []).find((r) => r.title === title && !r.device) || (rows || []).find((r) => r.title === title);
  const modes = useMemo(() => {
    if (!inst) return [];
    const ms = workersModes(inst, actionCtx(title, { inst }));
    return keys ? ms.map((m) => (m.key === "ask" ? { ...m, keys: keys[0] } : m.key === "flock" ? { ...m, keys: keys[1] } : m)) : ms;
  }, [inst, title, keys]);

  return (
    <Menu
      id="workers-menu"
      label={`Workers — ${name}`}
      anchor={{ el: anchor }}
      align="end"
      head={{ icon: "flock", title: "Workers", sub: "Sessions " + name + " starts, each on its own branch" }}
      entries={workersMenuEntries(modes)}
      onClose={(r) => onClose(r === "escape" || r === "tab")}
    />
  );
}
