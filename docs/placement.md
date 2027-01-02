# Placement: which computer runs a session

You have more than one computer: a laptop you work on, a Mac mini that is
usually idle, a rig with a GPU. Placement starts each new session on the
computer that fits it best. It can also move a running session to another
computer when this one runs short. Each pick comes with one sentence saying
why. You can always override it, and every automatic move can be undone.

## When this computer runs short: the short version

When memory is tight or the CPU is busy, the bottom bar shows **● Memory
tight** or **● CPU busy**. Click it to see what uses memory and CPU, and what
MindFlock did about it. MindFlock eases it by itself, gentlest first. The
steps are in Settings › Your computers › **When this computer runs short**:

1. **New starts wait.** Always on. A waiting session says so and has **Start
   anyway**.
2. **Put idle sessions to sleep.** On unless you turn it off. A sleeping
   session wakes on your next message.
3. **Move sessions to another computer:** **Automatically**, **Ask me** or
   **Never**. A session moves only to a computer you said may take sessions.
   Needs you asks that once for each computer you link ("Can mac-mini take
   sessions when this computer runs short?"), and **Move them to ›
   Choose** changes it. **Never moved** lists what never moves by itself,
   such as sessions you pinned. **Coming back** says whether moved sessions
   return when this computer has room again.
4. **Pause new turns.** Always on, and the last step.

**What moved, and why ›** lists every move, each with **Bring back**. After
MindFlock eases things, the bottom bar says "Eased · 1 moved" for 10
minutes.

A route that starts by itself (a schedule, a ticket) may start on another
computer while this one is short, and takes its route with it. A route you
start yourself stays here
([A start that carries its route](#a-start-that-carries-its-route)).

The rest of this page is the design, for developers. It says "machine" in
places where it means a computer.

This page covers:

1. what already existed (the map);
2. the design;
3. the seam with fair-share, which schedules within ONE machine;
4. what ships, and what is still missing.

## 1. The map: what exists across computers

### Discovery, and what a computer reports

`backend/web/core/remote.py` discovers computers.

- It reads `tailscale status --json`. A test can point `STATUS_FILE_ENV` at a
  fake file instead.
- It probes `/api/remote/hello` on each peer's tailnet IP, on this server's
  own port.
- A computer is **connected** when it answers, has remote control on, and
  either holds a credential (its token or the fleet key) or is one of your
  paired computers.
- `GET /api/devices` lists, for each computer: host, device key, whether it
  answers, whether it is paired (`member`, `same_fleet`), whether it holds a
  token, and whether it is connected.

Before placement, a computer reported nothing about its capacity: no cores, RAM
or GPU, no agents signed in, no repos. The sidebar's Memory and Usage rows
could read another computer's gauges only while one of its sessions was in
focus (`_FWD_ALLOWED_GAUGES`).

### Starting and moving sessions across computers

- **Forwarded create.** `/api/devices/<dev>/fwd/<path>` relays a short
  allow-list (`_FWD_ALLOWED`) to another computer: the New dialog's folder and
  agent probes, and `POST /api/instances`. The session starts THERE, in that
  computer's folders, with its agents and accounts. It is one hop only: a
  forwarded request is never forwarded again.
- **Mirror.** Each computer's sessions appear in `GET /api/instances` as
  `<device>::<title>`. `RemoteProxyMiddleware` proxies
  `/api/instances/<device>::<title>/…` over HTTP and WebSocket. So the rail,
  the terminal, Decisions and the phone already drive a remote session the
  same way as a local one, as a person.
- **Send to another computer** (`send_session.py`, `POST
  /api/instances/{title}/send-to-device`; MCP `send_session`):
  - it refused a dirty tree;
  - it pushes the branch (git), or sends a bundle when there is no shared
    remote;
  - it starts a new session there with a brief;
  - only git objects and text travel, never logins or transcripts.
- **Send files** (`send_files.py`, `inbox.py`): files land in the receiver's
  `inbox/<from-device>/<id>/`, checked by sha256, with secrets refused
  (`classify`).
- **Agents.** `spawn_session(device=…)` starts a session on another computer
  as the caller's own. It reports back and closes itself there when done.

### What was read-only remotely

`remote_origin.py` lets only the agent session that STARTED a remote session
message it, ask its status or close it (`/api/origin-control`). For any other
agent, a session on another computer was read-only. A person could already
steer it through the proxy.

### Accounts per computer

- Agent sign-ins and auth profiles are per computer: `settings.auth_profiles`,
  `setup_steps.provider_logins()`.
- Logins are never copied: Claude's refresh token rotates, so a copied login
  signs out the original.
- A session on another computer runs under THAT computer's accounts.

### Gaps before this work

- There was no capacity report, so nothing could choose a computer.
- Nothing balanced load: a laggy laptop stayed laggy while the Mac mini sat
  idle.
- A session could not move with uncommitted work: sending to another computer refused a
  dirty tree and did not close the source.
- Agents could steer only remote sessions they had started themselves.
- Nothing knew that a GPU was present but switched off, or that the laptop
  was on battery.

## 2. The design

### The capability report

Each computer publishes `GET /api/placement/capabilities`, built by
`core/placement_caps.py`. The static parts are cached for 10 min and the
dynamic parts for 20 s. It reports:

| Field | What | From |
|---|---|---|
| `cpu`, `ram_mb` | cores, total memory | os |
| `headroom` | CPU level, use percentage (`util_pct`) and free cores, the ladder's CPU level (`cpu.ladder`: ok, busy or unknown; see "CPU: the same ladder"), memory level, available and free memory (`available_mb`, `free_mb`), room for N sessions, heavy sessions, free disk space (`disk`, below) | fair-share's `headroom()`, else the CPU and memory gauges (`placement_headroom.py`); `cpu.ladder` from `core/cpu_level.py`; `disk` from `core/disk_space.py` |
| `gpu` | present, **on**, kind, VRAM | `nvidia-smi` (also WSL's `/usr/lib/wsl/lib`), Metal on a Mac. "Driver present but no GPU answering" counts as **switched off** |
| `power` | battery, on battery, percent | sysfs, pmset, or Win32_Battery from WSL |
| `seat` | whether you are sitting at it | its own window polled the server in the last 10 min, or the setting |
| `agents`, `accounts` | installed and signed in; auth profile labels | `setup_steps`, settings (labels only) |
| `usage` | Claude usage percent | the cached usage file |
| `pools` | per agent with an account pool: could an automatic session start on one of its accounts now (`room`: true, false, or null when it couldn't be checked), and why not | the pool's own chooser (`profile_home.limit_swap_target`, automatic, the whole pool); it changes nothing |
| `repos` | repo **keys** (`github.com/owner/repo`), never paths | the repo picker |
| `creds` | **names only**: AWS profile headers, `gh` signed in (exit code), docker, gcloud config names, azure, kube | config file headers and CLI presence; never a value |
| `rules` | this computer's "stays here" repos and hints | `placement.json` |
| `sessions` | count per repo key | the engine |
| `starts` | what a start forwarded here may carry: `route` (its route, armed here), `ticket` (an Incoming ticket's session) and `launch` (a ticket's effort level and launch flags, `carried_launch`). An older MindFlock lists none (or fewer) and is never sent what it does not list | fixed |

`headroom.disk` is the free space where MindFlock keeps its work:
`{free_mb, total_mb, level, where}` for the disk under the worktrees root and
the MindFlock home (the one with less free space when they differ). Inside WSL
`/` is a virtual disk that can say 1 TB free while the Windows drive holding
it is nearly full, so there the Windows drive (`/mnt/c`) is read too and the
smaller wins; `where` says which: `"this disk"` or `"Windows drive C:"`. No
`/mnt/c`, or it does not answer: the Linux number alone; PowerShell is never
started. `level` is `low` under 10 GB, `critical` under 2 GB (leaving takes
1 GB / 512 MB more, so it does not flicker at the edge), `unknown` when it
could not be read (no numbers then). Each path is read in its own thread with
2 s to answer, and the reading is cached for 45 s, so a hung network mount
never holds a report. A peer's `disk` is checked on arrival like the rest
(numbers in a sane range, free never above total, `where` from that fixed
set, a level its number allows); an older MindFlock's report has none, and
`disk` is then `null`: "doesn't say", never 0 or full. Inside WSL, once an
hour in its own thread, it also measures the distribution's `ext4.vhdx` (its
`BasePath` from `reg.exe query HKCU\…\Lxss /s`, never PowerShell) against
what Linux uses: `held_mb` is what the file holds that Linux no longer uses,
when that is 20 GB or more, else `null`. That hourly look also tells which
Windows drive holds the file, and that drive is the one counted from then on
(C: until it is known). The bottom bar's disk
item and the Devices and phone lists read it ([web-ui.md](web-ui.md#free-disk-space)).

The exchange (`placement_exchange.py`) pulls every connected computer's report
every 30 s.

- Each report is sanitized: bounded and typed, unknown keys and `path:` repos
  dropped.
- The link's round trip is measured, less the time the other computer says
  it spent building its report (`built_ms`: its probes take 0.2-0.5 s on a
  busy Mac, which read as a slow link). An older MindFlock sends none and
  keeps the whole round trip.
- A report is stale after 120 s. A computer that stops answering is marked with
  `offline_since`; a disconnected computer is forgotten after 30 min.

### Task needs

`placement.infer_needs` reads the prompt, the repo and the per-repo rules,
plain and explainable:

- **gpu**: "train", "fine-tune", CUDA, PyTorch, JAX;
- **heavy**: a full build, the test suite, docker images;
- **creds**: `aws:<profile>` from `--profile x` or `AWS_PROFILE=x`, `gh`,
  docker, gcloud, azure, kube;
- the repo key, the agent, and whether the session is interactive.

### Scoring

`placement.decide`:

1. **Hard constraints** rule a computer out, each with a reason the UI shows:
   - the computer is unsupported or stale, or Auto is off there;
   - a pin, or "stays on computer X";
   - no checkout of the repo;
   - the agent is not installed or not signed in;
   - a needed credential name is missing;
   - no GPU for a GPU task.
2. **Score** the rest. The weights live in `placement.py`, one constant
   each:
   - headroom: free cores and free GB, capped;
   - CPU busy or overloaded, no room;
   - **the sitting-here penalty**: heavy or background work stays off the
     computer you are using when another can take it;
   - **topic grouping**: the computer already running sessions of this repo;
   - **battery**: on battery, and low battery;
   - **GPU on** vs **GPU switched off**;
   - a "prefer" hint;
   - slow or very slow link;
   - Claude usage at 90% or more;
   - a small bonus for staying here (no transfer).
3. A computer must beat this one by `MARGIN` to win, so close calls stay here.
4. **The reason**: `Auto → ML-Rig-2023: has a GPU (24 GB), keeps heavy work
   off dev, where you are`. Distinguishing factors come first (a GPU, sessions
   of this repo, a preference), then plain headroom.

### Zero friction: every start path

| Path | How Auto applies |
|---|---|
| New dialog | "Runs on" defaults to **Auto** while more than one computer answers. A live line under it gives the pick and why. Create sends `place: "auto"`, and a toast says where it started. |
| Phone (`/m`) | The same Auto option in its "Runs on". The status line says where and why. |
| Agents (`spawn_session`) | `device="auto"` asks placement. The task either becomes a child here, or starts on the picked computer in that computer's own checkout, with all of `spawn_session(device=)`'s rules (no fence, no red zones, your own program, the ship lane). A worker with a parent stays with its lead by default, because its branch is merged there. |
| Automatic starts (Ideas, Scheduled, Incoming, a route's own session) | When this computer has no room for an automatic start (the launch gate would make it wait), the one start path (`session_create._create_gated`) first asks `placement_apply.place_held`. It is offered to another computer only when one is switched on under "Can take sessions" and passes the target rules (memory ok, room, not on battery, an account with room; see "Which computers may receive a move"). Waiting here is never better than such a computer, so it wins even when the score alone would keep it here. The create goes there with its route (`plan`: that computer's driver flies it) and its `from`, and the caller gets that computer's 202 (`title` `<device>::<name>`, `placed: true`, `placement`). Nothing is queued here. The Ideas picker, which would otherwise wait for room, starts the next idea when `room_elsewhere()` names a computer ("Starting the next idea on mac-mini: no room here."). |
| What stays here | A start aimed at a computer (`place` other than `auto`, a `device`), a person's own start (`from: new`), an agent's (`from: agent`, which uses `spawn_session(device="auto")`), a worker (it has a parent) and anything `task_for` keeps here. A route's own session started by a person (Run, Fly now) or an agent stays too. A route that started by itself (a schedule, a trigger, Incoming) carries its route with its session and may go (see "A start that carries its route" below); a session a running route makes mid-way (a fresh agent stop, a worker) stays, because this computer's driver flies that route. A start that stays says why in the decision log ("Auto → this computer: …"). |
| Never twice, never lost | A computer that answers with anything but a 2xx started nothing, so the start goes on here (it starts or waits as before). Before the create, the computer's own session list is read, and the name is stepped past one it already uses. A computer that does not answer that first list is not sent the start. Every forwarded create carries a **request id** made here (`place-<hex>`), written to disk here before it is sent (see "One start, never twice" below). A create that gets **no answer** is settled by that id, never by a guess: started there = it runs there (the create is never sent twice); never seen there after every probe **and** a confirmed cancel = it goes on here; anything else (the computer is silent, or still creating it) = the start **waits** as unknown. Each outcome is one decision-log row (`held: true`; a fallback adds `fell_back: true`, a wait `unknown: true`). |
| fair-share's gate hook | `launch_gate.gate_auto` still asks `placement.where(task)` when an automatic start would queue. Placement takes it only if the task carries its create payload as plain data. No current caller does that, so the hook stays idle. If a forward it scheduled fails, the start goes back through the gate as an automatic start (`create_result(auto="schedule")`), not as a person's create that low memory would refuse. |

### One start, never twice

An automatic start that went to another computer and got no answer must not
run twice, once there and once here, on the same repository. So:

1. **The id.** Every create placement forwards (`place_held`,
   `place_create`, the gate hook) carries `request_id: "place-<hex>"`, made
   here and written to `placement_unsettled.json` under the MindFlock home
   before the create is sent. The receiving computer keeps that id's receipt
   on disk (`placement_requests.json`, 30 days; the same receipts every
   create's `request_id` uses, core.spawn_intent), with the computer that
   sent it. It answers `GET /api/placement/requests/{id}`: `started` (with
   the `title`), `in_progress`, `never_seen` or `cancelled`; and `POST
   …/{id}/cancel`: a create with that id that arrives later is refused
   there (409 `{cancelled: true}`), so it starts nothing. Only the computer
   that sent it (or that computer itself) may ask or cancel, through the same
   gate as the create (a computer credential, remote control on or a fleet
   member; never a guest link). A receiver that restarted while it was
   creating it, or whose create raised after it began, answers by whether
   the session that create made exists there: the create notes the title
   it registered the session under on the receipt (`made`,
   core.spawn_intent.place_made). The name the request asked for is never
   used for this: it may be an older session's ("started" would lose the
   work), or be cleaned on the way (`feature/sc-1/x` → `feature-sc-1-x`;
   "never seen" would start a second one). A repeat of that id whose
   session exists replays it. A create that waits in the receiving
   computer's launch-gate queue notes its title when it is queued: a queued
   start counts as existing there (it starts by itself later), and its
   queue entry carries the request id. A cancel of an id whose receipt is
   gone or orphaned takes that waiting start out of the queue; a cancel
   while its create still runs there answers `in_progress`.
   A create is answered before its agent is up, and its session is written
   to disk only then (`saved` on the receipt, core.spawn_intent.place_saved).
   Until then it answers `in_progress`. If
   MindFlock restarts there in between, the session is lost: the receipt then answers `never_seen`, and the cancel that follows
   ends an agent still running for it, if that agent is certainly this
   start's; if that can't be told it answers `in_progress` and the start
   waits for a person. (A start whose answer did arrive
   before such a restart is not started again by itself.)
2. **No answer.** No answer at all, a 5xx, a 2xx that is not JSON or names
   no session, or 409 "still being handled" all count as no answer: none of
   them proves what happened (a create can make the session and then fail).
   Only a 4xx is a refusal (the computer made nothing). The receiving computer
   keeps the receipt of a create that raised or answered 5xx and answers by
   whether its session exists. No 5xx of the create path is given only
   before anything is made, so none is read as a refusal.
   The computer is asked about the id 3 times, 5 s apart.
   `started` = placed there. Not started is final only after every probe,
   and only with a confirmed cancel: then the start goes on here.
3. **Unknown.** Anything else (silent, still creating, a cancel not
   confirmed) leaves the start **waiting**: not started here, not lost. The
   caller gets 202 `{title: "<device>::<name>", unknown: true, placed:
   false, waiting}`, and every caller (Ideas, a schedule, a follow-up check,
   the gate hook) treats a 2xx with a title as started, so none picks it
   again. The Ideas picker keeps the idea started while it waits
   (`placed_alive` answers "can't tell" for a waiting start), and follows it
   to this computer when it settles here. It waits on disk, so it survives a
   restart here, and every 30 s the computer is asked again:
   - started there: recorded as placed there (decision log: "it started
     there");
   - never seen, or cancelled: cancelled there (confirmed), then started
     here once, through the launch gate as the automatic start it was.
   `GET /api/placement/unsettled` lists each waiting start with its one
   sentence, naming the device: **"Waiting to hear from mac-mini whether it
   started this"**, and the action `here`.
   Each round reads a record again once it holds it, and starts one here
   only from the state it just read: a person's Start it here, or a send
   that ended (a refusal its caller already ran here), meanwhile is never
   started here a second time. A start settled there is kept a week as
   `there`.
   Disk errors after the computer answered are bookkeeping: they never decide
   where it runs. Placed there stays placed; never seen, or refused (4xx),
   with a record that can't be cleared answers unknown, and a round runs it
   here once. A start placed there is marked `there` on disk before
   anything else (the computer's list is refreshed after), so a restart in
   between still finds it.
4. **Start it here.** `POST /api/placement/unsettled/{id}/here` (this
   computer's own UI, CLI or agents) starts it here now. The computer is told
   to cancel the create when it answers again. If it had started there
   after all (the create reached it before the cancel), both run: the
   decision log says "It had started on mac-mini after all: it runs there
   and here; close one". Nothing closes either copy by itself.
5. **An older computer** (no request route, 404) is asked for its session
   list instead: listed = placed there, but only for a name it did not
   list before the create (read before it: `place_held` already picked a
   name the computer did not list; `place_create` and the gate hook read the
   list first). With no list from before, its list is not trusted. Not listed can't be cancelled
   there, so the start waits for a person (Start it here); it is never
   started here silently. When a person starts it here, the computer is
   checked once more when it answers: listed then = both run, said as
   above.
6. **One computer**: nothing is forwarded, nothing is written, nothing is
   asked over the network (settling reads an empty file).
7. **A restart here mid-send.** The record is settled by the rounds; the
   start's owner finds the session it became. An idea notes the title its
   start was sent as (`trying`) before the create, and `reconcile` gives a
   claimed idea with no session that session (`start_outcome`: there, here,
   or not known yet: then it stays claimed), never puts it back in line
   while it may run. Only a start made since the idea's `started_at` is
   matched: an older `there` record of the same title (kept a week) is
   another start's. A schedule spends its slot on disk before it fires,
   and a follow-up check turns "checking" before it starts, so neither
   fires again after a restart (the run record or the check then lacks its
   session).
8. **A store that can't be read** (no free file handle, a lost
   permission, a damaged file) is not an empty store: nothing is written
   over it. Missing = empty. One plain sentence names the file, in the
   decision log (`place.store`, once an hour) and in every answer. The
   receiver answers `GET`/`POST …/requests/{id}` `{state: "not_known",
   error}`, which the sending side treats as no answer (never "never
   seen"); the start waiting on it shows that sentence. A session send
   (`send_session`, `send_files` with a note) is refused (503
   `placement_store`) before anything is pushed or sent;
   `GET /api/placement/unsettled` answers 503 with it. A file that is
   **damaged** (not valid JSON) heals by itself once its last change is
   older than anything in it is kept (30 days): it is moved aside as
   `<file>.damaged-<time>` (kept) and the store starts empty. A file that
   merely can't be read is never moved.

A forwarded create (`placement_apply.forward`):

- translates the repo to the target's own checkout
  (`/api/repos/find?url=https://<key>` there);
- strips everything local: `profile_id`, `launch_args`, the account, fences,
  the playbook;
- falls back to starting HERE on a refusal or any error before it is sent,
  and says so; a create that got no answer is settled by its request id
  (above).

### A start that carries its route

SPEC §13.1 step 1 for a **route's own session** and an **Incoming ticket's
session** (T-111): when this computer has no room, they start on another
computer of yours as ideas do. They go through the same `place_held`, with
the same rules (only a computer switched on to take sessions, with the
project there, with room; an automatic start only) and the same request id
and settling as above. What is added is what the start carries:

- `route_start` (`placement_apply.route_block`): the route as plain data:
  `{v: 1, plan: {id, name, steps}, start_at, subject, by, start_on, seeded,
  no_prompt, note, auto}`. No credential and no path of this computer.
- `ticket` (Incoming only): `{source, id, name, url, repo_url, branch,
  attachments, branch_here, red_zones, follows}`: what the session and the
  rules need of the ticket. The prompt was built here from the ticket; the
  tracker's credentials never leave.
- `plan: "carried:route"` with a route: a MindFlock that knows `plan` but not
  `route_start` refuses the create (no such route) instead of starting the
  session without its route. A computer whose report lists no `starts` is
  not sent one at all ("mac-mini runs an older MindFlock that can't take a
  start with its route yet").

**On the computer that receives it** (`session_create.create_requested`,
only for a create placed by one of your linked computers;
`placement_apply.receive_carried`): the route is checked as a saved route
is (its stops, the stop it starts at, the route's own pre-checks against
the translated folder), then armed on the session's name **before** the
session is made, inside the create's receipt, with the route's id noted on
the receipt. A refusal (4xx) of the create cancels that route. A route
without a linked sender is refused (400 `not_placed`). A name with a route
already waiting is 409 "a session named … already exists", so the sender
steps past it. The 202 says `route: {plan, flight, carried: true}`.

**Exactly once.** The sending computer arms nothing until it knows where the
start runs:

| What happens | Where the route flies |
|---|---|
| It starts there and answers | there only; `flight_driver.start` answers `{placed: true, id: ""}` |
| The answer is lost | asked by its request id: started → there only |
| The other computer restarts after arming, before the session | its receipt answers never seen; the cancel cancels the route it armed (`received_cancel`); started here once, the route armed here (`_run_here`) |
| The other computer restarts after making the session | its receipt answers started (the session exists): there only |
| This computer restarts mid-send | the record is on disk (`sending`); `settle_once` asks by its id |
| The other computer is full (409) | refused: its armed route is cancelled; here, armed here |
| A late create after the cancel | refused there (cancelled id): nothing armed there |
| Both sides settle at once, a person presses Start it here | one claim per record (`_take`): once |

**What stays here, always**, with the reason in the decision log and in the
answer (`place_held_why`):

- a route with a Ticket stop on a ticket ("only this computer signs in to
  the tracker"), a Call stop with headers ("may hold a secret"), a Listen or
  Someone stop ("waits … for a call to this computer");
- a ticket with files attached (downloaded here after the start), a
  repository with no remote address, its branch already holding work here, a
  follow-up on a session here, red zones or Plan first set here;
- everything "What Auto keeps here" names (a branch, account or flags picked
  here), a person's start, an agent's, a worker.

**An Incoming ticket** (`POST /api/placement/ticket-start`,
`placement_apply.place_ticket`): the ticket pipeline asks before it waits for
room. The answer is `{placed: true, title, device, placement}` (it started
there: the pipeline starts nothing here, records the ticket and does the
tracker's write-back — moving the ticket, saying who is on it — itself,
once, from this computer), `{placed: false, unknown: true, waiting}` (start
nothing now; the next scan asks again) or `{placed: false, reason}` (start it
here). Asks for one ticket run one at a time; an ask whose start already
went somewhere gets that answer again (a lost answer never becomes a second
start). A ticket start settled here is never made by the server: it goes
back to the pipeline (`returned`), which starts it on its next scan.

**A ticket's effort level and launch flags** travel with its start only
through a strict allow-list (`core/placement_flags.py`), or the ticket stays
here and says why ("it has the launch flag --settings, which may hold
something only this computer has"). The pipeline sends its effort rung and
its agent command (`claude --model opus`); the create sent there has the
program bare and `carried_launch: {v: 1, effort, flags}`. The rung is sent,
never its flags: the computer the session runs on translates it for its own
CLI and decorates the prompt for it, once. Flags travel only when the
provider's own data names them (its model flag, its effort flag with one of
its levels) and the value is a plain name: no path, web address,
`NAME=value`, leading dash, control character or value over 80 characters;
`--flag=value`, bundled short flags, a stray argument and any other flag keep
it here. The reason names the flag, never its value. Permission-lowering
flags (the provider's skip-permissions flag, or one named like it) are never
carried and keep nothing here: the create there applies that computer's own
default launch flags (Settings → Agents, synced between your computers),
so its own setting decides. This computer's default launch flags are not
sent for the same reason. The receiving computer checks everything again
with its own provider data and refuses (400 `{code: "bad_launch", field:
"carried_launch"}`) instead of trusting the sender, so the sender starts it
here. A computer whose report does not list `launch` is skipped ("mac-mini
runs an older MindFlock that can't take a start's effort level and launch
flags yet"); a ticket with neither still goes to it. A ticket start settled
here goes back to the pipeline, which applies the same effort once.

**Every other automatic start** (a scheduled or triggered route, an idea) is
held to the same allow-list: its agent command, and one an agent stop of its
route names. The command goes bare with the flags that may travel, or the
start waits here and says why; the receiving computer checks both again.

### Per-repo pins and hints

These live in `placement.json`, in this computer's config directory.
`settings.json` is not used because settings sync would copy it to every
computer. Each rule has:

- `pin`: "here" or a device key;
- `stays`: the data never leaves this computer;
- `gpu` and `heavy` hints;
- `creds`: extra credential names (`vpn:corp` matches a computer tag);
- `prefer`: a device key.

Other computers see a computer's "stays" rules and hints in its report, but
**only this computer's own rules decide its choices**. A peer's "stays" means
only "that computer does not send this repo's work away". It never excludes
this computer, and a peer's pin, prefer or GPU hint never steers where this
computer starts work. Edit the rules in Settings → Your computers → Placement.

### What Auto keeps here

A create that asks for something only this computer can honour stays here.
The reason says why ("Auto → this computer: it continues a branch of this
checkout"). That covers `continue_branch`, `base_ref`/`base_branch`,
`in_place`, `init_repo`, `provisioned`, a `fence`, a `playbook`, non-empty
`launch_args`/`extra_launch_args`, `profile_id` and `profile_model`, and an
agent's `only`/`keep_out` fence. An empty `launch_args` (the New dialog always
sends one) asks for nothing.

The check lives in `task_for` (`kept_here`), which every path goes through:
the create, `POST /api/placement/decide` (so `spawn_session(device="auto")`
and the New dialog's preview line say what the create will do; both send the
same fields), and the gate. Another computer is then excluded with "can't take
it: …".

### Which computers are candidates

Only the person's own **linked** computers (`remote.is_linked`: paired by a
pasted token, or on this computer's "Your computers" roster in the same fleet).
A gate-off MindFlock that merely shares the tailnet is reachable but never a
candidate. That holds for the report exchange, the computer lookup, scoring
(`is not one of your linked devices`) and `forward()` (`409 not_linked`). Peer
links (`backend/peer`) are a separate system: they never enter
`remote._DEVICES`, so they are never candidates.

### Steering remote sessions

- **A person**: the proxy already makes a remote session as steerable as a
  local one in the rail, Decisions and the phone.
- **Agents**, `send_message` and `get_session` to `<device>::<title>`:
  - a session started by an agent: as before, only its origin may act on it;
  - **new**: a session that placement **put there**, by Auto or a move,
    accepts **status and message** from any session on the computer that
    placed it, as it did before it moved.
- **Close** stays with a person, or with the origin agent.

How the grant is checked:

- The receiving computer records the placer from the **link's** identity
  (`remote_origin.note_placed`, via a context variable), never from the
  payload.
- The record is pinned to the session's creation time, so a later session
  with the same title inherits nothing. No record is written without a
  session to pin to: a placed create the target queues (waiting for memory)
  carries its link in the launch queue, and its record is written when that
  create is made — never if it isn't. An unpinned record grants nothing.
- Verified over the tailnet means steered only over the tailnet.
- The sender checks `placed_out`.

### Moving a running session (live handoff)

`placement_handoff.move` runs these steps:

1. **Checks.** It must be at a turn boundary: not mid-turn, not asking, no
   queued prompts, no running background job, and no text typed into its
   prompt box and not sent (the provider reads the box, `input_draft`). It
   must not be flying a route, pinned, or fenced (a fence holds only on this
   computer): its red zones, a fence a worker order set (also one kept for a
   folder not made yet), or membership in a team run. No move starts while a
   move cut short by a restart is still being resolved. A session waiting
   its turn in a worker order, paused, or whose agent never started is not
   offered (409 `not_running`, with which of those it is), because a moving
   session's agent never launches. An automatic move also needs that nobody
   is looking at it.

   **Asleep or waiting for memory moves without its agent.** Memory pressure
   makes exactly these sessions (the ladder's steps 1 and 2), so they may
   move (`placement_handoff.dormant`). Nothing of theirs needs a live
   process: the snapshot reads git, there is no prompt box to hold unsent
   text and no agent process to serve a port, and the copy there launches
   its own agent. No turn can be under way, so the turn-boundary check only
   asks that the session is listed. What waits for it, its queued prompts
   and unread messages, travels at the end of the brief ("While you were
   asleep on the other computer, this arrived for you…"), each one whole:
   nothing a person or agent wrote is cut or left behind by a move. So a
   move is refused before anything is sent (409 `too_much_waiting`) when
   more than 50 unread messages wait for it, or its queued prompts and
   unread messages come to more than 100,000 characters together, or to
   more than 100,000 bytes (multi-byte text counts more), measured as the
   text that travels for its state ("asleep" or "waiting for memory").
   The brief becomes one prompt, held to 100,000 bytes, the house cap on a
   generated prompt (`session_handoff.FIRST_PROMPT_MAX_BYTES`). After the
   snapshot and **before anything is sent**, the whole first prompt (the
   brief, what was restored, what waited, the conversation's summary, and
   the continued line that may take its place there) is built from what is
   read then and measured in bytes (`placement_handoff.first_prompts`,
   `first_prompt_refusal`). Two parts are known only once sent, so the
   measure allows for their longest: why a conversation did not travel
   (cut to 300 characters) and, the bundle way only, the two file lists
   the bundle and the device produce (left out as secrets, executable bit
   removed; about 20 KB together). Too long is refused there (409
   `too_much_waiting`, "its first prompt would be … bytes"), with nothing
   sent to the other device: no patch, no branch, no conversation, no
   create.
   A session refused this way is remembered for an hour, or until what
   waits for it changes: meanwhile an automatic move (offload, wake it
   there) does not pick it (`checks(auto=True)` refuses it and
   `stays` says "too much waiting for it to carry"). A move by hand
   measures again each time.
   The prompt is measured again, exactly, right before the create, and the
   receiver holds to the same limit and refuses, never cuts: a create over
   it is answered 413 `{code: "too_long"}` before anything is made, and a
   continued line over it is not used (the copy keeps its whole brief).
   Either refusal comes after the transfers went: the move rolls back and
   asks the device (the abort, with `{transfers: [id]}`) to drop what it
   sent for this move. The device removes from its inbox the patch, the
   bundle and the conversation files this device sent, unless a session
   there works in one; nothing was made there, so nothing else is left.
   A branch pushed to its remote the git way stays pushed. A device on an
   older MindFlock keeps the transfers in its inbox (Files received),
   where its inbox clean-up removes them later; the move's `cleanup`
   says so. Nothing is taken off the original on any refusal.
   A queue or inbox that can't be read refuses it the same way. Woken
   here, it reads them; or shorten its queue and move it then. Once
   the move is done the carried ones are taken off the original (queue
   items removed, but only one whose text is still what the brief carried;
   messages marked read), and its launch-gate wait and sleep record end.
   At step 8 the move stays here if its agent started meanwhile, if a
   prompt or message arrived that the brief did not carry, or if a queued
   prompt it carried was edited. A session asleep since the
   computer was turned off moves only by hand (409 `boot_asleep`): only a
   person wakes it.

   While it moves, its queued start keeps its place in the launch gate:
   the gate does not try a start whose session's input is held (a move
   out, or a copy still being received), and a start refused because a
   move began between its admission and its launch goes back to the head
   of the queue instead of being dropped. The gate uses one test for both,
   the input hold: a held start is skipped, so it never blocks the starts
   behind it, and a refused start whose hold has already ended goes back
   behind the others rather than at the head. A move that is done cancels
   it; one that rolls back finds it still waiting, and it starts here
   once, when memory allows.

   **What can't be checked is never assumed.** When the fence can't be read,
   or the agent's CLI can't read its prompt box (or the read fails), the
   check fails closed: an automatic move doesn't happen (409 `unchecked`),
   and a manual move answers 409 `{code: "unchecked", ask: true, unchecked:
   [...]}` with "Couldn't check … Move it anyway?". The Move dialog shows that
   question with a **Move anyway** button, which sends the move again with
   `unchecked_ok: true`; the re-check at step 8 then lets the unreadable box
   pass too, for that manual move only. The same question comes up, as a
   toast with **Move anyway**, when you accept an overload proposal ("Move
   it") or press **Move it back**. `unchecked_ok` counts only from the
   person at this computer (`auth.privileged`: a local browser, the desktop
   app, a credential): it is ignored from a guest link, from any request
   relayed by another computer, and on every automatic path. The one relayed
   exception is Move it back from the computer the session came from, over a
   verified (pinned-key) link, to itself: that computer sends it only after
   its own person said Move anyway there.

   **Which agents can move by themselves.** Only those whose prompt box
   MindFlock can read: Claude Code, aider and goose (the box readers are in
   `backend/providers`: Claude Code's own, and the `input_prompt` config
   field, set only from the real CLI's screens; docs/providers.md). Every
   other agent moves only by hand, after Move anyway
   (`GET /api/placement/movable-agents`).
   **Input then waits** for the whole move: one server-side hold
   (`core/input_hold.py`), checked by every path that types into an agent
   (see "Input during a move" below).
2. **Snapshot** the working tree without touching it: a dangling commit of
   tracked and untracked files, not ignored ones. Names are read with `-z`
   and `core.quotePath=false`, so the secret filter sees the real path even
   under a non-ASCII folder. Secret files stay **here**: `.env*`, `*.pem`,
   `*.key`, `id_rsa*`, `id_ed25519*`, `.npmrc`, `.netrc`, `.pypirc`,
   credentials files, `*.p12`/`*.pfx`, kubeconfigs, and anything under
   `.aws/`, `.ssh/` or `.kube/` (`send_files.classify`). They are dropped
   from the snapshot with **literal** pathspecs (`git --literal-pathspecs`),
   so a name like `[ab].pem` or `:(exclude)a.key` means that one file.
3. **Size.** Uncommitted work above 50 MB (`MINDFLOCK_HANDOFF_MAX_MB`) is
   refused before anything is hashed or built: the size is measured from
   the files on disk (`git diff --name-only` and the untracked list, secrets
   left out). The patch is checked against the cap again once built.
4. **Patch** (`git diff --binary HEAD snap`) sent as a file transfer, sha256
   checked.
5. **Branch.** Pushed to the shared remote, or sent as a bundle.
6. **Start** on the target with `handoff {id, transfer, tree}`:
   - the target starts it now or refuses it (409): a handoff is never queued,
     because a queued create would outlive a rollback. A sender that gets a
     queued answer anyway rolls back;
   - the target applies the patch when its worktree is ready, before the
     agent launches;
   - the patch is looked up **by transfer id** in its inbox, never by a path
     the request names;
   - the agent launches **with its input held** from the create on: its brief
     is never seeded into the launch. It is **parked** in its prompt queue
     (held, switched off) before it is queued, and tagged with the move id
     (the queue item's id is written on the move's record). Neither a new
     prompt nor the queue's switches start it. Only the release for this
     move id, from the sender, ends the hold and unparks the brief (a brief
     a worker order parked stays parked);
   - the target writes the move down (`placement_received.json`,
     `MINDFLOCK_PLACEMENT_RECEIVED_FILE`). After a restart there the hold
     comes back from that file before anything can type, so a restart never
     lets the brief drain into a second agent. The record is bound to the
     copy by its **creation time** (as `remote_origin` binds its records):
     a session a person makes under the same name after a restart is never
     taken for the copy, never held and never closed by an abort. A copy
     whose session did not come back (the restart came before it was saved)
     is closed there, its brief removed (`move.orphan_closed`) — but only
     when that is certain, for its agent's tmux session and its shell's
     alike. Absence from
     this server is not proof (two servers can share one config dir), so
     the saved sessions in `state.json` are read first: another server
     holding the copy leaves it alone, and a different session saved under
     that name ends the record without touching anything. Then the tmux
     session of that name must have been started in the copy's own folder,
     after the move began. Anything less certain kills nothing: its brief
     stays parked, its hold ends, and a To-do says which tmux session to
     check (`move.orphan_unsure`). The sender, which sees "no such move" for
     the same wait as silence, rolls back;
     The same check runs before the next copy takes its name, so an agent
     an interrupted move left in tmux never stops that copy from starting.
     A copy whose agent could not start tells its sender why.
   - a copy's agent still **launches** while it is held, even when its
     launch comes later (a terminal reattach, a revive): its prompt is
     empty, so the launch types nothing, and its input stays held. A handoff
     create is never deferred behind a worker order (its sender waits for
     the launch);
   - `GET /api/placement/handoff/<move id>` (this computer, or the computer whose
     placement made the session) says `ok` only once the tree matched AND the
     agent launched.
7. **Proof.** The returned tree hash must equal the snapshot's, compared here.
8. **Re-check here, right before the close**, read live (the agent's screen,
   its queue, its mailbox; not the sessions snapshot, which lags): still at a
   turn boundary, nothing queued, no unread message, no unsent text in its
   prompt box, and the same tree and HEAD. Otherwise the move stops and the
   session stays here.
9. **Close here.** "Closing" is written down first. The worktree is kept.
   The close's answer is checked: if it failed, the copy there is closed and
   the session stays here.
10. **Release.** `POST /api/placement/handoff/<move id>/release` ends the
    target's hold, so its agent starts on the brief. Only now are there
    never two agents on one branch. Then log `move.done` and emit
    `placement.moved`. The release is tried six times over about a minute;
    if none lands, the warning says the brief waits there **parked** and does
    not start by itself, and says to resume that queue on the target.

Any failure before step 9 closes the half-made session on the target and
leaves this one untouched (`move.rolled_back`, "nothing lost"). The rollback
asks the target to abort **by the move's id**
(`POST /api/placement/handoff/<move id>/abort`, the sender only): the target
closes the copy it made for this move, even when its name never came back,
and returns the prompts a person queued on it meanwhile; they are added to
this session's queue. The brief is left out **by its tag**, not its text, so
a footer added there never turns it into a prompt here. **Nothing is ever
closed by name**: a target that answers `gone` (it has no record of this
move: it settled the copy itself, or a person closed it and may have made a
new session of that name) or doesn't answer is left alone; a copy still
there is held by its record and parked with a To-do when it expires. The
target, for its part, closes only the session with the copy's creation
time; with no session of that name here it runs the orphan check below,
never a blind drop. After step 9 nothing is rolled back, because that would
leave the session nowhere. A release that still fails is reported as a
warning; see "Expiry" below. The source's queue is never switched off, so a
moved session reopened from Recently closed works as before.

A move is always cleaned up: whatever ends it (done, refused, an error, the
task cancelled by a shutdown), the hold ends and the move leaves the list. A
move cut off by a cancel is written down and resolved like one cut off by a
restart. A written-down move leaves the file only once it is **resolved**:
a shutdown that cancels the resolve keeps it for the next start.

Moves under way are written to `placement_moves.json`
(`MINDFLOCK_PLACEMENT_MOVES_FILE`, `core.placement_moves`). The same file
keeps the finished moves (the newest 100), the open proposals to move, and
the cooldowns (not the same session again within 30 min, one automatic move
per 5 min), so "Move it back", a proposal's card and the cooldowns survive a
restart. A move a restart resolves as done is offered "Move it back" too.
Cooldowns already over are dropped when the file is read; a missing or
unreadable file reads as empty. Each write reads the file, replaces its own
section and writes it back through a temp file of its own, under an OS lock
on `placement_moves.json.lock`, so two servers on one MindFlock home take
turns instead of overwriting each other's write. The file is read before this process
first writes it, so a move started soon after a restart never drops an
older one, and new moves are refused until the older ones are resolved.
After a restart mid-move each one resolves to:

- **done**, when "closing" or "closed" was written and the session is gone
  here: the copy there is the one that lives, and it is released;
- **rolled back** otherwise: the source stays and the copy there is aborted
  by the move's id (written down before the create, so a crash before its
  name came back is covered too).

### The same session on the other computer

The copy is not a new session. The create sends the session's `lineage_id`
and `placed_by: {from, reason, auto, kind}` (`kind`: `memory`, `cpu`,
`short`, `you` or `back`, from `remote.move_kind`), and the copy is created
with that `lineage_id` and `moved: {from, reason, at}`, `from` being the
computer the link names. Both persist with the session and ride on its row.
Until the original here is closed, the merged list leaves out the copy there
(`remote.without_arriving_copies`), so the session keeps one row; after
that its row is under the other computer, its `moved.label` reading "on
mac-mini · moved for memory". Anything that points at the session follows
the `lineage_id` (docs/web-api.md, "Identity across devices").

### Input during a move

One hold per session (`core/input_hold.py`) covers both ends: the source for
the whole move, and the copy on the target from its create until the
sender's release. Every path that types into an agent checks it:

| Path | While held |
|---|---|
| `POST /send` with a prompt (desktop, phone, voice, Hub) | **queued**: 200 `{queued: true, moving: true}`. The text waits in the session's queue; on the source the move then stops at step 8 and the session stays here with the prompt still queued, on the target an abort brings it back to the source's queue |
| `POST /send` keys, Enter, dictation (`submit: false`) | 409 `{moving: true}`; nothing typed |
| `/answer`, `/wake`, Send now on a queued item, rename | 409 `{moving: true}` |
| Terminal websocket (desktop, phone, guest) | keys dropped, with a read-only notice |
| Shell websocket (the session's terminal tab) | keys dropped, with a notice |
| Pause, resume, revive, sleep, change profile, close, delete, send to another computer, move to another repo | 409 `{moving: true}` |
| Any relaunch of the agent (resume, revive, wake, a profile change, a terminal reattach, the queue's own relaunch) | refused: "being moved between computers — it starts once the move is done"; a live agent is still attached for viewing |
| Escape into the agent | not sent |
| Queue drain, mail delivery, schedules, model downshift, window refresh | wait (the drain skips the session; mail delivery keeps its claim) |
| Autopilot (commit, push, the end-of-turn note) | skips the session until the move ends |

Every other path that reaches an agent goes through these: routes and team
runs only queue (the drain waits); verify, the review loop and mail reach the
agent through the held send helpers; the trust-prompt dismissal at launch
belongs to a launch, which is refused; scrolling only moves the view.

**Keystrokes typed during a move are dropped**, with a read-only notice in
the terminal: they are not queued and not replayed afterwards. A prompt sent
from the box (desktop, phone, voice) is queued instead, as above.

What the person typed is never lost: the phone puts its text back in the box
on any refusal and says "Queued for X — it is moving to another computer" on
a queued answer; desktop voice dictation stops with the words that were not
typed in its caption.

**Expiry.** A copy on the target that is never released (the sender died,
the release was lost) is not stuck: after 15 minutes, checked on every read,
its brief is **parked** first (held, switched off) and only then does its
hold end. The brief never starts by itself. A To-do on the target says
plainly: "the original may still be running on <computer>; check there before
you resume it" (`move.expired` in the log). The record is kept, marked
expired, for 7 days: a sender that comes back can still release it (it had
closed its own: the brief unparks and the To-do closes) or abort it (its
recovery closes the copy, and the To-do closes). An expired record whose
copy still lives here is kept past the 7 days.

**A late abort never closes a copy you took over.** Once the hold has ended
(expired, cancelled, unsure), an abort is refused (409 `in_use`, nothing
closed) when its brief was sent to its agent, its queue was resumed, anything
was typed into it (through MindFlock, or straight into its terminal: a tmux
client's keys, or attaching one, move its tmux session's `session_activity`
past the hold's end — the agent's own output, such as a spinner or a status
line redrawing an idle screen, never does), or its files changed since it
arrived; anything that can't be read counts as
taken over. The sender then closes nothing, and says plainly that the
session now exists twice, here and there (its rollback message, and a
To-do). An abort that may go ahead first takes the input hold again (the
record is `closing`), looks once more under it, and only then closes the
copy; a close that fails, or never finishes within 2 minutes, gives the
record and its input back.

**Cancel move.** A copy still held for its sender shows "arriving from
<computer> · Cancel move" on its rail row and an "Arriving from …" strip on
its tile. The row's `handoff` field is `{receiving: true, from, since,
closing}`; `closing: true` while its sender's abort is closing the copy (the
record is `closing`, up to 2 minutes): Cancel move is not offered then, and
a cancel is refused with 409 `{code: "closing", error}` ("<title> is already
being closed here: <computer> took the move back, and the original stays
there"). Cancel move (`POST /api/instances/<title>/handoff/cancel`, the
person at this computer only) parks its brief, frees its input at once, and
leaves a To-do saying the original may still be running on <computer>
(`move.cancelled`). The sender learns it the next time it asks: a sender
still checking the copy (or re-checking right before its close) rolls back,
and the copy closes, since it is untouched; a sender past its close gets
its release refused, and its warning says the brief waits there, parked.
While the sender is closing the original (the row's `handoff.closing`), it is
too late to cancel: the rail row and the tile say **closing…** in place of
Cancel move, and a cancel refused with 409 `{code: "closing"}` shows the
server's own words.

One record that can't be read (a bad field) is dropped on its own, with a
`move.record_dropped` line, and its hold freed (its brief stays parked); the
other records are still settled. Its sender, asking about that move now, is
told "gone" and closes nothing, so when a session of that name is here a
To-do (once per record, key `handoff-dropped:<move id>`, replacing its "may
still be running" To-do) names it and the computer it came from and says a
moved copy is parked here: open it, check the computer it came from, then
close this copy or resume its queue. A copy whose create failed after the hold
began, or that was replaced by another session of that name, has its record
dropped on the next read.

"Move it back" (Undo) is the same protocol in the other direction. The
target accepts it over the link only to send the session back to the computer
that placed it there.

### The conversation

A moved Claude Code session **carries its conversation** there, and its
copy is told "Conversation continued." only once the agent there shows it
really resumed it (below). A Codex session continues from a summary until
owner experiment E3 has been run. Which agents carry is each provider's to
say (`CodingProvider.device_carry`: the module with its `conversation_*`
functions, `backend/providers/claude.py` and `backend/providers/codex.py`);
`core/session_handoff.py` names no agent. Proven offline in
`docs/notes/spike-resume.md` (A0 for Claude, B0b for Codex).

- **What travels.** The session's current conversation (its thread marker's
  id): the transcript `projects/<slug>/<id>.jsonl`, its todos
  `todos/<id>-*.json` and its rewind history `file-history/<id>/…`, read from
  the config dir the session's account launches with. They are copied to a
  temp folder (what was there at that moment), hashed, and sent with
  `send_files.transfer` over the device link, SHA-256 per file; the
  receiver's finish checks each one. Never a login: `.credentials.json`,
  `.claude.json`, `auth.json` and anything `send_files.classify` refuses are
  left out by name in any folder, and checked once more right before the
  send. Nothing of it goes into a log line. The transfer is marked
  private: the receiving inbox keeps its files 0600 in 0700 folders from
  the first byte written and never opens them up (ordinary received files
  are still 0644 in 0755 folders). On Windows neither mode means anything:
  the inbox inherits the access list of the user's profile folder.
- **Codex: not yet.** A copy of a Codex conversation without its hidden
  reasoning has not been tried with a real account (E3), so a Codex move
  sends nothing of the conversation and continues from a summary: "a Codex
  conversation is not moved to another computer yet: a copy without its
  hidden reasoning has not been tried with a real account". A target
  refuses one too. The code that carries it stays, behind one constant,
  `codex.E3_CODEX_COPY_PROVEN` (off; its tests turn it on). With it on:
  the one rollout `sessions/YYYY/MM/DD/rollout-<stamp>-<id>.jsonl`
  of the session's `CODEX_HOME` travels, **without its `reasoning`
  records** (`codex.carried_bytes`): Codex resends the earlier turns'
  encrypted reasoning, and another organization refuses it
  (`invalid_encrypted_content`). Which account the other computer signs in to
  can't be told from here, so the copy never carries them: the visible
  conversation, tool calls and results continue, the hidden reasoning of
  earlier turns does not. Only that one record shape is removed (a
  `response_item` whose `payload.type` is `reasoning`). If anything in the
  copy still holds `encrypted_content` or an item of type `reasoning`, at
  any depth, after that (a `compaction` item, a `compacted` record whose
  history holds reasoning: what a compacted conversation writes), or a line
  that might hold one can't be read, the conversation stays here and the
  move continues from a summary: "its Codex history holds hidden reasoning
  that can't be removed safely (a compacted conversation)…". The target
  checks the same rule again before it places anything. The SHA-256
  checks are of the bytes that travel; the "changed while it moved" check
  below is of the original. It is placed in the same date folder of the
  target account's `CODEX_HOME`, and the copy launches `codex -C <its
  folder> resume <id>` (without `-C`, Codex stops on a "Working directory"
  question that defaults to the old computer's folder) for as long as its
  thread is that conversation. The folder is the launch's own, so a session
  whose folder changed after it arrived resumes where it is now; a relaunch
  that names no folder passes the pane's (`"$PWD"`). The note that says so,
  `<session>.codex-moved` beside the thread markers, holds only the id: a
  restart keeps it, and a rename moves it with the markers.
- **Size.** At most 64 MB together (`MINDFLOCK_CONVERSATION_MAX_MB`) and
  2,000 files. Above that the session moves with the summary.
- **On the target**, once the work matched and before the copy's agent
  launches, the files are looked up in the inbox **by transfer id**, and
  only a transfer the move's own sender sent is used or removed (compared
  as an abort's discard compares it: the sender's inbox folder, and a
  transfer over a verified link only for a move that came over one). They
  are hashed again, and placed under the config dir of the account the copy runs as:
  the transcript at the **target worktree's** slug (the CLI tells the agent
  its new folder by itself). Names come from another computer, so anything
  that is not one of those shapes in full (`..`, an absolute path, another
  conversation's files, a login file, a trailing newline) is refused, and
  so is a name some of the person's computers can't hold: a Windows device
  name (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`, with or
  without an extension, any case), a trailing dot or space, a control
  character, or two names that differ only by case. A link on the way
  below a history folder is refused too (the history folder itself may be
  a link: a shared history). A file of the same name already there is never
  overwritten: an identical one is left as it is, a different one is kept
  beside it as `<name>.kept-N`. Placing goes in three steps: (1) the undo
  plan (each file's temp name, its `.kept-N` name, the folders to make) is
  written to `<session>.carry-plan` beside the thread markers and flushed
  to disk; (2) every file is written as a temp file beside its place and
  checked against its SHA-256; (3) only then the renames, the transcript
  last: an old file first gets its `.kept-N` name as a second name (a hard
  link, or a copy where links are not offered) and stays where it is, then
  the new file replaces it in one step. At every moment either the old
  file or the new one is in place. Once all is placed, the plan is no
  longer one to undo at start (below). Any
  doubt undoes it from the plan at once; a crash leaves the plan, and the
  next start (a plan whose process is gone), the next abort or the next
  placement for that session undoes it: the old files back, nothing else
  left. A placed file gets the permissions the CLI gives its own files
  there (the file it replaces, else another file in that folder, else
  0600). The inbox copy is removed either way. When it is whole, the plan
  becomes the record of the placement (`<session>.carry-placed`, the move's
  id in it) in one rename: what an abort of that move undoes. When the
  sender releases the copy, the record is marked kept and is never undone.
  The record stays until the next placement for that session replaces it,
  so a late undo of an older move (one that waited for the lock) never
  touches the files of a newer one. An undo from the move's own record
  (no record on disk) removes or replaces a file only while it still has
  the bytes that move wrote. Placing and undoing one session's conversation
  take one lock (`<session>.carry-lock`, `flock`): never at the same time,
  across threads and across two servers on one home; the kernel frees the
  lock of a process that died. An abort first marks the move aborted
  (`<session>.carry-abort`), then waits for the lock (up to 60 s, then it
  finishes in the background; the orphan sweep never waits). A placement
  reads that mark under the lock before its first change to a file that
  was already there, and stops. After an undo, the person's old file is
  back under its own name; if the copy's agent wrote to the placed file
  meanwhile, that file is kept as a new `.kept-N` first. The plan keeps
  the start time of the process that wrote it, so a pid that another
  process took since does not keep a crashed plan from being repaired at
  start. Then the session's thread
  marker names the id, and its first launch there is `claude --resume
  <id>` (Codex: `codex -C <folder> resume <id>`). Which id that launch
  resumes is kept on disk (`<session>.claude-moved` / `.codex-moved`
  beside the thread markers), so a restart of the target between the
  placement and the first launch still resumes it.
- **What the copy is told.** The sender writes both lines; the target
  queues the one that applies. "Conversation continued. You were moved from
  studio-laptop to mac-mini to free memory. Your files and branch are
  unchanged. Continue." (plus the files left behind as secrets and what
  waited for an asleep session), with the transcript's place named in case
  the agent lost it later. That line is queued only on **proof that the
  agent there resumed it**: building a resume command is not proof. The
  proof is the provider's runtime sign (`moved_resume_seen`): for Claude
  Code, its own list of live sessions (`claude agents --json`, the same
  probe as the activity signal) names the carried conversation's id —
  `--resume <id>` keeps the id, and a resume that finds no transcript
  exits. Claude Code lists only the sessions of its own config dir, so the
  list is asked with the `CLAUDE_CONFIG_DIR` the copy's agent was launched
  with: the account its tmux session's launch record names, else the copy's
  stored account; the person's own login is asked as before. Each config
  dir's answer is cached apart. The target waits for it up to 45 s
  (`session_handoff.RESUME_PROOF_WAIT_S`) after the copy's agent launched,
  and never past 165 s after the copy was armed here (the sender's 180 s,
  `VERIFY_TIMEOUT`, less `PROOF_MARGIN_S`, 15 s): a slow start here ends in
  the summary, not in a rollback of a good copy;
  meanwhile it answers the sender "pending" and the move shows "waiting up
  to 45 s for its agent there to show it resumed the conversation".
  Without the sign by then, or for an agent that gives none (Codex shows
  nothing before its first turn), or when its launch was not a resume of
  it, the copy keeps the summary brief and the sender records "summary"
  with the reason. The copy then has the summary, and the real
  conversation too if it did resume. The decision, once made, stands. Otherwise
  the brief starts "Continued from a
  summary (why)." and carries, after the move's brief, the conversation's
  focused summary (`session_handoff.for_session`). The move's result says
  which: `conversation` (`continued` / `summary`), `conversation_label`,
  and `conversation_reason`; `move.done` in the log too.
- **Falls back to the summary** when: the agent's provider does not carry
  (every one but Claude Code, and Codex until E3), no conversation is
  recorded, its transcript (rollout) is not
  found, it is too big, the send fails or a checksum differs, a name is
  refused, a Codex rollout still holds hidden reasoning after the strip,
  the copy there runs another agent or a provisioned launcher, the
  transfer is not the sender's, or its launch there was not proven to
  resume it.
  An older target ignores the conversation and queues the summary.
- **Nothing lost.** The original transcript is only read: it stays as it
  was. Right before the close here (step 8) every file sent must still be
  exactly what was sent, or the move stays here ("its conversation changed
  while it moved"). A rollback (the target's abort, or a copy closed as an
  orphan) first closes the copy's agent, and only once that agent has
  really stopped removes what was placed there, puts a kept-aside copy back (in
  one step, over the placed one), and clears the copy's thread marker. If
  the close fails, nothing is undone: the copy keeps running, held, on its
  conversation, its record keeps what undoes it (a later abort, the orphan
  settle at the next start), and the sender's rollback says "<computer> could
  not close the copy of <session> there: it keeps running there, held —
  close it there"; the original here is unchanged and takes input again.
  A close answers before the agent's tmux session is killed (the teardown
  runs after the answer), so the abort waits up to 15 s, off the event
  loop, until tmux answers that the session is gone. That wait and the
  lock wait (5 s) fit inside the sender's 30 s wait for the answer. If the
  agent is still stopping, or its stop failed, nothing is undone yet. The
  sender is told "<computer> was still stopping the copy of <session> there:
  its conversation is put back once it has stopped". The undo then runs in
  the background as soon as the agent is gone (it gives up after a day).
  The orphan sweep follows the same rule.
- **What was proven, and what was not.** Spike T-008
  (`docs/notes/spike-resume.md`) ran the real CLIs on ONE machine, with
  scratch config dirs standing in for the second computer and accounts, and
  a stub model API in place of the real one. Proven there: Claude Code
  resumes a transcript placed under another folder's slug (A0); Codex
  resumes a rollout copied to another `CODEX_HOME` with `-C <new folder>`,
  and a copy without its `reasoning` records resumes with the whole
  visible conversation and resends no encrypted reasoning (B0b). Not
  proven: any of it on a real second machine (owner experiment E2); a
  target signed in to a different Claude account (E1; the vendor warns
  that can answer 403); a real OpenAI account accepting the Codex copy
  without its reasoning (E3); compacted Codex conversations (the spike's
  rollouts had none; the shapes refused above come from reading Codex's
  source, not from a rollout); and whether the trust question Codex asks
  for the old computer's folder is answered like the usual one.
- **The same step, one answer.** The account switch (`limit_switch`,
  docs/accounts.md) never continues a Codex conversation on another
  account, because the copy without reasoning is unproven with real
  accounts (E3). A move to another computer holds to the same rule: until
  E3 is run, a moved Codex session continues from a summary.

Logins never move. Without its conversation, the agent there gets a
**brief**: the task, the last reply, what changed, and which files were left
here, then the summary.

### What never moves by itself

`placement_handoff.stays(title)` runs every check of an automatic move and
answers "" (it may move) or the few words This computer shows after
"stays:". The ladder never proposes or moves a session it names. Every
refusal is a 409 with one of these codes:

| Code | Stays: | By hand |
|---|---|---|
| `fenced` | it has a fence | refused |
| `not_running` | its agent isn't running | refused |
| `not_at_turn_boundary` | it is mid-turn | refused |
| `draft` | text typed in its box | refused |
| `in_flight` | at a running stop | refused |
| `pinned` | you pinned it | refused |
| `moving` / `recovering` | it is being moved / a move is still being resolved | refused |
| `switching` | its account is being switched | refused (asked once more right before the session is held) |
| `watched` | it's the one you're looking at | allowed |
| `in_place` | works in your own folder | asked: "Move it anyway?" (`ask: true`) |
| `moved_recently` | moved here in the last hour | allowed |
| `bundle_only` | needs the bundle path | allowed (arrives as its own folder) |
| `serving` | dev server on :5173 | allowed (its server stops here) |
| `boot_asleep` | asleep since the computer was turned off | allowed |
| `too_much_waiting` | too much waiting for it to carry | refused |
| `unchecked` | couldn't check it | asked: "Move it anyway?" (`ask: true`) |
| `target_refused` | that computer can't take it by itself | allowed |

`target_refused` is the move's own copy of the target rules (see "Which
computers may receive a move"): placement already applied them when step 3
picked the computer, and `move(auto=True)` checks them again against the
computer it was given. A computer with no capability report, unlinked, offline,
or failing a rule is refused, and nothing is sent.

### Overload: automatic moves

Two ways in. Step 3 of the ladder (below) proposes a move when memory runs
short or the CPU stays busy. fair-share, where it runs, also calls
`placement.offer_offload(candidates)` when the CPU has read overloaded for
180 s despite demotion; its candidates are heavy, slowed, background
sessions at a turn boundary. Either way, placement then:

- skips any session someone has open, any recently considered one (30 min
  cooldown), any with no better computer, and any that never moves by itself
  (`stays`, above);
- acts on Settings › Your computers › When this computer runs short, step 3
  "Move sessions to another computer" (`auto_move`: Automatically = on,
  Ask me = ask, Never = off):
  - **ask** (default): one proposal, a toast with "Move it";
  - **on**: moves at most one session per 5 min, announced with "Move it
    back";
  - **off**: logged only.

Moving a running session is the one thing here that could surprise you, so
the default is **ask**: one click, never silent. Accepting a proposal for a
session in your own folder (`in_place`) or one with something MindFlock
couldn't check asks "Move it anyway?" first (`{code, ask: true}`), and the
proposal stays until you answer. Accepting also checks the computer the
proposal named against the target rules again (see "Which computers may
receive a move"): it may have gone offline, run short on memory or gone on
battery since. If it fails them now, nothing moves, the answer is 409
`{code: "target_refused"}` with the plain reason ("Not moved: mac-mini is
on battery, so feat-x stays here"), and the proposal goes; **Move** still
sends the session anywhere by hand.

A proposal does not stand forever. It goes (logged as `move.expired`)
once it is older than the 30 min cooldown, once its session is no longer
here (known only from a session list that was read from disk and, since
the server started, has held a session: an empty list at boot, or one
whose `state.json` couldn't be read, drops nothing but the old ones), and,
for a proposal made because memory was short or the CPU busy,
once that episode ends (this computer reads fine again). This holds across a restart too:
the written-down proposals are checked the same way when read. **on**
moves only sessions
of an agent whose prompt box MindFlock can read (Claude Code, aider, goose;
the line under that setting names them); a proposal for any other agent
asks "Couldn't check … Move anyway?" when you press Move it.

A small watch of placement's own (`placement_offload.tick`, every 30 s)
covers the rest, memory first. **CPU**, on every OS: the ladder's CPU level
has read busy for 3 min and MindFlock's own sessions are a meaningful part
of the load (see "CPU: the same ladder"); the candidates are the same as
memory's, plus fair-share's heavy sessions where it runs, each measured at
half a core or more, ranked by the CPU each one used. A session fair-share
already offered is not offered again within the 30 min cooldown, so it is
never offered twice. Once you say no to a CPU proposal, no other is made
for CPU until the episode ends. **Memory**,
on every OS (fair-share never moves for memory): this is step 3 of the
ladder. It acts when the agents' own machine
has read *low* for 2 min and putting idle sessions to sleep cannot free what
it takes to get back over the low line, or at once when it reads *critical*;
the biggest movable session goes first. Candidates are idle sessions nobody
has open, sessions waiting for memory, and asleep sessions with a queued
prompt or an unread message (an asleep one with nothing waiting is left
alone: moving it frees nothing). Never for a reading that is short on
the Windows host's side only (inside WSL): moving a session would not give
Windows its memory back. Each change of decision is one `offload ladder: …`
line in the server log.

### Wake it there

An asleep session that gets a message while this computer's memory is tight
wakes on another computer instead of here (SPEC §13.1; step 1 of the ladder,
"launch on a computer with room", applied to a wake). `sleep.ensure_awake`
asks `placement_offload.wake_there` when all of these hold:

- the wake is for something that already waits for it: a message in its
  inbox, or a prompt in its queue (`sleep.THERE_WHYS`: the mailbox lane,
  `send_message` to a sleeper, and the queue drain). Paths that send their
  text only after the wake (a route step, a PR note, a prompt a person
  sends) wake it here;
- no person is at its terminal (a person's message wakes it here);
- memory on the agents' machine reads low or critical (not the Windows host
  alone);
- placement picks another computer for it under the target rules, it passes
  `stays`, and it was not considered in the last 30 minutes.

Then, by step 3 "Move sessions to another computer" (`auto_move`):

- **on**: it moves, still asleep, by `move(auto=True)` (every rule above,
  the target rules included), with what waits for it in the brief, and
  wakes there. The wake answers `sleep.WAKING_THERE` ("waking on mac-mini,
  where there is memory…") and nothing starts here. Its input is held from
  that moment, so nothing relaunches it here meanwhile. If the move is
  refused or rolled back it stays asleep with its message waiting, and the
  next wake (the cooldown) wakes it here;
- **ask** (default): one proposal for it, and it wakes here through the
  launch gate, where it waits for memory; accepting moves it from there;
- **off**: it wakes here.

### Which computers may receive a move

An automatic move goes only to a computer you said yes to. Step 3 of the
ladder (`placement_offload`, both **ask** and **on**) marks its question to
placement (`automatic_move`), and placement then holds every other computer to
these rules, in this order (`placement.auto_target_refusal`; the first one
that fails is the computer's reason in the candidates list):

1. **Can take sessions** is on for it: "is not switched on to take sessions
   (Can take sessions is off)". Off for every computer until you turn it on.
2. Its memory reads **ok**: "its memory is low", "its memory is critically
   low", "its memory can't be read".
3. It has **room** for another session: "has no room for another session",
   followed by why in that computer's plain words (the report's
   `headroom.room_words`, from `launch_gate.room_words`): "… : one more
   agent needs about 2 GB; 6 GB is free, but 5 GB is held back: 3 GB kept
   free for the system, 2 GB for agents still starting". A move that waits
   for room says the same after "it has no room".
4. It is **not on battery**: "is on battery".
5. The session's agent has an account with **room in its pool** there (the
   report's `pools`): "has no Claude account with room: every account is at
   its limit". A pool that couldn't be checked counts as room.

It must also be **connected**: a report older than 120 s reads "is offline or
not answering", for every decision. Among the computers left, one switched on
as **Always on** gets a bonus (8 points, "mac-mini is always on").

A move you ask for (Move to, or Move to › Auto) is not held to these rules: a
computer with low memory or Can take sessions off can still be offered, and its
score says what it has.

The two switches live in `placement.json` (`targets: {device key: {takes,
always_on}}`): THIS computer's wish about where its own sessions go, set in
Settings (`PUT /api/placement/settings {targets: {...}}`, a key set to `null`
is removed). They never sync.

**Asked once.** When a computer is linked, MindFlock asks once: "Can mac-mini
take sessions when this computer runs short?", with the computer's
real name (its label, else its host name). `placement.takes_asks` raises the
question the first time it sees a linked computer that has never been asked
about and whose switches you have not set in Settings. It writes the question
down at once (`placement.json` `asked: {device key: {at, answer,
answered_at, label}}`), so it is raised exactly once, across restarts, with
one `placement.takes_asked` event and one `takes.asked` log line. It is a
decision card (kind `device_takes`, group Waiting on you (`blocked`), glyph
`k-move`, about no session) with
**Yes, it can** and **Not now**. Each posts `POST /api/placement/takes/{device}
{answer}`, which stores the answer and sets Can take sessions to it (Always
on stays as it is). An answered question never comes back, even when the
computer is unlinked and linked again. Setting the switches in Settings first
closes an open question. The desktop's Needs you draws it from the
served copy (`components/decisions/kinds/served.ts`), as the phone does, so it
is answered in the stack, in All at once, with Y and N, and from
`#needs-you/<card id>`.

The placement default for moving stays **ask** (`auto_move`).

### Pause new turns

Step 4 of the ladder (SPEC §13.1), `core/turn_pause.py`. When memory stays
critically short and moving a session did not end it, working sessions
finish the turn they are in and then **wait**: MindFlock starts no next turn
by itself. A person typing into a session is never held.

- **When.** The agents' own machine (the guest inside WSL, as for step 3)
  has read *critical* without a break for 2 minutes, counted from the later
  of when it turned critical and when step 3 last started a move. Never at
  *low*, and never for a level on the Windows host's side alone. **For
  CPU:** the CPU has read *busy* without a break for 5 minutes, step 3
  last started a move at least 2 minutes ago, and MindFlock's own sessions
  are a meaningful part of the load (at least 1 core and a quarter of the
  cores in use; see "CPU: the same ladder"). Load MindFlock did not make,
  such as a build in your own terminal, pauses nothing and says nothing:
  pausing MindFlock's turns would not ease it. A CPU pause lasts at most
  10 minutes; then turns go on, and the CPU does not pause them again until
  it has read not busy for 2 minutes without a break. Every turn that was running when the pause began
  has finished by then, so a CPU still busy is busy with other work. The
  two causes engage and end on their own rules; the pause stands while
  either holds, and its cause is memory whenever memory holds it.
- **What waits**, each asking right before it would start a turn:
  - the prompt queue: a session whose turn is over keeps its queued prompts
    where they are; an asleep or closed agent is not relaunched to take one;
  - messages from other agents (the mailbox lane and `delivery: "now"`),
    which include autopilot's fix notes;
  - the "continue" after a usage limit resets;
  - a route's next step (an agent turn, a command, a reviewer or checker it
    would start): its stop says "Waits for memory: …" (`detail.waits:
    "memory"` once the stop has started). Stops that start no work (a
    timer, a person, a note) go on;
  - autopilot's next action (commit, push, PR, merge); its step clock stops
    meanwhile, as for a usage limit.
- **What never waits:** whatever a person sends. `/send` types into the
  agent as always, and a `/send` that had to be queued (the agent was
  asleep, in a dialog or held) is marked `person` in the queue and goes in
  at the next idle even while the rest of the queue waits: while turns are
  paused the drain sends the **first `person` item, past the automatic
  ones ahead of it**, one per settled turn; those keep their order and go
  after the release, once each. Outside a pause the queue's order is
  unchanged. Two things still go before it: the items ahead of it that
  **carry the conversation on** are sent first, in their order (the queue
  item's `carries` flag, set where the item is made: the account switch's
  parked line with its summary, a revived or faulted turn's "continue", a
  moved session's first line, a new session's first task prompt; never read
  from the text), so the person's text never lands in a conversation that
  has not been carried on. An item stored before the flag existed counts as
  not carrying. A `/send` to a sleeping agent, which puts the person's text
  first in the queue, puts it after the items at the front that carry the
  conversation on;
  and whatever holds the whole queue holds it too (a worker order's park, a
  switch whose continue line is not typed yet, a move between devices, an
  orchestrator waiting on its workers, a person at the keys). **Send now** on
  any queued prompt sends it.
- **A session at its usage limit as well.** It keeps waiting at its limit
  (the row's countdown). No account switch starts or goes on while turns are
  paused: a switch relaunches the agent and types a continue line, which is
  a new turn. Once memory eases the switch is considered again, on the next
  pass. (A switch already relaunched whose continue line waits past 10
  minutes gives the line up, as it always does after 10 minutes: the
  session then sits on the new account, and its queue goes on.)
- **What you see.** A session that waits shows "Waits for memory" (or
  "Waits for CPU"), and from the first minute on how long it has waited:
  "Waits for memory · 12 min", "Waits for CPU · 1 h 5 min". A memory pause
  has no time limit, so the wait says how long it has lasted instead. The
  row's `queue.waiting` carries those words, `queue.waits` the cause
  ("memory" or "cpu") and `queue.waits_since` when the session began to
  wait (epoch seconds), so a screen can count on by itself. The minutes are
  worked out each time the row is served: there is one
  `session.queue_changed` when it starts waiting and one when it stops,
  never one a minute. A route's stop says "Waits for CPU: …" with
  `detail.waits: "cpu"`. `GET /api/system/memory` → `gate.turns` (and `GET
  /api/launch-gate` → `turns`) has `{paused, since, critical_since, level,
  cpu, cause, causes, label, reason, waiting, waits_since}`: `reason` is the
  label with how long the pause has stood, `since` its raw start,
  `waits_since` `{title: epoch}`. The screen for it is another ticket's.
- **When it ends.** A memory pause at the first reading that is not
  critical; a CPU pause at the first reading that is not busy, or after
  its 10 minutes. Everything
  that waited goes on by itself, in order: the queue sends one prompt per
  settled turn as always, a message is typed once (it was never claimed
  while it waited), a route's stop starts once (its start is decided again
  each pass), and nothing waits on a person. One `system.turns_resumed`
  goes on the bus; the log says `pause new turns: …` once each way.
- **The episode.** Each session's first wait in a pause is one
  `system.turns_paused`; the memory episode counts them ("paused new turns
  in 2 sessions").
- **Restarts.** `turn_pause.json` under the MindFlock home keeps when the
  standing pause began, when each waiting session began to wait (so "· 12
  min" reads the same after a restart, and the session is not announced
  again) and the CPU clocks (a CPU pause's 10 minutes, and whether this
  busy stretch already spent them; the same for starts, below). A first
  reading of *unknown* changes neither clock, and only *not busy* for 2
  minutes without a break ends a spent stretch (a machine that measures the
  load reads *ok* for its first minute after a restart however busy it is).
  A server
  that starts while it stands and still reads critical (or busy, for CPU)
  keeps the pause at once, so no queue drains into a critical machine
  during a new 2-minute count; any other first reading ends it.
  The queues, mailboxes, routes and autopilot records are the stores they
  always were, so a restart loses nothing, and what waited is sent once.
- **Not yet:** a setting to turn step 4 off (SPEC's "4 Pause new turns
  [on]"; it is always on).

### CPU: the same ladder

A computer that is busy on CPU is eased by the same ladder as one short on
memory (SPEC §13.1, OWNER-DECISIONS 63: "this computer runs short"). There
is no second ladder and no second setting: the same switch (step 3 of
"When this computer runs short", `auto_move`, default **ask**), the same target
rules, the same episode. `core/cpu_level.py` gives each device a CPU level,
**ok**, **busy** or **unknown**, read from the gauge's own raw readings
(`backend/cpu_pressure.py`), published next to the memory level
(`GET /api/system/memory` → `gate.cpu`; the capability report's
`headroom.cpu.ladder`) and announced on each change
(`system.cpu_changed`).

**Busy**, and what clears it:

| Where | Busy when | Clears when |
|---|---|---|
| Linux with PSI (`/proc/pressure/cpu`), WSL included (the guest's own) | `some avg60` ≥ 40 % (already a one-minute average: a 15 s build burst moves it ~20 points) | `some avg60` < 25 % |
| Linux without PSI, macOS | the one-minute load average above the core count without a break for 60 s | the load at or under 0.8 × the cores |
| Native Windows (no load average, no PSI) | never: the level is **unknown** | — |

With PSI the load is not used (on Linux it also counts tasks blocked on
I/O). **Unknown behaves as ok** everywhere (also `MINDFLOCK_CPU_GUARD=0`).

**How long busy must last before each step.** A laptop compiling or running
tests is busy for minutes on purpose, and MindFlock's own workers add load,
so each step waits longer than the one before, and every step lets go at
the first reading that is not busy:

| Step | For CPU |
|---|---|
| 1 New starts wait | busy for 30 s: automatic starts queue in the launch gate with `why: "cpu"`, "Waits for CPU" (`label` on the queued record), and try another device first as any queued start does. Checked right after memory, so a start short of both waits for memory. A person's own start never waits. At most 10 min (`PAUSE_MAX`) from the first start it held in a busy stretch: then starts go on and the CPU holds none again until it has read not busy for 2 min without a break (`NOT_BUSY_CLEAR`; *unknown* changes nothing). The launch gate's cap, budget and spacing still pace them, so the release does not launch everything at once, and a start held for memory waits as before. The clock is the turn pause's own (`turn_pause.cpu_starts_hold`, kept in `turn_pause.json` across a restart; `gate.cpu.starts`: `{since, waited_s, max_s, spent}`) |
| 2 Idle sessions sleep | **never for CPU**: an idle session uses no CPU, and sleeping it frees memory, not CPU. The shield sheds only on memory, and the sleep sweep's shorter wait is for low memory only |
| 3 Move a session | busy for 3 min (`placement_offload.SUSTAIN`) **and** MindFlock's sessions are a meaningful part of the load (below): one proposal (or one move, when moving is on) for the movable session that used the most CPU, measured over its whole process tree since the last look (`cpu_level.sample`; fair-share's rate where it has one). A session is a candidate only when measured at half a core or more (`CANDIDATE_MIN_CORES`); one not measured never is. Once you say no to a CPU proposal, no other is made for CPU until the episode ends. The never-move rules and the target rules hold as for memory, so a person with one device, or no device that takes sessions, never gets a proposal |
| 4 Pause new turns | busy for 5 min, 2 min after step 3 last started a move, **and** MindFlock's sessions are a meaningful part of the load; at most 10 min (`PAUSE_MAX`), then not again until the CPU has read not busy for 2 min: see "Pause new turns". A person typing is never held |

**MindFlock's share of the load** (`cpu_level.ours`, in `gate.cpu.ours`).
A laptop runs builds and test suites on purpose, and a full-core build keeps
the CPU busy for many minutes. Moving or pausing MindFlock's sessions cannot
ease load MindFlock did not make, so steps 3 and 4 act for CPU only while
MindFlock's sessions together use **at least 1 core and at least a quarter
of the cores in use** (`OURS_MIN_CORES`, `OURS_MIN_SHARE`; the cores in use
are the machine's use percentage times its cores, or all its cores when the
use can't be read). Under a quarter, stopping every one of MindFlock's
sessions still leaves three quarters of the load. Nothing measured means
nothing acts.

When memory and CPU are both short, memory's step goes first in each look
(step 3 proposes for memory before CPU; a start waits for memory; a pause
says "Waits for memory"), and the episode names both. The thresholds are
constants in `cpu_level.py` (`PSI_BUSY`, `PSI_CLEAR`, `LOAD_SUSTAIN`,
`STARTS_WAIT_AFTER`, `PAUSE_AFTER`, `PAUSE_MAX`, `CANDIDATE_MIN_CORES`,
`OURS_MIN_CORES`, `OURS_MIN_SHARE`) and `placement_offload.SUSTAIN`; none
is a setting yet. A restart counts busy again from its first reading (only a
standing pause and the two 10-minute clocks are kept, in `turn_pause.json`).

**Nothing on the event loop waits for a reading.** Reading the levels can
wait on `/proc`, a file or every session's process tree. A caller on the
server's event loop gets the last reading at once and the next one is taken
on a thread (`core.loop_guard`): `turn_pause.engaged`/`hold`,
`cpu_level.read` and `cpu_level.sample`. The loop's own callers (a route's
pass, autopilot's step, accepting or dismissing a proposal, a ticket's
start, the ticket pipeline's memory wait) ask through `asyncio.to_thread`,
so they still get a fresh reading.

### One notice per memory episode

A computer that runs short takes several steps in a row: idle sessions go
to sleep, one session moves, a new start waits, a move fails and rolls back.
Each step has its own event, but the person gets ONE quiet notice per
**episode** (`core/memory_episode.py`), from the moment memory turns tight
until it eases:

- **When.** An episode opens when memory reads *low* or *critical*, or the
  CPU reads *busy* (the memory watch, through `memory_shield.tick`, every
  10 s, feeds both; and `system.memory_changed`), or when a ladder step
  happens with none open. It ends once memory and CPU have both read *ok*
  for a minute (an unknown CPU counts as ok), so a reading that flaps ok →
  low → ok in that minute stays one episode.
- **Its cause.** The episode carries what was short: `causes` (memory
  first) and `cause` (memory when memory was short at all, else cpu). The
  sentence says which: "Memory was tight: …", "CPU was busy: kept 1 new
  start waiting", "Memory was tight and CPU was busy: …"; a move for CPU's
  pane line says "to ease the CPU". A CPU-only episode never puts a session
  to sleep. The Ask-me card and the episode's end cover a CPU proposal the
  same way. When memory eases while the CPU stays busy, the proposals made
  to free memory go once memory has read fine for a minute; the episode,
  and any CPU proposal, stay.
- **What counts**, read off the event bus: sessions put to sleep for memory
  (`system.sessions_slept`, `reason: memory`); moves that were automatic,
  were for memory or were this episode's proposal accepted
  (`placement.moved`); such moves that did not happen (`placement.decision`
  `move.rolled_back` / `move.refused` / `move.failed`; a later success for
  the same session takes it off); starts the launch gate held for memory
  while the episode was open; sessions whose next turn waited because new
  turns were paused (`system.turns_paused`, step 4).
- **At the end**, one `system.memory_eased` event with what happened and one
  sentence for the bell (no toast): "Memory was tight: moved search-index to
  mac-mini and put 2 idle sessions to sleep". The parts come in that order:
  moved, put to sleep, kept waiting ("kept 1 new start waiting"), paused
  ("paused new turns in 2 sessions"), couldn't move. More than three names become a count ("moved 4 sessions to
  mac-mini"). An episode where nothing was done says "Memory was tight and
  eased by itself" with `bell: false` (no entry). The event also carries the
  pane line of each moved session ("Moved to mac-mini to free memory on
  studio-laptop, with feat/redis-queue.") and the move ids **Bring it back**
  undoes.
- **While it lasts**, `GET /api/memory/capacity` → `shield.episode` has the
  present tense ("Memory is tight: put 2 idle sessions to sleep so far.")
  and the recent episodes.
- **Ask me** (`auto_move` "ask"): while an episode is open and step 3 has
  proposed a move for memory, `GET /api/decisions` has ONE card for it (kind
  `memory_move`, group `yours`) with two one-click answers: **Move it**
  (`POST /api/placement/proposals/{id}/accept`, the session moves at its
  next pause) and **Don't move it** (`…/dismiss`, it stays and is not
  offered again for 30 min). The card goes when memory eases.
- **Restarts.** The open episode and the last 20 are kept in
  `memory_episodes.json` under the MindFlock home. A restart mid-episode
  goes on collecting into the same episode, and an episode is marked as
  announced in that file before its event goes out, so it is never said
  twice.

### Failure and trust

- **Offline computer**: the stale report rules it out ("not answering since …").
  A forward it refuses starts the session here; one it does not answer
  waits until the computer says whether it started it ("One start, never
  twice").
- **Slow link**: penalised above 300 ms, more above 1 s. Verification polls
  give up after 8 misses or 180 s, and roll back.
- **Pins**: "stays on this computer" is a hard constraint, both for new
  sessions and for moves.
- **The audit line**: every decision is logged with its reason:
  - `place`, `place.received`, `place.cancelled` (on the receiving side: a
    start the sending device found never started here, cancelled);
  - `move.started` / `done` / `rolled_back` / `refused` / `proposed` /
    `dismissed`;
  - on the receiving side: `move.expired`, `move.cancelled`,
    `move.abort_refused`, `move.orphan_closed`, `move.orphan_unsure`,
    `move.record_dropped`, `move.discarded` (a move that made nothing here:
    the transfers it sent left the inbox);
  - `offload.skipped`.

  The log is shown in Settings → Your computers → Placement. When fair-share is
  present it is ONE log with its decisions (`fair_share.log_decision`;
  `GET /api/placement/log` shows both).
- **Never transmitted**: secrets, tokens, logins, file paths (repo keys only)
  and credential values. Only names travel.
- **A peer's report is data, never instructions**: every string in it is cut
  to one line with no control characters before it reaches a reason an agent
  reads.
- **Guest links** never receive `placement.*` events, not even ones with no
  session or about the guest's own session.

## 3. The seam with fair-share

fair-share (`docs/scheduling.md`) owns ONE machine: priorities, cgroups and
the launch gate. Placement owns which computer. The agreed contract:

| Direction | Call | Shape |
|---|---|---|
| fair-share → placement (data) | `fair_share.headroom()` / `GET /api/scheduler/headroom` | `{cpu:{level, cores, free_cores, psi_some_avg60, util_pct}, memory:{level, free_mb, reserve_mb, available_mb}, room_for, room_words, session_mb, heavy:[…], offload:[…], scheduler:{…}, at}`. Placement embeds it in its report and does not measure again. |
| fair-share → placement (admission) | `placement.where(task)` from `launch_gate.gate_auto`, only when an automatic start would queue here, outside the gate's lock, never for a person's start | `None` = queue here. `{device, reason}` = placement took the start and launches it there. |
| fair-share → placement (offload) | `placement.offer_offload(candidates)`, at most once per 60 s | candidates `{title, cores, weight, since, background, turn_idle, why}` → the proposals and moves made |
| both → one log | `fair_share.log_decision(source, action, title, reason, **extra)` | placement writes `source="placement"` through `placement_log.record` |

File ownership:

- placement: `core/placement*.py`, `routes/placement*.py`, the devices code,
  `lib/placement.ts`, this page;
- fair-share: `fair_share.py`, `launch_gate.py` (its hook call),
  `routes/fair_share.py`, `docs/scheduling.md`.

Each side lazy-imports the other inside try/except, so either side works
alone. Without fair-share, placement falls back to the CPU and memory gauges,
and to its own log file.

## 4. What ships, and what is left

Ships:

- the capability report and its exchange, shown in Settings → Your computers
  (each card's line: cores, CPU use or its level's word, memory available of
  total — "10 cores · CPU 23% · 9.1 of 16 GB free"; an older computer's report
  reads what it has; a missing or stale one reads "not reporting") and in the
  Mem popover's "Your other computers";
- scoring with reasons;
- Auto in the New dialog, on the phone, in `spawn_session(device="auto")`
  and at fair-share's gate;
- automatic starts (Ideas, Scheduled, Incoming) that have no room here start
  on a computer that may take sessions;
- per-repo pins and hints;
- agent steering of placed sessions;
- live handoff: by hand with ⋯ › Move to › (or by dragging the row onto a
  computer in the sidebar), automatically under sustained overload (ask, or
  on with Undo), and Bring back;
- GPU-aware placement, including a GPU that is switched off;
- offline and slow-link handling;
- the audit log.

Left, honestly:

- **Routes and Incoming tickets** don't place across computers yet: a route's
  own session (and a ticket start, which arms its route here) is flown by
  this computer's flight driver. Ideas and scheduled starts with a route do
  go: the target's driver flies the `plan` they carry. A route started from
  Routes, a fresh-session stop and a ticket start need the same forwarded
  flight start.
- **A start whose computer stops answering mid-create** waits (unknown)
  until that computer answers or you say Start it here. Start it here while
  the computer was still creating it can still end with two copies; the
  decision log says so, and you close one. A waiting start older than 30
  days is not settled by "never seen" (the computer has forgotten the id by
  then): only by started there, or by you.
- **Sending a session by hand** (`send_session`, ⋯ › Send to, `send_files`
  with a start) carries a request id too. A lost answer is settled by it:
  started there = the send succeeded, with that title; never seen after
  every probe and a confirmed cancel = "stopped answering before the
  session started there … send again" (true then); anything else = "it may
  have started there. Look on <device> first", and sending the same session
  to the same computer again reuses the id while it is unsettled, so the
  computer replays the first answer instead of making a second session
  (`GET /api/placement/unsettled` lists it, with no Start it here: the
  session is here already). A repeat that is refused (a 401, say) says
  nothing about the first try: the id is kept for the next one. An older computer without the request route gets
  the same "may have started there" sentence. A live move
  (`placement_handoff`) keeps its own handling.
- **The conversation** moves for Claude Code (see "The conversation"
  above); Codex waits for owner experiment E3. The other agents continue
  from a summary.
- **Rules don't sync** between computers. Each computer's report carries its
  own, but a computer's choices follow only its own rules. Set a "stays" or a
  pin on the computer where the work starts.
- **Input during a move** is queued and keeps the session here; it is never
  forwarded to the target, which would land it on whichever copy wins.
- **Seat detection** is a heuristic: this computer's own window polled lately.
  The setting overrides it.
- **"The person at this computer"** (who may say Move anyway, or Cancel move)
  is whoever holds this computer's credential or browses from this machine:
  a local agent with the credential counts too, as everywhere else in
  MindFlock.
- **Move anyway over a pasted-token link**: a link joined by pasting a
  token (not found over the tailnet) is never verified, so Move it back for
  an agent whose box can't be read can't take Move anyway from this computer;
  it says so, and the way out: move it back from the other computer itself.
- **Two servers on one config dir** each keep their own
  `placement_received.json` in memory and write it whole: one can overwrite
  the other's records. Run one server per config dir while moves are under
  way (the orphan check already treats the other's sessions as not its
  own).
- **Turning a switched-off GPU on** (the laptop's RTX that is usually
  disabled) is not done. Placement only knows that it is off and prefers a
  computer whose GPU is on.

## Testing it on one machine

`scripts/placement_pair.py --run-dir <scratch>` runs two real, sealed
MindFlock servers as two computers: "laptop" on 127.0.0.1 and "mac-mini" on
127.0.0.2, on one port, found by tailnet discovery (a fake status file) and
linked with a pasted token, sharing one repository. Each has its own home,
tmux socket and stub agent. It checks, over the HTTP API only:

1. the capability reports are exchanged;
2. Auto starts a heavy task on the other computer, in its own checkout;
3. a session placement put there takes message and status, not close;
4. a handoff there and back keeps uncommitted and untracked files, and
   `.env` never leaves; no sandbox process names a real server's port;
   then, during a move in flight, a prompt queued on the source, one queued
   on the target and keys typed into the source's terminal: neither agent
   starts, the move stays here, and both prompts wait in the source's queue
   (the run sets `MINDFLOCK_HANDOFF_SETTLE_S`, a pause before step 8, to
   leave room for that input); the target restarted mid-move, once after
   the copy was saved (4f) and once right after its create (4g, the orphan
   path: its tmux session is identified and closed): one agent afterwards,
   nothing lost; and Cancel move on the target while its copy waits (4h):
   the move rolls back, one agent runs here, and the cancel names the
   computer the original runs on;
5. killing the target mid-handoff rolls back with nothing lost.

`--shots DIR` also screenshots the laptop's New dialog, Your computers screen and
session list with the second computer answering. Never against your real
`~/.mindflock` or ports 8765/9000. `tests/integration/test_placement_two_devices.py`
runs it (Linux, needs tmux and git; `MINDFLOCK_SKIP_E2E=1` skips).

`scripts/qa/move_pair.py --run-dir <scratch>` runs on macOS too: the same two
sealed servers, both on 127.0.0.1 on **two ports**. Each one's tailnet stand-in
names the other's server with `MindFlockPreviewURL`, the only way to reach a
peer on another loopback port. A session with a commit, an uncommitted edit
and an untracked file goes through the app's own calls (Move to is
`POST /api/instances/{t}/move-to`, Bring back is
`POST /api/placement/moves/{id}/undo`). Five cases: idle, there and back;
working, where it waits for its pause; cancelled while it waits; the mac-mini
stopped halfway, then moved again; the laptop stopped halfway through Bring
back, then brought back. The branch, the session's own commits (a bundle move
re-roots older history), the tree, the edit and the file must be the same
after each, and nothing may be lost when a move fails. The one way it differs
from two computers: the receiver knows its caller by the caller's remote
marker, since every request comes from 127.0.0.1, not from a tailnet address.
`tests/integration/test_move_pair.py` runs it (needs tmux and git, about six
minutes; `MINDFLOCK_SKIP_E2E=1` skips). The stub agent keeps no conversation,
so the move's conversation is "Continued from a summary" in every case.

A computer whose memory can't be read (the launch gate has no budget there;
fair-share then writes `room_for: 0`) reports room as not known (`null`),
never 0. Read as 0, every move a person asked for to it failed with "it has
no room".

`scripts/placement_carried.py --run-dir <scratch> --part routes|tickets|three`
does the same for automatic starts that travel with their route or ticket.
The mac-mini is reached through a small relay that can lose an answer, lose
a request or cut it off, and "no room here" is the launch gate's own cap.
*routes*: a schedule's and a hook's route start there and fly there only, the
next run waits for the last one there, and after a lost answer, a lost
request or a restart of either computer there is one start, on one computer.
*tickets*: the ticket pipeline's own runner, through the same faults.
*three*: two computers send the same-named start, ticket and move to the
third at one moment, and each gets its own work back. The parts can run side
by side. `tests/integration/test_placement_carried_devices.py` runs them.

## API

| Route | What |
|---|---|
| `GET /api/placement/capabilities` | this computer's report, with `built_ms`: how long building it took (the asking computer takes it off the link's round trip) |
| `GET /api/placement/devices` | this computer plus the peers' reports; `active` = Auto is on and more than one computer answers |
| `POST /api/placement/refresh` | re-pull every peer's report now |
| `POST /api/placement/decide` | `{prompt, repo_path, general, program, spawned?, resolve?}` → the decision (`resolve` adds `target_repo_path`) |
| `GET/PUT /api/placement/settings` | `{auto, auto_move, seat, label, tags, repos:{key: rule}, targets:{device: {takes, always_on}}, asked}`; PUT is configure-gated; `targets` merges per computer (`null` removes one); `asked` is read-only here |
| `GET /api/placement/takes` | `{asks: [{device, label, question, since}], targets}`: the open "Can <computer> take sessions…?" questions (raising any new one first) and every computer's switches |
| `POST /api/placement/takes/{device}` | `{answer: "yes" \| "no"}` → `{device, asked, target}`; configure-gated; 400 for another answer, 404 `{code: "unknown"}` for a computer never asked about |
| `GET /api/placement/repo-key?path=` | a folder's repo key |
| `GET /api/placement/log?limit=&session=&kind=` | the decision log, newest first |
| `GET /api/placement/unsettled` | `{items: [{id, device, label, title, name, task, since, state, sentence, actions, local_title, cancel_owed}]}`: the automatic starts sent to another computer that did not say whether it started them; `sentence` "Waiting to hear from mac-mini whether it started this" (plus that computer's sentence when it can't read its receipts); `actions: ["here"]`. 503 `{error}` naming the file when placement_unsettled.json can't be read |
| `POST /api/placement/unsettled/{id}/here` | Start it here: starts the waiting start on this computer (as the automatic start it was) and owes its computer a cancel → 202 `{id, title, cancel_owed: true}`; 404 `{code: "unknown"}`, 409 `{code: "settled" \| "busy"}`; this computer only (403 over the link) |
| `POST /api/placement/ticket-start` | the ticket pipeline's ask (this computer only, 403 over the link): `{title, prompt, repo_url, program, branch, attachments, branch_here, red_zones, plan_id, subject, source, id, name, url}` → `{placed: true, title, device, placement}`, `{placed: false, unknown: true, waiting}` or `{placed: false, reason}`; 503 `{unknown: true, error}` when placement_unsettled.json can't be read. See "A start that carries its route" |
| `GET /api/placement/requests/{id}` | (receiver) a create another computer placed here, by its `place-` request id → `{request_id, state: "started" \| "in_progress" \| "never_seen" \| "cancelled", title?, queued?}`; 400 for another id, 403 for a computer other than the one that sent it, `{state: "not_known", error}` (the sentence naming the file) when its receipts can't be read. `POST …/{id}/cancel` also takes a waiting start of that id out of the launch-gate queue when its receipt is gone or orphaned |
| `POST /api/placement/requests/{id}/cancel` | (receiver) cancel it: one never seen (or whose create died with an earlier run of this server and left no session) becomes `cancelled`, and a create with that id is refused from then on (409 `{cancelled: true}`); one that started answers `started`, one being created `in_progress` (nothing is cancelled) |
| `POST /api/instances/{title}/handoff` | `{device or "auto", reason?, note?, wait?, unchecked_ok?}` → 202 move started (200 with `wait`); 409 `{code: "unchecked", ask: true}` when a fence or the prompt box couldn't be read (send again with `unchecked_ok: true` to move anyway) |
| `GET /api/placement/handoff/{move id}` | (receiver) `pending` / `ok` (the tree matched and the agent launched, brief held) / `failed`; with `conversation` (`continued` / `summary`, and `conversation_reason`) when a conversation came with it; while the launched agent has not yet shown it resumed the conversation, `pending` with `conversation: "waiting"` and `waiting` (the sentence to show), for at most 45 s; this computer or the sending computer only |
| `POST /api/placement/handoff/{move id}/release` | (receiver) the sender closed its copy: the hold ends, the brief unparks and the agent starts on it; the record is dropped. Also accepted for a verified copy whose hold expired |
| `POST /api/placement/handoff/{move id}/abort` | (receiver) the sender rolled back: closes the copy made for this move (only a session with the copy's creation time), returns `{ok, title, queued:[texts]}` (the brief left out by its tag); `{ok, gone}` for an unknown id (the sender closes nothing then); with body `{transfers: [id]}` and an unknown id, the inbox transfers named that the calling computer itself sent (and no session here works in) are removed: `{ok, gone, discarded: [id]}`; with no session here, the orphan check; 409 `close_failed` when the close failed (the record as it was), or with `closing: true` when the copy's agent had not stopped within 15 s (its conversation is undone once it has); 409 `{code: "in_use", title, why}` when a person took the copy over after its hold ended (nothing closed); the sending computer only |
| `POST /api/instances/{title}/handoff/cancel` | (receiver) Cancel move: the person at this computer only (403 otherwise); parks the brief, frees the input, a To-do; the sender sees `cancelled` |
| `GET /api/placement/moves`, `POST …/moves/{id}/undo` | moves; Move it back (`{unchecked_ok?}`; 409 `{code: "unchecked", ask: true}` asks first). A Bring back that fails answers 409 `{error}` in plain words: the other computer's own reason, else "mac-mini isn't answering: it may be off or asleep", "mac-mini's MindFlock is too old to send it back" or "mac-mini couldn't do it (error N)". The move it undoes stays done, so Bring back is offered again (the desktop row keeps its Bring back link next to "Couldn't bring it back: … Still on mac-mini."; the phone's row shows that whole line, wrapped, and its Move sheet still has Bring back). A session that just arrived has the move's brief waiting for its agent for a few seconds; Bring back then says "it has messages waiting for its agent — try again when it is idle" |
| `GET /api/placement/proposals`, `POST …/{id}/accept`, `…/dismiss` | overload proposals (accept takes `{unchecked_ok?}`; 409 `{code: "unchecked", ask: true}` keeps the proposal and asks; 409 `{code: "target_refused"}` drops it: the computer it named fails the target rules now) |
| `GET /api/placement/stays?title=a&title=b` | why each named session stays put, `{stays: {title: words}}` (at most 8): the never-move rules' short words ("dev server on :5173", "you pinned it"), "" when it may move by itself now; This computer's Biggest sessions here reads it |
| `GET /api/placement/movable-agents` | `{by_itself: [...], by_hand: [...]}`: the agents whose prompt box can be read (they move by themselves) and the rest |
| `POST /api/instances/{title}/move-to` | Move to, kept by the server (core/move_wait): `{device, label?, unchecked_ok?, from?}` → 202 `{move: {pinned, wait}}`. The move waits on the server until the session's next pause (not typed into for 20 s, not mid-turn, no open question, no account switch, at most 2 at once), then runs as `/handoff` does; a window closed meanwhile changes nothing. A restart in the middle never starts it again: it reads failed. 409 `pinned` (Never move this one), `moving`; 404/400 for an unknown device. `unchecked_ok` counts only from the person at this computer |
| `POST …/move-to/cancel`, `POST …/move-to/anyway` | drop a waiting move, or cancel one under way (409 `too_late` once its copy there is closing it here); Move anyway after an `ask` (the person here only, 403 otherwise) |
| `POST /api/instances/{title}/never-move` | `{pinned: bool}` → `{pinned, wait}`: Never move this one, kept through rename, sleep and restart and bound to the session's creation time; every automatic move honours it (`placement_handoff.checks` refuses `pinned`, "you pinned it"), and pinning drops a waiting move. Every row carries `move: {pinned, wait}` (or null) |
| `GET /api/placement/waiting` | every waiting or failed move, `{waits: {title: row}}` |
| `GET/PUT /api/placement/come-back` | Coming back (SPEC §13.1): `{mode: auto\|ask\|never, ok, ok_for, moves}`; PUT `{mode}` (400 `bad_mode`). `ok` = this computer fine for 15 min; `moves` = the ladder's finished moves still running there (never a hand move). **auto**: brought back one at a time (`POST …/moves/{id}/undo`), oldest first, each tried at most every 30 min; **ask** (default): each row offers "↩ Bring back"; **never**: nothing by itself |

Events: `placement.decision` (every log row), `placement.moved`,
`placement.move_proposed`, `placement.takes_asked`, `placement.takes_answered`;
`system.memory_eased` once per easing episode, memory or CPU
(core.memory_episode); `system.cpu_changed` when the ladder's CPU level
turns busy or stops being busy (core.cpu_level);
`system.turns_paused` / `system.turns_resumed` for step 4 (core.turn_pause).
