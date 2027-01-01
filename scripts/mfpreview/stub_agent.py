"""The preview's stub ``claude``: a scripted screen instead of an agent.

:func:`render` returns the executable written to ``<scratch>/bin/claude``,
with the scratch paths baked in. Each session finds its ROLE in
``<scratch>/roles.json`` by its tmux session name (``mindflock_<title>``)::

    {"<title>": {"screen": "working" | "idle" | "ask" | "choose" | "steps" | "plan" | "odd" | "file" | "crash",
                 "lines": ["what the agent said", ...],   # "▎ …": a quote
                 "ask": {"tool": "Bash command", "command": "uv add redis",
                         "why": "Add redis as a dependency"},
                 "files": {"path/in/worktree": "content"},   # written once
                 "commit": "message",                        # files committed
                 "plan": "# Title\n\n1. a step",           # screen "plan"
                 "file": "/abs/path/x.screen.txt"}}       # screen "file"

The ``file`` screen paints a recorded screen as it is (a dialog from
``tests/unit/data/dialogs``: an edit with its diff, a question's second step
with boxes, a folder-trust gate), so the preview shows the real layouts.

The ``plan`` screen is Claude Code 2.1.358's plan prompt: the plan (Markdown,
any length) in a box, then its four choices. It makes no hook call, so a
card reads the plan from the screen (and its scrollback, for a long one).

The screens copy the layouts the claude provider classifies
(``tests/unit/data/dialogs``): ``esc to interrupt`` under a rising token
counter reads as working; a ``Do you want to proceed?`` menu parses as a
question with answer buttons; a quiet prompt box settles to idle; ``crash``
exits 1 so the session goes offline. The stub also answers what the server
asks a CLI out of band (``--version``, ``agents``, ``-p``) at once, and it is
interactive enough to look alive: any key on a question, or a typed line +
Enter on the prompt, turns it "working" for a few seconds, then idle again.
Launched with a prompt (``claude [flags] "<prompt>"``, as a session with a
first prompt starts), it shows that prompt first and works on it a few
seconds before it settles idle, unless its role names a screen, so a walk
through the preview sees its first prompt go in.
It turns bracketed paste on, as Claude Code does, so a multi-line prompt the
server pastes is ONE prompt, never a submit per line.
Its prompt box echoes what you type (Ctrl+U clears it) and shows a dim
placeholder when empty, as Claude Code does — enough for "Writing…".

The roles file is re-read every couple of seconds, so a scenario can move a
session to another screen while the preview runs. Nothing here calls a model,
the network or a real ``claude``.
"""

from __future__ import annotations

