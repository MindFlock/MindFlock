/** Settings → Your computers (screen key "devices"): the computers one person
 * owns.
 *
 * A computer joins by holding the fleet key, and only members talk to each
 * other for settings sync, sign-in and ticket claims — a MindFlock that is
 * merely on the same tailnet gets nothing. So this screen is where a second
 * computer becomes one of yours, three ways:
 *  - a code made here and typed there (Add a computer, on the roster card's
 *    head: the one dialog with one code, devices/AddComputer),
 *  - the other computer asks and this one approves, after both screens show
 *    the same 6-digit code ("Ask to join" there, "Approve" here),
 *  - one click for a computer this one already holds a pasted access token
 *    for.
 *
 * Settings' cards and rows (T-061), in SPEC §9.3's order (T-069): the alerts
 * that need an answer; **This computer** (`#devices-this-device`: where it
 * listens, Reachable from your other computers — the one Tailscale-mode
 * switch, Tailscale mode + the access gate in one save — and which computer
 * auto-starts work); **Your other computers** (`#devices-roster`, the
 * roster, requests to join, Add a computer); **Join another computer**; the
 * "When this computer runs short" slot (`#devices-runs-short`, T-110 fills
 * it); the older ways to trust a machine (DevicesAdvanced.tsx) and the
 * person card. The plumbing is drill-ins, each its own page: **Settings
 * sync** (`DevicesSync`), **Reach from anywhere** (DevicesAnywhere.tsx's
 * `DevicesReach`: Tailscale, the far-away switch, the shared phone link),
 * **Add over SSH** (DevicesSsh.tsx) and **Update rollout**
 * (`DevicesRollout`). Each trust control is drawn once, in this section and
 * nowhere else (settingsScreens.test.ts pins that); Security keeps only the
 * access token and the gate.
 *
 * Reachability comes first: a computer the others can't reach (bound to
 * 127.0.0.1) can still make a code nobody can use and still join, then sit
 * "offline" on every other screen — so This computer says where it listens,
 * and the reachable switch fixes it wherever it matters: before a code is
 * made, after a join, and in "Match my other computers". When no other
 * MindFlock shows, each tailnet computer says why (refused, timed out,
 * asleep …) instead of one sentence for all.
 *
 * Everything is /api/fleet* and /api/settings/sync*. Polls every 3 s while
 * open and refetches on device.* / settings.synced / settings.sync_paused
 * events. No native prompt/confirm anywhere: the desktop app has neither
 * (ui/Confirm). */

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../../api/client";
import type { FleetJoin, FleetStatus, SyncStatus } from "../../../api/types";
import { copyText } from "../../../lib/clipboard";
import { useDevices } from "../../../state/queries";
import { PAIRED_NOTE, pairedLine, pairedOnly } from "./devicesLinked";
import { openAddComputer, useAddComputerOpen } from "../../devices/AddComputer";
import { toast } from "../../../lib/toast";
import {
  ROTATE_TOKENS_LABEL,
  SYNC_RESUME,
  FAR_SUMMARY,
  MAKE_REACHABLE_TEXT,
  addPairedNote,
  admitLine,
  admitToast,
  automationLine,
  candidateBlocker,
  candidateNote,
  fmtCountdown,
  formatCode,
  joinLine,
  joinSettingsNote,
  joinableCandidates,
  joinedToast,
  keyConflicts,
  leftLines,
  liveInvite,
  matchText,
  memberStatus,
  memberUpdateChips,
  pasteJoinBody,
  phoneLinkLine,
  pinChoices,
  plausibleCode,
  readmittedLines,
  removalLines,
  removeConfirmText,
  removedToast,
  requestNote,
  routeCode,
  rolloutLine,
  rolloutRowText,
  syncDeviceLine,
  thisDeviceLine,
  syncLabel,
  unpinReplaces,
  updateAllLine,
} from "../../../lib/fleet";
import { useNow } from "../../../lib/useNow";
import { DEVICES_FOCUS_EVENT, joinPeerInvite, takePendingDevicesFocus } from "../../../lib/deviceActions";
import type { DevicesFocus } from "../../../lib/deviceActions";
import { GATE_ON_NOTE, turnGateOn } from "../../../lib/gateOn";
import { fetchSettingsDoc, refreshConfig } from "../../../state/queries";
import { useSettings } from "../useSettings";
import { Confirm } from "../../ui/Confirm";
import { useMakeReachable } from "../useMakeReachable";
import { useServerRestart } from "../useServerRestart";
import type { MakeReachableResult } from "../useMakeReachable";
import type { ScreenProps } from "../SettingsDialog";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Picker } from "../../ui/Picker";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import PersonCard from "./PersonCard";
import { DevicesAdvanced } from "./DevicesAdvanced";
import { DevicesFarInvite } from "./DevicesFarInvite";
import { DevicesPairAlerts } from "./DevicesPairAlerts";
import { DevicesPlacement } from "./DevicesPlacement";
import { MemoryLow } from "./MemoryLow";
import {
  FAR_CONFIRM_TITLE,
  FAR_REACHABLE_HINT,
  FAR_REACHABLE_LABEL,
  farConfirmBody,
  farConfirmLabel,
  type FarJoinConfirm,
} from "../../../lib/devicesAnywhere";
import { NewComputerLine, ReadinessLine, SyncedAgentInstall, useFleetReadiness } from "./DeviceReadiness";
import "./devices.css";

const POLL_MS = 3000;
const JOIN_POLL_MS = 2000;

