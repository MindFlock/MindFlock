/** Settings › Extensions (SPEC §9.6, Addon API v3), on ui/Card + ui/Row: a
 * row per extension — built-in or discovered under ~/.mindflock/extensions —
 * with what it adds (its bar, its commands), a switch, and the last
 * activation error the runtime host recorded for it in place of the help.
 * Extensions that failed to load at startup get their own card.
 *
 * The switch writes `extensions.disabled` in settings.json and then refetches
 * the manifests; it does NOT talk to the host directly. App.tsx watches the
 * manifest query and feeds the host the enabled set, which is the one path a
 * disable takes whether it was made here, in another tab, or by hand in the
 * settings file — so there is exactly one place that can tear an extension
 * down, and it cannot disagree with what the server says is enabled. */

import { useEffect, useState, useSyncExternalStore } from "react";
import { api } from "../../../api/client";
import type { ExtensionLoadFailure } from "../../../api/types";
import { extActivationError, hostVersion, subscribeHost } from "../../../extensions/host";
import type { ExtensionInfo } from "../../../extensions/types";
import { refreshExtensions, useExtensions } from "../../../state/queries";
import { useSettings } from "../useSettings";
import { useUi } from "../../../state/store";
import { flashSaved } from "../savedCue";
import { toast } from "../../../lib/toast";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { useExperiment } from "../../../lib/experiments";
import { openSettings } from "../../../lib/openSettings";

/** Rows a card shows before its More options (SPEC §9.1). */
const OPEN_ROWS = 6;

/** What an extension adds, in a few words: "Bar “Database” · 4 commands". */
export function addsLine(ext: ExtensionInfo): string {
  const n = ext.extension.commands.length;
  return "Bar “" + (ext.extension.bar_label || ext.label) + "” · " + n + (n === 1 ? " command" : " commands");
}

/** The stored disabled list, or undefined when the settings document has no
 * such group yet (an older server, or the doc still loading) — the caller then
 * falls back to the manifest's own `enabled` flag. */
function readDisabled(raw: unknown): string[] | undefined {
  return Array.isArray(raw) ? raw.map((x) => String(x)) : undefined;
}

/** The `failed` list of GET /api/addons: user extensions skipped at startup
 * (an older server has no such key — read as none). */
export function readLoadFailures(raw: unknown): ExtensionLoadFailure[] {
  const list = raw && typeof raw === "object" ? (raw as { failed?: unknown }).failed : undefined;
  if (!Array.isArray(list)) return [];
  return list
    .filter((f) => f && typeof f === "object")
    .map((f) => ({
      id: String((f as ExtensionLoadFailure).id || ""),
      file: String((f as ExtensionLoadFailure).file || ""),
      error: String((f as ExtensionLoadFailure).error || ""),
    }));
}

/** The footer's "Customize" door, on the sidebar page where the bars are. */
export function openCustomize(): void {
  const ui = useUi.getState();
  ui.setCustomizePage("sidebar");
  ui.openDialogFor("customize");
}

