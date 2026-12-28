# Scheduling: making the most of one machine

MindFlock runs many agent sessions on one machine. On 2026-12-14 the owner's
laptop (WSL2, 8 cores, 25 GB) sat at load average 34 because long CPU-heavy
agent commands had piled up. The owner asked for two things. Work should be
served in the order it arrived. And when long, processor-heavy jobs hold the
machine and a small new job comes in, "space should be made for it without
destroying any process." The sharpened goal is **to use the memory and the
CPU most effectively**: keep them busy with useful work, and keep the waiting
short for whatever a person is waiting on.

This page covers what was measured, the design, what shipped, and what is
left. The code is `backend/web/core/fair_share.py` (the scheduler),
`backend/web/core/launch_gate.py` (admission), `backend/web/routes/fair_share.py`
(the API, [web-api.md](web-api.md)) and `frontend/src/lib/fairShare.ts` (the
UI).

## 1. What the machine offers

### cgroup v2 on this machine (WSL2, systemd 255, kernel 6.6)

| Question | Answer | How it was checked |
|---|---|---|
| cgroup v2? | Yes, unified: `/sys/fs/cgroup/cgroup.controllers` = `cpuset cpu io memory hugetlb pids rdma` | `cat` |
| Delegated to the user manager? | `cpu memory pids` only. **No `io`** (no `cpuset` either) | `user@1000.service/cgroup.controllers` and `cgroup.subtree_control` |
| Agent scopes | Every agent runs in `app-mindflock.slice/mindflock-<tmux name>-<ms>.scope` (`providers/agent_limits.scope_command`), started with `Delegate=yes` and split into `agent/` (the CLI, `memory.low`) and `jobs/` (what it runs). The server's sweep moves jobs (`core/agent_cgroups`). The split has only `memory` enabled. | `/proc/self/cgroup` of this very session; the scope's `cgroup.subtree_control` |
| Can the server change a scope's CPU share live? | Yes. `systemctl --user set-property --runtime <scope> CPUWeight=20` returns 0, `systemctl show` reads `CPUWeight=20`, and the scope's `cpu.weight` file reads `20`. The scope's files are owned by the user. | scratch scopes (below) |
| `IOWeight=` | Accepted, but it does nothing here, because `io` is not delegated. The scheduler sends it only where the scope lists `io`. | `systemctl show … IOWeight` → `[not set]` |
| `ionice` | No effect: every block device's scheduler is `none` (12 of 12), and I/O classes need BFQ. | `/sys/block/*/queue/scheduler` |
| `nice` | Works for lowering priority, but **cannot be undone** by an unprivileged process: `RLIMIT_NICE` is 0 (`ulimit -e` → 0). In cgroup v2, nice also only orders tasks *inside one cgroup*. | `/proc/self/limits` |
| `MemoryHigh=` on a live scope | Works: throttles and reclaims (to swap), never kills (measured below). `MemoryMax` is never used by the scheduler. | scratch scope |

### macOS and native Windows

* **macOS** has no cgroups and no systemd. The portable knobs are
  `setpriority`/`renice` (lowering only, without root: like Linux, a non-root
  process cannot raise priority back) and `taskpolicy -b` (background QoS,
  also one-way for a non-root caller). The long-command watcher reads
  `/proc`, so it finds nothing on macOS either. **Nothing ships for macOS in
  phase 1.** See phase 2.
* **Native Windows** has Job Objects (MindFlock already uses one per agent:
  `session/winmux/jobscope.py`, its memory ceiling). A job object takes
  `JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | WEIGHT_BASED` with a weight of 1-9.
  That is work-conserving like a cgroup weight, and the owner can change it
  back, so it is the right knob there. `SetPriorityClass(BELOW_NORMAL)` can
  also be undone by the owner. **Not in phase 1** (phase 2).
* **Linux without a systemd user manager** (a container, WSL without systemd):
  no scopes, so no weights. With `MINDFLOCK_FAIR_SHARE_RENICE=1` the
  scheduler renices a slowed session's CPU-bound long commands to nice 10.
  This is off by default because it cannot be undone (RLIMIT_NICE). "Full
  speed" then only stops further renicing, and the marker says so.

