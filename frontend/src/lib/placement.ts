/** Placement across your devices (docs/placement.md): types for the
 * `/api/placement/*` answers and the words the UI shows for them.
 *
 * The decision itself is the server's (backend/web/core/placement.py): the
 * New dialog asks `POST /api/placement/decide` while it is open, shows the
 * pick and its one sentence ("Auto → ML-Rig-2023: has a GPU, 22 GB free"),
 * and sends `place: "auto"` with the create; the server decides again at
 * Create (the reports may have moved) and says where it went in the 202's
 * `placement`. */

import { api, ApiError } from "../api/client";
import type { Instance } from "../api/types";
import { errMsg } from "./format";
import { toast } from "./toast";

export interface PlacementCandidate {
  device: string;
  label: string;
  here: boolean;
  eligible: boolean;
  excluded: string;
  score: number | null;
  factors?: Array<[number, string]>;
  /** Another computer's switches, on a decide answer (backend placement.decide). */
  takes?: boolean;
  always_on?: boolean;
}

export interface PlacementDecision {
  device: string;
  here: boolean;
  label: string;
  reason: string;
  why: string;
  blocked: boolean;
  active?: boolean;
  fell_back?: boolean;
  candidates: PlacementCandidate[];
  needs?: {
    repo_name?: string;
    gpu?: boolean;
    heavy?: boolean;
    creds?: string[];
    why?: string[];
  };
}

export interface GpuInfo {
  present: boolean;
  on: boolean | null;
  kind: string;
  devices: Array<{ name: string; vram_mb: number | null; used_mb: number | null; util_pct: number | null }>;
  why: string;
}

export interface CapabilityReport {
  v: number;
  device: string;
  host: string;
  label: string;
  tags: string[];
  os: { system: string; wsl: boolean; arch: string };
  cpu: { cores: number | null };
  ram_mb: number | null;
  headroom: {
    /** `util_pct`: the machine's CPU use (absent from an older device). */
    cpu: { level: string; free_cores: number | null; util_pct?: number | null };
    /** `available_mb` / `level`: the machine's memory (absent from an older
     * device); `free_mb` is what is free above the launch gate's reserve. */
    memory: { free_mb: number | null; reserve_mb: number; available_mb?: number | null; level?: string };
    room_for: number | null;
    /** Why there is no room, one line (core/launch_gate room_words): only
     * with `room_for` 0, from a MindFlock that says it. */
    room_words?: string;
    heavy: Array<{ title: string }>;
    source?: string;
    /** Free disk space where MindFlock keeps its work (core/disk_space.py):
     * level ok / low / critical / unknown; `where` "this disk" or "Windows
     * drive C:". Null or absent: an older MindFlock that doesn't say. */
    disk?: {
      free_mb: number | null;
      total_mb: number | null;
      level: string;
      where: string;
      /** Inside WSL: what Linux's disk file holds that Linux no longer uses,
       * when 20 GB or more; else null. */
      held_mb?: number | null;
    } | null;
  };
  gpu: GpuInfo;
  power: { battery: boolean; on_battery: boolean | null; percent: number | null };
  seat: { here: boolean; why: string };
  agents: Array<{ name: string; installed: boolean; signed_in: boolean | null }>;
  accounts: Array<{ id: string; label: string; provider: string }>;
  usage: { claude?: { percent_used: number | null; window: string } };
  repos: Array<{ key: string; name: string }>;
  creds: {
    aws_profiles?: string[];
    gh?: boolean;
    docker?: boolean;
    docker_running?: boolean;
    gcloud?: string[];
    azure?: boolean;
    kube?: boolean;
  };
  tools: string[];
  rules: { stays: string[]; hints: Record<string, unknown> };
  sessions: { total: number; by_repo: Record<string, number> };
  auto?: string;
  at: number;
}

export interface PeerEntry {
  device: string;
  host: string;
  ok: boolean;
  stale: boolean;
  supported: boolean;
  rtt_ms: number | null;
  error: string;
  fetched_at?: number;
  offline_since?: number;
  report: CapabilityReport | null;
}

