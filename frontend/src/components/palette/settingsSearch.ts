/** Settings search for the command palette: typing "github", "notification",
 * "worktree" or "parallel" offers "Settings → …" rows that open Settings on
 * the right screen (and, for a few, scroll to the right control).
 *
 * One entry per Settings screen — `key` is the screen key (typed against
 * SettingsDialog's registry, so a renamed key fails tsc), `label` is the
 * screen's nav label (a test pins the two against SettingsDialog.tsx) — plus
 * a few entries for a control people look for by name. `terms` are the words
 * people type for it, synonyms included; matching is plain substring/prefix,
 * no fuzz, so "parallel" never matches by scattered letters.
 *
 * Ticket settings (the ticket-session limit, worktree vs clone, Open IDE
 * when a ticket starts, Ticket sessions in MindFlock) keep their entries
 * under their old words: each lands on its control, in Settings › New work
 * or Editor (the "Set in Intake ›" pointers retired with T-071).
 *
 * Pure apart from `run`: the palette merges `settingsActions(query)` into
 * its own results. An empty query offers nothing (the palette's empty view
 * is its menu). */

import { openSettings, type SettingsScreen } from "../../lib/openSettings";
import { REVEAL_EVENT } from "../ui/Card";

export interface SettingsSearchEntry {
  key: SettingsScreen;
  /** The screen's nav label, or "Screen → Control" for a control entry. */
  label: string;
  /** One plain line on what is behind the result, drawn small under the
   * label in both result lists ("Your phone" vs "Phone alerts" read the
   * same until this says which is which). Searched too, after the label and
   * the terms. */
  sub: string;
  terms: readonly string[];
  /** A CSS selector inside the screen to scroll to (a folded <details>
   * around it is opened). */
  anchor?: string;
}

