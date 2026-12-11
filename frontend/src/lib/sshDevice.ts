/** Add a device over SSH (docs/devices.md "Add a device over SSH"): the
 * shapes of `/api/devices/ssh` and the pure helpers Settings → Your devices
 * → Add over SSH uses for its lines and buttons. */

export type SshStepName = "probe" | "install" | "start" | "forward" | "pair";

export const SSH_STEPS: SshStepName[] = ["probe", "install", "start", "forward", "pair"];

export interface SshStep {
  /** pending | running | ok | failed */
  state: string;
  text: string;
  /** The remote output's tail (install/start), or the probe's facts. */
  output: string;
  at: number;
}

export interface SshForward {
  /** stopped | wanted | starting | up | no_server | retrying */
  state: string;
  text: string;
  retry_in: number;
  adopted: boolean;
  local: string;
}

export interface SshAssess {
  supported?: boolean;
  installed?: boolean;
  running?: boolean;
  start_how?: "service" | "background";
  update?: boolean;
  version?: string;
}

export interface SshDevice {
  id: string;
  target: string;
  ssh_port: number | null;
  remote_port: number;
  local_port: number;
  /** Its device key once paired ("" before). */
  device: string;
  /** new | needs_install | needs_start | needs_pair | paired | forward_down |
   * unreachable | host_key | host_key_changed | auth_failed | unsupported |
   * no_python | install_failed | start_failed | remote_control_off |
   * pair_failed | no_ssh | failed */
  state: string;
  text: string;
  /** The exact command to run by hand once (host key, login), or "". */
  fix: string;
  /** The step to offer next ("" = nothing to do). */
  next: SshStepName | "";
  running: SshStepName | "";
  steps: Record<SshStepName, SshStep>;
  assess: SshAssess;
  /** What this flow started there: service | background | "". */
  started: string;
  forward: SshForward;
}

export interface SshStatus {
  /** ssh is installed on this computer. */
  ssh: boolean;
  devices: SshDevice[];
}

export interface SshPlanStep {
  name: SshStepName;
  what: string;
  changes_remote: boolean;
  command: string;
  script: string;
}

export interface SshPlan {
  target: string;
  steps: SshPlanStep[];
}

export const SSH_ADD_LABEL = "Add over SSH";
export const SSH_ADD_HINT =
  "For a Linux or Mac computer you can already ssh into (your keys, your ~/.ssh/config). " +
  "MindFlock checks it, installs or starts MindFlock there only when you press the button that " +
  "says so, and reaches it through an ssh forward — no Tailscale needed. It never asks for a password.";

const STEP_LABEL: Record<SshStepName, string> = {
  probe: "Check",
  install: "Install",
  start: "Start",
  forward: "Forward",
  pair: "Pair",
};

export function stepLabel(name: SshStepName): string {
  return STEP_LABEL[name] || name;
}

/** States that need the person (shown as a warning). */
const WARN = new Set([
  "unreachable",
  "host_key",
  "host_key_changed",
  "auth_failed",
  "unsupported",
  "no_python",
  "install_failed",
  "start_failed",
  "remote_control_off",
  "pair_failed",
  "forward_down",
  "no_ssh",
  "failed",
]);

export function sshWarn(d: SshDevice): boolean {
  return WARN.has(d.state);
}

/** The line under a device: what is running now, else the server's words. */
export function sshLine(d: SshDevice): string {
  if (d.running) {
    const words: Record<SshStepName, string> = {
      probe: "Checking over ssh…",
      install: "Installing MindFlock there — this can take a few minutes…",
      start: "Starting MindFlock there…",
      forward: "Opening the forward…",
      pair: "Pairing…",
    };
    return words[d.running];
  }
  return d.text || d.state;
}

export interface SshAction {
  step: SshStepName;
  label: string;
  /** Runs something on the other computer: confirm first, showing it. */
  changesRemote: boolean;
}

/** The one button a device offers next (null: nothing to press). */
export function sshAction(d: SshDevice): SshAction | null {
  if (d.running || !d.next) return null;
  switch (d.next) {
    case "probe":
      return { step: "probe", label: "Check again", changesRemote: false };
    case "install":
      return {
        step: "install",
        label: d.assess?.installed ? "Update MindFlock there…" : "Install MindFlock there…",
        changesRemote: true,
      };
    case "start":
      return { step: "start", label: "Start MindFlock there…", changesRemote: true };
    case "forward":
    case "pair":
      return { step: "pair", label: "Connect", changesRemote: false };
    default:
      return null;
  }
}

/** Poll fast while a step runs or the forward is retrying, else slowly. */
export function sshPollMs(st: SshStatus | null): number {
  if (!st) return 0;
  if (st.devices.some((d) => d.running)) return 1500;
  if (st.devices.some((d) => d.forward.state === "retrying" || d.forward.state === "starting")) return 3000;
  return st.devices.length ? 15000 : 0;
}

/** "ssh -p 2222 me@box" style label for a row. */
export function sshTargetLabel(d: Pick<SshDevice, "target" | "ssh_port">): string {
  return d.ssh_port ? `${d.target} (port ${d.ssh_port})` : d.target;
}

/** Client-side check before asking the server (the server checks again). */
export function targetProblem(raw: string): string {
  const s = raw.trim();
  if (!s) return "Type what you'd type after ssh, like me@my-mac";
  if (s.startsWith("-")) return "An SSH target can't start with '-'";
  // eslint-disable-next-line no-control-regex
  if (/[\s\u0000-\u001f\u007f]/.test(s)) return "No spaces in an SSH target";
  if (!/^(?:[A-Za-z0-9_][A-Za-z0-9._-]{0,63}@)?[A-Za-z0-9_][A-Za-z0-9._:-]{0,252}$/.test(s))
    return "Use user@host, a host name, an IP address or an alias from your ~/.ssh/config";
  return "";
}
