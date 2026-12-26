/** Settings → IDE (partial 113 + section 21's D2 picker + the auto-adopt
 * switch from section 20): detected-IDE select, custom command fallback and
 * the IDE auto-adopt toggle, and whether a new ticket session opens in the
 * editor (`engine.open_cursor`, the registry's Projects & git › Editor row;
 * Incoming › Auto-start mirrors it). It was a "Set in Intake ›" pointer
 * until 1.0 (T-071): the switch is here again, on the effective value. */

import { useCallback, useEffect, useState } from "react";
import { api } from "../../../api/client";
import { refreshConfig } from "../../../state/queries";
import { toast } from "../../../lib/toast";
import { flashSaved } from "../savedCue";
import { SettingField, useSettings } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";

const CUSTOM_IDE = "__custom__";

interface IdeEntry {
  command: string;
  name: string;
  installed?: boolean;
}

export function Ide(_: ScreenProps) {
  const s = useSettings();
  const [ides, setIdes] = useState<IdeEntry[] | null>(null);
  const [value, setValue] = useState(CUSTOM_IDE);
  const [customVisible, setCustomVisible] = useState(false);
  const [autoAdopt, setAutoAdopt] = useState(false);
  /** A read failed: the list (or the switch) on screen isn't the real one. */
  const [loadFailed, setLoadFailed] = useState(false);

  const load = useCallback(async () => {
    let failed = false;
    try {
      const data = await api<{ ides?: IdeEntry[]; current?: string }>("/api/ides");
      const list = data.ides || [];
      setIdes(list);
      const cur = (data.current || "").trim();
      if (cur && list.some((i) => i.command === cur)) {
        setValue(cur);
        setCustomVisible(false);
      } else {
        setValue(CUSTOM_IDE);
        setCustomVisible(true);
      }
    } catch {
      // No registry — fall back to the custom input only.
      failed = true;
      setIdes([]);
      setCustomVisible(true);
    }
    try {
      const a = await api<{ enabled?: boolean }>("/api/cursor/autoadopt");
      setAutoAdopt(!!a?.enabled);
    } catch {
      failed = true; // the switch keeps its last value, which may not be real
    }
    setLoadFailed(failed);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const pick = useCallback(
    (v: string) => {
      setValue(v);
      if (v === CUSTOM_IDE) {
        setCustomVisible(true);
        return; // persisted when the custom input itself changes
      }
      setCustomVisible(false);
      s.saveField("platform", "ide_command", v).then(() => refreshConfig());
    },
    [s]
  );

  return (
    <>
      {loadFailed && (
        <p className="set-hint" id="ide-load-state" role="alert">
          Couldn't load IDE settings.{" "}
          <button type="button" className="linklike" onClick={() => void load()}>
            Try again
          </button>
        </p>
      )}
      <label className="set-row">
        <span className="set-label">Editor</span>
        <select
          id="ide-select"
          title="Editor used to open workspaces — detected from PATH; pick Custom command… for anything else."
          value={value}
          onChange={(e) => pick(e.target.value)}
        >
          {(ides || []).map((ide) => (
            <option key={ide.command} value={ide.command} disabled={!ide.installed}>
              {ide.name + (ide.installed ? "" : " (not installed)")}
            </option>
          ))}
          <option value={CUSTOM_IDE}>Custom command…</option>
        </select>
        <span className="set-hint">
          Detected editors are selectable; missing ones are grayed out. Window focus and
          auto-adopt work best with VS Code-family editors.
        </span>
      </label>
      <label className={"set-row" + (customVisible ? "" : " hidden")} id="ide-custom-row">
        <span className="set-label">Custom IDE command</span>
        <SettingField group="platform" field="ide_command" placeholder="cursor" />
        <span className="set-hint">
          Editor CLI used to open workspaces — e.g. cursor, code, windsurf, zed.
        </span>
      </label>
      <div
        className="set-row set-switch-row"
        id="ide-auto-row"
        title="Continuously adopt folders into MindFlock as you open them in your IDE"
      >
        <span className="set-label" id="ide-auto-label">IDE auto-adopt</span>
        {/* label wraps only the switch, so clicking the row text no longer flips it */}
        <label className="ca-switch">
          <input
            type="checkbox"
            id="cursor-auto"
            aria-labelledby="ide-auto-label"
            checked={autoAdopt}
            onChange={async (e) => {
              const el = e.target;
              const want = el.checked;
              setAutoAdopt(want);
              try {
                const r = await api<{ enabled?: boolean }>("/api/cursor/autoadopt", {
                  json: { enabled: want },
                });
                setAutoAdopt(!!r?.enabled);
                if (!flashSaved(el)) toast(r?.enabled ? "IDE auto-adopt on" : "IDE auto-adopt off");
              } catch (err) {
                setAutoAdopt(!want); // revert on failure
                toast(
                  "Couldn't turn IDE auto-adopt " + (want ? "on" : "off") + ": " + ((err as Error).message || "unknown error")
                );
              }
            }}
          />
          <span className="ca-slider" />
        </label>
      </div>
      <OpenOnTicketRow />
    </>
  );
}

/** "Open the editor for tickets" (`engine.open_cursor`): GET/POST
 * /api/ide/open-on-ticket, which answers the value in effect (environment,
 * settings.json, then config.toml), so the switch shows what will happen. */
function OpenOnTicketRow() {
  const [on, setOn] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    api<{ enabled?: boolean }>("/api/ide/open-on-ticket")
      .then((r) => live && setOn(!!r?.enabled))
      .catch(() => live && setOn(false));
    return () => {
      live = false;
    };
  }, []);
  return (
    <div
      className="set-row set-switch-row"
      id="ide-ticket-row"
      data-setting="engine.open_cursor"
      title="Opens each new ticket, issue or PR session in your editor as soon as it is ready"
    >
      <span className="set-label" id="ide-ticket-label">
        Open IDE when a ticket starts
      </span>
      <label className="ca-switch">
        <input
          type="checkbox"
          id="ide-ticket"
          aria-labelledby="ide-ticket-label"
          checked={!!on}
          disabled={on === null}
          onChange={async (e) => {
            const el = e.target;
            const want = el.checked;
            setOn(want);
            try {
              const r = await api<{ enabled?: boolean }>("/api/ide/open-on-ticket", { json: { enabled: want } });
              setOn(!!r?.enabled);
              if (!flashSaved(el)) toast(r?.enabled ? "New tickets open in your editor" : "New tickets no longer open your editor");
            } catch (err) {
              setOn(!want);
              toast("Couldn't save: " + ((err as Error).message || "Open IDE when a ticket starts"));
            }
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}