export const SETTINGS_SEARCH: readonly SettingsSearchEntry[] = [
  {
    key: "general",
    label: "General",
    sub: "Help and the welcome, the words on Needs you cards, sessions and start-up",
    terms: ["general", "hints", "tips", "card buttons", "button words", "start-up", "default folder"],
  },
  {
    key: "general",
    label: "General → Search past sessions",
    sub: "Find old conversations from the palette (keeps a local copy of their text)",
    terms: ["session search", "search sessions", "search past", "past sessions", "history", "old conversations", "transcripts", "index"],
    anchor: "#general-session-search",
  },
  {
    key: "general",
    label: "General → Show the welcome again",
    sub: "The first-session card, with its one-minute look around",
    terms: ["tour", "tours", "welcome", "show me around", "walkthrough", "tutorial", "getting started", "help"],
    anchor: "#general-welcome",
  },
  {
    key: "general",
    label: "General → Show feature tips",
    sub: "One tip at a time about a feature you haven't used yet",
    terms: ["feature tips", "tips", "no tips", "turn off tips", "tip"],
    anchor: "#general-feature-tips",
  },
  {
    key: "orchestration",
    label: "Agent teams → Workers",
    sub: "What Alt+G types, and Workers on every prompt adds",
    terms: ["workers", "worker", "mindflock agents", "flock", "spawn", "orchestrate", "workers model", "every prompt"],
    anchor: "#orch-workers",
  },
  {
    key: "orchestration",
    label: "Agent teams → Checks before a start or a prompt",
    sub: "Your own scripts, run before a session starts or a prompt is sent",
    terms: ["guard hooks", "guard", "guards", "hooks", "script", "scripts", "policy", "before a prompt", "block a prompt", "user guards"],
    anchor: "#orch-guard-hooks",
  },
  {
    key: "spending",
    label: "Accounts & limits → Per-session budget",
    sub: "One alert when a session's estimated cost passes this",
    terms: ["per-session budget", "session budget", "budget", "cost alert", "spend limit"],
    anchor: "#accounts-session-budget",
  },
  {
    key: "spending",
    label: "Accounts & limits → Spending",
    sub: "Cost alerts, and carrying on when usage comes back",
    terms: ["budget", "budgets", "cost", "spend", "money", "dollars", "usd", "usage resets", "resume", "plan window", "budgets, resume and sleep", "resume and sleep"],
  },
  {
    key: "spending",
    label: "Accounts & limits → Switch to the next model when one runs out",
    sub: "Fable → Opus → Sonnet → Haiku, so the work doesn't stop",
    terms: ["model downshift", "downshift", "model fallback", "next model", "out of usage", "model limit", "sonnet", "opus"],
    anchor: "#accounts-model-downshift",
  },
  {
    key: "accounts",
    label: "Accounts & limits → When an account hits its limit",
    sub: "Switch or wait, in order or spread evenly, and the account kept for you",
    terms: ["usage limit", "hits its limit", "limit swap", "switch account", "rotation", "spread evenly", "in order", "kept account", "reserve", "account order"],
    anchor: "#accounts-pools",
  },
  {
    key: "thiscomputer",
    label: "Health → This computer",
    sub: "Keep it awake, room for new work, MindFlock's helpers, idle agents' memory",
    terms: ["this computer", "machine", "memory", "ram", "power", "helpers"],
  },
  {
    key: "thiscomputer",
    label: "Health → Make room for new work",
    sub: "Busy agents step back so a new or small job isn't slowed down",
    terms: ["slow", "slowed down", "slowing", "sluggish", "laggy", "cpu", "priority", "busy", "fair share", "nice", "speed up"],
    anchor: "#general-fair-share",
  },
  {
    key: "general",
    label: "General → Long-command alert",
    sub: "When an agent's command still runs after this many minutes, say so",
    terms: ["long command", "long-running", "long running", "command warning", "runs long", "stuck command", "slow command", "hung", "hanging"],
    anchor: "#general-long-command",
  },
  {
    key: "thiscomputer",
    label: "Health → Run sessions in",
    sub: "tmux or herdr",
    terms: ["herdr", "tmux", "multiplexer", "terminal multiplexer", "run sessions in"],
    anchor: "#general-multiplexer",
  },
  {
    key: "thiscomputer",
    label: "Health → Keep this computer awake",
    sub: "Stop the computer sleeping while agents work",
    terms: ["awake", "keep awake", "stay awake", "don't sleep", "dont sleep", "lid", "caffeinate", "screen off", "power"],
    anchor: "#general-keep-awake",
  },
  {
    key: "general",
    label: "General → Restart agents when MindFlock starts again",
    sub: "Whether agents come back by themselves when MindFlock restarts",
    terms: ["crash", "after a crash", "reboot", "shutdown", "shut down", "bring back", "come back", "revive", "restart agents"],
    anchor: "#general-revive-on-start",
  },
  {
    key: "thiscomputer",
    label: "Health → Put idle agents to sleep",
    sub: "Free memory from agents that sit unwatched",
    terms: ["idle", "sleep idle", "memory", "free memory", "ram", "asleep", "sleeping"],
    anchor: "#general-sleep-idle",
  },
  {
    key: "general",
    label: "General → What's new",
    sub: "This release's new features (also in Help)",
    terms: ["what's new", "whats new", "what is new", "release notes", "changelog", "new features"],
    anchor: "#general-whats-new",
  },
  {
    key: "connections",
    label: "Connections",
    sub: "Everything MindFlock talks to: your agent, GitHub, ticket trackers",
    terms: ["connections", "connect", "integrations", "github", "token", "tracker", "tickets", "shortcut", "jira", "linear", "asana", "sign in", "login", "signed in"],
  },
  {
    key: "connections",
    label: "Connections → GitHub",
    sub: "Connect GitHub so agents can open pull requests",
    terms: ["github", "gh", "pull request", "pr", "token", "personal access token", "repo access"],
    anchor: '[data-conn="github"]',
  },
  {
    key: "connections",
    label: "Connections → Ticket tracker",
    sub: "Tickets from Jira, Linear, Shortcut, Asana or GitHub Issues, via Incoming",
    terms: ["ticket source", "add a ticket source", "add tickets", "ticket tracker", "tracker", "jira", "linear", "shortcut", "asana", "issues", "github issues", "backlog"],
    anchor: "#connections-core",
  },
  {
    key: "notifications",
    label: "Notifications",
    sub: "Where alerts go, and which events send one",
    terms: ["notifications", "notification", "notify", "alerts", "alert", "bell", "desktop", "mute", "ping", "sound", "quiet", "do not disturb", "dnd", "silence", "too many alerts", "stop alerts"],
  },
  {
    key: "notifications",
    label: "Notifications → Question pop-up",
    sub: "Pop up a session's permission and choice prompts in the middle of the screen",
    terms: ["question", "questions", "pop up", "popup", "pop-up", "ask", "asking", "dialog", "permission", "answer"],
    anchor: "#notif-ask-row",
  },
  {
    key: "notifications",
    label: "Notifications → Phone alerts",
    sub: "Push notifications to your phone (ntfy)",
    terms: ["phone", "mobile", "push", "ntfy", "alerts on my phone", "notifications on phone"],
    anchor: "#notif-phone-row",
  },
  {
    key: "coding",
    label: "Agents",
    sub: "Your default agent, its sign-in, and how new sessions start",
    terms: ["agents", "agent", "default agent", "claude", "codex", "gemini", "opencode", "aider", "cli", "permissions", "sign in", "model", "log in", "login", "signed out", "change agent"],
  },
  {
    key: "coding",
    label: "Agents → Sessions running at once",
    sub: "How many agents run together; the ticket-session limit has its own row",
    terms: ["parallel", "concurrency", "concurrent", "at once", "simultaneous", "max sessions", "max ticket sessions", "ticket sessions at once", "how many", "session limit", "limit", "queue", "max live agents"],
    anchor: "#coding-sessions-at-once",
  },
  {
    key: "coding",
    label: "Agents → Ask before it acts",
    sub: "The agent asks before it runs commands or edits files; off skips asking",
    terms: ["ask before it acts", "yolo", "skip permissions", "skip permission prompts", "auto approve", "auto-approve", "dangerously", "permission prompts", "auto yes"],
    anchor: "#agents-ask-before-acting",
  },
  {
    key: "coding",
    label: "Agents → Start in plan mode",
    sub: "The agent plans first and waits for your go",
    terms: ["plan mode", "plan first", "permission mode"],
    anchor: "#agents-plan-mode",
  },
  {
    key: "spending",
    label: "Accounts & limits → Keep usage windows warm",
    sub: "A tiny scheduled message, so a fresh usage window starts when you want it",
    terms: ["window refresh", "keep warm", "usage window", "keepalive", "anchor", "5-hour window"],
    anchor: "#wr-row",
  },
  {
    key: "providers",
    label: "Installed agents",
    sub: "Each agent here: its extra flags, program path and resume flag; add your own",
    terms: ["custom agent", "add agent", "provider", "providers", "install agent", "binary", "path", "program path", "toml", "flags", "launch flags", "extra flags", "--model", "verbose", "resume flag"],
  },
  {
    key: "accounts",
    label: "Accounts",
    sub: "Run sessions as different sign-ins or API keys",
    terms: ["accounts", "account", "api key", "openrouter", "profile", "second account", "switch account", "log in", "login", "second login", "another login", "work account", "personal account", "subscription", "claude account"],
  },
  {
    key: "localmodel",
    label: "Local model",
    sub: "Use a model running on this computer (Ollama and others)",
    terms: ["local model", "ollama", "llm", "offline model"],
  },
  {
    key: "orchestration",
    label: "Agent teams → Shared MCP servers",
    sub: "Your own MCP servers, run once for every session on this computer",
    terms: ["shared mcp", "mcp servers", "mcp server", "bridge", "stdio servers", "shared tools"],
    anchor: "#orch-shared-mcp",
  },
  {
    key: "orchestration",
    label: "Agent teams",
    sub: "Let agents start and steer sessions of their own, and how far",
    terms: ["orchestration", "mcp", "spawn", "workers", "sub-sessions", "fan out", "nesting", "parallel", "concurrency", "limits"],
  },
  {
    key: "workspace",
    label: "Projects & git",
    sub: "Where sessions' files live, and the branches they start from",
    terms: ["workspace", "worktree", "worktrees", "folder", "directory", "dir", "checkout", "branch", "base branch", "pr base"],
  },
  {
    key: "cleanup",
    label: "Disk cleanup",
    sub: "Leftover worktrees: what takes space, what can go, and why the rest stays",
    terms: [
      "cleanup",
      "clean up",
      "disk",
      "disk space",
      "space",
      "garbage",
      "garbage collect",
      "gc",
      "old worktrees",
      "leftover",
      "prune",
      "reclaim",
      "storage",
    ],
  },
  {
    key: "cleanup",
    label: "Disk cleanup → Left over",
    sub: "Deleted sessions' folders and what cleanup moved; Put back returns them",
    terms: ["left over", "leftover", "leftovers", "put back", "put away", "deleted folder", "restore folder", "recover", "undelete"],
    anchor: "#cleanup-left-over",
  },
  {
    key: "workspace",
    label: "Projects & git → Default live branch",
    sub: "The branch that means shipped, unless a repository sets its own",
    terms: ["live branch", "default live branch", "shipped", "production branch", "release branch"],
    anchor: "#workspace-live-branch",
  },
  {
    key: "workspace",
    label: "Projects & git → Where worktrees live",
    sub: "The folders new sessions' worktrees are made in",
    terms: ["where are worktrees", "worktree folder", "workspace folder", "path", "checkout location", "where are my files"],
    anchor: "#workspace-paths",
  },
  {
    key: "newwork",
    label: "Tickets, ideas and schedule → Worktree or clone",
    sub: "How ticket sessions copy the repo",
    terms: ["worktree mode", "clone", "full clone", "copy the repo", "how ticket sessions copy the repo", "ticket sessions"],
    anchor: '[id="engine.mode"]',
  },
  {
    key: "routes",
    label: "Routes & checks → Default route for batches",
    sub: "How far batches and ticket runs go alone: commit, push, open a PR, merge",
    terms: ["merge", "auto merge", "auto-merge", "merge when green", "push", "commit", "open pr", "ship", "shipping", "fast track", "autopilot", "route", "default route", "goes as far as"],
    anchor: "#workspace-goes-as-far",
  },
  {
    key: "workspace",
    label: "Projects & git → Retryable pre-commit hooks",
    sub: "Hooks MindFlock may skip when they fail without changing files",
    terms: ["pre-commit", "precommit", "pre commit", "hooks", "black", "lint", "formatter"],
    anchor: "#workspace-retry-hooks",
  },
  {
    key: "ide",
    label: "Editor",
    sub: "Which editor “Open in editor” uses",
    terms: ["ide", "editor", "cursor", "vscode", "vs code", "open in editor"],
  },
  {
    key: "ide",
    label: "Editor → Open IDE when a ticket starts",
    sub: "Open each new ticket session in your editor",
    terms: ["open ide when a ticket starts", "open ide", "ide on ticket", "open editor on ticket", "ticket ide"],
    anchor: "#ide-ticket-row",
  },
  {
    key: "security",
    label: "Access & security",
    sub: "Require an access token to open MindFlock from a browser",
    terms: ["security", "access token", "token", "password", "lock", "auth", "require token"],
  },
  {
    key: "appearance",
    label: "Appearance",
    sub: "Light or dark, colours, motion and break reminders",
    terms: ["appearance", "theme", "color", "colour", "accent", "reduce motion", "motion", "take a break", "break", "idle flock", "birds", "animation", "animations", "darker", "brighter", "contrast", "colors", "look"],
  },
  {
    key: "appearance",
    label: "Appearance → Density",
    sub: "Comfortable or Compact: how much fits on screen",
    terms: ["density", "compact", "comfortable", "row height", "smaller", "dense", "more on screen"],
    anchor: "#appearance-density",
  },
  {
    key: "appearance",
    label: "Appearance → Terminal scroll speed",
    sub: "How far the mouse wheel scrolls a terminal, on desktop and on the phone",
    terms: ["scroll", "scroll speed", "wheel", "mouse wheel", "scrolling", "terminal scroll"],
    anchor: "#scroll-speed-row",
  },
  {
    key: "appearance",
    label: "Appearance → Mode",
    sub: "Light or dark (Ctrl+Shift+L or More in the top bar switches too)",
    terms: ["dark", "light", "dark mode", "light mode", "night mode", "mode"],
    anchor: "#mode-swatches",
  },
  // Appearance › Layout (SPEC §9.3, T-070): the Customize window's pages
  // and the bars' optional items, edited on the page now.
  {
    key: "appearance",
    label: "Appearance → Sidebar",
    sub: "Which bars sit around your session list, in what order, and the finder",
    terms: ["customize", "sidebar", "sidebar bars", "tools bars", "bar order", "reorder bars", "hide a bar", "find a session", "magnifier", "session filter", "needs you first", "sort sessions"],
    anchor: "#appearance-layout-sidebar",
  },
  {
    key: "appearance",
    label: "Appearance → Tile head",
    sub: "The tabs and buttons along the top of a session tile, with a preview",
    terms: ["tile head", "pane header", "tile header", "header buttons", "header tabs", "customize header", "pin to header"],
    anchor: "#appearance-layout-tile",
  },
  {
    key: "appearance",
    label: "Appearance → Bars",
    sub: "What the upper and bottom bars show: mic, Help, branch, route, ports, usage…",
    terms: ["bars", "show in the bar", "hide from the bar", "upper bar", "lower bar", "bottom bar", "status bar", "ports", "branch in the bar", "route in the bar", "usage in the bar", "computers in the bar", "working counts", "mic button", "help button"],
    anchor: "#appearance-layout-bars",
  },
  // Settings › Keyboard (T-070): the shortcut editor; the "?" sheet only reads.
  {
    key: "keyboard",
    label: "Keyboard",
    sub: "Every shortcut: change one, add another key, or put the defaults back",
    terms: ["keyboard", "shortcut", "shortcuts", "keys", "hotkeys", "keybindings", "key bindings", "rebind", "change a key", "reset shortcuts"],
  },
  {
    key: "devices",
    label: "Your computers",
    sub: "Pair your other computers and share settings between them",
    terms: ["devices", "device", "your devices" /*w:old*/, "this device" /*w:old*/, "add a device" /*w:old*/, "computer", "computers", "pair", "pairing", "sync", "settings sync", "tailscale", "reachable", "remote"],
  },
  {
    key: "devices",
    label: "Your computers → Which computer auto-starts work",
    sub: "The one computer that handles PR review comments and new issues",
    terms: ["which computer auto-starts work", "pr review and issue handling", "run here", "automation device", "automation computer", "your devices" /*w:old*/, "runs on"],
    anchor: "#devices-run-here",
  },
  // When this computer runs short (MemoryLow.tsx, judge 6 daily 4): the
  // card and each step of its ladder, found by their own words.
  {
    key: "devices",
    label: "Your computers → When this computer runs short",
    sub: "Memory or CPU: what MindFlock does by itself, gentlest first",
    terms: ["runs short", "running short", "low memory", "memory low", "memory full", "out of memory", "cpu busy", "overloaded" /*w:old*/, "ladder", "memory pressure"],
    anchor: "#memory-low",
  },
  {
    key: "devices",
    label: "Your computers → New starts wait",
    sub: "Step 1 when this computer runs short: a new session waits for room",
    terms: ["new starts wait", "starts wait", "wait for room", "hold new sessions", "queue new sessions"],
    anchor: "#memory-low-starts",
  },
  {
    key: "devices",
    label: "Your computers → Put idle sessions to sleep",
    sub: "Step 2 when this computer runs short: idle agents give back memory",
    terms: ["sleep idle", "idle sessions", "put to sleep", "sleep sessions", "shed idle", "memory sleep"],
    anchor: "#memory-low-sleep",
  },
  {
    key: "devices",
    label: "Your computers → Move sessions to another computer",
    sub: "Step 3 when this computer runs short: Automatically, Ask me or Never",
    terms: ["move sessions", "auto move", "automove", "move automatically", "move to another computer", "offload" /*w:old*/, "placement"],
    anchor: "#memory-low-move",
  },
  {
    key: "devices",
    label: "Your computers → Move them to",
    sub: "Which of your computers take sessions when this one runs short",
    terms: ["take sessions", "takes sessions", "computers that take sessions", "move them to", "where sessions move", "move target", "targets"],
    anchor: "#memory-low-targets",
  },
  {
    key: "devices",
    label: "Your computers → Never moved",
    sub: "Sessions you pinned, and the kinds that never move by themselves",
    terms: ["never moved", "never move", "pinned sessions", "pin a session", "don't move"],
    anchor: "#memory-low-never",
  },
  {
    key: "devices",
    label: "Your computers → Coming back",
    sub: "When this computer has room again: bring moved sessions home",
    terms: ["coming back", "come back", "move back", "bring back", "return sessions"],
    anchor: "#memory-low-back",
  },
  {
    key: "devices",
    label: "Your computers → Pause new turns",
    sub: "Step 4 when this computer runs short: agents wait before a new turn",
    terms: ["pause new turns", "pause turns", "last resort"],
    anchor: "#memory-low-pause",
  },
  {
    key: "devices",
    label: "Your computers → You",
    sub: "Your name, and who MindFlock's commits are authored as",
    terms: ["name", "my name", "email", "git author", "author", "commit name", "commit email", "identity", "git name", "git email"],
    anchor: "#person-card",
  },
  {
    key: "devicesync",
    label: "Your computers → Settings sync",
    sub: "The same settings on every computer of yours, and the ones kept different",
    terms: ["settings sync", "sync settings", "share settings", "keep different", "pinned settings", "unpin"],
    anchor: "#settings-sync-row",
  },
  {
    key: "devicereach",
    label: "Your computers → Reach from anywhere",
    sub: "Tailscale on this computer, the private tunnel, and one phone link for all",
    terms: ["reach from anywhere", "tailscale", "tunnel", "no tailscale", "phone link", "shared link", "one link"],
    anchor: "#devices-anywhere",
  },
  {
    key: "devicessh",
    label: "Your computers → Add over SSH",
    sub: "Install MindFlock on a computer you can ssh into, and add it",
    terms: ["ssh", "add over ssh", "remote install", "server", "vps"],
    anchor: "#devices-ssh",
  },
  {
    key: "devicerollout",
    label: "Your computers → Update rollout",
    sub: "Update every computer of yours, one at a time",
    terms: ["update all", "rollout", "update my computers", "update devices", "behind"],
    anchor: "#devices-update",
  },
  {
    key: "mobile",
    label: "Your phone",
    sub: "Use MindFlock itself from your phone, over Tailscale",
    terms: ["phone", "mobile", "qr", "qr code", "use on phone", "iphone", "app store", "tailscale"],
  },
  {
    key: "mobile",
    label: "Your phone → Phones signed in",
    sub: "A sign-in for each phone, signed out here one by one",
    terms: ["paired phones", "phones signed in", "sign out phone", "each phone signs in", "phone pairing"],
    anchor: "#mobile-pairing",
  },
  {
    key: "voice",
    label: "Voice",
    sub: "Speech engines for talking to sessions: built in, local models or a host",
    terms: ["voice", "speech", "microphone", "mic", "dictation", "recognition", "whisper", "piper", "text to speech", "tts", "stt", "talk", "spoken replies","read replies aloud","push to talk","hold to talk","click to talk", "approve dialogs by voice", "wake word", "hey mindflock", "listen for mindflock", "standby", "privacy", "audio"],
  },
  {
    key: "voicewords",
    label: "Voice → Voice words",
    sub: "The words that send, stop and start over, and the wake word",
    terms: ["keywords", "voice words", "over", "over and out", "disregard", "wake word", "radio words", "stop words"],
    anchor: "#voice-words",
  },
  {
    key: "pronounce",
    label: "Voice → Say it as",
    sub: "Words the voice gets wrong, respelled the way they should sound",
    terms: ["say it as", "pronounce", "pronunciation", "respell", "how it says"],
    anchor: "#voice-pronounce",
  },
  {
    key: "peer",
    label: "People",
    sub: "Invite someone and share one folder with their agent",
    terms: ["people", "peer", "share", "invite", "collaborate", "teammate", "pair", "pairing", "join", "link", "safety number", "joint task", "connections to people"],
  },
  {
    key: "peer",
    label: "People → How they reach you",
    sub: "The relay, port and addresses people on other networks use",
    terms: ["relay", "cloudflare", "cloudflared", "peer port", "advertise", "egress", "relay url"],
    anchor: "#peer-relay-field",
  },
  {
    key: "extensions",
    label: "Extensions",
    sub: "Add-ons that bring their own sidebar bar and commands",
    terms: ["extensions", "extension", "addon", "plugin", "database"],
  },
  {
    key: "doctor",
    label: "Doctor",
    sub: "Check git, tmux and your agent are installed, and fix what's missing",
    terms: ["doctor", "install", "dependencies", "missing", "diagnose", "health", "troubleshoot", "fix"],
  },
  {
    key: "logs",
    label: "System logs",
    sub: "MindFlock's own logs, to paste into a bug report",
    terms: ["logs", "log", "errors", "debug"],
  },
  // Health (T-067): what moved into folds or gained a row there.
  { key: "connections", label: "Connections → Install everything missing", sub: "One button on the Connections summary installs the tools this computer lacks", terms: ["install everything", "install missing", "missing tools", "dependencies", "tmux", "git"], anchor: "#health-summary" },
  { key: "connections", label: "Connections → Other agents on this computer", sub: "Agent CLIs found here besides your default, with Test", terms: ["other agents", "codex", "gemini", "installed agents", "agent cli"], anchor: "#connections-other-agents" },
  { key: "connections", label: "Connections → More connections", sub: "Computers and people, agent orchestration, databases, phone push, extensions", terms: ["mcp", "database", "databases", "ntfy", "phone push", "orchestration", "devices", "computers", "system"], anchor: "#connections-advanced" },
  { key: "thiscomputer", label: "Health → Agents running at once", sub: "How many agents run at once on this computer; more wait in line", terms: ["agents at once", "how many agents", "max agents", "live agents"], anchor: "#health-agents-at-once" },
  { key: "thiscomputer", label: "Health → Memory thresholds", sub: "When free memory counts as low or critical, and sleeping sooner then", terms: ["memory threshold", "low memory", "critical memory", "out of memory", "memory pressure", "ram"], anchor: "#health-memory-low" },
  { key: "logs", label: "Health → First-start report", sub: "What mindflock serve printed the first time it ran", terms: ["first start", "first-start", "serve report", "startup report"], anchor: "#logs-first-start" },
  {
    key: "advanced",
    label: "Updates → Updates",
    sub: "Automatic updates, the version you're on, Update now",
    terms: [
      "update",
      "updates",
      "automatic updates",
      "auto update",
      "auto-update",
      "autoupdate",
      "version",
      "upgrade",
      "new version",
      "release",
      "check for updates",
    ],
    anchor: "#set-updates",
  },
  {
    key: "advanced",
    label: "Updates",
    sub: "Updates, restarting the server, uninstall",
    terms: ["engine", "engine & updates", "engine and updates", "restart", "update", "updates", "upgrade", "version", "restart server", "uninstall"],
  },
  {
    // The section was "New work" before 1.0: its old name still finds it
    // (judge 2 N9: it is called Incoming, as the page it sets up).
    key: "new-work",
    label: "Incoming → Sources",
    sub: "Where new work comes from: tickets, pull requests and issues",
    terms: ["new work", "incoming work", "sources", "where work comes from"],
    anchor: "#new-work-sources",
  },
  {
    key: "new-work",
    label: "Incoming → Ticket sessions",
    sub: "Tickets as MindFlock sessions, how many at once, and how they copy the repo",
    terms: ["ticket sessions in mindflock", "ticket sessions", "tmux", "terminal tab", "engine enabled", "bare tmux"],
    anchor: '[id="engine.enabled"]',
  },
  {
    key: "experimental",
    label: "Experimental",
    sub: "Advanced, rarely needed or unfinished things, off until you turn them on",
    terms: ["experimental", "experiments", "labs", "beta", "advanced", "unfinished"],
  },
  {
    key: "experimental",
    label: "Experimental → Code tree",
    sub: "The Map tab: the project's folders with the files your sessions changed",
    terms: ["code tree", "code map", "map", "map tab", "tree", "folders", "picture of the code"],
    anchor: "#experimental-code-tree",
  },
  // The rest of Settings › Experimental (SPEC §9.7, T-162): each row, by the
  // words people used for it in 0.x.
  ...(
    [
      ["own-ext", "Your own extensions", "Load your own code from ~/.mindflock/extensions, with no sandbox", ["own extensions", "user extensions", "custom extension", "extensions folder", "plugin", "plugins"]],
      ["shell-hooks", "Shell hooks folder", "Run your scripts in ~/.mindflock/hooks when a session event happens", ["hooks", "shell hooks", "hooks folder", "event scripts", "script on event"]],
      ["placement", "Placement details", "Each computer's fit score in New, and its report in Your computers", ["placement", "fit score", "scores", "device report", "computer report", "why here", "where it ran"]],
      ["wait-run", "Picked routes wait for Run", "A route picked for a session waits for you to press Run", ["ready", "press run", "start on run", "two step", "wait for run", "wait for run after picking a route"]],
      ["loops", "Queue loops", "Keep re-running a queued prompt, or every N min", ["loop", "loops", "keep re-running", "repeat prompt", "every n minutes", "queue loop"]],
      ["engine", "Engine tuning", "Heavy commands at once, memory allowances for agents and helpers", ["heavy slots", "heavy_slots", "agent memory", "helper memory", "memory allowance", "warmup", "engine"]],
      ["own-window", "Views in their own window", "The Canvas or Needs you in a window of its own, or dragged out", ["pop out", "popout", "own window", "new window", "tear off", "second window"]],
      ["logs-pane", "Logs as a pane", "System logs beside your sessions", ["logs pane", "log pane", "open as pane", "system logs"]],
      ["classic-phone", "The phone's classic layout", "The phone page as it was before 1.0, switched on the phone", ["classic layout", "old phone page", "layout=classic", "mobile classic"]],
      ["joint", "Tasks shared with a linked person", "Split a task, agree what each side delivers, and copy their work into your repo", ["joint task", "contract", "mirror", "shared task"]],
      ["guest-chat", "Session chat for guests", "A guest can send you messages in the session their link opens", ["chat", "guest chat", "session chat", "talk to guest"]],
      ["people-canvas", "People blocks on the Canvas", "A block per linked person on Routes › Canvas", ["people blocks", "person block", "people on canvas"]],
      ["start-branch", "Pick the starting branch", "New › More options lists your branches; off, work starts from main", ["base branch", "start branch", "cut from", "fork from"]],
      ["trust", "Other ways to trust a computer", "Trusted Tailscale accounts, remote control, or a pasted token", ["trusted accounts", "tailnet trust", "remote control", "pair by token", "pasted token"]],
    ] as const
  ).map(([id, label, sub, terms]): SettingsSearchEntry => ({ key: "experimental", label: "Experimental → " + label, sub, terms: [...terms], anchor: "#experimental-" + id })),
  // Appearance › Layout › Optional items (SPEC §12.0, T-162): off by default.
  ...(
    [
      ["state-word", "Show the state word on rows", "“Asks you” or “Failed” in words on sidebar rows", ["state word", "status word", "state chip", "words on rows"]],
      ["running-time", "Show running time", "How long each session has been going, on its row", ["running time", "run time", "how long", "elapsed", "age"]],
      ["upper-version", "Version in the bar", "The version beside the logo", ["version", "version number", "show version"]],
      ["upper-scheduled", "Scheduled button in the bar", "One click to Incoming › Scheduled", ["schedule button", "scheduled button", "schedule in the bar"]],
      ["upper-ideas", "Ideas button in the bar", "One click to your ideas", ["ideas button", "ideas in the bar"]],
    ] as const
  ).map(([id, label, sub, terms]): SettingsSearchEntry => ({ key: "appearance", label: "Appearance → " + label, sub, terms: [...terms], anchor: "#appearance-layout-" + id })),
  // Rows a screen draws itself, by the words on the row (judge 6 daily 4):
  // __tests__/settingsEveryRow.test.ts walks every <Row id label> and fails
  // on one search cannot find.
  ...(
    [
      ["general", "General", "card-words", "Words on the buttons", "The Yes and No words on a Needs you card", ["yes and no", "answer words", "button labels"]],
      ["notifications", "Notifications", "notif-bell", "The bell", "The top bar's list of every alert, always on", ["bell", "alert list", "all alerts"]],
      ["notifications", "Notifications", "notif-long-command-pointer", "When a command counts as long", "The long-command alerts; their minutes are set in General", ["long command", "long commands", "command finished"]],
      ["coding", "Agents", "coding-workers-limits", "Workers' limits", "Sessions an agent starts have limits of their own", ["worker limits", "workers limits", "limits for workers"]],
      ["advanced", "Updates", "upd-auto-row", "Install updates automatically", "The desktop app installs a new version by itself", ["auto update", "automatic updates", "update automatically"]],
      ["advanced", "Updates", "upd-restart", "Restart server & UI", "Sessions keep running; this window reloads once it answers", ["restart", "restart server", "restart mindflock", "reload"]],
      ["doctor", "Doctor", "settings-doctor-summary", "Tools MindFlock needs", "Which tools are installed, and Install for the missing ones", ["missing tools", "install tools", "requirements", "dependencies"]],
      ["experimental", "Experimental", "experimental-traffic", "Site traffic", "Stars, downloads and link clicks for MindFlock itself (dev builds)", ["traffic", "stars", "downloads", "link clicks"]],
      ["extensions", "Extensions", "ext-bars", "A bar for each extension", "In the sidebar's Tools, when its bars are on", ["extension bars", "extension bar", "sidebar bars"]],
      ["localmodel", "Local model", "lm-test-row", "Test connection", "Asks your local model server whether it answers", ["test local model", "check connection", "test the server"]],
      ["localmodel", "Local model", "lm-model-row", "Model", "Which model on your local server runs the agent", ["local model name", "which model", "ollama model"]],
      ["devices", "Your computers", "memory-low-log", "What moved, and why", "The sessions MindFlock moved or put to sleep, and the reason", ["what moved", "move log", "moved sessions", "why it moved"]],
      ["voice", "Voice", "voice-own-models", "Your own model server", "Speech on any server with the OpenAI shape, at its URL", ["own model server", "speech server", "whisper server", "openai compatible"]],
      ["voice", "Voice", "voice-confirm-row", "Spoken confirmations", "Says “Sent.” or “Cleared.” for what you did, even with replies off", ["spoken confirmation", "say sent", "confirmations"]],
      ["voice", "Voice", "voice-sounds-row", "Sounds", "A chime when the mic starts listening, another when it stops", ["mic sounds", "chime", "beep"]],
      ["voice", "Voice", "voice-ptt-row", "Push to talk", "Hold the mic while you speak, or press once to start and stop", ["push to talk", "hold to talk", "press to talk", "ptt"]],
      ["voice", "Voice", "voice-assistant-voice-row", "Its voice", "The voice assistant's own voice, built in on this computer", ["assistant voice", "voice of the assistant"]],
      ["voice", "Voice", "voice-assistant-model-row", "Model", "The model the voice assistant works out what you asked with", ["assistant model", "voice model"]],
      ["voice", "Voice", "voice-try-say-row", "The voice", "Try it: speaks a test sentence through the speakers", ["try the voice", "test speech", "test speaker"]],
      ["voice", "Voice", "voice-try-hear-row", "Recognition", "Try it: listens a few seconds and shows what it heard", ["test the mic", "test recognition", "speech recognition"]],
      ["pronounce", "Say it as", "voice-pronounce-add-row", "Add a word", "Respell a word the voice says wrong", ["add pronunciation", "respell", "new word"]],
      ["logs", "System logs", "logs-source-row", "Which log", "The server's log, or the ticket and PR pipeline's", ["server log", "pipeline log", "choose log"]],
      ["logs", "System logs", "logs-follow-row", "Follow the log", "Reads the log again every 3 seconds while it is open", ["tail", "follow", "live log"]],
      ["accounts", "Accounts", "acct-default", "Account new sessions start on", "The login or key a session uses when it isn't given one", ["default account", "default login", "default key"]],
      ["peer", "People", "peer-relay-address", "Relay address", "Someone who joined at an older address pastes this into Reconnect", ["relay", "reconnect address"]],
    ] as const
  ).map(([key, head, id, label, sub, terms]): SettingsSearchEntry => ({ key, label: head + " → " + label, sub, terms: [...terms], anchor: "#" + id })),
];

