"""Scrollback that survives a reboot: each agent pane's text, saved to disk.

tmux keeps a pane's history (``history-limit 10000``) only as long as the tmux
server runs. A reboot, or a session put to sleep, starts the agent in a NEW
pane, and everything the old one showed that is not in the agent's own
transcript (a build's output, a test run, what the agent printed) is gone.

**Save.** :class:`Saver` runs in the server's background loop
(:func:`run_loop`, every :data:`SAVE_EVERY_S` seconds, in a worker thread).
One ``tmux list-panes -a`` reads a fingerprint per session — when it was
created, when its window last printed, its history size and cursor — and only
a session whose fingerprint moved since its last save is captured
(``capture-pane -p -J -S -``, plain text, wrapped lines joined): an idle pane
costs nothing but its line in that one listing. At most :data:`MAX_PER_TICK`
captures per pass, each file capped at :data:`MAX_BYTES` (the newest text is
kept). The clean-shutdown path saves every dirty pane once more
(:func:`flush`). Files: ``<config dir>/scrollback/<tmux name>.txt``, mode 0600,
in a directory with the config dir's own permission bits.

**Show.** Every agent launch goes through
:func:`backend.web.core.terminal._wrap_launch_cmd`, and a launch always
creates a new pane, so the old pane's history is gone by then. When a saved
file exists, :func:`replay_prefix` renders it once into ``<name>.replay`` —
dimmed, then one divider line saying when it was saved — and the wrapper
``cat``\\ s it into the new pane before the agent starts. It is the pane's
OUTPUT, never the agent's input; it then sits in the pane's own tmux history
above the agent's first screen (scrollable in the web UI, the phone and a
plain ``tmux attach``), and the next save carries it forward.

**Forget.** The file goes with the session (:func:`drop_title`, a
session-removed hook), and files no session has used for
:data:`ORPHAN_DAYS` days are pruned (a rename leaves one behind).

**Off switch.** ``general.save_scrollback`` (default on) or
``MINDFLOCK_SCROLLBACK=0``; off also stops the replay.
"""

from __future__ import annotations

import os
import re
import shlex
import stat
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from backend import log

#: How often the background loop looks for panes that changed.
SAVE_EVERY_S = 30.0
#: Captures per pass at most; the rest wait for the next pass.
MAX_PER_TICK = 6
#: A saved file's cap (the newest text is kept).
MAX_BYTES = 512 * 1024
#: What a replay prints at most.
REPLAY_MAX_LINES = 2000
REPLAY_MAX_BYTES = 256 * 1024
#: Saved files no session has touched for this long are pruned.
ORPHAN_DAYS = 14
#: The tmux sessions this saves (agent sessions; core.agent_sessions).
NAME_PREFIX = "mindflock_"
#: Sign-in windows (an agent's, core.provider_login; GitHub's,
#: core.github_auth) are never saved: what is typed into one (a pasted code)
#: and what it prints stay on its screen only. A file one left behind (from
#: before this rule) is removed at the next prune.
SIGN_IN_PREFIX = "mindflock_login_"

DIR_NAME = "scrollback"
ENV = "MINDFLOCK_SCROLLBACK"

_FIELDS = (
    "#{session_name}",
    "#{session_created}",
    "#{window_index}.#{pane_index}",
    "#{window_activity}",
    "#{history_size}",
    "#{cursor_x},#{cursor_y}",
)
#: Control characters other than tab and newline (a plain capture has none,
#: but a saved file is printed raw into a terminal: never trust it).
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

TmuxRun = Callable[[List[str]], Tuple[int, str]]


def _info(fmt: str, *args) -> None:
    if log.InfoLog is not None:
        try:
            log.InfoLog.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# Switch + paths
# --------------------------------------------------------------------------- #
def enabled() -> bool:
    """``MINDFLOCK_SCROLLBACK`` (0/off, 1/on) wins; else
    ``general.save_scrollback``; unset = on."""
    raw = (os.environ.get(ENV) or "").strip().lower()
    if raw in ("0", "off", "false", "no"):
        return False
    if raw in ("1", "on", "true", "yes"):
        return True
    try:
        from backend.config.settings import load_settings

        val = getattr(load_settings().general, "save_scrollback", None)
    except Exception:  # noqa: BLE001 — an unreadable store keeps the default
        val = None
    return True if val is None else bool(val)


def store_dir(create: bool = False) -> Optional[Path]:
    """``<config dir>/scrollback``, or None when the config dir can't be
    resolved (a test run with the real home guarded). ``create`` makes it with
    the config dir's own permission bits."""
    try:
        from backend.config.config import GetConfigDir

        base = Path(GetConfigDir())
    except Exception:  # noqa: BLE001
        return None
    d = base / DIR_NAME
    if create and not d.is_dir():
        try:
            mode = stat.S_IMODE(base.stat().st_mode) if base.is_dir() else 0o700
            d.mkdir(parents=True, exist_ok=True)
            os.chmod(d, mode)
        except OSError:
            return None
    return d


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(name or ""))