function errText(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

export function Devices(p: ScreenProps) {
  const [st, setSt] = useState<FleetStatus | null>(null);
  /** Every computer the app treats as yours (the bottom bar's list). */
  const devices = useDevices();
  const [sync, setSync] = useState<SyncStatus | null>(null);
  const [loadErr, setLoadErr] = useState("");
  /** Which action is in flight ("" = none) — one at a time, so a slow join
   * can't be double-clicked into two. */
  const [busy, setBusy] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [codeFor, setCodeFor] = useState<string | null>(null);
  /** The candidate whose "Add to my devices" is waiting on its confirm. */
  const [addFor, setAddFor] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [pasted, setPasted] = useState("");
  /** A pasted long code (a computer not on this network): also turn on
   * "Reach my devices from anywhere" here — ticked by default. */
  const [farReach, setFarReach] = useState(true);
  /** A pasted long code waiting on its confirm (the server's 409: nothing
   * was sent yet) — what the code's maker gets, the safety number, the
   * group this computer would leave. */
  const [farAsk, setFarAsk] = useState<{ code: string; info: FarJoinConfirm } | null>(null);
  /** Remove's "also replace every device's access token" — on by default. */
  const [rotateTokens, setRotateTokens] = useState(true);
  /** Make reachable's confirm is open (the This-device row, Add a device,
   * or the joined toast's click). */
  const [reachAsk, setReachAsk] = useState(false);
  /** "Match my other devices": its confirm, and the shared-link checklist
   * steps still failing after it ran. */
  const [matchAsk, setMatchAsk] = useState(false);
  const [matchLeft, setMatchLeft] = useState<{ id: string; title: string; reason: string }[]>([]);
  /** A candidate the sidebar's "Add to my devices…" pointed at. */
  const [focusDevice, setFocusDevice] = useState("");
  const pasteRef = useRef<HTMLInputElement | null>(null);
  const thisRef = useRef<HTMLDivElement | null>(null);
  /** The newest released version ("" until known / GitHub unreachable) —
   * what "Update all my devices" offers. */
  const [latest, setLatest] = useState("");

  const loadFleet = useCallback(async () => {
    try {
      setSt(await api<FleetStatus>("/api/fleet"));
      setLoadErr("");
    } catch (e) {
      setLoadErr(errText(e));
    }
  }, []);
  const loadSync = useCallback(async () => {
    try {
      setSync(await api<SyncStatus>("/api/settings/sync"));
    } catch {
      setSync(null);
    }
  }, []);
  const loadAll = useCallback(() => {
    void loadFleet();
    void loadSync();
  }, [loadFleet, loadSync]);
  const reach = useMakeReachable(loadAll);
  // The Tailscale-mode switch reads the saved choice (general.serve_mode);
  // whether it is live is st.self_reachable. Off goes through its own
  // save + restart wait, so it needs a restart handle of its own.
  const settings = useSettings();
  const serveMode = String(settings.get("general", "serve_mode") ?? "");
  const tailscaleMode = serveMode === "tailscale";
  const srv = useServerRestart();
  const [modeBusy, setModeBusy] = useState(false);
  /** Bumped when something here changed the shared phone link, so its
   * card refetches. */
  const [, setLinkRev] = useState(0);

  // Opened aimed at something (lib/deviceActions): a candidate's row, or a
  // code for the paste box.
  useEffect(() => {
    const apply = (f: DevicesFocus | null) => {
      if (!f) return;
      if (f.device) setFocusDevice(f.device);
      if (f.paste) setPasted(f.paste);
      if (f.paste || f.focusPaste) setTimeout(() => pasteRef.current?.focus(), 0);
    };
    apply(takePendingDevicesFocus());
    const on = (e: Event) => {
      takePendingDevicesFocus();
      apply((e as CustomEvent<DevicesFocus | null>).detail || null);
    };
    document.addEventListener(DEVICES_FOCUS_EVENT, on);
    return () => document.removeEventListener(DEVICES_FOCUS_EVENT, on);
  }, []);
  // Scroll to it once, when its row first exists (not on every poll).
  const scrolledTo = useRef("");
  useEffect(() => {
    if (!focusDevice || !st || scrolledTo.current === focusDevice) return;
    const key = CSS.escape(focusDevice);
    const el = document.querySelector('[data-member="' + key + '"], [data-candidate="' + key + '"]');
    if (!el) return;
    scrolledTo.current = focusDevice;
    el.scrollIntoView({ block: "center" });
  }, [focusDevice, st]);

  // Poll while the screen is open (it is only mounted while active); the
  // sync status is the slower half, so it rides every other tick.
  useEffect(() => {
    if (!p.active) return;
    loadAll();
    let tick = 0;
    const t = setInterval(() => {
      if (document.hidden) return;
      tick++;
      void loadFleet();
      if (tick % 2 === 0) void loadSync();
    }, POLL_MS);
    return () => clearInterval(t);
  }, [p.active, loadAll, loadFleet, loadSync]);

  // The newest release, once per visit (the server caches it 15 minutes).
  useEffect(() => {
    if (!p.active) return;
    api<{ latest?: string }>("/api/update/check")
      .then((c) => setLatest(String(c?.latest || "")))
      .catch(() => {});
  }, [p.active]);

  // A request arriving, a device joining or leaving, or a sync pass that
  // adopted something: refetch now instead of on the next tick.
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    const offs = [
      "device.join_requested",
      "device.joined",
      "device.removed",
      "settings.synced",
      "settings.sync_paused",
    ].map(
      (name) => ev.subscribe(name, () => loadAll())
    );
    return () => offs.forEach((off) => off());
  }, [loadAll]);

  // The invite countdown: ticks each second while a code is live. (The clock
  // is read at render, so the render after "Add a device" is current too.)
  const now = useNow(liveInvite(st) ? 1000 : false) / 1000;
  const invite = liveInvite(st, now);
  // A code the Add a computer dialog shows is drawn there, not twice.
  const addOpen = useAddComputerOpen();

  // This device's own join attempt: follow it faster than the screen poll
  // while it waits on the other computer, and say how it ended.
  const joinState = st?.join?.state || "idle";
  const lastJoin = useRef<FleetJoin | null>(null);
  useEffect(() => {
    if (joinState !== "waiting" && joinState !== "joining" && joinState !== "finishing") return;
    const t = setInterval(async () => {
      if (document.hidden) return; // the screen poll catches up when shown
      try {
        const j = await api<FleetJoin>("/api/fleet/request");
        setSt((prev) => (prev ? { ...prev, join: j } : prev));
      } catch {
        /* the screen poll still runs */
      }
    }, JOIN_POLL_MS);
    return () => clearInterval(t);
  }, [joinState]);
  useEffect(() => {
    const j = st?.join || null;
    const was = lastJoin.current?.state;
    lastJoin.current = j;
    if (!j || !was || was === j.state) return;
    if (j.state === "joined") {
      // A local-only joiner is a member the others can't reach: the toast
      // says so, and its click opens Make reachable's confirm right here.
      const t = joinedToast(j);
      toast(
        t.text,
        t.offerReach
          ? {
              duration: 12000,
              onClick: () => {
                setReachAsk(true);
                thisRef.current?.scrollIntoView({ block: "center" });
              },
            }
          : { duration: 6000 }
      );
      // The joined device's settings were just adopted here.
      void fetchSettingsDoc().catch(() => {});
      void refreshConfig();
      void loadAll();
    } else if (j.state === "denied" || j.state === "expired") toast(joinLine(j), { error: true });
  }, [st?.join, loadAll]);

  // Each member's own "ready to work?" summary (read-only; fixes run there).
  const readiness = useFleetReadiness(!!p.active && !!st?.in_fleet, (st?.members || []).map((m) => m.key));

  /** Run one action: busy while it runs, its error as a toast, then refetch. */
  const run = async (key: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(key);
    try {
      await fn();
      if (ok) toast(ok);
    } catch (e) {
      toast(errText(e));
    } finally {
      setBusy("");
      loadAll();
    }
  };

  if (!st) {
    return (
      <>
        <p className="set-hint">{loadErr ? "Couldn't load your computers: " + loadErr : "Loading…"}</p>
      </>
    );
  }

  const self = st.members.find((m) => m.self);
  const selfHost = st.self.host || st.self.key;
  const selfVersion = self?.version || "";
  const selfCommit = self?.commit || "";
  // A finished rollout stays on screen for a day, then only its effect does.
  const rollout =
    st.update &&
    (st.update.state === "running" ||
      (st.update.state !== "idle" && now - (st.update.finished_at || 0) < 86400))
      ? st.update
      : null;
  const rolloutRunning = rollout?.state === "running";
  const others = st.members.filter((m) => !m.self);
  // Yours, but paired rather than on the roster: listed too, never "None yet".
  const paired = pairedOnly(devices.data, st.members.map((m) => m.key));
  // A member whose hello lags the group still comes back as a candidate:
  // it is already yours, so it gets no join buttons.
  const candidates = joinableCandidates(st.candidates);
  const conflicts = keyConflicts(st.members);
  const removals = removalLines(st);
  const lefts = leftLines(st);
  const readmitted = readmittedLines(st);
  const join = st.join;
  const joinBusy = join && (join.state === "waiting" || join.state === "joining" || join.state === "finishing");

  const askToJoin = (device: string) =>
    run("ask:" + device, () => api("/api/fleet/request", { json: { device } }));
  const cancelJoin = () =>
    run("cancel-join", () => api("/api/fleet/request", { method: "DELETE" }));
  /** The confirm's go-ahead: the same code, now confirmed (and, when this
   * computer is in another group, leaving it — the confirm said so). */
  const joinFarConfirmed = () => {
    const ask = farAsk;
    if (!ask) return;
    return run("paste", async () => {
      const j = await api<FleetJoin>("/api/devices/anywhere/join", {
        json: { code: ask.code, reachable: farReach, confirm: true, leave_group: !!ask.info.other_group },
      });
      setFarAsk(null);
      setSt((prev) => (prev ? { ...prev, join: j } : prev));
      setPasted("");
    });
  };
  const joinWithCode = (device: string) =>
    run(
      "code:" + device,
      async () => {
        await api("/api/fleet/join", { json: { device, code: formatCode(code) } });
        setCode("");
        setCodeFor(null);
      }
    );
  const joinWithText = () => {
    // ONE paste box for every code: someone's peer-link invite (mfp1:/mfp2:)
    // is joined as a link to that person, not sent here.
    if (routeCode(pasted).kind === "peer") {
      const code = routeCode(pasted).code;
      setPasted("");
      return void joinPeerInvite(code);
    }
    // A long code: the other computer isn't on this network — joined
    // through its private tunnel (docs/devices-anywhere.md §7).
    if (routeCode(pasted).kind === "anywhere") {
      const code = routeCode(pasted).code;
      return run("paste", async () => {
        try {
          // Without `confirm` the server only answers what to ask (409).
          await api<FleetJoin>("/api/devices/anywhere/join", { json: { code, reachable: farReach } });
        } catch (e) {
          const body = e instanceof ApiError ? (e.body as FarJoinConfirm | null) : null;
          if (body?.needs_confirm) {
            setFarAsk({ code, info: body });
            return;
          }
          throw e;
        }
      });
    }
    // A bare code names no device: send it to the one it can be for, or ask.
    const { body, error } = pasteJoinBody(pasted, candidates, codeFor || focusDevice || null);
    if (!body) {
      if (error) toast(error);
      return;
    }
    return run("paste", async () => {
      await api("/api/fleet/join", { json: body });
      setPasted("");
    });
  };
  // One device runs PR review and issue handling, named by the synced
  // `github.automation_device`: "Run here" moves them to this device (every
  // device follows within seconds). There is no "off here": moving them is
  // done from the device that should take them.
  const runHere = () =>
    run(
      "run-here",
      () => api("/api/settings", { json: { github: { automation_device: st.self.key } } }),
      "PR review and issue handling run on this computer now"
    );
  const auto = st.in_fleet ? automationLine(st.members) : null;
  const local = st.self_reachable === false;
  const here = thisDeviceLine(st);
  const unreachable = (st.admitted || []).filter((a) => a.state === "unreachable_joiner");
  const finishing = (st.admitted || []).filter((a) => a.state === "finishing");
  const match = matchText(st.match);
  const phone = phoneLinkLine(st.phone_link);
  const peers = st.tailnet_peers || [];
  const makeReachable = () =>
    void (async () => {
      try {
        await reach.apply({ reach: true });
        setReachAsk(false);
        void settings.reload();
      } catch (e) {
        toast(errText(e));
      }
    })();
  // The switch's off half: back to listening on this computer only. The
  // server restarts by itself when the bind changes (`restarting: true`);
  // otherwise the saved choice waits for "Restart server to apply".
  const makeLocalOnly = async () => {
    setModeBusy(true);
    let restarting = false;
    try {
      const res = await api<{ restarting?: boolean }>("/api/settings", { json: { general: { serve_mode: "local" } } });
      restarting = !!res?.restarting;
    } catch (e) {
      toast(errText(e));
    }
    setModeBusy(false);
    void settings.reload();
    if (restarting) srv.restart({ alreadyRequested: true, onBack: loadAll });
    else loadAll();
  };
  // Saved choice not live yet (an explicit choice only — "" never nags).
  const modePending = !!serveMode && tailscaleMode === local;
  const reachConfirm = reachAsk && (
    <Confirm
      id="devices-reach-confirm"
      title="Make this computer reachable?"
      body={MAKE_REACHABLE_TEXT}
      verb={reach.busy ? (reach.restarting ? "Restarting…" : "Saving…") : "Make reachable"}
      busy={reach.busy}
      onConfirm={makeReachable}
      onCancel={() => setReachAsk(false)}
    />
  );

  /** One member of your computers: its name with its badges, its state in
   * words, its readiness, and Remove (Leave for this one) with its confirm. */
  const member = (m: (typeof st.members)[number]) => {
    const status = memberStatus(m, selfVersion, selfCommit);
    const chips = memberUpdateChips(m, latest);
    const warn = !m.self && (!!m.error || (m.reachable && !!selfVersion && !!m.version && m.version !== selfVersion));
    return (
      <div key={m.key} data-member={m.key} className={"devices-member" + (m.self ? " is-self" : "")}>
        <Row
          label={
            <span className="devices-name-line">
              <span className={"devices-dot" + (m.self || m.reachable ? " on" : "")} aria-hidden="true" />
              <strong>{m.host || m.key}</strong>
            </span>
          }
          help={status}
          chips={[
            ...(m.self ? ["This one"] : []),
            ...(m.automation
              ? [
                  <span key="auto" className="devices-badge" data-automation={m.key} title="This computer runs PR review and issue handling for your repos">
                    runs PR review &amp; issues
                  </span>,
                ]
              : []),
            ...chips.map((c) => (
              <span key={c.text} className={"devices-badge" + (c.warn ? " warn" : "")} data-update-chip={m.key}>
                {c.text}
              </span>
            )),
          ]}
          className={warn ? "devices-row-warn" : undefined}
        >
          <Button
            size="sm"
            variant="quiet"
            data-remove={m.key}
            disabled={!!busy || confirm === m.key}
            onClick={() => {
              setConfirm(m.key);
              setRotateTokens(true);
            }}
          >
            {m.self ? "Leave" : "Remove"}
          </Button>
        </Row>
        <ReadinessLine r={readiness[m.key]} self={m.self} />
        {confirm === m.key &&
          (m.self ? (
            <Confirm
              id="devices-leave-confirm"
              title="Leave your computers?"
              body={
                "This computer stops sharing settings, sign-in and ticket claims with the " +
                "others, and settings sync turns off here. Its own settings stay as they are."
              }
              verb={busy === "leave" ? "Leaving…" : "Leave"}
              busy={busy === "leave"}
              onConfirm={() =>
                void run(
                  "leave",
                  async () => {
                    await api("/api/fleet/leave", { method: "POST" });
                    setConfirm(null);
                  },
                  "This computer left your computers"
                )
              }
              onCancel={() => setConfirm(null)}
              destructive
            />
          ) : (
            <Confirm
              id="devices-remove-confirm"
              title={"Remove " + (m.host || m.key) + "?"}
              body={
                <>
                  {removeConfirmText(m.host || m.key)}
                  <label className="devices-check" id="devices-remove-rotate">
                    <input
                      type="checkbox"
                      checked={rotateTokens}
                      disabled={busy === "remove:" + m.key}
                      onChange={(e) => setRotateTokens(e.target.checked)}
                    />
                    <span>{ROTATE_TOKENS_LABEL}</span>
                  </label>
                  {!rotateTokens && (
                    <span className="devices-note warn devices-check-warn">
                      Without it, any access token {m.host || m.key} already holds keeps
                      working on your other computers.
                    </span>
                  )}
                </>
              }
              verb={busy === "remove:" + m.key ? "Removing…" : "Remove"}
              busy={busy === "remove:" + m.key}
              onConfirm={() => {
                const rotate = rotateTokens;
                void run("remove:" + m.key, async () => {
                  const r = await api<{
                    rekeyed?: string[];
                    missed?: string[];
                    rotated?: string[];
                    rotate_failed?: string[];
                  }>("/api/fleet/members/" + encodeURIComponent(m.key) + "/remove", {
                    json: { rotate_tokens: rotate },
                  });
                  setConfirm(null);
                  toast(removedToast(m.host || m.key, r, rotate), { duration: 12000 });
                });
              }}
              onCancel={() => setConfirm(null)}
              destructive
            />
          ))}
      </div>
    );
  };

  return (
    <>
      {/* What needs an answer first: only while it is so. */}
      {sync?.paused && (
        <div className="devices-warn" id="devices-sync-paused" role="alert">
          <p>{sync.paused}. Nothing syncs until you choose, in Settings sync below.</p>
          <div className="devices-actions">
            <Button size="sm" onClick={() => p.gotoScreen("devicesync")}>
              Open Settings sync
            </Button>
          </div>
        </div>
      )}
      {unreachable.length > 0 && (
        <div className="devices-warn" id="devices-unreachable-joiners" role="alert">
          {unreachable.map((a) => (
            <p key={a.device} data-unreachable={a.device}>
              {admitLine(a)}
            </p>
          ))}
        </div>
      )}
      {/* A code used without the join finishing (Change key), and a device
          pairing through the tunnel right now. */}
      <DevicesPairAlerts pairing={st.pairing} reload={loadAll} />
      {finishing.length > 0 && (
        <div className="devices-note" id="devices-finishing-joiners" role="status">
          {finishing.map((a) => (
            <p key={a.device} data-finishing={a.device}>
              {admitLine(a)}
            </p>
          ))}
        </div>
      )}
      {/* 1. What needs fixing first. */}
      {st.gate_warning && (
        <div className="devices-warn" id="devices-gate-warning" role="alert">
          <p>
            This computer's access gate is off and it's reachable on your tailnet — anyone there can
            control it, and through it your other computers. With the gate on, your other computers
            keep working (they use your computers' key); a phone signs in again with the QR in Your phone.
          </p>
          <div className="devices-actions">
            <button
              type="button"
              className="btn btn-secondary"
              id="devices-gate-on"
              disabled={!!busy}
              onClick={() => void run("gate-on", () => turnGateOn(), GATE_ON_NOTE)}
            >
              {busy === "gate-on" ? "Turning on…" : "Turn the gate on"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => p.gotoScreen("security")}>
              Open Security
            </button>
          </div>
        </div>
      )}
      {st.stale_key && (
        <div className="devices-warn" id="devices-stale-key" role="alert">
          <p>
            {conflicts.length
              ? "This computer and " +
                conflicts.map((m) => m.host || m.key).join(" and ") +
                " hold different keys for your computers — they were set up apart. Rejoin this one from " +
                (conflicts.length > 1 ? "one of them" : "it") +
                " to make them one group again."
              : "This computer was removed or its key changed while it was offline. Ask to rejoin."}
          </p>
          <div className="devices-actions">
            {/* In a key conflict, rejoin the group that kept its key — the
                device(s) holding the other one; otherwise any that's up. */}
            {(conflicts.length ? conflicts : others)
              .filter((m) => m.reachable)
              .map((m) => (
                <button
                  key={m.key}
                  type="button"
                  className="btn btn-secondary"
                  data-rejoin={m.key}
                  disabled={!!busy || !!joinBusy}
                  onClick={() => void askToJoin(m.key)}
                >
                  Ask {m.host || m.key} to rejoin
                </button>
              ))}
          </div>
        </div>
      )}

      {!st.stale_key && conflicts.length > 0 && (
        <div className="devices-warn" id="devices-key-conflict" role="alert">
          <p>
            {conflicts.map((m) => m.host || m.key).join(" and ")}{" "}
            {conflicts.length > 1 ? "have" : "has"} a different key for your computers — the two
            halves were set up apart. Rejoin one from the other: on{" "}
            {conflicts.length > 1 ? "each of them" : conflicts[0].host || conflicts[0].key}, use
            "Ask {selfHost} to rejoin" in Settings → Your computers.
          </p>
        </div>
      )}
      {removals.length > 0 && (
        <div className="devices-warn" id="devices-removals" role="alert">
          {removals.map((r) => (
            <p key={r.key} data-removed={r.key}>
              {r.text}
            </p>
          ))}
          <p className="devices-note">
            Your computers all hold the same key, so any of them can remove another. If you didn't
            make this removal, someone else may be using that computer — taking it off your tailnet
            (Tailscale admin console) cuts it off everywhere at once.
          </p>
        </div>
      )}
      {readmitted.length > 0 && (
        <div className="devices-warn" id="devices-readmitted" role="alert">
          {readmitted.map((r) => (
            <div className="devices-row" key={r.key} data-readmitted={r.key}>
              <p>{r.text}</p>
              <button
                type="button"
                className="btn btn-secondary"
                data-allow={r.key}
                disabled={!!busy}
                onClick={() =>
                  void run(
                    "allow:" + r.key,
                    () => api("/api/fleet/members/" + encodeURIComponent(r.key) + "/allow", { method: "POST" }),
                    r.host + " is one of your computers here again"
                  )
                }
              >
                {busy === "allow:" + r.key ? "Allowing…" : "Allow it here"}
              </button>
            </div>
          ))}
        </div>
      )}
      {lefts.length > 0 && (
        <div className="devices-left" id="devices-left">
          {lefts.map((r) => (
            <p key={r.key} className="set-hint" data-left={r.key}>
              {r.text}
            </p>
          ))}
        </div>
      )}

      {/* 1. This computer: its name, where it listens, and the ONE
          Tailscale-mode switch ("Make reachable") — the fix when the others
          can't reach it. The Tailscale plumbing itself is the Reach from
          anywhere drill-in (SPEC §9.3). */}
      <div ref={thisRef} className={local ? "devices-warn-wrap" : undefined} role={local ? "alert" : undefined}>
        <Card
          id="devices-this-device"
          title="This computer"
          sub={local && st.in_fleet ? "Your other computers can't reach this one" : undefined}
        >
          {self ? (
            member(self)
          ) : (
            <Row
              id="devices-this-row"
              label={
                <span className="devices-name-line">
                  <span className="devices-dot on" aria-hidden="true" />
                  <strong>{selfHost}</strong>
                </span>
              }
              help={here || undefined}
              chips={["This one"]}
            />
          )}
          {self && here ? <p className="devices-note devices-card-note" id="devices-this-where">{here}</p> : null}
          <Row
            setting="general.serve_mode"
            id="devices-reachable-row"
            label="Reachable from your other computers"
            help="On: your phone and other computers can open it. Off: only this computer"
          >
            <span
              data-control="tailscale-mode"
              data-group="general"
              data-field="serve_mode"
              title="Listen on this computer's Tailscale addresses too (with the access gate on), so your other computers and your phone can reach it. Where Tailscale's addresses can't be bound (userspace networking, WSL) it listens on every interface instead, and the line above says so"
            >
              <Switch
                id="devices-make-reachable"
                checked={tailscaleMode}
                disabled={modeBusy || reach.busy}
                onChange={(on) => (on ? setReachAsk(true) : void makeLocalOnly())}
              />
            </span>
          </Row>
          {reachConfirm}
          {modePending && (
            <Row id="devices-restart-row" label="Restart to apply" help="The saved choice takes effect once MindFlock restarts">
              <Button size="sm" className="devices-restart" id="devices-restart-apply" disabled={srv.restarting} onClick={() => srv.restart({ onBack: loadAll })}>
                {srv.restarting ? "Restarting…" : "Restart server to apply"}
              </Button>
            </Row>
          )}
          {(reach.timedOut || srv.timedOut) && (
            <p className="devices-note warn devices-card-note">MindFlock hasn't come back yet — reload in a moment.</p>
          )}
          {auto && (
            <Row id="devices-run-here" label="Which computer auto-starts work" help={auto.text} className={auto.runner ? undefined : "devices-row-warn"}>
              <span id="devices-run-here-hint" data-runs-here={auto.here ? "1" : "0"} hidden />
              {auto.canMove && (
                <Button size="sm" id="devices-run-here-btn" disabled={!!busy} onClick={() => void runHere()}>
                  {busy === "run-here" ? "Moving…" : "Run here"}
                </Button>
              )}
            </Row>
          )}
        </Card>
      </div>

      {/* 2. Your other computers: the roster, someone asking to join, and
          Add a computer on the card's head (the one dialog with one code,
          devices/AddComputer). */}
      <Card
        id="devices-roster"
        title="Your other computers"
        action={
          !invite && !(local && !invite) ? (
            <Button
              size="sm"
              icon="plus"
              id="devices-invite-new"
              disabled={!!busy}
              onClick={openAddComputer}
            >
              Add a computer
            </Button>
          ) : undefined
        }
        more={{
          summary: FAR_SUMMARY,
          children: <DevicesFarInvite active={!!p.active} disabled={!!busy} />,
        }}
      >
        {others.length ? <div id="devices-members">{others.map(member)}</div> : null}
        {paired.length ? (
          <>
            <div id="devices-paired">
              {paired.map((d) => (
                <div key={d.device} data-paired={d.device} className="devices-member">
                  <Row
                    label={
                      <span className="devices-name-line">
                        <span className={"devices-dot" + (d.connected ? " on" : "")} aria-hidden="true" />
                        <strong>{d.host || d.device}</strong>
                      </span>
                    }
                    help={pairedLine(d)}
                  />
                </div>
              ))}
            </div>
            {/* A direct child of the card: it takes the rows' inset. */}
            <p className="devices-note devices-card-note" id="devices-paired-note">
              {PAIRED_NOTE}
            </p>
          </>
        ) : null}
        {!others.length && !paired.length && (
          <Row
            id="devices-intro"
            label="None yet"
            help="Add one and sessions can move there when this computer runs short"
          />
        )}
        {st.requests.length > 0 && (
          <div className="devices-requests" id="devices-requests">
            {st.requests.map((r) => (
              <div className="devices-request" key={r.id} data-request={r.id}>
                <div className="devices-row">
                  <span className="devices-name">
                    <span>
                      <strong>{r.host || r.device}</strong> wants to join your computers
                    </span>
                    <span className="devices-pin" aria-label={"code " + r.code}>
                      {r.code}
                    </span>
                    <span className="devices-note">{requestNote(r)}</span>
                  </span>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    data-approve={r.id}
                    disabled={!!busy}
                    onClick={() =>
                      void run("approve:" + r.id, async () => {
                        // One waiting on another member: the answer goes
                        // there, with the code this screen showed.
                        const res = await api<{ sync_error?: string }>(
                          "/api/fleet/requests/" + encodeURIComponent(r.id) + "/approve",
                          { json: { via: r.via || "", code: r.code } }
                        );
                        toast(
                          admitToast(r.host || r.device, (r.host || r.device) + " is joining your computers", res?.sync_error),
                          res?.sync_error ? { duration: 8000 } : undefined
                        );
                      })
                    }
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    data-deny={r.id}
                    disabled={!!busy}
                    onClick={() =>
                      void run("deny:" + r.id, () =>
                        api("/api/fleet/requests/" + encodeURIComponent(r.id) + "/deny", {
                          json: { via: r.via || "" },
                        })
                      )
                    }
                  >
                    Deny
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {local && !invite ? (
          <div className="devices-warn" id="devices-invite-blocked">
            <p>
              Another computer can't use a code made here yet: MindFlock here answers only this
              computer. Make it reachable first, then add the computer. For a computer without
              Tailscale, open “{FAR_SUMMARY}” below.
            </p>
            {!reachAsk && (
              <button
                type="button"
                className="btn btn-primary"
                disabled={reach.busy}
                onClick={() => {
                  setReachAsk(true);
                  thisRef.current?.scrollIntoView({ block: "center" });
                }}
              >
                Make reachable
              </button>
            )}
          </div>
        ) : invite && !addOpen ? (
          <div className="devices-invite" id="devices-invite">
            <div className="devices-code" id="devices-invite-code">
              {invite.code}
            </div>
            <div className="devices-command">
              <code id="devices-invite-command">{invite.command}</code>
              <button
                type="button"
                className="btn btn-secondary"
                id="devices-invite-copy"
                onClick={() =>
                  copyText(invite.command).then((ok) => toast(ok ? "Command copied" : "Copy failed"))
                }
              >
                Copy
              </button>
            </div>
            <span className="set-hint">
              On the new computer: Settings › Your computers › choose {selfHost} › Enter code (or run the
              command). Works once · expires in{" "}
              <span id="devices-invite-countdown">{fmtCountdown(invite.expires_at, now)}</span>.
            </span>
            <NewComputerLine code={invite.code} />
            <button
              type="button"
              className="btn btn-secondary devices-self-start"
              id="devices-invite-cancel"
              disabled={!!busy}
              onClick={() => void run("cancel-invite", () => api("/api/fleet/invite", { method: "DELETE" }))}
            >
              Cancel
            </button>
          </div>
        ) : null}
        {match && (
          <div className="set-row set-switch-row" id="devices-match">
            <span className="devices-run-here-text">
              <span className="set-label">{match}</span>
              {matchLeft.length > 0 && (
                <span className="set-hint devices-hint-warn" id="devices-match-left">
                  Still to do here for the phone link:{" "}
                  {matchLeft.map((m) => m.title + (m.reason ? " (" + m.reason + ")" : "")).join("; ")} — see
                  One link for all computers, below.
                </span>
              )}
            </span>
            {!matchAsk && (
              <button
                type="button"
                className="btn btn-secondary"
                id="devices-match-btn"
                disabled={reach.busy}
                onClick={() => setMatchAsk(true)}
              >
                Match my other computers
              </button>
            )}
          </div>
        )}
        {match && matchAsk && (
          <Confirm
            id="devices-match-confirm"
            title={match + "?"}
            body={
              (st.match?.reachable ? MAKE_REACHABLE_TEXT + " " : "") +
              (st.match?.shared_link
                ? "This computer also answers your phone link “" + st.match.shared_link + "”, so your phone reaches whichever of your computers is awake."
                : "")
            }
            verb={reach.busy ? "Applying…" : "Match"}
            busy={reach.busy}
            onConfirm={() =>
              void (async () => {
                try {
                  const res: MakeReachableResult | null = await reach.apply({
                    reach: !!st.match?.reachable,
                    sharedLink: st.match?.shared_link || "",
                  });
                  setMatchAsk(false);
                  void settings.reload();
                  setLinkRev((n) => n + 1);
                  setMatchLeft(
                    (res?.shared_link?.steps || [])
                      .filter((x) => x.state === "fail")
                      .map((x) => ({ id: x.id, title: x.title, reason: x.reason }))
                  );
                } catch (e) {
                  toast(errText(e));
                }
              })()
            }
            onCancel={() => setMatchAsk(false)}
          />
        )}
        {phone && st.in_fleet && (
          <div className="set-row" id="devices-phone-link">
            <span className="set-hint">{phone.text}</span>
            {phone.hostHere && (
              <button
                type="button"
                className="btn btn-secondary"
                id="devices-phone-host-here"
                disabled={!!busy}
                onClick={() =>
                  void run(
                    "host-here",
                    () => api("/api/settings", { json: { general: { shared_link: st.phone_link?.name || "" } } }),
                    "This computer answers your phone link too — One link for all computers, below, shows what's left"
                  ).then(() => setLinkRev((n) => n + 1))
                }
              >
                Host here
              </button>
            )}
          </div>
        )}

      </Card>
      {rolloutRunning && rollout && (
        <p className="set-hint" id="devices-rollout-line">
          {rolloutLine(rollout)} · Update rollout, below, shows each computer.
        </p>
      )}

      {/* 3. Join another computer (or pull one in). */}
      <Card
        id="devices-join"
        title="Join another computer"
        action={
          <Button size="sm" variant="quiet" id="devices-refresh" disabled={!!busy} onClick={() => void run("refresh", () => api("/api/devices/refresh", { method: "POST" }))}>
            {busy === "refresh" ? "Looking…" : "Look again"}
          </Button>
        }
      >
        {join && join.state !== "idle" && (
          <div
            className={"devices-join devices-join-" + join.state}
            id="devices-join-status"
            role="status"
          >
            <span>{joinLine(join)}</span>
            {/* Only while it waits: once the other side approved, the join is
                already happening and the server refuses to cancel it. */}
            {join.state === "waiting" && (
              <button type="button" className="btn btn-secondary" id="devices-join-cancel" disabled={busy === "cancel-join"} onClick={() => void cancelJoin()}>
                Cancel
              </button>
            )}
          </div>
        )}
        {candidates.length ? (
          <ul className="devices-list" id="devices-candidates">
            {candidates.map((c) => {
              const blocker = candidateBlocker(c);
              const name = c.host || c.device;
              const note = blocker || candidateNote(c);
              return (
                <li
                  key={c.device}
                  data-candidate={c.device}
                  className={focusDevice === c.device ? "devices-focus" : ""}
                >
                  <div className="devices-row">
                    <span className={"devices-dot" + (c.reachable ? " on" : "")} aria-hidden="true" />
                    <span className="devices-name">
                      <strong>{name}</strong>
                      {note && <span className={"devices-note" + (blocker && c.reachable ? " warn" : "")}>{note}</span>}
                    </span>
                    {!blocker && (
                      <span className="devices-actions">
                        <button
                          type="button"
                          className="btn btn-secondary"
                          data-ask={c.device}
                          disabled={!!busy || !!joinBusy}
                          onClick={() => void askToJoin(c.device)}
                        >
                          Ask to join
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          data-enter-code={c.device}
                          disabled={!!busy}
                          onClick={() => {
                            setCodeFor(codeFor === c.device ? null : c.device);
                            setCode("");
                          }}
                        >
                          Enter code
                        </button>
                        {c.has_token && (
                          <button
                            type="button"
                            className="btn btn-secondary"
                            data-add-paired={c.device}
                            disabled={!!busy || addFor === c.device}
                            onClick={() => setAddFor(c.device)}
                          >
                            Add to my computers
                          </button>
                        )}
                      </span>
                    )}
                  </div>
                  {/* Two directions, said apart: joining takes ITS settings;
                      adding pulls it in, so it takes THIS one's. */}
                  {!blocker && (
                    <span className="set-hint devices-join-note" data-join-note={c.device}>
                      {(c.has_token ? "Ask to join or Enter code: " : "") + joinSettingsNote(name)}
                    </span>
                  )}
                  {!blocker && addFor === c.device && (
                    <Confirm
                      id="devices-add-confirm"
                      title={"Add " + name + " to your computers?"}
                      body={<span data-add-note={c.device}>{addPairedNote(name)}</span>}
                      verb={busy === "add:" + c.device ? "Adding…" : "Add"}
                      busy={busy === "add:" + c.device}
                      onConfirm={() =>
                        void run("add:" + c.device, async () => {
                          const res = await api<{ sync_error?: string }>("/api/fleet/add-paired", {
                            json: { device: c.device },
                          });
                          setAddFor(null);
                          toast(
                            admitToast(name, name + " is one of your computers now", res?.sync_error),
                            res?.sync_error ? { duration: 8000 } : undefined
                          );
                        })
                      }
                      onCancel={() => setAddFor(null)}
                    />
                  )}
                  {codeFor === c.device && (
                    <div className="set-row devices-code-row">
                      <input
                        className="devices-code-input"
                        data-code-for={c.device}
                        placeholder="XXXX-XXXX"
                        autoComplete="off"
                        spellCheck={false}
                        autoFocus
                        value={code}
                        onChange={(e) => setCode(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && plausibleCode(code) && !busy) void joinWithCode(c.device);
                          if (e.key === "Escape") {
                            e.stopPropagation();
                            setCodeFor(null);
                          }
                        }}
                      />
                      <button
                        type="button"
                        className="btn btn-secondary"
                        disabled={!!busy || !plausibleCode(code)}
                        onClick={() => void joinWithCode(c.device)}
                      >
                        Join
                      </button>
                      <span className="set-hint">
                        The code {name} shows under Settings → Your computers → Add a computer.
                      </span>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        ) : peers.length === 0 ? (
          <p className="set-hint" id="devices-no-candidates">
            No other computer shows on your tailnet. Make sure it is signed in to the same Tailscale
            (Reach from anywhere, below, shows this one's), then press Look again.
          </p>
        ) : null}
        {/* Why each other tailnet device isn't listed above. */}
        {peers.length > 0 && (
          <ul className="devices-list" id="devices-tailnet-peers">
            {peers.map((t) => (
              <li key={t.device} data-peer={t.device} data-outcome={t.outcome}>
                <div className="devices-row">
                  <span className="devices-dot" aria-hidden="true" />
                  <span className="devices-name">
                    <strong>{t.host || t.device}</strong>
                    <span className="devices-note">{t.reason || "not answering"}</span>
                  </span>
                  {t.outcome === "timeout" && st.policy_grant && (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      data-copy-grant={t.device}
                      onClick={() =>
                        copyText(st.policy_grant || "").then((ok) =>
                          toast(
                            ok
                              ? "Policy lines copied — paste them into Tailscale's admin console → Access controls (replace the login placeholder if they have one)"
                              : "Copy failed",
                            { duration: 6000 }
                          )
                        )
                      }
                    >
                      Copy grant
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
        <div className="set-row devices-paste-row">
          <input
            id="devices-paste"
            ref={pasteRef}
            placeholder="Paste a code — from your other computer, or an invite someone sent you"
            autoComplete="off"
            spellCheck={false}
            value={pasted}
            onChange={(e) => {
              setPasted(e.target.value);
              setFarAsk(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && pasted.trim() && !busy) void joinWithText();
            }}
          />
          <button
            type="button"
            className="btn btn-secondary"
            id="devices-paste-join"
            disabled={!!busy || !pasted.trim()}
            onClick={() => void joinWithText()}
          >
            Join
          </button>
          {pasted.trim() && (
            <span className="set-hint devices-join-note" id="devices-paste-note">
              {routeCode(pasted).kind === "peer"
                ? "That's an invite from another person — Join links you to them (People), not to your computers."
                : routeCode(pasted).kind === "anywhere"
                  ? "A code from one of your computers that isn't on this network: this one joins through its private tunnel. " +
                    joinSettingsNote("")
                  : joinSettingsNote("")}
            </span>
          )}
          {routeCode(pasted).kind === "anywhere" && (
            <label className="devices-far-reach" data-control="devices-anywhere-join" title={FAR_REACHABLE_HINT}>
              <input
                type="checkbox"
                id="devices-far-reach"
                checked={farReach}
                onChange={(e) => setFarReach(e.target.checked)}
              />{" "}
              {FAR_REACHABLE_LABEL}
              <span className="set-hint">{FAR_REACHABLE_HINT}</span>
            </label>
          )}
          {farAsk && routeCode(pasted).kind === "anywhere" && (
            <Confirm
              id="devices-far-confirm"
              title={FAR_CONFIRM_TITLE}
              body={farConfirmBody(farAsk.info, farReach)}
              verb={busy === "paste" ? "Joining…" : farConfirmLabel(farAsk.info)}
              busy={busy === "paste"}
              onConfirm={() => void joinFarConfirmed()}
              onCancel={() => setFarAsk(null)}
            />
          )}
        </div>

      </Card>

      {/* 4. When this computer runs short (SPEC §13.1, T-110): the ladder.
          The Placement card's details stay under Experimental › Placement
          details (DevicesPlacement draws nothing without it). */}
      <div id="devices-runs-short" data-slot="runs-short">
        <MemoryLow />
        <DevicesPlacement />
      </div>
      {/* The older ways to trust a computer (behind Experimental's switch,
          kept while in use), then the person behind every computer here. */}
      <DevicesAdvanced focusDevice={focusDevice} />
      <PersonCard />
    </>
  );
}

/** "Settings sync": share the shareable settings with your other devices
 * (two-way, the latest edit wins). Only between your devices — so it needs
 * one to talk to before it can turn on. Turning it on picks where to start
 * from: the device whose settings everyone takes first. */
function SettingsSyncRows(props: {
  st: FleetStatus;
  sync: SyncStatus | null;
  setSync(s: SyncStatus | null): void;
  reload(): Promise<void>;
}) {
  const { st, sync, setSync, reload } = props;
  const [from, setFrom] = useState("");
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState("");
  /** The kept-separate source whose Unpin waits on its confirm. */
  const [unpinFor, setUnpinFor] = useState<string | null>(null);

  if (!sync) return null;

  const act = async (key: string, fn: () => Promise<SyncStatus | null | undefined>, ok?: string) => {
    setBusy(key);
    try {
      const r = await fn();
      // Every sync route answers with the status; anything else, re-read it.
      if (r && typeof r === "object" && "enabled" in r) setSync(r);
      else await reload();
      if (ok) toast(ok);
    } catch (e) {
      toast("Settings sync: " + errText(e));
    } finally {
      setBusy("");
    }
  };

  const setEnabled = (body: { enabled: boolean; from?: string }) =>
    act(
      body.enabled ? "on" : "off",
      async () => {
        const r = await api<SyncStatus & { adopted?: string[] }>("/api/settings/sync", { json: body });
        if (body.enabled && body.from) {
          // The device we started from just handed us its settings.
          void fetchSettingsDoc().catch(() => {});
          void refreshConfig();
        }
        return r;
      },
      body.enabled
        ? body.from
          ? "Settings sync on — started from " + (sync.devices.find((d) => d.key === body.from)?.label || body.from)
          : "Settings sync on"
        : "Settings sync off"
    );
  const setPinned = (path: string, pinned: boolean) =>
    act("pin:" + path, () => api<SyncStatus>("/api/settings/sync/pin", { json: { path, pinned } }));

  const choices = pinChoices(sync);
  const canSync = st.in_fleet || sync.in_fleet;

  return (
    <>
      {sync.error && (
        <div className="devices-warn" id="settings-sync-error" role="alert">
          <p>{sync.error}. Fix or delete it, and the next sync picks up again.</p>
        </div>
      )}
      {/* First: a pause is the one thing here that needs an answer. */}
      {sync.paused && (
        <div className="devices-warn" id="settings-sync-paused" role="alert">
          <p>
            {sync.paused}. Most of this computer's settings went back to their defaults at once — a
            reset or replaced settings.json, usually — so nothing was sent to your other computers,
            and nothing comes in from them until you choose. "{SYNC_RESUME.theirs.label}" also
            replaces anything changed here since.
          </p>
          <div className="devices-actions">
            {(sync.choices?.length ? sync.choices : ["theirs", "mine"])
              .filter((k): k is keyof typeof SYNC_RESUME => k in SYNC_RESUME)
              .map((k) => (
                <button
                  key={k}
                  type="button"
                  className={k === "theirs" ? "btn btn-primary" : "btn btn-secondary"}
                  data-sync-resume={k}
                  disabled={!!busy}
                  onClick={() =>
                    void act(
                      "resume:" + k,
                      async () => {
                        const r = await api<SyncStatus>("/api/settings/sync/resume", {
                          json: { keep: SYNC_RESUME[k].keep },
                        });
                        if (k === "theirs") {
                          // The fleet's values were just adopted here.
                          void fetchSettingsDoc().catch(() => {});
                          void refreshConfig();
                        }
                        return r;
                      },
                      k === "theirs"
                        ? "Settings sync resumed — this computer took your other computers' settings"
                        : "Settings sync resumed — this computer's settings now go to the others"
                    )
                  }
                >
                  {SYNC_RESUME[k].label}
                </button>
              ))}
          </div>
        </div>
      )}

      <Card id="settings-sync" title="Settings sync" sub="Only between your own computers">
        <Row
          id="settings-sync-row"
          label="Share settings with my other computers"
          help={
            !canSync && !sync.enabled
              ? "Add or join one of your computers first"
              : sync.enabled
                ? "On: a change on one reaches the others within seconds"
                : "Off. Pick whose settings everyone starts from"
          }
        >
          {!canSync && !sync.enabled ? (
            <span id="settings-sync-needs-fleet" hidden />
          ) : sync.enabled ? (
            <>
              <Button
                size="sm"
                id="settings-sync-now"
                disabled={!!busy}
                onClick={() => void act("now", () => api<SyncStatus>("/api/settings/sync/now", { method: "POST" }), "Synced")}
              >
                {busy === "now" ? "Syncing…" : "Sync now"}
              </Button>
              <Button size="sm" variant="quiet" id="settings-sync-off" disabled={!!busy} onClick={() => void setEnabled({ enabled: false })}>
                Turn off
              </Button>
            </>
          ) : (
            <>
              <Picker
                id="settings-sync-from"
                value={from}
                onChange={setFrom}
                title="Whose settings everyone starts with — pick your longest-used machine"
                items={[
                  { id: "", label: "Start from this computer's settings" },
                  ...sync.devices.map((d) => ({
                    id: d.key,
                    label: `Start from ${d.label}'s settings${d.syncing ? " (already syncing)" : ""}`,
                  })),
                ]}
              />
              <Button size="sm" id="settings-sync-on" disabled={!!busy} onClick={() => void setEnabled({ enabled: true, from })}>
                Turn on
              </Button>
            </>
          )}
        </Row>
        {sync.enabled &&
          (sync.devices.length ? (
            sync.devices.map((d) => (
              <div key={d.key} data-sync-device={d.key}>
                <Row
                  label={
                    <span className="devices-name-line">
                      <span className={"devices-dot" + (d.syncing && !d.error ? " on" : "")} aria-hidden="true" />
                      <strong>{d.label}</strong>
                    </span>
                  }
                  help={syncDeviceLine(d)}
                  className={d.error ? "devices-row-warn" : undefined}
                />
              </div>
            ))
          ) : (
            <Row label="None online" help="None of your other computers is online right now" />
          ))}
      </Card>
      <p className="set-hint" id="settings-sync-what">
        Ticket sources, GitHub repos, notifications, agent limits, saved prompts, shortcuts, theme, accent,
        templates and zones stay the same on every one of your computers (the latest change wins). Repo paths are
        matched to each computer's own checkout. Ports, the access token, the IDE and signed-in accounts stay per
        computer.
      </p>

      {sync.warnings?.length > 0 && (
        <div className="devices-warn" id="settings-sync-warnings">
          {sync.warnings.map((w, i) => (
            <p key={i}>{w}</p>
          ))}
        </div>
      )}

      {sync.deferred?.length > 0 && (
        <Card id="settings-sync-deferred" title="Not applied here" sub="Install it here and the next sync applies it">
          {sync.deferred.map((d) => (
            <div key={d.path} data-deferred={d.path}>
              <Row label={syncLabel(d.path, sync)} help={d.reason} />
            </div>
          ))}
          <SyncedAgentInstall onDone={() => void reload()} />
        </Card>
      )}

      {(sync.enabled || sync.pinned?.length > 0) && (
        <Card
          id="settings-sync-pinned"
          title="Kept different on this computer"
          sub="Not sent to your other computers, and theirs isn't applied here"
        >
              {sync.pinned?.length ? (
                <ul className="devices-plain">
                  {sync.pinned.map((path) => {
                    // A source kept separate at join: unpinning swaps it (and its
                    // token) for the other device's different one — confirm first.
                    const replaces = unpinReplaces(path, sync);
                    return (
                      <li key={path} data-pinned={path}>
                        <span>{syncLabel(path, sync)}</span>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          data-unpin={path}
                          disabled={!!busy || unpinFor === path}
                          onClick={() => (replaces ? setUnpinFor(path) : void setPinned(path, false))}
                        >
                          Unpin
                        </button>
                        {replaces && unpinFor === path && (
                          <Confirm
                            id="settings-sync-unpin-confirm"
                            title={"Unpin " + syncLabel(path, sync) + "?"}
                            body={replaces}
                            verb={busy === "pin:" + path ? "Unpinning…" : "Unpin"}
                            busy={busy === "pin:" + path}
                            onConfirm={() => {
                              setUnpinFor(null);
                              void setPinned(path, false);
                            }}
                            onCancel={() => setUnpinFor(null)}
                            destructive
                          />
                        )}
                      </li>
                    );
                  })}
                </ul>
              ) : null}
          {choices.length > 0 && (
            <Row label="Keep one different" help="Unpin it later to take the others' value again">
              <Picker
                id="settings-sync-pin-pick"
                value={pin}
                onChange={setPin}
                placeholder="Choose a setting…"
                items={choices.flatMap((g) => g.items.map((it) => ({ id: it.path, label: it.label, detail: g.group })))}
              />
              <Button
                size="sm"
                id="settings-sync-pin"
                disabled={!!busy || !pin}
                onClick={() => {
                  const path = pin;
                  setPin("");
                  void setPinned(path, true);
                }}
              >
                Keep different
              </Button>
            </Row>
          )}
        </Card>
      )}
    </>
  );
}

/** Settings › Your computers › Settings sync (a drill-in, SPEC §9.3, T-069):
 * reads your computers and the sync status itself, and follows them while
 * open (every 6 s, and at once on a sync event). */
export function DevicesSync(p: ScreenProps) {
  const [st, setSt] = useState<FleetStatus | null>(null);
  const [sync, setSync] = useState<SyncStatus | null>(null);
  const [err, setErr] = useState("");
  const loadSync = useCallback(async () => {
    try {
      setSync(await api<SyncStatus>("/api/settings/sync"));
      setErr("");
    } catch (e) {
      setSync(null);
      setErr(errText(e));
    }
  }, []);
  useEffect(() => {
    if (!p.active) return;
    api<FleetStatus>("/api/fleet")
      .then(setSt)
      .catch((e) => setErr(errText(e)));
    void loadSync();
    const t = setInterval(() => {
      if (!document.hidden) void loadSync();
    }, POLL_MS * 2);
    return () => clearInterval(t);
  }, [p.active, loadSync]);
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    const offs = ["settings.synced", "settings.sync_paused", "device.joined", "device.removed"].map((name) => ev.subscribe(name, () => void loadSync()));
    return () => offs.forEach((off) => off());
  }, [loadSync]);
  if (!st || !sync) return <p className="set-hint">{err ? "Couldn't load settings sync: " + err : "Loading…"}</p>;
  return <SettingsSyncRows st={st} sync={sync} setSync={setSync} reload={loadSync} />;
}

/** Settings › Your computers › Update rollout (a drill-in, SPEC §9.3,
 * T-069): which of your computers are behind the newest release, Update all
 * (one at a time, this one last) and each computer's step while it runs. */
export function DevicesRollout(p: ScreenProps) {
  const [st, setSt] = useState<FleetStatus | null>(null);
  const [latest, setLatest] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      setSt(await api<FleetStatus>("/api/fleet"));
    } catch {
      /* the next poll tries again */
    }
  }, []);
  useEffect(() => {
    if (!p.active) return;
    void load();
    const t = setInterval(() => {
      if (!document.hidden) void load();
    }, POLL_MS);
    return () => clearInterval(t);
  }, [p.active, load]);
  useEffect(() => {
    if (!p.active) return;
    api<{ latest?: string }>("/api/update/check")
      .then((c) => setLatest(String(c?.latest || "")))
      .catch(() => {});
  }, [p.active]);
  const now = useNow(false) / 1000;
  if (!st) return <p className="set-hint">Loading…</p>;
  // A finished rollout stays on screen for a day, then only its effect does.
  const rollout =
    st.update && (st.update.state === "running" || (st.update.state !== "idle" && now - (st.update.finished_at || 0) < 86400)) ? st.update : null;
  const running = rollout?.state === "running";
  const behind = st.in_fleet ? updateAllLine(st.members, latest) : "";
  const updateAll = async () => {
    setBusy(true);
    try {
      await api("/api/fleet/update", { json: latest ? { tag: "v" + latest } : {} });
      toast("Updating your computers one at a time — this one last");
    } catch (e) {
      toast(errText(e));
    } finally {
      setBusy(false);
      void load();
    }
  };
  return (
    <Card id="devices-update" title="Update rollout" className={"devices-rollout-" + (rollout?.state || "idle")}>
      <Row
        id="devices-update-row"
        label={running ? "Updating now" : behind ? "Some are behind" : "All up to date"}
        help={rollout ? rolloutLine(rollout) : behind || (st.in_fleet ? "Every computer of yours runs the newest version" : "Add a computer of yours first")}
        className={rollout?.state === "halted" ? "devices-row-warn" : undefined}
      >
        <span id="devices-update-line" data-rollout={rollout?.state || "idle"} hidden />
        {behind && !running ? (
          <Button size="sm" id="devices-update-all" disabled={busy} onClick={() => void updateAll()}>
            {busy ? "Starting…" : "Update all to v" + latest}
          </Button>
        ) : null}
      </Row>
      {rollout?.members.map((r) => (
        <div key={r.key} data-rollout-row={r.key} data-step={r.step}>
          <Row label={r.host || r.key} help={rolloutRowText(r)} className={r.step === "failed" ? "devices-row-warn" : undefined} />
        </div>
      ))}
    </Card>
  );
}
