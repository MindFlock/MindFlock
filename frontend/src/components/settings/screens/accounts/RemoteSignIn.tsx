/** Accounts on your other computers (SPEC §13.2, OD-28).
 *
 * A card in Settings › Accounts & limits listing your other computers. On
 * one that can take it, "Add a Claude Code account…" opens a two-step
 * dialog: the account's name, then the sign-in — Claude Code's own login
 * running ON that computer, its terminal shown here
 * (WS /api/remote-login/{ref}/terminal). Only the terminal's text comes
 * here: the login lands in that computer's account folder, nothing is copied
 * to this one. It ends by itself when the account is signed in, when the
 * link drops and after 15 minutes; closing the dialog ends it too, and an
 * account that did not sign in is removed there again.
 *
 * A computer whose MindFlock is older says "Open <name>'s settings to add an
 * account there." */

import { useEffect, useRef, useState } from "react";
import { api } from "../../../../api/client";
import type { Device } from "../../../../api/types";
import { Icon } from "../../../../icons";
import { useWsTerm } from "../../../../lib/wsTerm";
import { useDevices } from "../../../../state/queries";
import { termStateText } from "../../../dialogs/AgentSignIn";
import { Button } from "../../../ui/Button";
import { Card } from "../../../ui/Card";
import { Dialog } from "../../../ui/Dialog";
import { Field } from "../../../ui/Field";
import { Row } from "../../../ui/Row";
import {
  computerLine,
  computerName,
  otherComputers,
  remoteTerminalPath,
  waitLine,
  type RemoteSignInState,
} from "./remoteSignInModel";
import "./AddAccount.css";

/** The card: one row per other computer of yours. Nothing when there is none. */
export function OtherComputers() {
  const devices = useDevices();
  const [adding, setAdding] = useState<Device | null>(null);
  const rows = otherComputers(devices.data?.devices || []);
  if (!rows.length) return null;
  return (
    <Card
      title="Accounts on your other computers"
      sub="Sign in there from here. The login stays on that computer."
      id="accounts-other-computers"
    >
      {rows.map((d) => {
        const line = computerLine(d);
        return (
          <Row
            key={d.device}
            id={"acct-computer-" + d.device}
            label={computerName(d)}
            help={line.kind === "add" ? "Its own Claude Code accounts sign in on it" : line.text}
          >
            {line.kind === "add" && (
              <Button size="sm" icon="plus" id={"acct-remote-add-" + d.device} onClick={() => setAdding(d)}>
                Add a Claude Code account…
              </Button>
            )}
          </Row>
        );
      })}
      {adding && <RemoteSignIn device={adding} onClose={() => setAdding(null)} />}
    </Card>
  );
}

/** The dialog: name the account, then sign it in on that computer. */
export function RemoteSignIn({ device, onClose }: { device: Device; onClose(): void }) {
  const name = computerName(device);
  const [label, setLabel] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [signIn, setSignIn] = useState<RemoteSignInState | null>(null);
  const open = signIn?.state === "open";
  // Closing the dialog (or the tab) while it is open ends it there.
  const live = useRef<string>("");
  live.current = open && signIn ? signIn.ref : "";
  useEffect(
    () => () => {
      if (live.current) void api("/api/remote-login/" + live.current + "/close", { method: "POST" }).catch(() => {});
    },
    [],
  );

  const start = async () => {
    setBusy(true);
    setError("");
    try {
      setSignIn(
        await api<RemoteSignInState>("/api/remote-login", {
          method: "POST",
          json: { device: device.device, agent: "claude", label: label.trim() },
        }),
      );
    } catch (err) {
      setError((err as Error).message || "Couldn't open the sign-in there.");
    } finally {
      setBusy(false);
    }
  };

  const close = async () => {
    if (open && signIn) {
      live.current = "";
      await api("/api/remote-login/" + signIn.ref + "/close", { method: "POST" }).catch(() => {});
    }
    onClose();
  };

  return (
    <Dialog
      size="M"
      title={"Add a Claude Code account on " + name}
      purpose={signIn ? "Step 2 of 2 · Sign in on " + name : "Step 1 of 2 · Name"}
      onCancel={() => void close()}
      cancelLabel={signIn && !open ? "Close" : "Cancel"}
      verb={
        !signIn
          ? { label: "Next", onRun: () => void start(), disabled: busy || !label.trim() }
          : { label: "Done", onRun: () => void close(), disabled: open }
      }
      className="add-acct"
    >
      {!signIn && (
        <div className="add-acct-step" data-step="name">
          <Row label="Name" help={"How it shows in " + name + "'s lists and on its sessions"}>
            <Field id="remote-acct-name" value={label} onChange={setLabel} placeholder="Work" autoComplete="off" />
          </Row>
          <p className="add-acct-note">
            The sign-in runs on {name}. Only its terminal shows here: the login stays on {name}, and nothing is copied to
            this computer.
          </p>
        </div>
      )}
      {signIn && <SignInThere signIn={signIn} onState={setSignIn} />}
      {error && (
        <p className="add-acct-error" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}

/** Step 2: the sign-in's terminal on that computer, and how it ended. */
function SignInThere({ signIn, onState }: { signIn: RemoteSignInState; onState(s: RemoteSignInState): void }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const state = useWsTerm(hostRef, remoteTerminalPath(signIn.ref), true);
  const conn = termStateText(state);
  const open = signIn.state === "open";

  // Ask how it is going while it is open (and once more as the terminal
  // closes, which is how a finished sign-in usually shows first).
  useEffect(() => {
    if (!open) return;
    let gone = false;
    const look = async () => {
      try {
        const s = await api<RemoteSignInState>("/api/remote-login/" + signIn.ref);
        if (!gone) onState(s);
      } catch {
        /* asked again in a moment */
      }
    };
    const t = setInterval(() => void look(), 1500);
    if (state === "disconnected") void look();
    return () => {
      gone = true;
      clearInterval(t);
    };
  }, [open, signIn.ref, state, onState]);

  return (
    <div className="add-acct-step" data-step="signin">
      <p className="add-acct-lede">
        Claude Code runs on {signIn.name}. Open the link it prints, sign in with the account you want as {signIn.label},
        then paste the code it shows back into the terminal.
      </p>
      <p
        className={"add-acct-status is-" + (open ? "wait" : signIn.state === "signed_in" ? "ok" : "same")}
        id="remote-acct-status"
        role="status"
      >
        {signIn.state === "signed_in" && (
          <>
            <Icon name="check" size={12} />{" "}
          </>
        )}
        {open ? waitLine(signIn.name, signIn.left) : signIn.text}
      </p>
      {open && conn && <p className="add-acct-hint">{conn}</p>}
      {/* Hidden once it is over: the window on that computer is gone, and
          its terminal would only say so. The line above says what happened. */}
      <div className="add-acct-term login-term-dark" ref={hostRef} id="remote-acct-term" hidden={!open} />
    </div>
  );
}
