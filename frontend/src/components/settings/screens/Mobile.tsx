/** Settings → Your phone (screen key "mobile"): getting this MindFlock onto
 * your phone, on Settings' cards (SPEC §9.3, T-069):
 *
 *  1. **Get the app**: Get MindFlock for iPhone (the App Store button once
 *     `IPHONE_APP_URL` exists); until then **On your phone**: the one
 *     sentence first ("Your phone needs Tailscale, a free app, …"), then
 *     what to do: the steps, or scan MindFlock's code once it is on the
 *     screen, never "scan the code" before (newcomer judge 5, finding 1).
 *  2. **The steps**, numbered in the order you do them, Tailscale first
 *     (below).
 *  3. **4. Scan MindFlock's code**: THE QR with one sentence (`scanLine`),
 *     drawn only once this computer runs Tailscale and is reachable, so it
 *     never opens a URL that hangs.
 *
 * The iPhone app is not out. Until an iPhone has paired from it (a phone of
 * `kind: "app"` in GET /api/mobile/phones), nothing here speaks of the app:
 * no app in the sentences, and no "Notifications to the app" card (newcomer
 * judge 4, blocker 2). With one paired, both come back.
 *  The steps (card **Steps**, or **Ready**) with their live state:
 *     1. Tailscale on this computer (GET /api/tailscale/health), 2. Tailscale
 *     on the phone (the app's QR: we can't see the phone), 3. MindFlock
 *     reachable (not bound to 127.0.0.1, GET /api/mobile). A ✗ step says what is wrong
 *     in one plain line and, when there is one, the command that fixes it in
 *     ONE Copy box.
 *
 * When MindFlock answers only this computer, the reach step's button
 * (`REACH_BUTTON`, "Let your phone reach this computer") asks once, right
 * here, and makes it reachable (useMakeReachable: Tailscale mode with the
 * access gate on, one save, one restart): no trip to Your computers. The
 * shared phone link and the access token live on Your computers and
 * Access & security.
 *
 * Then "Phones signed in" (screens/PhonePairing.tsx): each phone signs in on
 * its own and signs out here. While that is in force the QR carries a
 * one-time ticket instead of the access token (GET /api/mobile answers
 * `ticket: {expires_at, ttl_s}`); this screen fetches a fresh QR a minute
 * before the ticket expires and whenever a phone pairs, so the QR on screen
 * always works.
 *
 * Then, once an iPhone has paired from the app, "Notifications to the app"
 * (screens/PhonePush.tsx): whether the iPhone app gets notifications, each
 * phone's last problem, Send a test, and the push relay under More options.
 *
 * Below that, one line (`#mobile-voice`) points at Settings → Voice. */

import { useCallback, useEffect, useState } from "react";
import { api } from "../../../api/client";
import { copyText } from "../../../lib/clipboard";
import { toast } from "../../../lib/toast";
import { useConfig } from "../../../state/queries";
import type { ScreenProps } from "../SettingsDialog";
import { useMakeReachable } from "../useMakeReachable";
import { listPhones } from "../../../api/phones";
import { PhonePairing, ticketRefreshDelayMs } from "./PhonePairing";
import { PhonePush } from "./PhonePush";
import { TailscaleCard, type TailscaleHealth } from "./TailscaleCard";
import { Icon, type IconName } from "../../../icons";
import { Button, btnClass } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Confirm } from "../../ui/Confirm";
import { Row } from "../../ui/Row";
import {
  hasIphone,
  NEEDS_TAILSCALE,
  openLine,
  REACH_BUTTON,
  REACH_NOT_YET,
  REACH_OK,
  REACH_TEXT,
  REACH_TITLE,
  REACH_VERB,
  SCAN_WAITING,
  scanLine,
  STEP_COMPUTER,
  STEP_PHONE,
  STEP_REACH,
  STEP_SCAN,
} from "./phoneWords";

interface MobilePayload {
  serve_mode?: string;
  local_only?: boolean;
  qr_svg?: string;
  qr_target?: string;
  note?: string;
  urls?: Array<{ label: string; url: string }>;
  /** Step 2 on the phone: the Tailscale app, signed in as `login`. */
  phone_app?: { url: string; qr_svg?: string; login?: string };
  /** Set while phone pairing is in force: the QR carries a one-time ticket
   * that dies at `expires_at` (epoch seconds). */
  ticket?: { expires_at: number; ttl_s: number } | null;
  pairing?: boolean;
}

/** Row 4's line under the QR: what scanning it does. */
export function signInHint(data: Pick<MobilePayload, "ticket"> | null): string {
  if (data?.ticket)
    return "This QR signs in one phone, once. It changes after each phone and every 10 minutes; each phone keeps its own sign-in.";
  return "Scanning signs the phone in. Opening a link by hand asks for the access token (Settings → Security).";
}