export function Extensions(_: ScreenProps) {
  const s = useSettings();
  const ownOn = useExperiment("own-ext");
  const { data: extensions, isLoading, isError } = useExtensions();
  // Activation errors land after the fact (a module loads on first click), so
  // the rows re-render on host changes rather than reading a stale snapshot.
  useSyncExternalStore(subscribeHost, hostVersion, hostVersion);
  const disabled = readDisabled(s.get("extensions", "disabled"));
  const [failed, setFailed] = useState<ExtensionLoadFailure[]>([]);
  useEffect(() => {
    let live = true;
    api<unknown>("/api/addons")
      .then((d) => live && setFailed(readLoadFailures(d)))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  const setEnabled = async (ext: ExtensionInfo, on: boolean, from?: Element | null) => {
    const cur = disabled ?? (extensions || []).filter((e) => !e.enabled).map((e) => e.id);
    const next = on ? cur.filter((id) => id !== ext.id) : cur.includes(ext.id) ? cur : [...cur, ext.id];
    // "Saved" by the switch, like every other Settings switch; the toast only
    // when the switch is gone from the screen.
    if (await s.saveGroup("extensions", { disabled: next })) {
      if (!flashSaved(from)) toast((on ? "Enabled " : "Disabled ") + ext.label);
    }
    // The manifest's `enabled` flips server-side; refetching is what makes the
    // sidebar bar, the palette and the host (via App.tsx) see it.
    void refreshExtensions();
  };

  const row = (ext: ExtensionInfo) => {
    const on = disabled ? !disabled.includes(ext.id) : ext.enabled;
    const err = extActivationError(ext.id);
    const id = "ext-" + ext.id;
    return (
      <Row
        key={ext.id}
        id={id}
        className="ext-row-head"
        label={
          <>
            <span className="prov-name">{ext.label}</span>
            {ext.origin === "user" ? (
              <InfoTip>
                Disabling removes its bar, commands and windows here; its backend (routes, event subscriptions) stays
                loaded until MindFlock restarts.
              </InfoTip>
            ) : null}
          </>
        }
        help={err ? "Failed to activate: " + err + ". Turn it off and on again after fixing it." : addsLine(ext)}
        chips={[ext.origin === "user" ? "Your own" : "Built-in"]}
      >
        <span data-extension={ext.id}>
          <Switch
            checked={on}
            label={(on ? "Disable " : "Enable ") + ext.label}
            onChange={(v) => void setEnabled(ext, v, document.getElementById(id))}
          />
        </span>
      </Row>
    );
  };
  const list = extensions || [];

  return (
    <>
      <Card
        title="Extensions"
        sub="Each adds a sidebar bar and commands in the top box"
        id="ext-list"
        action={
          <Button size="sm" variant="quiet" id="ext-open-customize" onClick={openCustomize}>
            Arrange bars…
          </Button>
        }
        more={
          list.length > OPEN_ROWS
            ? { summary: list.slice(OPEN_ROWS, OPEN_ROWS + 3).map((e) => e.label).join(", "), count: list.length - OPEN_ROWS, children: list.slice(OPEN_ROWS).map(row) }
            : undefined
        }
      >
        {isLoading ? <Row label="Loading…" /> : null}
        {isError ? <Row label="Could not read the extension list from the server." /> : null}
        {extensions && !extensions.length ? <Row label="No extensions installed yet." help="Write your own: see below" /> : null}
        {list.slice(0, OPEN_ROWS).map(row)}
      </Card>

      {failed.length > 0 && (
        <Card title="Couldn't load" sub="Found at startup, but they failed" id="ext-failed-list">
          {failed.map((f) => (
            <Row
              key={f.id}
              className="ext-failed"
              label={
                <>
                  <span data-extension-failed={f.id}>{f.id}</span>
                  <InfoTip>
                    {f.file}: {f.error}. Extensions are discovered once at startup: fix it, then restart MindFlock to
                    load it.
                  </InfoTip>
                </>
              }
              help={f.error}
              chips={["Failed to load"]}
            />
          ))}
        </Card>
      )}

      {/* Authoring is for the few who write one: one row, the detail in its
          tip, rather than a paragraph of paths under the switches. */}
      <Card title="Write your own">
        <Row
          id="ext-create"
          label={
            <>
              Create an extension
              <InfoTip>
                Make a folder ~/.mindflock/extensions/&lt;id&gt;/ containing an extension.py that exposes build(ctx) and
                returns an Addon whose extension() declares the bar, commands and surfaces. Put the ES module and its
                style.css in an optional frontend/ folder next to it (served at /extensions/&lt;id&gt;/). Extensions are
                discovered once at startup: restart MindFlock to load a new one.
              </InfoTip>
            </>
          }
          help="A folder in ~/.mindflock/extensions; the guide is docs/extensions.md"
        />
        {/* Loading them is unsandboxed code: Settings › Experimental (T-162). */}
        <Row
          id="ext-own-door"
          label="Your own extensions"
          help={ownOn ? "On: MindFlock loads that folder at start" : "Off until you turn it on in Experimental"}
        >
          <Button size="sm" variant="quiet" onClick={() => openSettings("experimental")}>
            In Experimental ›
          </Button>
        </Row>
      </Card>
    </>
  );
}
