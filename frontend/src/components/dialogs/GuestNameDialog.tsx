/** "What should we call you?" — a guest link's first screen (docs/people.md).
 * The owner does not name the link; the guest names themselves, once, when
 * they open it (`POST /api/guest/name`), and the name must be free on this
 * rail: another guest's, or the owner's own, is a 409 the form shows. Until a
 * name is set the dialog stays (no Cancel, no ×, Escape does nothing): the pill on
 * the owner's rail needs a name before the guest is shown anywhere, and
 * App.tsx reports focus only once `config.guest.name` is set. */

import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { errMsg } from "../../lib/format";
import { refreshConfig, useConfig } from "../../state/queries";
import { Dialog } from "../ui/Dialog";

export function GuestNameDialog() {
  const { data: config } = useConfig();
  const guest = config?.guest;
  const open = !!guest && !guest.name;
  const [value, setValue] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) setTimeout(() => inputRef.current?.focus(), 0);
  }, [open]);

  if (!open) return null;
  const next = value.trim();

  const submit = async () => {
    if (!next || busy) return;
    setBusy(true);
    setErr("");
    try {
      await api<{ name: string }>("/api/guest/name", { json: { name: next } });
      await refreshConfig();
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      size="S"
      id="guest-name-dialog"
      panelId="guest-name-form"
      title="What should we call you?"
      purpose={
        <>
          You've been let into {guest.sessions.length === 1 ? "one session" : guest.sessions.length + " sessions"}. The owner sees your name on
          the session you're looking at.
        </>
      }
      locked
      noCancel
      onCancel={() => {}}
      initialFocus={inputRef}
      verb={{ label: busy ? "Joining…" : "Join", onRun: () => void submit(), disabled: !next, busy }}
    >
      <label>
        Your name
        <input
          type="text"
          id="guest-name-input"
          ref={inputRef}
          autoComplete="off"
          spellCheck={false}
          maxLength={40}
          aria-invalid={!!err}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setErr("");
          }}
        />
      </label>
      {err && (
        <p className="rename-taken" role="alert">
          {err}
        </p>
      )}
    </Dialog>
  );
}
