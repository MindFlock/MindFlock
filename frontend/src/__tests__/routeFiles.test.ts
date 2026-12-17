/** Saved routes as a file (lib/routeFiles): the download's name, the lines an
 * import shows, what counts as a link, and what goes to the server. */
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn();
vi.mock("../api/client", () => ({ api, ApiError: class extends Error {} }));
vi.mock("../lib/flightsApi", () => ({ refreshFlights: vi.fn() }));

const { fetchRouteFile, importLines, importRouteFile, importRouteLink, isRouteLink, routeFileName } = await import("../lib/routeFiles");

beforeEach(() => api.mockReset());

describe("routeFileName", () => {
  it("is the route's name for one route, a general name for several", () => {
    expect(routeFileName({ routes: [{ name: "Ticket → PR to staging" }] })).toBe("ticket-pr-to-staging.mindflock-route.json");
    expect(routeFileName({ routes: [{ name: "→" }] })).toBe("route.mindflock-route.json");
    expect(routeFileName({ routes: [{ name: "a" }, { name: "b" }] })).toBe("mindflock-routes.mindflock-route.json");
  });
});

describe("importLines", () => {
  it("says what was added, what changed on the way in, and what was skipped", () => {
    const lines = importLines({
      plans: [{ name: "Nightly", notes: ["Its schedule is paused until you turn it on."] } as never, { name: "Plain" } as never],
      errors: [{ name: "Newer", error: "unknown kind", field: "steps[0].kind" }],
    });
    expect(lines).toEqual([
      { text: "Added “Nightly”. Its schedule is paused until you turn it on." },
      { text: "Added “Plain”." },
      { text: "Skipped “Newer”: unknown kind", error: true },
    ]);
  });
});

describe("isRouteLink", () => {
  it("is an https address and nothing else", () => {
    expect(isRouteLink(" https://example.com/r.json ")).toBe(true);
    expect(isRouteLink("http://example.com/r.json")).toBe(false);
    expect(isRouteLink("r.json")).toBe(false);
    expect(isRouteLink("https://a b")).toBe(false);
  });
});

describe("the requests", () => {
  it("exports by id", async () => {
    api.mockResolvedValue({ mindflock_routes: 1, routes: [] });
    await fetchRouteFile(["p_1", "builtin:ticket"]);
    expect(api).toHaveBeenCalledWith("/api/flights/plans/export?ids=p_1,builtin%3Aticket");
  });

  it("imports a picked file as its JSON, and refuses one that is not JSON", async () => {
    api.mockResolvedValue({ plans: [{ name: "A" }], errors: [] });
    const res = await importRouteFile({ name: "a.json", text: async () => '{"routes":[{"name":"A"}]}' });
    expect(api).toHaveBeenCalledWith("/api/flights/plans/import", { json: { file: { routes: [{ name: "A" }] } } });
    expect(res.plans).toHaveLength(1);
    await expect(importRouteFile({ name: "notes.txt", text: async () => "hello" })).rejects.toThrow("“notes.txt” is not a MindFlock route file");
  });

  it("imports a link by handing the server the address", async () => {
    api.mockResolvedValue({});
    expect(await importRouteLink(" https://example.com/r.json ")).toEqual({ plans: [], errors: [] });
    expect(api).toHaveBeenCalledWith("/api/flights/plans/import", { json: { url: "https://example.com/r.json" } });
  });
});
