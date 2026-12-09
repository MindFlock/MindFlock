/** Detected listening ports per session (lib/sessionPorts.ts,
 * components/sidebar/PortChips.tsx).
 *
 * Pinned: the link opens on the page's own host name, except a loopback-only
 * listener from another machine, which opens on localhost and says why; the
 * chips show at most SHOWN ports plus "+N"; another device's row shows none;
 * a mounted row reports its title in one batched POST and stops reporting
 * when it unmounts; a server that says "unsupported" is not asked again. The
 * vitest environment is node: views render through react-dom/server. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { src } from "./sourceText";

const apiMock = vi.fn();
vi.mock("../api/client", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

const lib = await import("../lib/sessionPorts");
const { PortChipsView } = await import("../components/sidebar/PortChips");

const p = (port: number, loopback = false, proc = "node") => ({ port, loopback, proc });

describe("portHref", () => {
  it("uses the page's host name for a port open to the network", () => {
    expect(lib.portHref(p(5173), "mybox.tail1234.ts.net")).toBe("http://mybox.tail1234.ts.net:5173/");
    expect(lib.portHref(p(5173), "localhost")).toBe("http://localhost:5173/");
  });
  it("sends a loopback-only port to localhost from another machine", () => {
    expect(lib.portHref(p(3000, true), "192.168.1.20")).toBe("http://localhost:3000/");
    expect(lib.portTitle(p(3000, true), "192.168.1.20")).toContain("on this machine only");
    expect(lib.portTitle(p(3000, true), "localhost")).not.toContain("on this machine only");
    expect(lib.portHref(p(3000, true), "127.0.0.1")).toBe("http://127.0.0.1:3000/");
  });
  it("brackets an IPv6 page host and falls back to localhost with none", () => {
    expect(lib.portHref(p(8000), "fd7a::1")).toBe("http://[fd7a::1]:8000/");
    expect(lib.portHref(p(8000), "[::1]")).toBe("http://[::1]:8000/");
    expect(lib.portHref(p(8000), "")).toBe("http://localhost:8000/");
  });
});

describe("rowPorts", () => {
  it("sorts by port and drops junk", () => {
    const inst = { listening: [p(8000), p(3000), { port: 0, loopback: false, proc: "" }] } as never;
    expect(lib.rowPorts(inst).map((x) => x.port)).toEqual([3000, 8000]);
  });
  it("shows nothing for another device's row or a missing field", () => {
    expect(lib.rowPorts({ device: "mac", listening: [p(3000)] } as never)).toEqual([]);
    expect(lib.rowPorts({ listening: null } as never)).toEqual([]);
    expect(lib.rowPorts({} as never)).toEqual([]);
  });
});

describe("PortChipsView", () => {
  const render = (ports: ReturnType<typeof p>[], host = "localhost") =>
    renderToStaticMarkup(createElement(PortChipsView, { ports, host }));

  it("renders nothing with no ports", () => {
    expect(render([])).toBe("");
  });
  it("one link per shown port, the rest folded into +N", () => {
    const html = render([p(3000), p(5173, true), p(8000), p(9229)]);
    expect(html).toContain('href="http://localhost:3000/"');
    expect(html).toContain('href="http://localhost:5173/"');
    expect(html).not.toContain('href="http://localhost:8000/"');
    expect(html).toContain(">+2<");
    expect(html).toContain('target="_blank"');
    expect(html).toContain('data-ports="3000,5173,8000,9229"');
    expect(html).toContain("port-local");
  });
});

describe("watchSessionPorts", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiMock.mockReset();
    apiMock.mockResolvedValue({ supported: true, watching: 1 });
    lib.resetSessionPortsForTests();
  });
  afterEach(() => {
    lib.resetSessionPortsForTests();
    vi.useRealTimers();
  });

  it("batches mounted rows into one POST and beats while any is shown", async () => {
    const a = lib.watchSessionPorts("a");
    const b = lib.watchSessionPorts("b");
    const b2 = lib.watchSessionPorts("b");
    await vi.advanceTimersByTimeAsync(lib.BATCH_MS + 1);
    expect(apiMock).toHaveBeenCalledTimes(1);
    expect(apiMock).toHaveBeenCalledWith("/api/session-ports/visible", { json: { titles: ["a", "b"] } });
    b();
    expect(lib.watchedTitles()).toEqual(["a", "b"]); // still one b row on screen
    b2();
    a();
    expect(lib.watchedTitles()).toEqual([]);
    await vi.advanceTimersByTimeAsync(lib.HEARTBEAT_MS * 2);
    expect(apiMock).toHaveBeenCalledTimes(1); // nothing shown: no heartbeat
  });

  it("heartbeats every HEARTBEAT_MS", async () => {
    const off = lib.watchSessionPorts("a");
    await vi.advanceTimersByTimeAsync(lib.BATCH_MS + 1);
    await vi.advanceTimersByTimeAsync(lib.HEARTBEAT_MS + lib.BATCH_MS + 1);
    expect(apiMock).toHaveBeenCalledTimes(2);
    off();
  });

  it("stops asking once the server says the system is unsupported", async () => {
    apiMock.mockResolvedValue({ supported: false, watching: 0 });
    lib.watchSessionPorts("a");
    await vi.advanceTimersByTimeAsync(lib.BATCH_MS + 1);
    await vi.advanceTimersByTimeAsync(lib.HEARTBEAT_MS * 3);
    expect(apiMock).toHaveBeenCalledTimes(1);
    lib.watchSessionPorts("b");
    await vi.advanceTimersByTimeAsync(lib.BATCH_MS + 1);
    expect(apiMock).toHaveBeenCalledTimes(1);
  });
});

describe("wiring", () => {
  it("the rail row mounts the chips and the type carries the field", () => {
    expect(src("components/sidebar/SidebarRow.tsx")).toContain("<PortChips inst={inst} />");
    expect(src("api/types.ts")).toContain("listening?: ListeningPort[] | null;");
    expect(src("components/sidebar/PortChips.tsx")).toContain("watchSessionPorts(inst.title)");
  });
});
