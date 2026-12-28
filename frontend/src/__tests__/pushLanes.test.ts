/** Judge 7 newcomer 8: the stop picker finds "PR", "open PR", "commit",
 * "merge" (a Push stop set to that), and a Push stop's name follows what it
 * carries the work to until the person renames it. */
import { describe, expect, it } from "vitest";
import { newStep, shipTitle, withConfig, type StepKindDef } from "../lib/flights";
import { catalogCards, firstPick, laneOfQuery } from "../lib/stopCatalog";
import { code } from "./sourceText";

const ship = {
  kind: "ship",
  label: "Ship",
  actor: "robot",
  family: "ship",
  summary: "Commit, push, open the PR or merge it when green — as far as you pick.",
  default_title: "Push",
  fields: [{ name: "lane", type: "select", label: "Carries the work to", default: "push", options: ["commit", "push", "pr", "merge"] }],
} as unknown as StepKindDef;
const agent = { kind: "agent", label: "Agent", actor: "robot", family: "work", summary: "Give the session's agent a prompt", default_title: "Agent works", fields: [] } as unknown as StepKindDef;

const shipCard = (q: string) => catalogCards([ship, agent], [], q).blocks.find((c) => c.def.kind === "ship");

describe("the picker finds Push by where it carries the work", () => {
  it("reads the lane a search names", () => {
    expect(laneOfQuery("PR")).toBe("pr");
    expect(laneOfQuery("open PR")).toBe("pr");
    expect(laneOfQuery("pull request")).toBe("pr");
    expect(laneOfQuery("commit")).toBe("commit");
    expect(laneOfQuery("merge")).toBe("merge");
    expect(laneOfQuery("push")).toBeNull();
    expect(laneOfQuery("tests")).toBeNull();
    expect(laneOfQuery("p")).toBeNull();
  });
  it("its card says the lane and adds a Push stop set to it", () => {
    expect(shipCard("PR")).toMatchObject({ name: "Open PR", drop: { kind: "ship", config: { lane: "pr" } } });
    expect(shipCard("open PR")).toMatchObject({ name: "Open PR", drop: { kind: "ship", config: { lane: "pr" } } });
    expect(shipCard("commit")).toMatchObject({ name: "Commit", drop: { kind: "ship", config: { lane: "commit" } } });
    expect(shipCard("merge")).toMatchObject({ name: "Merge when green", drop: { kind: "ship", config: { lane: "merge" } } });
    expect(shipCard("pull request")?.name).toBe("Open PR");
    expect(shipCard("")).toMatchObject({ name: "Push", drop: { kind: "ship" } });
    expect(shipCard("")?.drop).not.toHaveProperty("config");
  });
  it("a search that names a lane picks the Push card first, so Enter adds it", () => {
    // "PR" also finds the Agent card ("prompt"), which comes first.
    const all = catalogCards([agent, ship], [], "PR").all;
    expect(all[0].key).toBe("kind:agent");
    expect(all[firstPick(all, "PR")].name).toBe("Open PR");
    expect(firstPick(catalogCards([agent, ship], [], "agent").all, "agent")).toBe(0);
    expect(code("components/flights/StopCatalog.tsx")).toContain("setActive(firstPick(catalogCards(kinds, plans, e.target.value).all, e.target.value));");
  });
  it("the stop it adds is named and set as the card said", () => {
    const s = newStep(ship, [], { lane: "pr" });
    expect(s.title).toBe("Open PR");
    expect(s.config.lane).toBe("pr");
    expect(newStep(ship, []).title).toBe("Push");
  });
});

describe("a Push stop's name follows its lane until renamed", () => {
  it("follows while it is still a lane's name", () => {
    expect(withConfig({ kind: "ship", title: "Push" }, { lane: "pr" })).toEqual({ config: { lane: "pr" }, title: "Open PR" });
    expect(withConfig({ kind: "ship", title: "Open PR" }, { lane: "merge" })).toEqual({ config: { lane: "merge" }, title: "Merge when green" });
    expect(withConfig({ kind: "ship", title: "Merge when green" }, { lane: "commit" }).title).toBe("Commit");
  });
  it("keeps a name the person gave, and other kinds", () => {
    expect(withConfig({ kind: "ship", title: "Ship to main" }, { lane: "merge" })).toEqual({ config: { lane: "merge" } });
    expect(withConfig({ kind: "agent", title: "Push" }, { lane: "pr" })).toEqual({ config: { lane: "pr" } });
    expect(withConfig({ kind: "ship", title: "Push" }, { lane: "push", ask_first: true })).toEqual({ config: { lane: "push", ask_first: true } });
  });
  it("names the four lanes as the server does", () => {
    expect(["commit", "push", "pr", "merge"].map((l) => shipTitle(l))).toEqual(["Commit", "Push", "Open PR", "Merge when green"]);
  });
  it("both stop editors and both Canvas add paths use it", () => {
    expect(code("components/routes/RouteEditor.tsx")).toContain("onChange(withConfig(step, { ...step.config, [f.name]: v })");
    expect(code("components/routes/RouteEditor.tsx")).toContain("newStep(def, latest.current.steps.map((s) => s.id), drop.config)");
    expect(code("components/flights/StopParts.tsx")).toContain("onChange(withConfig(step, { ...step.config, [name]: v }))");
    expect(code("components/flights/SkyView.tsx")).toContain("newStep(def, into.steps.map((st) => st.id), set)");
    expect(code("components/flights/SkyView.tsx")).toContain("defaultStepFor(def, d.config)");
  });
});
