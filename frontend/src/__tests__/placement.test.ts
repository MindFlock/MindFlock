import { describe, expect, it } from "vitest";
import {
  autoLine,
  capsHeadline,
  credChips,
  gpuLine,
  autoTaskText,
  placedToast,
  type CapabilityReport,
  type GpuInfo,
  type PlacementDecision,
} from "../lib/placement";

function decision(p: Partial<PlacementDecision>): PlacementDecision {
  return {
    device: "",
    here: true,
    label: "this device",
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
    expect(autoLine(null)).toBe("Auto — picks the best device when you press Create");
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
    expect(autoLine(decision({ here: true }))).toBe("Auto → this device");
    expect(autoLine(decision({ here: false, device: "mac", label: "Mac mini" }))).toBe("Auto → Mac mini");
  });
});

describe("the toast after Create", () => {
  it("says where it started and why when Auto sent it elsewhere", () => {
    const d = decision({ here: false, device: "mac", label: "Mac mini", reason: "Auto → Mac mini: 10 free cores" });
    expect(placedToast(d)).toBe("Started on Mac mini: 10 free cores");
  });

  it("stays quiet when it stayed here as planned", () => {
    expect(placedToast(decision({ reason: "Auto → this device: 6 free cores" }))).toBe("");
    expect(placedToast(null)).toBe("");
  });

  it("says so when the picked device could not take it", () => {
    const d = decision({ here: true, fell_back: true, reason: "Auto → this device: Mac mini could not take it (timed out)" });
    expect(placedToast(d)).toBe("Started here: this device: Mac mini could not take it (timed out)");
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