export type RowState = "ok" | "fail" | "wait";

/** Row 1, from the Tailscale health payload: its state, one plain line, the
 * one command that fixes it (or ""), and whether the full Tailscale card
 * (install guidance, Sign in) belongs under it. */
export function computerRow(
  h: TailscaleHealth | null,
  opts: { caps: boolean; error?: boolean }
): { state: RowState; line: string; fix: string; card: boolean } {
  if (!h) {
    if (!opts.caps || opts.error)
      return { state: "fail", line: "Tailscale isn't on this computer yet.", fix: "", card: true };
    return { state: "wait", line: "Checking Tailscale on this computer…", fix: "", card: false };
  }
  const fix = (h.issues || []).find((i) => i.fix)?.fix || "";
  if (!h.installed) return { state: "fail", line: "Tailscale isn't on this computer yet.", fix: "", card: true };
  if (h.running || h.backend_state === "Running") {
    const who = h.tagged ? "" : h.user ? " — signed in as " + h.user : "";
    return { state: "ok", line: "Tailscale is running on this computer" + who + ".", fix: "", card: false };
  }
  if (h.backend_state === "NeedsLogin" || h.backend_state === "NoState")
    return { state: "fail", line: "Tailscale isn't signed in on this computer.", fix: "", card: true };
  if (h.backend_state === "NeedsMachineAuth")
    return { state: "fail", line: "Tailscale is waiting for an admin to approve this computer.", fix: "", card: true };
  return {
    state: "fail",
    line: fix ? "Tailscale is installed but not running. Start it:" : "Tailscale is installed but not running.",
    fix,
    card: !fix,
  };
}

/** Row 3, from GET /api/mobile: reachable from the phone, or only from here. */
export function reachableRow(data: MobilePayload | null, opts: { caps: boolean }): RowState {
  if (!opts.caps) return "wait";
  if (!data) return "wait";
  return data.local_only ? "fail" : "ok";
}

const GLYPH: Record<RowState, IconName> = { ok: "check", fail: "st-failed", wait: "dot" };

/** One command and its Copy button — the only place a command appears. */
function CopyBox({ text }: { text: string }) {
  return (
    <div className="sl-snippet mobile-fix">
      <pre>{text}</pre>
      <button
        type="button"
        className="btn btn-secondary"
        onClick={() => copyText(text).then((ok) => toast(ok ? "Command copied" : "Copy failed"))}
      >
        Copy
      </button>
    </div>
  );
}

/** A step's status as the chip beside its label: ✓ done, ✗ not yet, • checking
 * (colour only in status icons, SPEC §4.3). */
function StepGlyph({ state }: { state: RowState }) {
  return (
    <span className={"mobile-row-glyph st-" + state} role="img" aria-label={state === "ok" ? "done" : state === "fail" ? "not yet" : "checking"}>
      <Icon name={GLYPH[state]} size={14} />
    </span>
  );
}

/** The iPhone app's App Store page; empty until the app is listed (OD-72:
 * TestFlight first), and then the row says so instead of a dead button. */
export const IPHONE_APP_URL = "";

/** The one sentence under the QR (SPEC §9.3), once an iPhone has paired
 * from the app; until then the browser's (phoneWords). */
export { SCAN_LINE, SCAN_LINE_BROWSER } from "./phoneWords";

