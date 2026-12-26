/** Settings → Your devices → Placement (docs/placement.md).
 *
 *  - One card per device: what it can do and how loaded it is now — the
 *    capability report each device publishes: cores, CPU use, memory
 *    available of total ("8 cores · CPU 23% · 9.1 of 16 GB free"; "not
 *    reporting" for a device whose report is missing or stale), GPU and
 *    whether it is on, battery, "you sit here", agents signed in,
 *    credential NAMES, repos checked out, link speed.
 *  - Placement settings for THIS device: Auto for new sessions, moving
 *    running sessions off an overloaded machine (off / ask / on), whether
 *    this is the device you sit at, a label and tags.
 *  - Per-repo rules: pin to a device, "stays on this device", GPU / heavy /
 *    credential hints.
 *  - Moves waiting for a click, and the decision log (where each session
 *    ran and why), with "Move it back" on a finished move.
 *
 * No native prompt/confirm: the desktop app has neither. */

import { useCallback, useEffect, useState } from "react";
import { toast } from "../../../lib/toast";
import { agentName } from "../../../lib/agentNames";
import { useExperiment } from "../../../lib/experiments";
import {
  capsHeadline,
  credChips,
  gpuLine,
  logLine,
  movableLine,
  moveWithAsk,
  peerHeadline,
  placementApi,
  powerLine,
  type CapabilityReport,
  type MoveProposal,
  type PlacementDevices,
  type PlacementLogRow,
  type PlacementSettings,
  type RepoRule,
} from "../../../lib/placement";

function ago(at?: number): string {
  if (!at) return "";
  const s = Math.max(0, Date.now() / 1000 - at);
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  return `${Math.round(s / 3600)} h ago`;
}

function DeviceCard({
  name,
  report,
  self,
  note,
  warn,
  headline,
}: {
  name: string;
  report: CapabilityReport | null;
  self?: boolean;
  note?: string;
  warn?: boolean;
  /** The line under the name; default the report's own (capsHeadline). */
  headline?: string;
}) {
  const r = report;
  const signed = (r?.agents || []).filter((a) => a.signed_in !== false).map((a) => a.name);
  const creds = credChips(r?.creds);
  const power = powerLine(r?.power);
  return (
    <li className={"placement-card" + (self ? " is-self" : "")} data-device={r?.device || name}>
      <div className="devices-row">
        <span className={"devices-dot" + (warn ? "" : " on")} />
        <span className="devices-name">
          <strong>
            {r?.label || name}
            {self ? " (this computer)" : ""}
          </strong>
          <span className="devices-note devices-load">{headline ?? capsHeadline(r)}</span>
          {note && <span className={"devices-note" + (warn ? " warn" : "")}>{note}</span>}
        </span>
      </div>
      {r && (
        <dl className="placement-facts">
          <dt>GPU</dt>
          <dd className={r.gpu?.present && r.gpu?.on === false ? "warn" : ""}>{gpuLine(r.gpu)}</dd>
          {power && (
            <>
              <dt>Power</dt>
              <dd className={r.power?.on_battery ? "warn" : ""}>{power}</dd>
            </>
          )}
          <dt>You</dt>
          <dd>{r.seat?.here ? "sitting here — heavy work goes elsewhere when it can" : "not here"}</dd>
          <dt>Agents</dt>
          <dd>{signed.length ? signed.join(", ") : "none signed in"}</dd>
          {r.accounts?.length > 0 && (
            <>
              <dt>Accounts</dt>
              <dd>{r.accounts.map((a) => a.label || a.id).join(", ")}</dd>
            </>
          )}
          <dt>Credentials</dt>
          <dd>
            {creds.length ? (
              creds.map((c) => (
                <span key={c} className="placement-chip">
                  {c}
                </span>
              ))
            ) : (
              <span className="muted">none found</span>
            )}
          </dd>
          <dt>Repos</dt>
          <dd title={(r.repos || []).map((x) => x.key).join("\n")}>
            {(r.repos || []).length} checked out
            {r.sessions?.total ? ` · ${r.sessions.total} session${r.sessions.total === 1 ? "" : "s"} running` : ""}
          </dd>
          {(r.tags || []).length > 0 && (
            <>
              <dt>Tags</dt>
              <dd>
                {r.tags.map((t) => (
                  <span key={t} className="placement-chip">
                    {t}
                  </span>
                ))}
              </dd>
            </>
          )}
        </dl>
      )}
    </li>
  );
}

const EMPTY_RULE: RepoRule = { pin: "", stays: false, gpu: false, heavy: false, creds: [], prefer: "" };