STUB = r"""#!{python}
# MindFlock preview stub "claude" (scripts/mfpreview/stub_agent.py).
import json, os, re, select, subprocess, sys, time

ROLES = {roles!r}
MARKERS = {markers!r}
#: Every key that reaches a prompt screen, one JSON line each, written
#: before the screen changes: {{"title", "screen", "keys", "at"}}. A test reads
#: it to know the key arrived, and on which screen.
KEYS_LOG = os.path.join(os.path.dirname(ROLES), "keys.log")
TMUX = {tmux!r}
GITCONFIG = {gitconfig!r}
SUBCOMMANDS = ("auth", "login", "logout", "doctor", "mcp", "update", "config",
               "install", "setup-token", "plugin", "migrate-installer")

args = sys.argv[1:]
if "--version" in args or "-v" in args:
    print("2.1.0 (MindFlock preview stub)")
    sys.exit(0)
if args and args[0] == "agents":
    sys.exit(1)
if args and args[0] in SUBCOMMANDS:
    sys.exit(0)
if "-p" in args or "--print" in args:
    print("(preview stub) no model is called in the MindFlock preview.")
    sys.exit(0)

#: Flags of claude's that take a value: the word after one is not the prompt.
VALUE_FLAGS = ("--session-id", "--resume", "-r", "--mcp-config", "--settings",
               "--model", "--permission-mode", "--append-system-prompt",
               "--system-prompt", "--add-dir", "--agents", "--allowedTools",
               "--disallowedTools", "--fallback-model", "--output-format",
               "--input-format", "--setting-sources", "--plugin-dir")


def launch_prompt(argv):
    # The prompt claude was launched with (claude [flags] "<prompt>", as the
    # launcher starts a session with a first prompt), or "".
    words, skip = [], False
    for a in argv:
        if skip:
            skip = False
        elif a.startswith("-"):
            skip = a in VALUE_FLAGS
        else:
            words.append(a)
    return words[-1].strip() if words else ""


ASKED = launch_prompt(args)


def session_name():
    pane = os.environ.get("TMUX_PANE", "")
    if not pane:
        return ""
    try:
        out = subprocess.run([TMUX, "display-message", "-p", "-t", pane, "#S"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip()
    except Exception:
        return ""


def tmux_name(title):
    return "mindflock_" + re.sub(r"\s+", "", title).replace(".", "_")


NAME = session_name()


def load_role():
    try:
        roles = json.load(open(ROLES))
    except Exception:
        return "", {{}}
    best = ""
    for title in roles:
        t = tmux_name(title)
        if NAME == t or (NAME.startswith(t) and len(title) > len(best)):
            if NAME == t:
                return title, roles[title]
            best = title
    return best, (roles.get(best) or {{}})


def note_keys(title, mode, keys):
    try:
        with open(KEYS_LOG, "a") as f:
            f.write(json.dumps({{"title": title, "screen": mode, "keys": keys, "at": time.time()}}) + "\n")
    except OSError:
        pass


def write_marker(state):
    if not NAME:
        return
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", NAME)
    try:
        os.makedirs(MARKERS, exist_ok=True)
        tmp = os.path.join(MARKERS, "." + safe + ".tmp")
        with open(tmp, "w") as f:
            json.dump({{"state": state, "ts": time.time()}}, f)
        os.replace(tmp, os.path.join(MARKERS, safe + ".json"))
    except OSError:
        pass


def first_run(role):
    files = role.get("files") or {{}}
    for rel, text in files.items():
        path = os.path.join(os.getcwd(), rel)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
    if files and role.get("commit"):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=GITCONFIG)
        subprocess.run(["git", "add", "-A"], env=env, capture_output=True)
        subprocess.run(["git", "commit", "-qm", role["commit"]], env=env, capture_output=True)


def width():
    try:
        return max(40, os.get_terminal_size().columns)
    except OSError:
        return 100


def height():
    try:
        return max(10, os.get_terminal_size().lines)
    except OSError:
        return 30


def header(title):
    return [
        "",
        " * Claude Code (MindFlock preview stub)",
        "   no model, no login: a scripted screen for " + (title or "this session"),
        "",
    ]


def quote(text):
    # A line starting "▎ " is a blockquote, drawn like Claude Code's: the bar
    # before every row, wrapped one column short of the pane's edge.
    rows, row = [], ""
    for word in text.split(" "):
        nxt = (row + " " + word) if row else "  ▎ " + word
        if row and len(nxt) > width() - 1:
            rows.append(row)
            row = "  ▎ " + word
        else:
            row = nxt
    return rows + [row]


def transcript(role, extra):
    out = []
    prompt = role.get("prompt") or ASKED
    if prompt:
        out += ["> " + prompt, ""]
    for line in (role.get("lines") or []) + extra:
        if line.startswith("▎ "):
            out += quote(line[2:]) + [""]
            continue
        out += [("● " + line) if not line.startswith(" ") else line, ""]
    return out


def prompt_box(footer, typed=""):
    # Like Claude Code: what you typed in the normal colour, else a DIM
    # placeholder — the rows' "Writing…" (core/draft.py) tells them apart.
    rule = "─" * width()
    text = typed if typed else "\033[2mTry \"fix lint errors\"\033[0m"
    return [rule, "❯\xa0" + text, rule, "  " + footer]


def paint(lines, bottom):
    h = height()
    body = lines[-max(1, h - len(bottom) - 1):]
    pad = max(0, h - len(body) - len(bottom) - 1)
    sys.stdout.write("\033[2J\033[H" + "\n".join(body + [""] * pad + bottom))
    sys.stdout.flush()


SPIN = "✢✳✶✻✽"
VERBS = ["Thinking", "Reading", "Editing", "Testing", "Sublimating"]


#: Screen ``steps``: Claude Code 2.1.358's ask with two questions
#: (tests/unit/data/dialogs/claude358_ask_tabs / _review): each step's header,
#: question and choices; a key answers the step shown (its first choice) and
#: the next one comes, then the review with Submit answers / Cancel.
STEPS = [
    ["Color", "Which colour should the button be?", [["Blue", "matches the logo"], ["Green", "stands out more"]]],
    ["Size", "How big should it be?", [["Large", "easier to hit"], ["Small", "takes less room"]]],
]


def steps_screen(step):
    rule = "─" * width()
    tabs = "  Ask  " + "   ".join(h + (" ✔" if i < step else "") for i, (h, _q, _o) in enumerate(STEPS)) + "   Submit"
    lines = [rule, tabs, ""]
    if step < len(STEPS):
        _h, q, opts = STEPS[step]
        lines += ["  " + q]
        for i, (word, why) in enumerate(opts):
            lines += [("  ❯ " if i == 0 else "    ") + "%d. %s" % (i + 1, word), "       " + why]
        lines += ["    %d. Type something else" % (len(opts) + 1), ""]
        lines += ["  ↑/↓ to navigate · ←/→ to switch · enter to select · esc to cancel"]
    else:
        for h, _q, opts in STEPS:
            lines += ["  %s:  %s" % (h, opts[0][0])]
        lines += ["", "  ❯ 1. Submit answers", "    2. Cancel", "",
                  "  ↑/↓ to navigate · ←/→ to switch · enter to select · esc to cancel"]
    return lines


def screen(mode, title, role, extra, t0, tokens, typed="", step=0):
    top = header(title) + transcript(role, extra)
    if mode == "working":
        secs = int(time.time() - t0)
        spin = SPIN[secs % len(SPIN)]
        verb = VERBS[(secs // 6) % len(VERBS)]
        line = "%s %s… (%ds · ↓ %d tokens · thinking)" % (spin, verb, secs, tokens)
        paint(top + [line, ""], prompt_box("⏸ manual mode on · esc to interrupt"))
    elif mode == "ask":
        ask = role.get("ask") or {{}}
        rule = "─" * width()
        cmd = ask.get("command") or "uv add redis"
        why = ask.get("why") or "Add redis as a dependency"
        bottom = [rule, " " + (ask.get("tool") or "Bash command"), "",
                  "   " + cmd, "   " + why, "",
                  " Do you want to proceed?",
                  " ❯ 1. Yes",
                  "   2. Yes, and don't ask again for this command",
                  "   3. No, and tell Claude what to do differently (esc)",
                  "", " Esc to cancel · Tab to amend"]
        paint(top, bottom)
    elif mode == "choose":
        # A question with choices, as Claude Code draws AskUserQuestion.
        ch = role.get("choose") or {{}}
        rule = "─" * width()
        opts = ch.get("options") or [["React", "what the app uses"], ["Svelte", "smaller"], ["Plain HTML", "no build"]]
        bottom = [rule, " ☐ " + (ch.get("header") or "Framework"), "",
                  ch.get("question") or "Which framework should the new page use?", ""]
        for i, opt in enumerate(opts):
            bottom.append(("❯ " if i == 0 else "  ") + "%d. %s" % (i + 1, opt[0]))
            if len(opt) > 1 and opt[1]:
                bottom.append("     " + opt[1])
        bottom += ["  %d. Type something." % (len(opts) + 1), rule,
                   "  %d. Chat about this" % (len(opts) + 2), "",
                   "Enter to select · ↑/↓ to navigate · Esc to cancel"]
        paint(top, bottom)
    elif mode == "steps":
        paint(header(title)[:1], steps_screen(step))
    elif mode == "plan":
        # A plan waiting for approval, as Claude Code 2.1.358 draws it in
        # plan mode (tests/unit/data/dialogs/claude_plan_2_1_358.screen.txt):
        # the plan in a box, then its four choices. A plan taller than the
        # pane scrolls its top away, as it does in a real terminal.
        rule = "─" * width()
        plan = role.get("plan") or "Add a per-user rate limiter to the API."
        inner = max(20, width() - 6)
        box = [" ╭" + "─" * (inner + 2) + "╮"]
        for ln in plan.split("\n"):
            box.append(" │ " + ln[:inner].ljust(inner) + " │")
        box.append(" ╰" + "─" * (inner + 2) + "╯")
        bottom = ([rule, " Ready to code?", "", " Here is Claude's plan:"] + box
                  + ["", " Would you like to proceed?", "",
                     " ❯ 1. Yes, clear context and auto-accept edits (shift+tab)",
                     "   2. Yes, auto-accept edits",
                     "   3. Yes, manually approve edits",
                     "   4. No, keep planning", "", " ctrl-g to edit in Vim"])
        paint(top, bottom)
    elif mode == "file":
        # A recorded screen, as it is (tests/unit/data/dialogs/*.screen.txt).
        try:
            lines = open(role.get("file") or "", encoding="utf-8").read().splitlines()
        except OSError:
            lines = ["(no screen file: " + str(role.get("file")) + ")"]
        # Only the dialog, from the rule above it: the recording's own header
        # and transcript would push its question off a short pane.
        lines = [ln for ln in lines if not ln.startswith("#!")]
        rules = [i for i, ln in enumerate(lines) if ln.startswith("─" * 20)]
        if rules:
            lines = lines[rules[0]:]
        paint(header(title)[:1], lines)
    elif mode == "odd":
        # A dialog no reader knows (buttons in a row, arrows to move): the
        # card shows the session's own terminal for it.
        odd = role.get("odd") or {{}}
        rule = "─" * width()
        bottom = [rule, " " + (odd.get("question") or "Pick a colour scheme for the report"), "",
                  "   " + "   ".join("[ %s ]" % b for b in (odd.get("buttons") or ["Light", "Dark", "Match the system"])),
                  "", " ←/→ to move · Enter to pick"]
        paint(top, bottom)
    else:
        paint(top, prompt_box("? for shortcuts", typed))


def read_keys(timeout):
    if not sys.stdin.isatty():
        time.sleep(timeout)
        return ""
    r, _, _ = select.select([sys.stdin], [], [], timeout)
    if not r:
        return ""
    try:
        return os.read(sys.stdin.fileno(), 1024).decode("utf-8", "replace")
    except OSError:
        return ""


def main():
    title, role = load_role()
    if NAME:
        done = os.path.join(os.environ.get("TMPDIR", "/tmp"), "stub-ran-" + NAME)
        if not os.path.exists(done):
            first_run(role)
            open(done, "w").close()
    if role.get("screen") == "crash":
        sys.stdout.write("\n".join(header(title) + [
            "Error: the agent process crashed (preview stub, on purpose).",
            "  at main (cli.js:1:1)", ""]) + "\n")
        sys.stdout.flush()
        time.sleep(1.5)
        sys.exit(1)
    try:
        import termios, tty
        saved = termios.tcgetattr(sys.stdin.fileno()) if sys.stdin.isatty() else None
        if saved:
            tty.setcbreak(sys.stdin.fileno())
    except Exception:
        saved = None
    mode = role.get("screen") or "idle"
    extra, typed = [], ""
    # Launched with a prompt and given no screen of its own: it works on that
    # prompt a few seconds, as an agent would, then settles idle.
    took_prompt = bool(ASKED) and "screen" not in role
    # Bracketed paste, as Claude Code turns it on: a multi-line prompt the
    # server pastes (``paste-buffer -p``) arrives as ONE paste, its newlines
    # part of the box, not a submit per line (core.agent_sessions).
    pasting, carry = False, ""
    if sys.stdout.isatty():
        sys.stdout.write("\x1b[?2004h")
        sys.stdout.flush()
    t0, tokens, step = time.time(), 120, 0
    busy_until = 0.0
    if took_prompt:
        mode, busy_until = "working", t0 + 6
    last_marker = 0.0
    last_roles = 0.0
    shown = None
    try:
        while True:
            now = time.time()
            if now - last_roles > 2 and not busy_until:
                last_roles = now
                title, role = load_role()
                want = role.get("screen") or "idle"
                if want != mode and want in ("working", "idle", "ask", "choose", "steps", "plan", "odd", "file"):
                    mode, t0, step = want, now, 0
            if busy_until and now > busy_until:
                busy_until = 0.0
                mode = "idle"
                extra.append("(preview stub) Done — nothing was really changed.")
            marker = {{"working": "working", "ask": "clarify", "choose": "clarify", "steps": "clarify",
                       "plan": "clarify", "odd": "clarify", "file": "clarify"}}.get(mode, "idle")
            if marker != shown or (mode == "working" and now - last_marker > 15):
                write_marker(marker)
                shown, last_marker = marker, now
            if mode == "working":
                tokens += 37
            screen(mode, title, role, extra, t0, tokens, typed, step)
            keys = carry + read_keys(1.0)
            carry = ""
            if not keys:
                continue
            # A paste marker split across two reads waits for its rest.
            for mark in ("\x1b[200~", "\x1b[201~"):
                for n in range(len(mark) - 1, 0, -1):
                    if keys.endswith(mark[:n]):
                        keys, carry = keys[:-n], mark[:n]
                        break
                if carry:
                    break
            if pasting or "\x1b[200~" in keys:
                head, _, rest = keys.partition("\x1b[200~") if not pasting else ("", "", keys)
                body, end, tail = rest.partition("\x1b[201~")
                pasting = not end
                typed += body.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ")
                keys = head + tail
                if not keys:
                    continue
            if mode in ("ask", "plan", "choose", "steps", "file"):
                note_keys(title, mode, keys)
            if mode == "steps":
                # A digit or Enter answers the step shown; arrows only move.
                if any(c.isdigit() or c in "\r\n" for c in keys):
                    if step < len(STEPS):
                        step += 1
                    elif "2" in keys:
                        mode, step = "idle", 0
                        extra.append("Cancelled the questions.")
                    else:
                        extra.append("Answered: " + ", ".join(o[0][0] for _h, _q, o in STEPS))
                        mode, t0, busy_until, step = "working", time.time(), time.time() + 5, 0
            elif mode == "ask":
                extra.append("Ran " + ((role.get("ask") or {{}}).get("command") or "the command"))
                mode, t0, busy_until = "working", time.time(), time.time() + 5
            elif mode == "plan":
                extra.append("Plan approved; starting on it.")
                mode, t0, busy_until = "working", time.time(), time.time() + 5
            elif mode in ("choose", "file"):
                extra.append("Answered: " + "".join(c for c in keys if c.isprintable())[:40])
                mode, t0, busy_until = "working", time.time(), time.time() + 5
            elif mode == "idle":
                for ch in keys:
                    if ch in "\r\n":
                        if typed.strip():
                            extra.append("  > " + typed.strip())
                            mode, t0, busy_until = "working", time.time(), time.time() + 6
                        typed = ""
                    elif ch in "\x7f\b":
                        typed = typed[:-1]
                    elif ch == "\x15":  # Ctrl+U clears the box
                        typed = ""
                    elif ch.isprintable():
                        typed += ch
    finally:
        if saved:
            import termios
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, saved)


main()
"""


def render(python: str, roles: str, markers: str, tmux: str, gitconfig: str) -> str:
    """The stub's source with the scratch paths baked in. The interpreter is
    named by absolute path in the shebang (not ``/usr/bin/env``), so the
    process keeps the name ``claude`` the engine's process check looks for."""
    return STUB.format(
        python=python, roles=roles, markers=markers, tmux=tmux, gitconfig=gitconfig
    )
