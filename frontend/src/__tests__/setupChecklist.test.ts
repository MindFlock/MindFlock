/** The first-run checklist (components/setup/SetupChecklist.tsx) rendered per
 * state: Get started (3 required) · Connect your work · Optional, later. The vitest environment is node, so views are checked through
 * react-dom/server with the server query mocked. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SetupStatus } from "../api/types";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
const instData: { current: Array<{ title: string }> | undefined } = { current: undefined };
vi.mock("../state/queries", () => ({
  queryClient: { invalidateQueries: vi.fn(), setQueryData: vi.fn() },
  useConfig: () => ({ data: undefined }),
  useInstances: () => ({ data: instData.current }),
  // The doctor list's shared query: nothing loaded yet ("Checking dependencies…").
  useDoctor: () => ({ data: undefined, error: null }),
  reprobeDoctor: vi.fn(),
}));

const setupData: { current: SetupStatus | undefined; error?: Error } = { current: undefined };
vi.mock("../components/setup/useSetup", () => ({
  useSetup: () => ({ data: setupData.current, error: setupData.error }),
  refreshSetup: vi.fn(),
  skipSetupStep: vi.fn(),
  chooseSetupAgent: vi.fn(),
}));

import { SetupChecklist, progressLine } from "../components/setup/SetupChecklist";
import { STEP_GROUP, STEP_ORDER, STEP_TITLES } from "../components/setup/setupModel";

const render = () => renderToStaticMarkup(createElement(SetupChecklist));

function status(over: Record<string, Partial<SetupStatus["steps"][number]>> = {}, extra: Partial<SetupStatus> = {}): SetupStatus {
  const titles: Record<string, string> = STEP_TITLES;
  const steps = STEP_ORDER.map((id) => {
    const o = over[id] || {};
    const done = !!o.done;
    const skipped = !!o.skipped && !done;
    return {
      id,
      title: titles[id],
      required: id === "tools" || id === "agent_login" || id === "repo",
      group: STEP_GROUP[id],
      done,
      at: null,
      skipped,
      status: done ? "done" : skipped ? "skipped" : "todo",
      ...((o as { started?: boolean }).started ? { started: true } : {}),
    };
  });
  const counted = steps.filter((s) => s.group !== "later");
  const todo = counted.filter((s) => s.status === "todo");
  return {
    steps,
    summary: {
      done: counted.length - todo.length,
      total: counted.length,
      required_done: steps.filter((s) => s.required).every((s) => s.done),
      complete: !todo.length,
      next: todo[0]?.id || "",
    },
    doctor: null,
    tailscale: null,
    logins: [],
    default_provider: "claude",
    report: "",
    ...extra,
  };
}

beforeEach(() => {
  setupData.current = undefined;
  setupData.error = undefined;
  instData.current = undefined;
});

describe("SetupChecklist", () => {
  it("draws every step in order, in three groups, even before the payload", () => {
    const html = render();
    for (const id of STEP_ORDER) expect(html).toContain('data-step="' + id + '"');
    const order = STEP_ORDER.map((id) => html.indexOf('data-step="' + id + '"'));
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(html).toContain("①");
    expect(html).toContain("⑤");
    expect(html).not.toContain("⑥"); // the phone is not a numbered step
    expect(html).toContain("Checking…");
    const groups = ["start", "connect", "later"].map((g) => html.indexOf('data-group="' + g + '"'));
    expect(groups.every((i) => i >= 0)).toBe(true);
    expect(groups).toEqual([...groups].sort((a, b) => a - b));
    expect(html).toContain("Get started");
    expect(html).toContain("Connect your work");
  });

  it("keeps phone/Tailscale out of getting started: folded under Optional, later", () => {
    setupData.current = status(
      {},
      { tailscale: { status: "info", detail: "not found", fix: "brew install --cask tailscale-app", docs: "" } }
    );
    const html = render();
    const later = html.indexOf('<details class="setup-later"');
    expect(later).toBeGreaterThan(0);
    expect(html.slice(later)).toContain("Optional, later");
    // Nothing before the fold mentions the phone or Tailscale.
    const before = html.slice(0, later);
    expect(before).not.toMatch(/phone|Tailscale/i);
    expect(html.slice(later)).toContain('data-step="phone"');
    // The fold is closed: not part of the first look.
    expect(html.slice(later, later + 60)).not.toContain("open");
  });

  it("marks done and skipped steps, and names the next one", () => {
    setupData.current = status({ tools: { done: true }, agent_login: { done: true }, github: { skipped: true } });
    const html = render();
    expect(html).toContain('data-step="tools" data-status="done"');
    expect(html).toContain('data-step="github" data-status="skipped"');
    expect(html).toContain('data-step="repo" data-status="todo"');
    // Until the required three are done the line counts those three.
    expect(html).toContain("2 of 3 done · next: Start your first agent");
    expect(html).toContain("Show again"); // the skipped step can come back
    expect(
      progressLine(status({ tools: { done: true }, agent_login: { done: true }, repo: { done: true } }))
    ).toBe("3 of 3 done · 2 optional left · next: Connect GitHub");
    expect(
      progressLine(
        status({ tools: { done: true }, agent_login: { done: true }, repo: { done: true }, github: { done: true }, tracker: { skipped: true } })
      )
    ).toBe("All set");
  });

  it("highlights one next step, whose button alone is primary", () => {
    setupData.current = status({ tools: { done: true }, agent_login: { done: true } });
    const html = render();
    expect((html.match(/is-next/g) || []).length).toBe(1);
    expect(html).toMatch(/class="setup-step st-todo is-next" data-step="repo"/);
    expect((html.match(/btn btn-primary/g) || []).length).toBe(1);
    expect(html).toContain("setup-new btn btn-primary");
    // GitHub is not next: its button is plain.
    expect(html).not.toContain("setup-connect-github btn btn-primary");
  });

  it("a done step shrinks to its title", () => {
    setupData.current = status({ tools: { done: true }, agent_login: { done: true }, repo: { done: true } });
    const html = render();
    const repo = html.slice(html.indexOf('data-step="repo"'), html.indexOf('data-step="github"'));
    expect(repo).toMatch(/data-icon="check"[^>]*>[\s\S]*?<\/svg> done/);
    expect(repo).not.toContain("+ New session");
    expect(repo).not.toContain("setup-step-body");
  });

  it("step ② is the default agent's card — the same one Settings shows — not a list of every CLI", () => {
    setupData.current = status(
      {},
      {
        logins: [
          { name: "claude", installed: true, logged_in: false, login_cmd: "claude", default: true },
          { name: "codex", installed: true, logged_in: false, login_cmd: "codex login", default: false },
        ],
      }
    );
    const html = render();
    // The card loads its row on mount (Checking… until then); no per-CLI list.
    expect(html).toContain("agent-card-loading");
    expect(html).not.toContain("setup-logins");
    expect(html).not.toContain("Sign in to Codex");
    expect(html).toContain("Using Claude Code");
    expect(html).toContain("setup-change-agent");
  });

  it("step ② says what to do when the default agent isn't installed yet", () => {
    setupData.current = status({}, { logins: [] });
    expect(render()).toContain("Install Claude Code first (①).");
    setupData.current = status(
      {},
      { logins: [{ name: "claude", installed: false, logged_in: null, login_cmd: "", default: true }] }
    );
    expect(render()).toContain("Install Claude Code first");
  });

  it("step ③ says when the session exists but its agent hasn't started yet", () => {
    setupData.current = status({ repo: { started: true } as never });
    expect(render()).toContain("start until you sign in (②)");
    setupData.current = status({ agent_login: { done: true }, repo: { started: true } as never });
    expect(render()).toContain("This ticks once its agent starts on your task.");
  });

  it("step ③ opens New session until the first session exists", () => {
    setupData.current = status();
    expect(render()).toContain("+ New session");
    setupData.current = status({ repo: { done: true } });
    expect(render()).not.toContain("+ New session");
  });

  it("step ④ is GitHub alone: the Connect GitHub dialog, skippable", () => {
    setupData.current = status();
    const html = render();
    const github = html.slice(html.indexOf('data-step="github"'), html.indexOf('data-step="tracker"'));
    expect(github).toContain("setup-connect-github");
    expect(github).toContain("setup-skip");
    // GitHub's one door is the Connect GitHub dialog, not a test of its own.
    expect(html).not.toContain("setup-test-github");
  });

  it("step ⑤ opens Intake to add a ticket source, and can be skipped", () => {
    setupData.current = status();
    const html = render();
    const tracker = html.slice(html.indexOf('data-step="tracker"'), html.indexOf('data-group="later"'));
    expect(tracker).toContain("setup-open-intake");
    expect(tracker).toContain("Add a ticket source");
    expect(tracker).toContain("setup-skip");
    // No second token form: the Intake source form is where a tracker's token goes.
    expect(html).not.toContain("setup-shortcut-token");
  });

  it("'Optional, later' is ONE line pointing at Settings → Your phone — no Tailscale/sudo fix in Setup", () => {
    setupData.current = status(
      {},
      {
        tailscale: {
          status: "warn",
          detail: "Tailscale is installed but isn't answering",
          fix: "sudo systemctl enable --now tailscaled",
          docs: "",
        },
      }
    );
    const html = render();
    const later = html.slice(html.indexOf('data-group="later"'));
    expect(later).toContain('data-step="phone"');
    expect(later).toContain("Use it from your phone");
    expect(later).toContain("Set up in Settings → Your phone");
    expect(html).not.toContain("sudo");
    expect(html).not.toContain("tailscaled");
    expect(html).not.toContain("Show QR");
    expect(html).not.toContain("Other computers, sharing with people");
  });

  it("the Connect GitHub tooltip only promises what the dialog offers", () => {
    setupData.current = status({ tools: { done: true }, agent_login: { done: true }, repo: { done: true } });
    const html = render();
    expect(html).not.toContain("Sign in with GitHub");
    expect(html).toContain("Paste a GitHub token");
  });

  it("never shows the CLI report from the first start (it lives in Settings → System logs)", () => {
    setupData.current = status({}, { report: "First run — here is where this machine actually stands:" });
    const html = render();
    expect(html).not.toContain("where this machine actually stands");
    expect(html).not.toContain("What the server found at first start");
    expect(html).not.toContain("setup-report");
  });

  it("step ③ once a session exists: 'Show my session →' is THE primary, a second one is a quiet link", () => {
    instData.current = [{ title: "add-readme" }];
    setupData.current = status({ tools: { done: true }, agent_login: { done: true }, repo: { started: true } as never });
    const html = render();
    const repo = html.slice(html.indexOf('data-step="repo"'), html.indexOf('data-group="connect"'));
    expect(repo).toContain("Show my session →");
    expect(repo).toMatch(/class="setup-show-session btn btn-primary" data-tour="setup-next"/);
    expect(repo).toContain("or start another");
    expect(repo).toMatch(/class="linklike setup-new setup-new-another"/);
    // "+ New session" is no longer a primary while one is open.
    expect(repo).not.toMatch(/class="setup-new btn btn-primary"/);
  });

  it("step ③ before any session: '+ New session' is the primary", () => {
    setupData.current = status({ tools: { done: true }, agent_login: { done: true } });
    const repo = render().slice(render().indexOf('data-step="repo"'), render().indexOf('data-group="connect"'));
    expect(repo).toMatch(/class="setup-new btn btn-primary" data-tour="setup-next"/);
    expect(repo).not.toContain("Show my session");
  });

  it("tour hooks: data-tour on every counted step's root and on the next step's primary only", () => {
    setupData.current = status({ tools: { done: true }, agent_login: { done: true }, repo: { done: true } });
    const html = render();
    for (const id of ["tools", "agent_login", "repo", "github", "tracker"])
      expect(html).toContain('data-tour="setup-step-' + id + '"');
    expect(html.match(/data-tour="setup-next"/g)).toHaveLength(1);
    const github = html.slice(html.indexOf('data-step="github"'), html.indexOf('data-step="tracker"'));
    expect(github).toContain('data-tour="setup-next"');
  });

  it("step ① 'All checks (N)' lists only checks that block ①–③, and the failing row the button fixes stays inside it", () => {
    setupData.current = status(
      {},
      {
        doctor: {
          ok: false,
          checks: [
            { id: "git", label: "git", status: "ok", detail: "git 2.43", required: true },
            { id: "tmux", label: "tmux", status: "ok", detail: "tmux 3.4", required: true },
            {
              id: "agent-cli",
              label: "agent CLI (claude)",
              status: "fail",
              detail: "`claude` not found on PATH",
              fix: "curl -fsSL https://claude.ai/install.sh | bash",
              install: true,
              required: true,
            },
            { id: "tailscale", label: "tailscale", status: "warn", detail: "isn't answering", fix: "sudo systemctl enable --now tailscaled", required: false },
            { id: "tailnet-mtu", label: "tailnet MTU", status: "warn", detail: "MTU 1280", fix: "sudo ip link set dev tailscale0 mtu 1200", required: false },
            // An older server: no `required` — the extras list still decides.
            { id: "gh", label: "GitHub CLI (gh)", status: "warn", detail: "not logged in" },
          ],
          install: { steps: [{ id: "agent-cli", label: "agent CLI (claude)", cmd: "curl -fsSL https://claude.ai/install.sh | bash" }] },
        } as never,
      }
    );
    const html = render();
    const tools = html.slice(html.indexOf('data-step="tools"'), html.indexOf('data-step="agent_login"'));
    expect(tools).toContain("All checks (3)");
    expect(tools).not.toContain("tailscale");
    expect(tools).not.toContain("MTU");
    expect(tools).not.toContain("sudo");
    expect(tools).not.toContain("GitHub CLI");
    // The button names the agent; its failing row is not repeated beside it.
    expect(tools).toContain("Install Claude Code");
    expect(tools).not.toContain("doctor-list-essential");
    // Prose without backticks.
    expect(tools).toContain("claude not found on PATH");
    expect(tools).not.toContain("`claude`");
  });

  it("step ①'s git identity row asks for the name and email in place, the shell command folded", () => {
    const fix = 'git config --global user.name "Your Name" && git config --global user.email you@example.com';
    setupData.current = status(
      {},
      {
        doctor: {
          ok: true,
          checks: [
            { id: "git", label: "git", status: "ok", detail: "git 2.43", required: true },
            {
              id: "git-identity",
              label: "git identity",
              status: "warn",
              detail: "user.name and user.email not set — commits will fail on this computer",
              fix,
              required: true,
            },
            { id: "agent-cli", label: "agent CLI (claude)", provider: "claude", status: "ok", detail: "/usr/bin/claude", required: true },
            { id: "agent-auth", label: "agent auth (claude)", provider: "claude", status: "ok", detail: "signed in", required: true },
          ],
          install: { steps: [] },
        } as never,
      }
    );
    const html = render();
    const tools = html.slice(html.indexOf('data-step="tools"'), html.indexOf('data-step="agent_login"'));
    // Shown outside All checks (a problem the install button doesn't fix)…
    const problems = tools.slice(tools.indexOf("doctor-list-essential"), tools.indexOf("setup-allchecks"));
    expect(problems).toContain("git identity");
    // …as a form, not a terminal command to paste in a browser.
    expect(problems).toContain('aria-label="Your name for commits"');
    expect(problems).toContain('aria-label="Your email for commits"');
    expect(problems).toContain(">Save<");
    expect(problems).not.toContain("fix: <code>");
    expect(problems).toContain("Or in a terminal");
    // The agent rows read as the terminal doctor says them.
    expect(tools).toContain("agent (claude)");
    expect(tools).toContain("agent sign-in (claude)");
    expect(tools).not.toContain("agent CLI (claude)");
    expect(tools).not.toContain("agent auth (claude)");
  });

  it("step ① never sits empty while checking: a skeleton until a payload arrives", () => {
    const html = render();
    const tools = html.slice(html.indexOf('data-step="tools"'), html.indexOf('data-step="agent_login"'));
    expect(tools).toContain("setup-skel");
    expect(tools).toContain('aria-busy="true"');
  });

  it("④'s row says whether to skip it", () => {
    setupData.current = status();
    expect(render()).toContain("Optional — pushing works without it; needed to open and merge pull requests.");
  });

  it("reports a failed status read in words, with Retry, and step ② stops saying Checking…", () => {
    setupData.error = new Error("/api/setup -> 500");
    const html = render();
    expect(html).toContain("Couldn&#x27;t load setup.");
    expect(html).toContain("setup-retry");
    expect(html).toContain(">Try again<");
    expect(html).not.toContain("setup status failed");
    const agent = html.slice(html.indexOf('data-step="agent_login"'), html.indexOf('data-step="repo"'));
    expect(agent).toContain("Couldn&#x27;t check your agent");
    expect(agent).not.toContain("Checking…");
    // Before any answer (no error yet) it still says Checking….
    setupData.error = undefined;
    const waiting = render();
    expect(waiting.slice(waiting.indexOf('data-step="agent_login"'), waiting.indexOf('data-step="repo"'))).toContain("Checking…");
  });

  it("step ①'s Re-check is enabled and says Re-check while nothing is in flight", () => {
    setupData.current = status();
    const tools = render().slice(0, render().indexOf('data-step="agent_login"'));
    expect(tools).toMatch(/<button type="button" class="linklike setup-recheck">Re-check<\/button>/);
  });

  it("step ① lets a Copilot-only computer pick its agent before anything is installed", () => {
    const agents = [
      { name: "claude", label: "Claude Code", installed: false, installable: true },
      { name: "copilot", label: "GitHub Copilot", installed: false, installable: true },
    ];
    setupData.current = status({}, { agents, default_provider: "copilot" });
    setupData.current.steps[0].title = "Install GitHub Copilot";
    const html = render();
    expect(html).toContain("Your agent");
    expect(html).toMatch(/<button id="setup-agent-select" type="button" class="ui-picker" aria-haspopup="listbox"/);
    expect(html).toContain('aria-label="GitHub Copilot, Your agent"');
    expect(html).toMatch(/class="ui-picker-value">GitHub Copilot<\/span>/);
    expect(html).toContain("Install GitHub Copilot");
    // Step ② waits on ① by the chosen agent's name, never Claude's.
    expect(html).toContain("Install GitHub Copilot first");
    expect(html).not.toContain("Claude Code first");
  });

  it("says which agents are already installed, and hides with nothing to choose", () => {
    setupData.current = status(
      {},
      {
        agents: [
          { name: "claude", label: "Claude Code", installed: false, installable: true },
          { name: "copilot", label: "GitHub Copilot", installed: true, installable: true },
        ],
        default_provider: "copilot",
      }
    );
    expect(render()).toContain("GitHub Copilot — installed");
    setupData.current = status({}, { agents: [] });
    expect(render()).not.toContain("Your agent");
  });
});


describe("doctor row helpers", () => {
  it("checkLabel says agent / agent sign-in, and falls back to the wire label", async () => {
    const { checkLabel } = await import("../components/setup/setupModel");
    expect(checkLabel({ id: "agent-cli", label: "agent CLI (codex)", provider: "codex" })).toBe("agent (codex)");
    expect(checkLabel({ id: "agent-auth", label: "agent auth (codex)", provider: "codex" })).toBe("agent sign-in (codex)");
    // A per-role row (agent-auth-<name>) keeps its own label.
    expect(checkLabel({ id: "agent-auth-aider", label: "agent auth (aider — PR review)", provider: "aider" })).toBe(
      "agent auth (aider — PR review)"
    );
    expect(checkLabel({ id: "tmux", label: "tmux" })).toBe("tmux");
    expect(checkLabel({ id: "x" })).toBe("x");
  });

  it("asksGitIdentity: only the git identity row, only while unset", async () => {
    const { asksGitIdentity } = await import("../components/setup/setupModel");
    expect(asksGitIdentity({ id: "git-identity", status: "warn" })).toBe(true);
    expect(asksGitIdentity({ id: "git-identity", status: "ok" })).toBe(false);
    expect(asksGitIdentity({ id: "gh", status: "warn" })).toBe(false);
  });
});