export interface PlacementDevices {
  self: CapabilityReport;
  peers: PeerEntry[];
  auto: "on" | "off";
  auto_move: "off" | "ask" | "on";
  active: boolean;
}

export interface RepoRule {
  pin: string;
  stays: boolean;
  gpu: boolean;
  heavy: boolean;
  creds: string[];
  prefer: string;
}

export interface PlacementSettings {
  auto: "on" | "off";
  auto_move: "off" | "ask" | "on";
  seat: "auto" | "yes" | "no";
  label: string;
  tags: string[];
  repos: Record<string, RepoRule>;
}

export interface PlacementLogRow {
  at: number;
  kind: string;
  session: string;
  device: string;
  reason: string;
  [k: string]: unknown;
}

export interface MoveProposal {
  id: string;
  title: string;
  device: string;
  label: string;
  reason: string;
  at: number;
}

/** The select's value for Auto (a device key can never be this: MagicDNS
 * labels have no colon). */
export const AUTO = ":auto";

/** What the Runs on line under the picker says for a decision. `pending`:
 * still asking. Pure — the vitest pins it. */
/** The task text Auto weighs: the full form's prompt once it has one, else
 * what is typed in page 1's "What do you want to work on?" box (which is
 * where most tasks are typed). */
export function autoTaskText(prompt: string, describe: string): string {
  return prompt.trim() ? prompt : describe;
}

/** What the create will ask for that only this device can honour (its
 * flags, account, model, folder, base branch, provisioning), sent with the
 * New dialog's question: the server keeps such a start here and says why,
 * so the line names the device Create will really use. Mirrors what
 * newSessionSubmit's body carries (an empty flag list asks for nothing). */
export function askedHereBody(p: {
  launchArgs: string[];
  profileId: string;
  profileModel: string;
  general: boolean;
  provision: boolean;
  inPlace: boolean;
  initRepo: boolean;
  baseBranch: string;
}): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (p.launchArgs.length) out.launch_args = p.launchArgs;
  if (p.profileId) out.profile_id = p.profileId;
  if (p.profileModel.trim()) out.profile_model = p.profileModel.trim();
  if (p.general) return out;
  if (p.provision) {
    out.provisioned = true;
    return out;
  }
  if (p.inPlace) out.in_place = true;
  if (p.initRepo) out.init_repo = true;
  if (p.baseBranch.trim() && !p.inPlace) out.base_branch = p.baseBranch.trim();
  return out;
}

/** A move the server could not fully check (409 `unchecked` with `ask`: a
 * fence or a prompt box it can't read) → the question to put to the person
 * ("Couldn't check … Move it anyway?"); null for any other failure. */
export function uncheckedAsk(err: unknown): string | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const b = (err.body || {}) as { code?: string; ask?: boolean; error?: string };
  if (b.code !== "unchecked" || !b.ask) return null;
  return b.error || "Some of it couldn't be checked. Move it anyway?";
}

export function autoLine(d: PlacementDecision | null, pending = false): string {
  if (pending && !d) return "Auto — choosing…";
  if (!d) return "Auto — picks the best computer when you press Create";
  const r = (d.reason || "").trim();
  if (r) return r;
  return d.here ? "Auto → this computer" : `Auto → ${d.label || d.device}`;
}

/** The toast after a create that Auto sent elsewhere, or "" when it stayed
 * here (nothing worth saying) — unless it fell back, which is worth saying. */
export function placedToast(p: PlacementDecision | null | undefined): string {
  if (!p) return "";
  if (p.fell_back) return p.reason.replace(/^Auto → /, "Started here: ");
  if (p.here) return "";
  return p.reason.replace(/^Auto → /, "Started on ");
}

/** The toast after a move: "Moved build-api to ML-Rig-2023 — has a GPU".
 * When that computer already had a session of that name, the copy there
 * took a free one, and the toast says so: "Moved acme-api to mac-mini as
 * acme-api-2 (mac-mini already has an acme-api)". */
