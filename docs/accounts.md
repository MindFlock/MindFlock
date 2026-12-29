# Accounts (auth profiles)

> Not to be confused with the **person** ([people.md](people.md)): an auth
> profile is which agent-CLI login a session runs under; the person is who
> all of your computers belong to, stamped on sessions, claims and MindFlock's
> own commits.

Run different sessions as different identities — a personal Claude
subscription next to a work one, or an OpenRouter key with its own model —
without logging any CLI out. An **auth profile** names one identity; every
session runs under exactly one (or under none, which is each CLI's own
ambient login — the pre-feature behaviour, and still the default).

## In short

- **Add a second account:** Settings › **Accounts & limits** › **Add a second
  Claude account** (or Codex). It signs in once, in its own folder. Your own
  login is not touched.
- **Pick the account** for one session with New's account chip, or the tile's
  ⋯ › **Account**.
- **When an account hits its limit** (a row on each agent's card, from two
  accounts up):
  - **Wait for reset:** its sessions wait, and say when the account resets.
  - **Ask me:** one card in Needs you asks whether to switch.
  - **Switch and continue:** the session carries on, with the same
    conversation, on the next account with room.

  A new pool starts on **Switch and continue**. A pool you already had in
  0.24 starts on **Wait for reset**, so nothing switches until you choose it.
- **Keep one account for sessions I start:** work that starts by itself
  never uses that account.

Rotation is for one person or team that pays for several plans. Do not use
it to share one plan between people.

## The three kinds

