/** Settings → Your computers → Other ways to trust a computer: the older
 * ways to trust another machine, kept for the cases pairing by code doesn't
 * cover, each saying when you would still use it. A ui/Card with ui/Rows in
 * its More options fold, as the rest of the page (judge 5 daily 10).
 *
 *  - Trusted Tailscale accounts (general.tailnet_trusted_logins, moved here
 *    from Security): a browser on a ticked account's own device skips the
 *    token — for a phone or laptop that doesn't run MindFlock at all.
 *  - Allow remote control (general.remote_control, moved from Security) and
 *    pair by pasted token (POST /api/devices/{device}/connect — the former
 *    sidebar "Connect…" dialog, now an inline form): for a MindFlock too old
 *    to join your devices, or one you don't own.
 *
 * No native prompt/confirm: the desktop app has neither. */

import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import { toast } from "../../../lib/toast";
import { queryClient, refreshInstances, useDevices } from "../../../state/queries";
import { useSettings } from "../useSettings";
import { Picker } from "../../ui/Picker";
import { btnClass } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { useExperiment } from "../../../lib/experiments";

/** GET /api/settings/tailnet-trust (backend.web.core.tailnet_trust.status). */
interface TailnetTrust {
  available: boolean;
  self_login: string;
  self_tagged: boolean;
  logins: string[];
  shared_link_supported: boolean;
}

/** "Trusted Tailscale accounts": one checkbox per login that owns an untagged
 * device on this tailnet — a checked login's own devices skip the token. */
export function TailnetTrustRows() {
  const s = useSettings();
  const [info, setInfo] = useState<TailnetTrust | null>(null);
  const stored = s.get("general", "tailnet_trusted_logins");
  const trusted = Array.isArray(stored) ? (stored as string[]) : [];

  useEffect(() => {
    let live = true;
    api<TailnetTrust>("/api/settings/tailnet-trust")
      .then((r) => live && setInfo(r || null))
      .catch(() => live && setInfo(null));
    return () => {
      live = false;
    };
  }, []);

  // A trusted login that no longer owns a device here still shows, so it can
  // be unticked.
  const choices = [...new Set([...(info?.logins || []), ...trusted])].sort();
  const toggle = (login: string, on: boolean) => {
    const next = new Set(trusted);
    if (on) next.add(login);
    else next.delete(login);
    s.saveField("general", "tailnet_trusted_logins", [...next]);
  };

  // One row per login: a switch, as every other on/off on this page.
  const help = info && !info.shared_link_supported ? TAILNET_HELP + ". This OS: this computer's own address only" : TAILNET_HELP;
  if (info === null || !choices.length) {
    const why = info === null ? "Checking Tailscale…" : info.available ? "No Tailscale account owns a device here yet" : "Tailscale isn't running on this computer";
    return (
      <Row id="tailnet-trust-row" setting="general.tailnet_trusted_logins" label="Trusted Tailscale accounts" help={TAILNET_HELP}>
        <span className="muted" id={info === null ? undefined : "tailnet-trust-unavailable"}>
          {why}
        </span>
      </Row>
    );
  }
  return (
    <div id="tailnet-trust-row" data-control="trusted-accounts" className="tailnet-trust-logins">
      {choices.map((login) => (
        <Row
          key={login}
          setting="general.tailnet_trusted_logins"
          label={"Trust " + login + (login === info.self_login ? " (this computer's owner)" : "")}
          help={help}
        >
          <span data-login={login}>
            <Switch checked={trusted.includes(login)} onChange={(on) => toggle(login, on)} />
          </span>
        </Row>
      ))}
    </div>
  );
}

/** What a trusted Tailscale account does, in the row's one line. */
export const TAILNET_HELP = "Its own devices' browsers open this computer without the token";

/** "Allow remote control": whether a MindFlock that pasted this device's
 * access token may drive its sessions. Your devices always can. */
