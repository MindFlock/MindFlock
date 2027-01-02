"""The live round's stand-in ``claude``: a stub that ACTS on what it is told.

The preview's stub (``scripts/mfpreview/stub_agent.py``) plays a screen and
changes nothing. This one does what a real agent does with the three prompts
the live round sends it, and nothing it was not told:

* **its task** (the session's first prompt): writes the files its role names
  in its worktree and commits them, as an agent finishing a first try does;
* **a live check** (any prompt that names a results file ending ``.json``):
  reads from the PROMPT where the product runs, where to write the result,
  in what form and under which plan id, then really opens the page over
  HTTP, compares what it reads with what its task asked for (the quoted
  words in its task), and writes each step's result with what it saw as the
  evidence. Nothing in it knows the answer: a page that shows the words
  passes, one that does not fails, one it cannot reach is "blocked";
* **a note sent back** ("it does not work live … fix it"): reads the note,
  applies its role's next fix to the files in its worktree and commits it.

Every prompt it is given is saved under ``<scratch>/prompts/`` (the test
prints the exact words MindFlock sent), and every action it takes is logged
to ``<scratch>/agent.log``. When the prompt leaves out something it needs
(where to write, the plan id, where the product runs) it says so on its
screen and writes nothing: a real agent would have to guess there too.

Its screens copy the stub's (the layouts the claude provider classifies):
a token counter over ``esc to interrupt`` while it works, a quiet prompt box
when it is idle, and the activity markers the stub writes. Bracketed paste
is on, so a multi-line prompt pasted by the server is one prompt.
"""

from __future__ import annotations

