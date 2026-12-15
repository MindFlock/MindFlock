/** "Couldn't do this…" (the session menu's action, lib/couldntDo): put what
 * a session did not finish on the "Couldn't do" list — what was asked, what
 * went wrong (filled in from the session's last reply, or the error its turn
 * ended on) and why, as one of three reasons. A real modal: the desktop app
 * has no window.prompt. dialogTarget = the session's title. */

import { useEffect, useRef, useState } from "react";
import { displayName, useUi } from "../../state/store";
import { Modal } from "../Modal";
import { errMsg } from "../../lib/format";
import { toast } from "../../lib/toast";
import {
  COULDNT_DO_TODO_TARGET,
  REASONS,
  REASON_HINT,
  REASON_LABEL,
  addItem,
  draftFor,
  type CouldntDoReason,
} from "../../lib/couldntDo";
import "./CouldntDoDialog.css";

export function CouldntDoDialog() {
  const open = useUi((s) => s.openDialog === "couldnt-do");
  const target = useUi((s) => (s.openDialog === "couldnt-do" ? s.dialogTarget : null));
  if (!open || !target) return null;
  return <CouldntDoForm key={target} title={target} />;
}

function CouldntDoForm({ title }: { title: string }) {
  const close = () => useUi.getState().closeDialog();
  const [task, setTask] = useState("");
  const [wrong, setWrong] = useState("");
  const [reason, setReason] = useState<CouldntDoReason>("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const wrongRef = useRef<HTMLTextAreaElement | null>(null);
  const typed = useRef(false);

  useEffect(() => {
    let live = true;
    draftFor(title)
      .then((d) => {
        if (!live || typed.current) return;
        setTask(d.task || "");
        setWrong(d.what_went_wrong || "");
      })
      .catch(() => {})
      .finally(() => {
        if (!live) return;
        setLoading(false);
        setTimeout(() => wrongRef.current?.focus(), 0);
      });
    return () => {
      live = false;
    };
  }, [title]);

  const submit = async () => {
    if (busy) return;
    if (!task.trim()) {
      setError("Say what was asked.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await addItem({ session: title, task: task.trim(), what_went_wrong: wrong.trim(), reason });
      close();
      toast(`${displayName(title)} is on the Couldn’t do list. Click to open it.`, {
        duration: 5000,
        onClick: () => useUi.getState().openDialogFor("todo", COULDNT_DO_TODO_TARGET),
      });
    } catch (err) {
      setError("Couldn’t save it: " + errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  const edit = (set: (v: string) => void) => (e: { target: { value: string } }) => {
    typed.current = true;
    set(e.target.value);
  };

  return (
    <Modal id="couldnt-do-dialog" onClose={close}>
      <form
        id="couldnt-do-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <h2>Couldn’t do this</h2>
        <p className="cd-intro muted">
          {displayName(title)} goes on the Couldn’t do list, to try again later with a clearer request, a way to check the
          work, or a newer model.
        </p>
        <label>
          What was asked
          <textarea
            id="couldnt-do-task"
            rows={3}
            value={task}
            placeholder={loading ? "Reading the session…" : "The task, in a sentence or two"}
            onChange={edit(setTask)}
          />
        </label>
        <label>
          What went wrong
          <textarea
            id="couldnt-do-wrong"
            ref={wrongRef}
            rows={5}
            value={wrong}
            placeholder={loading ? "Reading the session’s last reply…" : "What happened instead"}
            onChange={edit(setWrong)}
          />
        </label>
        <fieldset className="cd-reasons">
          <legend>Why</legend>
          {REASONS.map((r) => (
            <label key={r} className="cd-reason">
              <input
                type="radio"
                name="couldnt-do-reason"
                value={r}
                checked={reason === r}
                onChange={() => setReason(r)}
              />
              <span>
                <b>{REASON_LABEL[r]}</b>
                <span className="muted">{REASON_HINT[r]}</span>
              </span>
            </label>
          ))}
          <label className="cd-reason">
            <input
              type="radio"
              name="couldnt-do-reason"
              value=""
              checked={reason === ""}
              onChange={() => setReason("")}
            />
            <span>
              <b>Not sure yet</b>
              <span className="muted">Sort it later, from the list.</span>
            </span>
          </label>
        </fieldset>
        {error && (
          <p className="cd-error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-actions">
          <button className="btn btn-secondary" type="button" onClick={close}>
            Cancel
          </button>
          <button className="btn btn-primary" type="submit" disabled={busy || !task.trim()}>
            {busy ? "Saving…" : "Add to the list"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