## 2. Measurements

All experiments ran in scopes of a scratch slice (`mfscratch-fairshare.slice`),
never MindFlock's, pinned to two CPUs (`taskset -c 6,7`) so the owner's other
work kept six cores. They were removed afterwards (`leftover_units: 0`). The
machine was already busy with the owner's own sessions throughout
(machine-wide CPU PSI 40-88 %, load 17-39), so the absolute numbers are
noisy. The comparisons within a run are what count. The probe is a small
interactive job: it wakes every 100 ms and does a ~5 ms piece of work. Its
latency runs from the moment it asked to wake to the moment the piece is
done.

### Weights split the CPU as asked, live

Two scopes, two burners each, on two CPUs:

| | scope A | scope B | CPU-seconds in 10 s |
|---|---|---|---|
| both `CPUWeight=100` | 53.1 % (2nd run 40.8 %) | 46.9 % (59.2 %) | 19.0 (17.2) |
| B set to 20 **live** with `set-property` | 84.7 % (83.8 %) | 15.3 % (16.2 %) | 18.6 (18.2) |

Theory for 100:20 is 83.3 : 16.7. The total did not drop: weights are
**work-conserving**.

### A demoted job still gets every idle cycle (why weights, not quotas)

Four burners alone on the two CPUs: at `CPUWeight=100` they used **1.87** of 2
CPUs, at `CPUWeight=20` **1.85**. A weight only matters when someone else
wants the CPU. A quota (`CPUQuota=20%`) would have left 1.6 CPUs idle while
work waited. That is exactly the waste the owner asked us to avoid, so the
scheduler never sets `CPUQuota`, `CPUMax` or anything like it. For memory
the same logic picks `MemoryHigh` (reclaim, which makes room) over
`MemoryMax` (an OOM kill, which destroys work).

### A small job beside a heavy one

Probe latency in ms (p50 / p95 / max), with 4 burners on the same 2 CPUs:

| Setup | probe | burner work |
|---|---|---|
| probe alone | 2.4 / 5.5 / 6.7 | — |
| separate scopes, heavy at weight 100 | 3.3 / 7.5 / 9.3 | 150 k |
| separate scopes, heavy at weight **20** | **2.4 / 5.8** / 10.2 | ≈ same |
| **same scope** (no separation, as macOS has) | **8.0 / 16.2 / 23.3** | 149 k |
| same scope, burners reniced +10 | 2.5 / 6.7 / 9.5 | 166 k |

Inside one split scope (the agent CLI in `agent/`, its burners in `jobs/`,
exactly as a real agent is laid out today):

| | agent-side probe | burner work |
|---|---|---|
| today: only `memory` on the split | 7.3 / 13.5 / 21.2 | 162 k |
| `cpu` on the split, `agent/` weight 1000 | **2.5** / 8.6 / 42.1 | 136 k (noise: machine PSI 88 %) |

The biggest gap was not between sessions. Per-session scopes already
isolate them well. **It was the agent CLI competing with its own jobs**
inside its scope. That is what "agent first in its own scope" fixes.

### Before / after with the real scheduler (`scripts/fair_share_smoke.py`)

Two "sessions" in split, delegated scopes on 2 CPUs. HEAVY runs 4 burners in
`jobs/` plus a probe in `agent/` standing in for its CLI. NEW starts 8 s
later and runs a probe. AFTER is the same run with the real `Scheduler`
driving the scratch slice once a second (CPU level given as busy; timings
shortened: HEAVY_AFTER_S 5 s, EWMA 3 s). 30 s runs:

| | before | after |
|---|---|---|
| HEAVY's own agent probe p50 / p95 / max ms | 18.3 / 30.5 / 40.9 | **5.7 / 9.8 / 14.7** |
| NEW session's probe p50 / p95 / max ms | 9.6 / 14.5 / 20.4 | **6.1 / 11.0 / 12.6** |
| total burner work (iterations) | 329,023 | **335,224** (+1.9 %: nothing lost) |
| scratch slice CPU pressure (some) | 89 % | 93 % |
| scratch slice peak memory | 21 MB | 21 MB |
| weights seen | heavy 100, new 100 | heavy **50**, new **200**, heavy `agent/` **1000** |