AGENT = r"""#!__PYTHON__
# MindFlock live-round stand-in "claude" (tests/e2e/liveround/_agent.py).
import html, json, os, re, select, subprocess, sys, threading, time
import urllib.request, urllib.error

ROLES = __ROLES__
MARKERS = __MARKERS__
TMUX = __TMUX__
GITCONFIG = __GITCONFIG__
SCRATCH = __SCRATCH__
SUBCOMMANDS = ("auth", "login", "logout", "doctor", "mcp", "update", "config",
               "install", "setup-token", "plugin", "migrate-installer")

args = sys.argv[1:]
if "--version" in args or "-v" in args:
    print("2.1.0 (MindFlock live-round stand-in)")
    sys.exit(0)
if args and args[0] == "agents":
    sys.exit(1)
if args and args[0] in SUBCOMMANDS:
    sys.exit(0)
if "-p" in args or "--print" in args:
    print("(live-round stand-in) no model is called here.")
    sys.exit(0)

ENV = dict(os.environ, GIT_CONFIG_GLOBAL=GITCONFIG)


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


NAME = session_name()
SAFE = re.sub(r"[^A-Za-z0-9_.-]", "_", NAME or "nameless")


def log(msg):
    try:
        with open(os.path.join(SCRATCH, "agent.log"), "a") as f:
            f.write("%s %s %s\n" % (time.strftime("%H:%M:%S"), NAME, msg))
    except OSError:
        pass


def tmux_name(title):
    return "mindflock_" + re.sub(r"\s+", "", title).replace(".", "_")


def load_role():
    try:
        roles = json.load(open(ROLES))
    except Exception:
        return "", {}
    best = ""
    for title in roles:
        t = tmux_name(title)
        if NAME == t:
            return title, roles[title]
        if NAME.startswith(t) and len(title) > len(best):
            best = title
    return best, (roles.get(best) or {})


def state_path():
    return os.path.join(SCRATCH, "agent-state", SAFE + ".json")


def load_state():
    try:
        return json.load(open(state_path()))
    except Exception:
        return {}


def save_state(st):
    os.makedirs(os.path.dirname(state_path()), exist_ok=True)
    tmp = state_path() + ".tmp"
    json.dump(st, open(tmp, "w"))
    os.replace(tmp, state_path())


def save_prompt(text):
    d = os.path.join(SCRATCH, "prompts")
    os.makedirs(d, exist_ok=True)
    n = len([x for x in os.listdir(d) if x.startswith(SAFE + "-")]) + 1
    with open(os.path.join(d, "%s-%02d.txt" % (SAFE, n)), "w") as f:
        f.write(text)


def write_marker(state):
    if not NAME:
        return
    try:
        os.makedirs(MARKERS, exist_ok=True)
        tmp = os.path.join(MARKERS, "." + SAFE + ".tmp")
        with open(tmp, "w") as f:
            json.dump({"state": state, "ts": time.time()}, f)
        os.replace(tmp, os.path.join(MARKERS, SAFE + ".json"))
    except OSError:
        pass


def git(*a):
    out = subprocess.run(["git", *a], env=ENV, capture_output=True, text=True)
    return out.returncode, (out.stdout + out.stderr).strip()


def write_files(files):
    for rel, text in (files or {}).items():
        path = os.path.join(os.getcwd(), rel)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            f.write(text)


def commit(files, message):
    write_files(files)
    git("add", "-A", "--", *sorted(files))
    rc, out = git("commit", "-qm", message)
    _, sha = git("rev-parse", "--short", "HEAD")
    _, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    log("commit rc=%s %s on %s: %s" % (rc, sha, branch, message))
    return rc, sha, branch


# --------------------------------------------------------------------------- #
# What it does with a prompt
# --------------------------------------------------------------------------- #
def task_words(role):
    # What its task asked for: the words in quotes in the task.
    return re.findall(r'"([^"]+)"', role.get("task") or "")


def look(url):
    # Really open the page: (status, text of #banner or the body, title, error).
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            status, raw = r.status, r.read(65536).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, "", "", "HTTP %s" % e.code
    except Exception as e:
        return 0, "", "", str(e)
    def text(s):
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())
    m = re.search(r'<[^>]*id="banner"[^>]*>(.*?)</', raw, re.S | re.I)
    t = re.search(r"<title>(.*?)</title>", raw, re.S | re.I)
    return status, text(m.group(1) if m else raw), text(t.group(1)) if t else "", ""


def live_check(prompt, role):
    said = []
    m = re.search(r"\b(?:to|into|in) ([\w./-]*\.json)\b", prompt)
    where = m.group(1) if m else ""
    m = re.search(r'"plan":\s*"([^"<>]*)"', prompt)
    plan = m.group(1) if m else ""
    m = (re.search(r"reach it here: (https?://\S+?)[.,;]?(?:\s|$)", prompt)
         or re.search(r"It runs at: (https?://\S+?)[.,;]?(?:\s|$)", prompt))
    url = m.group(1) if m else ""
    missing = [n for n, v in (("where to write the result", where),
                              ("the plan id", plan),
                              ("where the product runs", url)) if not v]
    if missing:
        log("live check: the prompt does not say " + ", ".join(missing))
        return ["The prompt does not say " + ", ".join(missing) + "; I wrote nothing."]
    out = os.path.join(os.getcwd(), os.path.basename(where))
    words = task_words(role)
    steps = []

    def save(finished):
        tmp = out + ".tmp"
        json.dump({"plan": plan, "finished": finished, "steps": steps}, open(tmp, "w"), indent=1)
        os.replace(tmp, out)

    # A role may make the check slow (to restart the server under it).
    time.sleep(float(role.get("check_wait") or 0))
    status, banner, title, err = look(url)
    log("live check: GET %s -> %s banner=%r err=%r" % (url, status, banner, err))
    steps.append({"id": "s1", "text": "Open %s" % url,
                  "expect": "the page answers 200", "actor": "agent",
                  "result": "pass" if status == 200 else ("blocked" if not status else "fail"),
                  "note": "GET %s -> %s%s" % (url, status or "no answer",
                                              (" (%s)" % err) if err else (", title %r" % title))})
    save(False)
    for i, w in enumerate(words or ["(its task named no words)"]):
        if not status:
            res, note = "blocked", "could not open %s: %s" % (url, err)
        else:
            res = "pass" if words and w in banner else "fail"
            note = 'GET %s -> %s; the banner reads: "%s"' % (url, status, banner[:300])
        steps.append({"id": "s%d" % (i + 2), "text": "Read the banner on %s" % url,
                      "expect": 'it says "%s"' % w, "actor": "agent",
                      "result": res, "note": note})
        save(False)
    save(True)
    bad = [s for s in steps if s["result"] != "pass"]
    said.append("Checked %s: %d of %d steps passed." % (url, len(steps) - len(bad), len(steps)))
    for s in bad:
        said.append("%s %s: %s" % (s["result"].upper(), s["expect"], s["note"]))
    return said


def fix(prompt, role):
    st = load_state()
    n = int(st.get("fixes", 0))
    fixes = role.get("fixes") or []
    saw = prompt.split("saw:", 1)[-1].strip().splitlines()[:3]
    log("fix %d asked; the note says: %s" % (n + 1, " / ".join(saw)))
    if n >= len(fixes):
        return ["I read the note but have no fix to make."]
    f = fixes[n]
    # Hold the fix until the test has seen every place say it is being
    # fixed (it drops fix-go/<n>), or fix_wait at the most.
    go = os.path.join(SCRATCH, "fix-go", str(n + 1))
    deadline = time.time() + float(role.get("fix_wait") or 0)
    while time.time() < deadline and not os.path.exists(go):
        time.sleep(0.2)
    rc, sha, branch = commit(f.get("files") or {}, f.get("commit") or "Fix it")
    st["fixes"] = n + 1
    save_state(st)
    if rc:
        return ["My commit failed."]
    return ["Read the note: " + (" ".join(saw)[:200] or "(empty)"),
            "Changed %s and committed %s on %s: %s." % (", ".join(sorted(f.get("files") or {})), sha, branch, f.get("commit") or "Fix it"),
            "I could not open a pull request from here; the fix is on %s for you to merge." % branch]


def act(prompt):
    title, role = load_role()
    save_prompt(prompt)
    low = prompt.lower()
    if ".json" in prompt and ("verify" in low or "live check" in low):
        return live_check(prompt, role)
    if "fix it" in low or "fix the" in low:
        return fix(prompt, role)
    log("a prompt it has nothing to do for: %r" % prompt[:200])
    return ["Nothing for me to do with that."]


# --------------------------------------------------------------------------- #
# The screen (the stub's layouts)
# --------------------------------------------------------------------------- #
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


def paint(lines, bottom):
    h = height()
    body = lines[-max(1, h - len(bottom) - 1):]
    pad = max(0, h - len(body) - len(bottom) - 1)
    sys.stdout.write("\033[2J\033[H" + "\n".join(body + [""] * pad + bottom))
    sys.stdout.flush()


def prompt_box(footer, typed=""):
    rule = "─" * width()
    text = typed if typed else "\033[2mTry \"fix lint errors\"\033[0m"
    return [rule, "❯\xa0" + text, rule, "  " + footer]


def read_keys(timeout):
    if not sys.stdin.isatty():
        time.sleep(timeout)
        return ""
    r, _, _ = select.select([sys.stdin], [], [], timeout)
    if not r:
        return ""
    try:
        return os.read(sys.stdin.fileno(), 4096).decode("utf-8", "replace")
    except OSError:
        return ""


def main():
    title, role = load_role()
    st = load_state()
    if not st.get("started"):
        st["started"] = time.time()
        save_state(st)
        if role.get("files"):
            commit(role["files"], role.get("commit") or "First try")
    try:
        import termios, tty
        saved = termios.tcgetattr(sys.stdin.fileno()) if sys.stdin.isatty() else None
        if saved:
            tty.setcbreak(sys.stdin.fileno())
    except Exception:
        saved = None
    if sys.stdout.isatty():
        sys.stdout.write("\x1b[?2004h")
        sys.stdout.flush()
    lines = ["", " * Claude Code (MindFlock live-round stand-in)", ""]
    if role.get("task"):
        lines += ["> " + role["task"], "", "● Done: " + (role.get("commit") or "first try"), ""]
    typed, pasting, carry = "", False, ""
    job = {"t": None, "said": None, "t0": 0.0}
    shown, last_marker, tokens = None, 0.0, 120
    try:
        while True:
            now = time.time()
            busy = job["t"] is not None
            if busy and not job["t"].is_alive() and now - job["t0"] > 3:
                lines += [("● " + s) for s in (job["said"] or [])] + [""]
                job["t"] = None
                busy = False
            marker = "working" if busy else "idle"
            if marker != shown or (busy and now - last_marker > 15):
                write_marker(marker)
                shown, last_marker = marker, now
            if busy:
                tokens += 37
                secs = int(now - job["t0"])
                paint(lines + ["✻ Thinking… (%ds · ↓ %d tokens · thinking)" % (secs, tokens), ""],
                      prompt_box("⏸ manual mode on · esc to interrupt"))
            else:
                paint(lines, prompt_box("? for shortcuts", typed))
            keys = carry + read_keys(1.0)
            carry = ""
            if not keys:
                continue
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
                typed += body.replace("\r\n", "\n").replace("\r", "\n")
                keys = head + tail
                if not keys:
                    continue
            for ch in keys:
                if ch in "\r" or (ch == "\n" and not pasting):
                    text = typed.strip()
                    typed = ""
                    if text and job["t"] is None:
                        lines += ["> " + text.splitlines()[0][:200] + (" …" if "\n" in text else ""), ""]
                        def run(text=text):
                            try:
                                job["said"] = act(text)
                            except Exception as e:  # a bug here must show, not hang
                                log("act failed: %r" % e)
                                job["said"] = ["I failed: %r" % e]
                        job["said"], job["t0"] = None, time.time()
                        job["t"] = threading.Thread(target=run, daemon=True)
                        job["t"].start()
                elif ch in "\x7f\b":
                    typed = typed[:-1]
                elif ch == "\x15":
                    typed = ""
                elif ch.isprintable() or ch == "\n":
                    typed += ch
    finally:
        if saved:
            import termios
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, saved)


main()
"""


def render(
    python: str, roles: str, markers: str, tmux: str, gitconfig: str, scratch: str
) -> str:
    """The stand-in's source with the scratch paths baked in (absolute
    interpreter in the shebang, so the process keeps the name ``claude``)."""
    return (
        AGENT.replace("__PYTHON__", python)
        .replace("__ROLES__", repr(roles))
        .replace("__MARKERS__", repr(markers))
        .replace("__TMUX__", repr(tmux))
        .replace("__GITCONFIG__", repr(gitconfig))
        .replace("__SCRATCH__", repr(scratch))
    )
