# All 44 agents, evenly: the words the UI should show (w175)

Each bundled agent CLI either has a MindFlock 1.0 feature or says plainly
that it lacks it. `GET /api/providers` sends, for every agent, one row per
feature: `{feature, title, has, words}` (`backend/providers/capabilities.py`;
see [web-api.md](../web-api.md) and
[providers.md](../providers.md#the-10-features-evenly-capabilitiespy)).
Where `has` is false, `words` is the sentence to show instead of a control
that does nothing.

No frontend or phone file reads the field yet. This page lists the places
that should, with the words, so the helper who owns those files can apply
them. Line numbers are from `25cc5b948`.

## Where the UI should read `words`

The session row (`/api/instances`) carries no capability flags: look the
row's agent up in `/api/providers` by its `program` and read the feature's
row.

| What goes wrong today | Where | Feature | Example words |
|---|---|---|---|
| Sleep is offered, but the server refuses it for cline, amp, openclaw, ante, jcode and prime-agent (`backend/web/core/sleep.py:764`) | `frontend/src/lib/sessionActionTable.ts:435-440`; `frontend/src/components/bars/items/memory/thisComputerModel.ts:416` with `MemoryPopover.tsx:216-220`; `backend/web/static/mobile-select.js:43,192`; `frontend/src/lib/wake.ts:59-68` shows the raw refusal | `wake` | "Cline doesn't sleep: it can't resume its conversation, so it stays running." |
| "Resuming its conversation", which is false for those six (done: every place below reads the `resume` row; several agents at once through `lib/capabilities.freshStarts`) | `OfflineBar.tsx:164`, `HeldBody.tsx:111`, `SkyDrawer.tsx:157`, `lib/decisions.ts:660,695`, `omnibox/verbRows.ts:89,96`, `lib/sessionActionTable.ts:443`, `lib/sessionState.ts:824`, `grid/Pane.tsx:894` | `resume` | "Restarts Cline fresh: it can't pick up its last conversation." |
| The Workers menu ("Ask for workers once", "Workers on every prompt", Alt+G) for a CLI that gets no MindFlock tools | `lib/sessionMenu.ts:631-649`, `lib/sessionActionTable.ts:269-275,296-311` | `mcp` | "Aider doesn't get MindFlock's tools: it can't see or message other sessions." |
| Loop's "Clear the agent's context each run", which only claude, codex and copilot can do (done: the run still goes, and its note says so, by the agent's label; `flights.loop_back` carries the Loop's `why`) | `backend/web/core/flight_kinds/loop.py:489`, `flights/StopParts.tsx:592`, `lib/flightDiagram.ts:376` | (its own check: the CLI's clear command) | "Gemini CLI has no clear-context command, so this run carries on in the same conversation." |
| Cost shows ~$0.00 when tokens can't be read | `lib/paneMenuReadout.ts:21-26` | `usage` | "MindFlock can't read Cline's token use: its cost is unknown, not $0." |
| Move copy says "nothing is lost", but without `device_carry` the conversation travels as a summary (done: `/api/providers` sends `carry`; `lib/capabilities.summaryMove`) | `devices/MoveToMenu.tsx:289`, `MemoryPopover.tsx:212` | (its own check: `device_carry`) | "Gemini CLI's conversation goes as a summary." |
| Plan first copy says "pick Claude" | `dialogs/newSession/PromptFold.tsx:158,172`; `CodeMapTab.tsx:540` assumes plan support before the first poll (should default to false) | `plan` | "Plan first isn't available for Codex: it starts working right away." |
| The row reads idle while the agent waits on a question it can't see | the session row's state chip and the Needs you list | `activity` | see the table below |

Smaller fixes that need no new words:

- The Account menu lists other agents' accounts (`grid/Pane.tsx:1059-1062`,
  `lib/paneHeader.ts:688-697`, `AccountChip.tsx:52` with
  `lib/accountRows.ts:27-48`): filter by `supported_agents` (done:
  `lib/accountRows.fitsAgent`, the same rule the New dialog steers by;
  the session's own pin stays).
- Voice "interrupt" always sends Escape (`lib/voiceDesktop.ts:3816`,
  `backend/web/routes/voice.py:566-572`, `mobile.js:11085`): use the
  provider's Stop key.
- `SessionPanel.tsx:196-201` says "Agent hasn't used any tools" for a CLI with
  no tool feed.
- `lib/workersRequest.ts:43` types a Claude model id into any agent's session.
- `settings/Spending.tsx:71-77` and `SharedMcpServers.tsx:104,116` use
  Claude-only wording; `ideaWords.ts:166,323` gates on Claude's usage.
- `mobile-computers.js:270` names only 8 agents; `mobile.js:16898` builds a
  name from the id instead of `label`; `mobile.html:381` uses `/compact` as its
  example.

Already gated right (no change): the effort and model pickers, the answer and
plan cards, the guard pill, the phone's terminal keys.

## The session row for the 34 agents MindFlock can't read

Ten agents have their screens read for working and needs you: claude, codex,
antigravity, aider, opencode, cline, goose, copilot, gemini and qwen. For the
other 34 MindFlock only sees whether the screen is changing, so a row that
says Idle may be an agent waiting on a question. For those, the row should
say this line (served as `words` of the `activity` row) instead of a state
it can't know:

| Agent | The row's line |
|---|---|
| `amp` | MindFlock can't see when Amp is waiting for you: open it to check. |
| `ante` | MindFlock can't see when Ante is waiting for you: open it to check. |
| `auggie` | MindFlock can't see when Auggie is waiting for you: open it to check. |
| `autohand` | MindFlock can't see when Autohand Code is waiting for you: open it to check. |
| `codebuddy` | MindFlock can't see when CodeBuddy Code is waiting for you: open it to check. |
| `command-code` | MindFlock can't see when Command Code is waiting for you: open it to check. |
| `continue` | MindFlock can't see when Continue CLI is waiting for you: open it to check. |
| `crush` | MindFlock can't see when Crush is waiting for you: open it to check. |
| `cursor` | MindFlock can't see when Cursor CLI is waiting for you: open it to check. |
| `devin` | MindFlock can't see when Devin is waiting for you: open it to check. |
| `droid` | MindFlock can't see when Factory Droid is waiting for you: open it to check. |
| `dsh` | MindFlock can't see when DeepSeek Harness is waiting for you: open it to check. |
| `freebuff` | MindFlock can't see when Freebuff is waiting for you: open it to check. |
| `grok` | MindFlock can't see when Grok Build is waiting for you: open it to check. |
| `hermes` | MindFlock can't see when Hermes Agent is waiting for you: open it to check. |
| `jcode` | MindFlock can't see when jcode is waiting for you: open it to check. |
| `kilo` | MindFlock can't see when Kilo Code is waiting for you: open it to check. |
| `kimi` | MindFlock can't see when Kimi Code is waiting for you: open it to check. |
| `kiro` | MindFlock can't see when Kiro CLI is waiting for you: open it to check. |
| `mimo-code` | MindFlock can't see when MiMo Code is waiting for you: open it to check. |
| `minimax-code` | MindFlock can't see when MiniMax Code is waiting for you: open it to check. |
| `mistral-vibe` | MindFlock can't see when Mistral Vibe is waiting for you: open it to check. |
| `muse` | MindFlock can't see when Muse Code is waiting for you: open it to check. |
| `omp` | MindFlock can't see when Oh My Pi is waiting for you: open it to check. |
| `openclaude` | MindFlock can't see when OpenClaude is waiting for you: open it to check. |
| `openclaw` | MindFlock can't see when OpenClaw is waiting for you: open it to check. |
| `pi` | MindFlock can't see when Pi is waiting for you: open it to check. |
| `prime-agent` | MindFlock can't see when Prime Agent is waiting for you: open it to check. |
| `qoder` | MindFlock can't see when Qoder is waiting for you: open it to check. |
| `qoder-cn` | MindFlock can't see when Qoder CN is waiting for you: open it to check. |
| `reasonix` | MindFlock can't see when Reasonix is waiting for you: open it to check. |
| `rovo` | MindFlock can't see when Rovo Dev is waiting for you: open it to check. |
| `trae` | MindFlock can't see when TRAE CLI is waiting for you: open it to check. |
| `zcode` | MindFlock can't see when ZCode is waiting for you: open it to check. |

Each line goes away by itself once that agent's screen is read (a live
capture adds `[classify]` patterns; `tests/unit/test_all_agents_even.py`
then fails until `activity` comes off its `lacks`).
