/** Add a computer (SPEC §13.1.2, T-145): one dialog, one code, one question.
 *
 *   ┌ Add a computer ─────────────────────────────────────── × ┐
 *   │ On the other computer, open MindFlock and choose          │
 *   │ Join your flock, or run  mindflock join 4F7K-92QD          │
 *   │ ┌──────────────────────────────────────────────────────┐ │
 *   │ │ 4F7K-92QD                                     [Copy]  │ │
 *   │ │ Good for 10 minutes                                   │ │
 *   │ └──────────────────────────────────────────────────────┘ │
 *   │ Not installed there yet? This installs MindFlock and joins│
 *   │ ◌ Waiting for the other computer…                         │
 *   │ Add over SSH… for a server with no screen · Your phone…   │
 *   └───────────────────────────────────────────────────────────┘
 *
 * then, in the same dialog, once the other computer is in:
 *
 *   mac-studio joined.
 *   Can it take sessions when this computer runs short of memory or CPU?
 *                                          [Not now] [Yes, it can ↵]
 *
 * The code is the existing own-computer code (POST /api/fleet/invite —
 * backend core/fleet: single use, 10 minutes, guessing limited) and the
 * other computer redeems it the existing way. Closing the dialog before
 * anyone joined takes the code back (DELETE /api/fleet/invite), so a code
 * nobody is waiting for is not left lying about. The answer is the per-
 * computer "Can take sessions" switch (placement targets[device].takes,
 * T-104): nothing is switched on without "Yes, it can"; Not now (and × or
 * Esc on the question) records the answer as no, so the question is not
 * asked again in Needs you.
 *
 * Doors: the Devices popover, Settings › Your computers (the button on the
 * section head), the Move to submenu, Finish setting up › Another computer —
 * each calls `openAddComputer()`; `AddComputerHost` (mounted once in App)
 * draws it over whatever is open. */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api, ApiError } from "../../api/client";
import type { FleetInvite, FleetStatus } from "../../api/types";
import { Icon } from "../../icons";
import { copyText } from "../../lib/clipboard";
import {
  ADD_TITLE,
  GOOD_FOR,
  NOT_INSTALLED,
  TAKES_LATER,
  TAKES_QUESTION,
  WAITING,
  joinCommand,
  joinedSince,
} from "../../lib/joinFlock";
import { openSettings } from "../../lib/openSettings";
import { placementApi } from "../../lib/placement";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import "./addComputer.css";

// --- Open / close: one dialog for every door ----------------------------------

let isOpen = false;
const listeners = new Set<() => void>();
function setOpen(v: boolean): void {
  if (isOpen === v) return;
  isOpen = v;
  listeners.forEach((l) => l());
}

/** Open Add a computer (every door calls this). */
export function openAddComputer(): void {
  setOpen(true);
}

export function useAddComputerOpen(): boolean {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => isOpen,
    () => isOpen
  );
}

/** Mounted once (App): draws the dialog while it is open. */
export function AddComputerHost() {
  const open = useAddComputerOpen();
  return open ? <AddComputer onClose={() => setOpen(false)} /> : null;
}

// --- The dialog ---------------------------------------------------------------

/** How often the dialog looks for the other computer while it waits. */
export const WAIT_POLL_MS = 2000;

interface Joined {
  device: string;
  host: string;
}

