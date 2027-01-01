"""Update the installed engine to the newest release (Settings → Advanced).

The desktop shell has had this since it shipped (``electron/main.js``'s
``engine:install``), but the shell is the one client that can do it that way.
Everyone else — a browser on the tailnet, the mobile view, a second machine
pointed at this server — could be told a newer version exists and had no way to
act on it short of finding the terminal that owns the install. So the server
does it to itself, running the same step ``install.sh`` runs: resolve the newest
release tag to a commit, and hand that spec to ``uv tool install --force``,
which is an in-place upgrade of the very tool venv this process is running out
of.

Three things make that safe to do from inside the process being replaced:

  * the installer runs **detached** (its own session via ``setsid`` where there
    is one), so it outlives the restart at the end rather than being killed by
    it;
  * progress lives in a **file**, not this process's memory, so a UI polling
    across the restart still learns how the update ended;
  * a **dev checkout never gets the installer**. ``uv tool install --force``
    would replace a developer's editable install with a release build, and no
    button in a settings screen should be able to quietly do that to someone's
    working tree — see :func:`install_kind`. A checkout updates from git
    instead: a fast-forward of its own default branch, through the same
    script, restart and health check (:mod:`backend.web.core.dev_update`,
    :func:`start_update`) — and only when that is safe (on the branch,
    nothing uncommitted, not diverged).

How a person wants new versions is ``updates.mode`` (:func:`update_mode`:
``auto`` · ``ask`` · ``off``); the automatic path and the announcements live
in :mod:`backend.web.core.update_watch`.

How the engine was installed comes from ``install.sh``'s ``install.json``
(:func:`read_install_json`: ``uv-tool`` or ``pipx``), the running package's
own path deciding otherwise. :func:`install_command` is THE install line per
method — the server's script, ``mindflock update`` and the fleet rollout all
run it — and :func:`latest_release_tag` the one resolver for "newest release".

The restart itself is deliberately NOT the installer's job. Having the script
call back into the API would mean teaching it the auth token, so the server
restarts ITSELF instead: :func:`finish_state` reports a finished update once,
and both the server's own watcher (:mod:`backend.web.core.update_watch`, no
browser tab needed) and the ``/api/update/state`` route that a polling screen
hits act on it. A server that is already running the installed build (it
re-execed, or was restarted by hand) never restarts for it again — see
:func:`applied`.

What the installer DOES do after a good install is read the server's public
hello (no token: ``/api/remote/hello``) until the new build answers, and when
the server went down and never came back, put the previous commit back and
start it again (``rolled_back``) — a headless machine must not be left with an
engine that can't boot and nobody at a terminal to notice.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from backend import compat
from backend.fsutil import atomic_write_json
from backend import log
from backend.config import config as _config
from backend import gitutil as _gitutil

#: Where release metadata is read from (``owner/repo``), and where the engine is
#: installed from. Both overridable for a fork or a staging repo, matching the
#: names ``install.sh`` and ``electron/main.js`` already honor.
UPDATE_REPO = os.environ.get("MINDFLOCK_UPDATE_REPO", "MindFlock/MindFlock")
INSTALL_REPO = os.environ.get(
    "MINDFLOCK_INSTALL_REPO", "https://github.com/MindFlock/MindFlock"
)

#: The interpreter uv pins the tool venv to (kept in step with ``install.sh``).
INSTALL_PYTHON = "3.12"

#: The install methods ``install.json`` may name (what ``install.sh`` writes:
#: ``{"method", "ref", "sha", "python", "at"}``) and :func:`install_kind`
#: answers. ``other`` is the fallback for an install none of them describes.
INSTALL_METHODS = ("uv-tool", "pipx", "editable")

#: How long a release lookup is reused. GitHub's unauthenticated limit is 60
#: requests an hour and this endpoint is polled by every open settings screen,
#: so the answer is cached; "Check again" passes ``force`` to bypass it.
RELEASE_TTL_S = 15 * 60

#: Cap on the whole install, after which the script gives up and says so. The
#: desktop shell allows thirty minutes for the same work (a cold uv cache on a
#: slow link), and there is no reason to be stricter here.
INSTALL_TIMEOUT_S = 30 * 60

#: After a good install, how long the installer waits for the restarted
#: server to answer with the new build before it puts the previous one back —
#: counted from when it saw the server go down (the restart may be held a
#: while first: an install terminal running, a slow poll).
HEALTH_TIMEOUT_S = 90

#: Seconds between the installer's looks at the hello.
HEALTH_POLL_S = 3

#: Consecutive failed looks (after the server went down) a rollback needs —
#: one missed answer is a slow boot, not a broken engine.
HEALTH_DOWN_PROBES = 5

#: What another device may ask this one to install: a release tag, nothing
#: else (no branch, no commit, no "main"). See :func:`check_remote_ref`.
_RELEASE_TAG = re.compile(r"^v?[0-9]+(\.[0-9]+){1,3}$")

_release_cache: dict = {"at": 0.0, "value": None}
_tag_cache: Dict[str, Tuple[float, Optional[dict]]] = {}

#: The installer this process spawned (``poll()`` reaps it, so a finished one
#: never lingers as a zombie that :func:`_pid_alive` would call alive).
_PROC: Optional[subprocess.Popen] = None


def _state_dir() -> Path:
    return Path(_config.GetConfigDir())


def state_path() -> Path:
    """The update's progress file. Outlives the server restart it triggers."""
    return _state_dir() / "update.json"


def log_path() -> Path:
    """Full installer output, for Settings → System logs and for support."""
    return _state_dir() / "update.log"


# --------------------------------------------------------------------------- #
# What is installed, and how
# --------------------------------------------------------------------------- #
def installed_version() -> str:
    """This engine's version, or "" when the package metadata is unreadable."""
    try:
        import backend

        return str(getattr(backend, "__version__", "") or "").strip()
    except Exception:  # noqa: BLE001 — a version line never breaks a screen
        return ""


def _read_commit() -> str:
    """The commit this engine was installed from, per its dist-info's
    ``direct_url.json`` (``vcs_info.commit_id``) — "" for an editable or local
    install, or when the metadata can't be read. The build backend is
    uv_build, which stamps no VCS version into the package itself, so this is
    the one place the installed commit is recorded."""
    try:
        from importlib.metadata import distribution

        raw = distribution("mindflock").read_text("direct_url.json") or ""
        data = json.loads(raw) if raw else {}
    except Exception:  # noqa: BLE001 — a version line never breaks a screen
        return ""
    commit = ((data or {}).get("vcs_info") or {}).get("commit_id") or ""
    commit = str(commit).strip().lower()
    return commit if re.fullmatch(r"[0-9a-f]{7,64}", commit) else ""


#: Read ONCE, when this process imports the module (the server does at boot).
#: ``uv tool install --force`` rewrites the dist-info on disk while the old
#: process is still serving, and a commit read later would name code this
#: process isn't running — the very stale-copy confusion it exists to expose.
def _checkout_head() -> str:
    """A development checkout's HEAD — what an editable install runs (its
    dist-info records no commit). "" for any other install."""
    checkout = install_checkout()
    if not checkout:
        return ""
    from backend.web.core import dev_update

    return dev_update.head(checkout)


