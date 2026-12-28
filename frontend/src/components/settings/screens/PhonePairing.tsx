/** Settings → Your phone → "Each phone signs in on its own" (screen key
 * "mobile", under the four steps): the switch for paired phones and the list
 * of phones that paired (backend/web/core/mobile_access.py; docs/web-api.md
 * "Paired phones").
 *
 * Off (the default) the QR carries this computer's access token, as it always
 * did, and every phone that scans it shares that one sign-in. On (and the
 * sign-in gate on, Settings → Security) the QR carries a one-time ticket: it
 * signs in ONE phone, once, within 10 minutes, and that phone keeps a sign-in
 * of its own, listed here with its name and when it was last seen, and
 * signed out alone. The switch is this computer's own (never synced) and
 * only a person at a browser can flip it — never an agent or the CLI.
 *
 * Signing a phone out asks once, inline (the desktop app has no
 * window.confirm). */

import { useCallback, useEffect, useState } from "react";
import {
  getPairing,
  listPhones,
  renamePhone,
  revokePhone,
  setPairing,
  type PairedPhone,
  type PairingState,
} from "../../../api/phones";
import { toast } from "../../../lib/toast";
import { Icon } from "../../../icons";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { SECURITY_PAGE } from "./phoneWords";

/** The switch's words (exported for tests). */
export const PAIRING_LABEL = "A sign-in for each phone";
export const PAIRING_NOTE =
  "The QR signs in one phone, once, within 10 minutes. Each phone keeps its own sign-in, which you can sign out here without signing out the others. Off: the QR carries this computer's access token, so every phone shares one sign-in.";

/** The switch's help line before the state is read. */
export const PAIRING_HELP = "Each phone keeps its own sign-in, signed out here alone";

/** How often the list refreshes while the screen is open and pairing is on. */
export const PHONES_POLL_MS = 10_000;

/** "just now", "5 minutes ago", "3 hours ago", "2 days ago", "never". */
export function lastSeenText(lastSeen: number, nowS: number): string {
  if (!lastSeen) return "never";
  const s = Math.max(0, nowS - lastSeen);
  if (s < 60) return "just now";
  const unit = (n: number, w: string) => n + " " + w + (n === 1 ? "" : "s") + " ago";
  if (s < 3600) return unit(Math.floor(s / 60), "minute");
  if (s < 86400) return unit(Math.floor(s / 3600), "hour");
  return unit(Math.floor(s / 86400), "day");
}

/** One line under the switch: what is in force right now. */
export function pairingStatusText(st: PairingState): string {
  if (!st.enabled) return "Off: all your phones share this computer's one access token.";
  if (!st.auth_enabled)
    return "On, but sign-in is off on this computer (" + SECURITY_PAGE + "), so phones need no sign-in at all. It takes effect when sign-in is on.";
  const n = st.phones;
  return "On. " + (n === 0 ? "No phone has paired yet." : n === 1 ? "1 phone paired." : n + " phones paired.");
}

/** When to fetch the QR again so it never shows a dead ticket: a minute
 * before it expires (the server hands out the same ticket until then), and
 * never sooner than 5 s from now. `expiresAt` and `nowS` in epoch seconds. */
export function ticketRefreshDelayMs(expiresAt: number, nowS: number): number {
  return Math.max(5_000, Math.round((expiresAt - nowS - 55) * 1000));
}

const nowS = () => Date.now() / 1000;

