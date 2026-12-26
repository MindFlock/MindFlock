/**
 * Settings › Your computers › Reach from anywhere › "Without Tailscale" —
 * ONE switch, the server's plain status line as its help
 * (docs/devices-anywhere.md). Off by default. The line is the server's:
 * "On · reachable through a private tunnel", "Couldn't start the tunnel —
 * <why> · Retry", "GitHub sign-in is missing the repo permission — …".
 * When cloudflared is missing, the doctor's one-click install (the same one
 * People and guest links use) is offered right here.
 */
import { useCallback, useEffect, useState } from "react";
import { api } from "../../../api/client";
import {
  ANYWHERE_HINT,
  ANYWHERE_LABEL,
  anywhereLine,
  anywherePollMs,
  anywhereWarn,
  type AnywhereStatus,
} from "../../../lib/devicesAnywhere";
import { toast } from "../../../lib/toast";
import { reprobeDoctor } from "../../../state/queries";
import { InstallMissing, type InstallStep } from "../../dialogs/InstallTerminal";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import type { ScreenProps } from "../SettingsDialog";
import { SharedLinkCard } from "./SharedLink";
import { TailscaleCard } from "./TailscaleCard";

const PATH = "/api/devices/anywhere";

export function DevicesAnywhere({ active }: { active: boolean }) {
  const [st, setSt] = useState<AnywhereStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [install, setInstall] = useState<InstallStep[]>([]);

  const load = useCallback(async () => {
    try {
      setSt(await api<AnywhereStatus>(PATH));
    } catch {
      /* an older server: no row */
    }
  }, []);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  const ms = anywherePollMs(st);
  useEffect(() => {
    if (!active || !st?.on) return;
    const t = setInterval(() => {
      if (!document.hidden) void load();
    }, ms);
    return () => clearInterval(t);
  }, [active, st?.on, ms, load]);

  const needsInstall = !!st?.on && st.install;
  useEffect(() => {
    if (!needsInstall) {
      setInstall([]);
      return;
    }
    let live = true;
    reprobeDoctor()
      .then((d) => live && setInstall(d.install?.steps || []))
      .catch(() => live && setInstall([]));
    return () => {
      live = false;
    };
  }, [needsInstall]);

  const post = async (path: string, body?: object) => {
    setBusy(true);
    try {
      setSt(await api<AnywhereStatus>(path, { json: body ?? {} }));
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!st) return null;
  const line = anywhereLine(st);
  const warn = anywhereWarn(st);
  return (
    <Card id="devices-anywhere" title="Without Tailscale" sub="A private tunnel and your own GitHub; nothing to install">
      <Row id="devices-anywhere-row" setting="general.devices_anywhere" label={ANYWHERE_LABEL} help={!st.on ? "Off" : line && !warn ? line : "On"}>
        {st.on && st.retry ? (
          <Button size="sm" variant="quiet" id="devices-anywhere-retry" disabled={busy} onClick={() => void post(PATH + "/retry")}>
            Start it again
          </Button>
        ) : null}
        <span data-control="devices-anywhere" data-group="general" data-field="devices_anywhere" title={ANYWHERE_HINT}>
          <Switch id="devices-anywhere-switch" checked={st.on} disabled={busy} onChange={(on) => void post(PATH, { on })} />
        </span>
      </Row>
      {/* A problem needs its whole sentence, said aloud: under the row. */}
      {st.on && line && warn ? (
        <p className="devices-note warn devices-card-note" id="devices-anywhere-status" role="alert">
          {line}
        </p>
      ) : null}
      {needsInstall && <InstallMissing steps={install} onDone={() => void load()} />}
    </Card>
  );
}

/** Settings › Your computers › Reach from anywhere (a drill-in, SPEC §9.3,
 * T-069): the Tailscale plumbing the section used to open on — Tailscale on
 * this computer, the tunnel that needs no Tailscale, and one phone link every
 * computer of yours answers. */
export function DevicesReach(p: ScreenProps) {
  return (
    <>
      <TailscaleCard active={p.active} />
      <DevicesAnywhere active={p.active} />
      <SharedLinkCard active={p.active} revision={0} />
    </>
  );
}