_BOOT_COMMIT = ""  # set below, once install_checkout() exists


def installed_commit() -> str:
    """The commit THIS process is running, "" when unknown (see
    :data:`_BOOT_COMMIT`). Reported in the hello so two devices that both say
    0.7.4 but run different builds can tell."""
    return _BOOT_COMMIT


def parse_version(text: str) -> Tuple[int, ...]:
    """``"v0.3.2"`` -> ``(0, 3, 2)``. Mirrors ``cmpVersion`` in the shell.

    Non-numeric junk becomes 0 rather than raising: a tag nobody expected must
    leave the button alone, not 500 the screen that asks about it.
    """
    cleaned = str(text or "").strip().lstrip("vV")
    parts = []
    for chunk in cleaned.split("."):
        digits = ""
        for ch in chunk:
            if not ch.isdigit():
                break
            digits += ch
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def is_newer(latest: str, current: str) -> bool:
    """Whether ``latest`` is a version worth offering over ``current``.

    An unreadable version on either side answers False. "I don't know what you
    are running" is not grounds for offering to replace it.
    """
    if not latest or not current:
        return False
    a, b = parse_version(latest), parse_version(current)
    width = max(len(a), len(b))
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return a > b


def install_json_path() -> Path:
    """Where ``install.sh`` records how it installed this engine: the engine's
    own config dir (``~/.mindflock/install.json``, the same ``GetConfigDir``
    the rest of the state uses). ``MINDFLOCK_HOME`` overrides it (tests, a
    scratch home); under the pytest home guard with no override there is no
    file to read and nothing is written."""
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "install.json"
    try:
        from backend.config import config as _config

        return Path(_config.GetConfigDir()) / "install.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return Path(os.devnull)


def read_install_json() -> dict:
    """The ``install.json`` contract (``method``, ``ref``, ``sha``, ``python``,
    ``at``), or ``{}`` when there is none or it is unreadable. A ``method``
    outside :data:`INSTALL_METHODS` is dropped, so a corrupt file falls back
    to detection rather than naming an installer nobody has."""
    try:
        data = json.loads(install_json_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {k: v for k, v in data.items() if isinstance(k, str)}
    if str(out.get("method") or "") not in INSTALL_METHODS:
        out.pop("method", None)
    return out


def write_install_json(**fields) -> bool:
    """Refresh ``install.json`` after an update this process ran (the CLI):
    the existing fields are kept, ``fields`` replace them. Best-effort."""
    data = read_install_json()
    data.update({k: v for k, v in fields.items() if v is not None})
    try:
        atomic_write_json(install_json_path(), data, ensure_ascii=True, mode=0o644)
    except OSError:
        return False
    return True


# --------------------------------------------------------------------------- #
# Database drivers the update carries along
# --------------------------------------------------------------------------- #
# The Database explorer installs a driver (``psycopg[binary]``, ``pymysql``)
# into THIS venv (``backend/web/addons/dbclient/installer.py``), and every
# ``uv tool install --force`` / ``pipx install --force`` rebuilds the venv from
# ``mindflock[web]`` alone — so the driver was gone after every update. The
# installer records what it installed; the install command below carries each
# recorded package through the rebuild. The record lives here, not in the
# addon, because its readers (this updater, ``mindflock update``, the doctor)
# must not import the addon package — that imports every addon and FastAPI.

#: ``drivers.json``'s schema version.
DRIVER_RECORD_VERSION = 1

#: What a recorded package may look like: a distribution name with optional
#: extras. Nothing else reaches an install argv — not a URL, a path, a version
#: pin or anything starting with ``-`` that the installer would read as a flag.
_DRIVER_SPEC = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._,-]+\])?$")


def driver_record_path() -> Optional[Path]:
    """``~/.mindflock/dbclient/drivers.json`` — under ``MINDFLOCK_HOME`` when
    set, like :func:`install_json_path`. ``None`` when there is no home to
    use (the pytest guard refused the real one): nothing is read or written."""
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "dbclient" / "drivers.json"
    try:
        return Path(_config.GetConfigDir()) / "dbclient" / "drivers.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def read_driver_record() -> Dict[str, dict]:
    """``{engine: {"package", "installed_at", "python"}}`` — only entries whose
    package passes :data:`_DRIVER_SPEC`. ``{}`` when there is no record or it
    is unreadable."""
    path = driver_record_path()
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    raw = data.get("drivers") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, dict] = {}
    for engine, entry in raw.items():
        if not isinstance(engine, str) or not isinstance(entry, dict):
            continue
        package = str(entry.get("package") or "")
        if _DRIVER_SPEC.match(package):
            out[engine] = dict(entry, package=package)
    return out


def _write_driver_record(drivers: Dict[str, dict]) -> bool:
    path = driver_record_path()
    if path is None:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(
            path,
            {"version": DRIVER_RECORD_VERSION, "drivers": drivers},
            ensure_ascii=True,
            mode=0o644,
        )
    except OSError:
        return False
    return True


def record_driver(engine: str, package: str) -> bool:
    """Remember that ``engine``'s driver ``package`` was installed into this
    venv. Best-effort: a failed write costs a reinstall later, nothing more."""
    if not engine or not _DRIVER_SPEC.match(package or ""):
        return False
    drivers = read_driver_record()
    drivers[engine] = {
        "package": package,
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": "%d.%d" % sys.version_info[:2],
    }
    return _write_driver_record(drivers)


def forget_driver(engine: str) -> bool:
    """Drop ``engine`` from the record (its package no longer exists)."""
    drivers = read_driver_record()
    if engine not in drivers:
        return False
    drivers.pop(engine)
    return _write_driver_record(drivers)


def recorded_driver_packages() -> List[str]:
    """The recorded packages, de-duplicated, in engine order."""
    out: List[str] = []
    for _engine, entry in sorted(read_driver_record().items()):
        if entry["package"] not in out:
            out.append(entry["package"])
    return out


# --------------------------------------------------------------------------- #
# The local speech models' packages ride the same carry
# --------------------------------------------------------------------------- #
# Settings → Voice's one-click install (``core.speech_install``) puts
# ``faster-whisper`` and ``piper-tts`` into THIS venv the way the explorer
# puts a driver in, and every rebuild dropped them the same way: each release
# left the owner reinstalling local models. The installer records them here
# (``~/.mindflock/voice/packages.json``), :func:`carried_packages` folds them
# into the install line, and ``speech_install.start_self_heal`` puts them back
# after a rebuild that did not carry them (install.sh, a hand-run install).

#: ``voice/packages.json``'s schema version.
VOICE_RECORD_VERSION = 1


def voice_record_path() -> Optional[Path]:
    """``~/.mindflock/voice/packages.json`` — under ``MINDFLOCK_HOME`` when
    set, like :func:`driver_record_path`; None with no home to use."""
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "voice" / "packages.json"
    try:
        return Path(_config.GetConfigDir()) / "voice" / "packages.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def recorded_voice_packages() -> List[str]:
    """The packages the voice installer recorded, in order, de-duplicated —
    only names that pass :data:`_DRIVER_SPEC`; ``[]`` with no record or an
    unreadable one."""
    path = voice_record_path()
    if path is None:
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    raw = data.get("packages") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    out: List[str] = []
    for package in raw:
        if (
            isinstance(package, str)
            and _DRIVER_SPEC.match(package)
            and package not in out
        ):
            out.append(package)
    return out