| Kind | What it is | How it reaches the CLI |
|---|---|---|
| `account` | A second login of the CLI itself, isolated in its own config dir (`~/.mindflock/accounts/<id>` unless you point it elsewhere) | claude: `CLAUDE_CONFIG_DIR`; codex: `CODEX_HOME` |
| `api_key` | A vendor API key injected at launch (metered, no subscription) | claude: `ANTHROPIC_API_KEY`; codex/aider/goose: `OPENAI_API_KEY` (+ the CLI's own model flag when a model is pinned) |
| `openrouter` | An OpenRouter key, optionally pinned to a model | claude: `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN` (OpenRouter's Anthropic-compatible endpoint); codex: its OpenAI-compatible path; aider/goose: native OpenRouter support |

Every profile can also carry raw `env` overrides, which apply to **any** CLI —
the escape hatch for user-defined providers the typed kinds don't know. There is
no field for these in the UI or the CLI yet: add them by hand to the profile's
entry in `~/.mindflock/settings.json`. They survive a UI save (the masked
values are restored on write-back).
A combination with no route (e.g. an OpenRouter profile on `cline`) is
reported out loud — the session keeps the CLI's own login and the UI/CLI says
so — rather than launched with invented env.

> **Claude account isolation on macOS** needs Claude Code ≥ 2.1.144, which
> scopes its Keychain entry per `CLAUDE_CONFIG_DIR`. Older builds share one
> Keychain item, so two subscription logins would clobber each other. Linux
> stores credentials in the config dir and isolates on every version.

## Setting it up

**Web UI** — Settings › **Accounts & limits** (SPEC §9.4): a card per agent
pool with its accounts in order — drag one by its grip (or ↑ ↓ on the grip)
to change the order the usage popover, new sessions and the New dialog
follow — each with its plan, a 5-hour and a week bar ending in its reset,
and ⋯ *Rename · Sign in again* (the CLI's own login in an in-app terminal
scoped to that account's folder, `WS
/api/providers/{name}/login-terminal?profile=<id>`) *· Keep for sessions I
start · Leave out of rotation · Remove*. The pool's rules sit inside its
card (at a limit, early switch, in order or spread evenly, the kept account,
shared history); one account shows what happens at its limit and *+ Add a
second Claude account*. The **API keys** card adds a key (who it is for,
then where it is from: the agent's maker or OpenRouter, its name, the key);
*Test key* on an OpenRouter key reports its real spend and lists the models
it can reach, turning the model field into a picker. Its More options pick
the account new sessions start on. `mindflock accounts login <id>` signs an
account in from a terminal.

**Add an account** (Settings → **Accounts & limits** → *Add an account*) is the
three-step way to sign in a second login of Claude Code or Codex, never by
copying a login:

1. **Name** — "Work". The account's entry and its own folder are made
   (`~/.mindflock/accounts/<id>`), with your skills, settings and MCP servers
   in place but no login.
2. **Sign in** — the CLI's own login runs in a small terminal under *Show
   sign-in details* (open from the start for Claude Code, which asks two
   questions before it prints a link); its browser page opens from there.
   *Copy sign-in link* (`GET /api/providers/{name}/login-link?profile=<id>`)
   copies the link the terminal printed, for a private window when your
   browser is signed in to another account. The step watches the account's
   folder (`GET /api/connections/accounts` → `profiles[id].identity`) and
   reads back **"✓ Signed in as you@company.com · Team plan"** from the
   files the CLI wrote — no network call, never a token. A login that is the
   same account as another one (same account in the same organization or
   workspace) reads **"That's the same account as Personal, so it adds no
   room. Sign in with a different one."** (`same_account_as`) and adds
   nothing.
3. **Place in order** — where the account goes in the agent's order
   (`PUT /api/settings/auth-profiles/pools/{agent}`).

Leaving before the sign-in lands leaves nothing behind: the terminal closes
and `POST /api/providers/{name}/login-close?profile=<id>&discard=1` removes
the new entry and its folder (`profile_home.discard_new_account`). The
server does that only for an account that is not signed in, or is a second
login of one account, in a folder MindFlock made, with no session on it, not
the default, and with no conversations of its own; anything else is kept
and the reason is returned. While a sign-in terminal is open its account
counts as busy, so its history is not moved under it.

**CLI** — the same store, scriptable:

```console
$ mindflock accounts add work --label 'Work'     # a second Claude login
$ mindflock accounts login work                  # the CLI's own login, in that account's dir;
                                                 # says who signed in, refuses a second login of one account
$ mindflock accounts add or --kind openrouter --key sk-or-… --model anthropic/claude-sonnet-4.5
$ mindflock accounts                             # list; '*' marks the default
$ mindflock accounts use work                    # default for new sessions
$ mindflock new -p "fix the flaky test" --account personal
```

`mindflock accounts` goes through the running server when there is one (so the
app picks changes up immediately) and falls back to
`~/.mindflock/settings.json` otherwise. Secrets live in that file (mode 0600)
and are masked on every API read.

MindFlock's own **Assistant** window is a session too: with an app-wide default
account configured it runs as that account rather than spending the CLI's
ambient login.

### Adding an account on another of your computers

Settings › **Accounts & limits** › **Accounts on your other computers** lists
each of your own computers (on your "Your computers" roster). For
one that knows how, *Add a Claude Code account…* signs an account in **on that
computer** from here: name it, then its sign-in runs there and only its
terminal shows here. The login stays on that computer; nothing is copied to
this one, and this computer's accounts list does not change. When it lands
the window reads **"Signed in. mac-mini's accounts list shows Work."** An
older MindFlock there reads *Open mac-mini's settings to add an account
there.*, as one that isn't connected reads *mac-mini isn't connected right
now.*

Only Claude Code: Codex's `codex login` finishes through a browser page on
its own computer's `localhost`, which a browser here can't reach.

**Who can open one.** The computer the sign-in runs on (`core/remote_login`,
the host half) accepts it only from another of your own computers: the
fleet key as the `Authorization: Bearer` header (never a cookie or
`?token=`, which a phone's link carries), the `X-MindFlock-Remote` marker
naming a live member that isn't itself, and the link agreeing (the devices
tunnel, a tailnet address that maps to that same member, or this machine).
A person (peer link), a guest, an answer-only phone and a plain access token
are refused. The computer you start it from sends the key only to a member
under its recorded tailnet name in the same group, and checks the answer's
proof (an HMAC with the fleet key over a fresh nonce, both names and the
sign-in's id), so a computer that isn't one of yours can't pose as one.
Starting one is for the person at this computer only: a relayed request, a
phone or a guest gets **403**.

**What runs there.** The far side makes the account itself: it checks the
name (no control or direction characters, at most 60 characters, a letter
or digit in it), makes the id and folder from it the way *Add an account*
does, and runs the agent's own sign-in command for that folder, built from
its provider and its stored entry. Nothing the caller sends reaches a
command line, a path or an environment variable. The window has no shell
after the sign-in (`provider_login.ensure_login_session(..., then_shell=False)`).

**It ends by itself** when signed in (input is cut the moment the login
lands), when either side closes it, when the link drops, when its terminal
never opens within a minute, and after 15 minutes. One at a time per
account, three at most per computer. An account it made that didn't sign
in is removed as *Add an account* does (`discard_new_account`).

**Nothing is kept.** Only the terminal's bytes cross. No login file, token
or key comes to this computer; the sign-in's id travels in a header, never
a URL; neither side logs the terminal's text or what was typed, and sign-in
windows (this one, the local one and GitHub's) are never saved to disk as
scrollback (`scrollback_store.SIGN_IN_PREFIX`).

## Which profile a session runs under

The same tri-state as per-session launch flags:

- **unset** — the app-wide default profile (Settings → Accounts & limits, or
  `mindflock accounts use`). `$MINDFLOCK_AUTH_PROFILE` in the server's own
  environment overrides both, and says so: the Accounts screen reports the env
  value and disables the picker rather than letting you save a default every
  session would then ignore;
- **`default`** — explicitly none: the CLI's own login;
- **a profile id** — pinned to that identity.

Pick it in the New dialog's Account select, or per session after the fact: the
pane header grows an `@account` chip (once at least one profile exists) — click
it to **hot-swap**. Sessions started from a ticket, an issue or a PR take the
app-wide default; there is no per-ticketing-source account setting.
A swap persists the pin and restarts the agent tmux session under the new
identity; the worktree, shell pane and diff survive.

**One conversation per account, per session.** A conversation belongs to the
account that created it — its transcript lives under that identity's config dir
and the other one cannot open it. So each session keeps a thread per identity:
`backend/providers/thread_markers.py` writes `<window>@<account>.thread`
alongside the current marker (the in-session activity hook reads
`$MINDFLOCK_PROFILE_ID` to know which account it is running as), and a swap
re-points the current marker at the incoming identity's own thread before the
relaunch. Swapping back reopens the conversation you left; a first swap to an
identity has nothing to restore and starts fresh. The chip's toast says which
of the two happened. Copies of a session inherit its profile.

Which conversation comes along depends on who swaps:

- **The account chip** (your own swap) never carries the open
  conversation. It reopens the incoming account's own last thread in this
  session, or starts a new conversation when it has none, and copies
  nothing. While a pool shares conversation history (the default, see
  "Accounts in a pool share conversation history" below), every account's
  conversations live in your own login's history, so `claude --resume`
  under any of them lists them all and a resumed conversation continues on
  the plan of whichever account resumed it.
- **A switch at a usage limit** (below, "Switching at a limit") carries the
  open conversation to the next account. Where both accounts read one
  history folder there is nothing to copy; otherwise the one transcript is
  copied first (`carry_transcript`, below).

## A second account feels like the first

A CLI account's config dir used to start empty: no skills, agents, commands,
plugins, settings, `CLAUDE.md` or MCP servers. Now every account dir is set up
as a view of your own CLI home (`~/.claude`, `~/.codex`, or the server's
`$CLAUDE_CONFIG_DIR` / `$CODEX_HOME` unless that names an account's folder:
see "Your own home" below). This happens each time a session starts
on the account and before its sign-in. An account made before this existed is
set up the first time it is used. When nothing has changed the check costs a
few file stats.

What happens to each entry is data, one table per CLI in
`backend/providers/profile_home.py`:

| | Claude Code | Codex |
|---|---|---|
| **Linked** (a symlink from the account to your home; a skill added under either shows in both; copied once where the platform refuses symlinks) | `skills/`, `agents/`, `commands/`, `rules/`, `output-styles/`, `plugins/`, `hooks/` | `skills/`, `plugins/`, `prompts/`, `rules/` |
| **Copied, kept in step** until the account edits its copy | `keybindings.json` | `config.toml`, `AGENTS.md`, `AGENTS.override.md`, `hooks.json` |
| **Merged per key** (your home's file is the base; a key the account set, changed or removed stays the account's) | `settings.json` | — |
| **Imported** (a one-line `@/path/to/your/.claude/CLAUDE.md` import, so edits to yours reach every account) | `CLAUDE.md` | — |
| **Entries added when missing** | `.claude.json` → `mcpServers` only | — |
| **History**, linked while the pool shares history (the default) | `projects/`, `todos/`, `tasks/`, `plans/`, `file-history/`, `shell-snapshots/`, `history.jsonl` | `sessions/`, `archived_sessions/`, `history.jsonl` |
| **Never touched** (the login and per-login state) | `.credentials.json`, the rest of `.claude.json` (its `oauthAccount`), `sessions/`, `session-env/`, `statsig/`, `ide/`, caches … | `auth.json`, the SQLite state files, `log/`, caches … |

Rules it keeps:

- **A login is never copied.** Claude's refresh token rotates: a copied login
  that refreshes logs the other install out. Provisioning never links,
  copies or writes a login file. Each account signs in on its own.
- **Your own home is not written**, except its history while the pool
  shares it (below). Links point from the account to your home. An account
  whose folder is your CLI home (or sits inside it, or holds it) is left
  alone. Under pytest the real CLI homes are never read.
- **What the account owns stays.** A folder with content in it, a file the
  account edited, or a file that will not parse is never replaced. Only an
  empty folder the CLI made before provisioning makes way for a link.
- **Identity settings are not inherited.** `apiKeyHelper`,
  `forceLoginMethod`, `forceLoginOrgUUID`, `awsAuthRefresh` and
  `awsCredentialExport` are never inherited from your `settings.json`, and
  neither is any `env` entry that names a key, token or auth value. Entries
  such as `MAX_THINKING_TOKENS` are inherited.
- MindFlock's own per-worktree hooks (`.claude/settings.local.json`) are
  untouched; they apply to every account as before.

`GET /api/connections/accounts` reports, for each CLI account, what it shares
(*Shares with ~/.claude: skills, settings, CLAUDE.md, MCP servers*), what will
be set up at its next start, and what it keeps as its own; Settings ›
Accounts & limits reads who each account is from it, and warns on a copied
login. `$MINDFLOCK_PROFILE_HOME=0`
turns the provisioning off.

### Accounts in a pool share conversation history

A session that hits its limit continues **the same conversation** on the next
account only if that account can read the conversation. So the accounts of a
pool share one conversation history on this computer: on by default
(OWNER-DECISIONS 27), with one switch per pool, whose line reads *Accounts in
a pool share conversation history on this computer*. The switch is kept per
computer in `~/.mindflock/profile_home.json` (`share_history_pools`: `true`
once you say yes, `false` when off); it never syncs.

**Nothing an account already has moves without your yes.** On by default
holds for pools whose accounts have no history of their own. When an account
already has conversations of its own (a non-empty history entry that is not
a link), its history stays put and the pool's switch reads **pending** until
you answer one question per pool on the needs-you list: *Share conversation
history between your N Claude accounts? Moves Work's history into ~/.claude
so a conversation can continue on any of them*, with **Yes** and **Not now**.
Yes (or turning the switch on) moves it in; Not now closes the card for two
weeks and moves nothing. An update, a queued prompt or a scheduled run that
starts a session on the account never moves it by itself. A yes given to the
older per-account switch (`share_history: {"<id>": true}` in the same file)
counts. An account with a folder you picked (`config_dir`) is never moved by
the pool's yes: it gets a question of its own that names the folder, and the
yes is kept with that folder (`share_history_dirs`), so a changed folder asks
again. Accounts in a pending pool that have nothing of their own still link.

The shared folder is your own login's home (`~/.claude`, `~/.codex`). Each
account's history entries (the **History** row above) become links to it,
the next time a session starts on the account, when it signs in, or at once
when the switch changes.

- **Joining keeps what the account had.** An account that already has
  conversations moves them into the shared folder: a file that is not there
  moves in, the same file (or one the shared copy grew from) counts once,
  and a different file with the same name is kept in the account's
  `.mindflock-history-kept/` folder. Nothing is deleted. A move never
  writes over a file: a file that appears at its place meanwhile wins, and
  the account's own is kept aside on the next start. Folders it creates in
  your own home are private (mode 0700). Prompt history (`history.jsonl`)
  is merged line by line, and a copy of the account's own file as it was is
  kept in its `.mindflock-history-own/` folder for turning sharing off.
- **Not while an agent writes under the account.** While any agent this
  server runs was **launched** on that account and its process is still
  there (running, or asleep with its process still there) the move waits,
  so a line written mid-move cannot start a second file.
  What counts is the account the live process was started on, not the one
  its session's setting names today: changing the default account or a
  session's pin takes effect only at its next launch. Every launch notes
  the account on its tmux session (the session option `@mindflock-profile`,
  `id:<account>`, or `id:` for your own login; the agent sessions, their
  relaunches, the Assistant, and the **Sign in** window, which runs the CLI
  in the account's folder too). A sign-in window holds its account only
  while a program besides its shell runs in it: the sign-in CLI, or the CLI
  you start again there to check the login. After the login the window
  stays open on a shell, with the result on screen, and holds nothing.
  An agent whose tmux session has no such note (every session that was alive when you updated MindFlock) counts as
  using **every** account until it is closed or relaunched, and so does one
  whose tmux does not answer. A process that cannot see the engine (not
  the server) does not move anything either. A `claude` or `codex` you run
  by hand against an account's folder is not seen: close it before you say
  yes. A "busy" answer is reused for 30 seconds (`profile_home.BUSY_KEEP`),
  so launches while an account is busy do not ask tmux about every session
  each time; your own yes or switch always asks again.
- **A wait says who.** Your yes is saved at once, even while the move
  waits. The answer to it names the sessions holding the account up, in
  the save's `warning` (*Work's history waits for api-auth and flaky-ci to
  close or restart; MindFlock tries again every minute.*) and per account
  in `history_busy`; the Accounts view (`GET /api/connections/accounts`)
  keeps the same sentence in each account's `history_busy` while an entry
  reads `busy`. The server tries the waiting move again every 60 seconds
  (`core/history_sweep.py`), as well as at each start on the account, and
  moves nothing while any holder is still there. When nothing waits, a
  pass reads only the account list and one small state file per account:
  no tmux call, no write.
- **Across filesystems** (your home and the MindFlock folder on different
  disks) each file is copied to a temporary name next to its place, synced
  to disk, renamed into place, and only then removed from the account. A
  copy that fails leaves the account's file where it was for the next start.
- **One merge at a time**, across processes too: the merge holds an OS lock
  on `profile_home.json.history-lock` beside the options file. A launch
  waits at most 2 seconds for it (`profile_home.LAUNCH_HISTORY_WAIT`), then
  starts without its history step this time (`ensure` returns
  `"history": "later"`; nothing of the history moves) and the next launch
  tries again. Your own yes or switch waits as long as it takes. If a step
  fails part way, what the earlier steps did is still written to the
  account's `.mindflock-home.json`.
- **Your own home** is the one MindFlock was started with
  (`$CLAUDE_CONFIG_DIR` / `$CODEX_HOME`), else `~/.claude` / `~/.codex`
  (`profile_home.own_home`). Everything that means your own login asks
  that one helper: each account's links, settings and MCP servers, your own
  login's side of a carried transcript, the usage meter's login, its
  statusline readings, the conversation folder of a session on your own
  login, the model it saves as default.
  A variable that names an account's folder, or anything inside one (under
  `~/.mindflock/accounts/`, or inside an account's own `config_dir`), is
  what a server started from inside an account's session inherits. It is
  not your own home: `~/.claude` / `~/.codex` is used instead. A session on
  your own login gets no home variable from MindFlock, so it would run in
  whatever the server has; at boot the server therefore takes such a
  variable out of its own environment (`profile_home.settle_inherited_homes`,
  noted in `MINDFLOCK_INHERITED_CLAUDE_CONFIG_DIR` /
  `MINDFLOCK_INHERITED_CODEX_HOME`), so what it starts from then on runs in
  `~/.claude` / `~/.codex`. A tmux server that was already running with the
  variable still hands it to every new session, and MindFlock cannot see
  that, so **no history is shared while the server was started this way**:
  the history entries read `refused`, and `history_refusal` says why (*MindFlock
  was started with $CLAUDE_CONFIG_DIR set to …, the folder of Work; …
  history is not shared until MindFlock is started without it.*). Start
  MindFlock from a plain terminal to share history. The account whose
  folder the variable names is left as it is (its `reason` says so), since
  MindFlock cannot tell a session's inheritance from a custom home that is
  also registered as an account.
  A custom home that is not an account's folder is kept, and so is a
  variable while `settings.json` cannot be read (MindFlock cannot tell
  whose folder it is then, so history is not shared until it can). Folders
  are compared with links resolved and, on Windows and macOS, without regard
  to case. If `~/.claude` itself is an account's folder (its `config_dir`),
  nothing is shared or moved: the entries read `refused`, with
  `history_refusal` saying why.
- **A link you made yourself is yours**: a history entry that is already a
  link somewhere else is left alone.
- **Turning sharing off** gives each account a folder of its own again, with
  copies of the conversations it brought in when it joined, and copies of
  the conversations its MindFlock sessions resume (each session's current
  one and the one it last had on that account), so a session started while
  sharing was on carries on. The account's own folder is put together
  beside the link first (`<entry>.mf-unsharing`) and swapped in only once
  every copy is made: a copy that fails (a full disk) leaves the link, and
  the next start tries again. While an agent launched on the account is
  still running its link stays (`busy`) until a later start. Other
  conversations written while sharing was on stay in your own home. The
  prompt history comes back as the account's own file as it was when it
  joined (the shared one holds every account's prompts by then); prompts
  typed while sharing was on stay in the shared one, and an account that
  joined before MindFlock kept that copy starts afresh. History that a
  merge set aside and never linked (MindFlock stopped part way) is put back
  in place.
- **When two accounts do not read one folder** (sharing off or pending,
  an account whose move still waits for a session, a folder this computer
  could not link), a switch at a usage limit copies the one transcript it
  needs before it resumes: `profile_home.carry_transcript(agent, from_id,
  to_id, session_id, workdir)`. Claude: `projects/<folder>/<id>.jsonl`;
  Codex: the rollout under `sessions/`. Only that file is copied, never a
  login and never the rest of the history. If the other account already
  has a longer copy, nothing is copied; if both copies went on separately,
  the other account's is kept beside it as `<id>.jsonl.kept-1`. Where both
  accounts read one folder it copies nothing. The account chip never calls
  it (see "Which profile a session runs under").
- **To another computer**, a moved Claude session's transcript (with its
  todos and file history) is placed under the config dir of the account its
  copy runs as there, the same keep-both rule applying (docs/placement.md,
  "The conversation"). If that computer signs in to a different Claude
  account, it is the unproven case below.
- **Windows:** a symlink there needs Developer Mode or an elevated shell, so
  a history folder is linked with a directory junction instead, which needs
  neither. The prompt-history file cannot be a junction; without symlinks it
  stays the account's own. Where neither link can be made, nothing is moved:
  the account keeps its own history, the Accounts screen shows the entry as
  `unlinkable`, and a switch at a usage limit copies the one transcript as
  with sharing off.
- `GET /api/connections/accounts` shows each history entry as `linked`,
  `merging`, `busy`, `waiting` (for your yes), `stuck` (a merge stopped with
  the account's folder and its set-aside `<entry>.mf-merging` copy both
  there: look at both, nothing finishes it by itself), `refused`,
  `unlinkable`, `own` or `pending`; per account `share_history_state`
  (`on`, `off`, `pending`), `history_waiting` (`pool`, `folder` or `""`),
  `history_refusal` and `history_busy` (who holds a `busy` entry up, or
  `""`); and `history_kept` counts the kept files. Transcripts in the shared folder count under your
  own login in the "By account" usage split.

Whether the vendor accepts a conversation started on one account and
continued on another is not proven with two real accounts yet (spike T-008,
`docs/notes/spike-resume.md`, owner experiment E1); the CLI side works.

### A copied login

If two config dirs hold the same refresh token (a `.credentials.json` or
`auth.json` copied by hand), the next refresh by one logs the other out.
The Accounts screen warns: *This profile shares a login with your own login
(~/.claude); signing in again fixes it.* Detection compares SHA-256 hashes of
each dir's refresh token in memory. It makes no network call, and stores and
logs neither the token nor its hash. A Claude login kept in the macOS Keychain
is not a file, so it is not checked.

### Helper runs never renew a login

MindFlock runs small `claude` commands of its own: `claude -p` for session
titles, commit messages, session plans, the work box and voice help, and
`claude agents --json` for live session state. A claude that starts on a
token about to expire renews it, and that renewal can log out another copy of
the login. So before each helper run MindFlock reads the login's expiry
(`.credentials.json` in `$CLAUDE_CONFIG_DIR` or `~/.claude`, else the macOS
Keychain; read only, never written or refreshed). When it expires within
10 minutes the run is skipped and the server log says so (at most once a
minute per kind of run):
*skipped a helper run (claude -p): the Claude login expires within 10 min…*

- A login whose expiry can't be read (a file that won't open or parse, no
  `expiresAt`, a Keychain that won't answer) counts as expiring: that is the
  side that cannot renew a login.
- No stored login that could be renewed (signed out, an API key,
  `CLAUDE_CODE_OAUTH_TOKEN`) means nothing to renew, so helpers run.
- **Only while a second copy can exist.** With one copy of the login, a
  renewal signs nothing else out, so helpers run even near expiry (after an
  idle night they would otherwise wait for an interactive session to renew).
  The skip applies when a Claude account's login shares its refresh token
  with another login (`profile_home.copied_logins`, the "copied login"
  warning in Connections), or a shared folder's sandbox holds an unexpired
  login seeded from this computer (`peer.sandbox.claude_login_seeded`). A
  check that fails keeps the skip. On macOS a second account's Keychain login
  can't be compared, so only file logins are seen as copies.
- While helpers are skipped, a row keeps its rule-written title, the work box
  picks a session by word matching, and live state falls back to the hook
  marker. Your own sessions renew the login as usual, and helpers run again
  once they have.

The checks are `claude_login_expires_within()` and
`claude_login_may_be_copied()` in `backend/providers/claude.py`.
Its 10 minutes is `claude_usage_api.LOGIN_RENEW_MARGIN_S`, the same constant
the usage reader keeps (see "Usage per account"), so the two rules cannot
drift apart.

### Signing a Codex account in again

`codex login` (browser and device-code) revokes and deletes the current
`auth.json` before the new login starts (codex-rs `cli/src/login.rs`,
`clear_existing_auth_before_login`). A cancelled sign-in used to leave the
account signed out. So when a Codex account that already has a login is
signed in again, **Sign in** runs the login with `CODEX_HOME` set to an empty
staging folder inside the account. The account's `config.toml` is copied in
first, so the same options apply. The new `auth.json` replaces the old one
only when it appears. Otherwise the terminal says the old login is untouched.
This is POSIX only. Claude's sign-in is not staged: that its login removes the
current one first could not be verified.

## Account pools

Each agent with more than one account (Claude Code, Codex) has a **pool**:
its accounts on this computer, in order. Your own login (`~/.claude`,
`~/.codex`) is part of it when it is signed in, or when you placed it in the
order yourself; its id is `default`. Rotation is for one person or team that
pays for several plans. Do not use it to share one plan between people.

A pool is stored per agent under `auth_profiles.pools` in
`~/.mindflock/settings.json`. It stays on this computer: logins never sync,
and neither do the pools that name them.

| Field | What it means | Default |
|---|---|---|
| `order` | Account ids, first to last. An account you add later joins at the end; a removed one drops out | the order the accounts were added, your own login first |
| `policy` | `in_order` takes the next account down the list; `spread` takes the one with the most room | `in_order` |
| `reserve_id` | The account **kept for sessions you start**: automatic work never uses it. `""` keeps none | the last account, in a pool of 3 or more; none in a pool of 2 |
| `early_pct` | New sessions start on the next account once the current one reaches this % of its 5-hour window (see "Which account a new session starts on") | `90` |
| `on_limit` | When an account hits its limit: `switch` (switch and continue), `ask`, or `wait` for the reset (see "Switching at a limit") | `switch` for a new pool, `wait` for a pool you already had before this version (see "The default when an account hits its limit" below). What you set in the old limit-swap option of 0.24 (kept per computer) counts as your choice (`off` → `wait`, `ask` → `ask`, `auto` → `ask`: in 0.24 `auto` did nothing, so the update does not start switching by itself) |
| `all_out` | When every account is out: `wait`, or `offer` another agent | `wait` |
| `left_out` | Accounts **left out of rotation** | none |
| `share_history` | The accounts share conversation history on this computer (see above). Kept per computer in `profile_home.json`, not in `settings.json`. Reads `true` only while sharing is really on; `share_history_state` says `on`, `off` or `pending` (an account's own history waits for your yes). Setting it `true` is that yes | `true` |

### The default when an account hits its limit

Nobody gets automatic switching they did not choose. `on_limit` resolves in
this order:

1. your choice (`PUT …/pools/{agent}` with `on_limit`), never rewritten;
2. the old limit-swap option of 0.24, if you ever set it (also a choice);
3. the default stamped on the pool, `new_pool_on_limit` in `settings.json`
   (`auth_profiles.set_pool` keeps it, a restart reads it). Every save of the
   accounts list looks at each pool with neither a choice nor a stamp; your
   own login counts as an account when it is signed in, placed in the order,
   or the CLI's own home folder (`~/.claude`, `~/.codex`) exists at all:
   - it already had two or more accounts before this save: a pool you had
     before this version, so `wait` is stored. That records for good that it
     existed: removing an account and adding it back, or adding a third,
     never makes it a new pool;
   - this save brings it from fewer than two accounts to two or more: a new
     pool, so `switch` is stored;
4. `wait` for a pool with no stamp (one this version never saved).

The pool view says which it is: `on_limit_default` is `true` when the value
is the default (3 or 4) and `false` when it is a choice (1 or 2). A single
account, or no pool, behaves as before: nothing switches. The stamp is
written by `auth_profiles.stamp_new_pools`, called from
`settings.set_auth_profiles` (every way of adding an account goes through it:
the Accounts screen, `mindflock accounts add`, the API). A pool made by this
version keeps `switch` when you remove accounts and add them back. Two cases
are still read as new: an updater with exactly one account and no own login
(and no `~/.claude` or `~/.codex`) who adds a second, which the spec counts
as a new pool; and an own login kept outside the CLI's home folder (its
`CLAUDE_CONFIG_DIR` or `CODEX_HOME` set only in your shell, not the
server's), with that folder missing.

`GET /api/settings/auth-profiles/pools` returns every pool with the defaults
filled in. `PUT /api/settings/auth-profiles/pools/{agent}` changes the fields
you send and keeps the rest; a value that is not allowed is a 400 with a
sentence, and nothing is saved. The general settings save does not write
pools.

### Which account a new session starts on

A session you start without picking an account starts on the **next with
room** (`session_create.next_with_room`). The default account keeps it
unless a reading under 30 minutes old has it at or past the pool's
`early_pct` (90 %) of its 5-hour window, it is cooling down after a limit,
or the start is automatic and it is the account kept for sessions you start.
Then the pool walks on from it with the same skips as a limit switch (below),
past any account that is itself at or past `early_pct`, to the first with
room. When every other account is past it too, the one with the most room
takes the start, and for an early switch only when it has more room than the
default. So with Personal at 92 % and Work at 30 %, New preselects Work
("Work · has room": the account's name first, so a narrow chip never cuts it; why is its tooltip); with Work at 95 % it stays on Personal.

- One account, or no pool: nothing changes.
- A pool set to *Ask me* or *Wait* at a limit never moves a start by itself.
- An account you pick by name (including your own login) is never changed,
  and a running session is never moved early.

`GET /api/settings/auth-profiles` serves the pick as `next_with_room` per
agent, for New to show before you start.

### When a limit resets

A session waiting on its account's limit keeps the time it waits until on
disk (`limit_holds.json`, titles and times only), so a server restart during
the wait keeps "Waits · 3:40 pm" on its row. When that time is the limit's
real reset (read from the pane or the usage meter, not the 10-minute guess),
it is kept too, under `resets` in the same file: after a restart the account
switch still marks the spent account cooling until then instead of for 5
hours. When the account resets, every
session waiting on it would carry on at the same moment; they go at most two
per ten seconds across the whole fleet instead. A session continued on its
limit screen is not continued there again for 5 minutes, across a restart too.

### Which account a limited session continues on

`profile_home.limit_swap_target(program, profile_id, automatic=False)` picks
it. It walks the pool from the account after the current one, wrapping round,
and skips, in this order:

1. an account left out of rotation;
2. one that is not signed in (no login file; Claude on macOS keeps its login in
   the Keychain, so there a missing file proves nothing);
3. one with the same login as the current account (the same quota);
4. one cooling down: it hit its limit and its reset time has not come
   (`profile_home.mark_cooling`); with no reset time known, for 5 hours;
5. one whose usage reading, less than 30 minutes old, says it is spent;
6. the kept account, when the work is automatic.

An account with no reading is eligible. *In order* takes the first eligible
account; *Spread evenly* the one with the most known room, and one with no
reading last.

When no account is eligible, the answer has no account and one plain sentence
that says why, for example:

- *Only one Claude account here, so there's nothing to switch to. Add one in Accounts & limits.*
- *Your other accounts are left out of rotation.*
- *Work needs signing in again.*
- *Work is the same login as Personal, so it adds no room.*
- *Every Claude account is at its limit: Personal, Work and Spare.* (with
  `resets_at`, the soonest known time one comes back)
- *Spare is kept for sessions you start, so automatic work does not use it.*
- *Couldn't check the other accounts, so this session waits on Personal.*

With more than one cause it says one sentence per cause. The chooser only
answers: it never signs in or out, renews a login or moves a session.

### Switching at a limit

`backend/web/core/limit_switch.py` acts on the chooser's answer, from the
prompt queue's drain pass (every 5 seconds, right after the usage-limit hold
has read each limited session). By the pool's `on_limit`:

- **`switch`**: the session's agent is relaunched on the account the
  chooser names, through the account chip's own path
  (`POST /api/instances/{title}/profile` with `keep_thread: true`), and the
  conversation resumes there. Once the agent is back at its prompt one line
  is typed, starting with the terminal line *⟳ Continued on Work (Personal
  hit its limit)*, then the usual continuation (check whether the last
  action completed; do not repeat it; carry on). The spent account is marked
  cooling until its reset (`mark_cooling`), and `session.account_switched`
  is emitted: the app shows the line as a flash in the terminal and one bell
  entry per batch, never a toast. At most 2 switches start per 10 seconds
  across all sessions.
- **`ask`**: one card on the needs-you list for the sessions that hit that
  account's limit together: *Personal hit its limit. Continue api-auth and
  flaky-ci on Work?* with **Continue on Work** and **Wait for Personal**.
  The answer covers only the sessions the card showed; a session that hits
  the limit later makes it a new question. If the account the card named is
  no longer free when you answer Yes, nothing moves and the session says why.
- **`wait`**: nothing moves. The session's queue shows when the account
  resets: *Waits for Personal's limit to reset at 3:40 pm.*

When the chooser names no account, the session waits and shows the
chooser's sentence (*Every Claude account is at its limit: Personal and
Work. It carries on by itself at 3:40 pm.*).

**The conversation.** Before it resumes, the switch makes the transcript
readable on the next account (`carry_transcript`): where both accounts read
one history folder nothing is copied; otherwise (sharing `off` or
`pending`, or `on` with an account whose move still waits for a session or
whose folder could not be linked) the one transcript is copied first. A
transcript that cannot be carried, whatever the sharing state, is never
resumed half there: `carry_transcript` answers `ok` where both accounts read
one folder, so a failure even with sharing `on` means the next account
cannot read it. The session
starts a new conversation on the next account from a summary of the old one
(the hand-off prompt, `session_handoff.for_session`), and the typed line
says so (*Couldn't make the conversation readable on Work; it starts fresh
with a summary.*). With no summary either, the session waits. A continued
conversation the vendor refuses on its first turn (it may refuse a
conversation from another organization, spike T-008) starts again, once,
from the summary on the same account (see "A first turn that fails" below).
How an agent continues on another account is the provider's to say, not
the switch's: `profile_home.HomeSpec.switch_continues` is `resume` (Claude
Code), `summary` (Codex, with its `switch_note`), or empty (the session
waits on its account: *… can't carry this conversation to another account
yet, so this session waits on Personal.*).
**Codex** never takes its conversation to another account: a raw
rollout is expected to be refused under another organization (spike T-008
B0b: its earlier reasoning is bound to the organization), and a copy without
the reasoning is not proven with real accounts (owner experiment E3). A
Codex session switches by starting a **new conversation** on the next
account from the summary, and the typed line says so and why (*Continued
from a summary: Codex can't take a conversation to another account (its
earlier reasoning works only on the account that made it), so it starts a
new conversation.*). It never resumes "the newest rollout" (`resume --last`
would open the folder's newest one: with history shared, the other
account's raw conversation): the switch marks the session to start fresh
(`thread_markers.starts_fresh`) until its new conversation is recorded.
With no summary, or in a prepared workspace (its launcher resumes the
newest conversation by itself), it waits and says so.

**When it acts at all.** Only when every one of these holds:

- the agent has a pool of two or more accounts on this computer (with one
  account, or none, nothing changes at all: no switch, no sentence, no
  cooling mark);
- the session was launched on one of that pool's accounts (a session on an
  API key or OpenRouter account is left alone);
- the session runs on this computer, is started and not paused, asleep,
  moving or a shared-folder session, and sits on MindFlock's own usage-limit
  hold with its activity at `limit`, read fresh right before acting, so
  never under a turn in progress;
- for `switch`, MindFlock drives it: it has something of its own to run for
  the session: a queued prompt (the queue on and not held by a worker
  order), a route on it that is running, autopilot on, or a turn it already
  holds for the session while new turns are paused. *Resume when usage
  resets* (`general.resume_on_usage_reset`) does not count: it is on for
  every session by default. A session you drive by hand is never relaunched
  under you, where an unsent draft would be lost. It waits with the reset
  sentence (*Waits for Personal's limit to reset at 3:40 pm.*) and the
  needs-you list offers the switch on the same card as `ask`; **Continue on
  Work** switches it;
- for `switch`, its account is not one **a person pinned it to**. A pin
  MindFlock saved itself may move on: the account a switch put it on, or
  the pool's pick when the session started with no account chosen (noted in
  the journal's `pins`). Any other pin, an unknown one included (a session
  from before this version), counts as yours: the session waits with the
  reset sentence and the needs-you card offers the switch. An account chosen
  any other way (the account chip, or anything else that calls the profile
  route but the switch itself) is yours from then on, even when it is the
  account the pool or a switch had picked. The route writes that choice to
  the journal before it changes anything; when it can't within 2 seconds
  (another server holds the journal's lock), it changes nothing and answers
  *MindFlock couldn't record this choice just now. Try again in a moment.*,
  so a choice MindFlock never recorded can't be switched away after a
  restart. Choosing an account takes the session off every card, answered
  or not: a Yes you gave before is not carried out on the account you left.
  A Yes is also dropped when the session is no longer on the account the
  card asked about, however that changed. A switch under way for that
  session stops (its summary, if it had one, still goes in through the
  queue, unless the session left the account the switch went to: see
  below). After your Yes it stays yours: its next limit asks again. One card
  can hold sessions of both kinds: each keeps its own answer to "a person
  pinned it", so a Yes never turns your pin into MindFlock's. A session with
  no pin of its own (it follows the default account) is not pinned. This is
  the default until the owner decides (`PERSON_PIN_ASKS`); a `wait` pool
  still only waits;
- the limit is the whole account's: when the newest notice on its screen
  names one model (*your Fable limit resets …*), the model downshift steps
  it down first (SPEC §13.2) and nothing switches;
- nobody typed into its terminal in the last 45 seconds (the same hold the
  mail lane keeps);
- it is a fresh limit: the session did a turn since its last switch, so a
  limit reading left over from before the relaunch is not a second limit;
- new turns are not paused (ladder step 4, `turn_pause`: memory or CPU).
  Only a new switch, or carrying out a Yes, waits for the pause to end.

The account it was launched on (the tmux note `@mindflock-profile`) is the
one that hit the limit, not whatever its setting names today. The automatic
switch treats an agent-spawned session as automatic work (it never takes the
account kept for sessions you start); a session you started may.

Every step is written to `~/.mindflock/limit_switch.json` (per session:
decided, relaunched, typing, done), so a server restart in the middle
finishes the switch it was doing and never starts the same one again. Each
write is made under one file lock that processes share
(`limit_switch.json.lock`): the journal is read afresh under it and the
session's record is fetched again by its id, so a write by another server
(an answer, a pool's pick, a rename) is never undone and a typed line is
never typed again. A lock that is not free within half a second skips that
step until the next pass; a note made on the server's event loop (the pool's
pick at a start, a rename) never waits for it and is written first by the
next pass, on every server, also one that does not switch. A note kept only
in memory is lost by a restart; losing a pool's pick only makes that
session ask instead of switch. An answer on a card is written before the
answer says ok: when the lock stays busy for half a second the card answers
*MindFlock couldn't save that answer just now. Try again in a moment.*
(503), nothing is recorded and the card stays. A
relaunch counts only when the agent's tmux session carries the launch note
`@mindflock-profile` naming the new account: the profile route saves the pin
first, so a pin that names the new account proves nothing when the agent
did not come back. Two servers on one config directory never both switch:
the pass runs only in the one holding the `limit-switch` lease (the same
`sleep.hold_lease` the model downshift and the sleep sweep use), renewed
right before each relaunch and each typed line, and a server that lost it
meanwhile does nothing; the other
does nothing and never writes the journal from its pass, and each re-reads
the journal when the other replaced it (an answer given on the other
server's card counts). While
a switch is under way the queue, the limit watch and the mail lane leave
that session alone, so the continue line goes in first, and a move between
devices does not start (`limit_switch.in_flight`). A session a move already
holds (also one held between the saved pin and the relaunch) is not
relaunched, typed into or parked meanwhile: the switch goes on where it
stood once the hold ends. A session closed with a switch open loses the
record with it; a summary not yet typed is dropped then, and the log says
so. A limit reading
taken from the screen meanwhile does not hold the line back (the relaunched
agent may redraw the old account's banner); only the agent's own report of
a limit (Claude's `StopFailure`) newer than the relaunch does. A switch already
under way goes on through a pause of new turns (memory or CPU): it keeps
its record, and its continue line waits like any turn MindFlock starts by
itself and goes in after the release; the paused time does not count. The
line is never dropped. After 10 minutes (not counting a pause) without a
prompt it can go into (the agent reads busy, a dialog stays up), it goes
**first in the session's prompt queue**, the summary with it, and the queue
types it once the agent is ready, before any other queued prompt. That
switches the queue on, as any queued prompt does, unless a worker order
holds it. The parked line is marked as carrying the conversation
(`carries`), so while new turns are paused it still goes before a person's
queued text. If you type into the new conversation before the line goes
in, nothing is typed under you: a resumed conversation needs nothing more,
and a summary is parked the same way, so the new conversation still gets
it once, after your turn. If the session is no longer on the account a
switch by summary went to (you chose another, most often the one it came
from), the switch ends without its line: *Continued on Work… it starts
fresh with a summary* would be untrue there, and the account chip gave
that account its own conversation back (each account's last conversation
in a window is kept, and a swap restores it). The log says so. If the relaunch itself keeps failing, the switch stops after 4
tries, 30 seconds apart: the session says *Couldn't restart it on Work.
Waits for Personal's limit to reset at 3:40 pm.*, behaves like any session
at its limit, and that limit never starts the switch again.

**A first turn that fails.** After a continued (not summarised) switch, the
first turn may fail with an error that is neither a limit nor a login. The
provider reads why from the turn's own words (Claude's `StopFailure` error
and details, `claude_signals.failure_cause`):

- a passing fault first (*overloaded*, a 5xx, a timeout, the network),
  whatever code it quotes (*503 upstream: 403* is a passing fault);
- **refused**: words about the organization or the conversation (*another
  organization*, a 403 or `permission_error` that names the organization or
  the conversation). The vendor refused the conversation, so it starts
  again from the summary on the same account, once. A bare 403 names no
  cause (*400 messages.403: image too large* is not a refusal either);
- anything else, a bare 403 included: the continue line is typed once more
  after 30 seconds. If that turn also fails, a refusal or a cause the
  provider can't name moves it to the summary. A passing fault never does:
  the session keeps its conversation.

This watch covers only the first turn after the continue line. It ends when
that turn ends without a failure, when another prompt goes in after it, as
soon as you type into the session, or after 10 minutes; a later failure is
not the switch's business. The summary restart relaunches the agent, so it
waits for what a switch waits for: nobody typing, no turn in progress, new
turns not paused, no CLI dialog on screen.

The Ask-me answer (`POST /api/limit-switch/{batch}/{op}`) is this device's
own: a guest link and a request over the device link get 403. An
answer-only phone answers the card through `/api/decisions` and reaches no
switch, carry or placement route directly.
`profile_home.LIMIT_SWAP_WIRED = False` turns all of it off; with it on the
Accounts screen shows the old machine-wide option (*When a session hits its
limit*), which pools without an `on_limit` of their own follow. When unset it
reads what those pools do by default: `auto` when one of them switches (or
there is no pool yet, since a new pool switches), else `off` (an updater's
pool waits).

## Where the credentials go

A key lives in three places, all mode 0600: `~/.mindflock/settings.json` (the
store), an `account` profile's own config dir once its CLI has logged in, and —
for the moment a session runs — `~/.mindflock/run/<tmux-session>.env`.

That last one exists because of `ps`. Every launch path builds one shell string
and hands it to `tmux new-session … sh -c <string>`; a value inlined there lands
in `/proc/<pid>/cmdline`, which is world-readable, both in the tmux client's argv
and in the `env KEY=… <cmd>` child that lives as long as the session does. So
any env var whose name looks like a credential (`*KEY*`, `*TOKEN*`, `*SECRET*`,
`*PASSWORD*`, `*CREDENTIAL*`) is written to that file instead and sourced by
path; the rest keep the inline `env(1)` prefix. `tmux set-environment` is
skipped for the same values, which also means a shell pane you open later does
not carry the agent's API key. The file is removed when the session closes, and
a session with no credentials writes none at all.

This is not secrecy from root, or from anyone who can already read
`settings.json`. It closes the case that mattered: on a shared computer, another
local account could read a key straight out of the process table.

## How it reaches the launch (for the curious)

A profile resolves to a `(env, launch_args)` **overlay**
(`backend/providers/auth_profiles.py`), composed exactly like the local-model
overlay at all four launch paths. Profile env is deliberately **never baked
into** the provisioned `.mindflock_launch.sh`: it rides the tmux environment on
first start and an `export` preamble on every relaunch, which is what makes a
swap take effect with nothing but an agent restart. With no profile in play
every overlay is `({}, ())` and every launch artifact is byte-identical to
before — the golden tests pin that.

## Usage, cost, context

For **claude**, per-session tokens/cost/context keep working regardless of
identity: the scanners read its transcripts across every config root, including
each account profile's dir. On top of that, **each Claude account gets its own
rolling day/week/month/year totals** — the usage ledger attributes every
transcript to the root it lives under — shown in the cost panel's Claude tab
(Usage history's "Last 24 hours by account") and served in `/api/usage`
(`providers[].accounts`). OpenRouter
profiles report account-level spend live from OpenRouter itself via the Test
button (`/api/settings/test/openrouter`).

## Usage per account

Each account in a pool has its own 5-hour and week meter, so Personal, Work
and Spare each show their own room rather than one number for the computer.
`GET /api/usage` returns them under `pools` (one entry per agent, accounts in
the pool's order); `?refresh=1` also reads the Claude accounts that are due.

- **Claude.** The newest statusline report from a session on that account
  (`claude_signals.statusline_usage`), else a read of the usage endpoint
  with **that account's own token** from its config dir
  (`claude_usage_api.account_reading`). That read only happens with
  `?refresh=1`, at most once a minute per account on this computer, and
  backs off on 429.
- **Codex.** The newest rollout's `rate_limits` in that account's own
  `CODEX_HOME` (`codex_usage_api.account_usage`). A local file read; `auth.json`
  is never opened. The pool's chooser reads it too (through
  `CodexProvider.account_usage`), so a Codex account its rollout says is spent
  is skipped like a Claude one. With history shared, every account's
  `sessions` is the same folder, so its newest rollout may be another
  account's: then only the conversations MindFlock's per-account thread
  memories file under that account, and under no other, count (a
  conversation carried from one account to another counts for neither).
  With none, the account has no reading (`reading: null`, `unread:
  "shared_history"`): unknown, which the chooser treats as an account it
  may use, never another account's numbers. Your own login has a thread
  memory only after a session swapped away from it, so it often reads
  unknown while sharing is on.
- **Kept 30 minutes.** A Claude account's reading is kept in
  `<run dir>/claude_usage_acct_<id>.json` and served for 30 minutes, also
  to the pool's chooser (through `ClaudeProvider.account_usage`), which
  counts an account spent only on a reading that young.

**Reading usage never renews a login.** The login file is opened read-only.
Nothing calls a refresh endpoint or writes, moves or copies a login. A token
that expires within 10 minutes (or has expired) is not sent at all: the
account shows `unread: "expiring"` until Claude Code renews it in a session.
The same rule now applies to the meter of your own login. On macOS a
second account's Claude login is in the Keychain under a name MindFlock cannot
match to the account, so there only the statusline feed reports it
(`unread: "keychain"`).

The 10 minutes is `claude_usage_api.LOGIN_RENEW_MARGIN_S`, the one margin
for both never-renew rules: helper runs read the same constant (see "Helper
runs never renew a login"). The two checks stay separate because they read
different things: the usage read looks at one account's access token, the
helper check at the login a `claude` started now would use, and it also
skips when that expiry can't be read.

### What the screens show

- **The bottom bar's Usage item**, one per agent pool: the logo and 5-hour %
  of the account in use. That is the account most of that agent's open
  sessions run on, or else the one a new session would start on. An account
  with no reading shows `–` and "no numbers yet" in its tooltip, never 0%.
  When every account is out it reads `all waiting · 3:40 pm`.
- **One account across your computers** (`usageAcross.ts`). Each computer
  answers `/api/usage` for itself. An account signed in on two of them is one
  line, matched by `who`: a one-way mark of the account in
  `pools[].accounts[]` (`usage_api.account_fingerprint`), never the account's
  own id. A computer on an older version sends none; it is matched when both
  of its windows start over at the same moments, else it reads "Login on
  mac-mini". The newest reading is the one drawn. A computer that isn't
  answering keeps its last numbers, and the popover says so.
- **The switch flash.** After an automatic switch at a limit the item shows
  `⇄ Work` for 10 seconds. Its tooltip reads "4 sessions continued on Work ·
  Personal back 3:40 pm". No toast. The item learns of a switch from the
  `session.account_switched` event, and after a reload from `switches` in
  `GET /api/usage`: the last day's switches that went ahead, one entry per
  batch, newest first (`limit_switch.recent`). The journal keeps only each
  session's newest switch, so a session switched twice shows its last one.
- **The Usage popover** tags each account: *in use · N*, *next* (where a new
  session starts), *kept for you*, *out until 3:40 pm* or *needs sign-in*.
  Its **Today** lists the day's switches ("11:02 · 4 sessions continued on
  Work"). The per-account cost table is in Usage history.
- **The tile's `@Work` chip.** After a switch its menu reads "Continued on
  Work at 11:02 · Personal back 3:40 pm". It offers **Move back to Personal**,
  greyed with the time until Personal resets, then pressable; that move takes
  the conversation along (`keep_thread`). Moving back at the reset by itself
  is not built. A choice the server can't record (503 `busy`) or a session
  mid-move or mid-switch reopens the menu with the server's sentence.
- **The all-out banner** above the sessions, when every account of an agent
  in rotation is out (an account with no reading counts as having room). It
  is calm and neutral, with a muted clock: "Every Claude account is at its
  limit: Personal, Work and Spare. 4 sessions wait and carry on by themselves
  at 3:40 pm, when Personal resets." Then the reason that applies: only one
  account, the others left out of rotation, one needs signing in again.
  **Move api-auth and flaky-ci to Codex…** shows only when the pool's
  `all_out` is `offer` and Codex has room by its own reading. It opens a
  choice of sessions and never runs by itself. Each chosen session is paused,
  and a Codex session starts in its folder from a summary of its
  conversation.
- **Settings › Accounts & limits** shows *When an account hits its limit*
  (Switch and continue · Ask me · Wait for reset), saying "Not chosen yet"
  while `on_limit_default` is true, and *When every account is out* (Wait ·
  Offer Codex). An account's line is its plan and sign-in, never the e-mail
  address the agent wrote.
- **On the phone**, a move refused because the session is switching accounts
  waits, shows the server's sentence and tries again at the next pause.

### What Ideas, scheduled runs and the work box read

Everything that reads usage reads these per-account numbers, not the one
login the server happens to run under (SPEC §8.5).

**Ideas' start rule** ("start an idea only when the 5-hour window is under
N % and the week under M %") reads **the account the idea will run on**.
Nothing picks an idea's account from the pool yet: its session starts on the
default profile, else the agent's own login (`idea_backlog.launch_account`).
So that account's own reading decides, in the same groups as below: kept,
left out or signed out, at its limit, or unread, and the idea waits with a
sentence naming it (*Waiting: ideas start on Personal, which is at its
limit; it's back at 3:40 pm.*, *Waiting: ideas start on Spare, whose 5-hour
window is 70% used (limit 50%).*), even when the pool as a whole has room.
Only when that account is not in the Claude pool (an API-key profile, an own
login that isn't signed in) does the pool's figure below decide. The window
still shows the pool's figure, and `GET /api/ideas` serves the launch
account's own reading next to it (`usage.launch`).

The pool's figure (`idea_backlog.pool_figure`) puts each account in one
group:

| Group | Which accounts | Counted |
|---|---|---|
| Not free | kept for sessions you start, left out of rotation, or signed out (a login MindFlock can't see, like a macOS Keychain one, counts as signed in) | no: automatic work never runs there |
| Out | cooling down after a limit, a session on it stopped at its limit, or a reading that says a window is at 100 % | no: it has no room to spend |
| In play, with a reading | the rest, whose reading is less than 30 minutes old | yes |
| In play, unknown | the rest, with no reading that young | no: it neither helps nor blocks |

The figure for each window is **the sum of the counted accounts' percents,
divided by how many have that window**: the pool as one budget, each
account an equal share. An account with no 5-hour window (a weekly-only
plan) is left out of the 5-hour sum.

- Personal out, Work at 20 %: the figure is 20 %. An idea that starts on
  Work starts under a 50 % rule; one that starts on Personal waits.
- Work 20 %, Spare 60 %: 40 %.
- Work at 70 %, Spare kept for you at 0 %: 70 %. The kept account is never
  counted, however much room it has.
- One account: its own reading, as before pools.
- Nothing counted (every account in play is unknown): usage can't be read,
  and nothing starts.
- No account in play: *Waiting: every Claude account ideas may use is at its
  limit; Personal is back at 3:40 pm.* (the soonest known reset), or *Waiting:
  no Claude account is free for ideas: Spare is kept for sessions you start;
  Work is left out of rotation.*

A Claude session stopped at its limit no longer holds every idea: it only
puts its own account in the "out" group. A session on another agent, or one
whose agent isn't known, still holds them. The readings are read from files;
the rule never fetches one and never touches a login. Without a pool (no
Claude account known here) it reads this computer's cached reading as before.

**Scheduled runs** record the account they ran on and measure that
account's meter (docs/web-api.md "Job usage"). A run that switched accounts
at a limit is marked `switched` and gets no percents, because no one meter
saw all of its work.

**The work box** answers a send to a session stopped at its limit with when
it carries on: *login-fix waits until 3:40 pm, when its account's limit
resets.* The time is the queue's own hold, else that session's own account's
cooling mark or spent window (`usage_api.limit_reset_at`).

## Picking the model (OpenRouter / key accounts)

Two pickers, one catalog. The New dialog's Model field and the account chip's
Model picker are fed by the key's own live catalog — the **full** OpenRouter
list (`/api/settings/test/openrouter`) — and a pick reaches the CLI as a
per-session override of the profile's pin (`ANTHROPIC_MODEL` for claude, the
CLI's model flag elsewhere); changing it from the chip restarts the agent on
the new model. For claude the overlay also sets
`CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1`, so Claude Code's own `/model`
menu shows the gateway's **curated** top-ranked set (fetched at startup —
which every relaunch and swap is). Claude Code's own precedence applies: a
pinned `ANTHROPIC_MODEL` bypasses that menu, so leave the session on "Account
default" (no pin) when you want to drive the model from `/model` instead.
When an account is selected, the Agent picker auto-steers to a CLI the
account can route and warns instead of silently launching on the CLI's own
login.

## Limits worth knowing

- With `CLAUDE_CONFIG_DIR` set, Claude Code keeps `.claude.json` (per-project
  trust, user MCP servers, the login's `oauthAccount`) inside the account's
  own dir. Your MCP servers are added to it (see above). Per-project trust
  is not, so an account asks once per folder.
- **Per-account rolling totals are claude-only.** Both CLIs' scanners read every
  account dir, so a codex session under an account profile reports its tokens,
  context and thread normally — but only claude's ledger attributes a transcript
  to the account it came from, so only claude gets the "By account" split.
- The **plan-usage pill** describes the login the *server* itself is signed in
  as. Its percentage comes from that subscription's meter, so once account
  profiles exist the dollar estimate beside it is scoped to the same identity
  rather than to every account's turns; the others are in "By account".
- Swapping an OpenRouter **model pin** on a *provisioned* session rewrites the
  workspace launcher best-effort; the env half of a swap never needs it.
- **Local models win.** If Settings → Agents → Local model is configured for the CLI a
  session runs, the local overlay takes the model flag and the profile's routing
  flags drop out. A session kept on this computer cannot be pulled off it by an
  account pin; the profile's identity env still applies.
- Removing an account that sessions are pinned to is refused (409) until you
  swap them off it, or confirm — otherwise they would come back on the CLI's own
  login with nothing said.
- Usage limits are read from the meter of whichever login the *server* sees. A
  session on an auth profile is metered on a different subscription, so its
  queue holds on the pane's own limit banner alone rather than on a reading that
  is about somebody else's quota. Claude sessions on a profile now report their
  own account's windows through the statusline feed
  (`ClaudeProvider.account_usage(profile_id)`, see [providers.md](providers.md)
  "Claude's own reports"). A turn that their limit cuts off records a
  `StopFailure` `rate_limit`, which the session's activity and its queue
  hold read first. So a session on a profile now reads `limit`, and its queue
  holds, even after the banner has left the pane. A failed login on such a
  session reads as **Not signed in**, the same as the Setup probe's reading,
  once the session row carries `turn_failure`.
- **Per-account plan usage** (5-hour and week, per pooled account) is served
  in `/api/usage`'s `pools`; see "Usage per account" above. The Usage item
  and popover show it (see "What the screens show"). The queue's meter check
  still reads the server's own login.
