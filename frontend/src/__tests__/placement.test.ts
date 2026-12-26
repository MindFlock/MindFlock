import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import {
  askedHereBody,
  uncheckedAsk,
  autoLine,
  capsHeadline,
  credChips,
  gpuLine,
  autoTaskText,
  peerHeadline,
  placedToast,
  type CapabilityReport,
  type PeerEntry,
  type GpuInfo,
  type PlacementDecision,
} from "../lib/placement";

function decision(p: Partial<PlacementDecision>): PlacementDecision {
  return {
    device: "",
    here: true,
    label: "this computer",
    reason: "",
    why: [],
    needs: {},
    candidates: [],
    blocked: false,
    ...p,
  } as PlacementDecision;
}

describe("Runs on = Auto: the line under the picker", () => {
  it("always says something, before and while it decides", () => {
    expect(autoLine(null)).toBe("Auto — picks the best computer when you press Create");
    expect(autoLine(null, true)).toBe("Auto — choosing…");
  });

  it("shows the server's reason verbatim: where, and why", () => {
    const d = decision({
      device: "rig",
      here: false,
      label: "ML-Rig-2023",
      reason: "Auto → ML-Rig-2023: has a GPU (24 GB), keeps heavy work off laptop, where you are",
    });
    expect(autoLine(d)).toBe("Auto → ML-Rig-2023: has a GPU (24 GB), keeps heavy work off laptop, where you are");
  });

  it("names the device even without a reason", () => {
    expect(autoLine(decision({ here: true }))).toBe("Auto → this computer");
    expect(autoLine(decision({ here: false, device: "mac", label: "Mac mini" }))).toBe("Auto → Mac mini");
  });
});

describe("the toast after Create", () => {
  it("says where it started and why when Auto sent it elsewhere", () => {
    const d = decision({ here: false, device: "mac", label: "Mac mini", reason: "Auto → Mac mini: 10 free cores" });
    expect(placedToast(d)).toBe("Started on Mac mini: 10 free cores");
  });

  it("stays quiet when it stayed here as planned", () => {
    expect(placedToast(decision({ reason: "Auto → this computer: 6 free cores" }))).toBe("");
    expect(placedToast(null)).toBe("");
  });

  it("says so when the picked device could not take it", () => {
    const d = decision({ here: true, fell_back: true, reason: "Auto → this computer: Mac mini could not take it (timed out)" });
    expect(placedToast(d)).toBe("Started here: this computer: Mac mini could not take it (timed out)");
  });
});

describe("what Auto weighs", () => {
  it("is the page-1 box until the full form has a prompt", () => {
    // Page 1 is where most tasks are typed: the line must follow it.
    expect(autoTaskText("", "run the full test suite")).toBe("run the full test suite");
    expect(autoTaskText("  ", "run the full test suite")).toBe("run the full test suite");
    expect(autoTaskText("train the model", "old words")).toBe("train the model");
  });
});

describe("device cards", () => {
  it("names a GPU that is there but switched off", () => {
    const off = { present: true, on: false, kind: "nvidia", devices: [], why: "driver loaded, no GPU answering" } as GpuInfo;
    expect(gpuLine(off)).toBe("switched off");
    expect(gpuLine({ ...off, present: false, on: false })).toBe("none");
    // It sits beside a "GPU" label: the model, never "GPU: GPU …".
    expect(gpuLine({ ...off, on: true, why: "GPU: NVIDIA RTX 5070, 8 GB" })).toBe("NVIDIA RTX 5070, 8 GB");
  });

  it("lists credential NAMES only", () => {
    const creds = {
      aws_profiles: ["default", "prod"],
      gh: true,
      docker: true,
      docker_running: true,
      gcloud: [],
      azure: false,
      kube: false,
    } as CapabilityReport["creds"];
    expect(credChips(creds)).toEqual(["aws:default", "aws:prod", "gh", "docker"]);
    expect(credChips({ ...creds, docker_running: false })).toContain("docker (not running)");
  });

  it("headline", () => {
    const r = {
      cpu: { cores: 8 },
      ram_mb: 25 * 1024,
      headroom: { cpu: { level: "busy", free_cores: 1 }, memory: { free_mb: 6 * 1024 } },
    } as unknown as CapabilityReport;
    expect(capsHeadline(r)).toBe("8 cores · 25 GB · CPU busy · 6 GB free");
  });
});