def _write_voice_record(packages: List[str]) -> bool:
    path = voice_record_path()
    if path is None:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(
            path,
            {
                "version": VOICE_RECORD_VERSION,
                "packages": packages,
                "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "python": "%d.%d" % sys.version_info[:2],
            },
            ensure_ascii=True,
            mode=0o644,
        )
    except OSError:
        return False
    return True


def record_voice_packages(packages) -> bool:
    """Remember that the local speech models' ``packages`` were installed
    into this venv. Best-effort, like :func:`record_driver`; a name that is
    not a plain package is refused outright."""
    names = [str(p) for p in (packages or [])]
    if not names or not all(_DRIVER_SPEC.match(p) for p in names):
        return False
    return _write_voice_record(list(dict.fromkeys(names)))


def forget_voice_packages() -> bool:
    """Drop the record (the packages no longer exist on the index)."""
    path = voice_record_path()
    if path is None or not path.is_file():
        return False
    try:
        path.unlink()
    except OSError:
        return False
    return True


def carried_packages() -> List[str]:
    """Everything an engine rebuild must put back into the venv: the
    recorded database drivers, then the voice installer's packages."""
    out = recorded_driver_packages()
    for package in recorded_voice_packages():
        if package not in out:
            out.append(package)
    return out


def driver_carry_commands(
    method: str, packages: Optional[List[str]] = None
) -> List[List[str]]:
    """What runs AFTER :func:`install_command` to put the recorded drivers
    back: ``pipx inject`` for pipx (``pipx install --force`` drops injected
    packages). Nothing for ``uv-tool`` — its install line carries them as
    ``--with``. ``packages`` defaults to :func:`carried_packages` (the
    database drivers and the local speech models' packages)."""
    packages = carried_packages() if packages is None else packages
    if method == "pipx" and packages:
        return [["pipx", "inject", "mindflock", *packages]]
    return []


def _detected_kind() -> str:
    """How this engine is installed, judged from where the running package
    is: ``editable``, ``uv-tool``, ``pipx`` or ``other``."""
    try:
        import backend

        pkg = Path(str(backend.__file__)).resolve().parent
    except Exception:  # noqa: BLE001
        return "other"
    try:
        purelib = Path(sysconfig.get_paths()["purelib"]).resolve()
    except Exception:  # noqa: BLE001
        return "other"
    if purelib not in pkg.parents:
        return "editable"
    prefix = str(Path(sys.prefix).resolve()).replace(os.sep, "/")
    if "/uv/tools/" in prefix:
        return "uv-tool"
    if "/pipx/venvs/" in prefix:
        return "pipx"
    return "other"


def install_kind() -> str:
    """How this engine is installed: ``uv-tool``, ``pipx``, ``editable`` or
    ``other``.

    ``editable`` is the one that matters, and it is why this starts as a path
    check rather than a metadata check: an editable install leaves ``backend``
    OUTSIDE site-packages (a ``.pth`` points at the developer's checkout), so
    the import that is running right now is the surest evidence of what kind
    of install this is. Reinstalling over it would swap that checkout for a
    release build and silently end the dev loop, so the update refuses — even
    when a stale ``install.json`` from an earlier release install says
    otherwise.

    For a release install, ``install.json`` (written by ``install.sh``) names
    the installer: ``uv-tool`` or ``pipx``. Without it the venv's path decides
    (``…/uv/tools/…``, ``…/pipx/venvs/…``), and anything else is ``other``.
    """
    detected = _detected_kind()
    if detected == "editable":
        return detected
    method = str(read_install_json().get("method") or "")
    if method in ("uv-tool", "pipx"):
        return method
    return detected


def install_checkout() -> str:
    """The developer checkout an editable install runs from (the directory
    holding ``backend/``), "" when this isn't one."""
    if _detected_kind() != "editable":
        return ""
    try:
        import backend

        return str(Path(str(backend.__file__)).resolve().parent.parent)
    except Exception:  # noqa: BLE001
        return ""


#: A checkout's commit is read at boot too: a ``git pull`` under a running
#: server must not make it claim code it hasn't imported.
_BOOT_COMMIT = _read_commit() or _checkout_head()


def install_id() -> str:
    """A short fingerprint of WHERE this engine is installed (its package
    directory), for the hello: ``mindflock update`` and ``mindflock restart``
    find the server that runs from their own install by it, rather than
    whatever answers on the default port. A hash, so the hello names no path."""
    try:
        import hashlib

        import backend

        where = str(Path(str(backend.__file__)).resolve().parent)
    except Exception:  # noqa: BLE001
        return ""
    return hashlib.sha256(where.encode("utf-8", "replace")).hexdigest()[:16]


def install_spec(target: str) -> str:
    """The pip requirement for ``target`` (a commit or a tag) on the install
    repo — what ``install.sh`` installs: ``mindflock[web] @ git+<repo>@<t>``."""
    return "mindflock[web] @ git+{}@{}".format(INSTALL_REPO, target)


def install_command(
    method: str, target: str, packages: Optional[List[str]] = None
) -> Optional[List[str]]:
    """THE install command for ``method`` — the one ``install.sh``, the
    server's updater and ``mindflock update`` all run — as an argv, or None
    for a method that has none (``editable`` updates come from git, see
    :func:`editable_update_commands`; ``other`` is unknown).

    ``target`` is what gets installed: the resolved commit for ``uv-tool``
    (a tag moves, a commit doesn't) or a release tag for ``pipx``.

    ``packages`` (default: :func:`carried_packages`) are the Database
    explorer's drivers and the local speech models' packages, carried as one
    ``--with`` each — uv keeps them in the tool receipt, so a later plain
    ``uv tool upgrade`` keeps them too. pipx has no such flag:
    :func:`driver_carry_commands` injects them afterwards.
    """
    if method == "uv-tool":
        packages = carried_packages() if packages is None else packages
        withs: List[str] = []
        for package in packages:
            withs += ["--with", package]
        return [
            "uv",
            "tool",
            "install",
            "--force",
            "--python",
            INSTALL_PYTHON,
            *withs,
            install_spec(target),
        ]
    if method == "pipx":
        return ["pipx", "install", "--force", install_spec(target)]
    return None


def editable_update_commands(ref: str = "", checkout: str = "") -> List[str]:
    """LEGACY: the lines an older Settings screen prints for a development
    checkout (``editable_commands``). Current clients show nothing — the
    checkout updates itself (:mod:`backend.web.core.dev_update`) — but what
    an old screen prints must still be safe: a fast-forward of the branch it
    is on and a restart. Never ``git checkout <tag>`` (detaches HEAD) and
    never ``uv sync`` (removes every package the lock doesn't name).
    ``ref`` is accepted for old callers and ignored."""
    import shlex

    del ref
    checkout = checkout or install_checkout()
    out = []
    if checkout:
        out.append("cd %s" % shlex.quote(checkout))
    out.append("git pull --ff-only")
    out.append("mindflock restart")
    return out


