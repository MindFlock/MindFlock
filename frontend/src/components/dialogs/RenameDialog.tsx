/** Rename dialog (port of renameSession/submitRename, section 8) — Electron
 * has no window.prompt(), hence a real modal. A rename renames the SESSION
 * (its title, on the server — lib/renameSession), so the new name must be one
 * no other session has: refused inline here, and by the server (409) for what
 * this can't see. A blank name just cancels. */

import { useEffect, useRef, useState } from "react";
import { useUi } from "../../state/store";
import { Modal } from "../Modal";
import { renameSession } from "../../lib/renameSession";
import { nameTakenBy, windowName } from "../../lib/windowName";
import { MAX_TITLE_LEN } from "../../lib/sessionActions";

export function RenameDialog() {
  const open = useUi((s) => s.openDialog === "rename");
  const target = useUi((s) => s.dialogTarget);
  const closeDialog = useUi((s) => s.closeDialog);
  const [value, setValue] = useState("");
  const [shown, setShown] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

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
  const taken = next && next !== shown ? nameTakenBy(target, next) : "";

  const submit = () => {
    if (taken) return;
    if (!next || next === shown) {
      closeDialog();
      return;
    }
    closeDialog();
    void renameSession(target, next);
  };

  return (
    <Modal id="rename-dialog" onClose={closeDialog}>
      <form
        id="rename-form"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <h2>Rename session</h2>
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
            Another session is already named “{next}”.
          </p>
        )}
        <div className="modal-actions">
          <button className="btn btn-secondary" type="button" id="rename-cancel" onClick={closeDialog}>
            Cancel
          </button>
          <button className="btn btn-primary" type="submit" disabled={!!taken || !next}>
            Rename
          </button>
        </div>
      </form>
    </Modal>
  );
}