describe("a device's one line (Placement card, Mem popover's other devices)", () => {
  const mac = (cpu: Record<string, unknown>, memory: Record<string, unknown>, ram_mb: number | null = 16 * 1024) =>
    ({ cpu: { cores: 10 }, ram_mb, headroom: { cpu, memory } }) as unknown as CapabilityReport;
  const peer = (report: CapabilityReport | null, p: Partial<PeerEntry> = {}): PeerEntry => ({
    device: "mac-mini",
    host: "Mac mini",
    ok: true,
    stale: false,
    supported: true,
    rtt_ms: 12,
    error: "",
    report,
    ...p,
  });

  it("full numbers: cores, CPU use, available of total", () => {
    const r = mac({ level: "ok", free_cores: 7, util_pct: 23 }, { free_mb: 7000, available_mb: 9.1 * 1024, level: "ok" });
    expect(capsHeadline(r)).toBe("10 cores · CPU 23% · 9.1 of 16 GB free");
    expect(peerHeadline(peer(r))).toBe("10 cores · CPU 23% · 9.1 of 16 GB free");
  });

  it("names a hot CPU and short memory beside the numbers", () => {
    const r = mac({ level: "overloaded", util_pct: 97.6 }, { available_mb: 0.8 * 1024, level: "critical" }, 64 * 1024);
    expect(capsHeadline(r)).toBe("10 cores · CPU 98% (overloaded) · 0.8 of 64 GB free (memory critical)");
  });

  it("level only: no CPU percentage reads the level's word", () => {
    expect(capsHeadline(mac({ level: "ok", util_pct: null }, { available_mb: 12 * 1024 }))).toBe("10 cores · CPU calm · 12 of 16 GB free");
    expect(capsHeadline(mac({ level: "busy" }, { available_mb: 12 * 1024 }))).toBe("10 cores · CPU busy · 12 of 16 GB free");
  });

  it("no memory: an older Mac without a memory reading says cores and CPU only", () => {
    const r = mac({ level: "ok", free_cores: 10 }, { free_mb: null, reserve_mb: 0 }, null);
    expect(capsHeadline(r)).toBe("10 cores · CPU calm");
  });

  it("an older device without the new fields reads as before", () => {
    const r = mac({ level: "busy", free_cores: 1 }, { free_mb: 6 * 1024 }, 25 * 1024);
    expect(capsHeadline(r)).toBe("10 cores · 25 GB · CPU busy · 6 GB free");
  });

  it("not reporting: no report, a failed pull, or a stale one — never old numbers", () => {
    const r = mac({ level: "ok", util_pct: 23 }, { available_mb: 9.1 * 1024 });
    expect(peerHeadline(peer(null))).toBe("not reporting");
    expect(peerHeadline(peer(r, { stale: true }))).toBe("not reporting");
    expect(peerHeadline(peer(r, { ok: false }))).toBe("not reporting");
    expect(peerHeadline(peer(null, { supported: false }))).toBe("not reporting");
    expect(peerHeadline(undefined)).toBe("not reporting");
  });
});

describe("askedHereBody (review #6: the dialog's line names the device Create uses)", () => {
  const plain = {
    launchArgs: [] as string[],
    profileId: "",
    profileModel: "",
    general: false,
    provision: false,
    inPlace: false,
    initRepo: false,
    baseBranch: "",
  };
  it("asks for nothing when nothing was picked (an empty flag list included)", () => {
    expect(askedHereBody(plain)).toEqual({});
  });
  it("carries every pick only this device can honour", () => {
    expect(askedHereBody({ ...plain, launchArgs: ["--x"] })).toEqual({ launch_args: ["--x"] });
    expect(askedHereBody({ ...plain, profileId: "work" })).toEqual({ profile_id: "work" });
    expect(askedHereBody({ ...plain, profileModel: " opus " })).toEqual({ profile_model: "opus" });
    expect(askedHereBody({ ...plain, inPlace: true })).toEqual({ in_place: true });
    expect(askedHereBody({ ...plain, initRepo: true })).toEqual({ init_repo: true });
    expect(askedHereBody({ ...plain, baseBranch: "origin/feature" })).toEqual({ base_branch: "origin/feature" });
    expect(askedHereBody({ ...plain, provision: true, inPlace: true })).toEqual({ provisioned: true });
  });
  it("a general session has no folder picks", () => {
    expect(askedHereBody({ ...plain, general: true, inPlace: true, baseBranch: "x", profileId: "w" })).toEqual({
      profile_id: "w",
    });
  });
});

describe("Move to device: what couldn't be checked is asked, never assumed", () => {
  it("a 409 unchecked with ask becomes the question; anything else is an error", () => {
    const q = "Couldn't check whether its prompt box holds text you typed and did not send for build. Move it anyway?";
    expect(uncheckedAsk(new ApiError(409, q, { code: "unchecked", ask: true, error: q }))).toBe(q);
    // An automatic move's refusal (no ask), another code, another status: not a question.
    expect(uncheckedAsk(new ApiError(409, "x", { code: "unchecked", error: "x" }))).toBeNull();
    expect(uncheckedAsk(new ApiError(409, "x", { code: "draft", ask: true, error: "x" }))).toBeNull();
    expect(uncheckedAsk(new ApiError(502, "x", { code: "unchecked", ask: true }))).toBeNull();
    expect(uncheckedAsk(new Error("offline"))).toBeNull();
  });
});