export function Mobile(p: ScreenProps) {
  const { data: config } = useConfig();
  const [data, setData] = useState<MobilePayload | null>(null);
  const [error, setError] = useState("");
  const [health, setHealth] = useState<TailscaleHealth | null>(null);
  const [healthErr, setHealthErr] = useState(false);
  // Whether an iPhone has paired from the app: until then the page never
  // speaks of the app (phoneWords).
  const [iphone, setIphone] = useState(false);
  const [reachAsk, setReachAsk] = useState(false);
  const caps = config?.caps?.tailscale !== false;

  const load = useCallback(async () => {
    try {
      setHealth(await api<TailscaleHealth>("/api/tailscale/health"));
      setHealthErr(false);
    } catch {
      setHealthErr(true);
    }
    try {
      setIphone(hasIphone((await listPhones()).phones));
    } catch {
      setIphone(false);
    }
    if (!caps) return;
    try {
      setData(await api<MobilePayload>("/api/mobile"));
      setError("");
    } catch {
      setError("Couldn't load the phone links.");
    }
  }, [caps]);

  useEffect(() => {
    if (p.active) void load();
  }, [p.active, load]);

  // A ticket QR: fetch a fresh one a minute before this one expires.
  const expiresAt = data?.ticket?.expires_at || 0;
  useEffect(() => {
    if (!p.active || !expiresAt) return;
    const t = window.setTimeout(() => void load(), ticketRefreshDelayMs(expiresAt, Date.now() / 1000));
    return () => window.clearTimeout(t);
  }, [p.active, expiresAt, load]);

  // "Let your phone reach this computer": the same one save as Your
  // computers' Make reachable, asked and done here.
  const reach = useMakeReachable(() => void load());
  const letReach = () =>
    void (async () => {
      try {
        await reach.apply({ reach: true });
        setReachAsk(false);
      } catch (e) {
        toast((e as Error).message || "Couldn't save it.");
      }
    })();

  const one = computerRow(health, { caps, error: healthErr });
  const three = reachableRow(data, { caps });
  const ready = one.state === "ok" && three === "ok";
  // MindFlock's own code is on the screen: only then does any line say "scan".
  const qrShown = ready && !!data?.qr_svg;

  return (
    <>
      {/* 1. Get the app (SPEC §9.3): no desktop screen said an app existed. */}
      {/* Until the App Store has it, the card offers what works today, the
          phone's browser, instead of a heading with nothing to get
          (newcomer judge 3, line 16). */}
      <Card id="mobile-get-app" title={IPHONE_APP_URL ? "Get the app" : "On your phone"}>
        <p className="set-hint mobile-needs" id="mobile-needs-tailscale">
          {NEEDS_TAILSCALE}
        </p>
        <Row
          id="mobile-iphone-app"
          label={IPHONE_APP_URL ? "Get MindFlock for iPhone" : "Open MindFlock in your phone's browser"}
          help={IPHONE_APP_URL ? "Or open this page in any phone's browser" : openLine(qrShown, iphone)}
        >
          {IPHONE_APP_URL ? (
            <a className={btnClass("secondary", "sm")} href={IPHONE_APP_URL} target="_blank" rel="noopener noreferrer">
              App Store
            </a>
          ) : null}
        </Row>
      </Card>
      {/* 1–3. What the QR needs first, in the order you do it, each step with its live state. */}
      <Card id="mobile-steps" title={ready ? "Ready" : "Steps"}>
        <Row id="mobile-step-computer" label={STEP_COMPUTER} help={one.line} chips={[<StepGlyph key="s" state={one.state} />]}>
          <span data-phone-step="computer" data-state={one.state} hidden />
        </Row>
        {one.fix && <CopyBox text={one.fix} />}
        {/* The card reads the same GET /api/tailscale/health: install
            guidance per OS, and Sign in. Folded when the row already says
            the one fix. */}
        {one.state !== "ok" &&
          (one.card ? (
            <TailscaleCard active={p.active} untitled onHealth={() => void load()} />
          ) : one.state === "fail" ? (
            <details className="mobile-ts-details">
              <summary>More about Tailscale on this computer</summary>
              <TailscaleCard active={p.active} untitled onHealth={() => void load()} />
            </details>
          ) : null)}
        <PhoneAppRow app={data?.phone_app} />
        <Row
          id="mobile-step-reachable"
          label={STEP_REACH}
          help={
            three === "fail"
              ? REACH_NOT_YET
              : three === "ok"
                ? REACH_OK
                : error
                  ? error
                  : caps
                    ? "Checking…"
                    : "Waits for Tailscale on this computer"
          }
          chips={[<StepGlyph key="s" state={three} />]}
        >
          <span data-phone-step="reachable" data-state={three} hidden />
          {three === "fail" ? (
            // Bound to this computer only: nothing the phone can open. The
            // fix is asked and done here (it restarts MindFlock once).
            <Button size="sm" id="mobile-reach" disabled={reach.busy} onClick={() => setReachAsk(true)}>
              {REACH_BUTTON}
            </Button>
          ) : error ? (
            <Button size="sm" variant="quiet" id="mobile-load-state" onClick={() => void load()}>
              Look again
            </Button>
          ) : null}
        </Row>
        {reachAsk && (
          <Confirm
            id="mobile-reach-confirm"
            title={REACH_TITLE}
            body={REACH_TEXT}
            verb={reach.busy ? (reach.restarting ? "Restarting…" : "Saving…") : REACH_VERB}
            keepLabel="Not now"
            busy={reach.busy}
            onConfirm={letReach}
            onCancel={() => setReachAsk(false)}
          />
        )}
        {reach.timedOut && (
          <p className="set-hint" id="mobile-reach-slow">
            MindFlock is taking long to come back. Reload this page in a minute.
          </p>
        )}
      </Card>
      {/* 4. The QR, once it would open a page that loads. */}
      <Card id="mobile-pair" title={STEP_SCAN} sub="Your phone reaches this computer over Tailscale, a private network">
        <div id="mobile-body" className="mobile-body" data-phone-step="mindflock">
          {!ready || !data ? (
            <p className="set-hint" id="mobile-waiting">
              {SCAN_WAITING}
            </p>
          ) : (
            <>
              {data.qr_svg && (
                // Server-generated segno SVG (trusted). The ONE MindFlock QR:
                // it encodes the shared phone link once this computer
                // advertises it, else this computer's own URL.
                <div id="mobile-qr" dangerouslySetInnerHTML={{ __html: data.qr_svg }} />
              )}
              <div className="mobile-qr-text">
                {qrShown && (
                  <p id="mobile-scan-line">
                    <strong>{scanLine(iphone)}</strong>
                  </p>
                )}
                {data.note && <p className="set-hint">{data.note}</p>}
                <p className="set-hint" id="mobile-sign-in-hint">
                  {signInHint(data)}
                </p>
                <UrlList urls={phoneUrls(data.urls)} />
              </div>
            </>
          )}
        </div>
      </Card>
      {/* Each phone signs in on its own, and is signed out here. */}
      <PhonePairing active={p.active} onChange={load} />
      {/* Notifications to the iPhone app: on or not, each phone's last
          problem, Send a test, and the relay under More options. Only once
          an iPhone has paired from the app: the app is not out yet. */}
      {iphone && <PhonePush active={p.active} />}
      {/* Voice used to live here; the mic and old links still scroll to this. */}
      <p className="set-hint voice-moved" id="mobile-voice">
        Voice has its own page:{" "}
        <button type="button" className="linklike" data-goto-screen="voice" onClick={() => p.gotoScreen("voice")}>
          Settings → Voice
        </button>
        .
      </p>
    </>
  );
}