def path_for(name: str, suffix: str = ".txt", create: bool = False) -> Optional[Path]:
    d = store_dir(create=create)
    if d is None or not name:
        return None
    return d / (_safe(name) + suffix)


# --------------------------------------------------------------------------- #
# tmux
# --------------------------------------------------------------------------- #
def _tmux(argv: List[str]) -> Tuple[int, str]:
    from backend.session import mux

    try:
        cp = mux.run(
            ["tmux"] + list(argv),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return 1, ""
    return cp.returncode, cp.stdout or ""


def fingerprints(run: TmuxRun = _tmux) -> Dict[str, Tuple[float, str]]:
    """``{session: (created, fingerprint)}`` for every MindFlock session, from
    ONE ``list-panes -a``. The fingerprint moves whenever a pane prints
    (window_activity), scrolls (history_size) or moves its cursor."""
    rc, out = run(["list-panes", "-a", "-F", "\t".join(_FIELDS)])
    if rc != 0:
        return {}
    acc: Dict[str, List[str]] = {}
    created: Dict[str, float] = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != len(_FIELDS) or not parts[0].startswith(NAME_PREFIX):
            continue
        if parts[0].startswith(SIGN_IN_PREFIX):
            continue
        acc.setdefault(parts[0], []).append("\t".join(parts[1:]))
        try:
            created[parts[0]] = float(parts[1])
        except ValueError:
            created[parts[0]] = 0.0
    return {name: (created[name], "|".join(sorted(rows))) for name, rows in acc.items()}


def capture(name: str, run: TmuxRun = _tmux) -> Optional[str]:
    """The pane's whole history + screen as plain text, wrapped lines joined."""
    rc, out = run(["capture-pane", "-p", "-J", "-S", "-", "-t", "=%s:" % name])
    return out if rc == 0 else None


def clean_text(raw: str, max_bytes: int = MAX_BYTES) -> str:
    """Control bytes out, trailing spaces and blank tail lines off, and only
    the newest ``max_bytes`` kept (cut at a line start)."""
    lines = [_CONTROL.sub("", ln).rstrip() for ln in (raw or "").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    text = "\n".join(lines)
    data = text.encode("utf-8")
    if len(data) > max_bytes:
        cut = data[-max_bytes:]
        nl = cut.find(b"\n")
        cut = cut[nl + 1 :] if nl >= 0 else cut
        text = cut.decode("utf-8", "ignore")
    return text


def _write_private(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, path)


def save(name: str, raw: str) -> bool:
    """Write one pane's text. An empty capture never replaces a saved one (a
    pane that has only just started must not erase what the last one held)."""
    text = clean_text(raw)
    if not text.strip():
        return False
    path = path_for(name, create=True)
    if path is None:
        return False
    try:
        _write_private(path, text + "\n")
    except OSError as err:
        _info("scrollback: couldn't save %s: %s", name, err)
        return False
    return True


# --------------------------------------------------------------------------- #
# The saver
# --------------------------------------------------------------------------- #
class Saver:
    """Dirty-gated capture: remembers each session's last saved fingerprint."""

    def __init__(self, run: TmuxRun = _tmux, max_per_tick: int = MAX_PER_TICK):
        self.run = run
        self.max_per_tick = max_per_tick
        self.saved: Dict[str, str] = {}
        self._fps: Dict[str, Tuple[float, str]] = {}
        self._lock = threading.Lock()
        self.last_prune = 0.0

    def dirty(self) -> List[str]:
        """Sessions whose fingerprint moved since their last save, oldest
        session first."""
        fps = fingerprints(self.run)
        for gone in set(self.saved) - set(fps):
            self.saved.pop(gone, None)
        order = sorted(fps, key=lambda n: fps[n][0])
        self._fps = fps
        return [n for n in order if self.saved.get(n) != fps[n][1]]

    def tick(
        self, limit: Optional[int] = None, deadline: Optional[float] = None
    ) -> int:
        """Save up to ``limit`` (default :attr:`max_per_tick`) dirty panes →
        how many were written."""
        if not self._lock.acquire(blocking=False):
            return 0
        try:
            n = 0
            cap = self.max_per_tick if limit is None else limit
            for name in self.dirty():
                if n >= cap or (deadline is not None and time.monotonic() > deadline):
                    break
                fp = self._fps[name][1]
                text = capture(name, self.run)
                if text is None:
                    continue
                # Mark it saved even when the capture was empty: unchanged
                # panes are not captured again until they move.
                self.saved[name] = fp
                if save(name, text):
                    n += 1
            return n
        finally:
            self._lock.release()

    def flush(self, budget_s: float = 5.0) -> int:
        """Shutdown: save every dirty pane, within ``budget_s``."""
        return self.tick(limit=10**6, deadline=time.monotonic() + budget_s)


SAVER = Saver()


def flush(budget_s: float = 5.0) -> int:
    if not enabled():
        return 0
    return SAVER.flush(budget_s)


# --------------------------------------------------------------------------- #
# Replay
# --------------------------------------------------------------------------- #
def _when(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


#: The divider's own words: what :func:`this_run` finds it by.
REPLAY_MARK = "it is not part of this run"
_ESC = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def this_run(screen: str) -> Tuple[str, bool]:
    """``screen`` (plain or with colours) cut to what is below the replay
    divider (:func:`render_replay`), when one is on it → ``(text, cut)``.
    Above the divider is the last run's output — its empty input box
    included — not this agent's: read as this run, a CLI still starting
    looked ready and was typed into (found with a stub agent). Pure."""
    lines = (screen or "").split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if REPLAY_MARK in _ESC.sub("", lines[i]):
            return "\n".join(lines[i + 1 :]), True
    return screen or "", False


def render_replay(text: str, saved_at: float) -> str:
    """The bytes printed into a new pane: the saved text dimmed (SGR 2), then
    one divider line. Pure."""
    lines = (text or "").rstrip("\n").split("\n")
    if len(lines) > REPLAY_MAX_LINES:
        lines = lines[-REPLAY_MAX_LINES:]
    body = clean_text("\n".join(lines), REPLAY_MAX_BYTES)
    divider = "── earlier output, saved %s · %s ──" % (_when(saved_at), REPLAY_MARK)
    return "\x1b[2m" + body + "\x1b[0m\n\x1b[2;7m " + divider + " \x1b[0m\n\n"


def replay_prefix(name: str, quote: Callable[[str], str] = shlex.quote) -> str:
    """The shell text that prints ``name``'s saved scrollback into the pane
    about to be created (``cat <file>; rm -f <file>; ``), or "" when there is
    nothing to show or saving is off. Never raises: a launch must not fail
    over its decoration."""
    try:
        if not name or not enabled():
            return ""
        src = path_for(name)
        if src is None or not src.is_file():
            return ""
        text = src.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            return ""
        dst = path_for(name, ".replay", create=True)
        if dst is None:
            return ""
        _write_private(dst, render_replay(text, src.stat().st_mtime))
        q = quote(str(dst))
        return "cat %s 2>/dev/null; rm -f %s; " % (q, q)
    except Exception as err:  # noqa: BLE001
        _info("scrollback: no replay for %s: %s", name, err)
        return ""


# --------------------------------------------------------------------------- #
# Forget
# --------------------------------------------------------------------------- #
def drop(name: str) -> None:
    for suffix in (".txt", ".replay"):
        p = path_for(name, suffix)
        if p is not None:
            try:
                p.unlink()
            except OSError:
                pass


def drop_title(title: str) -> None:
    """The session-removed hook: its saved scrollback goes with it."""
    from backend.session.tmux.tmux import to_mindflock_tmux_name

    drop(to_mindflock_tmux_name(title))
    SAVER.saved.pop(to_mindflock_tmux_name(title), None)


def prune(keep: Iterable[str], now: Optional[float] = None) -> int:
    """Delete saved files of sessions not in ``keep`` (tmux names) that are
    older than :data:`ORPHAN_DAYS`, and any a sign-in window left, whatever
    its age (:data:`SIGN_IN_PREFIX`) → how many went."""
    d = store_dir()
    if d is None or not d.is_dir():
        return 0
    now = time.time() if now is None else now
    keep = {_safe(k) for k in keep}
    gone = 0
    for p in d.iterdir():
        stem = p.name.rsplit(".", 1)[0]
        sign_in = stem.startswith(SIGN_IN_PREFIX)
        if stem in keep and not sign_in:
            continue
        try:
            if not sign_in and now - p.stat().st_mtime < ORPHAN_DAYS * 86400:
                continue
            p.unlink()
            gone += 1
        except OSError:
            continue
    return gone


# --------------------------------------------------------------------------- #
# Loop
# --------------------------------------------------------------------------- #
async def run_loop(srv) -> None:
    """The server's background saver (registered by the lifespan)."""
    import asyncio

    from backend.session.tmux.tmux import to_mindflock_tmux_name

    while True:
        await asyncio.sleep(SAVE_EVERY_S)
        try:
            if not await asyncio.to_thread(enabled):
                continue
            await asyncio.to_thread(SAVER.tick)
            if time.time() - SAVER.last_prune > 3600:
                SAVER.last_prune = time.time()
                with srv.ENGINE.lock:
                    titles = list(srv.ENGINE.instances)
                await asyncio.to_thread(
                    prune, [to_mindflock_tmux_name(t) for t in titles]
                )
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 — never kill the loop
            _info("scrollback: save pass failed: %s", err)