export function movedToast(d: { title?: string; device?: string; label?: string; auto?: boolean; reason?: string; remote_title?: string }): string {
  const where = d.label || d.device || "another computer";
  const why = (d.reason || "").replace(/^Auto → [^:]*: ?/, "").trim();
  const renamed = !!d.title && !!d.remote_title && d.remote_title !== d.title;
  const head =
    "Moved " +
    (d.title || "the session") +
    " to " +
    where +
    (renamed ? " as " + d.remote_title + " (" + where + " already has a session named " + d.title + ")" : "") +
    (d.auto ? " (this computer was overloaded)" : "");
  return why && why !== "moved by hand" ? head + " — " + why : head;
}

/** The name a session moved to `where` takes there: its own, else the first
 * free "<name>-2", "<name>-3"… (names are unique on one computer, so a
 * name in use there cannot be kept; the server steps the same way). `taken`
 * is that computer's names. */
export function nameThere(name: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  if (!used.has(name)) return name;
  for (let n = 2; ; n++) if (!used.has(name + "-" + n)) return name + "-" + n;
}

/** What Bring back says before it, when this computer has a session of
 * that name by now; "" when the name is free here. */
export function comeBackLine(name: string, taken: Iterable<string>): string {
  const here = nameThere(name, taken);
  return here === name || !name ? "" : "This computer already has a session named " + name + ": it comes back as " + here + ".";
}

/** What a move's menu says before the move, when the computer it goes to
 * already has a session of that name; "" when the name is free there. */
export function nameThereLine(name: string, where: string, taken: Iterable<string>): string {
  const there = nameThere(name, taken);
  return there === name ? "" : where + " already has a session named " + name + ": this one will be " + there + " there.";
}

/** The proposal toast: "build-api would run better on Mac mini: …". */
export function proposalToast(d: { title?: string; device?: string; label?: string; reason?: string }): string {
  const where = d.label || d.device || "another computer";
  const why = (d.reason || "").replace(/^Auto → [^:]*: ?/, "").trim();
  return "This computer is overloaded. Move " + (d.title || "a session") + " to " + where + "?" + (why ? " " + why : "");
}