async def latest_release_tag(force: bool = False) -> str:
    """The newest release's tag (``v0.7.5``), "" when GitHub can't say.
    One resolver for every updater (the server routes, ``mindflock update``,
    the fleet rollout) — see :func:`latest_release`."""
    try:
        release = await latest_release(force=force)
    except Exception:  # noqa: BLE001
        release = None
    return str((release or {}).get("tag") or "")


def blocked_reason() -> str:
    """Why an update cannot be started here, or "" when it can.

    Answered before anything is spawned so the UI can say what is wrong while
    the button is still on screen, rather than after a detached script has
    already begun. For a development checkout it is the checkout's own
    sentence (:func:`backend.web.core.dev_update.status`: another branch,
    uncommitted changes, diverged) — "" when a fast-forward can run. Local
    refs only: no network.
    """
    kind = install_kind()
    if kind == "editable":
        from backend.web.core import dev_update

        st = dev_update.status()
        if st is None:
            return "This development checkout could not be found."
        return str(st.get("why_not") or "")
    if kind == "other":
        return (
            "This engine was not installed with `uv tool install` or pipx, so "
            "the in-app updater doesn't know how to replace it. Re-run "
            "install.sh, or update it the way it was installed."
        )
    tool = "pipx" if kind == "pipx" else "uv"
    if shutil.which(tool) is None:
        return "`%s` is not on the server's PATH, so the installer can't run." % tool
    return ""


# --------------------------------------------------------------------------- #
# How a person wants new versions (updates.mode)
# --------------------------------------------------------------------------- #
#: ``updates.mode``'s values: install by itself, ask once per version, or
#: neither check nor announce.
MODES = ("auto", "ask", "off")

#: What a never-chosen (blank) mode acts as.
DEFAULT_MODE = "ask"


def update_mode() -> Tuple[str, bool]:
    """``(effective mode, whether it was ever chosen)``. A blank, unknown or
    unreadable setting is ``("ask", False)``. Never raises."""
    try:
        # Local import, like every settings reader that runs in the server.
        from backend.config.settings import load_settings

        raw = str(load_settings().updates.mode or "")
    except Exception:  # noqa: BLE001 — an update screen never fails on settings
        raw = ""
    if raw in MODES:
        return raw, True
    return DEFAULT_MODE, False


def set_update_mode(mode: str) -> str:
    """Store ``updates.mode``. Raises ValueError for anything but
    :data:`MODES` (and ``settings.SettingsUnreadable`` for a broken file)."""
    mode = str(mode or "").strip().lower()
    if mode not in MODES:
        raise ValueError("mode must be one of: %s" % ", ".join(MODES))
    from backend.config.settings import update_settings

    update_settings(updates={"mode": mode})
    return mode


#: How recently the desktop app must have talked to this server for it to
#: count as attached (it checks every 30 minutes).
SHELL_FRESH_S = 90 * 60


def managed_by_shell() -> bool:
    """Whether a desktop app on this machine drives this engine's updates
    itself (``updateEverything``: the app has to update too). True only for
    a release install (``uv-tool``/``pipx`` — the app leaves a development
    checkout and anything it can't identify alone) whose shell reported its
    version recently (``X-MindFlock-Shell``, see
    :func:`backend.web.core.remote.note_shell_version`). The server's own
    automatic path stands aside then, so the two never install at once."""
    if install_kind() not in ("uv-tool", "pipx"):
        return False
    try:
        from backend.web.core import remote as _remote

        seen = float(_remote._SHELL.get("at") or 0.0)
        return bool(_remote._SHELL.get("version")) and (
            time.time() - seen < SHELL_FRESH_S
        )
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------- #
# What is released
# --------------------------------------------------------------------------- #
async def latest_release(force: bool = False) -> Optional[dict]:
    """The newest published release, or ``None`` on ANY failure.

    Never raises and never reports a failure as "up to date" — a null answer is
    "couldn't tell", which the caller renders as exactly that. Unauthenticated
    on purpose: the releases of a public repo need no token, and an update check
    that depends on the user's GitHub credentials would break for the people
    most likely to need it.
    """
    now = time.time()
    if not force and _release_cache["value"] is not None:
        if now - float(_release_cache["at"]) < RELEASE_TTL_S:
            return _release_cache["value"]
    url = "https://api.github.com/repos/{}/releases/latest".format(UPDATE_REPO)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "MindFlock-Engine",
    }
    try:
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers=headers) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
    except Exception:  # noqa: BLE001 — offline / DNS / TLS / rate limit
        return None
    tag = str((data or {}).get("tag_name") or "").strip()
    if not tag:
        return None
    value = {
        "tag": tag,
        "version": tag.lstrip("vV"),
        "url": str((data or {}).get("html_url") or ""),
        "published_at": str((data or {}).get("published_at") or ""),
        "notes": str((data or {}).get("body") or "")[:4000],
    }
    _release_cache["at"] = now
    _release_cache["value"] = value
    return value


def cached_release() -> Optional[dict]:
    """The last release lookup's answer while it is fresh, else None — no
    network (``updates.mode == "off"``: nothing is looked up unasked)."""
    if _release_cache["value"] is not None:
        if time.time() - float(_release_cache["at"]) < RELEASE_TTL_S:
            return _release_cache["value"]
    return None


async def _github_release(path: str) -> Optional[dict]:
    """GET ``/repos/<UPDATE_REPO>/releases/<path>`` as a release dict, or None."""
    url = "https://api.github.com/repos/{}/releases/{}".format(UPDATE_REPO, path)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "MindFlock-Engine",
    }
    try:
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers=headers) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
    except Exception:  # noqa: BLE001 — offline / DNS / TLS / rate limit
        return None
    return data if isinstance(data, dict) else None


async def published_release(tag: str) -> Optional[dict]:
    """The PUBLISHED release named ``tag``, or None (not one, or GitHub can't
    say). A tag alone is not enough: anyone with push access can cut a tag,
    and a draft or deleted release is not something to install remotely."""
    tag = str(tag or "").strip()
    if not _RELEASE_TAG.match(tag):
        return None
    now = time.time()
    hit = _tag_cache.get(tag)
    if hit is not None and hit[1] is not None and now - hit[0] < RELEASE_TTL_S:
        return hit[1]
    data = await _github_release("tags/" + tag)
    if not data or data.get("draft") or str(data.get("tag_name") or "") != tag:
        return None
    _tag_cache[tag] = (now, data)
    return data


def is_release_tag(ref: str) -> bool:
    """Whether ``ref`` is shaped like a release tag (``v0.7.4``)."""
    return bool(_RELEASE_TAG.match(str(ref or "").strip()))


