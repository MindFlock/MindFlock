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

export interface PlacementCandidate {
  device: string;
  label: string;
  here: boolean;
  eligible: boolean;
  excluded: string;
  score: number | null;
  factors?: Array<[number, string]>;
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
    cpu: { level: string; free_cores: number | null };
    memory: { free_mb: number | null; reserve_mb: number };
    room_for: number | null;
    heavy: Array<{ title: string }>;
    source?: string;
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
  if (!d) return "Auto — picks the best device when you press Create";
  const r = (d.reason || "").trim();
  if (r) return r;
  return d.here ? "Auto → this device" : `Auto → ${d.label || d.device}`;
}

/** The toast after a create that Auto sent elsewhere, or "" when it stayed
 * here (nothing worth saying) — unless it fell back, which is worth saying. */
export function placedToast(p: PlacementDecision | null | undefined): string {
  if (!p) return "";
  if (p.fell_back) return p.reason.replace(/^Auto → /, "Started here: ");
  if (p.here) return "";
  return p.reason.replace(/^Auto → /, "Started on ");
}

/** The toast after a move: "Moved build-api to ML-Rig-2023 — has a GPU". */
export function movedToast(d: { title?: string; device?: string; label?: string; auto?: boolean; reason?: string }): string {
  const where = d.label || d.device || "another device";
  const why = (d.reason || "").replace(/^Auto → [^:]*: ?/, "").trim();
  const head = "Moved " + (d.title || "the session") + " to " + where + (d.auto ? " (this computer was overloaded)" : "");
  return why && why !== "moved by hand" ? head + " — " + why : head;
}

/** The proposal toast: "build-api would run better on Mac mini: …". */
export function proposalToast(d: { title?: string; device?: string; label?: string; reason?: string }): string {
  const where = d.label || d.device || "another device";
  const why = (d.reason || "").replace(/^Auto → [^:]*: ?/, "").trim();
  return "This computer is overloaded. Move " + (d.title || "a session") + " to " + where + "?" + (why ? " " + why : "");
}

/** A device card's one-line headline: "8 cores · 25 GB · CPU busy · 6 GB free". */
export function capsHeadline(r: CapabilityReport | null | undefined): string {
  if (!r) return "no report yet";
  const bits: string[] = [];
  if (r.cpu?.cores) bits.push(`${r.cpu.cores} cores`);
  if (r.ram_mb) bits.push(`${Math.round(r.ram_mb / 1024)} GB`);
  const lvl = r.headroom?.cpu?.level;
  if (lvl && lvl !== "unknown") bits.push(lvl === "ok" ? "CPU calm" : `CPU ${lvl}`);
  const free = r.headroom?.memory?.free_mb;
  if (typeof free === "number") bits.push(`${Math.round(free / 1024)} GB free`);
  return bits.join(" · ");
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
  accept: (id: string) => api(`/api/placement/proposals/${encodeURIComponent(id)}/accept`, { method: "POST" }),
  dismiss: (id: string) => api(`/api/placement/proposals/${encodeURIComponent(id)}/dismiss`, { method: "POST" }),
  undo: (id: string) => api(`/api/placement/moves/${encodeURIComponent(id)}/undo`, { method: "POST" }),
  repoKey: (path: string) => api<{ key: string }>(`/api/placement/repo-key?path=${encodeURIComponent(path)}`),
  handoff: (title: string, device: string, uncheckedOk = false) =>
    api<{ state: string }>(`/api/instances/${encodeURIComponent(title)}/handoff`, {
      json: uncheckedOk ? { device, unchecked_ok: true } : { device },
    }),
};