The CPU pressure of the contended two CPUs stays high, and it should. The
CPUs stay 100 % busy with useful work. The weights decide *who* waits: the
heavy batch job does, the small and new work does not. (A first run gave the
same picture: 20.4 → 6.0 ms and 10.8 → 7.2 ms p50, work −1.5 %.)

### Memory: a soft cap reclaims and never kills

An idle scope holding 700 MB of written pages; the scheduler told memory is
`low`:

| | |
|---|---|
| before | 704 MB |
| `MemoryHigh` set (80 %) | 591,060,992 (564 MB) |
| 6 s later | **553 MB**, 178 MB in swap, `memory.events`: `high 436`, `oom 0`, `oom_kill 0` |
| memory `ok` again | lifted to `max` |
| a fresh scheduler's `reset_all` (crash cleanup) | `max` again; the process was still alive (`ALIVE`) |

(The first scratch experiment showed the same with `set-property MemoryHigh=150M`
on a 400 MB scope: 404 → 121 MB, 367 MB swapped, `high 650`, no kill.)

### Admission: a burst of starts on an idle machine

Twelve automatic starts at once (an orchestrator spawning workers), 10 GB
available, nothing measured yet (700 MB counted per warming agent):

| CPU (PSI some avg60) | start at once | then |
|---|---|---|
| 30 % (before this change, and still on a busy CPU) | 1 | one every 5 s (the 8th starts at ~35 s) |
| **2 % (idle)** | **8** | the full 20 s stagger, once the room for more falls under 3 |

With 4 GB available, the idle CPU admits no more than before. The memory
budget, not the stagger, is what holds the line.

## 3. Design

### First come, first served (kept)

The launch gate queues automatic starts in order of arrival and never lets
one jump the queue (`launch_gate.gate_auto`, FIFO). A person's own start is
never queued. The rest of New's lines, which do wait their turn, go ahead of
every automatic start, in their own order, and the live-agent cap does not
hold them (`spawn_intent.asked`). Among heavy *running* sessions the scheduler keeps the same
order: **the heavy session that started first keeps weight 50, later heavy
ones get 20**, so the oldest batch job finishes first.

### Small new work gets room, without killing anything

The scheduler ticks every 5 s on a thread (`fair_share.run_loop`, registered
next to `agent_cgroups.run_loop`) and does four things:

