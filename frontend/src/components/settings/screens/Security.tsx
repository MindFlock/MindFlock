/** Settings › Access & security (SPEC §9.3), on ui/Card + ui/Row: Require
 * an access token · This device's token (show / copy / regenerate) · Who may
 * open MindFlock in a browser · the line on what MindFlock sends. Trusting
 * another machine lives in Your computers (pair by code, Make reachable, the
 * trusted Tailscale accounts, remote control, pair-by-token); the browser row
 * opens it, since changing who may connect restarts the server there. */

import { useState } from "react";
import { api } from "../../../api/client";
import { copyText } from "../../../lib/clipboard";
import { rotatedToast } from "../../../lib/fleet";
import { toast } from "../../../lib/toast";
import { useSettings } from "../useSettings";
import { Confirm } from "../../ui/Confirm";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Segment } from "../../ui/Segment";
import { useSettingsSchema } from "../SettingsNav";

/** The line under Require an access token: what the option that is chosen
 * does (judge 9, finding 10: Auto was chosen and the line described Always). */
export const AUTH_MODE_LINES: Readonly<Record<string, string>> = {
  auto: "Asks for it only when other computers can reach MindFlock",
  on: "Always asks every browser for it, this one too; a scanned phone stays signed in",
  off: "Never asks: anyone who can reach MindFlock can use it",
};
export function authModeLine(mode: string): string {
  return AUTH_MODE_LINES[mode] || AUTH_MODE_LINES.auto;
}

/** When an environment variable sets the gate (MINDFLOCK_AUTH, read before
 * settings.json, core/auth `auth_enabled`): the option in effect and a line
 * that says by what and how to change it. Null when nothing locks it. Pure. */
export function authLock(def: { set_by_env?: boolean; env_override?: string | null; value?: unknown } | undefined): { mode: string; line: string } | null {
  if (!def?.set_by_env) return null;
  const name = def.env_override || "an environment variable";
  const raw = String(def.value ?? "").trim();
  const on = ["1", "true", "yes", "on"].includes(raw.toLowerCase());
  return {
    mode: on ? "on" : "off",
    // One line that fits beside the choice (Row's help is cut at one line).
    line: "Locked by " + name + (raw ? "=" + raw : "") + ": restart MindFlock without it to choose",
  };
}

/** The line every Access & security page ends on (SPEC §9.3). */
export const PRIVACY_LINE =
  "No usage data is collected. MindFlock goes online to check for updates and to talk to the services you connect.";

/** Who may open MindFlock in a browser, in words, for a stored serve mode. */
export function serveWords(mode: unknown): string {
  return String(mode || "").toLowerCase() === "tailscale" ? "Your computers, over Tailscale" : "Only this computer";
}

const AUTH_TOKEN_MASK = "••••••••••••••••";

let authTokenCache: string | null = null;
/** Why the server didn't hand the token over (it only does to this machine
 * or a caller holding it — not to one signed in with the devices' key). */
let authTokenWithheld = "";
async function fetchAuthToken(): Promise<string> {
  if (authTokenCache === null) {
    const r = (await api<{ token?: string | null; reason?: string }>("/api/settings/auth-token")) || {};
    authTokenCache = r.token || "";
    authTokenWithheld = r.token == null && r.reason ? r.reason : "";
  }
  return authTokenCache;
}

