/** Settings › Your phone › "Notifications to the app": whether the iPhone
 * app gets notifications from this computer (backend/web/addons/
 * notify_app.py, core/push_sender.py; docs/web-api.md `GET /api/mobile/push`).
 *
 *   Notifications to the MindFlock app   the switch (`notifications.app_push`)
 *                                        with one line on what it is doing
 *   each phone paired from the app       its last problem in plain words, or
 *                                        the version message, or when one
 *                                        last went; Send a test, its result
 *                                        beside the button
 *   More options                         the push relay's address
 *                                        (`notifications.app_push_relay`)
 *                                        and "What the push relay sees",
 *                                        word for word
 *
 * No relay address ships with 1.0, so "not set up yet" is the normal state:
 * it is said calmly and nothing on the card reads as an error. The server
 * sends no key, token, uid or push address, and nothing here asks for one. */

import { useCallback, useEffect, useState, type KeyboardEvent } from "react";
import { listPhones, type PairedPhone } from "../../../api/phones";
import {
  getPushStatus,
  phonePushWords,
  pushSetUp,
  pushStateLine,
  RELAY_SEES,
  RELAY_SEES_TITLE,
  sendPushTest,
  testResultWords,
  type PushPhone,
  type PushStatus,
  type PushTest,
} from "../../../api/phonePush";
import { useSettings } from "../useSettings";
import { lastSeenText } from "./PhonePairing";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import "./phonePush.css";

/** The phones the card lists: those paired from the app (`kind: "app"`);
 * every phone when the list of kinds could not be read. A phone page in a
 * browser never gets these notifications. */
export function appPhones(status: PushStatus | null, paired: PairedPhone[] | null): PushPhone[] {
  const rows = status?.phones || [];
  if (!paired) return rows;
  const app = new Set(paired.filter((p) => p.kind === "app").map((p) => p.id));
  return rows.filter((r) => app.has(r.phone_id));
}

/** Why Send a test can't be pressed for `p` ("" when it can). */
export function testBlocked(status: PushStatus | null, p: PushPhone): string {
  if (!status || !pushSetUp(status)) return "Works once notifications to the app are set up";
  if (!status.on) return "Notifications to the app are off";
  if (!status.relay_set) return status.relay_problem;
  if (status.elsewhere) return status.elsewhere;
  if (!p.push) return p.last_problem || "This phone was paired without notifications";
  return "";
}

/** The fold's one line. */
export const PUSH_MORE_SUMMARY = "The push relay's address, and what the relay sees";

const nowS = () => Date.now() / 1000;

export function PhonePush({ active }: { active: boolean }) {
  const { get, saveField } = useSettings();
  const [status, setStatus] = useState<PushStatus | null>(null);
  const [paired, setPaired] = useState<PairedPhone[] | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setStatus(await getPushStatus());
      setFailed(false);
    } catch {
      setFailed(true);
    }
    try {
      setPaired((await listPhones()).phones || []);
    } catch {
      setPaired(null);
    }
  }, []);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  // The address field: the saved value, committed on blur or Enter.
  const saved = String(get("notifications", "app_push_relay") ?? "");
  const [relay, setRelay] = useState(saved);
  useEffect(() => setRelay(saved), [saved]);
  const commitRelay = async () => {
    if (relay.trim() === saved) return;
    await saveField("notifications", "app_push_relay", relay.trim());
    void load();
  };

  const phones = appPhones(status, paired);
  const line = failed ? "Couldn't read whether notifications to the app are on" : pushStateLine(status) || "Checking…";

  return (
    <Card
      id="phone-push-card"
      title="Notifications to the app"
      more={{
        summary: PUSH_MORE_SUMMARY,
        children: (
          <>
            <Row
              id="phone-push-relay"
              setting="notifications.app_push_relay"
              label="Push relay address"
              help={status?.relay_problem || "Notifications to the app go through it. Empty: nothing is sent"}
            >
              <Field
                id="phone-push-relay-field"
                className="set-text"
                value={relay}
                autoComplete="off"
                spellCheck={false}
                placeholder="none set"
                onChange={setRelay}
                onBlur={() => void commitRelay()}
                onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
              />
            </Row>
            <div className="phone-push-sees" id="phone-push-sees">
              <p className="phone-push-sees-title">{RELAY_SEES_TITLE}</p>
              <p>{RELAY_SEES}</p>
            </div>
          </>
        ),
      }}
    >
      <Row id="phone-push" setting="notifications.app_push" label="Notifications to the MindFlock app" help={line}>
        <Switch
          id="phone-push-toggle"
          checked={!!status?.on}
          disabled={!status}
          onChange={async (want) => {
            await saveField("notifications", "app_push", want);
            void load();
          }}
        />
      </Row>
      {status && !phones.length ? (
        <Row id="phone-push-none" label="No iPhone with the app is paired yet" help="Pair one with the QR above, from the MindFlock app" />
      ) : null}
      {phones.map((p) => (
        <PhoneRow key={p.phone_id} phone={p} status={status} onTested={load} />
      ))}
    </Card>
  );
}

function PhoneRow({ phone, status, onTested }: { phone: PushPhone; status: PushStatus | null; onTested(): void }) {
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<PushTest | null>(null);
  const [err, setErr] = useState("");
  const blocked = testBlocked(status, phone);
  const words = testResultWords(result, err);
  const { help, note } = phonePushWords(phone, (ts) => lastSeenText(ts, nowS()), pushSetUp(status));
  return (
    <div className="phone-push-phone">
      <Row id={"phone-push-" + phone.phone_id} label={phone.name || "iPhone"} help={help || undefined}>
        {words ? (
          <span className={"phone-push-result" + (result?.ok ? " is-ok" : "")} role="status">
            {words}
          </span>
        ) : null}
        {phone.push ? (
          <Button
            size="sm"
            className="phone-push-test"
            disabled={testing || !!blocked}
            title={blocked || "One harmless notification to this phone"}
            onClick={async () => {
              setTesting(true);
              setResult(null);
              setErr("");
              try {
                setResult(await sendPushTest(phone.phone_id));
              } catch (e) {
                setErr((e as Error).message || "It didn't go.");
              }
              setTesting(false);
              onTested();
            }}
          >
            {testing ? "Sending…" : "Send a test"}
          </Button>
        ) : null}
      </Row>
      {note ? <p className="set-hint phone-push-note">{note}</p> : null}
    </div>
  );
}
