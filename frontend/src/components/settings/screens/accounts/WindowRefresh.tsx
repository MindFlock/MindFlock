/** Keep usage windows warm (window-refresh keepalive): a tiny scheduled
 * message so an agent's rolling usage window starts when you want it, such
 * as the start of your work day. Settings › Accounts & limits › Spending
 * (SPEC §9.4); it sat in Agents › How new sessions start's More options
 * until T-073. Reads and writes /api/window-refresh. */

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../../../api/client";
import { agentName } from "../../../../lib/agentNames";
import { toast } from "../../../../lib/toast";
import { useAutosave } from "../../../intake/autosave";
import { InfoTip } from "../../../InfoTip";
import { Field } from "../../../ui/Field";
import { Row } from "../../../ui/Row";
import { Switch } from "../../../ui/Switch";
import { flashSaved } from "../../savedCue";

/** The switch, and under it when on: the time, the interval, the agents. */
export function WindowRefresh() {
  interface WrOption {
    name: string;
    window?: { hours?: number; kind?: string; note?: string };
    next_fire?: number;
  }
  interface WrConfig {
    enabled?: boolean;
    interval_hours?: number;
    anchor_time?: string;
    providers?: string[];
    options?: WrOption[];
  }
  const [cfg, setCfg] = useState<WrConfig>({});

  const load = useCallback(async () => {
    try {
      setCfg(await api<WrConfig>("/api/window-refresh"));
    } catch {
      /* optional */
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  /** `el` is the control the change came from: "✓ Saved" lands beside it. */
  const save = async (patch: Record<string, unknown>, el?: Element | null) => {
    try {
      await api("/api/window-refresh", { json: patch });
      await load();
      if (!flashSaved(el)) toast("Saved");
    } catch {
      toast("Couldn't update window refresh");
    }
  };
  // The time and the interval are typed: sent once typing pauses (or on
  // blur / the dialog closing), not one POST per keystroke.
  const anchorEl = useRef<HTMLInputElement>(null);
  const intervalEl = useRef<HTMLInputElement>(null);
  const [anchor, setAnchor] = useState("");
  const [interval, setIntervalText] = useState("");
  useEffect(() => setAnchor(cfg.anchor_time || ""), [cfg.anchor_time]);
  useEffect(() => setIntervalText(typeof cfg.interval_hours === "number" ? String(cfg.interval_hours) : ""), [cfg.interval_hours]);
  const anchorSave = useAutosave<string>((v) => {
    if (v !== (cfg.anchor_time || "")) void save({ anchor_time: v }, anchorEl.current);
  });
  const intervalSave = useAutosave<number>((v) => {
    if (v !== cfg.interval_hours) void save({ interval_hours: v }, intervalEl.current);
  });

  const selected = new Set(cfg.providers || []);
  const opts = cfg.options || [];
  const fmtWhen = (epoch: number) => {
    try {
      return new Date(epoch * 1000).toLocaleString();
    } catch {
      return "soon";
    }
  };
  const statusLines = opts
    .filter((o) => selected.has(o.name) && o.next_fire)
    .map((o) => agentName(o.name) + ": next ~" + fmtWhen(o.next_fire!));

  return (
    <>
      <Row
        id="wr-row"
        label={
          <>
            Keep usage windows warm
            <InfoTip>
              Sends a tiny, connection-free message on a schedule so a provider's rolling usage window starts when you
              want it, such as the start of your work day.
            </InfoTip>
          </>
        }
        help="A fresh usage window starts when you want it"
      >
        <Switch id="wr-enabled" checked={!!cfg.enabled} onChange={(on) => void save({ enabled: on }, document.getElementById("wr-row"))} />
      </Row>
      {cfg.enabled && (
        <div id="wr-opts" className="set-agents-sub">
          <Row label="Fresh window at" help="Daily, at this local time; empty uses the interval below">
            <Field
              type="time"
              id="wr-anchor"
              className="set-num"
              inputRef={anchorEl}
              value={anchor}
              onChange={(v) => {
                setAnchor(v);
                anchorSave.schedule(v || "");
              }}
              onBlur={() => anchorSave.flush()}
            />
          </Row>
          <Row
            id="wr-interval-row"
            className={(cfg.anchor_time || "").trim() ? "feature-off" : undefined}
            label="Or every"
            help="Used when no time is set"
            default="5 hours for Claude and Codex"
          >
            <Field
              type="number"
              id="wr-interval"
              className="set-num"
              inputRef={intervalEl}
              min={0.25}
              max={168}
              step={0.25}
              value={interval}
              end={<span className="set-unit">hours</span>}
              onChange={(text) => {
                setIntervalText(text);
                const v = parseFloat(text);
                if (!isNaN(v)) intervalSave.schedule(v);
              }}
              onBlur={() => intervalSave.flush()}
            />
          </Row>
          <Row label="Agents" help="The agents whose window it keeps">
            <div id="wr-providers" className="wr-providers">
              {opts.map((o) => (
                <label className="wr-prov" key={o.name}>
                  <input
                    type="checkbox"
                    checked={selected.has(o.name)}
                    onChange={(e) => {
                      const next = new Set(selected);
                      if (e.target.checked) next.add(o.name);
                      else next.delete(o.name);
                      save({ providers: [...next] }, e.currentTarget);
                    }}
                  />
                  <span title={o.window?.note || ""}>
                    {agentName(o.name) +
                      (o.window?.hours ? " · " + o.window.hours + "h window" : o.window?.kind ? " · " + o.window.kind : "")}
                  </span>
                </label>
              ))}
            </div>
          </Row>
          <p className="set-agents-wr-status" id="wr-status" role="status">
            {cfg.enabled && statusLines.length ? statusLines.join(" · ") : ""}
          </p>
        </div>
      )}
    </>
  );
}