/** How well `entry` matches `q` (already lower-cased, trimmed): lower is
 * better, -1 is no match. The title (label) first, then the hidden terms,
 * then the subtitle: a whole label part → exact term → a label word starts
 * with it → a term starts with it → in the label → in a term → a subtitle
 * word starts with it → a whole term inside a longer query ("how many
 * sessions"). */
export function settingsMatchScore(entry: SettingsSearchEntry, q: string): number {
  if (q.length < 2) return -1;
  const label = entry.label.toLowerCase();
  const terms = entry.terms.map((t) => t.toLowerCase());
  const wordStart = (text: string) => (" " + text.replace(/[^a-z0-9]+/g, " ")).includes(" " + q);
  if (label === q || label.split(" → ").includes(q)) return 0;
  if (terms.includes(q)) return 1;
  if (wordStart(label)) return 2;
  if (terms.some((t) => t.startsWith(q))) return 3;
  if (label.includes(q)) return 4;
  if (q.length >= 3 && terms.some((t) => t.includes(q))) return 5;
  if (q.length >= 3 && wordStart(entry.sub.toLowerCase())) return 6;
  if (terms.some((t) => t.length >= 3 && q.includes(t))) return 7;
  return -1;
}

/** A query only reaches a Settings entry by holding one of its terms
 * somewhere inside it (settingsMatchScore's last tier): "refactor the retry
 * logic" holds "log". The palette treats that as no real match when it
 * decides whether "New session: <text>" leads. */
