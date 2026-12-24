# Spike T-008: continue a conversation on another account and another device

Written 2026-12-23 for T-103 (carry the conversation across devices), T-113
(switch account and continue) and T-114 (pooled accounts share history).
SPEC §13.1 "Conversation" and §13.2 "Switching" both assume this works.

Versions tested: Claude Code 2.1.357, codex-cli 0.172.0, macOS 26 (Darwin 25.6).

## The answers

| Spike | Question | Answer |
|---|---|---|
| **B0** | Claude: two `CLAUDE_CONFIG_DIR`s share `projects/`. Does account B continue account A's conversation with `--resume <id>`? | **Yes on the CLI side** (shown below: B finds A's transcript, sends A's whole conversation, and keeps writing to the same file). **Not yet proven with two real accounts.** The vendor docs say that in Claude Code, "continuing a conversation from another organization can cause a 403 error on any model", and the CLI has a flag (`--allow-account-switch`, print mode only) for exactly this case. Owner experiment **E1** decides it. Build T-113 to fall back to the summary if E1 fails. |
| **A0** | Claude: copy one transcript `.jsonl` to another machine at a different worktree path. Does `--resume <id>` continue? | **Yes.** It resumes from the new path, and the CLI tells the model about the move itself (`# Environment update · Primary working directory: <new> (was <old>)`). Place the file under the **new** path's `projects/<slug>/`. Owner experiment **E2** repeats it on a real second device. Expect the same result there: the transcript is plain local data. |
| **B0b** | Codex: copy a rollout to a second `CODEX_HOME` and run `codex resume <id>`. Does it continue? | **CLI: yes. Two real accounts: expected no, unless the reasoning items are removed.** Codex resends the earlier turns' `encrypted_content` reasoning items. Public reports show OpenAI refusing those across organizations (`invalid_encrypted_content`: "Encrypted content organization_id did not match the target organization."). A copy with the `reasoning` items removed resumes and keeps the whole visible conversation (shown below). Owner experiment **E3** confirms both halves. Also found: after a move, Codex needs `-C <new folder>` or it stops on a question (see "Found, not fixed"). |

## Method: no real accounts touched

Every run used scratch config dirs, a scratch `HOME`, `env -i` (so nothing from
the shell leaked in), and a **local stub model API** on `127.0.0.1:18799`.
Claude was pointed at it with `ANTHROPIC_BASE_URL`, Codex with a
`model_providers.stub` entry in a scratch `config.toml`. The keys were dummy
strings that named the "account" (`sk-ant-api03-dummy-ACCOUNT-A`, …).

The stub logs every request: path, credential, headers and body. Its reply
says what the request carried, for example
`STUB#4 cred=-ACCOUNT-B messages=4 history_has_PELICAN-7=yes`, so every reply
in a transcript records which credential sent it and whether the earlier
history arrived with it. It also hands out fake reasoning tokens named after
the account that received them (`SIG-ISSUED-TO--ACCOUNT-A` for Claude thinking
signatures, `ENC-ISSUED-TO--ACCOUNT-A-turn8` for Codex encrypted reasoning).
That makes it visible when one account's reasoning is replayed under another.
The stub and the two wrapper scripts are in the appendix.

What the stub **cannot** show: how the real API treats a request that carries
another account's history (403, dropped thinking, refused reasoning). The
public docs cover that part, and the owner experiments below settle it.

Setup used by every command below:

```sh
S=<scratch dir>                       # e.g. $(mktemp -d)
python3 -I $S/bin/stub.py 18799 $S/stub.log &      # appendix A
# $S/bin/cl <home> <config-dir> <account-tag> <cwd> <claude args…>   (appendix B)
# $S/bin/cx <codex-home> <account-tag> <cwd> <codex args…>           (appendix C)
```

## B0: Claude, two accounts sharing `projects/`

The layout copies what `profile_home.set_share_history` builds: each account
dir's `projects` is a symlink to one shared folder.