* **It measures.** It reads each agent scope's CPU use (`cpu.stat`,
  `usage_usec`, smoothed over 20 s). It also reads the long-command
  watcher's rows (`long_commands.current()`), the CPU level
  (`cpu_pressure.level()`, which already has hysteresis), the memory level
  (`memory_pressure.level()`), when a person last typed into each session
  (`server._HUMAN_INPUT_AT`), and whether its agent is mid-turn (the
  server's cached activity probe).
* **It marks sessions heavy, with hysteresis**:
  * A scope that used ≥ 1 core for 120 s becomes heavy.
  * So does a scope with a CPU-bound long command (≥ 50 % of a core, already
    past `general.long_command_minutes`), at once.
  * It stops being heavy only after 60 s under 0.5 core. Between the two
    lines nothing changes, so a rate bouncing around 1 core never flaps.
* **It acts only while the CPU is busy or overloaded.** Once the CPU has
  read ok for 60 s, every weight goes back to 100. While it is busy:

  | session | CPUWeight |
  |---|---|
  | heavy, started first | 50 |
  | heavy, later | 20 |
  | younger than 5 min (new work) | 200 |
  | typed into in the last 2 min, pinned, or given "full speed" | 100 |
  | everyone else | 100 |

* **It puts the agent first in its own scope, always.** A split scope gets
  `+cpu` on its `cgroup.subtree_control` and `agent/` `cpu.weight` 1000
  (`jobs/` stays 100). This is work-conserving: the CLI is idle almost all
  of the time and uses nothing. When it does need the CPU (answering, drawing
  the terminal) it runs before its own heavy jobs.

The weights are set with `systemctl --user set-property --runtime <scope>
CPUWeight=N`. `--runtime` means nothing survives a reboot, and systemd's own
view stays true. If systemctl fails, the scheduler writes the scope's
`cpu.weight` file directly. `IOWeight` rides along only where the scope
lists the `io` controller (not here).

### Memory

Under memory distress (`memory_pressure` reads `low` or `critical`), the
scheduler puts a **soft `MemoryHigh`** at 80 % of what the scope holds
(never under 256 MB). It applies to the biggest sessions that are slowed or
idle (agent between turns) and hold at least 512 MB, at most three at a
time. The cap is lifted once memory has read ok for 60 s.

Only **split** scopes get one. A split launch leaves `MemoryHigh` to its two
groups and puts none on the scope, so the scope-level value is free and the
crash cleanup can safely put `infinity` back. The agent's `memory.low`
protection still holds under it, so it is the jobs that give. An unsplit
scope carries the launch's own `MemoryHigh` and is never touched.

This respects the existing guards and does not duplicate them:

* `agent_cgroups` keeps the fleet budget by narrowing `memory.high` on the
  `jobs/` groups, and is the only writer there.
* `memory_shield` sleeps idle agents when memory stays critical.
* The scheduler writes only the scope's own `MemoryHigh`, a different file.
  It acts earlier (at `low`) and only on the biggest slowed or idle ones.

### Never touched

* The MindFlock server: a scope whose cgroup contains the server's own is
  skipped.
* Anything that is not a `mindflock-*.scope` in the agents' slice: a
  person's own terminal, the tmux server, every other process.
* A scope whose session this server does not know: another server's, a
  stale one, a shell tab.
* Pinned sessions ("never slow down"), sessions given "full speed", and a
  session a person typed into in the last 2 minutes.
* `CPUQuota`, `MemoryMax`, signals: the scheduler never sets or sends any of
  them.

### Visible and reversible

* **Rail row:** a small muted `⌄ slowed` chip. Its tooltip is the
  scheduler's reason, e.g. *"Slowed to make room: its commands kept 3.9 CPU
  cores busy for 4 min while the machine was overloaded. Other sessions get
  the CPU first; this one still uses every cycle they leave idle. Nothing
  was stopped."* A memory cap adds its own sentence. Clicking the chip opens
  **Give it full speed** and **Never slow this session down**.
* **Long-command chip and card:** the chip's tooltip adds *"Slowed to make
  room for other work (nothing was stopped)"*. Its menu and the card offer
  **Give it full speed**.
* **Settings → General → Cost, restarts, memory and sleep → This computer:** *"Make room for new
  work when the CPU is busy"* (`general.fair_share`, per computer, unset = on),
  with the never-slowed sessions listed, each with *allow*.
* **Every decision is logged** with a one-sentence reason:
  `logs/scheduler.jsonl`, `GET /api/scheduler/decisions`.
* **Crash cleanup:** `run_loop` calls `reset_all()` first. Every agent
  scope goes back to `CPUWeight=100`, its split loses `+cpu`, and a split
  scope's `MemoryHigh` goes back to `infinity`. The same happens when the
  loop stops and when the setting is turned off. Only this module sets
  those values on agent scopes, so any other value found there is its own.

**Default ON** (Linux with scopes). The measurements show the knobs are
work-conserving, can be undone live and kill nothing. The worst case of a
wrong decision is a slower batch job while the CPU was contended anyway.
The renice fallback is **off** by default because it cannot be undone.

### Admission follows measurements

The launch gate was already mostly measured:

* free memory (MemAvailable less a reserve, swap and stall penalties);
* the p75 size of live agents (`learned_cost`);
* what warming agents still have to grow.

The fixed part was the stagger, **5 s between automatic starts even on an
idle machine**. Now, with the CPU idle (PSI `some avg60` < 10 %), memory ok
and room for 3+ more sessions, the stagger is **0**: a burst goes at once,
each start counted as warming at its expected size, until the room falls
under 3. Then the old 5 s / 20 s stagger applies. A busy CPU keeps the 5 s,
an overloaded one the 20 s. CPU pressure never *holds* a start, because the
scheduler makes room instead.

### MindFlock watches its own memory

Fair share and the launch gate are about the agents. MindFlock also starts
processes of its own, and one of those can clog the machine as badly. On
2026-12-15 a shared MCP server (an AWS proxy under the bridge) grew to
16.6 GB and 60% of a CPU while serving nothing. Its client had timed out a
call and moved on, and the proxy kept working. The gauge said the machine was
short; nothing said the culprit was MindFlock's own child.
`backend/web/core/self_watch.py` closes that gap.

**What it measures.** Once a minute, one `/proc` scan sorted by component:
the web server (its in-process voice models count here), the bridge, each
shared server by name with its whole process group, MindFlock's per-session
MCP server (`python -m backend.mcp`, summed), the ticket pipeline, the voice
assistant's chat process, the tmux server(s) holding MindFlock's sessions,
the terminal views' attach clients (summed), and any other long-lived child
of the server, named by its program. A child younger than 30 s is a probe
(git, tmux) and is left out; where a process's start time is unknown (no
`/proc`, no psutil) it counts once it has been seen for 30 s. For each: what
it holds, CPU since the last minute, age, children, and for a shared server
the calls in flight from the bridge's `/health`. The agents' total is shown
beside it for comparison; agents themselves stay with fair share and the gate.