export const LOOSE_SETTINGS_SCORE = 7;

/** Some Settings entry matches `query` better than by merely containing one
 * of its terms. */
export function settingsMatchStrong(query: string): boolean {
  const q = String(query || "").trim().toLowerCase();
  return SETTINGS_SEARCH.some((e) => {
    const s = settingsMatchScore(e, q);
    return s >= 0 && s < LOOSE_SETTINGS_SCORE;
  });
}

/** The matching entries, best first (ties keep list order), at most `limit`. */
export function searchSettings(query: string, limit = 5): SettingsSearchEntry[] {
  const q = String(query || "").trim().toLowerCase();
  return SETTINGS_SEARCH.map((e, i) => ({ e, i, s: settingsMatchScore(e, q) }))
    .filter((x) => x.s >= 0)
    .sort((a, b) => a.s - b.s || a.i - b.i)
    .slice(0, limit)
    .map((x) => x.e);
}

let revealSeq = 0;

/** Scroll Settings to `selector` once the screen has rendered, opening any
 * fold around it. Gives up quietly after ~1 s (the screen may not have it). */
export function revealInSettings(selector: string): void {
  if (typeof document === "undefined") return;
  let tries = 0;
  const look = () => {
    const el = document.querySelector<HTMLElement>("#settings-screens " + selector);
    if (!el) {
      if (++tries < 30) setTimeout(look, 35);
      return;
    }
    for (let d = el.closest("details"); d; d = d.parentElement?.closest("details") ?? null) d.open = true;
    if (el instanceof HTMLDetailsElement) el.open = true;
    // A More options fold (ui/Card's, or settingsMode's AdvancedFold) opens
    // on the reveal event naming a row inside it (ui/Card revealRow); it
    // renders open on the next frame.
    const fold = el.closest(".ui-card-fold, [data-more-fold]");
    if (fold) {
      if (!el.id) el.id = "mf-reveal-" + ++revealSeq;
      document.dispatchEvent(new CustomEvent(REVEAL_EVENT, { detail: { id: el.id } }));
      setTimeout(() => el.scrollIntoView?.({ block: "start" }), 40);
      return;
    }
    el.scrollIntoView?.({ block: "start" });
  };
  setTimeout(look, 0);
}

/** Palette rows for `query`: "Settings → …" with the entry's subtitle under
 * it, each opening its screen. */
export function settingsActions(query: string): Array<{ label: string; sub: string; hint?: string; run(): void }> {
  return searchSettings(query).map((e) => ({
    label: "Settings → " + e.label,
    sub: e.sub,
    hint: "settings",
    run: () => {
      openSettings(e.key);
      if (e.anchor) revealInSettings(e.anchor);
    },
  }));
}
