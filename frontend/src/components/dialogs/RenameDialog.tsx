/** Rename dialog (port of renameSession/submitRename, section 8) — Electron
 * has no window.prompt(), hence a real modal. A rename renames the SESSION
 * (its title, on the server — lib/renameSession), so the new name must be one
 * no other session on the same computer has, and one a session can have:
 * refused inline here as it is typed, and by the server for what this can't
 * see. A blank name just cancels. The new name shows the moment Rename is
 * pressed; the server's work goes on behind. */

import { useEffect, useRef, useState } from "react";
import { useUi } from "../../state/store";
import { Dialog } from "../ui/Dialog";
import { renameSession } from "../../lib/renameSession";
import { focusSpot, type FocusSpot } from "../../lib/renameFocus";
import { openerBehind } from "../ui/focusBack";
import { renameRefusal, splitDevice, windowName } from "../../lib/windowName";
import { MAX_TITLE_LEN } from "../../lib/sessionActions";

export function RenameDialog() {
  const open = useUi((s) => s.openDialog === "rename");
  const target = useUi((s) => s.dialogTarget);
  const closeDialog = useUi((s) => s.closeDialog);
  const [value, setValue] = useState("");
  const [shown, setShown] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);
  // Where the keyboard was before this took it: what opened it (a row's ⋯
  // behind its menu, a terminal). Read as it opens, before the dialog's
  // field takes focus; the rename puts the keyboard back on the same place
  // of the renamed session (lib/renameFocus, walk F19).
  const opener = useRef<{ target: string; spot: FocusSpot | null } | null>(null);
  if (!open) opener.current = null;
  else if (target && opener.current?.target !== target) {
    const a = typeof document === "undefined" ? null : document.activeElement;
    opener.current = { target, spot: focusSpot(target, openerBehind(a) ?? a) };
  }

  useEffect(() => {
    if (open && target) {
      const current = windowName(target);
      setShown(current);
      setValue(current);
      setTimeout(() => {
        inputRef.current?.focus();
        inputRef.current?.select();
      }, 0);
    }
  }, [open, target]);

  if (!open || !target) return null;

  const next = value.trim();
  const unchanged = next === shown || next === splitDevice(target)[1];
  const taken = next && !unchanged ? renameRefusal(target, next) : "";

  const submit = () => {
    if (taken) return;
    if (!next || next === shown) {
      closeDialog();
      return;
    }
    const spot = opener.current?.spot ?? null;
    closeDialog();
    void renameSession(target, next, { spot: spot });
  };

  return (
    <Dialog
      size="S"
      id="rename-dialog"
      panelId="rename-form"
      title="Rename the session"
      purpose="The name shows in the list and on its tile. The branch keeps its own name."
      onCancel={closeDialog}
      dirty={value !== shown}
      initialFocus={inputRef}
      verb={{ label: "Rename", onRun: submit, disabled: !!taken || !next }}
    >
      <label>
        New name
        <input
          type="text"
          id="rename-input"
          ref={inputRef}
          maxLength={MAX_TITLE_LEN}
          autoComplete="off"
          spellCheck={false}
          aria-invalid={!!taken}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
      {taken && (
        <p className="rename-taken" role="alert">
          {taken}
        </p>
      )}
    </Dialog>
  );
}
