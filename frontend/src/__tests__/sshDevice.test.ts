import { describe, expect, it } from "vitest";
import {
  sshAction,
  sshLine,
  sshPollMs,
  sshTargetLabel,
  sshWarn,
  targetProblem,
  type SshDevice,
} from "../lib/sshDevice";

const step = { state: "pending", text: "", output: "", at: 0 };
const base: SshDevice = {
  id: "me-box",
  target: "me@box",
  ssh_port: null,
  remote_port: 8765,
  local_port: 0,
  device: "",
  state: "new",
  text: "not checked yet",
  fix: "",
  next: "probe",
  running: "",
  steps: { probe: step, install: step, start: step, forward: step, pair: step },
  assess: {},
  started: "",
  forward: { state: "stopped", text: "", retry_in: 0, adopted: false, local: "" },
};

describe("Add over SSH — the one button a device offers", () => {
  it("asks to confirm only what changes the other computer", () => {
    expect(sshAction({ ...base, next: "probe" })).toMatchObject({ step: "probe", changesRemote: false });
    expect(sshAction({ ...base, next: "install" })).toMatchObject({
      step: "install",
      changesRemote: true,
      label: "Install MindFlock there…",
    });
    expect(sshAction({ ...base, next: "install", assess: { installed: true } })?.label).toBe(
      "Update MindFlock there…"
    );
    expect(sshAction({ ...base, next: "start" })).toMatchObject({ step: "start", changesRemote: true });
    expect(sshAction({ ...base, next: "pair" })).toMatchObject({ step: "pair", label: "Connect", changesRemote: false });
    expect(sshAction({ ...base, next: "forward" })?.step).toBe("pair");
  });

  it("offers nothing while a step runs or when there is nothing to do", () => {
    expect(sshAction({ ...base, running: "install" })).toBeNull();
    expect(sshAction({ ...base, next: "" })).toBeNull();
  });
});

describe("Add over SSH — honest lines", () => {
  it("says what runs, else the server's words", () => {
    expect(sshLine({ ...base, running: "install" })).toMatch(/Installing MindFlock there/);
    expect(sshLine({ ...base, state: "host_key", text: "host key isn't accepted" })).toBe("host key isn't accepted");
  });

  it("warns on states that need the person", () => {
    for (const s of ["host_key", "auth_failed", "unreachable", "install_failed", "forward_down", "remote_control_off", "no_python"]) {
      expect(sshWarn({ ...base, state: s })).toBe(true);
    }
    for (const s of ["new", "needs_install", "needs_start", "needs_pair", "paired"]) {
      expect(sshWarn({ ...base, state: s })).toBe(false);
    }
  });

  it("polls fast only while something moves", () => {
    expect(sshPollMs(null)).toBe(0);
    expect(sshPollMs({ ssh: true, devices: [] })).toBe(0);
    expect(sshPollMs({ ssh: true, devices: [{ ...base, running: "probe" }] })).toBe(1500);
    expect(
      sshPollMs({ ssh: true, devices: [{ ...base, forward: { ...base.forward, state: "retrying" } }] })
    ).toBe(3000);
    expect(sshPollMs({ ssh: true, devices: [base] })).toBe(15000);
  });

  it("labels the target with its port", () => {
    expect(sshTargetLabel(base)).toBe("me@box");
    expect(sshTargetLabel({ ...base, ssh_port: 2222 })).toBe("me@box (port 2222)");
  });
});

describe("Add over SSH — the target check before the server's", () => {
  it("accepts ssh targets", () => {
    for (const t of ["box", "me@box", "me@10.0.0.7", "me@box.example.com", "alias_1", " me@box "]) {
      expect(targetProblem(t)).toBe("");
    }
  });
  it("refuses options and shell bits", () => {
    for (const t of ["", "-oProxyCommand=id", "me@box id", "me@box;id", "$(id)@box", "me@box\nx", "me@-x"]) {
      expect(targetProblem(t)).not.toBe("");
    }
  });
});
