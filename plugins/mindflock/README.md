# MindFlock for Claude Code

[MindFlock](https://github.com/MindFlock/MindFlock) is a free, open source app
that runs several coding agents side by side on your own computer. In a git
repository, each agent gets its own worktree and branch by default. This plugin
connects Claude Code to that app, so you can start agents, check on them and
read their changes without leaving your conversation.

## Before you install

**The plugin does nothing without the MindFlock app.** You need:

1. MindFlock installed, with the `mindflock` command on your `PATH`
   ([install guide](https://github.com/MindFlock/MindFlock/blob/main/docs/reference/install.md)).
   `mindflock --version` should answer in the terminal you start Claude Code
   from.
2. MindFlock running: the desktop app, or `mindflock serve`.

## Install

```
/plugin marketplace add MindFlock/MindFlock
/plugin install mindflock@mindflock
```

Then start a new Claude Code session, or run `/reload-plugins`.

## Things to ask

- "Which of my MindFlock sessions are waiting for me?"
- "Start a MindFlock agent in this repo to fix the failing upload test, then
  tell me when it is done."
- "Show me what the `login-page` session changed, and list anything risky."

## What it runs

One local MCP server: Claude Code runs `mindflock mcp`, a command from the app
you installed. The plugin contains no code of its own, no hooks and no skills,
and it downloads nothing.

- **What it can do.** Read your sessions, their output and their diffs; start
  agents; send them messages; and, when you ask, push a branch, open or merge a
  pull request, or close a session.
- **What it can manage.** By default, only the sessions it started itself. It
  can read and message the others.
- **Permission.** The plugin approves nothing in advance. Your own Claude Code
  permission rules decide what is asked first.
- **Agents cost usage.** An agent it starts is a real agent CLI on your
  machine, using your own account or API key.

## Your data

The server talks to the MindFlock app on your own machine (`127.0.0.1` by
default). If the app asks for its access token, the server reads it from your
MindFlock settings and sends it only to that local address. MindFlock has no
cloud service, no account and no telemetry. What you read through the plugin
becomes part of your Claude Code conversation, and the app itself contacts the
services you connect to it, such as GitHub or your issue tracker. The full list
is in
[Where your code goes](https://github.com/MindFlock/MindFlock/blob/main/docs/reference/privacy.md).

## If it does not work

| You see | Do this |
|---|---|
| `/mcp` shows the server as failed | Claude Code cannot find `mindflock`. Check `mindflock --version`, then restart Claude Code. |
| "MindFlock server not reachable" | Start the MindFlock app, or run `mindflock serve`, and ask again. |
| No tools inside a session MindFlock started | This is intended. That session already has MindFlock's tools attached, unless you turned them off. |

Every tool is described in
[docs/mcp.md](https://github.com/MindFlock/MindFlock/blob/main/docs/mcp.md).
For help, [open an issue](https://github.com/MindFlock/MindFlock/issues). Report
security problems to security@mindflock.ai.

License: [Apache-2.0](https://github.com/MindFlock/MindFlock/blob/main/LICENSE)
