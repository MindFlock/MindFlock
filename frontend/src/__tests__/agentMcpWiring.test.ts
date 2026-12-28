/** MindFlock MCP, frontend wiring: the rail row's lineage sub-line, the
 * `session.message` toast + bell curation, and the Settings → Agent
 * orchestration attach switch + scope select bound to `general.agent_mcp` /
 * `general.agent_mcp_scope`.
 *
 * Moved from tests/unit/test_frontend_agent_mcp.py, which grepped the built
 * app.js / style.css. The wording itself is unit-tested in
 * agentMessages.test.ts; the rendering was checked with the screenshot
 * harness. Here the pure pieces are called, and the wiring is pinned in the
 * source module that owns it (sourceText.ts: comments stripped, layout-blind). */

import { describe, expect, it } from "vitest";
import { lineageMark, messageNotif, messageToastText } from "../lib/agentMessages";
import { AGENT_MCP_SCOPE_OPTIONS } from "../components/settings/screens/AgentOrchestration";
import { SRC, code, normCode, fn, has } from "./sourceText";

const id = (t: string) => t;
const ROW = "components/sidebar/SidebarRow.tsx";

describe("the rail row renders the lineage sub-line", () => {
  it("marks a child with its parent and an orphaned spawn as the agent's", () => {
    expect(lineageMark("orch", true, id)?.text).toBe("from orch");
    expect(lineageMark("orch", false, id)?.spawned).toBe(false);
    expect(lineageMark("", true, id)).toMatchObject({ text: "from an agent", spawned: true });
    expect(lineageMark("", false, id)).toBeNull();
  });

  it("says where a session from another device came from, never just 'agent'", () => {
    const origin = {
      label: "from tripwire-send on EthanLaptop2026",
      by: "agent" as const,
      session: "tripwire-send",
      device_name: "EthanLaptop2026",
      verified: true,
    };
    const m = lineageMark("", true, id, origin);
    expect(m).toMatchObject({ text: "from tripwire-send on EthanLaptop2026", spawned: true });
    expect(m?.title).toContain("as that computer reported it");
    const you = lineageMark("", false, id, { ...origin, by: "person", session: "", label: "you, from EthanLaptop2026" });
    expect(you).toMatchObject({ text: "you, from EthanLaptop2026", spawned: false });
    expect(lineageMark("", true, id, { ...origin, verified: false })?.title).toContain("only said so");
    // A local parent still wins.
    expect(lineageMark("orch", true, id, origin)?.text).toBe("from orch");
  });

  it("SidebarRow wires the mark into the row's sub-line", () => {
    const row = fn(ROW, "SidebarRow");
    expect(has(row, "lineageMark(inst.parent, inst.spawned, nameOf, inst.origin)")).toBe(true);
    // A session another device's agent started says when it closes itself,
    // with a one-click Keep (lib/autoClose closingLine).
    expect(has(row, "const closing = closingLine(inst);")).toBe(true);
    expect(has(row, "void setKeepOpen(title, true);")).toBe(true);
    expect(has(row, 'className={"lineage" + (lineage.spawned ? " spawned" : "")}')).toBe(true);
    // The 1.0 row (SPEC §5.2): two lines only, name and ask/task; the status
    // lines (lineage among them) moved to the row's hover card, and a refused
    // rename's reason to line 2.
    expect(has(row, '{!editing && cardWords && ( <div className="rc-lines row-sub-words">')).toBe(true);
    expect(has(row, '<span className="meta">')).toBe(true);
    expect(has(row, '<span className="lineage rename-taken"')).toBe(true);
    const css = normCode("components/sidebar/SidebarRow.css");
    expect(css).not.toContain(".meta.has-lineage");
    expect(css).toContain(".inst .lineage.spawned");
  });
});