/** Row 2: Tailscale on the phone, signed in to the same account — without it
 * the MindFlock QR (row 4) opens a URL that just hangs. Its QR is the app
 * download, said so on its face so it is never taken for MindFlock's. */
export function PhoneAppRow({ app }: { app?: MobilePayload["phone_app"] }) {
  const url = app?.url || "https://tailscale.com/download";
  return (
    <>
      <Row
        id="mobile-step-tailscale"
        label={STEP_PHONE}
        help={app?.login ? "Install the Tailscale app and sign in as " + app.login : "Install the Tailscale app and sign in with this computer's account"}
      >
        <span data-phone-step="tailscale" hidden />
        <a className={btnClass("quiet", "sm")} href={url} target="_blank" rel="noopener noreferrer">
          {url.replace(/^https:\/\//, "")}
        </a>
      </Row>
      {app?.qr_svg && (
        // Server-generated segno SVG (trusted): the app-store link, not
        // MindFlock — said so beside it, so it is never taken for MindFlock's.
        <div className="mobile-app-qr">
          <div className="qr-card ts-app-qr" dangerouslySetInnerHTML={{ __html: app.qr_svg }} />
          <p className="set-hint">This QR gets the Tailscale app, not MindFlock.</p>
        </div>
      )}
    </>
  );
}

/** The URLs a phone can open: never this computer's own loopback ("Local",
 * http://127.0.0.1/m) — on the phone that is the phone itself, so listing it
 * under "Scan to open MindFlock" only offered a link that can't work. */
export function phoneUrls(urls: Array<{ label: string; url: string }> | undefined): Array<{ label: string; url: string }> {
  return (urls || []).filter((u) => {
    try {
      const h = new URL(u.url).hostname;
      return !(h === "localhost" || h === "[::1]" || h.startsWith("127."));
    } catch {
      return true;
    }
  });
}

/** Label/URL pairs in one grid, so every label shares a column and long URLs
 * wrap inside their own cell (stacked under the label when narrow). */
export function UrlList({ urls }: { urls: Array<{ label: string; url: string }> }) {
  if (!urls.length) return null;
  const plain = urls.some((u) => /^http:\/\//i.test(u.url));
  return (
    <>
      <dl className="mobile-urls">
        {urls.map((u) => (
          <div className="mobile-url-row" key={u.url}>
            <dt className="set-label">{u.label}</dt>
            <dd>
              <a href={u.url} target="_blank" rel="noopener noreferrer">
                {u.url}
              </a>
            </dd>
          </div>
        ))}
      </dl>
      {plain && (
        <p className="set-hint" id="mobile-urls-https">
          {URLS_HTTPS_HINT}
        </p>
      )}
    </>
  );
}

/** Under a URL list with a plain-http link: a phone browser gives no page
 * on http a microphone, so voice needs one of the https links. */
export const URLS_HTTPS_HINT = "Voice needs an https link: a phone browser gives an http:// page no microphone.";