export function Security(p: ScreenProps) {
  const s = useSettings();
  const [shown, setShown] = useState(false);
  const [tokenText, setTokenText] = useState(AUTH_TOKEN_MASK);
  const stored = String(s.get("general", "auth_mode") ?? "auto") || "auto";
  const schema = useSettingsSchema(true);
  const lock = authLock(schema.data?.settings.find((d) => d.id === "general.auth_mode"));
  // Locked: the option the environment puts in effect, not the stored one.
  const authMode = lock ? lock.mode : stored;
  // The two guarded actions ask with ui/Confirm (the desktop app has no native
  // confirm). Nothing is saved or sent until the go-ahead: picking "off" leaves
  // the select on the stored mode, so Cancel has nothing to undo.
  const [confirmOff, setConfirmOff] = useState(false);
  const [confirmRotate, setConfirmRotate] = useState(false);
  const [rotating, setRotating] = useState(false);

  const setAuthMode = (value: string) => {
    // Warn before turning the gate fully off.
    if (value === "off" && authMode !== "off") {
      setConfirmOff(true);
      return;
    }
    setConfirmOff(false);
    s.saveField("general", "auth_mode", value);
  };

  const rotate = async () => {
    // Compromise recovery: this browser's cookie is re-issued in the
    // same response, so only OTHER devices get signed out.
    setRotating(true);
    try {
      const r = await api<{ token?: string | null; rekeyed?: string[]; missed?: string[]; fleet_error?: string }>(
        "/api/settings/auth-token/rotate",
        { method: "POST" }
      );
      // A caller that isn't this machine (or doesn't hold the old token) is
      // not handed the new one: re-read it on the next Show.
      authTokenCache = r?.token || null;
      if (shown) setTokenText(authTokenCache || "(a new token was made — open Access & security on this computer to see it)");
      toast(rotatedToast(r), { duration: 10000 });
    } catch (e) {
      toast("Couldn't make a new token: " + (e as Error).message);
    } finally {
      setRotating(false);
      setConfirmRotate(false);
    }
  };

  return (
    <>
      <Card title="Access" sub="Kept on this computer">
        <Row
          id="general.auth_mode"
          label={
            <>
              Require an access token
              <InfoTip>
                Auto: only when other computers can reach MindFlock. Always: every browser signs in with the token
                below, this one too, so copy it first. A phone that scanned the QR stays signed in. Off: anyone who can
                reach MindFlock can use it (asked first).
              </InfoTip>
            </>
          }
          help={lock ? lock.line : authModeLine(authMode)}
        >
          <span id="auth-mode-select" data-group="general" data-field="auth_mode">
            <Segment
              value={authMode}
              onChange={setAuthMode}
              disabled={!!lock}
              options={[
                { value: "auto", label: "Auto" },
                { value: "on", label: "Always" },
                { value: "off", label: "Off" },
              ]}
            />
          </span>
        </Row>
        {confirmOff && (
          <Confirm
            id="auth-mode-confirm"
            title="Turn the access-token gate off?"
            body={
              "Anyone who can reach this server's URL (e.g. on your tailnet/LAN) will be able " +
              "to drive your agents and commit code with no sign-in. Only do this on a network " +
              "you fully trust."
            }
            verb="Turn it off"
            onConfirm={() => {
              setConfirmOff(false);
              s.saveField("general", "auth_mode", "off");
            }}
            onCancel={() => setConfirmOff(false)}
            destructive
          />
        )}
        <div id="auth-token-row" data-control="access-token" className="set-token-row">
          <Row
            label={
              <>
                This computer's token
                <InfoTip>
                  Enter it at the browser sign-in page when the token gate is on. Another MindFlock can use it to
                  control this one (Your computers › Pair by pasted token). After Make a new token, every signed-in browser
                  and token-paired computer must sign in with the new token, your phone must scan the QR again, and your
                  computers move to a new shared key.
                </InfoTip>
              </>
            }
            help="After a new one, scan the QR on your phone"
          >
            <code id="auth-token-value" className="set-token-value">
              {shown ? tokenText : AUTH_TOKEN_MASK}
            </code>
            <Button
              size="sm"
              variant="quiet"
              id="auth-token-toggle"
              onClick={async () => {
                if (shown) {
                  setShown(false);
                  return;
                }
                try {
                  const t = await fetchAuthToken();
                  setTokenText(t || (authTokenWithheld ? "(hidden: " + authTokenWithheld + ")" : "(none set)"));
                  setShown(true);
                } catch (e) {
                  toast("Couldn't load the access token: " + (e as Error).message);
                }
              }}
            >
              {shown ? "Hide" : "Show"}
            </Button>
            <Button
              size="sm"
              id="auth-token-copy"
              onClick={async () => {
                try {
                  const t = await fetchAuthToken();
                  if (!t) {
                    toast(
                      authTokenWithheld
                        ? "The token isn't shown here (" + authTokenWithheld + ") — copy it on this computer"
                        : "No access token is set"
                    );
                    return;
                  }
                  const ok = await copyText(t);
                  toast(ok ? "Access token copied" : "Copy failed — use Show and copy manually");
                } catch (e) {
                  toast("Couldn't load the access token: " + (e as Error).message);
                }
              }}
            >
              Copy
            </Button>
            <Button size="sm" variant="quiet" id="auth-token-rotate" disabled={confirmRotate} onClick={() => setConfirmRotate(true)}>
              Make a new token…
            </Button>
          </Row>
          {confirmRotate && (
            <Confirm
              id="auth-token-rotate-confirm"
              title="Make a new access token?"
              body={
                "Every other signed-in browser and token-paired MindFlock stops working until it " +
                "signs in with the new token, and your phone must scan the QR again. If this " +
                "computer is one of your computers, their shared key is replaced too — they " +
                "get the new one on their own (one that's offline, when it's back). This browser " +
                "stays signed in."
              }
              verb={rotating ? "Making a new token…" : "Make a new token"}
              busy={rotating}
              onConfirm={() => void rotate()}
              onCancel={() => setConfirmRotate(false)}
              destructive
            />
          )}
        </div>
        <Row
          id="general.serve_mode"
          label="Who may open MindFlock"
          help="Changed in Your computers, where MindFlock restarts to take it"
        >
          <span className="set-row-value" id="security-devices-pointer">
            {serveWords(s.get("general", "serve_mode"))}
          </span>
          <Button size="sm" variant="quiet" id="security-open-devices" onClick={() => p.gotoScreen("devices")}>
            Open Your computers
          </Button>
        </Row>
      </Card>
      <p className="set-hint set-privacy-line" id="security-privacy">
        {PRIVACY_LINE}
      </p>
    </>
  );
}
