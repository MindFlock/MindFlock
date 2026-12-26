/**
 * Settings → Your devices → "Add over SSH" (docs/devices.md "Add a device
 * over SSH"): type user@host, press Check (read-only), and each next step is
 * one button. Install and Start run something on the other computer, so
 * their button first shows exactly what will run there and a second button
 * runs it — no window.confirm (it does nothing in the desktop app). A device
 * paired this way is an ordinary device everywhere else in the app.
 */
import { useCallback, useEffect, useState } from "react";
import { api } from "../../../api/client";
import {
  SSH_ADD_HINT,
  SSH_ADD_LABEL,
  SSH_STEPS,
  sshAction,
  sshLine,
  sshPollMs,
  sshTargetLabel,
  sshWarn,
  stepLabel,
  targetProblem,
  type SshDevice,
  type SshPlan,
  type SshPlanStep,
  type SshStatus,
} from "../../../lib/sshDevice";
import { toast } from "../../../lib/toast";
import type { ScreenProps } from "../SettingsDialog";

const PATH = "/api/devices/ssh";

const encId = (id: string) => encodeURIComponent(id);

export function DevicesSsh({ active }: { active: boolean }) {
  const [st, setSt] = useState<SshStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState("");
  const [sshPort, setSshPort] = useState("");
  const [plan, setPlan] = useState<SshPlan | null>(null);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      setSt(await api<SshStatus>(PATH));
    } catch {
      /* an older server, or not this device's owner: no section */
    }
  }, []);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  const ms = sshPollMs(st);
  useEffect(() => {
    if (!active || !ms) return;
    const t = setInterval(() => {
      if (!document.hidden) void load();
    }, ms);
    return () => clearInterval(t);
  }, [active, ms, load]);

  const run = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key);
    try {
      await fn();
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy("");
      void load();
    }
  };

  if (!st) return null;
  const body = () => ({ target: target.trim(), ssh_port: sshPort.trim() || undefined });
  const problem = target ? targetProblem(target) : "";

  return (
    <div className="devices-this" id="devices-ssh">
      <div className="devices-subhead">
        <h4 className="set-subtitle">{SSH_ADD_LABEL}</h4>
        {!open && (
          <button
            type="button"
            className="btn btn-secondary"
            id="devices-ssh-open"
            onClick={() => setOpen(true)}
          >
            {SSH_ADD_LABEL}…
          </button>
        )}
      </div>
      {!st.ssh && (
        <p className="devices-note warn" role="alert">
          ssh isn't installed on this computer — install OpenSSH's client to add a computer this way.
        </p>
      )}
      {open && (
        <div className="devices-ssh-form">
          <span className="set-hint">{SSH_ADD_HINT}</span>
          <div className="set-row">
            <input
              type="text"
              id="devices-ssh-target"
              placeholder="me@my-mac"
              autoComplete="off"
              spellCheck={false}
              value={target}
              onChange={(e) => {
                setTarget(e.target.value);
                setPlan(null);
              }}
            />
            <input
              type="text"
              id="devices-ssh-port"
              className="devices-ssh-port"
              placeholder="ssh port"
              inputMode="numeric"
              value={sshPort}
              onChange={(e) => {
                setSshPort(e.target.value.replace(/[^0-9]/g, ""));
                setPlan(null);
              }}
            />
            <button
              type="button"
              className="btn btn-secondary"
              id="devices-ssh-plan"
              disabled={!target || !!problem || !!busy}
              onClick={() =>
                void run("plan", async () => setPlan(await api<SshPlan>(PATH + "/plan", { json: body() })))
              }
            >
              Show what will run
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              id="devices-ssh-add"
              disabled={!target || !!problem || !!busy || !st.ssh}
              onClick={() =>
                void run("add", async () => {
                  await api(PATH, { json: body() });
                  setTarget("");
                  setSshPort("");
                  setPlan(null);
                  setOpen(false);
                })
              }
            >
              {busy === "add" ? "Checking…" : "Check it"}
            </button>
          </div>
          {problem && <p className="devices-note warn">{problem}</p>}
          <span className="set-hint">
            Check only looks around there (read-only). Nothing is installed or started without a
            second button that shows the command.
          </span>
          {plan && (
            <div className="devices-ssh-plan" id="devices-ssh-dry-run">
              {plan.steps.map((s) => (
                <PlanStep key={s.name} step={s} />
              ))}
            </div>
          )}
        </div>
      )}
      {st.devices.map((d) => (
        <SshRow key={d.id} d={d} busy={busy} run={run} />
      ))}
    </div>
  );
}

function PlanStep({ step }: { step: SshPlanStep }) {
  return (
    <div className="devices-ssh-step" data-step={step.name}>
      <p>
        <b>{stepLabel(step.name)}</b> — {step.what}{" "}
        <span className="set-hint">
          {step.changes_remote ? "(changes that computer)" : "(read-only there)"}
        </span>
      </p>
      <pre className="devices-ssh-script">
        {"$ " + step.command}
        {step.script ? "\n" + step.script : ""}
      </pre>
    </div>
  );
}