export function AddComputer({ onClose, inline }: { onClose(): void; inline?: boolean }) {
  const [invite, setInvite] = useState<FleetInvite | null>(null);
  const [error, setError] = useState("");
  const [joined, setJoined] = useState<Joined | null>(null);
  const [copied, setCopied] = useState("");
  const [line, setLine] = useState("");
  const [nowSec, setNowSec] = useState(() => Date.now() / 1000);
  const [saving, setSaving] = useState(false);
  const joinedRef = useRef(false);

  const makeCode = useCallback(async () => {
    setError("");
    setInvite(null);
    setLine("");
    try {
      setInvite(await api<FleetInvite>("/api/fleet/invite", { json: {} }));
    } catch (e) {
      setError(e instanceof ApiError || e instanceof Error ? e.message : "Couldn't make a code.");
    }
  }, []);

  useEffect(() => {
    void makeCode();
  }, [makeCode]);

  // The one line for a computer with nothing installed (pinned to this
  // computer's version: backend core/bootstrap).
  useEffect(() => {
    if (!invite) return;
    let live = true;
    api<{ line: string }>("/api/fleet/bootstrap", { json: { code: invite.code } })
      .then((b) => live && setLine(String(b?.line || "")))
      .catch(() => {
        /* the code alone still works */
      });
    return () => {
      live = false;
    };
  }, [invite]);

  // Waiting: look for the other computer until it is in, or the code ran out.
  const since = invite ? invite.expires_at - 600 : 0;
  const expired = !!invite && nowSec >= invite.expires_at;
  useEffect(() => {
    if (!invite || joined || expired) return;
    let live = true;
    const look = async () => {
      if (document.hidden) return;
      try {
        const st = await api<FleetStatus>("/api/fleet");
        const hit = live ? joinedSince(st, since) : null;
        if (hit) {
          joinedRef.current = true;
          setJoined({ device: hit.device, host: hit.host || hit.device });
        }
      } catch {
        /* the next look tries again */
      }
    };
    const t = window.setInterval(() => {
      setNowSec(Date.now() / 1000);
      void look();
    }, WAIT_POLL_MS);
    return () => {
      live = false;
      window.clearInterval(t);
    };
  }, [invite, joined, expired, since]);

  // Closed before anyone joined: the code is taken back.
  useEffect(
    () => () => {
      if (!joinedRef.current) void api("/api/fleet/invite", { method: "DELETE" }).catch(() => {});
    },
    []
  );

  const copy = async (what: "code" | "line", text: string) => {
    if (await copyText(text)) {
      setCopied(what);
      window.setTimeout(() => setCopied((c) => (c === what ? "" : c)), 1500);
    }
  };

  /** The one question's answer: "Can take sessions" for that computer. */
  const answer = async (yes: boolean) => {
    if (!joined || saving) return;
    setSaving(true);
    const device = joined.device;
    try {
      await api("/api/placement/takes/" + encodeURIComponent(device), { json: { answer: yes ? "yes" : "no" } });
    } catch (e) {
      // Not asked about yet (the question is raised when its report first
      // arrives): set the switch itself, which also settles the question.
      if (e instanceof ApiError && e.status === 404) {
        await placementApi.saveSettings({ targets: { [device]: { takes: yes } } }).catch(() => {});
      }
    }
    setSaving(false);
    onClose();
  };

  if (joined) {
    return (
      // Its own instance (key): focus starts afresh, never on the code's
      // Copy. Not now is the default: ×, Esc and Not now say no, and Enter
      // never says yes (noEnter); only a click on Yes, it can does.
      <Dialog
        key="joined"
        size="M"
        className="addc"
        title={ADD_TITLE}
        onCancel={() => void answer(false)}
        cancelLabel="Not now"
        verb={{ label: "Yes, it can", onRun: () => void answer(true), disabled: saving, noEnter: true }}
        inline={inline}
      >
        <div className="addc-body" data-phase="joined">
          <p className="addc-p" id="addc-joined">
            <strong>{joined.host} joined.</strong>
          </p>
          <div className="addc-box addc-q">
            <span className="addc-ok" aria-hidden="true">
              <Icon name="check" size={14} />
            </span>
            <div>
              <p className="addc-qline">{TAKES_QUESTION}</p>
              <p className="addc-muted">{TAKES_LATER}</p>
            </div>
          </div>
          <div className="addc-what">
            <span>
              <strong>Yes, it can:</strong> when this computer runs short, sessions move to {joined.host} at their next
              pause.
            </span>
            <span>
              <strong>Not now:</strong> it runs only what you start or move there.
            </span>
          </div>
        </div>
      </Dialog>
    );
  }

  const local = invite?.warning === "local_only";
  return (
    <Dialog size="M" className="addc" title={ADD_TITLE} onCancel={onClose} inline={inline}>
      <div className="addc-body" data-phase="code">
        {error ? (
          <div className="addc-box addc-col" role="alert">
            <p className="addc-p">Couldn't make a code: {error}</p>
            <div>
              <Button size="sm" onClick={() => void makeCode()}>
                Make a code
              </Button>
            </div>
          </div>
        ) : !invite ? (
          <p className="addc-muted" aria-busy="true">
            Making a code…
          </p>
        ) : (
          <>
            <p className="addc-p">
              On the other computer, open MindFlock and choose <strong>Join your flock</strong>, or run{" "}
              <code className="addc-cmd">{joinCommand(invite.code)}</code>
            </p>
            <div className="addc-box">
              <div className="addc-grow">
                <div className="addc-code" id="addc-code" aria-label="The code">
                  {invite.code}
                </div>
                <div className="addc-muted">{expired ? "This code ran out." : GOOD_FOR}</div>
              </div>
              {expired ? (
                <Button onClick={() => void makeCode()}>Make a new code</Button>
              ) : (
                <Button icon={copied === "code" ? "check" : "copy"} onClick={() => void copy("code", joinCommand(invite.code))}>
                  {copied === "code" ? "Copied" : "Copy"}
                </Button>
              )}
            </div>
            {local ? (
              <div className="addc-box addc-col" role="status">
                <p className="addc-p">
                  Your other computers can't reach this one yet: it only listens on this computer. Make it reachable
                  first, in Settings › Your computers.
                </p>
                <div>
                  <Button size="sm" onClick={() => openSettings("devices")}>
                    Open Your computers
                  </Button>
                </div>
              </div>
            ) : null}
            {line && !expired ? (
              <div className="addc-what">
                <span className="addc-row">
                  <span className="addc-grow">{NOT_INSTALLED}</span>
                  <Button size="sm" icon={copied === "line" ? "check" : "copy"} onClick={() => void copy("line", line)}>
                    {copied === "line" ? "Copied" : "Copy"}
                  </Button>
                </span>
                <pre className="addc-line">{line.replace(" | ", " \\\n  | ")}</pre>
              </div>
            ) : null}
            {!expired ? (
              <p className="addc-wait" role="status">
                <span className="btn-spin" aria-hidden="true" /> {WAITING}
              </p>
            ) : null}
          </>
        )}
        <div className="addc-links">
          <Button
            variant="quiet"
            size="sm"
            title="For a server with no screen"
            onClick={() => {
              onClose();
              openSettings("devicessh");
            }}
          >
            Add over SSH… <span className="addc-muted">for a server with no screen</span>
          </Button>
          <Button
            variant="quiet"
            size="sm"
            onClick={() => {
              onClose();
              openSettings("mobile");
            }}
          >
            Your phone…
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