```sh
mkdir -p $S/m1/home/shared-projects $S/m1/acctA $S/m1/acctB $S/m1/work/acme-api
ln -s $S/m1/home/shared-projects $S/m1/acctA/projects
ln -s $S/m1/home/shared-projects $S/m1/acctB/projects
(cd $S/m1/work/acme-api && git init -q && echo hi > README && git add . && git commit -qm init)
ID=11111111-2222-4333-8444-555555555555

# 1. Account A starts the conversation
$S/bin/cl $S/m1/home $S/m1/acctA ACCOUNT-A $S/m1/work/acme-api \
  -p --session-id $ID --model claude-sonnet-5-6 "Remember the word PELICAN-7." < /dev/null
# → STUB#3 cred=-ACCOUNT-A messages=2 history_has_PELICAN-7=yes

# 2. Account B resumes it
$S/bin/cl $S/m1/home $S/m1/acctB ACCOUNT-B $S/m1/work/acme-api \
  -p --resume $ID --model claude-sonnet-5-6 "Which word did I ask you to remember?" < /dev/null
# → STUB#4 cred=-ACCOUNT-B messages=4 history_has_PELICAN-7=yes   (exit 0)
```

**Evidence.** Here is the request B sent (stub log, abbreviated). It is B's
credential carrying A's whole conversation, including the thinking block and
signature that A was given:

```
#4 /v1/messages?beta=true cred=…-ACCOUNT-B model=claude-sonnet-5-6 msgs=4 thinking=True
    user      | <system-reminder>… || Remember the word PELICAN-7.
    system    | # Environment … Primary working directory: …/m1/work/acme-api
    assistant | thinking:stub thought sig=SIG-ISSUED-TO--ACCOUNT-A || text:STUB#3 cred=-ACCOUNT-A …
    user      | Which word did I ask you to remember?
```

The transcript lines after the resume are in the **same** file
(`shared-projects/<slug>/$ID.jsonl`, 36 lines). The session id is unchanged.
Line numbers are from the file:

```
4  user       Remember the word PELICAN-7.
19 assistant  thinking  sig=SIG-ISSUED-TO--ACCOUNT-A
20 assistant  STUB#3 cred=-ACCOUNT-A messages=2 history_has_PELICAN-7=yes
29 user       Which word did I ask you to remember?
31 assistant  thinking  sig=SIG-ISSUED-TO--ACCOUNT-B
32 assistant  STUB#4 cred=-ACCOUNT-B messages=4 history_has_PELICAN-7=yes
```

**Negative control:** an account dir with its own empty `projects/` (no
sharing, no copy) fails at once and never calls the API:

```sh
mkdir -p $S/m1/acctE/projects
$S/bin/cl $S/m1/home $S/m1/acctE ACCOUNT-E $S/m1/work/acme-api -p --resume $ID "Which word?" < /dev/null
# → No conversation found with session ID: 11111111-2222-4333-8444-555555555555   (exit 1)
```

So sharing `projects/` (T-114), or copying the one `.jsonl` when sharing is
off, is required.

### What the real API may do with it (from the docs, not tested)

From <https://platform.claude.com/docs/en/build-with-claude/preserved-thinking>:

- An "account" is an **organization** on the Claude API. Two Claude logins
  (for example Personal and Work) are normally two organizations.
- "In Claude Code and the Claude Agent SDK, continuing a conversation from
  another organization can cause a 403 error on any model. To continue it,
  use a credential from the organization it came from. … If you can't access
  the organization the conversation came from, start a new conversation."
  The docs say "can", not "will", and they do not mention subscriptions
  (Pro/Max/Team) by name.
- Thinking blocks from Claude Fable 5.2, Mythos 5.2, Opus 5.6, Sonnet 5.6,
  Sonnet 5.5 and Haiku 5.5 "work only in the account that produced them or a
  linked one. In any other account, the API drops those blocks and doesn't
  bill them. The drop doesn't fail the request." The conversation continues,
  but the earlier turns' reasoning is lost and the prompt cache is invalidated
  from the first dropped block. Prompt caches are per organization anyway, so
  the first turn after a switch always re-reads the whole conversation
  uncached. Expect that turn to cost more.

The CLI has its own guard too. `claude --help` (2.1.357):

```
--allow-account-switch   When resuming, let your current sign-in continue a
                         session that was started with another account or an
                         API key (only works with --print)
```