function SshRow({
  d,
  busy,
  run,
}: {
  d: SshDevice;
  busy: string;
  run: (key: string, fn: () => Promise<unknown>) => Promise<void>;
}) {
  const [confirm, setConfirm] = useState<SshPlanStep | null>(null);
  const [removing, setRemoving] = useState(false);
  const [stopThere, setStopThere] = useState(false);
  const [showOut, setShowOut] = useState(false);
  const act = sshAction(d);
  const base = `${PATH}/${encId(d.id)}`;
  const mine = (k: string) => busy === `${k}:${d.id}`;

  const press = () => {
    if (!act) return;
    if (!act.changesRemote) {
      void run(`step:${d.id}`, () => api(base + "/step", { json: { step: act.step } }));
      return;
    }
    // Show exactly what runs there first (the dry run for this device).
    void run(`plan:${d.id}`, async () => {
      const p = await api<SshPlan>(PATH + "/plan", {
        json: {
          target: d.target,
          ssh_port: d.ssh_port ?? undefined,
          remote_port: d.remote_port,
          start_how: d.assess?.start_how,
        },
      });
      setConfirm(p.steps.find((s) => s.name === act.step) || null);
    });
  };

  const outputs = SSH_STEPS.map((n) => ({ n, s: d.steps[n] })).filter((x) => x.s && x.s.output);

  return (
    <div className="devices-ssh-row" data-ssh-device={d.id}>
      <div className="set-row">
        <span className="set-label">
          {sshTargetLabel(d)}
          {d.device ? ` · ${d.device}` : ""}
        </span>
        <span className="devices-ssh-steps">
          {SSH_STEPS.map((n) => (
            <span key={n} className={`devices-ssh-dot ${d.steps[n]?.state || "pending"}`} title={d.steps[n]?.text || n}>
              {stepLabel(n)}
            </span>
          ))}
        </span>
      </div>
      <p className={sshWarn(d) ? "devices-note warn" : "devices-note"} role={sshWarn(d) ? "alert" : undefined}>
        {sshLine(d)}
      </p>
      {d.fix && (
        <p className="devices-note">
          Run this once in a terminal, then press Check again: <code>{d.fix}</code>
        </p>
      )}
      {outputs.length > 0 && (
        <button type="button" className="btn btn-secondary" onClick={() => setShowOut(!showOut)}>
          {showOut ? "Hide output" : "Show output"}
        </button>
      )}
      {showOut &&
        outputs.map(({ n, s }) => (
          <pre key={n} className="devices-ssh-script" data-output={n}>
            {s.output}
          </pre>
        ))}
      {confirm ? (
        <div className="devices-ssh-confirm" role="dialog" aria-label={`Run on ${d.target}`}>
          <p>This runs on {d.target}:</p>
          <PlanStep step={confirm} />
          <button type="button" className="btn btn-secondary" onClick={() => setConfirm(null)}>
            Cancel
          </button>{" "}
          <button
            type="button"
            className="btn btn-primary"
            disabled={!!busy}
            onClick={() => {
              const step = confirm.name;
              setConfirm(null);
              void run(`step:${d.id}`, () => api(base + "/step", { json: { step, confirm: true } }));
            }}
          >
            Run it on {d.target}
          </button>
        </div>
      ) : (
        <div className="devices-add">
          {act && (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={!!busy}
              data-ssh-action={act.step}
              onClick={press}
            >
              {mine("step") || mine("plan") ? "…" : act.label}
            </button>
          )}{" "}
          {!removing ? (
            <button type="button" className="btn btn-secondary" disabled={!!busy} onClick={() => setRemoving(true)}>
              Remove
            </button>
          ) : (
            <span className="devices-ssh-remove">
              {d.started && (
                <label>
                  <input type="checkbox" checked={stopThere} onChange={(e) => setStopThere(e.target.checked)} /> also
                  stop the MindFlock this started there (it stays installed)
                </label>
              )}{" "}
              <button
                type="button"
                className="btn btn-secondary"
                disabled={!!busy}
                onClick={() =>
                  void run(`remove:${d.id}`, async () => {
                    const r = await api<{ text?: string }>(base + "/remove", {
                      json: { stop_server: stopThere },
                    });
                    if (r?.text) toast(r.text);
                  })
                }
              >
                Stop the forward and unpair
              </button>{" "}
              <button type="button" className="btn btn-secondary" onClick={() => setRemoving(false)}>
                Keep it
              </button>
            </span>
          )}
        </div>
      )}
    </div>
  );
}

/** Settings › Your computers › Add over SSH (a drill-in, SPEC §9.3, T-069). */
export function DevicesSshScreen(p: ScreenProps) {
  return <DevicesSsh active={p.active} />;
}
