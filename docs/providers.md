# Providers

Package: `backend.providers`. A **provider** encapsulates everything specific to
one coding-agent CLI: how to launch it (fresh vs resume), which exit codes mean a
clean quit, how to recognize its trust/idle/waiting prompts in a tmux pane, and
how to read its token usage. The engine's `Instance.Start` and the web server's
terminal restarts both resolve a provider from the session's program string and
drive it through this one interface, so launch behavior can't drift between them.

**Keys new in 1.0.** A provider TOML from 0.24 still loads unchanged. 1.0 adds
five optional keys: `[provider] label` and `logo`
([Name and logo](#name-and-logo-label-logo)), and `[peer] seed_keep`,
`seed_expiry` and `login_fix` ([Peer shared
sessions](#peer-shared-sessions-sandbox_profile-peer_mcp_args)). No key was
removed or renamed (compare `docs/schemas/provider.schema.json` with the one
in `v0.24.0`).

## Resolution

`providers.resolve(program)` returns the first registered provider whose
`matches(program)` accepts it (matching on the program's basename against each
provider's aliases). Registration order:

1. **`claude`** (`ClaudeProvider` in `claude.py`) — matches `claude` and empty
   programs. The default.
2. **Bundled providers** — `codex`, `antigravity`, `aider`, `opencode`, `cline`,
   `goose`, `copilot` (`BUILTIN_CONFIGS` in `config.py`). `codex` and
   `antigravity` get dedicated Python subclasses (`CodexProvider`,
   `AntigravityProvider`) for live usage/telemetry, and `copilot`
   (`CopilotProvider`, GitHub Copilot CLI, npm `@github/copilot`) for the
   MindFlock MCP auto-attach (`--additional-mcp-config` JSON) and `/clear`; the
   rest are data-only configs. After those eight come the CLIs added from data
   alone — `gemini`, `cursor`, `kiro`, `grok`, `devin`, `droid`, `qoder`,
   `codebuddy`, `qwen`, `kimi`, `minimax-code`, then 25 more from a public
   agent catalog (`openclaude` … `trae`; see
   [More agent CLIs](#more-agent-clis-bundled-as-data)). They register after
   `copilot`, so the "first installed agent" fallback still prefers the
   original eight.
3. **User TOML providers** — one per file in the providers dir.
4. **`generic` fallback** — matches anything; runs the program bare.

`resolve()` is hot (it runs its matcher loop several times per session per
poll tick), so results are memoized per program string in a small bounded
cache, invalidated whenever the registry changes (register / rebuild).

### `normalize_program(program)`

Canonicalizes a *stored or displayed* program string to a provider **name** where
one applies — `/opt/homebrew/bin/claude` → `claude`. Detection reports an
absolute path (it shells out to `which`), and storing that verbatim leaks an
install detail into everything that shows or matches a program, most visibly the
New Session dialog, which renders any program it doesn't recognize as an extra
agent-dropdown entry. The rules:

- empty, or already a registry key → returned unchanged (whitespace stripped)
- more than one whitespace-separated token → unchanged; it's a command line, not
  a binary to identify
- already a bare basename → unchanged
- otherwise the basename is matched against each provider's aliases in
  registration order, **skipping `generic`** (the catch-all claims everything, so
  it identifies nothing), and the first match's name is returned
- a path no provider claims → unchanged, because for a custom agent the exact
  string *is* the launch command

Unlike `resolve()` it is **not memoized** and it **is registry-state dependent**:
a user TOML provider whose aliases claim a basename starts folding paths that
previously passed through, and results can change after `rebuild_registry()`.
Matcher exceptions are swallowed (one broken provider can't break normalization),
so a `matches()` implementation must stay cheap and side-effect free.

Two call sites: `config.DefaultConfig()` at write time (so a first run stores
`claude`, not the `which` output) and `GET /api/config` at read time (so an older
`config.toml` holding an absolute path is *displayed* as the provider name). The
read-time pass does not rewrite the file, so the stored launch value and the
displayed/preselected one can differ — see [web-api.md](web-api.md).

## The default: `claude`

**Which agent is the default.** `coding_cli.default_provider` when someone
chose one (Settings → Agents, or the first-run card's **Who does the work?**,
`POST /api/setup/agent`, which — unlike Settings — accepts an agent that is
not installed yet as long as MindFlock can install it). Otherwise `claude` —
unless `claude` is not installed and another agent is, in which case the
first installed agent in registration order (a GitHub Copilot-only computer
runs Copilot, not a missing `claude`). `config/program.py`
(`default_provider_name`, `installed_fallback`) is the one place every
surface asks: the doctor, Setup, Settings → Agents, Connections and the
launch path (`resolve_default_program`, where config.json's seeded `claude`
yields the same way; any other program written there stays).

The Claude provider launches plain `claude` (Claude Code). It:

- resumes a crashed session with `--resume <thread-id>` when this session's
  conversation id was recorded (via the activity hooks), else `--continue`;
  a failed resume is retried once, then falls back to a plain unseeded launch
  (the seed prompt is never re-sent on resume)
- owns the workspace launcher script (see
  [session-engine.md](session-engine.md)) for non-in-place sessions
- recognizes Claude Code's trust prompts ("Do you trust the files in this
  folder?" etc. — answered with Enter), its idle prompt, and its
  "waiting for you" patterns (numbered-choice cursor, permission box,
  AskUserQuestion) used for the `clarify` activity state
- reports activity from `claude agents --json` first (Claude Code ≥ 2.x —
  real-time, so it's reported with age 0 and trusted without pane
  re-verification), falling back to the per-session hook marker (below) when
  the live signal is unavailable — binary too old, no conversation id recorded
  yet, or the session not listed. When the live signal says busy but the Stop
  hook says the turn ended, the busy comes from background jobs, and those are
  classified instead ([Background jobs](#background-jobs))
- reads token usage from Claude Code transcripts (below)
- answers `voice_prompt_hook()` **True**: the `UserPromptSubmit` hook it
  installs prints the voice instruction itself for a prompt that asked for a
  spoken reply (the one-shot `.next` file `/send {say: true}` arms), and
  Claude Code injects a prompt hook's stdout as context — so the `/send`
  route never appends the sentence for a Claude session (it would be read
  twice). See [Activity signal](#activity-signal-activity_markerspy)

## Background jobs

Claude Code runs every Bash tool call in its own shell whose stdout is
`…/tasks/<task-id>.output`, and `claude agents --json` reports the session
`busy` for as long as any **background** one is alive — turn or no turn. A
live incident: an agent backgrounded `until ! pgrep -f "git commit -q -F"; do
sleep 5; done`; `pgrep -f` matches the loop's *own* command line, so it could
never end, and the session read `working` long after its turn did.

`backend/providers/claude_background.py` settles it. When the live signal says
busy and the hook marker says `idle` (the Stop hook fired, so no foreground
call is in flight), it walks the pane's process tree in `/proc` for job roots
(a process whose fd 1 is a `tasks/*.output` file its parent does not share)
and classifies each:

| state | meaning | the session reads |
|---|---|---|
| `running` | its process tree used ≥ 3% of a core, or its output file grew, in the last 60 s | `working` |
| `waiting` | quiet, but for less than its stuck threshold — its completion will wake the agent | `idle` (autopilot and `wait_for_session` hold) |
| `stuck` | quiet past its threshold, or **proven** unable to finish: a `while pgrep -f P` / `until ! pgrep -f P` loop where nothing outside the job matches `P` | `idle`; the rail offers to stop it |

The threshold is `max(15 min, 2 × the longest quiet gap the job has already resumed from, 1.5 × its expected duration)`. An expected duration comes from the person (the job chip's *Expected to take…*), the agent (`expect_background_job`) or a `MINDFLOCK_EXPECT=6h` prefix on the command; while inside it the chip reads "waiting on job · 2h 10m of ~6h", and passing it (not 1.5×) raises one `session.job_past_expected` bell row. Fields: `expect_s`, `expected_by`, `eta`, `longest_gap_s`, `threshold_s`, `past_expected`.

The thresholds are the module's constants: `ACTIVE_CPU_FRACTION = 0.03`,
`ACTIVE_GRACE_S = 60`, `STUCK_AFTER_S = 900`. The scan runs only on that
disagreeing path, once per activity probe. Its result is kept per session for
30 s, and that cached copy is what the row builder reads. When any job is
`running` the live `working` stands, but the jobs are still published so the
rail can name the running one. The cache is dropped as soon as the live and
hook signals agree again.

The classification is published as the row's `background` field (through the
provider's `background_jobs` hook, below) and stopped with
`POST /api/instances/{title}/background/{pid}/stop`. The route re-scans first
and only signals a pid that is a *current* job root of that session (anything
else is a 409). It sends SIGTERM to the job's process group when the job leads
its own group and that group is not the server's, and otherwise to the single
pid. A SIGKILL follows after 2 s if the job is still alive.

Limits:

- Off Linux (no `/proc`) nothing is scanned and the live signal is trusted as
  before.
- Background **sub-agents** run inside the CLI's own process, so they are not
  jobs here: a busy session with no job process still reads `working`.
- A turn the CLI starts on its own, when a finished job's notification wakes
  the agent, fires no `UserPromptSubmit` hook. Until its first tool call the
  marker still says `idle`, so if *other* quiet jobs are alive in that window
  the session reads idle for those few seconds.

## The launcher vocabulary (`LauncherSpec`, `launch_script.py`)

MindFlock starts an agent from three places — the provisioned workspace launcher
(`.mindflock_launch.sh`, written by `session.provisioned.write_launcher`), the
standalone tmux launcher used by ticket ingestion when the engine bridge is off,
and the web relaunch path — and all three need the same four CLI-specific
spellings. `BaseProvider.launcher_spec()` supplies them:

| Field | What it is | Empty means |
|---|---|---|
| `skip_perms_flag` | the CLI's skip-all-prompts flag | append nothing (goose, cline) |
| `prompt_arg` | template passing the seed prompt (`{prompt}`) | the CLI takes no prompt argument |
| `resume_flag` | how to continue the prior conversation | the CLI cannot resume; relaunch fresh |
| `resume_fallback` | retry-once-then-plain-launch on a failed resume (never after a SIGKILL — exit 137 passes through for the server's [auto-revive](session-engine.md#when-the-oom-killer-fires-anyway-agents-go-first-and-come-back)) | use the bare resume (aider) |
| `natural_codes` | exit codes meaning a deliberate quit | — |
| `command` | the real entry command when it isn't the bare binary | launch the program verbatim |
| `env` | `NAME=value` prefix assignments every launch carries (`[launch] env` + `no_update_env`); `{session}` / `{worktree}` in a value are filled per session | nothing prefixed |
| `skip_perms_env` | the env form of `skip_perms_flag` (goose-style `GOOSE_MODE=auto`) | — |
| `fixed_args` | argv right after the command on every launch (`no_update_args`, then `[launch] args`) | — |
| `ready_pattern` | `grep -E` regex: the CLI's input box is on screen (keystroke seeder, and the prompt queue's first send) | wait for a quiet pane |
| `prompt_subcommand` | words right after the executable on the launch that carries the prompt (hermes `chat`) | — |

`Claude` states its historical values as data (so the generated script is
byte-identical), `GenericProvider` reads them straight from its
`ProviderConfig`, and `BaseProvider` returns a **provider-neutral** default: no
flags invented, `--continue` for resume. That neutrality matters — the previous
launcher hardcoded Claude's four spellings, so a provisioned session on any other
CLI was started with flags that CLI rejects (`aider
--dangerously-skip-permissions "<prompt>"`). This is what made ingestion
Claude-only in practice; see [ingestion-pipeline.md](ingestion-pipeline.md).

`env`, `skip_perms_env` and `fixed_args` are applied by
`launch_script.launch_program`, so the provisioned launcher, the standalone
ticket launcher and (through `GenericProvider.build_launch_command`) the plain
command all carry them; empty, every generated command is byte-identical to
before they existed. `provisioned.write_launcher` passes the workspace's
skip-permissions choice to `launch_program`, so `skip_perms_env` applies there
too.

`command` covers the CLIs whose interactive entry point is a subcommand —
`goose session`, `cline -i` — or whose binary differs from its name (`antigravity`
→ `agy`). It replaces the executable token and keeps any trailing args.

`fixed_args` carries a TOML provider's `[launch] args` too (after
`no_update_args`, the order of the plain launch line). Before, those flags
reached a plain session and stopped short of the provisioned launcher, so an
ingested ticket's session ran without them. No bundled provider declares
`args`, so every golden launcher is unchanged.

### Seeding a prompt into a CLI that takes no argument

aider, goose, kiro, kimi and ten of the CLIs added from a public agent catalog
(amp, ante, autohand, crush, freebuff, jcode, muse, reasonix, rovo, zcode) take
their first instruction interactively, so a seeded session on one of them would
start idle and the ticket would sit
unread. For those, `launch_script.seed_by_keys_function()` emits a shell
function that waits until the CLI looks ready (capped at ~60s), then pastes
the prompt through a **named tmux buffer with bracketed paste** and sends
`Enter`. The bracketed paste is the important part: a multi-line prompt sent
as literal keys would have every newline read as "submit", firing the ticket
at the agent one line at a time.

"Looks ready" is the pane not changing for one second — unless the provider
declares `[launch] ready_pattern`, an extended regex matched (`grep -E`, line
by line) against the visible pane that only its input box satisfies. A quiet
second is not proof: aider 0.86.2 sits still while it loads, the paste landed
in the raw terminal before aider had switched bracketed paste on, and each
line of the ticket reached the model as **its own turn** (3 of 3 runs against
a mock model). aider declares `ready_pattern = "^[[:alnum:]_-]*> ?$"` (its
`>` / `ask>` / `architect>` input line) and the same ticket went in as one
message (3 of 3, and once more through the real `.mindflock_launch.sh`). An
animated banner that never goes quiet is the other case the marker covers. A
marker that never shows (a CLI version that redrew its input line) costs
time, not the prompt: after 15 quiet seconds, or the 60-second cap, it is
typed anyway. `tests/unit/test_first_prompt_delivery.py` runs the generated
function against a fake `tmux` playing back screens.

The same capture showed the two other ways a typed first prompt is lost, and
why opencode and cline no longer type it:

- **opencode** 1.17.15 opened an "Update Available … update now?" dialog on
  start; the seeder's Enter **confirmed the update** and the ticket never
  reached the model. It now launches with `OPENCODE_DISABLE_AUTOUPDATE=true`
  (no dialog, same run) and takes the prompt as `--prompt="…"` — the `=`
  form, because `--prompt <text>` read a ticket starting `- [ ]` as an option
  and printed its usage.
- **cline** 3.0.76 opens a "Try ClinePass" promo over its input on a first
  run; the typed text closed it and the Enter opened a browser. It now
  launches as `cline -i -- "…"` (TUI, prompt sent as one message, still
  interactive after).

goose 1.41 received the pasted ticket intact with the quiet-pane wait, so its
launcher is unchanged. The plain-session path (no provisioned launcher) holds
a typed CLI's first prompt in the prompt queue instead, typed once the agent
reads idle; opencode and cline now skip that queue, since their prompt rides
on the command.

The queue applies the same two safeguards to that first prompt
(`web/core/queue_driver.py`):

- **The ready gate.** For a CLI that declares `ready_pattern`, the drain
  types only once a screen line matches it (Python's `re`, with the POSIX
  classes `[[:alnum:]]` etc. translated, one line at a time as `grep -E`
  does). Idle is not ready: a CLI that sits still while it loads reads idle.
  The gate holds for at most 60 seconds after the launch; a failed capture
  or a CLI without a pattern never holds. The same sign ends a wake's waits:
  a session the queue woke (asleep, or relaunched), typed into by nothing
  since, gets its prompt on the first pass its sign shows, instead of
  after the 20 s boot grace and the 12 s idle dwell. A CLI with no sign
  (no pattern, no box reader), or one that never shows it, waits as long
  as before.
  "Shows its sign" is one answer, `send_outcome.takes_prompt`, asked by the
  wake and by the ready gate alike: a declared pattern says the box is
  drawn; the provider's box reader (`input_draft`, read by colour) tells an
  empty box from a person's unsent words, and alone decides for a CLI that
  declares no pattern but reads its box (claude, goose). Claude declares no
  pattern on purpose: its box shows `❯` and a no-break space with a draft in
  it too, which only the reader tells apart. A woken claude went from 42 to
  45 s, send to typed, to 7 s, 5 of them the Undo grace.
  Only this run's part of the screen counts: a relaunch first prints the
  last run's output, its empty box included, dimmed above an "earlier
  output … it is not part of this run" divider (`scrollback_store.this_run`
  cuts there). A divider with nothing under it is a CLI still starting.
- **Typed the moment the box is drawn.** The drain loop is the one typer of
  queued prompts, and each pass holds one lock (`queue_driver._DRAIN_LOCK`),
  so two passes never type the same prompt twice. A wake (a sleeper woken,
  the queue's own relaunch, `note_launched`) starts a watcher that only
  reads the screen, every 0.2 s through the 20 s boot grace. Once the box is
  drawn and a prompt is queued, it kicks the loop awake instead of leaving
  the prompt to the next 5 s pass, and kicks again a second later if that
  pass didn't type it. With a stub agent, box drawn to typed went from
  0.5 to 4.8 s to 0.2 to 0.35 s.
- **One Enter retry.** An Enter that lands before the CLI has absorbed the
  paste does nothing, and the whole task sits in the input box until a
  person presses Enter. So 2 seconds after the first prompt typed into a CLI
  that takes none at launch, the drain reads the screen. If the draft is
  still in the box (the provider's own `input_holds` when it has one,
  otherwise the end of the prompt's last line on the bottom six screen
  lines) and the screen is unchanged 1.5 seconds later, it presses Enter
  once more. It never presses Enter twice, never into a dialog, and never
  on a short prompt (under 12 characters is no evidence). A CLI at work
  redraws (a spinner, the reply), and a moving screen is left alone.

The provisioned launcher's seeder (`seed_by_keys_function`) does not retry
yet: its text is pinned by the launch-parity goldens, and none of the CLIs
tested live (aider, goose, opencode, cline) needed a second Enter.

Passing the prompt as argv is still strongly preferred — no race, no readiness
wait — and is what every `prompt_arg` provider does. The keystroke path is
best-effort at every step: no tmux, no `TMUX_PANE`, or a refused paste all leave
the session running with the prompt still on disk at `.mindflock_prompt.md`. It
runs **only on a first launch**, never on a resume (re-seeding a resumed session
restarts the whole ticket in a fresh thread).

## Local models (`local_models.py`)

Runs a session against a model served on this computer: no subscription, no API
key, and nothing typed or edited leaves the box. It is a **runtime overlay**, not
a provider — a local model is a property of where the CLI points, not of which
CLI it is — so the registry is untouched and user TOML providers keep working.

`local_models.launch_overlay(program)` returns `(env, launch_args)` for the
user's `[local_model]` settings, and every launch path applies it
unconditionally; `({}, ())` when the feature is off, unconfigured, or unsupported
for that CLI. Verified mappings:

| CLI | Overlay | Verified against |
|---|---|---|
| `codex` | `--oss --local-provider {ollama\|lmstudio} -m <model>` | `codex --help` |
| `aider` | `OLLAMA_API_BASE` + `ollama_chat/<model>`; `LM_STUDIO_API_BASE`/`_API_KEY` + `lm_studio/<model>` | aider's bundled `docs/llms/{ollama,lm-studio}.md` |
| `goose` | `GOOSE_PROVIDER`/`GOOSE_MODEL` (+ `OLLAMA_HOST`); no model flag | strings in the goose binary |

A `custom` runtime (llama.cpp, vLLM, a LiteLLM proxy) is driven through the
OpenAI-compatible path with a placeholder API key — those servers ignore the key,
but a client sending an empty `Bearer` header is rejected before the request is
served.

**Claude Code is deliberately unsupported**: it speaks only the Anthropic API, so
a local model needs a translating proxy. Rather than invent env for it,
`unsupported_note()` says so, and both the Local model settings screen and
`mindflock doctor` surface it — a session silently using its hosted API is the
one outcome the privacy story cannot afford to be quiet about.

## Activity signal (`activity_markers.py`)

The working/idle/clarify **activity** state shown in the UI comes, wherever
possible, from the CLI's own lifecycle hooks rather than pane scraping. The
machinery is provider-agnostic (`providers/activity_markers.py`): at every
launch, MindFlock idempotently merges hook commands into the CLI's hooks
config; each hook fires and writes a per-session `{state, ts}` JSON marker to
`<marker dir>/<session>.json`, which the web layer trusts over pane inspection.
Both halves of that path are resolved **inside the firing hook**, never baked
in at install time: the session name from `MINDFLOCK_SESSION_NAME` (falling
back to the `#{session_name}` of the hook's own pane, `-t $TMUX_PANE`; with no
pane, or a pane that is already gone, the hook writes nothing, because a bare
`display-message` answers with whichever window the user last focused), and
the directory from the firing
CLI's own environment — `MINDFLOCK_ACTIVITY_MARKER_DIR`, else the real
`~/.mindflock-assistant/.activity-markers`. The install-time alternative was a
live incident: sessions sharing a repo share one hooks file, and a sandboxed
MindFlock (a Verify run with `HOME` redirected) re-pinning that shared file
baked its sandbox path in — after which every cohabiting session's markers
went into a dead sandbox and their chips froze. Resolving at fire-time gives
each world its own markers, whoever installed last; `hook_command`'s
`marker_dir` parameter is accordingly accepted and **ignored**. Every MindFlock-written hook command carries a
`# mindflock-activity` tag so a re-install recognizes and replaces **only**
MindFlock's own entries; user-authored hooks are never touched. Hook install is
best-effort and can never break a launch. (The Claude provider re-exports these
primitives — they historically lived in `claude.py` — so existing call-sites and
tests keep working.)

**An answered prompt ends on the screen, not at the next hook.** Claude's
`PermissionRequest` hook writes `clarify`, and the next hook is the allowed
command's `PostToolUse` — a command that runs 60 s left a fresh `clarify`
marker for 60 s after the person answered (a refusal's `Notification` did the
same, and a No's reason waited behind it). So a `clarify` marker counts only
while the screen agrees (`core/agent_state._ask_left_screen`): once a dialog
was seen at the bottom of the pane and the CLI's input box is drawn again
(`input_draft` reads it; it is never found under a dialog), the ask is over
and the pane decides — whatever answered it: the card, a key in a terminal,
another computer, Esc. A marker whose dialog was never caught counts for 3 s
when it came from `PermissionRequest` (the hook fires a beat before its box)
and 0.5 s otherwise. A new prompt writes a new marker (a new file stamp), so
it is never hidden by the answer to the one before.

The opposite holds too: **a dialog no reader knows does not read idle at
45 s.** Past the trust window a `clarify` marker is re-checked against the
screen, and a dialog neither the parser nor the waiting patterns recognise
used to fall to the pane, which read the still screen as idle — its card left
Needs you with the dialog still up. While the marker is fresh and no input
box is drawn, the bottom of the screen is remembered
(`agent_state._note_ask_held`); past the window, the same marker with the same
bottom and still no box stays `clarify` (`_ask_still_held`). Any change at the
bottom drops the hold for good and the pane decides, so it cannot get stuck; a
server that first looks after the window (a restart) holds nothing.

**Voice mode rides the same hook script.** One script serves every event, and
two branches of it are keyed on the payload's `hook_event_name` for the
phone's voice mode ([web-ui.md](web-ui.md#voice-talking-to-a-session)),
both after the marker write and both wrapped so they can never raise past
it:

- `Stop` files the payload's `last_assistant_message` beside the marker as
  `<marker dir>/<session>.reply.json` = `{"ts": <epoch>, "text": …}` (text
  cut at 8000 chars, `activity_markers.REPLY_TEXT_MAX`), written to a temp
  file and `os.replace`d — load-bearing: the server spots a landed reply by
  the marker directory's mtime moving and the file's (mtime, size, inode)
  changing, so a hook that writes the reply in place, or outside the marker
  dir, is only seen on the 1 s rescan or the 4 s tick. That is the exact text the session just said, so
  the spoken line (`core/spoken.py`: the reply's `Say:` line, else a digest)
  costs no transcript scan. Every CLI that installs the hook gets this
  branch; where the payload lacks the field it files an empty text (best
  effort — Codex may not send it).
- `UserPromptSubmit` prints `activity_markers.VOICE_INSTRUCTION` (re-exported
  as `core.spoken.INSTRUCTION`) to stdout when the one-shot
  `<voice dir>/<session>.next` exists — armed by `POST /api/instances/{title}/
  send {say: true}` right before the keystrokes (`core/voice.py` keeps it; it
  holds the arming time) — and deletes the file either way, printing only
  when it is under 120 s old. Claude Code injects a prompt hook's stdout as
  additional context, invisibly and with no relaunch, so the session is asked
  to end its reply with a `Say:` line only for the prompts whose reply will
  be spoken; the sticky `<session>.on` flag (a phone is in a voice
  conversation) asks nothing. The flag dir is resolved **at fire
  time** exactly like the marker dir — `MINDFLOCK_VOICE_FLAG_DIR`, else
  `~/.mindflock-assistant/.voice` — never baked in. This branch is written
  only when `hook_command(..., prompt_context=True)`, which defaults to
  `record_thread`: the Claude install. A CLI whose hooks cannot inject
  context (Codex installs with `record_thread=False`, so does every TOML
  provider) never prints it; it gets the same sentence typed after the
  prompt by the `/send` route instead, and a hook that *also* printed it
  would say it twice.

`BaseProvider.voice_prompt_hook()` is the capability question for that
split — "does this CLI's prompt hook inject the instruction itself?" —
default **False**; only Claude answers True. The `/send` route appends the
instruction exactly when the session's flag is on and this is False, and
`POST …/voice {on: true}` re-runs `install_activity_hooks` only when it is
True (so a Claude session launched by an older build picks up the two
branches; Claude Code hot-reloads the file). A provider must answer True
only when its hook really does the printing. Neither branch changes the
tool-hook tag or source hash, so the red-zone re-pin does not fire for it; a
running session gets the new text when voice is turned on or at its next
launch. Hook payloads, flags and reply files are all keyed by the sanitised
tmux session name, never by title, and session removal drops the flag, the
reply file and the "already announced" memory together.

**A marker has to be both fresh and current.** Age is the first gate: markers
older than 6 h are ignored outright, and a `working`/`clarify` one older than
45 s is re-verified against the live pane, while an `idle` one is trusted at any
age (a Stop hook from two hours ago on a still-running CLI is genuinely idle).
Age alone is not enough, though — nothing ever deletes a marker file, and it is
keyed by tmux session name, so a session you closed and re-opened would keep
reporting the *dead* run's state for as long as its age allowed. So the web
layer also checks the marker against the **current tmux incarnation**
(`web/core/agent_state._marker_is_current`): a marker written before the running
tmux session was created is discarded whatever state it names — a stale `idle`
would announce a turn that ended before the session existed, and a stale
`working` would paint a freshly relaunched CLI as busy and stamp it with work
evidence it never earned. Unknowable inputs still trust the CLI: no creation
stamp, or an unreadable marker age, and the marker stands. Claude's live
`claude agents --json` path reports age `0.0` — it is real-time by construction
— so it always passes.

**`reports_activity()` is the capability question**, distinct from any one
reading: whether this CLI can announce its own state at all (hooks installed,
or a live query) — not whether a marker happens to be fresh right now.
Returning True is a promise the web layer leans on: a turn-end *announcement*
for such a CLI is never built out of pane guesswork alone (see the arming
ladder in [web-api.md](web-api.md)). Claude returns True outright;
`GenericProvider` derives it from whether the TOML declares an
`activity.hooks_file`; the base default is False (pane inspection only).

**`background_jobs(session_name)`** returns the background jobs the CLI left
running after its turn, as `activity_state` last classified them (the
`background` row field; see [Background jobs](#background-jobs)). It must
never scan by itself: the row builder calls it on every snapshot. The base
default is None, and only Claude implements it, so TOML and third-party
providers always report None.

**`pending_timers(session_name, workdir)`** returns the timers the CLI armed
inside itself that will wake the agent with no process alive meanwhile —
`[{kind: "wakeup" | "cron", at, id?}]`, empty when none, None when the CLI
has no such notion (the base default). Claude reads them from this window's
transcript (`providers/claude_timers.py`): a `/loop` `ScheduleWakeup` is
pending until its `scheduledFor`, a `CronCreate` job until it fired (one-shot)
or was deleted / its 30 days ran out (recurring). Measured on Claude Code
2.1.333: with only such a timer armed the session reads `idle` in `claude
agents --json` and has no background job, so the auto-close sweep asks this
instead (an armed `Monitor`, by contrast, reads `busy`).

Two built-in wirings:

- **Claude** installs into the worktree's `.claude/settings.local.json`; the
  marker is Claude's fallback behind the live `claude agents --json` signal
  (above).
- **Codex** installs into the repo-local `.codex/hooks.json` (Codex's hooks
  config shares Claude's schema and payload fields): `Stop → idle`,
  `UserPromptSubmit`/`PreToolUse`/`PostToolUse → working`, and
  `PermissionRequest → clarify`. On hook-capable codex builds this
  authoritative signal supersedes the version-fragile pane regexes, which are
  kept only as a fallback for older builds. The same script's `Stop` branch
  files the reply best-effort (Codex may not send
  `last_assistant_message`); its `UserPromptSubmit` never prints the voice
  instruction (`record_thread=False`), so a Codex session in voice mode
  reads the sentence typed after its prompt by `/send`.

User TOML providers opt in with the `[activity]` table (below).

## Adding a CLI with a TOML file — no Python

Drop a file in `$MINDFLOCK_PROVIDERS_DIR` (default
`~/.mindflock-assistant/providers/`, i.e. `<MINDFLOCK_ASSISTANT_DIR>/providers`).
A file that fails to parse or validate is skipped — logged at load time, and
listed as a red row on Settings → Agents → Installed agents with the error — so one bad
TOML never breaks startup and never vanishes silently either. That screen's
**+ Add a custom agent** form (at the top) writes the file for you — Name,
Binary path, Launch flags, Resume flag, Skip-permissions flag and *Also
matches* (`program`: other names that select the provider; it never changes
what runs — that is `binary_path`, else `command`, else `name`). Editing a
provider from that screen patches only the fields the form shows; every other
key and table in the file is kept as written. A save the server warns about
(the executable can't be found — typically a shell alias, since sessions
start through a plain `sh -c` with no aliases or functions) is still saved,
and the form stays open as an edit of it, so filling in the binary path is a
**Save changes**:

```toml
[provider]
name = "mycli"
program = ["mycli", "my-cli"]   # basenames that select this provider
command = "mycli"                # optional; defaults to name
label = "My CLI"                 # optional: its name in the UI; defaults to name, capitalised
logo = "mycli.svg"               # optional: a file in frontend/public/agents/; else a grey monogram

[launch]
args = ["--dangerously-skip-permissions"] # saved flags, appended on every start/resume
resume_flag = "--continue"       # omit if the CLI can't resume
skip_perms_flag = "--yolo"       # appended when the session skips permissions
resume_fallback = true           # emit "<cmd> --continue || <cmd>" (not after exit 137)
git_excludes = [".mycli*"]        # its own work-tree files: put in info/exclude at launch
effort_args = ["--brain", "{level}"]      # optional: reasoning-effort flag
effort_levels = ["low", "high"]           # the level names it accepts, cheapest first
effort_ultra_level = "galaxybrain"        # optional: flag value for the top rung
effort_keyword = "megathink"              # ...or a prompt keyword, when it has no flag
env = { MYCLI_TELEMETRY = "0", MYCLI_RUNTIME = "/tmp/mycli-{session}" }  # every launch
skip_perms_env = { MYCLI_MODE = "auto" }  # env form of skip_perms_flag
model_args = ["--model", "{model}"]       # when the session names a model
prompt_separator = true                   # `--` before the prompt_arg expansion
no_update_args = ["--no-update-check"]    # keep an updater screen off the first Enter
no_update_env = { MYCLI_NO_UPDATE = "1" } # ...or its env form
no_git_args = ["--no-git"]                # only when the folder is not a git repo (a General session)
ready_pattern = "^> ?$"                   # ERE: its input box is drawn (typed prompts only)
prompt_subcommand = "chat"                # mycli chat … <prompt> on the prompt launch only
session_id_flag = "--session-id {id}"     # MindFlock names each fresh session (see below)
# ...or, for a CLI with no such flag, where its session files are:
session_glob = "~/.mycli/projects/{cwd_dashed}/*.jsonl"
session_id_pattern = '^([0-9a-f-]{36})\.jsonl$'   # group 1 = the id (default: name up to the first ".")

[exit]
natural_codes = [0, 130]         # clean-quit codes (no auto-resume)

[classify]
trust_patterns = ["Do you trust"]  # pane substrings that mean a trust prompt
trust_keystroke = "enter"          # enter | d_enter | y_enter | esc
trust_tail_lines = 0               # >0: a gate counts only in the bottom N lines
idle_pattern = "What next?"        # pane substring meaning "waiting, idle"
working_patterns = ["(?i)esc to interrupt"]  # status line of a LIVE turn
dialog_layout = "goose"            # optional: it draws a known CLI's dialogs
input_prompt = '> '                # optional: regex its input line starts with,
                                   # right under the box's ─── rule (see below)
start_paths = ["/mnt/c/MyCli/policy.json"]  # optional: files it reads at start
[[classify.start_failures]]        # optional: how it says it could not START
name = "config-read"
pattern = "cannot read (?P<path>/\\S+): (?P<errno>E[A-Z]+)"
# cause = "io_error"               # only when the pattern has no errno group
# retry = true                     # overrides the errno's own answer
signed_out_patterns = ["Please run /login"]  # optional: regexes of its logged-out
                                   # screen — a scheduled run stuck there is told
                                   # as "Couldn't start: <CLI> is logged out on <device>"

[activity]                         # opt-in: activity via the CLI's own hooks
hooks_file = ".mycli/hooks.json"   # repo-local hooks config, merged into at launch
[[activity.events]]                # hook event -> state it records
event = "Stop"
state = "idle"
[[activity.events]]
event = "UserPromptSubmit"
state = "working"

# opt-in red-zone guard + tool feed (see "Red-zone guard" below)
red_zone_guard = false             # true = MindFlock manages a HARD block for this CLI
tool_hook_events = { PreToolUse = "pre", PostToolUse = "post" }

[capabilities]                     # the 1.0 features it lacks (see "The 1.0 features, evenly")
lacks = ["plan", "usage"]
```

**A CLI that prints its gates into the scrollback needs `trust_tail_lines`.**
Matched anywhere on the screen, an answered gate whose text is still visible
reads as live, and its keystroke is typed into whatever prompt comes next
(aider's `Open documentation url…` gate typed `D` + Enter as the session's
task). With `trust_tail_lines = 3` the gate counts only while it sits on the
last three non-blank lines. The same goes for `waiting_patterns`: anchor them to
the end of the screen (`\s*\Z`) when the question stays in the scrollback once
answered, or the session reads **Needs you** for good. `git_excludes` lists the
files the CLI writes into the work tree for itself (aider's `.aider*`): they go
into the repository's `info/exclude` before each launch, so a Commit stop never
picks them up and the CLI never asks to edit the project's `.gitignore`.

### Name and logo (`label`, `logo`)

*New in 1.0.* `[provider] label` is the agent's name as people read it ("Codex", "Gemini
CLI"): one line, at most 40 characters. Without it the UI shows the
provider's `name`, capitalised. `[provider] logo` names the vendor's own logo,
a bare `.svg` or `.png` file name in `frontend/public/agents/` (served at
`/agents/<file>`, and read by the phone page from the same place). A path,
`..` or another file type is refused and the file is listed as a red row. A
valid name whose file is not there, or no `logo` key at all, gives a neutral
grey monogram tile: the first letter of the label (two at 20 px and up) in
the text colour on the second panel colour. There is no `hue` or `mark` key:
agents carry no colour of their own.

The bundled agents set both in `config.py` (Claude, a class of its own, in
`_CLASS_IDENTITY`). 40 of the 44 have a logo file; MiniMax Code, MiMo Code,
Muse Code and Rovo Dev show the monogram, because their vendors publish no
logo file that fits unmodified (`PROVENANCE.md` says where each was looked
for).
`GET /api/providers` sends both as `label` and `logo` (`""` when unset), and
the web UI draws them with `components/ui/AgentLogo.tsx`.

A logo is the vendor's file, unmodified: no recolouring, redrawing, tile or
tint, and used only to identify that vendor's agent. Every file in
`frontend/public/agents/` has a row in its `PROVENANCE.md` (agent, file,
where it came from, date, checksum, licence or brand-use terms) and every row
a file; a vitest
(`frontend/src/__tests__/agentLogos.test.ts`) checks both. A logo added later
comes from the vendor's own brand page, press kit or official repo, with the
URL, fetch date and licence or brand terms recorded; with no such source the agent stays a monogram.

**Give your CLI a `working_patterns` regex if it shows an interrupt hint.** It
is the one signal that proves a turn is live *from a single frame*, and that
makes it load-bearing in two places. It rescues extended thinking, where the
work runs server-side and the local process blocks on a network read at ~0 CPU,
looking exactly like an idle prompt. And it is the only "working" evidence
available on the **first** captured frame of a pane: the classifier no longer
assumes a never-before-seen pane is busy (see
[session-engine.md](session-engine.md#layered-activity-classification)), so a
provider with no `working_patterns` and no usage-limit banner reads `idle` on
that frame and has to wait for the next poll (~4 s) to be classified from
movement. The built-ins are all short and version-stable: `esc to interrupt`
(claude), `esc to cancel`, `esc interrupt`, `(Ctrl+C to interrupt)`, `Waiting
for LLM`.

### Start failures (`[[classify.start_failures]]`, `start_paths`)

An agent CLI can fail to start for a reason that has nothing to do with its
task: a file it reads at start cannot be read. On WSL the usual one is a
Windows drive that stops answering (the CLI gets `EIO`), and Claude Code then
refuses to start at all: it prints `Unable to read managed policy settings`,
names `/mnt/c/Program Files/ClaudeCode/managed-settings.json` and exits 1.
Without a way to recognise this, the session read as "Agent closed", and a
relaunch resumed the conversation with no prompt. The first prompt never
reached the agent, so the worker sat at an empty prompt.

A provider declares what that looks like. Each `[[classify.start_failures]]`
entry is a regex, matched against the last 80 non-blank lines of a screen. Its
`on` says which screen:

| `on` | Read on | The match must end |
|---|---|---|
| `exit` (default) | What the CLI left once its process was gone with a non-zero code: the screen the launch wrapper saved, or the pane a provisioned launcher's shell took over | within 3 non-blank lines of the bottom (a launcher's shell prompt may follow) |
| `dialog` | The live pane of a CLI that stayed up on an error it waits on | within 6 non-blank lines of the bottom (the dialog's choices) |

The bottom rule is what keeps a prompt from reading as a start failure. A
person who pastes the same error into a prompt gets it echoed in the
transcript, and the agent's own frame (its answer, its input box, its status
lines) follows it, so it is never at the bottom. A live pane is never read for
`exit` patterns, and a live CLI whose own hooks have reported since the launch
is never read at all. Keep each pattern anchored on a literal and its gaps
bounded (`.{0,800}?`, not `.*?`): it runs on every young launch.

Its named groups are:

| Group | Meaning |
|---|---|
| `errno` | The error's name (`EIO`) or number (`5`); it gives the cause and whether a retry can help |
| `path` | The file it could not read: probed before each retry and named to the person. Line breaks inside it are dropped (a wrapped pane) |

A pattern without an `errno` group must set `cause`. The causes, and what the
errno table makes of each (`backend/providers/start_failures.py`
`ERRNO_CAUSES`):

| Cause | Errors | Retried by itself |
|---|---|---|
| `io_error` | EIO, EREMOTEIO, ETIMEDOUT, ESTALE, ENOTCONN, EAGAIN, EBUSY, EHOSTDOWN, EINTR | yes |
| `too_many_files` | EMFILE, ENFILE | yes |
| `permission` | EACCES, EPERM, EROFS | no |
| `missing` | ENOENT, ENOTDIR, ELOOP | no |
| `no_space` | ENOSPC, EDQUOT | no |

`retry` overrides that answer for one pattern. `start_paths` lists files the
CLI reads at every start: absolute paths, `/…` or a Windows drive path
(`C:\…`, `\\server\share\…`). A path that is neither is skipped with a
warning in the log; it never stops the provider from loading. `mindflock
doctor` stats the ones on a Windows drive (`windows-drive` check, WSL only,
3 s timeout), and remounts the drive when it answers with an I/O error and
the repair is installed (`windows-drive-repair`, `mindflock wsl-drive`).

A Python provider overrides `start_failure_patterns()` and `start_paths()`
instead. `start_failure(screen, live=False)` returns the parsed
`StartFailure` or None (`live=True` reads the `dialog` patterns).

#### Turn faults

The same cause can end the TURN of an agent that is already running (the
drive went away under it). A CLI that reports how its turn failed
(`turn_failure()`: Claude, through its `StopFailure` hook) can declare which
of those reports mean "outside the task": a Python provider overrides
`turn_fault_patterns()` and returns `StartFailurePattern`s, matched against
the report's `details` and `message` (`start_failures.find`: anywhere in the
text, since it is the CLI's own words and not a screen; `on` is not used).
`turn_fault(session_name)` returns `(StartFailure, ts)` or None, and
`backend/web/core/turn_guard.py` acts on it
([session-engine.md](session-engine.md#a-running-agent-whose-turns-fail-outside-its-task)).
Claude declares `CLAUDE_TURN_FAULTS`: "Unable to read managed policy
settings", with the error code and the file when the sentence carries them.
No other bundled CLI reports turn failures, so none declares any.

**Write the pattern from the real screen.** Each bundled pattern was taken
from what the real binary printed, with the failing path on a scratch FUSE
drive that answers every lookup with the error. Warnings the CLI carries on
past must not match. Claude's `EACCES` on the same policy file is only a
warning, for example, and matching it would stop a working agent.

| CLI | What it does on an unreadable start file | Pattern |
|---|---|---|
| claude 2.1.347 | Policy file (WSL only): `Unable to read managed policy settings` … `Settings file could not be read: EIO …` (either line may come first), exit 1. User settings: stays up on a "Settings Error" dialog. Unreadable home: `Claude Code could not start: EIO …`, exit 1 | `managed-policy` (exit, two orders), `settings-dialog` (dialog), `could-not-start` (exit) |
| codex 0.164.0 | ``Error: … failed to read environment config `…`: I/O error (os error 5)``, exit 1 | `config-read` |
| aider 0.86.2 | `# Uncaught OSError …` / `OSError: [Errno 5] …: '<path>'`, then waits on "Open a GitHub Issue? (Y/n)" | one pattern (dialog) |
| opencode 1.17.15 | Bun's `EIO: i/o error, mkdir '<path>'` with a `code: "EIO"` line, exit 1 | `data-dir` |
| goose 1.41.0 | Not verified. It treats an unreadable config as absent and goes on to its first-run question, so there is nothing to match | none |

The other CLIs were not tried; they declare none.

What the server does with a match is in
[session-engine.md](session-engine.md#an-agent-that-could-not-start).

The optional `[activity]` table opts a CLI that has its own hooks engine into
the marker mechanism above: `hooks_file` names the repo-local hooks config
(e.g. Codex's `.codex/hooks.json`) and each `[[activity.events]]` maps a hook
event to the state it records (`working`/`idle`/`clarify`). Declaring a
`hooks_file` is also what flips the provider's `reports_activity()` capability
(above). An empty/omitted
`hooks_file` means pane-inspection only (unchanged behaviour); the `[classify]`
pane patterns remain as a fallback for CLI builds without hooks.

### Launch env, model flag, `--` separator, updater switches

All optional; a TOML (or bundled config) without them launches exactly as
before — the byte-exact goldens in `tests/unit/test_launch_parity.py` pin
that for the original eight.

- **`env`** — a table of variables set for every launch, start and resume.
  They are written as shell prefix assignments on the command itself
  (`NAME=value mycli …`, sorted by name, values quoted), so every command of a
  resume chain (`resume || fresh`) carries them and nothing leaks into the
  tmux session's env. Names must be POSIX variable names; values are strings
  (numbers and booleans are written as text), no newlines, ≤ 512 chars.
- **`skip_perms_env`** — the env form of `skip_perms_flag`, for a CLI whose
  skip-all-prompts switch is a variable (goose's `GOOSE_MODE=auto`): added only
  when the session skips permissions, after `env` (it wins on a clash). Both
  forms may be declared. Every launch path applies it, the provisioned
  workspace launcher included.
- **`model_args`** — an argv template with `{model}`, applied when the session
  names a model (`profile_model`: the New dialog's Model, an MCP
  `spawn_session` `model`, a flight step's model). It joins the session's
  launch args through `launch_script.profile_overlay`, the same path the
  account routes take, and only when no account route already carried the
  model (the routing tables in `auth_profiles.py` stay authoritative for the
  CLIs they know). A model-downshift launch (`model_spent`) uses it too, and
  with a `[usage] model_ladder` the New dialog offers the ladder as picks.
  The template must contain `{model}`. An MCP `spawn_session` with a `model`
  warns "no known model flag" only when neither an account route nor
  `model_args` can carry it.
- **`prompt_separator = true`** — `--` goes between the launch flags and the
  `prompt_arg` expansion, so a ticket that starts with `- [ ]` or is the word
  `help` is read as the prompt, not as CLI syntax. Skipped on the plain path
  when the launch args already hold a bare `--` (after one, a second would
  itself become the prompt).
- **`no_update_args` / `no_update_env`** — what keeps the CLI's startup update
  check off the first Enter (on some CLIs Enter on "Update now?" installs and
  exits, killing an unattended session). The args follow the command on every
  launch; the env merges into `env`. The bundled configs use them where the
  prompt was seen live (2026-12-09, mock model, private tmux server):
  - **codex** — `-c check_for_update_on_startup=false`. An npm/pnpm/bun
    install of 0.164.0 opens "Update available" with "1. Update now (runs
    `npm install -g @openai/codex`)" preselected and "enter continue"; with
    the key it never shows (the standalone install only prints a banner).
    Any `-c` makes codex 0.164 run without its shared background server
    (a startup warning, "f2 to view"); the MindFlock MCP attach is itself a
    `-c`, so attached sessions already ran that way.
  - **aider** — `--no-check-update --no-show-release-notes`. On a version's
    first run `--yes-always` (its skip flag) answers "Would you like to see
    what's new in this version?" with yes and opens a browser at the release
    notes; without `--yes-always` the question waits for input and takes the
    typed first prompt. `--check-update` would answer "Run pip install?" the
    same way and exit after upgrading (read in its source; not seen live,
    0.86.2 was current).
  - **opencode** — `OPENCODE_DISABLE_AUTOUPDATE=true` (see [Seeding a
    prompt](#seeding-a-prompt-into-a-cli-that-takes-no-argument)).
- **`ready_pattern`** — for a CLI with no `prompt_arg`: a `grep -E` regex
  that matches its input box, so the first prompt is typed when the box is
  drawn rather than at the first quiet second (see [Seeding a prompt into a
  CLI that takes no argument](#seeding-a-prompt-into-a-cli-that-takes-no-argument)).
  At most 200 characters, no `'`, no `!`, no control characters.
- **`prompt_subcommand`** — a word (or list of words) put right after the
  executable, ahead of the command's own words and every flag, on the launch
  that carries the prompt as an argument only; a resume or a launch without a
  prompt has none. hermes starts on a prompt as `hermes chat … --query=<p>`.
  Needs `prompt_arg`; a word starting with `-` is refused. A binary-path
  override keeps it (`/opt/x/hermes chat --tui …`).
- **`{session}` / `{worktree}` in `env` values** — filled per session: the
  session's tmux name and its folder. The plain launch line fills them in
  when it knows them. The provisioned launcher and a relaunch, which do not
  know them, have the shell fill them at launch: `{session}` is
  `$(tmux display-message -p -t "$TMUX_PANE" "#S")` (the pane's own session,
  never a bare `tmux`) and `{worktree}` is `$PWD` (every launch starts in the
  session's folder). Other `{…}` text is left as written. jcode keeps one
  daemon per `JCODE_RUNTIME_DIR`, and this is what gives each session its
  own.
- **`session_id_flag`** — for a CLI that lets the caller name a new session:
  a flag template with `{id}` exactly once (`--session-id {id}`). Every fresh
  launch of a plain session gets a new UUID, and the launch command writes it
  to the session's thread marker as it runs
  (`thread_markers.record_shell`), so `resume_id_flag` has an id from the
  first crash on. The write happens at launch, not when the command is built:
  a relaunch clears the marker after building, and a resume chain's
  `|| fresh` fallback names an id that exists only if the fallback runs.
  Only flag characters are allowed (it sits unquoted on the line). Not used
  by the provisioned launcher, which resumes with `resume_flag`. If a person
  starts a new conversation inside the CLI (`/new`, `/clear`), the marker
  still names the first one.
- **`session_glob`** / **`session_id_pattern`** — for a CLI with no such flag
  that writes one file per session into a folder derived from the working
  directory. The glob must start with `~/`, `/` or `{cwd}` and has no `..`.
  `{cwd}` is the session's folder, `{cwd_dashed}` that folder with every `/`,
  `\` and `:` turned into `-`, and `{cwd_slug}` the same without its leading
  dashes; the folder's own glob characters match literally. While the session
  runs, `GenericProvider.record_thread` binds it ONCE per launch to the newest
  matching file written since the launch (5 s slack) whose id no other window
  has claimed. The id is the file name up to its first `.`, or group 1 of
  `session_id_pattern`. A store that is one database, or one flat folder
  with the working directory only inside each file, cannot be read this way.

### Red-zone guard (`red_zone_guard`, `tool_hook_events`)

(The guard covers both zone kinds — red "keep out" and green "only here".)

A **red zone** is a path glob the agent may read but must never create, modify,
delete or move (`backend/config/red_zones.py`). It is enforced by a per-tool
hook MindFlock installs into the same hooks config as the activity markers, on
the events named by `tool_hook_events` (event → phase, one of `pre` / `post` /
`fail`). The hook's whole body is `backend/providers/_tool_hook_src.py`, baked
into the `python3 -c` command as a literal so it stays stdlib-only and needs no
`backend` import at fire time. On a `pre` event it reads a **guard file** —
one per worktree root, keyed `sha1(realpath(root))`, resolved from
`MINDFLOCK_RED_ZONE_DIR` at fire time — and prints a PreToolUse `deny` for an
edit (or an MCP write / a Bash write it can spot) that lands in a zone; a Bash
`post`/`fail` stat-diff backstop catches shell edits the pre-heuristic misses.
Because Claude Code hot-reloads its hooks, a zone added mid-flight applies on
the very next tool call.

- `red_zone_guard` (bool, default `false`): whether MindFlock manages a **hard
  block** for this CLI. Only Claude sets it — its PreToolUse `deny` blocks even
  under `--dangerously-skip-permissions` and inside subagents, and MindFlock
  owns its `settings.local.json` (writing `disableAllHooks: false` so a
  project-level `true` cannot silently disarm the guard).
- `tool_hook_events` (table, `Event = "phase"`): which activity events also
  carry the guard. These events must also appear in `[[activity.events]]`.
  `pre-gate` is `pre` plus the
  [heavy-job gate](session-engine.md#heavy-job-gate): a Bash test run or
  build is answered with a rewritten command (`updatedInput`) that goes
  through `mindflock slot --pool heavy`, only when the payload's
  `permission_mode` asks nobody (`bypassPermissions`, or no mode sent); in a
  mode that asks, the command runs as written and is counted: heavy commands
  take turns only in sessions that don't ask for permission. Map PreToolUse
  to it only for a CLI whose PreToolUse hook takes a rewritten command
  (Claude does).

**Green zones ("only here").** The same hook enforces the inverse: while the
worktree has a green zone, an edit to anything outside every green zone (and
not a companion — lockfiles, snapshots, tests that import the scope, the
repo's derived outputs) is denied with a scope reason that tells the agent to
finish the in-scope work and list what else it needs. The guard file (`v: 2`)
keeps green in its own keys (`green_rules`, `companions`) — `rules`, `files`,
`dirs` and `sym` stay red-only — so a hook baked by an older build can never
read a green rule as red. Every hook branch is gated on "red OR green rules",
reads are never blocked, and a failed parse never denies for green. The Bash
backstop diffs `git --no-optional-locks status` before/after each command (see
[web-api.md](web-api.md#green-zones-only-here)) and its feedback never tells
the agent to revert a file that already had changes; a `git checkout -- p` /
`git restore p` / `rm p` of a path the session's own backstop just flagged as
an exact revert is let through.

**Subagents in the feed.** Claude fires the project's PreToolUse /
PostToolUse hooks for a subagent's tool calls too, with the parent's
`session_id` plus `agent_id` and `agent_type`; the hook records them on that
call's feed record as `agent` / `agent_type`. The parent's own `Agent` /
`Task` call records its `description` (≤ 120 chars) as `desc` and its
`subagent_type` as `atype` — never the prompt. The Map draws each `agent` as a
helper bird of its own, named after that call.

**Version stamp.** The hook tag is `# mindflock-activity tool-hook
v2.<rev> <hash8>` — the guard revision (`_tool_hook_src._MF_HOOK_REV`, bumped
whenever the guard's behaviour changes) and a hash of the embedded source.
`activity_markers.hooks_armed` accepts the CURRENT hash or a NEWER revision,
so a hooks file still carrying an older guard counts as not armed and the
reconcile loop reinstalls it (Claude hot-reloads the file), while two
MindFlock builds on one worktree (the uv-tool copy next to a dev server)
converge on the newer guard instead of rewriting the file every tick. Another
build's same-revision hook is healed only at the 30 s retry pace, and a
version swap is never reported as `session.red_zone_tampered` — only a
removed or disabled hook is. The `# mindflock-activity` substring keeps
uninstall recognising every version.

**"Detect-only"** means the CLI runs the hook (its feed records light up the
Code Map and register breaches) but nothing is *blocked*. Codex is detect-only:
it ships `tool_hook_events`, but `red_zone_guard = false`, because Codex
gates repo-local hooks behind a trust hash MindFlock does not manage, so the
deny is not guaranteed to fire. Every provider without a guard is detect-only by
default (`BaseProvider.red_zone_guard()` → `False`).

### Reasoning effort (`EffortSpec`, `providers/effort.py`)

Every modern coding CLI can be told to think harder, and no two spell it the
same way — `claude --effort xhigh`, `codex -c model_reasoning_effort=high`,
`agy --effort high` — while aider, goose, cline and opencode cannot do it at
all. So MindFlock offers **one neutral ladder** and each provider translates:

| Rung | `low` | `medium` | `high` | `xhigh` | `max` | `ultra` |
|---|---|---|---|---|---|---|
| claude | ✓ | ✓ | ✓ | ✓ | ✓ | `--effort ultracode` |
| codex | ✓ | ✓ | ✓ | ✓ | → `xhigh` | → `xhigh` |
| antigravity | ✓ | ✓ | ✓ | → `high` | → `high` | → `high` |
| grok | ✓ | ✓ | ✓ | ✓ | ✓ | → `max` |
| aider / goose / cline / opencode | — | — | — | — | — | — |

Two rules make this safe. A rung **above** a CLI's ceiling *clamps* to its top
rung instead of being forwarded: claude warns and silently runs at its default
for an unknown level, and codex forwards the string to the API, which rejects it
— so "as hard as this CLI goes" is the only useful reading. And `ultra` is
whatever that CLI calls its beyond-the-ladder mode, not a sixth rung: Claude Code
takes `ultracode` on the same `--effort` flag (xhigh effort plus standing
multi-agent orchestration — note it is *beside* `max`, not above it), so the top
rung asks for it by name and holds for the whole session. A CLI that recognises
such a mode only as a word in the prompt gets that **keyword** appended to the
seed prompt after a rule instead; it is one or the other, never both.

A CLI that cannot do it says so rather than pretending: the plan carries a note
("aider has no effort setting — started at its own default"), `/api/providers`
publishes each CLI's real rungs so the picker can disable the control, and
`codex`'s `minimal` is deliberately off the ladder (the API refuses it while
codex's default web_search tool is on).

Requests come from the per-item **Effort** picker on the rows of Incoming › Arrived; the
resolved flags become the session's launch args, so a relaunch or a
reboot-resume keeps the effort.

### Launch args vs. `skip_perms_flag`

`[launch] args` are **saved launch flags** — argv tokens appended to the base
executable every time this provider starts *or* resumes a session, shell-quoted
(`shlex.quote`) as they are interpolated into the tmux command, and validated on
load (a list of non-empty tokens; no newlines/NULs; ≤512 chars each) so a bad
persisted provider never reaches command construction. They are **provider-
specific** — the same list lives on one provider's config and never leaks onto
another CLI — and they **precede per-session flags** (see
[session-engine.md](session-engine.md)) in the final command. This differs from
`skip_perms_flag`, which is a *single* flag added **only when a session opts into
skipping permissions**; `args` are unconditional. There are two further layers of
launch flags — a global per-provider default map
(`coding_cli.default_launch_args`, see [configuration.md](configuration.md)) and
per-session flags — both threaded through to the same command builder.

Malformed files are skipped silently, so a bad provider can never break startup.
The bundled configs (`codex`, `antigravity`, `aider`, `opencode`, `cline`,
`goose`, `copilot` and the [newer ones](#more-agent-clis-bundled-as-data)) use
the same mechanism; their flags are verified against pinned CLI
versions noted in `config.py` (upstream CLIs change flags), and a user TOML with
the same name overrides the bundled config.

### MindFlock MCP attach (`mcp_launch_args`)

`BaseProvider.mcp_launch_args(spec)` returns the argv tokens that attach the
MindFlock MCP server to a launch. `spec` is a
`providers.mcp_attach.McpSpec`: interpreter, `-P -m backend.mcp`, the env with
the session's title, the server port and the scope. The default is `()`, no
auto-attach. These providers attach:

- **`claude`** writes a 0600 run file and returns
  `--mcp-config=<file>` and `--allowedTools=<the ten read, wait and report tools>`,
  both in the single-token form, since a spaced value would swallow the seed
  prompt.
- **`codex`** returns `-c mcp_servers.mindflock={…}`, one TOML inline table.
- **`copilot`** returns `--additional-mcp-config <json>` (the shape `copilot
  mcp add` writes, every MindFlock tool allowed) plus
  `--allow-all-mcp-server-instructions`. Copilot finds MCP tools through its
  own server-side tool search and keeps a non-allowlisted server's
  instructions out of the prompt; without MindFlock's instructions (its tool
  map) in the prompt the agent missed `start_flight`, `flight_status` and
  `list_sessions` in 3 of 5 runs, with them 0 of 4 (2026-11-03,
  [vision/copilot-only.md](vision/copilot-only.md)).
- A config-driven CLI attaches through its config's **`mcp_args`** templates
  (TOML `[launch] mcp_args`, the same placeholders as the peer `mcp_args`):
  **`goose`** gets `--with-extension "env K=V … <python> -P -m backend.mcp"`,
  one more stdio extension next to the user's own (`env(1)`, because goose
  filters `PYTHONPATH` out of an extension's env). No templates, no attach.

The launch sites prepend these tokens to the effective launch args. They
never go into `build_launch_command` or `write_launcher` themselves, so the
golden launcher scripts don't change. They are raw argv elements: every
launch path shell-quotes launch args itself. A provisioned launcher bakes them
in when it is written, so a relaunch from the web UI compares the baked tokens
with what `mcp_launch_args` returns now (`mcp_attach.launcher_attach_stale`)
and rewrites the launcher first when they differ. A TOML provider without
`mcp_args` is not attached; its users register `mindflock mcp` with that CLI by
hand. See [mcp.md](mcp.md#how-it-gets-attached).

Each launch site also records whether that launch carried the tokens
(`mcp_attach.note_launch`), which is the session row's `mcp_attached`.

**Shared MCP servers.** Claude's run file also carries the user's *shared*
servers (`ClaudeProvider.shared_mcp_entries`, implemented in
`providers/claude_mcp.py`). For each name in `general.mcp_shared_servers`,
it adds an http entry pointing at the one-per-machine bridge, which replaces
the user's same-named stdio entry for that launch. `BaseProvider.mcp_servers()`
lists a CLI's user-configured servers for the Settings section. Its default
is `[]`, meaning the CLI's servers can't be shared, and only Claude
implements it. The CLI-neutral parts (the setting, the bridge's lifetime, the
definitions it serves) live in `providers/mcp_share.py`. See
[mcp.md](mcp.md#shared-mcp-servers-one-copy-per-machine).

### Someone else's code (`tree_config`, `tree_config_off_args`)

Agent CLIs run what the folder they start in tells them to: hooks, MCP
servers, plugins, status lines, settings that name a command. When a session
works in a tree nobody here vouched for (a pull request whose author is not
you, marked by `setup_trust.mark_untrusted`; a renamed, copied, reopened or
woken session in the same folder; a child session, branch or Verify checkout
built on that commit before the base branch has it, also once rebased or amended —
`setup_trust.tree_untrusted`),
every launch asks `providers/tree_guard.py` first. It rides on
`mcp_attach.attach_args`, which every launch path calls (`attach_parts`
returns the guard's tokens and the MCP's apart):

- **The provider has a switch** (`tree_config_off_args(session_name)`): the
  launch carries it and nothing is asked. `prepare_tree_off(workdir,
  session_name)` first puts MindFlock's own settings where the switch still
  reads them, outside the tree; when that fails the launch is held. The
  launch line is then checked: `agent_limits.wrap_launch` asks
  `tree_guard.refusal`, and a line that doesn't carry every token of the
  switch (a launcher that couldn't be written, a bare program, a stale
  launcher) never runs. It prints why and waits, and the state becomes
  `failed`. The engine fails such a start with a plain sentence
  (`instance._refuse_unguarded`).
- **No switch, but the tree has none of the CLI's files** (`tree_config()`,
  matched whatever their case) and removed none, committed or not, between
  the merge base and the working tree. Files that are there count even when
  they are the base branch's: what they start may be changed code. The merge base is taken with
  a branch the person already has: the base branches Settings name for the
  repository (`repo_base.configured`) or `origin/HEAD`, never the session's
  own base. A child of a same-repository pull request has the pull request's
  head as its base, and `origin/<head>` holds the commits in question
  (`tree_guard.base_refs`). A link or submodule on the way to, or under,
  those paths always counts as changed. Its target can change without the
  path changing, and `ignore=all` hides a submodule from a plain diff.
  MindFlock's own hooks file there (`tree_own_files()`, Codex's
  `.codex/hooks.json`) is compared without MindFlock's entries. It starts as
  today.
- **Otherwise** it does not start by itself. The launch line waits on
  `<config>/tree_guard/<tmux name>` (`tree_guard.hold_prefix`, put in front
  by `agent_limits.wrap_launch`) behind one approval of kind `agent`
  (`setup_trust.gate`). The approval's text is the CLI plus an id of each
  of those files' content as the CLI would read it, and the whole folder's
  content, uncommitted changes included (`worktree_prepare.tree_id`). Approving starts it as usual, but
  only if the folder still reads as the text approved
  (`tree_guard.release`). Otherwise nothing starts and a new request shows
  the content as it is now. Declining leaves it unstarted until the content
  changes. When the folder's own question is open ("is the code in it
  yours?", raised for a lost record or the upgrade's mark) and nothing else
  marks the folder (`setup_trust.tree_untrusted(skip_upgrade=True)`), that
  question is the only card. The launch waits on it with no agent card
  beside it, and the held terminal names the question. Answering it decides
  the launch (`setup_trust.resume` and `decline_waiting` call
  `tree_guard.folder_answered`). Yes reads the folder again: the agent
  starts when nothing marks it any more, and otherwise the agent question
  comes up for what still marks it. No keeps it unstarted. A pull request
  someone else marked keeps its agent card as before.

A deleted session (Delete, not Close: `Instance.Kill` ends its tmux and
moves its worktree to the holding folder) frees its title (`setup_trust.session_gone`). A new session of that name is the
person's own, and only the commits stay marked, so a child or branch built
on them keeps the mark. Marking a title again (a force-pushed pull request)
keeps its earlier commits and folders. When no mark matches, a trust store
that can't be read, or was lost before the folder was made, counts as
"can't tell" (`setup_trust.marks_doubt`), so it fails closed. The release of
an approval and the request itself read one text
(`tree_guard.approval_text_now`): each listed file's content as it is on
disk, committed or not. MindFlock's own hooks file is left out while it
holds only MindFlock's entries. A marked session that launches on a commit
none of its marked commits is an ancestor of (its branch was reset or
force-pushed in the folder) marks that commit too, so a child made from the
folder keeps the mark.

Nothing in such a tree stands in for a file MindFlock runs:

- **The launcher is outside the tree.** `provisioned.write_launcher` puts the
  launcher, the seed prompt and the first-launch marker in
  `<config>/tree_guard/launch/<folder key>/` (`tree_guard.launch_home`).
  Callers find them with `provisioned.launcher_path`, `prompt_path` and
  `started_path`. A committed `.mindflock_started` doesn't turn the first
  launch into a resume, and a pull that brings a `.mindflock_launch.sh`
  changes nothing MindFlock runs. The person's own tree keeps all three in
  it, byte for byte as before.
- **A launcher inside the tree is refused.** `tree_guard.refusal` refuses any
  launch line that names a launcher in such a tree, in every state
  (`tree_guard.foreign_launcher`), and marks the state `failed`.
- **The switch is checked as shell, not text.** `tree_guard.carries` parses
  the line, and the launcher file it names, into simple commands. Every
  command that starts the CLI (the first launch, the resume, its retry, the
  fresh fallback, the crash loop) must hold each token as one of its own
  arguments. Tokens inside a quoted prompt, a comment or another command
  don't count.
- **No hooks through a link, none while held.** `install_activity_hooks`
  asks `tree_guard.may_write_hooks` first. No hooks file is written while
  the launch is held, declined or failed, or when a link is on the way
  (a `.codex` committed as a link took the write before). Approving
  (`tree_guard.release`) installs them.
- **Writes never follow a link.** MindFlock writes its own files in a tree
  with `session.scratch.write` (an atomic replace) or `scratch.open_append`
  (a link or non-file there is removed first, then it opens with
  `O_NOFOLLOW|O_APPEND|O_CREAT`; on Windows the opened file is checked
  against the name).

The folder-trust / new-MCP-server answerers (`agent_state._dismiss_trust_prompt`,
`tmux.check_and_handle_trust_prompt`) answer for such a session only when its
launch switched the tree's configuration off, found none, or was approved (`tree_guard.may_answer_trust`). Otherwise the question stays on
screen for you. The person's own work gets no tokens, no state file and the
same launch line, byte for byte.

| CLI | What it reads from the folder | What MindFlock does in such a tree | How we know |
|---|---|---|---|
| `claude` | `.claude/` settings (hooks, `statusLine`, `env`, `apiKeyHelper`, plugins), `.claude/settings.local.json` (committed, or arriving later by a pull), `.mcp.json`, project commands and skills | Starts with `--setting-sources=user` and `--settings=<config>/tree_guard/settings/<tmux name>.json`. MindFlock's hooks and status line live in that file (the install and the re-pin tick write it; the red-zone monitor reads it through `hooks_settings_path`). The tree's `.claude` is never read or written. | Run with the real 2.1.358, scratch home, mock API. Without the switch, the project hook, prompt hook, local hook, status line and `.mcp.json` server all ran, in `-p` too, where nothing is asked, and project commands and skills ran their `!` lines. With it, none of those ran, nor a local settings file written after the launch was prepared. The user's own MCP server, MindFlock's `--mcp-config` and MindFlock's hooks in the outside file still ran (`tests/integration/test_agent_tree_trust.py`). Subagent definitions from the tree were not tested. |
| `codex` | `.codex/` (config with MCP servers, hooks, rules), a `config.toml` in the folder; only for a folder whose trust is "trusted" | Compares, then waits. It has no switch: `-c projects."<dir>".trust_level="untrusted"` did NOT stop a trusted folder's MCP server (real 0.164), and its trust gate offers only "Trust and continue" or "Quit". | Real 0.164 for the above; the trust rules come from its docs. |
| `gemini`, `qwen` | `.gemini/` / `.qwen/` (MCP servers, hooks, tool commands), `.env` | Compares, then waits | Its docs; not run |
| `antigravity` | `.agent/`, `.agents/`, `.gemini/`, `.antigravity/` | Compares, then waits | Not verified |
| `opencode`, `kilo` | `opencode.json(c)`, `.opencode/` (plugins are code), `kilo.json(c)`, `.kilocode/`, `.kilo/` | Compares, then waits | Its docs; not run |
| `copilot` | `.github/copilot/`, `.github/hooks/`, `.github/mcp.json`, `.github/lsp.json`, `.github/agents/`, `.github/extensions/`, `.copilot/`, `.claude/` (it reads a repository's `.claude/settings.json`), `.mcp.json` | Compares, then waits | Its docs (read 2026-12-26); not run |
| `cursor` | `.cursor/` (MCP, hooks, CLI settings) | Compares, then waits | Its docs; not run |
| `aider` | `.aider.conf.yml` (`lint-cmd`, `test-cmd`, auto-run), model settings files, `.env` | Compares, then waits | Its docs; not run |
| `cline`, `goose`, `kiro`, `amp`, `auggie`, `crush`, `continue`, `droid`, `openclaude` | their own folder (`.clinerules`, `.goose/`, `.kiro/`, `.amp/`, `.augment/`, `crush.json`, `.continue/`, `.factory/` …) | Compares, then waits | From each CLI's docs; not run |
| every other CLI, and any TOML one | not known | Always waits for approval in such a tree | — |

The lists are data on `ProviderConfig.tree_config` (bundled CLIs only for
now; a TOML key would need the schema regenerated). Instruction files
(`CLAUDE.md`, `AGENTS.md`, rules text) are not listed. They are text, not
code, but they can steer the agent, which still asks before it runs a
command unless the session skips permissions.

Claude's one-shot (`oneshot_argv`) always passes `--setting-sources user`: a
question needs no project or local settings, and the Verify plan writer asks
it with the cwd in the session's tree.

Whatever MindFlock itself runs with an agent's cwd never imports the tree's
code. Every hook, status line and guard line runs `python3 -I -c`
(`activity_markers._python_hook`). Seen with the real 2.1.358: a plain `-c`
imported a `json.py` committed at the tree's root. The start check runs
`-P -m`, as the MCP server does. A hook line an older build wrote is still
recognised by its tag and replaced (guard revision 9). MindFlock's scratch
files in a tree (`.mindflock_launch.sh`, `.mindflock_prompt.md`,
`.mindflock_started` …) are never written through a link: a link or folder
a tree commits under one of those names is taken away first
(`backend/session/scratch.py`).

### Peer shared sessions (`sandbox_profile`, `peer_mcp_args`)

A CLI can run a peer shared session ([peer-link.md](peer-link.md)) when its
provider says what it needs inside the bubblewrap sandbox —
`sandbox_profile()` → `SandboxProfile` (binary, API hosts, config dir, login
files to copy, fixed env) — and how the peer-mode MCP attaches —
`peer_mcp_args(spec)` / `peer_mcp_env(spec)` with a `mcp_attach.PeerMcpSpec`
(command, args, the only env the server may get, a read-only run file
writer). `claude` and `codex` implement these in Python; the rest are data. A
TOML provider opts in with a `[peer]` table (the sandbox validates every value
again):

```toml
[peer]
egress = ["api.mycli.dev"]               # hosts it needs on 443
config_dir = ".mycli"                    # its config dir under ~
config_env = "MYCLI_HOME"                # …and the env var that moves it
seed_files = ["auth.json"]               # login files under that dir
seed_keep = { "auth.json" = ["api_key"] } # only these parts go in (never a token that renews)
login_fix = "Set MYCLI_API_KEY where MindFlock runs, then start the shared session again."
env = { MYCLI_NO_UPDATE = "1" }          # fixed env inside
tmpdir_env = ["MYCLI_TMPDIR"]            # vars pointed at the sandbox's temp dir
# How the MCP attaches — any of these; templates take {command},
# {command_json}, {args_json}, {argv_json}, {env_json}, {argv_shell},
# {env_shell}, {argv_env_shell}, {server}, {tools_csv}, {config_file}:
mcp_args = ["--mcp-config", "{config_file}"]
mcp_env = { MYCLI_MCP = "{env_json}" }
mcp_file = { name = "mycli-mcp.json", content = '{"servers":{"{server}":{"cmd":{argv_json},"env":{env_json}}}}' }
mcp_home_file = { path = ".mycli/mcp.json", content = "…" }   # only if it reads nothing else
```

Without `egress` and some way to attach, the CLI can't run a shared session
(refused before anything starts). A login file that holds a sign-in that
renews itself must have `seed_keep` rules: the sandbox writes only the parts
they name and refuses the launch, with `login_fix`, when no login is left
(see [peer-link.md](peer-link.md), "A login that renews itself is never
copied in"). `seed_expiry = ["auth.json", "expires"]` also refuses a kept
access token with under 10 minutes left. Prefer an attach that keeps other MCP
servers — the user's, or one planted in the shared folder — from loading.
`seed_keep`, `seed_expiry` and `login_fix` are new in 1.0.

### Reading a dialog (`parse_dialog`)

`BaseProvider.parse_dialog(screen_text)` turns the visible screen of an agent
blocked in `clarify` into data for the UI's answer buttons, or returns
`None`. The default is `None` (the UI shows the question line and a button
that opens the pane). The shared pieces and every layout live in
`providers/dialogs.py`:

- **`claude`** reads Claude Code's dialogs: a top rule, the heading (`Bash
  command`, `Edit file`, `Tool use` for an MCP tool, `Accessing workspace:`
  for the folder trust gate, plan approval), the command or path, the
  question and the `❯ 1.` options.
- **`claude`** also reads Claude Code's **question tool** (AskUserQuestion,
  2.1.311; see below) as a `kind: "select"` parse.
- **`codex`** reads the approval overlay (`Would you like to run the
  following command?` / `…make the following edits?`, an optional `Reason:`,
  the `$ command`) and the trust screen, with `› 1.` options. 0.164 draws an
  `Environment: local` line above the `Reason:`; it is skipped, so the
  reason stays the detail. Its folder-trust gate (`Do you trust the contents
  of this directory?`, or 0.164's `Trust this folder? Codex can read, edit,
  and run files here…` over `› 1. Trust and continue`) is in Codex's
  `trust_patterns` and is accepted with Enter on the trusting option
  (`accept_words` `trust`/`yes`, so a moved cursor is walked back first). A
  fresh worktree, which every session is, opens on that gate.

The other bundled CLIs are config providers: `GenericProvider.parse_dialog`
dispatches on `ProviderConfig.dialog_layout` (a key of `dialogs.LAYOUTS`),
set for each of them. Their menus are cursor-driven or answered by hotkey,
so every option carries **`keys`** — the tmux keys that pick it, computed
from where the selection is now — next to `key`, which stays a short label
for the button ("1", "Y", "y"):

- **`aider`** (0.86) reads `io.confirm_ask`: the screen's LAST line must be
  the prompt ending in `[Yes]:` / `[No]:` (an input line — a half-typed
  answer or an answered prompt is no parse). The prompt is glued back across
  the pane's edge (prompt_toolkit wraps it without a joinable break; a resize
  leaves a stale copy above it, which is skipped). Options from the
  `(Y)es/(N)o/(A)ll/(S)kip all/(D)on't ask again` string, each answered by
  its letter and Enter (`["y", "Enter"]`). Kinds: Yes `yes`, All `always`,
  No / Skip all `no` — and **Don't ask again is `no`**: aider returns False
  and stops asking (it is not a standing approval). For the questions that
  name a subject (Add URL / file to the chat, Create new file, Run shell
  command(s), Run pip install, Allow edits to file…) the line(s) above are
  the `command` (shell / pip) or the `detail` (URL, path).
- **`opencode`** (1.17) reads the permission prompt — `△ Permission
  required`, the tool line (`# Shell command`, `→ Edit notes/todo.md`) as
  `detail`, a `$ command`, then the `Allow once   Allow always   Reject`
  button row with its `⇆ select` hint — and the `△ Always allow` step that
  Allow always opens (`Confirm   Cancel`, the patterns as `command`). The
  selected button is drawn **by colour only**, so `/dialog` captures with
  `capture-pane -e` (see below) and the parser reads the highlighted button
  from the escapes; keys move from it with Left/Right then Enter, and
  Reject / Cancel is `["Escape"]` whatever is selected. Without colours (a
  plain capture) it assumes the first button, where opencode opens the
  prompt. The question tool (`1.` options with descriptions under them,
  `↑↓ select  enter submit  esc dismiss` as the last line) is answered by
  digit (`["2"]`); its `Type your own answer` option opens opencode's text
  box. Several questions or tick-all-that-apply questions are not parsed.
- **`cline`** (3.0) reads `Cline needs permission` / `Approve tool call?` /
  the tool / its JSON arguments / `[y] Approve   [n] Deny` (keys `["y"]`,
  `["n"]`; a `command(s)` argument of a command tool is the `command`, a
  `path` joins the tool in `detail`), and `Cline is asking a question` with
  its choices (`>` on the selected one): a digit picks (arrows + Enter while
  the cursor is on the free-text row, where a digit would be typed). The
  free-text row is not an option — any typed text lands in it, so a written
  answer is `/answer` `text` plus `["Enter"]`. Cline's status lines stay
  under the dialog; an input box (a rule, `❯`) under it means answered.
- **`goose`** (1.41) reads the tool confirmation: the tool call under a rule
  (`▸ shell` → `heading`, its `command:` argument → `command`, another
  argument such as `path …` → `detail`), `◆  Goose would like to call the
  above tool, do you allow?`, and the `●`/`○` radio list (exactly one `●`)
  closed by `└`. The selected choice's hint (`(Allow the tool call once)`)
  moves with the cursor and is cut from its label. Keys: Up/Down from the
  `●`, then Enter. Answered, the `◆` turns `◇` — no parse.
- **`antigravity`** (agy 1.0–1.4) reads a `> 1.` numbered list under one of
  its openers (`>` alone also starts agy's input line, so the opener is
  required): `Requesting permission for:` (the indented lines under it are
  the `command`, the next line with a `?` the question: 1.0's `Do you want
  to proceed?`, 1.4's `Run this command?`), `Question N/N: …`, `Do you trust
  the contents of this …?`, the signed-out `Select login method:` menu, and
  1.4's file-access prompt (`File access` heading; `Read:` and the path as
  the `command`; `Allow access to this file?`). agy 1.4 wraps a long option
  label back to **column 0**, so its parse reads a non-blank line between two
  options as the upper option's wrap (`option_block(flush_wraps=True)`); the
  arrow-keys hint (`↑/↓ Navigate`) counts as a footer. Keys: Up/Down from
  the cursor, then Enter. A `Question N/N:` with no choices drawn and agy's
  `esc Skip` hint under it is a free-text question: the parse has no
  options, and `/dialog` serves it **unparsed with that question**
  (`parsed: false`) — the UI offers a text field. The 1.0 goldens are
  reconstructed from the live-captured snippets in `config.py`; the
  `antigravity_command14_w80`, `antigravity_file_access14_w80` and
  `antigravity_signin_w100` screens are live captures. agy's footer keeps
  `esc to cancel` (a working pattern) under every menu, so each of these
  dialogs also has a waiting pattern; without one the session read
  *working* while agy waited for a person.

- **`copilot`** (GitHub Copilot CLI 1.0.105, live captures) reads two
  layouts. The **tool approval** is a rounded box: its title over a rule
  (`Run the requested shell command`, `Create file` → `heading`), the shell
  command in a box of its own (→ `command`) or a file's stat line
  (`notes.txt +2 -0` → `detail`) and diff, the question (`Do you want to run
  this command?` / `Do you want to create <path>?`, a path cut at the box's
  edge joined back whole), a `❯ 1.` numbered menu whose wrapped labels are
  indented under the number (not the label, so the shared option block can't
  read it), and the `↑/↓ to navigate · enter to select · esc to cancel`
  footer as the box's last line. `Yes, and don't ask again …` is `always`;
  `No, and tell Copilot what to do differently (Esc to stop)` is `no`, its
  hint cut. The same layout covers the folder-trust gate (`Do you trust the
  files in this folder?`). The **question form** (the ask-user tool):
  `Copilot needs information.`, the question, a field label (`Greeting:` →
  `detail`), unnumbered choices with `❯` on the selected one, and the
  `↑/↓ select · enter accept` footer; keys are Up/Down from the cursor then
  Enter, and its `Other (type your answer)` choice opens Copilot's text box.
  Neither dialog stays in the scrollback once answered. A session launches
  without `--yolo` unless skip-permissions is on, so these come up on every
  shell command and file write — before this layout they read **idle**
  (a seconds timer above the box kept the pane from ever being "stable", so
  the waiting patterns alone never fired) and an automated typer could have
  answered them.

A TOML provider whose CLI draws one of these layouts (a wrapper around
goose, a fork of opencode) sets `dialog_layout` under `[classify]`; an
unknown name is a load error (a red row), not a silently missing parser.
Without it a config provider keeps today's behaviour: no parser, no
per-probe capture, its `waiting_patterns` alone flag `clarify`.

A parse requires the marks of a live prompt at the bottom of the screen: for
Claude, Codex and agy a numbered option list, numbered from 1 without gaps,
with the CLI's selection cursor on one of its lines; for the others their
own equivalent (aider's `[Yes]:` input line, opencode's button row and
hint, Cline's `[y] Approve` row with only its status lines below, goose's
`◆` over a radio list). A numbered list the agent merely printed has none
of them, so it never parses. Under the list only blank lines, rules and
key hints may follow; a rule with a short name drawn on it counts as a rule
(Claude Code 2.1.358 draws its conversation's name there once it has named
one: `──── add-page-size-greet ─`, `claude_edit_named_2_1_358`). Nor do Claude Code's **own command menus**
(`/model`, `/effort`, `/config`, `/permissions`, `/usage`, the slash
autocomplete): the person opened them and nobody is asking anything, yet the
`/model` picker draws the same `❯ 2.` cursor list a dialog does. Their
footers and headings (`dialogs.CLAUDE_MENU_SIGNS`: *Enter to set as
default*, *s to use this session only*, *Tab to toggle*, *←/→ to switch*,
*Type to filter*, *r to retry*, *Select model*, a `❯ /command` row) veto
`parse_claude`, `dialog_on_screen` and — as a lookahead on the cursor
regex (`CLAUDE_MENU_VETO`) — the `waiting_patterns` clarify reading, pinned
by the `claude2_menu_*` captures. Options get a `kind`
from their label: `yes`, `always` ("don't ask again", "allow all edits
during this session", "auto-accept", a label starting "Always"), `no` or
`other` (aider's and opencode's buttons have fixed kinds, see above). Every
parser is pinned against golden screens in `tests/unit/data/dialogs/`,
which are checked against the same provider's `waiting_prompt_patterns` and
trust patterns so the fixtures can't drift from what the classifier knows
(the five config-provider layouts in `tests/unit/test_dialogs_cli.py`: each
fixture's first line is a `#!` header saying how it was captured — real
aider / opencode / Cline / goose screens, two widths each, the tool prompts
reached through a local mock model server; agy's reconstructed). The
`claude2_*` screens are real Claude Code 2.1.289 captures: the 2.x Bash
dialog puts the description under the heading and the command in a dashed
box (`command` is the command, the description goes to the question); an MCP
`Tool use` call leads its `command` with the argument that names the call,
chosen by name (`title`, then `session` / `to` / `target`, else the first
argument with a value — Claude lists arguments in the order the agent wrote
them); a background sub-agent's tab header ("· from the general-purpose agent
2 of 3") becomes `source`; a side panel to the right of the dialog is cut
away. A command (or an option's path) the box hard-wrapped mid-token at the
pane's edge is joined back without a space; the command's own line breaks (a
heredoc) stay. The dialog id is built per component — each paragraph above
the options, then each option as `key:label` — with all whitespace removed;
an option label, a collapsed tool description and anything cut short with
`…` contribute only their first 24 characters before the cut
(`dialogs.ID_PREFIX_CHARS`), so the same dialog keeps one id from 47 to 200
columns (`claude2_stop_session_w*`, `claude2_spawn_w*`, plus synthetic
re-wraps checked line for line against those captures). The 2-option variant
Claude draws at ≤ 80 columns has different keys, so a different id.

**Claude's question tool (`kind: "select"`).** AskUserQuestion draws, under
the dialog's top rule: a tab row (`←  ☐ Color  ☒ Toppings  ✔ Submit  →` —
☐ unanswered, ☒ answered, `✔ Submit` the review tab; a single question shows
just ` ☐ Framework`, no arrows, no review tab), the question, the numbered
choices — each label over its description, a `[ ]` / `[✔]` checkbox in front
in a multi-select, the free-text `Type something.` row last — then a rule,
`N. Chat about this` and the footer (`Enter to select · Tab/Arrow keys to
navigate · Esc to cancel`; `↑/↓ to navigate` for one question; `ctrl+g to
edit in Vim` while the text row holds the cursor). A multi-select draws its
own button row under its choices (`Next`, or `Submit` on the last question:
not a choice). The review tab shows `Review your answers`, `● question` /
`→ answer` pairs, `Ready to submit your answers?` and `1. Submit answers` /
`2. Cancel`. `dialogs._claude_ask` parses all of it before the generic path;
the parse adds `kind: "select"`, `multi`, `steps` (`[{label, done}]`, the
review tab `submit: true`), `step`, `review` (the pairs, review screen only),
`cursor` (the key under the cursor), `button` and `nav` (`{next: ["Right"],
prev: ["Left"], submit: ["Enter"]}`), and per option `desc` (`null` when it
repeats the label), `checked` (`null` without a checkbox), `keys` and a
`kind` of `other` / `text` / `chat` (review: `yes` / `no`). Rules worth
knowing:

- **The active tab is drawn by colour alone** (Claude's
  `backgroundColor: "permission"` pill): `step` comes from the background of
  the tab's glyph in the coloured capture `/dialog` takes. Without colours it
  is inferred: the review tab on the review screen; the last question when a
  multi-select's button says `Submit`; the only tab with a label drawn (the
  narrowest pane draws only the active one); the tab whose label words the
  question uses; the first unanswered one.
- **Label vs description**: both sit at the same column. A label line that
  ran to the pane's edge wrapped onto the next line; one that stopped short
  ended, and the rest is its description.
- **The text row**: `kind: "text"` by its `Type something` placeholder, or
  (once typed into — the typed text replaces the label) by being the last
  choice above the rule. While it holds the cursor a digit would be typed
  into it, so every other choice's `keys` lead with `Up`.
- **The id** hashes the question (the review's pairs on the review screen),
  then each choice as `key:label+description` (the 24-character prefix, as
  for every option) with checkbox and cursor gone — the text row by its key
  alone. The tab row is left out (its ticks change as questions are
  answered, its labels are cut with the width). So ticking boxes, moving the
  cursor, typing into the text row and resizing keep the id; another
  question or the review screen changes it.
- **Keys verified on 2.1.311**: a digit picks (single-select: picks and
  moves on / submits at once) or ticks (multi-select: the cursor stays);
  Up/Down move; Enter picks the cursor's row; Left/Right (and Tab) switch
  tabs; on the review screen `1`/Enter submits, `2` cancels; Esc cancels the
  whole tool. **Unverified**: whether Enter on a multi-select row ticks it
  (clients use the digits), and how the button row is reached by keys (use
  `nav.next` to the review tab instead). A multi-select's ids are remembered
  by `agent_io.current_dialog` so `/answer` does not count its digit ticks
  as settling (`agent_io._TOGGLE_IDS`).
- Answered, the tool's result (`● User answered Claude's questions:` over
  `· question → answer`) is transcript under nothing live: no parse.

The goldens are `claude2_ask_<state>_w100` — real 2.1.311 captures, `#!`
header naming the state and prompt — plus `_w80` / `_w60` re-wraps generated
by `tests/unit/test_dialog_ask.py::_rewrap` (which reproduces each w100
capture line for line at 100 columns).

**Claude Code 2.1.358 draws the question tool differently**, and
`_claude_ask` reads both. In place of the tab row, a head line: `Ask ·
Framework` for one question, `Ask  Color ✔   Toppings   Submit` for more (✔
after an answered question's header, two or more spaces between tabs, the
active tab in reverse video on the default colours: `step` comes from that).
The key hints sit right under the choices with no blank line, the free-text
row says `Type something else`, there is no `Chat about this`, a long list
marks its scroll with `↓` before the last choice drawn and a `+1 more
option` line, and the review lists `Header:  answer` lines (the header is the
pair's `question`; the parse says `Ready to submit your answers?`). Its
footer says `←/→ to switch`, as Claude's own menus do, so on such a screen
only this layout is read (`v3_only`). Keys checked on 2.1.358 through the
answer window: a digit picks or ticks, Next moves on, `1` on the review
submits. Goldens: `claude358_ask_<state>` (one question, the first of two,
the multi-select, the review). In a pane shorter than the dialog (a grid
tile 19 rows tall) the top rule scrolls off, so the head is the screen's
first line; the question then stands behind a bar (`│ What…`, which is how
that head is told from an `Ask ·` line in a reply), and the list ends in
`↑ 1 more line` or `↑ 4 more lines · +1 more option` (golden
`claude358_ask_short`). A question the parser misses on such a screen reads
as one of Claude's own menus: no card.

**The `/dialog` body.** `GET /api/instances/{title}/dialog` serves
`dialogs.describe()`: `id`, `parsed`, `question` (composed), `command`,
`options` as `{"key", "label", "kind"}` plus **`"keys": [...]`** when the
parser gave them, and `source` when set; a `kind: "select"` parse adds the
fields above (and its `question` is the question line, not composed with
the heading). The UI posts `opt.keys ?? [opt.key]`
to `/answer` with the `id` as `dialog_id`. `current_dialog` captures the pane
with `capture-pane -e -J`: every parser strips the escapes (`strip_ansi`;
Claude and Codex read a coloured capture exactly as a plain one), and
opencode needs them for its selection. `/answer`'s key allow-list
(`agent_io.ANSWER_KEYS`) adds `a`, `s`, `d` for aider's letters; `y`/`n`,
the digits, the arrows, Enter and Escape were already there.

Two capabilities sit on top of the parser:

- **`parses_dialogs()`** — True when the provider overrides `parse_dialog`
  (for a config provider: when it has a `dialog_layout`, or is a subclass
  with its own parser, like Codex).
  The activity layer then captures the screen once per probe and reads a
  parsed dialog as `clarify` **whatever the hook marker says** (Claude's
  background sub-agents rewrite it while one of them has a prompt up).
- **`dialog_on_screen(screen_text)`** — the evidence every automated typer
  (prompt queue, mailbox lane, `delivery: "now"`, `/send` with
  `dialog_safe`, the playbook render) checks right before typing: a parse, or
  the provider's waiting / trust phrases in the bottom 15 lines. Looser than
  the parse on purpose — a false positive only holds a message for a later
  pass, a miss types into the prompt and its Enter approves it.

Whether an agent CLI is **holding a pane** (the precondition for the mailbox
lane and `delivery: "now"` to type into it) is decided from the provider
registry too: a process in the pane's tree whose executable, or whose script
under `node`/`python`/a shell, is any provider's name, alias, `command` or
`binary_path`, or the session's own program. A custom TOML provider is
recognized without any extra configuration. The prompt queue uses a looser
test, since it types the user's own text: anything but a bare shell in the
foreground.

### Reading the prompt box (`input_prompt`)

`input_prompt` (under `[classify]`) is a regex. Set, the CLI's input box is
read as data (`dialogs.box_draft`): the line right under the LAST rule (a
`───` or `╌╌╌` line, maybe with a gauge after it) must start with that
regex, and whatever follows it that is not drawn dim is text a person typed
and did not send; a dim placeholder is not. That answer shows "Writing…" on the row and,
above all, lets a session move between devices by itself
(docs/placement.md): a CLI whose box can't be read moves only by hand, after
the person says Move anyway. Set it only from the real CLI's screens (the
bundled aider and goose values were captured live; see
`tests/unit/data/input_box`). Claude Code reads its own box in Python.

## The 1.0 features, evenly (`capabilities.py`)

MindFlock 1.0 promises one experience whatever agent CLI a session runs.
`backend/providers/capabilities.py` reads, for any provider, whether it has
each 1.0 feature — from the provider's own data and methods, never from its
name — and `capabilities.report(provider)` returns one row per feature:
`{feature, title, has, via, declared_lack, words}`. `words` is the plain
sentence to show in place of the control when the CLI lacks the feature
(the CLI's own `lack_words`, else the feature's template, with its label).

| Feature | Has it when |
|---|---|
| `launch` | `build_launch_command` returns a command |
| `resume` | a `resume_flag`, or a `resume_id_flag` whose id MindFlock learns (`session_id_flag`, `session_glob`, hooks, or a provider's own `record_thread`): an id flag alone resumes nothing |
| `seed` | the first message goes in as an argument (`prompt_arg`), or is typed once the CLI shows it is ready (`ready_pattern`, `input_prompt`); without either the queue types it after a quiet spell, blind |
| `activity` | its hooks report its state, or its screen shows both a live-turn line (`working_patterns`) and a paused-for-you sign (`waiting_patterns` or a dialog parser) — without the second, a permission prompt reads idle and a queued message is typed into it |
| `permission`, `question` | its dialog parser reads that kind into answer buttons (`dialogs.LAYOUT_KINDS`, each kind pinned by a golden screen) |
| `plan` | the parser reads plan approvals and `plan_supported()` |
| `wake` | `launcher_spec().resume_flag` (web/core/sleep.py vetoes sleep without it) |
| `usage` | it reports token use or live plan usage (`session_tokens`, `usage_live`, `account_usage`) |
| `mcp` | MindFlock's MCP server is attached to each launch (`mcp_launch_args`, `mcp_args`) |
| `model` | a session's chosen model reaches the launch (an account route, or `model_args`) |

**Has it, or says it lacks it.** Every bundled CLI lists the features it does
not have in its config, `lacks=(...)`, with optional `lack_words` sentences of
its own (`BaseProvider.LACKS` / `LACK_WORDS` for a Python provider). A custom
TOML provider says `[capabilities] lacks = ["plan", …]`, with optional
`[capabilities.words]` sentences.
`tests/unit/test_all_agents_even.py` runs over every bundled CLI and fails one
that neither has a feature nor declares the lack, and one that declares a lack
its data contradicts — so a newly added CLI cannot arrive half-wired. It also fails a card kind a parser claims with
no golden screen, a parsed option whose answer keys `/answer` refuses
(`agent_io.ANSWER_KEYS`), and a CLI whose activity is read from its screen
without captured lines in `tests/fixtures/providers/activity_panes.json` that
its patterns read right.

Where the bundled CLIs stand (2026-12-30):

| CLI | Start | Resume | First message | Working / idle / needs you | Permission cards | Question cards | Plan first | Sleep and wake | Usage | MindFlock tools | Model choice |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `claude` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| `codex` | yes | yes | yes | yes | yes | — | — | yes | yes | yes | yes |
| `antigravity` | yes | yes | yes | yes | yes | yes | — | yes | yes | — | — |
| `aider` | yes | yes | yes | yes | yes | — | — | yes | — | — | yes |
| `opencode` | yes | yes | yes | yes | yes | yes | — | yes | — | — | yes |
| `cline` | yes | — | yes | yes | yes | yes | — | — | — | — | yes |
| `goose` | yes | yes | yes | yes | yes | — | — | yes | — | yes | yes |
| `copilot` | yes | yes | yes | yes | yes | yes | — | yes | — | yes | yes |
| `gemini` | yes | yes | yes | yes | — | — | — | yes | — | — | yes |
| `cursor` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `kiro` | yes | yes | — | — | — | — | — | yes | — | — | yes |
| `grok` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `devin` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `droid` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `qoder` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `codebuddy` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `qwen` | yes | yes | yes | yes | — | — | — | yes | — | — | yes |
| `kimi` | yes | yes | — | — | — | — | — | yes | — | — | — |
| `minimax-code` | yes | yes | yes | — | — | — | — | yes | — | — | — |
| `openclaude` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `autohand` | yes | yes | — | — | — | — | — | yes | — | — | yes |
| `ante` | yes | — | — | — | — | — | — | — | — | — | yes |
| `mimo-code` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `pi` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `omp` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `prime-agent` | yes | — | yes | — | — | — | — | — | — | — | — |
| `qoder-cn` | yes | yes | yes | — | — | — | — | yes | — | — | — |
| `amp` | yes | — | — | — | — | — | — | — | — | — | — |
| `auggie` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `kilo` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `crush` | yes | yes | — | — | — | — | — | yes | — | — | — |
| `freebuff` | yes | yes | — | — | — | — | — | yes | — | — | — |
| `continue` | yes | yes | yes | — | — | — | — | yes | — | — | — |
| `mistral-vibe` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `rovo` | yes | yes | — | — | — | — | — | yes | — | — | — |
| `hermes` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `openclaw` | yes | — | yes | — | — | — | — | — | — | — | — |
| `muse` | yes | yes | — | — | — | — | — | yes | — | — | yes |
| `dsh` | yes | yes | yes | — | — | — | — | yes | — | — | — |
| `zcode` | yes | yes | — | — | — | — | — | yes | — | — | — |
| `jcode` | yes | — | — | — | — | — | — | — | — | — | yes |
| `reasonix` | yes | yes | — | — | — | — | — | yes | — | — | yes |
| `command-code` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `trae` | yes | yes | yes | — | — | — | — | yes | — | — | yes |
| `generic` | yes | yes | — | — | — | — | — | yes | — | — | — |
| **has it** | 45 | 39 | 32 | 10 | 8 | 5 | 1 | 39 | 3 | 4 | 31 |

The gap is the screen: 34 CLIs have no captured working / needs-you lines and
no dialog parser, so MindFlock cannot tell when they wait for a person and
shows no card for their prompts. Each needs a live capture (most need a
sign-in) before it gets patterns; until then each declares `activity`,
`permission` and `question` lacking and the UI says so. Plan first is
Claude's only (Codex, Gemini, Qwen and Copilot have plan modes MindFlock does
not read yet; Codex's plan approval reads as needs you). Usage is read for
Claude, Codex and Antigravity; MindFlock's tools attach to Claude, Codex,
Goose and Copilot.

## More agent CLIs (bundled as data)

Eleven more CLIs ship as `BUILTIN_CONFIGS` entries — no Python, the same
`ProviderConfig` a user TOML builds. The candidates and their flags came from a
read of a public agent catalog; every flag was then checked against the CLI
itself where it is installed on the dev machine (its `--help` only — no session
was started), or the vendor's official docs otherwise. The comment next to each
config says which. A flag only that catalog vouches for is marked so below.

What none of them has yet, except `gemini` and `qwen`: `[classify]` pane
patterns (trust, idle, working, waiting, `dialog_layout`). Those two carry
working and waiting patterns taken from the strings in their published
packages (gemini-cli 0.74.1, qwen-code 0.35.0; 2026-12-30), not from a live
screen, and no `dialog_layout`. For the rest, patterns must be captured from a
live session, so for now activity comes from pane movement, a dialog shows no
answer buttons, and no
trust gate is answered by keystroke (`trust_patterns` is empty on purpose;
where the CLI has a flag that skips its trust screen, its command carries it).
Resume by id (`resume_id_flag`) is used where the session's own id gets
recorded (see "Which agents resume by id" below); the others relaunch with the
bulk resume flag and a fresh fallback. The start prompt of `kiro`
and `kimi` is typed into the pane after start (the quiet-pane seeder: no
`ready_pattern` yet — neither input box has been captured, kimi is not
installed here and kiro needs a sign-in), the others take it on the command
line.

| Provider | Binary (also matches) | Start prompt | Skip permissions | Resume newest / by id | Model | Updater off | Verified how |
|---|---|---|---|---|---|---|---|
| `gemini` | `gemini --skip-trust` | `--prompt-interactive` | `--approval-mode yolo` | `--resume latest` / `--resume <id>` | `--model` | — | `--help` on this machine (0.62.0); `--resume <uuid>`, install, sign-in: official docs; `~/.gemini/oauth_creds.json` as sign-in evidence: from a public agent catalog only |
| `cursor` | `cursor-agent` | positional | `--force` | `resume` / `--resume <id>` | `--model` | — (this build rejects `--disable-auto-update`) | `--help` on this machine (2026.01.09); install: official docs (now the Grok Build installer) |
| `kiro` | `kiro-cli chat --tui` | typed in after start | `--trust-all-tools` | `--resume` / `--resume-id <id>` | `--model` | — | `--help` on this machine (2.4.2); install, login: official docs |
| `grok` | `grok` | positional after `--` | `--always-approve` | `--continue` / `--resume <id>` | `--model` | `GROK_DISABLE_AUTOUPDATER=1` | official docs; the seeded positional start and its `--`: from a public agent catalog only |
| `devin` | `devin` | positional after `--` | `--permission-mode bypass --respect-workspace-trust false` | `--continue` / `--resume <id>` | `--model` | — | official docs |
| `droid` | `droid` | positional | `--auto high` | `--resume` / `--resume <id>` | `--model` | `FACTORY_DROID_AUTO_UPDATE_ENABLED=false` | official docs; `--auto high` in the interactive REPL: from a public agent catalog only (the docs describe autonomy for `droid exec`) |
| `qoder` | `qoder` (`qodercli`) | `--prompt-interactive` | `--dangerously-skip-permissions` | `--continue` / `--resume <id>` | `-m` | — | official docs |
| `codebuddy` | `codebuddy` | positional | `--dangerously-skip-permissions` | `--continue` / `--resume <id>` | `--model` | — | official docs (Tencent Cloud's CodeBuddy CLI reference) |
| `qwen` | `qwen` | `--prompt-interactive` | `--approval-mode yolo` | `--continue` / `--resume <id>` | `--model` | — | official docs |
| `kimi` | `kimi` (`kimi-code`) | typed in after start | `--auto` (not `--yolo`, which still asks) | `--continue` / `--session <id>` | — | `KIMI_CODE_NO_AUTO_UPDATE=1` | official docs (the reference spells continue `-c`, its cheat sheet `-C`; the long `--continue` is used) |
| `minimax-code` | `mcode` (`minimax-code`) | positional after `--` | — (none documented) | `--continue` | — | — | official docs (README); the `--`: from a public agent catalog only |

### The rest of the catalog

The public agent catalog these came from has 47 entries. Every agent CLI in
it is now bundled: the eight original providers, the eleven above, and 25
more registered after `minimax-code`, so the "first installed agent" fallback
is unchanged. Two of its names are aliases rather than providers. One more
entry, `claude-agent-teams`, is a wrapper around `claude` (a fake tmux for
Claude's teammate panes), not an agent CLI, so it is left out of the table
below. MindFlock already runs Claude in a real tmux.

None of the 25 is installed on the dev machine, so nothing here was checked
with `--help` or a live session. "Docs" means the vendor's own documentation,
official repository or npm page, read in 2026-12. "From a public agent catalog
only" marks a value no vendor source confirmed. "Not in its docs" marks the
`--` put before a positional prompt where the vendor documents the positional
but not the separator. Every common parser (commander, yargs, clap, cobra,
argparse) reads `--` as end-of-options, and it keeps a task that starts with
`-` or with a subcommand's name from being read as a flag. Where a flag could
not be confirmed it was left out rather than guessed: a wrong flag makes a CLI
exit at launch, a missing one costs at most a prompt.

| Catalog name | Binary | In MindFlock | Verified how |
|---|---|---|---|
| `claude` | `claude` | yes (`claude`) | original provider |
| `codebuddy` | `codebuddy` | yes | see the table above |
| `openclaude` | `openclaude` | yes | docs (Twigpine/openclaude README and source); the `--`: not in its docs; `DISABLE_AUTOUPDATER`: its source |
| `codex` | `codex` | yes | original provider |
| `autohand` | `autohand` | yes | docs (docs.autohand.ai CLI reference) |
| `ante` | `ante` | yes | docs (docs.antigma.ai CLI reference) |
| `trae` | `traecli` | yes (`trae`) | docs (docs.trae.cn CLI parameters); the `--`: from a public agent catalog only |
| `opencode` | `opencode` | yes | original provider |
| `opencode2` | `opencode2` | alias of `opencode` | docs (opencode.ai v2 docs; npm `@opencode/cli` maps both names to one binary) |
| `mimo-code` | `mimo` | yes | docs (mimo.xiaomi.com CLI options, env vars) |
| `minimax-code` | `mcode` | yes | see the table above |
| `pi` | `pi` | yes | docs (docs.pi.dev CLI; the `--` is in its usage line) |
| `omp` | `omp` | yes | docs (can1357/oh-my-pi CLI reference); the `--`: not in its docs (pi's) |
| `prime-agent` | `prime-agent` | yes | docs (PrimeIntellect-ai/prime-agent README); the prompt after `--`: from a public agent catalog only |
| `qoder` | `qoder` (`qodercli`) | yes | see the table above |
| `qoder-cn` | `qoderclicn` | yes (own provider) | docs (help.aliyun.com Qoder CLI CN); `--prompt-interactive`: global Qoder docs and a public agent catalog, not the CN docs; alias `qodercn`: from a public agent catalog only |
| `gemini` | `gemini` | yes | see the table above |
| `antigravity` | `agy` | yes | original provider |
| `aider` | `aider` | yes | original provider |
| `goose` | `goose` | yes | original provider |
| `amp` | `amp` | yes | docs (ampcode.com/docs/cli) |
| `kilo` | `kilo` | yes | docs (kilo.ai CLI reference) |
| `kiro` | `kiro-cli` | yes | see the table above |
| `crush` | `crush` | yes | docs (charmbracelet/crush README, crush.charm.land CLI reference) |
| `aug` | `auggie` | yes (`auggie`) | docs (docs.augmentcode.com CLI reference); the `--`: not in its docs |
| `cline` | `cline` | yes | original provider |
| `freebuff` | `freebuff` | yes | docs (CodebuffAI/freebuff CLI source, npm README) |
| `codebuff` | `codebuff` | alias of `freebuff` | docs (npm README: Codebuff shut down on 2026-12-01; `codebuff` now offers Freebuff) |
| `command-code` | `command-code` | yes | docs (commandcode.ai CLI reference); the `--`: not in its docs |
| `continue` | `cn` | yes | docs (Continue CLI README, docs.continue.dev); the `--`: not in its docs |
| `cursor` | `cursor-agent` | yes | see the table above |
| `droid` | `droid` | yes | see the table above |
| `kimi` | `kimi` | yes | see the table above |
| `mistral-vibe` | `vibe` | yes | docs (docs.mistral.ai Vibe, mistralai/mistral-vibe README); the `--`: not in its docs |
| `qwen-code` | `qwen` | yes (`qwen`) | see the table above |
| `rovo` | `acli` | yes | docs (support.atlassian.com Rovo Dev CLI commands) |
| `hermes` | `hermes` | yes | docs (hermesagent.com CLI reference); no `--version` probe: from a public agent catalog only |
| `openclaw` | `openclaw` | yes | docs (docs.openclaw.ai `tui`) |
| `copilot` | `copilot` | yes | original provider |
| `grok` | `grok` | yes | see the table above |
| `muse` | `muse` | yes | docs (dev.meta.ai Muse Code configuration, permissions, changelog) |
| `dsh` | `dsh-tui` (+ `dsh`) | yes | docs (deepseek-ai/deepseek-harness CLI reference; the community ccch1mneyyy/dsh-TUI CLI docs); bare launch shows a session browser: from a public agent catalog only |
| `zcode` | `zcode` | yes | docs (zai-org/ZCode CLI usage docs) |
| `devin` | `devin` | yes | see the table above |
| `jcode` | `jcode` | yes | docs (jcode.sh, 1jehuang/jcode CLI args) |
| `reasonix` | `reasonix` | yes | docs (esengine/DeepSeek-Reasonix CLI docs; unmaintained since 2026-11-12) |

What each of the 25 sends:

| Provider | Launch | Start prompt | Skip permissions | Resume newest / by id | Model | Updater off |
|---|---|---|---|---|---|---|
| `openclaude` | `openclaude` | positional after `--` | `--dangerously-skip-permissions` | `--continue` / `--resume <id>` | `--model` | `DISABLE_AUTOUPDATER=1` |
| `autohand` | `autohand` | typed in after start | `--unrestricted` | `--continue` / `--resume <id>` | `--model` | `AUTOHAND_SKIP_UPDATE_CHECK=1` |
| `ante` | `ante` | typed in after start | `--yolo` | — / `--resume <id>` | `--model` | — |
| `mimo-code` | `mimo` | `--prompt=` | env `MIMOCODE_DANGEROUSLY_SKIP_PERMISSIONS=1` | `--continue` / `--session <id>` | `--model` | off by default |
| `pi` | `pi` | positional after `--` | — (no approval prompts) | `--continue` / `--session <id>` | `--model` | `PI_SKIP_VERSION_CHECK=1` |
| `omp` | `omp` | positional after `--` | `--yolo` | `--continue` / `--resume <id>` | `--model` | — |
| `prime-agent` | `prime-agent` | positional after `--` | — | — / `--resume <id>` | — | — |
| `qoder-cn` | `qoderclicn` | `--prompt-interactive` | `--dangerously-skip-permissions` | `-c` / `-r <id>` | — | — |
| `amp` | `amp` | typed in after start | — (its old flag is now the default) | — | — | `AMP_SKIP_UPDATE_CHECK=1` |
| `auggie` | `auggie` | positional after `--` | — (per-tool rules only) | `--continue` / — | `--model` | `AUGMENT_DISABLE_AUTO_UPDATE=1` |
| `kilo` | `kilo` | `--prompt=` | `--auto` | `--continue` / `--session <id>` | `--model` | — |
| `crush` | `crush` | typed in after start | `--yolo` | `--continue` / `--session <id>` | — | — |
| `freebuff` (also `codebuff`) | `freebuff` | typed in after start | — | `--continue` / `--continue <id>` | — | — |
| `continue` | `cn` | positional after `--` | `--auto` | `--resume` / — | — | — |
| `mistral-vibe` | `vibe` | positional after `--` | `--auto-approve` | `--continue` / `--resume <id>` | `--model` | — |
| `rovo` | `acli rovodev run` | typed in after start | `--yolo` | `--restore` / `--restore <id>` | — | — |
| `hermes` | `hermes --tui` (`hermes chat --tui` with a task) | `--query=` | `--yolo` | `--continue` / `--resume <id>` | `--model` | — |
| `openclaw` | `openclaw tui` | `--message=` | — | — | — | — |
| `muse` | `muse --trust-workspace` | typed in after start | `--yolo` | `--continue` / — | `--model` | — |
| `dsh` | `dsh-tui .` | positional after `--` | env `DSH_PERMISSION_MODE=danger-full-access` | `--continue` / `--resume <id>` | — | — |
| `zcode` | `zcode` | typed in after start | `--mode yolo` | `--continue` / `--resume <id>` | — | — |
| `jcode` | `jcode --no-update` (own `JCODE_RUNTIME_DIR` per session) | typed in after start | — | — / `--resume <id>` | `--model` | `--no-update` |
| `reasonix` | `reasonix` | typed in after start | `--yolo` | `--continue` / `--resume <id>` | `--model` | — |
| `command-code` | `command-code --trust` | positional after `--` | `--yolo` | `--continue` / `--resume <id>` | `--model` | `COMMANDCODE_SKIP_UPDATES=1` |
| `trae` | `traecli` | positional after `--` | `--yolo` | `--resume` / `--resume=<id>` | `--model` | — |

Several flags differ from the catalog because the vendor docs say otherwise.
`mistral-vibe` uses `--auto-approve`, not `--agent auto-approve`. `continue`
uses `--auto`, not `--allow "*"`. `amp` gets no skip flag because the docs call
`--dangerously-allow-all` a former flag. `auggie`, `kilo`, `mistral-vibe` and
`dsh-tui` take the first prompt at start where the catalog types it in. The
`qoder-cn` continue flag is `-c`. For `trae`, `-c` is `--config`, so `--resume`
is used.

### Which agents resume by id

After a crash, a relaunch resumes the window's own conversation
(`resume_id_flag`) only when its id was recorded. Read from each CLI's source
or published bundle, or its docs, in 2026-12:

- **Named by MindFlock at launch** (`session_id_flag = "--session-id {id}"`):
  gemini, qwen, grok, openclaude, qoder, qoder-cn (each starts a NEW session
  under the id and refuses one in use), pi, omp, codebuddy (open the id, or
  create a session under it). gemini's and qwen's flags are in their `--help`
  and source, not on their docs sites; qoder's docs call it a resume flag,
  but its 1.1.109 bundle starts a new session.
- **Read back from the session files** (`session_glob`): reasonix
  (`~/.reasonix/projects/<folder>/sessions/<id>.jsonl`) and auggie
  (`~/.augment/sessions-v2/--<folder>--/<id>.jsonl`, from its 1.2.3 bundle;
  resumed with `--session <id>`).
- **No mechanism the schema can use** (bulk `--continue` resume): opencode
  (`-s` creates a missing id only in v2, and only a `ses…` id; 1.17.15 here
  continues only), kilo, mimo-code, crush, cursor, kiro, devin, droid,
  kimi, autohand, ante, prime-agent, freebuff, mistral-vibe, rovo, hermes,
  dsh, zcode, jcode, command-code, trae, muse. Their ids live in a SQLite
  store (opencode, kilo, mimo-code, crush, kiro, devin, hermes, zcode), in a
  flat folder or one keyed only inside the file (prime-agent, jcode,
  autohand, ante, mistral-vibe, muse, rovo), in a bucket shared by
  checkouts (kimi: every worktree files under the main checkout; freebuff:
  by folder basename, and an unknown id silently opens the newest chat), or
  only on screen at exit, in hook payloads and in the agent's own shell env.
  copilot was not checked.

What the data schema cannot say yet, per agent:

- `prime-agent` and the others in "No mechanism" above: resume by id needs
  the id read off the exit banner or a hook, which the schema has no key for.
- `dsh`: it ships two binaries (`dsh-tui` and the `dsh` engine). The doctor
  checks `dsh-tui` only, and the install hint installs both packages.
- `zcode`, `dsh`: their banners keep animating. The typed-in seeder waits for a
  quiet pane, so zcode's task goes in at the 60 s cap until a `ready_pattern`
  is captured from a live session. dsh-tui takes its prompt as an argument, so
  this does not apply to it.
- `openclaw`: its `tui` needs the OpenClaw Gateway running
  (`openclaw onboard --install-daemon`). MindFlock does not start it.
- `rovo`, `zcode`: no install hint. acli installs through apt/yum (sudo) or a
  binary download; ZCode installs with its desktop app or a release package.
- `muse`: a resume-by-id form is documented only as the `muse resume <id>`
  subcommand, so no `resume_id_flag`.
- All 25: no `[classify]` patterns (trust, idle, working, waiting, dialog
  layout) and no `ready_pattern`. These need captures from live sessions.

Two vendor notes from the docs (2026-12): Cursor CLI is now Grok Build
(cursor.com's CLI docs redirect to docs.grok.com; its installer creates
`cursor-agent` and keeps `-f` and `resume` as aliases), and Gemini CLI's
personal Google tiers moved to Antigravity CLI on 2026-06-18 — it now serves
Code Assist Standard/Enterprise and paid API / Vertex keys.

A user TOML named like one of these (a custom `gemini.toml` written before
gemini was bundled) still overrides the bundled config. Settings → Agents → Installed agents lists it as the user's own (`source: "user"`, `overrides_builtin:
true` on `GET /api/providers/manage`): it can be edited there, and deleting it
brings the bundled config back. A bundled name with no user file stays
read-only.

Each one has a product name ("Gemini CLI", "Grok Build", "MiniMax Code"…) in
the four maps that carry them — `connections.AGENT_NAMES`,
`red_zone_monitor._CLI_LABELS`, `init_wizard._AGENT_NAMES` and the web UI's
`lib/agentNames.ts`; `tests/unit/test_agent_product_names.py` fails when a
bundled provider has none or the maps disagree.

## Connection: install detection and sign-in

**GitHub Copilot's sign-in** is read from the account `copilot login`
records — `loggedInUsers` / `lastLoggedInUser` in `$COPILOT_HOME/config.json`
(default `~/.copilot`; the token itself is in the system keychain, or under
`authTokens` there when there is none) — or a token in
`COPILOT_GITHUB_TOKEN` / `GH_TOKEN` / `GITHUB_TOKEN`
(`CopilotProvider.auth_evidence`). Not the file's existence: Copilot writes
`config.json` (`{"firstLaunchAt": …}`) on its very first run, signed in or
not. Sign in runs `copilot login` in the in-app terminal (its browser flow
with a loopback callback on this computer; a keychain-less Linux asks to
store the token in plain text).

Settings → **Agents → Installed agents** (key `providers`) shows one row per registered
provider (built-in and custom), from `GET /api/providers/status`: its **agent
card** — the same card Connections, Settings → Agents and the Setup checklist
show (`GET /api/connections`'s agent row): installed or not, whether it looks
**signed in** (the provider's own `auth_evidence`; *no sign-in needed* for a
CLI that declares no login step, *can't check* for one that keeps its token
where MindFlock never looks), and ONE next action — **Install** → **Sign in**
(the CLI's login in an in-app terminal) → **Test** — then where it runs from,
and a **Binary path** field for EVERY provider — built-ins included — that
writes this computer's `coding_cli.binary_paths[name]` (cleared when emptied;
`PUT /api/providers/{name}/binary-path`). That field is kept per computer and never
synced (`settings_sync.LOCAL`): a path is about this computer, and it is how a
claude or codex off PATH gets fixed without an env var or a hand edit of
settings.json (`MINDFLOCK_PROVIDER_BIN_<NAME>` still wins; the row says so).
A custom TOML that failed to parse or validate is a red row naming the file
and the error (`errors` on the status API, also logged at load time) instead
of a provider that silently isn't there. MindFlock never stores credentials.
It does read Claude Code's *existing* OAuth token read-only, solely to display
live plan usage (see **Live usage & limit state** below). Install detection is
the same `shutil.which` / explicit-path check the backend uses to gate the
default provider (below). Settings → **Agents**' default picker lists every
provider too (product names), with the absent ones disabled and saying why;
right under it **Not installed — how to install** (*Set up another agent*
once everything is installed) unfolds a picker that shows any other agent's
card, then the default's own agent card. A card's **Test** is
`POST /api/connections/test/agent {provider}`, which answers in words (*Signed
in as you@example.com*) rather than with the file the login was found in.

`BaseProvider.install_hint()` backs the install command the doctor RUNS (in the
one-shot install script and `doctor --fix`), best-effort and wrapped so one
provider can never break the list: a command that installs this CLI, or `""` to
fall back to a platform package-manager hint keyed on the program name. Each
built-in uses its vendor's own installer, never `pip` or `sudo npm`:

| CLI | install_hint |
|---|---|
| claude | `curl -fsSL https://claude.ai/install.sh \| bash` — always, even with npm on PATH (npm meant EACCES with a distro Node, and no auto-update) |
| codex | `curl -fsSL https://chatgpt.com/codex/install.sh \| CODEX_NON_INTERACTIVE=1 sh` |
| aider | `curl -LsSf https://aider.chat/install.sh \| sh` (brings its own uv; no PEP 668 failure) |
| opencode | `curl -fsSL https://opencode.ai/install \| bash` (lands in `~/.opencode/bin`) |
| goose | `curl -fsSL …/block/goose/releases/download/stable/download_cli.sh \| CONFIGURE=false bash` |
| cline | `npm install -g --prefix ~/.local cline` — npm is Cline's only channel; the doctor adds Node.js to the install plan first when npm is missing (`check_node`; a Windows npm under `/mnt/` on WSL doesn't count) |
| antigravity | none — `agy` ships with the Antigravity app |
| gemini | `npm install -g --prefix ~/.local @google/gemini-cli` |
| cursor, grok | `curl -fsSL https://x.ai/cli/unified/install.sh \| bash` (Cursor CLI is now Grok Build; its installer also creates `cursor-agent`) |
| kiro | `curl -fsSL https://cli.kiro.dev/install \| bash` |
| devin | `curl -fsSL https://cli.devin.ai/install.sh \| bash` |
| droid | `curl -fsSL https://app.factory.ai/cli \| bash` (documented with `sh`; bash runs it the same) |
| qoder | `curl -fsSL https://qoder.com/install \| bash` |
| codebuddy | `npm install -g --prefix ~/.local @tencent-ai/codebuddy-code` |
| qwen | `npm install -g --prefix ~/.local @qwen-code/qwen-code` (Node 22+) |
| kimi | `curl -fsSL https://code.kimi.com/kimi-code/install.sh \| bash` |
| minimax-code | `curl -fsSL https://filecdn.minimax.chat/public/install.sh \| bash` |

A bash script is piped to `bash`, never `sh`: `/bin/sh` is dash on Debian,
Ubuntu and WSL, and dies parsing one. `tests/unit/test_install_hints.py` lints
every provider's hint for these rules (no pip, no sudo, the right shell per
installer, npm only into a user prefix with the Node check).
`GenericProvider` reads the hint straight from the TOML's `[connect]` table.

`BaseProvider.version_args()` (default `()` — never run with a guessed flag)
names the arguments that print the CLI's version; the doctor shows the answer
next to the path. Every built-in but antigravity declares `--version`; a custom
TOML opts in with `[connect] version_args = ["--version"]`.

**Sign-in.** `login_command()` (the command a login terminal runs; default: the
bare program) and `auth_evidence()` (a human string when the CLI *looks* logged
in, else `""`, reported as "login status unknown" rather than "logged out" so a
version-fragile credential probe never false-negatives) feed the doctor's
`agent-auth` row and the Providers screen's sign-in chip. When no login was
found and the provider declares a login flow, every agent card (Setup's *Sign
in to your agent* step, Connections, Agents, Custom agents) and the doctor row
offer **Sign in**, which opens `WS /api/providers/{name}/login-terminal`
(`web/core/provider_login.py` — tmux, or a plain PTY when tmux is missing) in
a window; closing it calls `POST …/login-close` and re-runs whatever reported
the missing login. Settings → Accounts & limits has the same button per `account`
profile, with `?profile=<id>` so the login lands in that account's own config
dir (see [accounts.md](accounts.md)). This reverses an earlier decision to
leave sign-in to each CLI's first session: sign-in was the last onboarding
step that still needed a terminal. The doctor probes the default provider AND
every provider some setting points at — the Assistant's, the ticket pipeline's
default and each ticket source's agent, PR review's and issue handling's, and
the per-repo overrides — one `agent-auth-<name>` row each
(`doctor.referenced_agents()`), so a codex-reviewed repo on a claude-default
computer learns codex is logged out before its first dead review session.
`doctor --fix` runs each row's login in turn, and for a bare program
(`claude`) first says how to get back (`/exit`). The `[connect]` table's
`auth_files`, `auth_env`, and `login_command` keys configure these for a
custom provider.

Custom providers configure the install hint (and the other connect fields) with
an optional `[connect]` table in their TOML (all keys optional):

```toml
[connect]
install_hint = "curl -fsSL https://example.com/install.sh | bash"  # "" -> platform package hint
version_args = ["--version"]          # the doctor shows the version ("" = no probe)
auth_files = ["~/.codex/auth.json"]   # first existing file = "looks logged in"
auth_env = ["OPENAI_API_KEY"]         # or a set API-key env var
login_command = "codex login"         # "" -> run the CLI bare
```

## Pricing (`pricing.py`)

Model prices for the UI's cost estimates, sourced from the AI Pricing Guru feed
(`https://www.aipricing.guru/api/pricing.json`, ~120 models). Degradation chain:
live feed (4 s timeout, 24 h TTL) → last-good disk cache
(`~/.mindflock-assistant/pricing.json`) → a built-in Claude fallback table →
Sonnet-class default. Cache-write price is derived as 1.25× input (the feed
doesn't carry it). Model names are normalized (case/punctuation-insensitive
longest-prefix match) so dated ids like `claude-opus-4-8-20260101` resolve.
API: `price_per_token(model)`, `context_window(model)`, `estimate_cost(tok, model)`.
**Estimates only — never billing.** Nothing in this module raises.

## Usage history (`usage_history.py`)

Which agents get a tab in the overall usage panel: those whose provider opts in
(`usage_panel_visible`: the bundled claude/codex/antigravity/aider, or a TOML's
`[usage] visible = true`) **and** that this computer has: the default agent, a
CLI that is installed, or one with usage on record. On a Codex-only computer
there is no zero "Claude" tab, which as a windowed plan would also have turned
the whole panel's wording to plan mode.

Rolling day/week/month/year token+cost totals across **all** Claude Code sessions
(powers `GET /api/usage` and the sidebar readout). One pass over every transcript
under `~/.claude*/projects/` (plus `$CLAUDE_CONFIG_DIR` — wrappers/alternate
installs may use separate config roots), **recursively**: Agent-tool subagents
write their own transcripts under `<project>/<conversation>/subagents/`, and on
busy machines they are most of the spend. Claude Code writes one API response as
several lines (one per content block, each repeating `message.usage`), and a
resumed/forked conversation copies earlier lines into a new file, so turns are
**deduplicated by `(message.id, requestId)`** across every file (each token
count is the most any copy reports — the final block's output — and the turn
keeps its first copy's timestamp, so it never shrinks or moves to another day as
more of its lines arrive: the ledger would otherwise keep the stale day total)
before they are summed and priced per-turn by their own model. Parsed files are memoized on (mtime, size, inode) with the byte
offset read to, so the 60 s refresh never re-reads an unchanged file and reads a
grown one (transcripts are append-only) only from where it stopped; a line still
being written is read again once complete. The memo is saved beside the ledger
(`usage-parse-cache.json`, at most every 5 min — `_MEMO_SAVE_EVERY`; a corrupt
file or another `MEMO_VERSION` is ignored and rebuilt) so a restarted server reads
only what changed meanwhile: measured 2026-11-04 on 3.5k transcripts (6.2 GB),
41 s and 6.2 GB read per boot before, 1.2 s and 18 MB after. A turn without a
message id is keyed by a stable line hash (it outlives the process now).

Per-day totals are folded into a durable ledger
(`~/.mindflock-assistant/usage-history.json`, `"version": 2`, atomic writes) so
totals survive Claude pruning old transcripts. A ledger day never shrinks:
it keeps whichever of (scanned, ledgered) costs more, and every window is
back-filled with `ledger − scanned` for each day it covers (per account too).
A version-1 ledger (summed duplicate lines, missed subagents) is migrated once:
days the scan still covers are recomputed, older ones are kept as estimates and
listed in `approx_days`; the original is backed up as `usage-history.v1.json`.
`GET /api/usage` then reports `year_estimated_before` (and
`providers[].estimated_before`) and the Usage popover notes it under the year.
The ledger self-prunes days older than the longest rolling window (plus 5 days'
slack). Degrades to zeros on any error.

Per-session figures (the pane popup and `tokens_*` fields on
`GET /api/instances`) come from the provider's `session_tokens(workdir, since,
until, shared_cwd, threads=, other_threads=)`: for Claude, the conversations in
the workspace's project directory, each together with its subagent
transcripts, deduplicated the same way and priced per turn (`cost`). Which
conversations are the session's: the ones its window recorded in its thread
history (`<session>.threads`, written by the activity hook and
`thread_markers.record`), never one a sibling window on the same cwd recorded,
and — for unrecorded conversations only — the old birth-time heuristic.

## Live usage & limit state

Two provider methods drive the usage-limit hold on the prompt queue (see
[web-api.md](web-api.md) and [web-ui.md](web-ui.md)):

- `usage_live()` returns the current usage-meter reading (for Claude, the same
  OAuth endpoint as the CLI's `/usage` screen) as a dict with `percent_used`
  and an `end` reset epoch, optionally nested `weekly`. A window whose
  `percent_used` reads spent but whose `end` (its `resets_at`) is null, absent,
  or already in the past is treated as a **hold-worthy exhausted** state, not an
  open window — the queue holds on a bounded fallback rather than firing a
  prompt into a still-closed window. A window that reads open, or an
  unavailable reading (`None`), leaves the queue free to send.
- `percent_used`/`end` are the **headline** window and `window_kind`
  (`"session"` | `"weekly"`) says which: a plan with no 5-hour window
  (weekly-only) reports `window_kind: "weekly"` and `session: null`, so its
  weekly cap is the limit the hold waits on — never a 5-hour reset. Claude's
  normalized reading is `{window_kind, percent_used, end, session, weekly,
  weekly_opus?, extra?}`; both endpoint shapes are read (`five_hour` +
  `limits[]` group `"weekly"`, or `seven_day` / `seven_day_opus`).
- `usage_live_display()` is the reading for the cost panel: by default the same
  as `usage_live()`. Claude's may be older (up to 6 h, through a 429 backoff)
  and then carries `stale: true`, `fetched_at` and `backoff_until`; the
  decision-side `usage_live()` never returns one older than 10 minutes.
- `usage_plan_shape()` is the plan's remembered shape from the last good
  reading — `{session: bool, weekly_end}` or `None` — so the fallback estimate
  on a weekly-only plan models the WEEK (last reset rolled forward, the rolling
  week's cost) instead of chaining 5-hour windows from the first message.
- `usage_limit_state(pane_text, now)` parses the CLI's on-pane limit banner
  (`{limited, reset_at, credits}`). The hold logic consults the live meter even
  when this reports no banner, so a rebooted session with a fresh idle prompt is
  still held when its meter shows a window genuinely spent.
- `usage_credits_patterns()` names the CLI's "the plan window is spent, now
  billing paid credits" notice — Claude Code's **"Now using usage credits"** /
  **"You're now using extra usage"** (TOML: `[usage] credits_patterns`; default
  `usage_limits.CREDITS_OPEN_PATTERNS`). That notice is **not a limit**: the
  agent can still work. The **newest notice on the pane decides**, because a
  terminal keeps old lines: a "You've hit your limit · resets 3pm" banner with
  "Now using usage credits" printed after it (or later on the same line) reads
  `{limited: false, credits: true}` — the activity is not `limit`, the queue's
  hold is cleared (the meter is not asked: it reads the spent plan window), and
  a held task is typed in. Credits that are themselves spent ("You've hit your
  extra usage limit", "Out of usage credits") are a limit again, and so is a
  limit banner printed after the credits notice. "Approaching usage limit" /
  "You've used 92% of your weekly limit" never were limits. The activity
  classifier (`usage_limits.is_limit_screen`) applies the same rule.
- When the activity reads `limit` but the window turns out to be open (the
  credits notice, the meter showing headroom, the reset passed), the queue
  sends Esc and the next item at once — also with "Wait out usage limits"
  off, which only decides what happens while a limit really holds (the queue
  stops for a manual resume).

### One Claude reading per machine

Anthropic's usage endpoint rate-limits per **account**, and every MindFlock
process on a machine (the server, a dev server, the ticket pipeline child)
used to poll it on its own clock — enough to keep it answering 429. The
reading now lives in one file, `<run dir>/claude_usage.json` (`$MINDFLOCK_RUN_DIR`,
else `~/.mindflock/run`), written atomically and read first by every process:

- it is fetched at most once a minute machine-wide, by whichever process finds
  it stale, under a non-blocking `flock` on `claude_usage.json.lock` (the others
  serve what the file holds);
- a 429 or 5xx backs off 2 → 4 → 8 → 15 min (±20 % jitter; a `Retry-After` > 0
  wins), recorded as `backoff_until` in the file so every process honours it;
- meanwhile the last good reading keeps being served, marked `stale` with its
  `fetched_at` (the sidebar says "as of 12 min ago"); the transcript estimate
  takes over only when there has never been a good reading or it is over 6 h old;
- the file also remembers the plan's shape (`plan.session_seen_at`,
  `plan.weekly_end`) for `usage_plan_shape()`. It never holds the token.

The first good reading per process logs the payload's keys and which windows
are null at debug level (`backend.providers.claude_usage_api`).

### Claude's own reports: `StopFailure` and the statusline feed

`providers/claude_signals.py` reads two things Claude Code says about itself,
installed on the same re-pin as the activity hooks, into the same worktree
`.claude/settings.local.json` (never `~/.claude/settings.json`). Both are
optional and fall back to the screen banner and the OAuth endpoint above.
Checked against the Claude Code hooks, statusline and settings docs and the
installed 2.1.341 binary (2026-12-09).

- **`StopFailure` hook.** Claude fires it *instead of* `Stop` when a turn ends
  on an API error, with `error` = `rate_limit`, `authentication_failed`,
  `oauth_org_not_allowed`, `account_on_hold`, `billing_error`,
  `invalid_request`, `model_not_found`, `server_error`, `max_output_tokens`,
  `cloud_credential_error` or `unknown`. Before this hook such a turn left the
  activity marker on `working` until it aged out. The hook (tag
  `# mindflock-activity signal`, so uninstall strips it) writes
  `<marker dir>/<session>.stopfail.json` = `{ts, error, details, message,
  session_id, profile}` and an `idle` marker. `turn_failure(session)` maps it
  to `limit` (`rate_limit`), `auth` (signed out: `authentication_failed`,
  `oauth_org_not_allowed`, `cloud_credential_error`), `billing` (`billing_error`,
  `account_on_hold`) or `error`, and only while it is still the newest event
  (any later hook writes a newer marker). `ClaudeProvider.usage_limit_state(text,
  now, session_name=…)` answers a current `rate_limit` first (`source:
  "stopfailure"`; reset from the error text, else the session's statusline
  window at 100 %, else the caller's bounded fallback) and the banner match
  otherwise. `BaseProvider` has the same `session_name` argument (ignored)
  and a `turn_failure()` that returns None.

  Who reads it: the activity probe (`agent_state._idle_or_limit`) calls
  `provider.turn_failure(name, since=<tmux session_created>)` before it
  captures the pane. A current `limit` reads `limit` with no capture, and
  any other answer falls through to the banner check. The queue drain
  (`queue_driver._refresh_limit_state`) passes `session_name`. So the hold
  starts even when the banner has already left the pane, and the next prompt
  the queue sends clears it. `agent_state.turn_failure_row(inst, activity)`
  is the row's `turn_failure` = `{kind, error, ts, message}` behind an idle or
  limit reading. The row does not carry it yet: that needs one line in
  `server.py`'s row builder. Once it does, an `auth` failure is the existing
  signed-out block (`lib/sessionState.ts` `agentBlocked`: **Not signed in**,
  the Sign in chip, in the bell). It holds without the Setup login probe and
  for a session on an account profile too. Its `reported` field names the
  error, and the hint says to run `/login`. `billing` and `error` change no
  state.

  `mindflock uninstall` strips the statusLine before the hooks
  (`claude_signals.remove_signals`), so a settings file that held only
  MindFlock's entries is still deleted. It also deletes the signal files
  (`*.stopfail.json`, `*.limits.json`; `claude_signals.signal_files`), as it
  does the MCP run files, even without `--purge`.
- **Statusline feed.** Claude passes its own `rate_limits` (`five_hour` /
  `seven_day`: `used_percentage`, `resets_at` in epoch seconds; Pro/Max/Ultra
  only, after the first reply) to a `statusLine` command. A local `statusLine`
  **replaces** the user's (settings precedence local > project > user, and
  `statusLine` is a plain key), so MindFlock's command **chains**: it runs the
  statusLine it hides (the project's `.claude/settings.json`, else
  `$CLAUDE_CONFIG_DIR`/`~/.claude` `settings.json`) with the same stdin and
  passes its output through, copying `padding`/`refreshInterval` at install.
  A `statusLine` the user put in the local file is left alone (no feed there).
  For a MindFlock session the command writes `<marker dir>/<session>.limits.json`
  = `{ts, rate_limits, profile, config_dir, session_id}`, at most every 15 s
  (sooner when a window reaches 100 %). `statusline_usage(profile)` returns the
  newest drop for one account in `usage_live()`'s shape, no HTTP;
  `account_usage(profile)` returns that or the account's kept reading (an
  own-token read, ≤ 30 min old; see [accounts.md](accounts.md#usage-per-account)),
  whichever is newer — still no HTTP.
  `claude_usage_api.live_usage()` folds the newest drop from a session on the
  server's own login (no profile, same config dir) into the machine reading
  (`SharedReading.push`, newer-wins, a passed `resets_at` reads as a fresh
  window). It then carries `source: "statusline"` and `http_fetched_at`; the
  5-hour/7-day windows come from Claude, `extra` and per-model meters from
  the last fetch. While a drop is under 3 min old the OAuth fetch runs once
  per 15 min instead of once a minute.

Both scripts drain stdin and exit 0 unless `$MINDFLOCK_SESSION_NAME` is set or
the pane's tmux session is a `mindflock_` one; the statusLine still chains the
user's command outside MindFlock. They read no credential and never run
`claude`. Off switches (the server's environment, applied on the next re-pin):
`MINDFLOCK_CLAUDE_SIGNALS=0` removes both, `MINDFLOCK_CLAUDE_STATUSLINE=0` only
the statusLine.

**Not built.** Hook events are not spooled: MindFlock's hooks write files and
never call the server, so a server restart loses nothing (the tool feed is
already an append-only JSONL). Answering a permission prompt through a held
`PermissionRequest` reply is not built: the docs do not say whether Claude
shows its own dialog while that hook runs, and a hook held for minutes would
block a person answering at the terminal.

### Credential sources for `usage_live()`

Claude's live reading needs the OAuth access token the Claude CLI already holds.
MindFlock reads it — read-only, never written, never logged — from, in order:

1. `$CLAUDE_CONFIG_DIR/.credentials.json`, else `~/.claude/.credentials.json`
   (Linux/WSL, and any install that keeps a file).
2. **macOS only:** the login Keychain item `Claude Code-credentials`, via
   `security find-generic-password -s "Claude Code-credentials" -w`. macOS Claude
   Code keeps its credentials here instead of in a file, so before this fallback
   live plan usage was permanently dark on every Mac (the UI fell back to the
   transcript estimate). This adds a macOS-only runtime dependency on the
   `security` binary.

Because the Keychain item was created by the Claude CLI and not by MindFlock, the
lookup can raise a one-time *"MindFlock wants to use your Keychain"* prompt from
the MindFlock (Python/Electron) binary. The call is bounded at **5 s** so an
unanswered prompt can't wedge `GET /api/usage`, and a denial — like a headless
session, a missing `security`, or a non-JSON item — simply yields no live reading,
which is exactly the pre-existing behavior. The result is **not cached**, so a
denial can re-prompt on later usage fetches. Failures are reported only as a
reason string on the `_creds_diag` debug channel; the token itself is never
logged.
