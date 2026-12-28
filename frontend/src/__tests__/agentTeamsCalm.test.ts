/** Judge 2 N10: Settings › Agent teams. A switch the server's environment
 * rules is drawn off and locked, with the reason as its line (Allow workers
 * showed on beside "Off for now"); a number the environment rules shows its
 * value, locked. The MCP scope, nesting depth, shared servers and guard hooks
 * sit under More options, each with one plain line. */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { AgentOrchestration, envReason } = await import("../components/settings/screens/AgentOrchestration");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { ENV_CHIP } = await import("../components/settings/kit/ScopeChip");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

const MODEL = {
  settings: {},
  status: "ready",
  reload: async () => {},
  saveField: async () => true,
  saveGroup: async () => true,
  saveGroups: async () => true,
  get: () => undefined,
};

function render(config: unknown): string {
  const client = new QueryClient();
  client.setQueryData(["config"], config);
  const g = globalThis as Record<string, unknown>;
  g.document ??= { documentElement: { getAttribute: () => null }, getElementById: () => null };
  g.window ??= {};
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client },
      createElement(SettingsCtx.Provider, { value: MODEL as never }, createElement(AgentOrchestration as never, { gotoScreen: () => {} } as never))
    )
  );
}

const ENV_OFF = {
  caps: {
    agent_mcp: { enabled: false, providers: ["claude"] },
    orchestration: {
      max_children: { value: 2, default: 8, source: "env", env: "MINDFLOCK_MAX_CHILDREN" },
      max_spawned: { value: 24, default: 24, source: "default", env: "MINDFLOCK_MAX_SPAWNED" },
      max_spawn_depth: { value: 3, default: 3, source: "default", env: "MINDFLOCK_MAX_SPAWN_DEPTH" },
    },
  },
};

/** The markup of the row with this id, to the next row. */
const rowOf = (html: string, id: string): string => {
  const at = html.indexOf('id="' + id + '"');
  expect(at, id).toBeGreaterThan(-1);
  // The next row starts after this row's own opening tag.
  const next = html.indexOf('data-ui-row=""', html.indexOf(">", at));
  return html.slice(at, next < 0 ? undefined : next);
};

describe("Agent teams when the environment rules", () => {
  it("Allow workers is drawn off and locked, with the reason", () => {
    const row = rowOf(render(ENV_OFF), "orch-allow-workers");
    expect(row).toContain(ENV_CHIP);
    expect(ENV_CHIP).toBe("Locked");
    // Plain words first; the variable only in the "for scripts" line (newcomer judge 5, finding 7).
    expect(row).toContain("Off for now: this run of MindFlock was started with workers turned off. Start it again normally to turn this on. For scripts: MINDFLOCK_AGENT_MCP=0.");
    expect(row.indexOf("MINDFLOCK_AGENT_MCP")).toBeGreaterThan(row.indexOf("For scripts:"));
    expect(row).toMatch(/<button[^>]*role="switch"[^>]*aria-checked="false"[^>]*disabled=""/);
  });

  it("a number the environment rules shows its value, locked", () => {
    const row = rowOf(render(ENV_OFF), "orch-cap-max_children");
    expect(row).toContain(ENV_CHIP);
    expect(row).toContain(envReason("MINDFLOCK_MAX_CHILDREN", 2));
    expect(row).toMatch(/<input[^>]*disabled=""[^>]*value="2"|<input[^>]*value="2"[^>]*disabled=""/);
  });

  it("with no environment rule the switch is on and free", () => {
    const html = render({ caps: { agent_mcp: { enabled: true, providers: ["claude"] } } });
    const row = rowOf(html, "orch-allow-workers");
    expect(row).not.toContain(ENV_CHIP);
    expect(row).toMatch(/aria-checked="true"/);
    expect(row).not.toMatch(/role="switch"[^>]*disabled=""/);
  });
});

describe("the MCP and hook rows under More options", () => {
  const html = render(ENV_OFF);
  /** What a card draws before its fold, and inside it. */
  const parts = (cardId: string) => {
    const card = html.slice(html.indexOf('id="' + cardId + '"'));
    const fold = card.indexOf('class="ui-card-fold"');
    const end = card.indexOf("</section>");
    return { up: card.slice(0, fold), folded: card.slice(fold, end < 0 ? undefined : end) };
  };

  it("Workers: nesting depth is in the fold; the caps and Allow workers are up front", () => {
    const { up, folded } = parts("orch-workers-card");
    expect(up).toContain('id="orch-allow-workers"');
    expect(up).toContain('id="orch-cap-max_children"');
    expect(up).not.toContain('id="orch-cap-max_spawn_depth"');
    expect(folded).toContain('id="orch-cap-max_spawn_depth"');
  });

  it("Shared tools: the scope, the shared servers and the guard hooks are all in the fold, each with a plain line", () => {
    const { up, folded } = parts("orch-shared-tools");
    for (const id of ["orch-agent-mcp-scope", "orch-shared-mcp", "orch-guard-hooks"]) {
      expect(up, id).not.toContain('id="' + id + '"');
      expect(folded, id).toContain('id="' + id + '"');
    }
    expect(folded).toContain("Sessions an agent may manage");
    expect(folded).toContain("Its own workers, any session, or none: look only");
    expect(folded).toContain("Checks before a start or a prompt");
    expect(html).not.toContain("Agent MCP scope");
    expect(html).not.toContain("Guard hooks<");
  });
});
