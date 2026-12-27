/** "Couldn't do this…" (the session menu's action, lib/couldntDo): put what
 * a session did not finish on the "Couldn't do" list — what was asked, what
 * went wrong (filled in from the session's last reply, or the error its turn
 * ended on) and why, as one of three reasons. A real modal: the desktop app
 * has no window.prompt. dialogTarget = the session's title. */

import { useEffect, useRef, useState } from "react";
import { displayName, useUi } from "../../state/store";
import { Dialog } from "../ui/Dialog";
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
  // Typed something: a stray click on the scrim keeps the dialog.
  const [touched, setTouched] = useState(false);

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
      // Saved: the check ("Couldn’t do" is the list's name, not a failure).
      toast(`${displayName(title)} is on the Couldn’t do list. Click to open it.`, {
        icon: "check",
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
    setTouched(true);
    set(e.target.value);
  };

  return (
    <Dialog
      size="M"
      id="couldnt-do-dialog"
      panelId="couldnt-do-form"
      title="Couldn’t do this"
      purpose={
        <>
          {displayName(title)} goes on the Couldn’t do list, to try again later with a clearer request, a way to check the work, or a
          newer model.
        </>
      }
      onCancel={close}
      dirty={touched}
      verb={{ label: busy ? "Saving…" : "Add to the list", onRun: () => void submit(), disabled: !task.trim(), busy }}
    >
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
            <input type="radio" name="couldnt-do-reason" value={r} checked={reason === r} onChange={() => setReason(r)} />
            <span>
              <b>{REASON_LABEL[r]}</b>
              <span className="muted">{REASON_HINT[r]}</span>
            </span>
          </label>
        ))}
        <label className="cd-reason">
          <input type="radio" name="couldnt-do-reason" value="" checked={reason === ""} onChange={() => setReason("")} />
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
    </Dialog>
  );
}
