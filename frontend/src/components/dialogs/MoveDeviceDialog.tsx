/** Move to device… (docs/placement.md "Moving a running session"): a live
 * handoff of this session to another of your devices. Its branch, its
 * uncommitted and untracked files and a brief go across; logins never do.
 * The move waits for a turn boundary, proves the work arrived (same tree)
 * before closing anything here, and rolls back if the device fails midway.
 * The list is placement's own view of the session: each device's fit, and
 * why one cannot take it. */

import { useEffect, useState } from "react";
import { useUi } from "../../state/store";
import { Modal } from "../Modal";
import { toast } from "../../lib/toast";
import { instances } from "../../lib/sessionActions";
import { placementApi, type PlacementDecision } from "../../lib/placement";

export function MoveDeviceDialog() {
  const open = useUi((s) => s.openDialog === "move-device");
  const target = useUi((s) => s.dialogTarget);
  const closeDialog = useUi((s) => s.closeDialog);
  const [decision, setDecision] = useState<PlacementDecision | null>(null);
  const [pick, setPick] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (!open || !target) return;
    let live = true;
    setDecision(null);
    setErr("");
    setPick("");
    const inst = instances().find((r) => r.title === target);
    placementApi
      .decide({
        prompt: inst?.task || "",
        repo_path: inst?.path || "",
        program: inst?.program || "",
        background: true,
      })
      .then((d) => {
        if (!live) return;
        setDecision(d);
        const away = (d.candidates || []).filter((c) => !c.here && c.eligible);
        setPick(!d.here && d.device ? d.device : away[0]?.device || "");
      })
      .catch((e) => live && setErr((e as Error).message || "could not ask the devices"));
    return () => {
      live = false;
    };
  }, [open, target]);

  if (!open || !target) return null;
  const others = (decision?.candidates || []).filter((c) => !c.here);

  const submit = async () => {
    if (!pick || busy) return;
    setBusy(true);
    setErr("");
    try {
      await placementApi.handoff(target, pick);
      const label = others.find((c) => c.device === pick)?.label || pick;
      toast(`Moving ${target} to ${label}… it keeps running here until the work has arrived`);
      closeDialog();
    } catch (e) {
      setErr((e as Error).message || "could not move it");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal id="move-device-dialog" onClose={closeDialog}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <h2>Move {target} to another device</h2>
        <p className="muted">
          Its branch, its uncommitted and untracked files and a brief of where it stands go across; the agent picks up
          there. Logins never travel. It waits for the agent to finish its turn, checks that the work arrived intact,
          and only then closes it here — if anything fails, it stays here untouched.
        </p>
        {!decision && !err && <p className="muted">Asking your devices…</p>}
        {decision && others.length === 0 && <p>There is no other device to move it to.</p>}
        {others.length > 0 && (
          <ul className="move-device-list" id="move-device-list">
            {others.map((c) => (
              <li key={c.device}>
                <label className={c.eligible ? "" : "muted"}>
                  <input
                    type="radio"
                    name="move-device"
                    value={c.device}
                    disabled={!c.eligible}
                    checked={pick === c.device}
                    onChange={() => setPick(c.device)}
                  />{" "}
                  <strong>{c.label}</strong>
                  {c.device === decision?.device && !decision?.here && " (best fit)"}
                  <span className="muted">
                    {" — "}
                    {c.eligible
                      ? (c.factors || [])
                          .filter(([w]) => w > 0)
                          .slice(0, 3)
                          .map(([, why]) => why)
                          .join(", ") || "can take it"
                      : c.excluded}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        )}
        {decision?.here && others.some((c) => c.eligible) && (
          <p className="muted">Auto would keep it here: {decision.reason.replace(/^Auto → [^:]*: ?/, "")}</p>
        )}
        {err && (
          <p className="rename-taken" role="alert">
            {err}
          </p>
        )}
        <div className="modal-actions">
          <button type="button" onClick={closeDialog}>
            Cancel
          </button>
          <button type="submit" id="move-device-go" disabled={!pick || busy}>
            {busy ? "Starting the move…" : "Move it"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