async def check_remote_ref(ref: str) -> Tuple[str, int]:
    """Whether ANOTHER machine may have this engine install ``ref``:
    ``("", 200)`` when it may, else ``(reason, status)``.

    Only a published release tag at or above the running version. A branch,
    a commit or an older release is a developer's move to make at this
    machine's own keyboard (``/api/update/start`` from loopback keeps
    accepting any ref) — from anywhere else it is a downgrade or a jump onto
    unreviewed code by whoever could reach the port."""
    ref = str(ref or "").strip()
    if not is_release_tag(ref):
        return (
            "only a release tag (like v1.2.3) can be installed from another "
            "computer — %r isn't one" % ref[:80],
            400,
        )
    current = installed_version()
    if current and is_newer(current, ref):
        return (
            "%s is older than this engine (v%s) — downgrades can only be "
            "started on this machine" % (ref, current),
            400,
        )
    if await published_release(ref) is None:
        return (
            "%s isn't a published MindFlock release (or GitHub couldn't be "
            "reached to check)" % ref,
            400,
        )
    return "", 200


# --------------------------------------------------------------------------- #
# Progress, across the restart
# --------------------------------------------------------------------------- #
def read_state() -> dict:
    """The last known update state. ``{"state": "idle"}`` when there is none."""
    try:
        raw = state_path().read_text(encoding="utf-8")
    except OSError:
        return {"state": "idle"}
    try:
        data = json.loads(raw)
    except ValueError:
        return {"state": "idle"}
    return data if isinstance(data, dict) else {"state": "idle"}


def write_state(**fields) -> None:
    """Replace the state file atomically (the installer writes it too)."""
    path = state_path()
    try:
        atomic_write_json(
            path, fields, indent=None, newline=False, ensure_ascii=True, mode=0o644
        )
    except OSError as err:  # noqa: BLE001
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("update: could not write %s (%v)", path, err)


def log_tail(limit: int = 60) -> list:
    """The last ``limit`` lines of installer output, for the UI's detail fold."""
    try:
        text = log_path().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    return lines[-limit:]