/** GB for a device line: one decimal under 10 GB ("9.1"), whole above ("31"). */
function lineGb(mb: number): string {
  const gb = mb / 1024;
  return gb < 9.95 ? gb.toFixed(1) : String(Math.round(gb));
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** A device's one line — its card headline in Settings → Your devices →
 * Placement and its row under "Your other devices" in the Mem popover:
 * "8 cores · CPU 23% · 9.1 of 16 GB free". The CPU's use where the report
 * has it, else its level's word ("CPU calm" / "CPU busy"); memory as
 * available of total once the device reports both. An older device's
 * report (no `util_pct` / `available_mb`) reads what it has, as before:
 * "8 cores · 25 GB · CPU busy · 6 GB free". */
export function capsHeadline(r: CapabilityReport | null | undefined): string {
  if (!r) return "no report yet";
  const bits: string[] = [];
  if (r.cpu?.cores) bits.push(`${r.cpu.cores} cores`);
  const cpu = r.headroom?.cpu;
  const lvl = cpu?.level;
  const util = num(cpu?.util_pct);
  const mem = r.headroom?.memory;
  const avail = num(mem?.available_mb);
  const ram = num(r.ram_mb);
  const full = ram != null && ram > 0 && avail != null;
  if (ram && !full) bits.push(`${Math.round(ram / 1024)} GB`);
  if (util != null) {
    const hot = lvl === "busy" || lvl === "overloaded" ? ` (${lvl})` : "";
    bits.push(`CPU ${Math.round(Math.max(0, Math.min(100, util)))}%${hot}`);
  } else if (lvl && lvl !== "unknown") bits.push(lvl === "ok" ? "CPU calm" : `CPU ${lvl}`);
  if (full) {
    const short = mem?.level === "low" || mem?.level === "critical" ? ` (memory ${mem.level})` : "";
    bits.push(`${lineGb(Math.min(avail, ram))} of ${lineGb(ram)} GB free${short}`);
  } else {
    const free = num(mem?.free_mb);
    if (free != null) bits.push(`${Math.round(free / 1024)} GB free`);
  }
  return bits.join(" · ");
}

/** Another device's line, from this server's last pull of its report:
 * "not reporting" when there is no report, the last pull failed, or the
 * report is older than the server's stale line — never old numbers shown as
 * now's. */
export function peerHeadline(p: PeerEntry | null | undefined): string {
  if (!p || !p.report || p.stale || !p.ok) return "not reporting";
  return capsHeadline(p.report) || "reporting, no numbers";
}

/** The value beside a card's "GPU" label: "RTX 4090, 24 GB" /
 * "switched off" / "none". */
export function gpuLine(g: GpuInfo | null | undefined): string {
  if (!g || !g.present) return "none";
  if (g.on === false) return "switched off";
  return (g.why || g.kind || "yes").replace(/^GPU:\s*/i, "");
}

/** "on battery (41%)" / "plugged in" / "" (no battery). */
export function powerLine(p: CapabilityReport["power"] | null | undefined): string {
  if (!p || !p.battery) return "";
  if (p.on_battery) return p.percent != null ? `on battery (${p.percent}%)` : "on battery";
  return "plugged in";
}

/** Credential NAMES a device has, as chips. */
export function credChips(c: CapabilityReport["creds"] | null | undefined): string[] {
  if (!c) return [];
  const out: string[] = [];
  for (const p of c.aws_profiles || []) out.push(`aws:${p}`);
  if (c.gh) out.push("gh");
  if (c.docker_running) out.push("docker");
  else if (c.docker) out.push("docker (not running)");
  for (const g of c.gcloud || []) out.push(`gcloud:${g}`);
  if (c.azure) out.push("azure");
  if (c.kube) out.push("kube");
  return out;
}

/** One decision-log row as a sentence with its time. */
export function logLine(r: PlacementLogRow): string {
  const what: Record<string, string> = {
    place: "Placed",
    "place.received": "Arrived",
    "move.started": "Moving",
    "move.done": "Moved",
    "move.rolled_back": "Move rolled back",
    "move.refused": "Move refused",
    "move.proposed": "Proposed a move",
    "move.dismissed": "Move dismissed",
    "move.undone": "Moved back",
    "move.undo_failed": "Move back failed",
    "offload.skipped": "Offload skipped",
  };
  const head = what[r.kind] || r.kind;
  const who = [r.session, r.device ? `→ ${r.device}` : ""].filter(Boolean).join(" ");
  return `${head}${who ? " " + who : ""}: ${r.reason}`;
}

export const placementApi = {
  devices: () => api<PlacementDevices>("/api/placement/devices"),
  refresh: () => api<PlacementDevices>("/api/placement/refresh", { method: "POST" }),
  decide: (body: Record<string, unknown>) => api<PlacementDecision>("/api/placement/decide", { json: body }),
  settings: () => api<PlacementSettings>("/api/placement/settings"),
  saveSettings: (patch: Partial<PlacementSettings> | Record<string, unknown>) =>
    api<PlacementSettings>("/api/placement/settings", { method: "PUT", json: patch }),
  log: (limit = 50) => api<{ rows: PlacementLogRow[] }>(`/api/placement/log?limit=${limit}`),
  proposals: () => api<{ proposals: MoveProposal[] }>("/api/placement/proposals"),
  accept: (id: string, uncheckedOk = false) =>
    api(`/api/placement/proposals/${encodeURIComponent(id)}/accept`, {
      method: "POST",
      json: uncheckedOk ? { unchecked_ok: true } : {},
    }),
  dismiss: (id: string) => api(`/api/placement/proposals/${encodeURIComponent(id)}/dismiss`, { method: "POST" }),
  undo: (id: string, uncheckedOk = false) =>
    api(`/api/placement/moves/${encodeURIComponent(id)}/undo`, {
      method: "POST",
      json: uncheckedOk ? { unchecked_ok: true } : {},
    }),
  cancelArrival: (title: string) =>
    api<{ ok: boolean; from?: string }>(`/api/instances/${encodeURIComponent(title)}/handoff/cancel`, { method: "POST" }),
  movableAgents: () => api<{ by_itself: string[]; by_hand: string[] }>("/api/placement/movable-agents"),
  repoKey: (path: string) => api<{ key: string }>(`/api/placement/repo-key?path=${encodeURIComponent(path)}`),
  /** A person's move (the memory popover's Move to mac-mini): the server
   * keeps it until the session's next pause (backend core/move_wait,
   * POST …/move-to), the same path as the session menu's Move to ›, so the
   * row shows the same line on every window and the phone. */
  handoff: (title: string, device: string, uncheckedOk = false) =>
    api<{ move?: Instance["move"] }>(`/api/instances/${encodeURIComponent(title)}/move-to`, {
      json: uncheckedOk ? { device, unchecked_ok: true } : { device },
    }),
};

/** Run a move the person asked for (accept a proposal, Move it back). When
 * the server couldn't check something and asks (409 `unchecked`, lib
 * uncheckedAsk), the same question as the Move dialog goes up with "Move
 * anyway", which runs it again with `uncheckedOk`. Never throws. */
export async function moveWithAsk(
  run: (uncheckedOk: boolean) => Promise<unknown>,
  done: string,
  failed: string
): Promise<void> {
  const again = () =>
    void run(true).then(
      () => toast(done),
      (e) => toast(failed + errMsg(e), { error: true })
    );
  try {
    await run(false);
    toast(done);
  } catch (e) {
    const q = uncheckedAsk(e);
    if (!q) {
      toast(failed + errMsg(e), { error: true });
      return;
    }
    toast(q, { duration: 30000, error: false, action: { label: "Move anyway", onClick: again } });
  }
}

/** The rail's line for a session moved HERE and still held for its sender
 * (backend core/placement_handoff row_state): "arriving from mac-mini", and
 * what Cancel move does. `closing`: the sender is closing the original now —
 * too late to cancel, so the surfaces show "closing…" in place of Cancel
 * move. Null otherwise. */
export function arrivingLine(
  inst: Partial<Instance> | undefined
): { text: string; title: string; closing: boolean } | null {
  const h = inst?.handoff;
  if (!h || !h.receiving) return null;
  const from = h.from || "another computer";
  if (h.closing)
    return {
      text: "arriving from " + from,
      closing: true,
      title: from + " is closing the original now; its agent starts here on its brief as soon as it has. Too late to cancel the move.",
    };
  return {
    text: "arriving from " + from,
    closing: false,
    title:
      "Being moved here from " +
      from +
      ": its agent starts on its brief once " +
      from +
      " closes the original. Cancel move keeps the brief here, parked, and lets you type into it now — the original may still be running on " +
      from +
      ".",
  };
}

/** Cancel move, on a session arriving here: the person at this device only. */
export async function cancelArrival(title: string): Promise<void> {
  try {
    const r = await placementApi.cancelArrival(title);
    toast(
      "Move cancelled: " +
        title +
        "'s brief waits here, parked. The original may still be running on " +
        (r.from || "the other computer") +
        " — check there."
    );
  } catch (e) {
    // Too late: the sender started closing the original (409 code
    // "closing") — the server's own words say so.
    const b = e instanceof ApiError && e.status === 409 ? (e.body as { code?: string; error?: string } | null) : null;
    if (b?.code === "closing" && b.error) toast(b.error, { error: true });
    else toast("Couldn't cancel the move: " + errMsg(e), { error: true });
  }
}

/** Settings → Placement: which agents a session moves with BY ITSELF (an
 * automatic move, an accepted proposal, Move it back with no question) and
 * which only by hand — the CLIs whose prompt box MindFlock can't read, so a
 * move asks first rather than risk text typed and not sent. `label` names a
 * CLI (lib/agentNames). */
export function movableLine(
  m: { by_itself: string[]; by_hand: string[] } | null | undefined,
  label: (name: string) => string = (n) => n
): { text: string; title: string } | null {
  if (!m) return null;
  const mine = (m.by_itself || []).map(label);
  const hand = (m.by_hand || []).map(label);
  const list = (xs: string[]) =>
    xs.length <= 1 ? xs.join("") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1];
  const text =
    (mine.length ? "Sessions of " + list(mine) + " can move by themselves. " : "") +
    (hand.length
      ? (mine.length ? "Every other agent" : "Every agent") +
        " moves only by hand: MindFlock can't read its prompt box, so a move asks you first (Move anyway)."
      : "");
  return { text, title: hand.length ? "Only by hand: " + list(hand) : "" };
}