**What it holds** is the memory of its own that stopping it would free, and
that is what budgets judge. On Linux it is `RssAnon + RssShmem + VmSwap`
from `/proc/<pid>/status`, summed over the process tree. A file the process
maps (an index server's 1.5 GB index) is resident, but it is no memory the
process holds: the kernel drops it under pressure and reads it back, so RSS
would call such a server over and restart it for nothing. Swap counts: a
squeezed process is pushed to swap, so its resident size alone would read
small while swap fills. On macOS and Windows it is psutil's unique set size
(`uss`, or `private`), read only once RSS is above 80% of the budget (it
walks the process's memory; below that it can't change a verdict). Only
where neither exists (a kernel before 4.5, no psutil) is it RSS + swap, or
PSS + swap above 80% of the budget, so the shared pages of a multi-process
server (Chromium, forked workers) count once; PSS is cached per process for
5 min, and a tick spends at most 250 ms reading it. The words name the
figure: "holding 1.6 GB of its own memory". A shared server in one of
MindFlock's scopes is judged on the larger of that and the scope's anonymous
memory + swap (`memory.stat` `anon` + `memory.swap.current`). Not
`memory.current`: it counts the page cache, and cgroup v2 does not move
what a process ran up before it was moved in, so a server placed at 16 GB
would read near zero. The per-process reading is the floor. Measured cost:
9 ms a tick (median, 20 ms at most) on a machine with 311 processes, 43 of
them per-session MindFlock tools, even with PSS read for every one.

**What is normal.** Each kind has a budget: the larger of a floor and a share
of RAM, overridable in `general.self_watch_budgets_mb`; a shared server the
person allowed more has its own. Measured idle sizes (WSL2, 2026-12-15),
against the budgets on a 25 GB machine:

| Kind | Idle | Budget |
|---|---|---|
| web server | 109-122 MB sealed; 490 MB live with voice models loaded | 1.5 GB (6%) |
| bridge | 23-40 MB | 256 MB |
| shared server | 20-30 MB small `npx` ones; gitnexus 110-316 MB; the AWS proxy 256 MB | 1 GB (4%) |
| per-session MindFlock tools | 24-40 MB each | 200 MB each |
| ticket pipeline | 25 MB | 512 MB |
| tmux server | 19-48 MB | 512 MB |
| terminal view | 5 MB each | 64 MB each |
| voice assistant | (an agent CLI, ~300 MB) | 2 GB (8%) |

A component is **over** above its budget, **growing** when what it holds
rose at every one of six samples (ten for the server, which warms caches
after boot) by 200 MB or a quarter in all with no call in flight, and
**holding** when it is a shared server over half its budget with no call for
ten minutes.

**What it does, safest first.** Nothing acts in the first 5 minutes after
the server starts, nor for 5 minutes after a wake from sleep or a clock
jump (a gap of 5 minutes or more between two looks; the window runs on the
monotonic clock).

* **A runaway is restarted by itself.** A runaway is a shared server that
  was once under its allowance for half an hour of samples in a row, past
  its first 10 minutes (small while warming up, or for a moment, says
  nothing about the size it settles at), and has since grown past it, with
  no call in flight, and quiet on its own too: its process tree used at most
  3% of a CPU at each of the last 3 minutes, and no process in it started or
  ended between them (work done in short-lived subprocesses leaves no CPU
  time behind once they exit). It is restarted
  (`POST /restart/<name>?if_idle=1` on the bridge, which re-checks under the
  lock that admits calls), logged and said once (`system.helper_restarted`,
  "Restarted the aws shared server: it was holding 16.6 GB with nothing
  running."). Never in a server's first 10 minutes; the wait between two
  restarts doubles (10, 20, 40 minutes … up to 4 hours); at most 4 a day. A
  restart the bridge refuses is tried again later, waiting longer each time,
  and after 3 in a row the popover and the doctor say "Couldn't restart aws:
  <reason>".
* **Over before it was ever seen under, it is asked about.** A server name
  that is over its allowance before it earned "under" (the first run of
  this feature, a server that starts lazily later, the first bridge able to
  restart after an upgrade) is taken as settled at that size, never
  restarted: ONE item says "aws settles at about 1.3 GB of its own memory,
  above its 1.0 GB allowance" with **Allow it** (its own budget becomes
  that size plus a quarter, never less than its kind's default; refused
  when no item about it is waiting), **Keep restarting it** (restarts go on, with the doubling wait)
  and **Change the allowance** (a number, in the bell). The answer is kept.
* **It learns a size that is normal.** Over its allowance again after an
  automatic restart, however long that took, is a grow-back. After two, or 4
  restarts in a day, it is not restarted by itself again until that same
  item is answered.
* **Busy on its own** (CPU, or processes that keep starting and ending, with
  no call): an item with **Restart it** / **Leave it alone**, never a
  restart.
* **A bridge too old to restart** on MindFlock's word (one that survived the
  upgrade): nothing is said or done, and nothing learned, until one that can
  runs. The popover still shows the sizes.
