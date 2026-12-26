/** Settings › Extensions (SPEC §9.6, Addon API v3), on ui/Card + ui/Row: a
 * card per extension — the bundled four (Database, Usage report, Workflow
 * report, Your list) first, then any discovered under ~/.mindflock/extensions
 * — with its name and one line, what it adds ("a window beside your sessions
 * · 5 commands"), Open (the same door as ⋯ More, extensions/host/doors) and
 * its switch. The last activation error the runtime host recorded takes the
 * help line's place. Extensions that failed to load at startup get their own
 * card. An extension that is off says so, and its Open is dimmed: it has no
 * door anywhere until it is on again.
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
import { Icon } from "../../../icons";
import { addsText, doorIcon, doorLine, doorName, inDoorOrder, openDoor, opensInReports } from "../../../extensions/host/doors";
import { useExperiment } from "../../../lib/experiments";
import { openSettings } from "../../../lib/openSettings";

/** What an extension adds, in a few words, or what off means. */
export function addsLine(ext: ExtensionInfo, on: boolean = ext.enabled): string {
  return on ? "Adds " + addsText(ext) : "Off. Its doors are hidden; nothing is deleted.";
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
      if (!flashSaved(from)) toast((on ? "Turned on " : "Turned off ") + doorName(ext));
    }
    // The manifest's `enabled` flips server-side; refetching is what makes ⋯
    // More, the sidebar bar, the top box and the host (via App.tsx) see it.
    void refreshExtensions();
  };

  // A card per extension: its name and one line, then one row — what it
  // adds, Open, the switch.
  const card = (ext: ExtensionInfo) => {
    const on = disabled ? !disabled.includes(ext.id) : ext.enabled;
    const err = extActivationError(ext.id);
    const id = "ext-" + ext.id;
    const name = doorName(ext);
    const own = ext.origin === "user";
    return (
      <Card
        key={ext.id}
        id={"ext-card-" + ext.id}
        className="ext-card"
        title={
          <>
            <Icon name={doorIcon(ext)} size={16} /> <span className="prov-name">{name}</span>
            {own ? (
              <InfoTip>
                Turning it off removes its bar, commands and windows here; its backend (routes, event subscriptions)
                stays loaded until MindFlock restarts.
              </InfoTip>
            ) : null}
          </>
        }
        sub={doorLine(ext) || undefined}
      >
        <Row
          id={id}
          className="ext-row-head"
          label={addsLine(ext, on)}
          help={err ? "Failed to start: " + err + ". Turn it off and on again after fixing it." : undefined}
          chips={[own ? "Your own" : "Built-in"]}
        >
          <span className="ext-row-ctl" data-extension={ext.id}>
            <Button size="sm" disabled={!on} onClick={() => openDoor({ ...ext, enabled: on })}>
              {opensInReports(ext) ? "Open in Reports" : "Open"}
            </Button>
            <Switch
              checked={on}
              label={(on ? "Turn off " : "Turn on ") + name}
              onChange={(v) => void setEnabled(ext, v, document.getElementById(id))}
            />
          </span>
        </Row>
      </Card>
    );
  };
  const list = inDoorOrder(extensions || []);

  return (
    <>
      {isLoading || isError || (extensions && !extensions.length) ? (
        <Card title="Extensions" id="ext-list">
          {isLoading ? <Row label="Loading…" /> : null}
          {isError ? <Row label="Could not read the extension list from the server." /> : null}
          {extensions && !extensions.length ? <Row label="No extensions installed yet." help="Write your own: see below" /> : null}
        </Card>
      ) : null}
      <div id="ext-cards">{list.map(card)}</div>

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

      {/* Bars are the fourth door, for people who keep the sidebar's Tools
          bars on (off for new installs): one per enabled extension. */}
      <Card title="Sidebar bars">
        <Row id="ext-bars" label="A bar for each extension" help="In the sidebar's Tools, when its bars are on">
          <Button size="sm" variant="quiet" id="ext-open-customize" onClick={openCustomize}>
            Arrange bars…
          </Button>
        </Row>
      </Card>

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