export function DevicesPlacement() {
  const placementDetails = useExperiment("placement");
  const [devs, setDevs] = useState<PlacementDevices | null>(null);
  const [cfg, setCfg] = useState<PlacementSettings | null>(null);
  const [log, setLog] = useState<PlacementLogRow[]>([]);
  const [props, setProps] = useState<MoveProposal[]>([]);
  const [newKey, setNewKey] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [busy, setBusy] = useState(false);
  // Which agents can move by themselves (their prompt box can be read).
  const [movable, setMovable] = useState<{ by_itself: string[]; by_hand: string[] } | null>(null);
  useEffect(() => {
    placementApi.movableAgents().then(setMovable, () => setMovable(null));
  }, []);
  const movableNote = movableLine(movable, agentName);

  const load = useCallback(async () => {
    try {
      const [d, c, l, p] = await Promise.all([
        placementApi.devices(),
        placementApi.settings(),
        placementApi.log(15).catch(() => ({ rows: [] })),
        placementApi.proposals().catch(() => ({ proposals: [] })),
      ]);
      setDevs(d);
      setCfg(c);
      setTagsText((c.tags || []).join(", "));
      setLog(l.rows || []);
      setProps(p.proposals || []);
    } catch {
      /* an older server: the section stays empty */
    }
  }, []);

  useEffect(() => {
    void load();
    const t = setInterval(() => void load(), 15000);
    return () => clearInterval(t);
  }, [load]);

  const save = async (patch: Record<string, unknown>) => {
    try {
      setCfg(await placementApi.saveSettings(patch));
    } catch (e) {
      toast("Not saved: " + ((e as Error).message || "error"));
    }
  };
  const saveRule = (key: string, rule: RepoRule | null) => void save({ repos: { [key]: rule } });

  const refresh = async () => {
    setBusy(true);
    try {
      setDevs(await placementApi.refresh());
    } finally {
      setBusy(false);
    }
  };

  if (!devs || !cfg) return null;
  const deviceKeys = [devs.self.device, ...devs.peers.map((p) => p.device)];
  const repoChoices = [
    ...new Set([
      ...(devs.self.repos || []).map((r) => r.key),
      ...devs.peers.flatMap((p) => (p.report?.repos || []).map((r) => r.key)),
    ]),
  ].sort();

  return (
    <section className="placement" id="devices-placement">
      <h3 className="set-section-title">Placement — where new work runs</h3>
      <p className="set-hint set-block-hint">
        {devs.active
          ? "Auto is on: a new session goes to the computer that fits it best — the repo is there, the credentials and GPU it needs, the most free CPU and memory, and not the computer you are using when another can take heavy work. The New dialog says where and why."
          : devs.peers.length
            ? "Auto waits for another computer to answer."
            : "Auto starts working once a second computer is connected."}
      </p>

      {/* Each computer's report (what it has, what it runs): Settings ›
          Experimental › Placement details (lib/experiments). */}
      {placementDetails && (
        <>
          <ul className="devices-list placement-cards" id="placement-cards">
            <DeviceCard name={devs.self.host || devs.self.device} report={devs.self} self />
            {devs.peers.map((p) => (
              <DeviceCard
                key={p.device}
                name={p.host || p.device}
                report={p.report}
                headline={peerHeadline(p)}
                warn={p.stale || !p.supported}
                note={
                  !p.supported
                    ? "runs an older MindFlock — update it to share its report"
                    : p.stale
                      ? `not answering${p.offline_since ? " since " + ago(p.offline_since) : ""}`
                      : `link ${p.rtt_ms ?? "?"} ms · report ${ago(p.fetched_at)}`
                }
              />
            ))}
          </ul>
          <div className="devices-actions">
            <button type="button" className="test-btn" id="placement-refresh" disabled={busy} onClick={() => void refresh()}>
              {busy ? "Asking…" : "Ask the computers again"}
            </button>
          </div>
        </>
      )}

      {props.length > 0 && (
        <div className="placement-proposals" id="placement-proposals">
          {props.map((p) => (
            <div key={p.id} className="set-row placement-proposal">
              <span className="set-label">
                Move {p.title} to {p.label || p.device}?
              </span>
              <span className="set-hint">{p.reason}</span>
              <div className="devices-actions">
                <button
                  type="button"
                  className="test-btn"
                  onClick={() =>
                    void moveWithAsk(
                      (ok) => placementApi.accept(p.id, ok),
                      "Moving " + p.title + "…",
                      "Couldn't move it: "
                    ).then(load)
                  }
                >
                  Move it
                </button>
                <button type="button" className="test-btn" onClick={() => void placementApi.dismiss(p.id).then(load)}>
                  Keep it here
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <label className="set-row" id="placement-auto-row">
        <span className="set-label">Auto for new sessions</span>
        <select value={cfg.auto} onChange={(e) => void save({ auto: e.target.value })}>
          <option value="on">On — the New dialog, the phone and started work pick a computer</option>
          <option value="off">Off — new sessions start where you start them</option>
        </select>
      </label>
      <label className="set-row" id="placement-move-row">
        <span className="set-label">When this computer stays overloaded</span>
        <span className="set-hint devices-when">
          A background session nobody has open, between turns, can move to another computer: its branch, its uncommitted
          files and a brief go across; logins never do. You can always move it back.
        </span>
        <select value={cfg.auto_move} onChange={(e) => void save({ auto_move: e.target.value })}>
          <option value="ask">Ask me first (one click)</option>
          <option value="on">Move it, then tell me (with Move it back)</option>
          <option value="off">Never move running sessions</option>
        </select>
        {movableNote && (
          <span className="set-hint" id="placement-movable" title={movableNote.title}>
            {movableNote.text}
          </span>
        )}
      </label>
      <label className="set-row" id="placement-seat-row">
        <span className="set-label">You sit at this computer</span>
        <select value={cfg.seat} onChange={(e) => void save({ seat: e.target.value })}>
          <option value="auto">Work it out (this computer's own window was used lately)</option>
          <option value="yes">Yes — keep heavy work off it when another computer can take it</option>
          <option value="no">No</option>
        </select>
      </label>
      <label className="set-row" id="placement-label-row">
        <span className="set-label">Name and tags</span>
        <span className="set-hint devices-when">
          Tags name what this computer can reach, like vpn:corp — a repo can then ask for it.
        </span>
        <span className="placement-inline">
          <input
            type="text"
            placeholder="Name (e.g. laptop)"
            defaultValue={cfg.label}
            maxLength={40}
            onBlur={(e) => e.target.value !== cfg.label && void save({ label: e.target.value })}
          />
          <input
            type="text"
            placeholder="Tags, comma-separated"
            value={tagsText}
            onChange={(e) => setTagsText(e.target.value)}
            onBlur={() =>
              void save({
                tags: tagsText
                  .split(",")
                  .map((t) => t.trim())
                  .filter(Boolean),
              })
            }
          />
        </span>
      </label>

      <div className="set-row placement-rules" id="placement-rules">
        <span className="set-label">Per-repo rules</span>
        <span className="set-hint devices-when">
          Pin a repo to a computer, keep its data on this one, or say what its work needs.
        </span>
        <table className="placement-rule-table">
          <tbody>
            {Object.entries(cfg.repos || {}).map(([key, rule]) => (
              <tr key={key} data-repo={key}>
                <td className="placement-rule-key">{key}</td>
                <td>
                  <select value={rule.pin} onChange={(e) => saveRule(key, { ...rule, pin: e.target.value })}>
                    <option value="">Runs anywhere</option>
                    <option value="here">Pinned here</option>
                    {deviceKeys
                      .filter((k) => k && k !== devs.self.device)
                      .map((k) => (
                        <option key={k} value={k}>
                          Pinned to {k}
                        </option>
                      ))}
                  </select>
                </td>
                <td>
                  <label>
                    <input type="checkbox" checked={rule.stays} onChange={(e) => saveRule(key, { ...rule, stays: e.target.checked })} />{" "}
                    data stays here
                  </label>
                </td>
                <td>
                  <label>
                    <input type="checkbox" checked={rule.gpu} onChange={(e) => saveRule(key, { ...rule, gpu: e.target.checked })} /> GPU
                  </label>
                </td>
                <td>
                  <label>
                    <input type="checkbox" checked={rule.heavy} onChange={(e) => saveRule(key, { ...rule, heavy: e.target.checked })} />{" "}
                    heavy
                  </label>
                </td>
                <td>
                  <input
                    type="text"
                    placeholder="needs: aws:prod, vpn:corp"
                    defaultValue={(rule.creds || []).join(", ")}
                    onBlur={(e) =>
                      saveRule(key, {
                        ...rule,
                        creds: e.target.value
                          .split(",")
                          .map((x) => x.trim())
                          .filter(Boolean),
                      })
                    }
                  />
                </td>
                <td>
                  <button type="button" className="test-btn" onClick={() => saveRule(key, null)}>
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <span className="placement-inline">
          <select value={newKey} onChange={(e) => setNewKey(e.target.value)} id="placement-new-rule">
            <option value="">Add a rule for…</option>
            {repoChoices
              .filter((k) => !(k in (cfg.repos || {})))
              .map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
          </select>
          <button
            type="button"
            className="test-btn"
            disabled={!newKey}
            onClick={() => {
              saveRule(newKey, { ...EMPTY_RULE, stays: true });
              setNewKey("");
            }}
          >
            Add
          </button>
        </span>
      </div>

      <div className="set-row placement-log" id="placement-log">
        <span className="set-label">Where sessions ran, and why</span>
        {log.length === 0 ? (
          <span className="set-hint">No decisions yet.</span>
        ) : (
          <ul className="placement-log-list">
            {log.map((r, i) => (
              <li key={i} data-kind={r.kind}>
                <span className="muted">{ago(r.at)}</span> {logLine(r)}
                {r.kind === "move.done" && typeof r.id === "string" && (
                  <button
                    type="button"
                    className="test-btn placement-undo"
                    onClick={() =>
                      void moveWithAsk(
                        (ok) => placementApi.undo(String(r.id), ok),
                        "Moving it back…",
                        "Couldn't move it back: "
                      ).then(load)
                    }
                  >
                    Move it back
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