def _pid_alive(pid: int) -> bool:
    """Whether process ``pid`` still runs (a zombie does not count)."""
    if _PROC is not None and _PROC.pid == pid:
        try:
            return _PROC.poll() is None
        except Exception:  # noqa: BLE001
            pass
    if compat.IS_WINDOWS:  # pragma: no cover - os.kill(pid, 0) KILLS it there
        import psutil

        return psutil.pid_exists(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # someone else's process now holds the pid; be cautious
    except OSError:
        return False
    # Our own child from before a re-exec is never reaped (the new image has
    # no Popen for it), so it can sit as a zombie: kill(0) succeeds on those.
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8") as fh:
            if fh.read().rsplit(")", 1)[-1].split()[0] == "Z":
                return False
    except (OSError, IndexError):
        pass
    return True


def running() -> bool:
    """Whether an install is in flight.

    A ``started`` state whose process is gone (the machine slept, the script was
    killed) is not running — reporting it as such would leave the button
    disabled for ever. When the state names the installer's PID, a dead PID
    settles it at once (``failed``, ``error: "interrupted"`` — the screen says
    so and offers to try again); without one, the marker ages out after
    :data:`INSTALL_TIMEOUT_S`.
    """
    st = read_state()
    if st.get("state") != "started":
        return False
    started_at = float(st.get("started_at") or 0)
    if (time.time() - started_at) >= INSTALL_TIMEOUT_S:
        return False
    try:
        pid = int(st.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    if pid > 0 and not _pid_alive(pid):
        # Re-read first: the script writes its final state and THEN exits, so
        # a dead PID may just mean it finished a moment ago.
        now = read_state()
        if now.get("state") == "started" and now.get("started_at") == st.get(
            "started_at"
        ):
            write_state(
                **{
                    **now,
                    "state": "failed",
                    "error": "interrupted",
                    "finished_at": time.time(),
                }
            )
        return False
    return True


# --------------------------------------------------------------------------- #
# Doing it
# --------------------------------------------------------------------------- #
def _resolve_commit(ref: str) -> str:
    """The commit ``ref`` names on the install repo, or "" if it names none.

    Peeled tags first, exactly as ``install.sh`` does: an ANNOTATED tag's own
    ref points at the tag object rather than the commit, and installing that
    sha is a coin flip on whether the server will serve it.
    """
    for spec in ("refs/tags/{}^{{}}", "refs/tags/{}", "refs/heads/{}"):
        try:
            cp = subprocess.run(
                ["git", "ls-remote", INSTALL_REPO, spec.format(ref)],
                env=_gitutil.safe_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        out = cp.stdout.decode("utf-8", "replace").strip()
        if cp.returncode == 0 and out:
            return out.split()[0].strip()
    return ""


def _script(
    ref: str,
    commit: str,
    *,
    from_version: str = "",
    prev_commit: str = "",
    started_at: float = 0.0,
    health_url: str = "",
    health_timeout: int = HEALTH_TIMEOUT_S,
    health_poll: int = HEALTH_POLL_S,
    down_probes: int = HEALTH_DOWN_PROBES,
    relaunch: str = "",
    method: str = "",
    swap: Optional[List[str]] = None,
    auto: bool = False,
    version: str = "",
    dev: Optional[dict] = None,
) -> str:
    """The installer, as a shell script.

    Shell rather than Python on purpose: this runs while ``uv tool install
    --force`` is deleting and recreating the very venv a Python child would be
    importing from. ``/bin/sh`` has no such stake in the outcome.

    After a good install, and only when ``health_url`` (this server's public
    hello on loopback) answered just before the state flips to ``done`` — a
    server bound somewhere the script can't reach is never "down" — the
    script watches that hello every ``health_poll`` seconds:

      * it answers with ``commit`` (or the new version): healthy;
      * it still answers with the OLD build for ``health_timeout`` seconds:
        the server simply hasn't restarted yet — leave it, the update takes
        effect when it does;
      * it went down (the restart) and never came back: the new engine can't
        boot. Put ``prev_commit`` back (``rolled_back``) and start the server
        again with ``relaunch`` (the command line it was running with) unless
        something else already did.

    The ``health_timeout`` clock restarts when the server goes from answering
    (old) to down, so a restart held until near the limit still gets the
    whole window to come back; and a rollback needs ``down_probes``
    consecutive failed looks after that, never a single miss.

    ``swap`` (native Windows, :func:`windows_swap_prefix`) is an argv the
    install and rollback lines are run THROUGH: :mod:`engine_swap`, which
    builds the new engine beside the running one and moves the live venv
    aside instead of letting uv delete files this server, the session host
    and the sessions' MCP servers still map — the in-place rebuild that left a
    half-deleted engine on Windows.

    ``dev`` (a :func:`backend.web.core.dev_update.status`) makes it a
    development checkout's update instead: the install is a fast-forward to
    ``commit`` plus a refresh of the editable install, and the rollback moves
    the branch back to ``prev_commit`` (:mod:`~backend.web.core.dev_update`).
    ``version`` is what the new build will report when ``ref`` isn't a tag
    (a checkout's branch); ``auto`` marks an update nobody clicked — both
    ride every state write, like ``commit``.
    """
    # ``method`` picks the installer (uv tool / pipx — :func:`install_command`,
    # the same line ``mindflock update`` runs); the default is this install's.
    method = method or install_kind()
    if method not in ("uv-tool", "pipx"):
        method = "uv-tool"
    install_argv = install_command(method, commit) or []
    prev_argv = install_command(method, prev_commit) if prev_commit else None
    if swap:
        install_argv = list(swap) + install_argv
        prev_argv = list(swap) + prev_argv if prev_argv else None
    keep = json.dumps(
        {
            "commit": commit,
            "from_version": from_version,
            "prev_commit": prev_commit,
            "started_at": started_at,
            "auto": bool(auto),
            "dev": bool(dev),
        }
    )[1:-1]
    import shlex

    install_line = " ".join(shlex.quote(a) for a in install_argv)
    rollback_line = " ".join(shlex.quote(a) for a in (prev_argv or []))
    install_block = ['%s >> "$LOG" 2>&1' % install_line, "code=$?", "ERR=''"]
    rollback_block = ['    %s >> "$LOG" 2>&1' % (rollback_line or "false"), "    rc=$?"]
    rolled_back = "the new version did not start, so the previous one was put back"
    if dev:
        from backend.web.core import dev_update

        refresh = dev_update.refresh_command(str(dev.get("checkout") or ""))
        install_block = dev_update.install_lines(dev, refresh)
        rollback_block = ["    " + ln for ln in dev_update.rollback_lines(refresh)]
        rolled_back = (
            "the new version did not start, so the checkout was moved back to %s"
            % (prev_commit[:7] or "where it was")
        )
    # pipx's rebuild drops injected packages: put the recorded database drivers
    # back. Never fatal — the explorer reinstalls a missing driver on start.
    carry_lines = [
        '%s >> "$LOG" 2>&1 || printf "=== could not carry the database drivers '
        'over; MindFlock reinstalls them when it starts ===\\n" >> "$LOG"'
        % " ".join(shlex.quote(a) for a in argv)
        for argv in (driver_carry_commands(method) if not dev else [])
    ]
    return "\n".join(
        [
            "#!/bin/sh",
            "LOG=%s" % _sh_quote(str(log_path())),
            "STATE=%s" % _sh_quote(str(state_path())),
            "REF=%s" % _sh_quote(ref),
            "COMMIT=%s" % _sh_quote(commit),
            "VERSION=%s" % _sh_quote(version or ref.lstrip("vV")),
            "FROM=%s" % _sh_quote(from_version),
            "PREV=%s" % _sh_quote(prev_commit),
            "KEEP=%s" % _sh_quote(keep),
            "HEALTH_URL=%s" % _sh_quote(health_url),
            "HEALTH_TIMEOUT=%d" % int(health_timeout),
            "HEALTH_POLL=%d" % max(1, int(health_poll)),
            "DOWN_PROBES=%d" % max(1, int(down_probes)),
            # However often it flips between old and down, the watch ends.
            "HEALTH_MAX=%d" % (4 * int(health_timeout)),
            "RELAUNCH=%s" % _sh_quote(relaunch),
            'printf "=== updating MindFlock to %s (%s) ===\\n" "$REF" "$COMMIT" >> "$LOG"',
            'PATH="$HOME/.local/bin:$PATH"; export PATH',
            # put STATE CODE [EXTRA]: the whole state file, atomically.
            "put() {",
            '  printf \'{"state":"%s","ref":"%s","version":"%s","code":%s,'
            '"finished_at":%s,%s%s}\' "$1" "$REF" "$VERSION" "$2" "$(date +%s)"'
            ' "$KEEP" "${3:-}" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"',
            "}",
            'hello() { curl -fsS --max-time 3 "$HEALTH_URL" 2>/dev/null; }',
            *install_block,
            'if [ "$code" -ne 0 ]; then',
            # ERR is one of the fixed sentences the install lines set.
            '  if [ -n "$ERR" ]; then put failed "$code" ",\\"error\\":\\"$ERR\\""; else put failed "$code"; fi',
            '  printf "=== failed (exit %s) ===\\n" "$code" >> "$LOG"',
            '  exit "$code"',
            "fi",
            *carry_lines,
            'watch=""',
            'if [ -n "$HEALTH_URL" ] && command -v curl >/dev/null 2>&1 && hello >/dev/null; then watch=1; fi',
            "put done 0",
            'printf "=== done (exit 0) ===\\n" >> "$LOG"',
            '[ -n "$watch" ] || exit 0',
            'printf "=== waiting for the server to come back on %s ===\\n" "$REF" >> "$LOG"',
            # It answered just now (that is what armed the watch): "old".
            "waited=0; total=0; seen=old; downs=0",
            # The hello is compact JSON: `"commit":"<sha>"`, `"version":"x"`.
            'PAT_C=\'"commit":"\'"$COMMIT"\'"\'',
            'PAT_V=\'"version":"\'"$VERSION"\'"\'',
            'while [ "$waited" -lt "$HEALTH_TIMEOUT" ] && [ "$total" -lt "$HEALTH_MAX" ]; do',
            '  sleep "$HEALTH_POLL"',
            "  waited=$((waited + HEALTH_POLL)); total=$((total + HEALTH_POLL))",
            '  body="$(hello)" || body=""',
            '  case "$body" in *"$PAT_C"*) seen=ok; break ;; esac',
            '  if [ -n "$body" ] && [ "$VERSION" != "$FROM" ]; then',
            '    case "$body" in *"$PAT_V"*) seen=ok; break ;; esac',
            "  fi",
            '  if [ -n "$body" ]; then',
            "    seen=old; downs=0",
            "  else",
            # Answering → down is the restart beginning: the new build gets
            # the whole window from HERE, however long the restart was held.
            '    [ "$seen" = old ] && waited=0',
            "    seen=down; downs=$((downs + 1))",
            "  fi",
            "done",
            'if [ "$seen" = down ] && [ "$downs" -lt "$DOWN_PROBES" ]; then seen=unsure; fi',
            'case "$seen" in',
            "  ok)",
            # The server already runs it (that's what healthy means): mark it
            # restarted so this rewrite never reads as an update to restart for.
            '    put done 0 \',"healthy":true,"restarted":true\'',
            '    printf "=== %s is up ===\\n" "$REF" >> "$LOG" ;;',
            "  old)",
            '    printf "=== the server has not restarted yet; it runs %s once it does ===\\n" "$REF" >> "$LOG" ;;',
            "  unsure)",
            '    printf "=== the server is still restarting; not rolling back on a guess ===\\n" >> "$LOG" ;;',
            "  *)",
            '    if [ -z "$PREV" ]; then',
            '      put failed 1 \',"error":"the server did not come back after the update"\'',
            '      printf "=== the server did not come back ===\\n" >> "$LOG"',
            "      exit 1",
            "    fi",
            '    printf "=== the server did not come back on %s; putting %s back ===\\n" "$REF" "$PREV" >> "$LOG"',
            *rollback_block,
            '    if [ "$rc" -ne 0 ]; then',
            '      put failed "$rc" \',"error":"the new version did not start, and putting the previous one back failed"\'',
            '      exit "$rc"',
            "    fi",
            *("    " + line for line in carry_lines),
            '    if [ -n "$RELAUNCH" ] && ! hello >/dev/null; then',
            '      (eval "$RELAUNCH") >> "$LOG" 2>&1 < /dev/null &',
            "    fi",
            "    put rolled_back 0 %s"
            % _sh_quote(',"error":%s' % json.dumps(rolled_back)),
            '    printf "=== rolled back to %s ===\\n" "$PREV" >> "$LOG"',
            "    exit 1 ;;",
            "esac",
            "exit 0",
        ]
    )


def _sh_quote(s: str) -> str:
    return "'" + str(s).replace("'", "'\\''") + "'"


def start_update(ref: str, *, auto: bool = False) -> dict:
    """Begin the update to ``ref``. Returns ``{"ok": bool, "error": str}``.

    Everything that can be checked cheaply is checked here, while there is still
    a request to answer with: a missing ``uv``, an install already running, a
    tag that resolves to nothing. Past that point the script owns the outcome
    and the state file is the only channel.

    A development checkout takes :func:`start_dev_update` instead (``ref`` is
    ignored: a checkout follows its own branch). ``auto`` marks an update
    nobody clicked (the automatic path); it rides the state file, so the
    restart waits for a quiet moment and the outcome is reported as such.
    Emits ``update.installing`` once the installer runs.
    """
    if install_kind() == "editable":
        return start_dev_update(auto=auto)
    reason = blocked_reason()
    if reason:
        return {"ok": False, "error": reason}
    if running():
        return {"ok": False, "error": "an update is already running", "quiet": True}
    ref = str(ref or "").strip()
    if not ref or any(c.isspace() for c in ref):
        return {"ok": False, "error": "no release to update to"}
    commit = _resolve_commit(ref)
    if not commit:
        return {
            "ok": False,
            "error": "could not resolve %s on %s" % (ref, INSTALL_REPO),
        }

    started_at = time.time()
    from_version = installed_version()
    script_path = _state_dir() / "update.sh"
    try:
        script_path.parent.mkdir(parents=True, exist_ok=True)
        swap = windows_swap_prefix() if compat.IS_WINDOWS else None
        script_path.write_text(
            _script(
                ref,
                commit,
                from_version=from_version,
                prev_commit=installed_commit(),
                started_at=started_at,
                health_url=_health_url(),
                relaunch=_relaunch_command(),
                swap=swap,
                auto=auto,
            ),
            encoding="utf-8",
        )
        script_path.chmod(0o700)
    except OSError as err:
        return {"ok": False, "error": "could not write the installer: %s" % err}

    fields = dict(
        state="started",
        ref=ref,
        version=ref.lstrip("vV"),
        commit=commit,
        from_version=from_version,
        # What a rollback reinstalls (the script carries it too): "" for an
        # install whose commit isn't recorded, which then can't roll back.
        prev_commit=installed_commit(),
        started_at=started_at,
        auto=bool(auto),
        dev=False,
    )
    return _spawn(script_path, fields)


def start_dev_update(*, auto: bool = False) -> dict:
    """Begin a development checkout's update: fast-forward its default
    branch to the fetched upstream tip, refresh the install, restart, health
    check (:mod:`backend.web.core.dev_update`). The same state file, script
    and restart as a release; ``ref`` in the state is the branch, ``commit``
    the tip it moves to. Refused, with the checkout's own sentence, when it
    can't (another branch, uncommitted changes, diverged) or there is nothing
    new."""
    from backend.web.core import dev_update

    st = dev_update.status()
    if st is None:
        return {"ok": False, "error": "This development checkout could not be found."}
    if not st["can_update"]:
        return {"ok": False, "error": st["why_not"]}
    if running():
        return {"ok": False, "error": "an update is already running", "quiet": True}
    if st["behind"] <= 0 or not st["target"]:
        return {
            "ok": False,
            "error": "This development checkout is up to date.",
            "quiet": True,
        }
    # The one rule (judge 18, A2-1): the fast-forward the script runs writes
    # the new commits' files; an ignored file in their way is kept first.
    from backend.web.core import holding

    kept = holding.keep_rewrite(
        str(st.get("checkout") or ""),
        "update",
        "the development checkout",
        [st["target"]],
    )
    if kept["why"]:
        return {
            "ok": False,
            "error": "what the development checkout holds couldn't be kept "
            "before the update (%s): nothing was changed" % kept["why"],
        }
    started_at = time.time()
    from_version = installed_version()
    version = st.get("target_version") or from_version
    # A checkout with no branch checked out is put on its default branch
    # first (dev_update.attach_plan): that branch is what it follows.
    ref = st["branch"] or str((st.get("attach") or {}).get("branch") or "")
    script_path = _state_dir() / "update.sh"
    try:
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(
            _script(
                ref,
                st["target"],
                from_version=from_version,
                prev_commit=st["head"],
                started_at=started_at,
                health_url=_health_url(),
                relaunch=_relaunch_command(),
                auto=auto,
                version=version,
                dev=st,
            ),
            encoding="utf-8",
        )
        script_path.chmod(0o700)
    except OSError as err:
        return {"ok": False, "error": "could not write the installer: %s" % err}
    fields = dict(
        state="started",
        ref=ref,
        version=version,
        commit=st["target"],
        from_version=from_version,
        prev_commit=st["head"],
        started_at=started_at,
        auto=bool(auto),
        dev=True,
    )
    if kept["ref"]:
        fields["kept"] = kept["ref"]
    return _spawn(script_path, fields)


def _spawn(script_path: Path, fields: dict) -> dict:
    """Mark the state ``started``, run the installer script detached, and
    say so on the bus (``update.installing``)."""
    ref = str(fields.get("ref") or "")
    commit = str(fields.get("commit") or "")
    write_state(**fields)
    global _PROC
    try:
        # Detached, and deliberately so: the last thing this update does is
        # restart the server, and a child in this process group would be
        # restarted with it — halfway through replacing its own venv.
        # ``start_new_session`` IS setsid(2); the setsid(1) wrapper this used
        # to add forks when its caller already leads a group, so the PID
        # recorded below would have been a parent that exits at once.
        proc = subprocess.Popen(  # noqa: S603
            [compat.posix_shell(), str(script_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            **compat.detached_kwargs(),
            cwd=str(Path.home()),
        )
    except (OSError, subprocess.SubprocessError) as err:
        write_state(
            **{
                **fields,
                "state": "failed",
                "error": "the installer could not start",
                "finished_at": time.time(),
            }
        )
        return {"ok": False, "error": "could not start the installer: %s" % err}
    pid = getattr(proc, "pid", None)
    if isinstance(pid, int) and pid > 0:
        _PROC = proc
        # Only while it is still ours to describe (a very fast installer may
        # already have written its own final state).
        if read_state().get("state") == "started":
            write_state(**fields, pid=pid)
    _emit(
        "update.installing",
        {
            "version": str(fields.get("version") or ""),
            "tag": ref if is_release_tag(ref) else "",
            "auto": bool(fields.get("auto")),
        },
    )
    return {"ok": True, "ref": ref, "commit": commit}


def _emit(event: str, data: dict) -> None:
    """Publish an ``update.*`` event. Never raises."""
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(event, data=data)
    except Exception:  # noqa: BLE001 — an event never fails an update
        pass


def windows_swap_prefix(state_dir: Optional[Path] = None) -> List[str]:
    """The argv prefix that runs an install through :mod:`engine_swap` OUTSIDE
    this venv: the module copied into the state dir and run by the base
    interpreter (``sys._base_executable`` — uv's managed python, not the venv's
    launcher) in isolated mode, so nothing it runs is loaded from the venv it
    moves aside. Paths use ``/``: the script is Git Bash's."""
    from backend.web.core import engine_swap

    dest = (state_dir or _state_dir()) / "engine_swap.py"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(engine_swap.__file__, dest)
    python = getattr(sys, "_base_executable", "") or sys.executable
    method = install_kind()
    return [
        python.replace("\\", "/"),
        "-I",
        str(dest).replace("\\", "/"),
        "--venv",
        sys.prefix,
        "--exe",
        engine_swap.find_exe(),
        "--method",
        method if method in ("uv-tool", "pipx") else "uv-tool",
        "--",
    ]


def _health_url() -> str:
    """This server's public hello on loopback, for the installer's health
    check — "" outside a serving process (a CLI-run update has no server to
    watch). Never the auth token: the hello needs none."""
    try:
        from backend.web.core import restart as _restart

        if not _restart.serving():
            return ""
        from backend.providers import mcp_attach

        return "http://127.0.0.1:%d/api/remote/hello" % int(mcp_attach.server_port())
    except Exception:  # noqa: BLE001
        return ""


def _relaunch_command() -> str:
    """How the installer starts this server again after a rollback, as one
    shell line ("" when this process isn't the server): exactly as it runs
    now — the same argv (a ``tailscale`` mode word included) and the same
    ``CS_WEB_MODE`` — so a rig started with ``mindflock serve tailscale``
    doesn't come back on loopback only."""
    try:
        from backend.web.core import restart as _restart

        if not _restart.serving():
            return ""
        argv = [sys.executable] + list(sys.argv)
        mode = os.environ.get("CS_WEB_MODE", "")
        env = (
            "CS_WEB_MODE=%s; export CS_WEB_MODE" % _sh_quote(mode)
            if mode
            else "unset CS_WEB_MODE"
        )
        return "%s; cd %s && exec %s" % (
            env,
            _sh_quote(os.getcwd()),
            " ".join(_sh_quote(a) for a in argv),
        )
    except Exception:  # noqa: BLE001
        return ""


def applied(st: Optional[dict] = None) -> bool:
    """Whether THIS process already runs the build the last finished update
    installed — the commit matches, or (no commit to compare) the version is
    the new one. Such a process must never restart for that update again: it
    is the restart."""
    st = read_state() if st is None else st
    mine = installed_commit()
    theirs = str(st.get("commit") or "")
    if mine and theirs:
        return mine == theirs
    version = str(st.get("version") or "")
    return (
        bool(version)
        and version == installed_version()
        and (str(st.get("from_version") or "") != version)
    )


#: The update (:func:`_update_key`) THIS process answered "restart now" for:
#: between that answer and the re-exec landing, the update is still pending
#: here even though the state file already says ``restarted``.
_RESTARTING = {"key": ""}


def _update_key(st: dict) -> str:
    return "%s|%s|%s" % (
        st.get("commit") or "",
        st.get("ref") or "",
        st.get("started_at") or "",
    )


def _install_terminal_busy() -> bool:
    """Whether Setup's dependency install terminal is mid-run — a re-exec
    then would take its PTY down with it, so the restart waits."""
    try:
        from backend.web.core import setup_install

        return bool((setup_install.state() or {}).get("running"))
    except Exception:  # noqa: BLE001 — unknown means "not in the way"
        return False


#: An automatic install restarts at the first moment nobody has typed into
#: any terminal for this long…
AUTO_IDLE_S = 60
#: …and in any case once it has waited this long.
AUTO_RESTART_CAP_S = 30 * 60


def last_human_input() -> float:
    """When a person last typed into any session's terminal (epoch; 0 when
    never in this process) — the server's ``_HUMAN_INPUT_AT``, which every
    keystroke through the UI stamps (``core.state_events``). Never raises."""
    try:
        srv = sys.modules.get("backend.web.server")
        stamps = getattr(srv, "_HUMAN_INPUT_AT", None) or {}
        return max((float(v or 0.0) for v in list(stamps.values())), default=0.0)
    except Exception:  # noqa: BLE001
        return 0.0


def quiet_for(seconds: float, since: float, now: Optional[float] = None) -> bool:
    """Whether nobody has typed for ``seconds`` — or the wait that began at
    ``since`` reached :data:`AUTO_RESTART_CAP_S`, which ends it regardless."""
    now = time.time() if now is None else now
    if since and now - since >= AUTO_RESTART_CAP_S:
        return True
    return now - last_human_input() >= seconds


def restart_wait(st: Optional[dict] = None) -> str:
    """Why a finished install is not being restarted onto yet: ``"setup"``
    (Setup's install terminal is running), ``"typing"`` (an automatic
    install waits for a quiet moment — :func:`quiet_for`), or ""."""
    st = read_state() if st is None else st
    if st.get("state") != "done" or st.get("restarted") or applied(st):
        return ""
    if _install_terminal_busy():
        return "setup"
    if st.get("auto"):
        since = float(st.get("finished_at") or st.get("started_at") or 0.0)
        if not quiet_for(AUTO_IDLE_S, since):
            return "typing"
    return ""


def restart_pending(st: Optional[dict] = None) -> bool:
    """A finished install this process isn't running yet (it restarts soon —
    the watcher's next tick — or is held while an install terminal runs).

    Not once the restart for it happened (``restarted``): an engine installed
    afterwards some other way (install.sh, a hand-run ``uv tool install``)
    makes :func:`applied` false for good, and that must not read as "about to
    restart" forever. The one exception is this process between answering
    "restart now" and the re-exec landing — a screen polling then must keep
    waiting rather than reload onto the build that is about to go away."""
    st = read_state() if st is None else st
    if st.get("state") != "done" or applied(st):
        return False
    if not st.get("restarted"):
        return True
    return bool(_RESTARTING["key"]) and _RESTARTING["key"] == _update_key(st)


def finish_state() -> Tuple[dict, bool]:
    """The current state, plus whether the caller should now restart the server.

    True is answered exactly once per successful update — the flag is cleared in
    the state file before returning — because the restart is a re-exec and the
    poll that triggers it will be repeated by every client that has the screen
    open (and by the server's own watcher). A process that already runs the
    installed build (:func:`applied`) gets False and marks it restarted: the
    installer rewrites the state after its health check, and that must not
    read as a second update to restart for.

    Held (False, nothing marked) while Setup's install terminal runs, and
    for an automatic install while someone is typing (:func:`restart_wait`),
    for every caller alike — the watcher and the ``/api/update/state`` route.
    """
    st = read_state()
    st["log"] = log_tail()
    if st.get("state") == "done" and not st.get("restarted"):
        restart_now = not applied(st)
        if restart_now and restart_wait(st):
            return st, False  # held: "restart pending" until it can go
        write_state(
            **{**{k: v for k, v in st.items() if k != "log"}, "restarted": True}
        )
        if restart_now:
            _RESTARTING["key"] = _update_key(st)
        return st, restart_now
    return st, False