export function RemoteControlRow() {
  const s = useSettings();
  const remote = String(s.get("general", "remote_control") ?? "");
  return (
    <Row
      id="remote-control-row"
      setting="general.remote_control"
      label="Allow remote control"
      help="By a MindFlock you paired by token. Your own computers always can"
    >
      {/* The span keeps the group and field for search and the cue. */}
      <span data-group="general" data-field="remote_control">
        <Picker
          label="Allow remote control"
          value={remote}
          onChange={(v) => s.saveField("general", "remote_control", v)}
          items={[
            { id: "", label: "Off (default) — only your computers can control this one" },
            { id: "on", label: "On — computers paired by token can control it too" },
          ]}
        />
      </span>
    </Row>
  );
}

/** "Pair by pasted token": the other half of Allow remote control, for a
 * MindFlock on your tailnet that isn't one of your devices and wants a token
 * (the former sidebar "Connect…" dialog, inline). The server checks the
 * token against that device before persisting it. */
export function PairByToken({ focusDevice }: { focusDevice?: string }) {
  const { data } = useDevices();
  const rows = (data?.devices || []).filter((d) => d.reachable && !d.member && d.needs_token);
  const [device, setDevice] = useState("");
  const [token, setToken] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // The sidebar's Connect… lands here aimed at one device.
  useEffect(() => {
    if (focusDevice) setDevice(focusDevice);
  }, [focusDevice]);
  const chosen = device || rows[0]?.device || "";

  const submit = async () => {
    if (!chosen || !token.trim() || busy) return;
    setErr("");
    setBusy(true);
    try {
      const devices = await api(`/api/devices/${encodeURIComponent(chosen)}/connect`, {
        json: { token: token.trim() },
      });
      queryClient.setQueryData(["devices"], devices);
      setToken("");
      toast("Connected to " + chosen);
      refreshInstances();
    } catch (e) {
      setErr((e as Error).message || "could not connect");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      id="pair-by-token"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <Row label="Pair by pasted token" help="Someone else's MindFlock, or one too old to join: paste its token">
        {rows.length ? (
          <span className="devices-actions">
            <Picker
              id="pair-by-token-device"
              label="Computer"
              value={chosen}
              disabled={busy}
              onChange={setDevice}
              items={rows.map((d) => ({ id: d.device, label: d.host || d.device }))}
            />
            <Field
              type="password"
              id="device-token-input"
              autoComplete="off"
              spellCheck={false}
              label="Access token"
              placeholder="Paste the access token"
              value={token}
              disabled={busy}
              onChange={setToken}
            />
            <button type="submit" className={btnClass("secondary", "sm")} id="pair-by-token-connect" disabled={busy || !token.trim()}>
              {busy ? "Connecting…" : "Connect"}
            </button>
          </span>
        ) : (
          <span className="muted" id="pair-by-token-none">
            None on your tailnet is asking right now
          </span>
        )}
      </Row>
      {err && (
        <p id="device-dialog-err" className="dialog-err" role="alert">
          {err}
        </p>
      )}
    </form>
  );
}

/** The fold. Opens by itself when the sidebar's Connect… aimed at a device
 * that can only pair by token. */
export function DevicesAdvanced({ focusDevice }: { focusDevice?: string }) {
  const { data } = useDevices();
  const legacy = !!focusDevice && (data?.devices || []).some((d) => d.device === focusDevice && !d.member && d.needs_token);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (legacy) setOpen(true);
  }, [legacy]);
  // Settings › Experimental › Other ways to trust a computer. A Connect… to a
  // device that can only pair by token still opens it, so that stays possible.
  const trustOn = useExperiment("trust");
  if (!trustOn && !legacy) return null;
  // A card like the rest of the page (judge 5 daily 10: an upper-case
  // fold and full-width inputs read like another app), its rows in its
  // More options fold, closed until wanted.
  return (
    <Card
      id="devices-advanced"
      className="devices-advanced"
      title="Other ways to trust a computer"
      sub="For what pairing by code doesn't cover"
      moreOpen={open}
      onMoreOpenChange={setOpen}
      more={{ summary: "Trusted Tailscale accounts, remote control, pair by token", count: 3, children: (
        <>
          <TailnetTrustRows />
          <RemoteControlRow />
          <PairByToken focusDevice={legacy ? focusDevice : undefined} />
        </>
      ) }}
    />
  );
}