It did not trigger in any offline run. I edited the transcript's
`api-request-route` records to every value I could find (`customEndpoint/key`
as written, `oauth`, `firstParty`, and `anthropic/login`, which is what a
signed-in session records), and every resume under a different key still went
through. The requests with and without the flag were identical except for a
per-config-dir `device_id` in `metadata.user_id`. So the guard keys on the
signed-in account's identity, which only a real sign-in has. Two things E1 must
answer, because MindFlock launches Claude **interactively** and the flag is
print-only:

1. Does an interactive `claude --resume <id>`, signed in as B on a
   conversation started as A, ask a question, refuse, or just continue?
2. Does the API answer 403, or continue with the thinking dropped?

## A0: Claude, another machine and another worktree path

"Machine 2" was a separate `HOME` and a separate config dir with its own
`projects/`. Nothing was shared with machine 1. The worktree sat at a
different absolute path. The transcript was the 36-line file from B0.

```sh
OLDW=$S/m1/work/acme-api;             OLD=$(echo "$OLDW" | sed 's/[^a-zA-Z0-9]/-/g')
NEWW=$S/m2/elsewhere/wt/acme-api-moved; NEW=$(echo "$NEWW" | sed 's/[^a-zA-Z0-9]/-/g')
mkdir -p $NEWW && (cd $NEWW && git init -q && echo hi > README && git add . && git commit -qm init)

# A0b: the file under the NEW path's slug (what carry_project_dirs does on one device)
mkdir -p $S/m2/acctD/projects/$NEW && cp transcript.jsonl $S/m2/acctD/projects/$NEW/$ID.jsonl
$S/bin/cl $S/m2/home $S/m2/acctD MACHINE2-D $NEWW -p --resume $ID --model claude-sonnet-5-6 "Which word?" < /dev/null
# → STUB#6 cred=MACHINE2-D messages=7 history_has_PELICAN-7=yes   (exit 0)

# A0a: the file left under the OLD path's slug, resumed from the new path
mkdir -p $S/m2/acctC/projects/$OLD && cp transcript.jsonl $S/m2/acctC/projects/$OLD/$ID.jsonl
$S/bin/cl $S/m2/home $S/m2/acctC MACHINE2-C $NEWW -p --resume $ID --model claude-sonnet-5-6 "Which word?" < /dev/null
# → STUB#5 cred=MACHINE2-C messages=7 history_has_PELICAN-7=yes   (exit 0)
```

**Evidence.** The request after the move carries all earlier turns. It sends
the **recorded** system prompt unchanged (old path), then a message the CLI
adds by itself:

```
system | # Environment … Primary working directory: …/m1/work/acme-api        (recorded on the first turn)
system | # Environment update
         - Primary working directory: …/m2/elsewhere/wt/acme-api-moved (was …/m1/work/acme-api)
```

Sending the recorded system prompt unchanged is what `--system-prompt-snapshot
on` (the default) promises: "every later request and resume sends the record
as-is, even when a later launch passes different text". That is good for the
API's prefix checks on thinking blocks: a move does not change `system`, so
the move alone should not trigger a "bound to a different conversation" error.

Transcript lines after the resume (A0b file, 36 → 48 lines). New lines carry
the new `cwd`:

```
user       cwd=…/m2/elsewhere/wt/acme-api-moved  Which word?
assistant  cwd=…/m2/elsewhere/wt/acme-api-moved  thinking sig=SIG-ISSUED-TO-MACHINE2-D
assistant  cwd=…/m2/elsewhere/wt/acme-api-moved  STUB#6 cred=MACHINE2-D messages=7 history_has_PELICAN-7=yes
```

**Interactive launch, the way MindFlock starts it** (private tmux socket
`-L t008spike`, config dir pre-seeded the way MindFlock pre-trusts: onboarding
done, key approved, folder trusted):

```sh
tmux -L t008spike new-session -d -s spike -x 160 -y 45 \
  "$S/bin/cl $S/m2/home $S/m2/acctG MACHINE2-G $NEWW --resume $ID --model claude-sonnet-5-6"
```

The screen showed the earlier turns. A typed prompt was answered with the
whole history (`STUB#7 cred=MACHINE2-G messages=7 history_has_PELICAN-7=yes`),
and the request carried the same `# Environment update` message.

**Two findings for T-103:**