* **Over with a call in flight**: never killed. A needs-you item (the bell,
  Decisions) names it, its size and whose call is running, with **Restart
  it** / **Leave it alone**. When memory is in real distress (the same signal
  as the gauge and the gate) and it is the biggest thing MindFlock runs, the
  item says it is why new sessions wait.
* **Leave it alone** means no restart and no item until it grows by half
  again.
* **Abandoned calls.** The bridge used to send `notifications/cancelled`
  upstream when a client cancelled or disconnected, and then forget the call.
  A call that hit the bridge's own one-hour timeout was not cancelled at all.
  Now every such call is cancelled upstream and counts as in flight for 60 s
  (the server may be finishing it), then is dropped from the books. A server
  working only for clients that left reads as idle and is judged by its size.
* **The web server** is reported, never restarted by itself (a restart cuts
  every open view). Over its budget and growing, or over twice its budget,
  makes an item with **Restart MindFlock**.
* **A ceiling.** On Linux with cgroup v2 and a systemd user manager, each
  shared server is moved into its own transient scope with `MemoryHigh` at
  **twice** its budget. The watch acts at the budget; the ceiling is the
  backstop that slows what the watch left running (a call in flight, a
  person who said leave it), and a scope being slowed at it says so. The
  scope is `mindflock-helper-<name>-<pid>.scope` in
  `app-mindflock_helpers.slice`: a sibling of `app-mindflock.slice`, whose
  every scope the agents' memory governor counts as an agent. It is placed
  before the watch acts (never on a process just stopped), retried with
  backoff when systemd refuses (silently), and re-applied when the budget
  changes. It is soft only, never `MemoryMax`, because a hard cap's OOM kill
  would land mid-call with nobody told. On macOS and native Windows, the
  watch and the restart are the protection.