describe("session.message: toasts, and only results reach the bell", () => {
  it("toasts every message and phrases a worker's report", () => {
    expect(messageToastText("w1", { from: "orch", text: "rebase first" }, id)).toBe("orch sent w1 a message: rebase first");
    expect(messageToastText("orch", { from: "w1", kind: "result", text: "done" }, id)).toContain(" reported");
    const toasts = normCode("components/EventToasts.tsx");
    expect(has(toasts, 'ev.subscribe("session.message", (env) => {')).toBe(true);
    expect(has(toasts, "messageToastText(env.session, d, displayName)")).toBe(true);
    expect(has(toasts, "if (!line) return;")).toBe(true);
  });

  it("the bell routes through messageNotif, which drops plain messages", () => {
    expect(messageNotif({ from: "orch", text: "hi" }, id)).toBeNull();
    expect(messageNotif({ from: "w1", kind: "result", text: "done" }, id)?.text).toContain("worker w1 reported");
    expect(
      has(fn("components/NotificationsBell.tsx", "notifFromEvent"), 'case "session.message": return messageNotif(')
    ).toBe(true);
  });

  it("respects replay", () => {
    const src = SRC["components/EventToasts.tsx"];
    let block = src.slice(src.indexOf('ev.subscribe("session.message"'));
    block = block.slice(0, block.indexOf("unsubs.push("));
    expect(block).toContain("isReplay(env)");
    expect(block).toContain("notifyOnce("); // throttled, never a bare toast()
  });
});

describe("Settings: the attach switch and the scope select", () => {
  it("binds general.agent_mcp and general.agent_mcp_scope", () => {
    const rows = fn("components/settings/screens/AgentOrchestration.tsx", "AgentMcpRows");
    // SPEC §9.3: the switch is Agent teams › Workers › "Allow workers"; its
    // tip says what it attaches in plain words, the MCP name only in its
    // "For scripts:" line (newcomer judge 5).
    expect(rows).toContain("Allow workers");
    expect(rows).toContain("message them, and start and steer worker sessions of its own");
    expect(rows).toContain("For scripts: this is MindFlock's MCP server, general.agent_mcp.");
    expect(has(rows, 'storedOn(s.get("general", "agent_mcp"), true)')).toBe(true);
    expect(has(rows, 's.saveField("general", "agent_mcp", v)')).toBe(true);
    const scope = fn("components/settings/screens/AgentOrchestration.tsx", "AgentMcpScopeRow");
    expect(has(scope, 's.get("general", "agent_mcp_scope")')).toBe(true);
    expect(has(scope, "AGENT_MCP_SCOPE_OPTIONS.map(")).toBe(true);
    expect(has(scope, 's.saveField("general", "agent_mcp_scope", v === SCOPE_DEFAULT_ID ? "" : v)')).toBe(true);
    expect(AGENT_MCP_SCOPE_OPTIONS.map((o) => o.value)).toEqual(expect.arrayContaining(["children", "readonly", "all"]));
    // The variable that turns it off lives in AGENT_TOOLS_OFF's "For
    // scripts:" tail (newcomer judge 5).
    expect(rows).toContain("AGENT_TOOLS_OFF");
    expect(code("components/settings/screens/AgentOrchestration.tsx")).toContain("For scripts: MINDFLOCK_AGENT_MCP=0.");
    expect(rows).toContain("next start");
  });

  it("never uses native dialogs", () => {
    // Electron implements no window.prompt — and alert/confirm are as bad in
    // a settings row. The whole Agent orchestration screen (the MCP rows and
    // the cap rows).
    const src = SRC["components/settings/screens/AgentOrchestration.tsx"];
    expect(src).toContain("function AgentMcpRows(");
    expect(src).not.toMatch(/\b(prompt|alert|confirm)\(/);
  });
});

it("the row types carry the lineage fields", () => {
  const src = SRC["api/types.ts"];
  let inst = src.slice(src.indexOf("export interface Instance {"));
  inst = inst.slice(0, inst.indexOf("\n}\n"));
  expect(inst).toContain("parent?: string;");
  expect(inst).toContain("spawned?: boolean;");
  expect(src).toContain("agent_mcp?: { enabled: boolean; providers: string[] };");
});