- In 2.1.357, `--resume <id>` finds the file even under the **old** path's
  slug (A0a). The comment at `backend/providers/claude.py:915` ("`--resume
  <id>` only looks in the current folder's") is out of date for this version.
  Still put the file under the **new** slug: the CLI appends to whichever file
  it found, and MindFlock's own readers (`transcript_blocks`, `session_stats`,
  `last_assistant_text`) look it up by the workdir's slug.
- Not tested: carrying `todos/` and `file-history/` for that id. The
  conversation resumes without them; only the todo list and file rewind
  history would be missing.

## B0b: Codex, rollout copy under a second `CODEX_HOME`

```sh
CID=01a2a57a-4358-7ce1-b6fd-6e7d22111460     # printed by the first run
# 1. Account A, in machine 1's folder
$S/bin/cx $S/cx/homeA ACCOUNT-A $S/m1/work/acme-api exec --skip-git-repo-check "Remember the word PELICAN-7." < /dev/null
# → STUB#8 cred=-ACCOUNT-A input_items=4 … ; rollout written to
#   homeA/sessions/2026/12/23/rollout-2026-12-23T19-36-23-$CID.jsonl
#   containing "encrypted_content":"ENC-ISSUED-TO--ACCOUNT-A-turn8"

# 2. Copy the rollout to account B, resume from machine 2's folder
mkdir -p $S/cx/homeB/sessions/2026/12/23 && cp <rollout> $S/cx/homeB/sessions/2026/12/23/
$S/bin/cx $S/cx/homeB ACCOUNT-B $NEWW exec --skip-git-repo-check resume $CID "Which word did I ask you to remember?" < /dev/null
# → STUB#9 cred=-ACCOUNT-B input_items=8 history_has_PELICAN-7=yes
#     replayed_encrypted_reasoning=['ENC-ISSUED-TO--ACCOUNT-A-turn8']   (exit 0)
```

**Evidence.** Request #9 (`store=False`, `include=['reasoning.encrypted_content']`):

```
message developer | You are a coding agent running in the Codex CLI …
message user      | <environment_context> <cwd>…/m1/work/acme-api</cwd> …
message user      | Remember the word PELICAN-7.
reasoning         | enc= ENC-ISSUED-TO--ACCOUNT-A-turn8          ← A's encrypted reasoning, sent with B's key
message assistant | STUB#8 cred=-ACCOUNT-A …
message user      | Which word did I ask you to remember?
```

The resumed turns were appended to the copied rollout. Its `turn_context`
records still said the **old** folder:

```
21 turn_context  cwd=…/m1/work/acme-api        ← launched from …/acme-api-moved
25 response_item reasoning  ENC-ISSUED-TO--ACCOUNT-B-turn9
```

**Fallback that resumes without A's reasoning (proven offline):** drop the
`response_item` records whose `payload.type` is `reasoning` from the copy:

```sh
python3 -I -c '
import json,sys
src,dst=sys.argv[1:]
with open(dst,"w") as o:
    for l in open(src):
        r=json.loads(l)
        if r.get("type")=="response_item" and r.get("payload",{}).get("type")=="reasoning": continue
        o.write(l)' <rollout> $S/cx/homeC/sessions/2026/12/23/<same name>
$S/bin/cx $S/cx/homeC ACCOUNT-C $NEWW exec --skip-git-repo-check resume $CID "Which word?" < /dev/null
# → STUB#10 cred=-ACCOUNT-C input_items=7 history_has_PELICAN-7=yes replayed_encrypted_reasoning=[]   (exit 0)
```

**The working folder after a move.** Without `-C`, Codex keeps working in the
folder the rollout recorded (above). With `-C <new folder>` it sends a fresh
`<environment_context>` with the new folder and records it:

```sh
$S/bin/cx $S/cx/homeD ACCOUNT-D $NEWW exec --skip-git-repo-check -C $NEWW resume $CID "Which word?" < /dev/null
# request: … <environment_context><cwd>…/m1/work/acme-api</cwd> … then
#            <environment_context><cwd>…/m2/elsewhere/wt/acme-api-moved</cwd>
# rollout:  4 × "cwd":"…/m1/work/acme-api", 4 × "cwd":"…/acme-api-moved"
```

The interactive `codex resume <id>`, launched from a different folder, **stops on
a question** (default = the old folder):

```
  Working directory · resume
› 1. Use session directory (…/m1/work/acme-api)
  2. Use current directory (…/m2/elsewhere/wt/acme-api-moved)
  3. Always use session directory
  4. Always use current directory
```

With `codex -C <new folder> resume <id>` that question does not appear. Codex
then asks to trust **both** folders, the new one and the recorded old one (in
this test the old path existed; on a real second device it will not). After
trusting, the next prompt carried the new folder and A's reasoning
(`STUB#3 cred=-ACCOUNT-E input_items=9 … replayed_encrypted_reasoning=['ENC-ISSUED-TO--ACCOUNT-A-turn8']`).

### What the real API does with it (public reports, not tested)

- OpenAI community thread, 2026-02-22, "Codex App: Cannot resume session after
  API key switch": after hitting a limit on a ChatGPT login and switching to
  an API key on another organization, the resume failed with
  `"code": "invalid_encrypted_content"`, "Encrypted content organization_id did
  not match the target organization."
  <https://community.openai.com/t/codex-app-cannot-resume-session-after-api-key-switch-encrypted-content-organization-id-mismatch/1374803>.
  The one workaround offered there (not from OpenAI staff) was to remove the
  reasoning items from the local conversation file.
- A proxy vendor's incident report (2026-02-24) shows the same error, "The
  encrypted content for item rs_… could not be verified", when follow-ups were
  routed to a different organization's key:
  <https://docs.litellm.ai/blog/responses-api-encrypted-content-incident>.

So the reasoning items are bound to the organization. Two ChatGPT logins are
two organizations unless they share a workspace. Expect the raw copy to fail
and the stripped copy to work. E3 checks both.

## What this means for the build tickets

- **T-114 (share history):** required. Without a shared `projects/`, or a
  copy of the one `.jsonl`, account B reports "No conversation found"
  (negative control above).
- **T-113 (switch and continue), Claude:** keep the design (same id,
  `--resume <id>` under the next account), but **do not ship it as "nothing
  lost" until E1 passes.** Detect a failed continue: a 403 in the first turn
  after the switch, or a refusal or question from the CLI on resume. Then
  fall back to `session_handoff.for_session` with the fixed reason "This agent
  can't continue a conversation on another account; it starts fresh with a
  summary." Budget for the first turn on the new account re-reading the
  whole conversation uncached.
- **T-113, Codex:** do not resume the raw rollout under another account.
  Either (a) write a copy without `reasoning` items and resume that (the
  visible conversation, tool calls and results survive; the hidden reasoning
  of earlier turns does not), or (b) use the summary hand-off. (a) is the
  better default if E3 confirms it.
- **T-103 (carry across devices), Claude:** works as designed. Put the file
  under the target account's config dir at the **new** worktree's slug and
  launch `--resume <id>`. The CLI tells the model about the new path, so the
  move line in SPEC §13.1 ("You were moved from … Your files and branch are
  unchanged. Continue.") is enough. It need not repeat the path. If the
  target device is signed in to a **different** Claude account than the
  source, this is also B0 and needs E1.
- **T-103, Codex:** copy the rollout into `sessions/YYYY/MM/DD/` under the
  target's `CODEX_HOME`, launch `codex -C <new worktree> resume <id>`, and
  pre-trust the new folder (and expect a trust question for the old recorded
  path, see E3). Strip `reasoning` items when the target signs in to a
  different organization.

## Owner experiments (need real accounts or a second device; not run)

Rules for all three: use scratch config dirs made for the experiment; never
point at `~/.claude`, `~/.codex` or `~/.mindflock`; never copy a credential
file between dirs (sign in fresh in each one). Sign the scratch dirs out
afterwards (`/logout` inside each) and delete them.

### E1: Claude across two real accounts (decides B0)

Needs two Claude logins that are different organizations (for example
Personal and Work). About 10 minutes.

```sh
S=$(mktemp -d); mkdir -p $S/shared $S/A $S/B $S/work/r
ln -s $S/shared $S/A/projects; ln -s $S/shared $S/B/projects
cd $S/work/r && git init -q && echo hi > README && git add . && git commit -qm init

CLAUDE_CONFIG_DIR=$S/A claude --model sonnet      # /login as account A
#   > Remember the word PELICAN-7. Then think hard and list 3 risks of renaming README.
#   > (any tool call) Run ls and tell me what you see.
#   /exit ; note the id: ls $S/shared/*/

CLAUDE_CONFIG_DIR=$S/B claude --resume <id>       # /login as account B if asked
#   > Which word did I ask you to remember? Then run ls again.
CLAUDE_CONFIG_DIR=$S/B claude -p --resume <id> "Which word?"
CLAUDE_CONFIG_DIR=$S/B claude -p --resume <id> --allow-account-switch "Which word?"
```

Record for each of the three B runs: any question or refusal on screen, any
403 / `permission_error`, whether the answer names PELICAN-7, and the last 10
lines of `$S/shared/*/<id>.jsonl`. Repeat once with `--model opus-5.5` (its
thinking is not account-bound) to tell a thinking-related failure from a
conversation-level one. **Pass** = interactive B continues with the history,
no 403.

### E2: Claude on a real second device (confirms A0)

Same account on both devices. On device 1, in a scratch worktree, start a
conversation (`CLAUDE_CONFIG_DIR=$S/A claude`, "Remember PELICAN-7", one tool
call), exit, then copy **only** `$S/A/projects/<slug>/<id>.jsonl` to device 2:

```sh
# device 2 (signed in the normal way in a scratch config dir):
W=/some/other/path/r; mkdir -p $W && cd $W && git init -q
SLUG=$(pwd | sed 's/[^a-zA-Z0-9]/-/g'); mkdir -p $C/projects/$SLUG
cp <id>.jsonl $C/projects/$SLUG/
CLAUDE_CONFIG_DIR=$C claude --resume <id>
#   > Which word? Then run pwd.
```

**Pass** = it names PELICAN-7, `pwd` prints the new path, and the transcript's
new lines carry the new `cwd`. Note both devices' `claude --version`. A much
older CLI on the target reading a newer transcript is the remaining risk.

### E3: Codex across two real accounts (decides B0b)

Needs two Codex sign-ins in different organizations (two ChatGPT accounts,
or a ChatGPT login and an API key on another organization).

```sh
S=$(mktemp -d); mkdir -p $S/A $S/B $S/C $S/work/r $S/moved/r
CODEX_HOME=$S/A codex login                        # account A
cd $S/work/r && CODEX_HOME=$S/A codex exec --skip-git-repo-check \
  -c model_reasoning_effort=high "Remember the word PELICAN-7, then reason about 3 risks of renaming README."
R=$(ls $S/A/sessions/*/*/*/rollout-*.jsonl); ID=<uuid at the end of $R>
grep -c '"encrypted_content"' $R                   # expect ≥ 1

CODEX_HOME=$S/B codex login                        # account B
mkdir -p $S/B/sessions/x/y/z && cp $R $S/B/sessions/x/y/z/
CODEX_HOME=$S/B codex exec --skip-git-repo-check -C $S/moved/r resume $ID "Which word?"
#   expected: 400 invalid_encrypted_content

CODEX_HOME=$S/C codex login                        # account B again, fresh dir
mkdir -p $S/C/sessions/x/y/z
python3 -I -c '<the strip script from B0b>' $R $S/C/sessions/x/y/z/$(basename $R)
CODEX_HOME=$S/C codex exec --skip-git-repo-check -C $S/moved/r resume $ID "Which word?"
#   expected: answers PELICAN-7
```

Then once interactively: `CODEX_HOME=$S/C codex -C $S/moved/r resume $ID`.
Note every question it asks (folder trust for the old path that does not
exist on this device?).

## Found, not fixed (outside this ticket's fence)

1. **Codex resume after a move stops on a question.** MindFlock resumes Codex
   with `codex [flags] resume {id}` (`backend/providers/config.py`,
   `resume_id_flag`) and no `-C`, and `codex.carry_workdir` says nothing needs
   carrying. Codex 0.172.0 launched in a different folder from the recorded
   one shows "Working directory · resume", defaulting to the **old** folder.
   Nothing in `backend/` answers it (no match for "Use session directory").
   This probably affects today's same-device "move to folder" too, not only
   T-103. Fix: add `-C {workdir}` to the resume launch, or pass the folder as
   a global flag. Verified with `codex -C <dir> resume <id>` above.
2. **Stale comment** at `backend/providers/claude.py:915`: in 2.1.357,
   `--resume <id>` also finds a transcript under another folder's slug (A0a).
   Copying to the new slug is still right, for MindFlock's own readers.

## Safety record

- Everything ran under scratch dirs (`$S` = this worker's scratch folder),
  `env -i`, a scratch `HOME`, dummy keys and the local stub. Telemetry,
  autoupdate and error reporting were off.
- `~/.claude/projects` holds no trace of the spike's session id
  (`grep -rl 11111111-2222-4333-8444-555555555555 ~/.claude/projects` matched
  only this worker's own session log, which contains the commands). `~/.codex`
  and `~/.mindflock` were never pointed at.
- **One slip:** in the first interactive Claude attempt the config dir was not
  pre-seeded. Pressing Enter through onboarding took the "No (recommended)"
  default on the API-key question, which led to the sign-in screen
  ("Browser didn't open? Use the URL below to sign in"). The tmux server was
  killed there. No code was pasted, nothing was signed in, and the scratch
  config dir holds no credential. A browser tab with a sign-in page may have
  opened on the owner's screen. It can be closed.
- The stub was stopped once with `pkill -f` on a pattern that only matched
  it (`spike/bin/stub.py 18799`). The worker rules forbid `pkill -f`; later
  stops used the PID.

## Appendix A: the stub model API (`$S/bin/stub.py`)

Python standard library only. Usage: `python3 -I stub.py <port> <log.jsonl>`.

```python
"""Stub model API for the resume spike: logs every request, answers both
the Anthropic Messages API and the OpenAI Responses API with canned replies
that say what history the request carried."""
import json, sys, itertools
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = sys.argv[2]
counter = itertools.count(1)

def texts(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from texts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from texts(v)

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        with open(LOG, "a") as f:
            f.write(json.dumps({"method": "GET", "path": self.path}) + "\n")
        self._send(200, json.dumps({"data": [], "models": []}))
    def do_HEAD(self):
        self._send(200, "")
    def do_POST(self):
        n = int(self.headers.get("content-length", 0) or 0)
        raw = self.rfile.read(n)
        try:
            body = json.loads(raw)
        except Exception:
            body = {"_raw": raw[:2000].decode("utf8", "replace")}
        k = next(counter)
        cred = self.headers.get("x-api-key") or self.headers.get("authorization") or ""
        with open(LOG, "a") as f:
            f.write(json.dumps({"n": k, "method": "POST", "path": self.path,
                                "cred": cred, "headers": {k.lower(): v for k, v in self.headers.items() if k.lower() not in ("x-api-key","authorization")}, "body": body}) + "\n")
        alltext = "\n".join(texts(body))
        seen = "PELICAN-7" in alltext
        if self.path.startswith("/v1/messages/count_tokens"):
            return self._send(200, json.dumps({"input_tokens": 10}))
        if self.path.startswith("/v1/messages"):
            return self.anthropic(body, k, seen, cred)
        if "/responses" in self.path:
            return self.openai_responses(body, k, seen, cred)
        self._send(200, "{}")
    def anthropic(self, body, k, seen, cred):
        msgs = body.get("messages", [])
        reply = (f"STUB#{k} cred={cred[-10:]} messages={len(msgs)} "
                 f"history_has_PELICAN-7={'yes' if seen else 'no'}")
        content = []
        if body.get("thinking"):
            content.append({"type": "thinking", "thinking": "stub thought",
                            "signature": f"SIG-ISSUED-TO-{cred[-10:]}"})
        content.append({"type": "text", "text": reply})
        msg = {"id": f"msg_{k}", "type": "message", "role": "assistant",
               "model": body.get("model", "stub"), "content": content,
               "stop_reason": "end_turn", "stop_sequence": None,
               "usage": {"input_tokens": 10, "output_tokens": 5}}
        if not body.get("stream"):
            return self._send(200, json.dumps(msg))
        ev = []
        start = dict(msg, content=[], stop_reason=None)
        ev.append(("message_start", {"type": "message_start", "message": start}))
        for i, c in enumerate(content):
            if c["type"] == "thinking":
                ev.append(("content_block_start", {"type": "content_block_start", "index": i,
                           "content_block": {"type": "thinking", "thinking": "", "signature": ""}}))
                ev.append(("content_block_delta", {"type": "content_block_delta", "index": i,
                           "delta": {"type": "thinking_delta", "thinking": c["thinking"]}}))
                ev.append(("content_block_delta", {"type": "content_block_delta", "index": i,
                           "delta": {"type": "signature_delta", "signature": c["signature"]}}))
            else:
                ev.append(("content_block_start", {"type": "content_block_start", "index": i,
                           "content_block": {"type": "text", "text": ""}}))
                ev.append(("content_block_delta", {"type": "content_block_delta", "index": i,
                           "delta": {"type": "text_delta", "text": c["text"]}}))
            ev.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
        ev.append(("message_delta", {"type": "message_delta",
                   "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                   "usage": {"output_tokens": 5}}))
        ev.append(("message_stop", {"type": "message_stop"}))
        self._send(200, "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in ev),
                   "text/event-stream")
    def openai_responses(self, body, k, seen, cred):
        inp = body.get("input", [])
        enc = [i.get("encrypted_content") for i in inp
               if isinstance(i, dict) and i.get("type") == "reasoning"]
        reply = (f"STUB#{k} cred={cred[-10:]} input_items={len(inp)} "
                 f"history_has_PELICAN-7={'yes' if seen else 'no'} "
                 f"replayed_encrypted_reasoning={enc}")
        rid = f"resp_{k}"
        items = [
            {"type": "reasoning", "id": f"rs_{k}",
             "summary": [{"type": "summary_text", "text": "stub reasoning"}],
             "encrypted_content": f"ENC-ISSUED-TO-{cred[-10:]}-turn{k}"},
            {"type": "message", "id": f"msg_{k}", "role": "assistant", "status": "completed",
             "content": [{"type": "output_text", "text": reply, "annotations": []}]},
        ]
        ev = [{"type": "response.created", "response": {"id": rid}}]
        for it in items:
            ev.append({"type": "response.output_item.done", "item": it})
        ev.append({"type": "response.completed", "response": {"id": rid, "usage": {
            "input_tokens": 10, "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 5, "output_tokens_details": {"reasoning_tokens": 1},
            "total_tokens": 15}}})
        self._send(200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in ev),
                   "text/event-stream")

ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
```

## Appendix B: `$S/bin/cl` (Claude in a sealed environment)

```sh
#!/bin/sh
# usage: cl <home> <config-dir> <account-tag> <cwd> claude-args...
H=$1; C=$2; A=$3; W=$4; shift 4
cd "$W" && exec env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.local/bin TERM=dumb \
  HOME="$H" CLAUDE_CONFIG_DIR="$C" \
  ANTHROPIC_BASE_URL=http://127.0.0.1:18799 ANTHROPIC_API_KEY="sk-ant-api03-dummy-$A" \
  DISABLE_TELEMETRY=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 DISABLE_AUTOUPDATER=1 DISABLE_ERROR_REPORTING=1 \
  claude "$@"
```

For an interactive run, pre-seed `<config-dir>/.claude.json` first, or the
onboarding screens lead to a sign-in:

```json
{"hasCompletedOnboarding": true, "theme": "dark",
 "customApiKeyResponses": {"approved": ["<last 20 chars of the dummy key>"], "rejected": []},
 "projects": {"<worktree path>": {"hasTrustDialogAccepted": true, "hasCompletedProjectOnboarding": true}}}
```

## Appendix C: `$S/bin/cx` (Codex in a sealed environment)

```sh
#!/bin/sh
# usage: cx <codex-home> <account-tag> <cwd> codex-args...
C=$1; A=$2; W=$3; shift 3
mkdir -p "$C"
cat > "$C/config.toml" <<TOML
model = "gpt-stub"
model_provider = "stub"
check_for_update_on_startup = false
[model_providers.stub]
name = "stub"
base_url = "http://127.0.0.1:18799/v1"
env_key = "STUB_KEY"
wire_api = "responses"
[analytics]
enabled = false
TOML
cd "$W" && exec env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin TERM=${TERM_OVERRIDE:-dumb} \
  HOME="$C/../home" CODEX_HOME="$C" STUB_KEY="sk-dummy-$A" codex "$@"
```

For the interactive TUI, run it with `TERM_OVERRIDE=xterm-256color`.