**Off means off.** `general.self_watch` (Settings → General, **Keep
MindFlock's own helpers in check**, on by default) turns off the restarts,
the items, the notices and new ceilings, and lifts the ceilings already
placed (`MemoryHigh=infinity`). The sizes are still measured and shown.
`MINDFLOCK_SELF_WATCH=0` keeps the watch from running at all, and lifts the
ceilings once as the server starts. A `settings.json` that can't be read is
"measure only" too (never read as on), and so is a record that can't
(below); the popover and the doctor say why.

**One machine, one actor.** Two servers can share `~/.mindflock` and the
bridge. What the person decided, the restart history behind the doubling
wait and the learning, and the shared servers' items live in one file
(`~/.mindflock/self_watch.json`, written atomically under a cross-process
lock). A lease in it lets one server act at a time, so restarts, ceilings and
items never double; the other shows the same items. The lease is taken only
while there is a shared server to act on, lasts 10 minutes and is renewed
at most every 5, and the file is written only when something in it changed:
with no shared server a tick takes no lease, writes nothing and never asks
systemd whether it can place a ceiling. A tick decides under the
lock and acts outside it (the restart call and `busctl` are slow; a click on
**Allow it** must not wait on them), re-reading the person's answer just
before each restart. Every field is checked for its type as it is read. A
record that can't be read is copied to `self_watch.json.corrupt` and the
watch only measures until it can be read, or a person answers an item,
which starts it afresh. A tick that fails is logged once per distinct error,
and "The memory watch stopped: <reason>" shows until one succeeds; so does
a read that fails (`GET /api/self/memory`, the doctor measuring with no
server running), which answers with the last reading instead of an error.

**Who may.** Only MindFlock itself can restart a shared server: the bridge's
`/restart` takes a control token from `endpoint.json` that no agent's MCP
config holds, and the bearer token every session carries gets 403 there.
That stops accidents and a prompt-injected tool call; agents run as the same
user, so a determined local process could still read the token (see
[mcp.md](mcp.md)). The
`/api/self/*` routes are the owner's on this computer: on no guest link's
allow-list, not relayed from another of your computers, and their changes refused
when another MindFlock relays them; guests never get the restarted notice.
Reads (`GET /api/self/memory`, `mindflock doctor`) only measure.

In development, `tests/unit/test_self_watch.py` runs a real bridge with a
shared server that balloons and checks that the watch restarts it, and
`tests/e2e/test_idle_size.py` fails when a sealed server's idle size passes
three times the recorded 125 MB.

## 4. The placement seam (with placement across computers)

Placement across computers (`backend/web/core/placement*.py`, its own branch) farms
sessions out to the owner's other computers. The scheduler owns **one
machine** and placement owns the **choice of machine**. The contract:

* **Headroom.** `fair_share.headroom()` and `GET /api/scheduler/headroom`
  (shape in [web-api.md](web-api.md)) give `cpu.level` (ok / busy /
  overloaded), `free_cores`, `util_pct` (CPU use), the memory budget
  (`level`, `free_mb`, `reserve_mb`, `available_mb`),
  `room_for` (the launch gate's measured room) and the `heavy` sessions
  `{title, cpu_pct, rss_mb, background, turn_idle, …}`. Placement embeds it
  in each computer's capability report.
* **"Where?"** When an automatic start of a **new** session (`creates`)
  would *queue here* for lack of room, `launch_gate.gate_auto` asks
  `fair_share.ask_placement(task)`. That calls
  `backend.web.core.placement.where(task)` (a lazy import: a no-op without
  placement). It is asked outside the gate's lock and never for a person's
  start. A wake, a turn or a queued prompt of an existing session is never
  offered. `task` is `{title, kind, source, intent, parent, creates, args,
  why, reason, headroom}`, and `args` is the JSON the start can be rebuilt
  from: a ticket start's `args["launch"]`.
  * An answer `{"device", "reason"}` means placement took the start. The
    gate returns a queue-shaped record with `why: "placed"` and the
    `device`, and records the outcome `"placed"`.
    `ticket_start._await_turn` stands down on it and no failed row is kept.
  * `None`, `""` or an exception means it queues here as before.
* **Offload candidates.** When the CPU has read overloaded for 180 s despite
  the demotion, the slowed heavy sessions that are between turns and that
  nobody is typing into are offered to `placement.offer_offload(candidates)`,
  at most once a minute. Pinned and full-speed sessions are never offered.
  **The scheduler never moves anything.** Placement decides and moves.
* Placement (docs/placement.md) owns where work runs across computers:
  gate_auto asks placement.where() before queueing an automatic start;
  offload candidates go to placement.offer_offload(), which proposes or
  performs a live handoff to another computer (turn boundary, branch+patch,
  verified by tree hash, rollback on failure).
* **One decision log.** `fair_share.log_decision(source, action, title,
  reason, **extra)` → `<config dir>/logs/scheduler.jsonl`. Placement logs
  with `source="placement"` (its `placement_log.record` wraps this), and
  `GET /api/scheduler/decisions` returns both.

## 5. What shipped (phase 1) and what is left

Shipped:

* Linux cgroup weights: demote heavy (first come first served among them),
  boost new, keep touched / pinned / full-speed sessions at the default.
  Weights restore when the pressure passes.
* The agent comes first inside its own scope.
* Memory soft caps on the biggest slowed or idle split scopes.
* The renice fallback (opt-in).
* Admission without the fixed stagger on an idle CPU.
* The UI marker, chip, card and menu actions, and the setting.
* Crash cleanup.
* The headroom, "where?", offload and decision-log seam.
* The API endpoints and tests.

Left for phase 2:

* **macOS**: `taskpolicy`/QoS for the long commands it can see. This needs a
  macOS process walk first (the long-command watcher is `/proc`-only).
* **Native Windows**: weight-based CPU rate control on the agents' job
  objects (reversible, work-conserving).
* **I/O**: `IOWeight` once `io` is delegated to the user manager (a root
  change: `Delegate=` on `user@.service`). It is the `find`/`grep -r` over
  9p half of the 2026-12-14 incident.
* **The live-agent cap** is still `RAM / 1.2 GB`. The measured memory budget
  binds before it on this machine (room 9 at 10 GB free), so it rarely
  matters. Deriving it from measured whole-session sizes (agent plus jobs)
  would need a week of samples to set safely.
* **The drainer's 5 s poll**: a queued start (not a burst arriving at the
  gate) still waits for the drainer's next look.
* **Per-command weights**: a session's `jobs/` group could be split further
  so one CPU-bound command is slowed and not its quick siblings.
  `jobs/<command>` groups are needed first.

## 6. Knobs

| | |
|---|---|
| `general.fair_share` | `false` turns the scheduler off and puts everything back (unset = on) |
| `MINDFLOCK_FAIR_SHARE=0` | the loop does not run at all |
| `MINDFLOCK_FAIR_SHARE_RENICE=1` | the renice fallback where there are no scopes |
| `MINDFLOCK_SCHEDULER_LOG` | the decision log's path |
| `MINDFLOCK_FAIR_SHARE_FILE` | the pinned sessions' file |
| constants in `fair_share.py` | weights (100 / 200 / 50 / 20, agent 1000), heavy 1 core for 120 s, calm 0.5 core for 60 s, new 5 min, touched 2 min, restore after 60 s ok, memory caps (3 at most, ≥ 512 MB, 80 %), offload after 180 s overloaded |
| `launch_gate.CPU_IDLE_PSI` | 10 %: under it, with room, the stagger is 0 |

Reproduce the measurements with `uv run python scripts/fair_share_smoke.py`
(Linux with cgroup v2; about 2 minutes; scratch scopes only).