export function PhonePairing({ active, onChange }: { active: boolean; onChange: () => void }) {
  const [st, setSt] = useState<PairingState | null>(null);
  const [phones, setPhones] = useState<PairedPhone[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    try {
      const next = await getPairing();
      setSt(next);
      const list = await listPhones();
      setPhones(list.phones || []);
      setErr("");
    } catch (e) {
      setErr((e as Error).message || "Couldn't load the paired phones.");
    }
  }, []);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  // A phone that pairs spends the QR's ticket: the list notices, and the
  // screen fetches a fresh QR (onChange).
  const count = phones.length;
  useEffect(() => {
    if (!active || !st?.live) return;
    const t = window.setInterval(() => {
      listPhones()
        .then((list) => {
          const next = list.phones || [];
          setPhones(next);
          if (next.length !== count) onChange();
        })
        .catch(() => {});
    }, PHONES_POLL_MS);
    return () => window.clearInterval(t);
  }, [active, st?.live, count, onChange]);

  const flip = (on: boolean) => {
    setBusy(true);
    setPairing(on)
      .then((next) => {
        setSt(next);
        onChange();
        toast(
          on
            ? next.live
              ? "Each phone now gets its own sign-in. Scan the new QR on each phone."
              : "Saved. It takes effect when sign-in is on (" + SECURITY_PAGE + ")."
            : "Phones sign in with the access token again. Paired phones are signed out until you turn this back on."
        );
      })
      .catch((e: Error) => toast("Couldn't change phone sign-ins: " + e.message))
      .finally(() => setBusy(false));
  };

  return (
    <Card id="mobile-pairing" className="phone-pairing" title="Phones signed in">
      <Row id="mobile-pairing-row" label={PAIRING_LABEL} help={st ? pairingStatusText(st) : PAIRING_HELP}>
        <Switch checked={!!st?.enabled} disabled={busy || st === null} onChange={flip} />
      </Row>
      <p className="set-hint devices-card-note" id="mobile-pairing-note">
        {PAIRING_NOTE}
      </p>
      {err && (
        <Row id="mobile-pairing-error" label="Couldn't read the phones" help={err}>
          <Button size="sm" variant="quiet" onClick={() => void load()}>
            Read them again
          </Button>
        </Row>
      )}
      {phones.length > 0 ? (
        <PhoneList
          phones={phones}
          now={nowS()}
          inForce={!!st?.live}
          onChanged={(next) => {
            setPhones(next);
            void load();
          }}
        />
      ) : (
        <Row id="mobile-phones-none" label="None yet" help="A phone shows up here once it has scanned the code" />
      )}
    </Card>
  );
}

/** The paired phones: name, last seen, Rename, Sign out (asks once, inline). */
export function PhoneList({
  phones,
  now,
  inForce,
  onChanged,
}: {
  phones: PairedPhone[];
  now: number;
  inForce: boolean;
  onChanged: (next: PairedPhone[]) => void;
}) {
  const [editing, setEditing] = useState("");
  const [draft, setDraft] = useState("");
  const [asking, setAsking] = useState("");

  const save = (p: PairedPhone) => {
    const name = draft.trim();
    if (!name || name === p.name) {
      setEditing("");
      return;
    }
    renamePhone(p.id, name)
      .then((r) => {
        setEditing("");
        onChanged(phones.map((x) => (x.id === p.id ? { ...x, name: r.phone.name } : x)));
      })
      .catch((e: Error) => toast("Couldn't rename it: " + e.message));
  };
  const signOut = (p: PairedPhone) => {
    revokePhone(p.id)
      .then(() => {
        setAsking("");
        toast(p.name + " is signed out. Scan a new QR on it to sign it in again.");
        onChanged(phones.filter((x) => x.id !== p.id));
      })
      .catch((e: Error) => toast("Couldn't sign it out: " + e.message));
  };

  return (
    <div className="phone-list" id="mobile-phones">
      {!inForce && (
        <p className="set-hint devices-card-note" id="mobile-phones-paused">
          These phones can't sign in while the switch or sign-in is off.
        </p>
      )}
      {phones.map((p) => (
        <div className="phone-list-row" key={p.id} data-phone={p.id}>
          {editing === p.id ? (
            <Row label={"Rename " + p.name}>
              <input
                type="text"
                className="voice-chip-input"
                aria-label={"New name for " + p.name}
                maxLength={40}
                value={draft}
                autoFocus
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") save(p);
                  if (e.key === "Escape") setEditing("");
                }}
              />
              <Button size="sm" onClick={() => save(p)}>
                Save
              </Button>
              <Button size="sm" variant="quiet" onClick={() => setEditing("")}>
                Cancel
              </Button>
            </Row>
          ) : (
            <Row
              label={
                <span className="phone-list-name">
                  <Icon name="phone" size={14} /> {p.name}
                </span>
              }
              help={asking === p.id ? "Sign out " + p.name + "?" : "Last seen " + lastSeenText(p.last_seen, now) + (p.via === "old-link" ? " · moved from an old link" : "")}
            >
              {asking === p.id ? (
                <span className="phone-list-ask" role="group" aria-label={"Sign out " + p.name + "?"}>
                  <Button size="sm" variant="danger" onClick={() => signOut(p)}>
                    Sign out
                  </Button>
                  <Button size="sm" variant="quiet" onClick={() => setAsking("")}>
                    Keep
                  </Button>
                </span>
              ) : (
                <span className="phone-list-acts">
                  <Button
                    size="sm"
                    variant="quiet"
                    onClick={() => {
                      setAsking("");
                      setDraft(p.name);
                      setEditing(p.id);
                    }}
                  >
                    Rename
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => {
                      setEditing("");
                      setAsking(p.id);
                    }}
                  >
                    Sign out…
                  </Button>
                </span>
              )}
            </Row>
          )}
        </div>
      ))}
    </div>
  );
}
