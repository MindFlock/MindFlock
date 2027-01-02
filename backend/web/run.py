#!/usr/bin/env python3
"""Launch the MindFlock server by running this script directly.

    python backend/web/run.py              # local mode (DEFAULT): binds 127.0.0.1,
                                         #   reachable only from this machine
    python backend/web/run.py tailscale    # bind 127.0.0.1 + this node's Tailscale IPs
    python backend/web/run.py 9000         # custom port (still local mode)
    python backend/web/run.py tailscale 9000   # tailnet access, custom port
    python backend/web/run.py --setup      # guided first-run setup, then serve

Mode and port may be given in either order; env vars also work
(``CS_WEB_MODE=tailscale``, ``PORT=9000``).

Run it from inside the git repository you want to manage (same requirement as
the `mindflock` CLI). The clients are the MindFlock desktop app (Electron — the one
supported desktop client, which auto-starts this server itself when it isn't
already running) and the phone UI at ``/m`` (the server prints its mobile URL
+ a QR). This script never opens a browser.

Security note: the default (local) mode binds 127.0.0.1 — nothing off this
machine can reach the server. Phone/tailnet access is an explicit opt-in:
``mindflock serve tailscale`` binds 127.0.0.1 plus this node's Tailscale
addresses, so the port is on the tailnet but not on the LAN
(:mod:`backend.web.core.tailnet_bind`). It falls back to ALL interfaces
(0.0.0.0, LAN included) — with a warning — when Tailscale isn't up at boot
(and narrows by itself once it is) or its addresses can't be bound here;
``MINDFLOCK_BIND_ALL=1`` (or the mode word ``all``) asks for 0.0.0.0 on
purpose. Any non-local bind auto-enables the auth gate unless the user turned
it off: clients need the access token, printed in a terminal and by
``mindflock token`` (see ``core/auth.py``).
"""

from __future__ import annotations

import io
import os
import sys
import threading
from pathlib import Path
from typing import List, Optional

# Make the repo root (the dir holding the `backend` package) importable
# no matter where this script is launched from, so `import backend.web...` works.
_SRC_ROOT = Path(__file__).resolve().parents[2]  # backend/web/run.py -> repo root
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from backend.web.core import (
    tailnet_bind as _tailnet_bind,
)  # noqa: E402 — after sys.path

# What the bind plan decided (core/tailnet_bind ``WHY_*``: "tailnet", "all",
# "no-tailnet", "unbindable"; "" for local), read back by core/fleet.bind_reason.
BIND_WHY_ENV = "MINDFLOCK_BIND_WHY"

# Set when the preflight block below prints the local-mode phone hint itself,
# so the server's startup banner (server.py) doesn't print it again, racing
# the three-steps block and landing in the middle of it.
PHONE_HINT_ENV = "MINDFLOCK_PREFLIGHT_PHONE_HINT"
#: The line a local-mode server prints about phone access (the same words
#: core/mobile_access._mobile_banner returns when no shared link is set).
LOCAL_PHONE_HINT = "  Phone: mindflock serve tailscale"


def _phone_hint_here(mode: str) -> bool:
    """Whether the preflight owns the phone hint: local mode with no shared
    phone link configured (a shared link prints its own box, which works in
    local mode too)."""
    if mode != "local":
        return False
    try:
        from backend.web.core import shared_link as _shared_link

        return not _shared_link.configured_name()
    except Exception:  # noqa: BLE001 — advisory only; leave it to the server
        return False


# Distribution packages of the web dependency group; a ModuleNotFoundError for
# one of these means "web extras not installed", not a bug — say so plainly.
_WEB_DEPS = ("uvicorn", "fastapi", "starlette", "ptyprocess", "pyperclip", "segno")
WEB_DEPS_HINT = (
    "Web dependencies not installed. Reinstall with the web extra:\n"
    '  uv tool install --force "mindflock[web] @ git+https://github.com/MindFlock/MindFlock"\n'
    "  (or, in a source checkout:  uv sync --group web)"
)


def _port_squatter(host: str, port: int) -> str:
    """What's on ``host:port``: ``""`` (free), ``"mindflock"``, or ``"other"``.

    Advisory only (a race is possible, uvicorn still errors then); never
    raises. MindFlock is recognized by its ``/api/doctor`` endpoint answering
    with HTTP 200 (open) or 401/403 (auth gate on)."""
    import socket
    import urllib.request

    try:
        with socket.create_connection((host, port), timeout=0.5):
            pass
    except OSError:
        return ""
    try:
        req = urllib.request.Request(f"http://{host}:{port}/api/doctor", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return "mindflock" if resp.status == 200 else "other"
    except urllib.error.HTTPError as err:
        return "mindflock" if err.code in (401, 403) else "other"
    except Exception:  # noqa: BLE001 — anything non-HTTP on the port
        return "other"


def _stale_server_note(host: str, port: int) -> str:
    """When the server already running there is NOT the build installed now
    (install.sh or an update replaced it underneath), the line saying so and
    how to switch over; "" otherwise. Never raises."""
    import json
    import urllib.request

    try:
        from backend import __version__
        from backend.web.core.self_update import installed_commit

        with urllib.request.urlopen(
            f"http://{host}:{port}/api/remote/hello", timeout=1.5
        ) as resp:
            hello = json.loads(resp.read().decode("utf-8", "replace"))
        mine_c, theirs_c = installed_commit(), str(hello.get("commit") or "")
        theirs_v = str(hello.get("version") or "")
        if (mine_c and theirs_c and mine_c != theirs_c) or (
            theirs_v and theirs_v != __version__
        ):
            return (
                f"It runs v{theirs_v or '?'}, but v{__version__} is installed — "
                "`mindflock restart` switches it over."
            )
    except Exception:  # noqa: BLE001 — advisory only
        pass
    return ""


def _is_onboarded() -> bool:
    """Whether a session has ever been created (the web UI's first-run flag).
    Never raises — an unreadable settings store just means 'show the hint'."""
    try:
        from backend.config.settings import load_settings

        return bool(load_settings().general.onboarded)
    except Exception:  # noqa: BLE001 — advisory only
        return False


def _is_mindflock_source_repo(cwd: Path) -> bool:
    """True when ``cwd`` is the MindFlock source checkout itself (the usual
    "forgot to cd into my project" mistake). Never raises."""
    try:
        if (cwd / "src" / "mindflock").is_dir():
            return True
        py = cwd / "pyproject.toml"
        if py.is_file():
            import tomllib

            raw = tomllib.loads(py.read_text(encoding="utf-8"))
            return (raw.get("project", {}) or {}).get("name", "") == "mindflock"
    except Exception:  # noqa: BLE001 — the guard is advisory only
        pass
    return False


def _norm_mode(raw: Optional[str]) -> str:
    """Normalize a mode string to ``"local"`` / ``"tailscale"`` / ``""`` (unset).

    Unknown values map to ``"local"`` — the safe bind — never to exposure."""
    s = (raw or "").strip().lower()
    if not s:
        return ""
    if s in ("tailscale", "ts", "all"):
        return "tailscale"
    return "local"


def _settings_serve_mode() -> str:
    """The persisted Settings → Your phone serve mode, or ``""``. Never raises —
    an unreadable settings store must not stop the server from booting."""
    try:
        from backend.config.settings import load_settings

        return str(load_settings().general.serve_mode or "")
    except Exception:  # noqa: BLE001 — advisory only
        return ""


#: Kept open for the life of the process (faulthandler writes to its fd).
_STACKS_FH = None


def _install_stack_dump() -> None:
    """``kill -USR1 <server pid>`` appends every thread's Python stack to
    ``<config dir>/logs/stacks.log``. A wedged server (listening, answering
    nothing, every thread on a futex — seen twice on 2026-11-04) can then be
    read without root: py-spy needs ptrace, which ``ptrace_scope=1`` refuses,
    and the only other way out was "Restart WSL". Never raises."""
    global _STACKS_FH
    try:
        import faulthandler
        import signal

        if not hasattr(signal, "SIGUSR1"):  # native Windows: no USR1 to dump on
            return
        from backend import config

        logs = os.path.join(config.GetConfigDir(), "logs")
        os.makedirs(logs, exist_ok=True)
        _STACKS_FH = open(os.path.join(logs, "stacks.log"), "a", buffering=1)
        faulthandler.register(
            signal.SIGUSR1, file=_STACKS_FH, all_threads=True, chain=False
        )
    except Exception:  # noqa: BLE001 — a diagnostic, never a boot blocker
        pass


#: What the server tries for its own ``oom_score_adj``, lowest first — never
#: below 0. An unprivileged process can only go back down to the floor a
#: privileged ancestor left it: 0 for a server started from a shell or WSL's
#: init (nothing to do), 100 under a systemd user manager, which starts its
#: units at 200. Going below 0 would need CAP_SYS_RESOURCE, and a negative
#: score would be inherited by everything the server starts that doesn't raise
#: its own (git, the pipeline child) — see docs/session-engine.md. Agents run
#: at 500 (launch_script.OOM_SCORE_ADJ) and indexers at 800; the tmux server
#: the server starts inherits this value.
SERVER_OOM_TRIES = (0, 100)


def protect_from_oom(path: str = "/proc/self/oom_score_adj") -> Optional[int]:
    """Lower this process's ``oom_score_adj`` as far as the kernel allows (see
    :data:`SERVER_OOM_TRIES`); never raises it. The value it ends at, or None
    without ``/proc``. ``MINDFLOCK_SERVER_OOM_PROTECT=0`` turns it off (the
    test suite does: its runner must stay as killable as any test run)."""
    if (os.environ.get("MINDFLOCK_SERVER_OOM_PROTECT") or "").strip() == "0":
        return None
    try:
        with open(path, encoding="ascii") as fh:
            current = int(fh.read().strip() or 0)
    except (OSError, ValueError):
        return None
    for value in SERVER_OOM_TRIES:
        if value >= current:
            break
        try:
            with open(path, "w", encoding="ascii") as fh:
                fh.write(str(value))
            return value
        except OSError:
            continue
    return current


def main(argv: Optional[List[str]] = None) -> None:
    # Before any thread exists: two malloc arenas instead of one per worker
    # thread (see core/malloc_arenas — the bulk of the server's RSS).
    from backend.web.core.malloc_arenas import cap_arenas

    cap_arenas()
    _install_stack_dump()
    protect_from_oom()
    # Typed into a session's pane, the server would carry that pane's
    # TMUX_PANE and hand it to all it starts: drop it (session_reap).
    from backend.web.core.session_reap import leave_pane_env

    leave_pane_env()
    try:
        import uvicorn
        from backend.web.server import (
            app,
        )  # noqa: WPS433 (import after sys.path setup)
    except ModuleNotFoundError as err:
        if err.name in _WEB_DEPS:
            print(WEB_DEPS_HINT, file=sys.stderr)
            raise SystemExit(1) from err
        raise

    # Mode + port from env first, then CLI tokens (either order); a bare
    # `run.py 9000` means port 9000. When neither the CLI nor the env
    # picks a mode, the persisted Settings → Your phone choice
    # (general.serve_mode) decides — that's how the desktop app's bare
    # `mindflock serve` auto-start comes up in tailscale mode after the user
    # flips the toggle. Final default is local (bind 127.0.0.1): exposure
    # beyond this machine is an explicit opt-in, and any non-local bind
    # auto-enables the auth gate.
    mode = _norm_mode(os.environ.get("CS_WEB_MODE"))
    if (os.environ.get("CS_WEB_MODE") or "").strip().lower() == "all":
        os.environ[_tailnet_bind.BIND_ALL_ENV] = "1"
    port = int(os.environ.get("PORT") or os.environ.get("UVICORN_PORT") or 8765)
    setup = False
    for arg in (sys.argv[1:] if argv is None else argv):
        a = arg.strip().lower()
        if a in ("local", "localhost"):
            mode = "local"
        elif a in ("tailscale", "ts", "all"):
            mode = "tailscale"
            if a == "all":  # every interface, LAN included — on purpose
                os.environ[_tailnet_bind.BIND_ALL_ENV] = "1"
        elif a in ("--setup", "setup"):
            # Accepted bare as well as flagged, like the mode words above:
            # this parser has never insisted on dashes.
            setup = True
        elif a.isdigit():
            port = int(a)
        # anything else is ignored (keeps the launcher forgiving)
    if not mode:
        mode = _norm_mode(_settings_serve_mode()) or "local"

    # Tailscale mode binds loopback + this node's Tailscale addresses (not the
    # LAN), falling back to every interface — see core/tailnet_bind.
    hosts, why = _tailnet_bind.plan(mode)
    if why == _tailnet_bind.WHY_NO_TAILNET:
        os.environ[_tailnet_bind.FALLBACK_ENV] = "1"  # arms the rebind loop
    else:
        os.environ.pop(_tailnet_bind.FALLBACK_ENV, None)
    host = hosts[0] if len(hosts) == 1 else ""
    bind = _tailnet_bind.describe(hosts)
    # Why it bound what it bound, for /api/fleet (core/fleet.bind_reason):
    # Your devices must not say "listens on your tailnet" while the fallback
    # put this port on every interface, LAN included.
    os.environ[BIND_WHY_ENV] = why or ""

    # Friendly double-launch handling: if the port is already taken, say what
    # is squatting on it instead of dying in uvicorn's raw "address already in
    # use". A MindFlock server already answering there is not an error — the
    # user's goal (a running server) is already met.
    squatter = _port_squatter("127.0.0.1", port)
    if squatter == "mindflock":
        print(
            f"A MindFlock server is already running at http://127.0.0.1:{port} "
            "— nothing to start. (Want a second one? mindflock serve --port 9000)"
        )
        stale = _stale_server_note("127.0.0.1", port)
        if stale:
            print(stale)
        raise SystemExit(0)
    if squatter == "other":
        print(
            f"Port {port} is already in use by something that isn't MindFlock.\n"
            f"Pick another port: mindflock serve --port {port + 1}",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if setup:
        # Guided setup before the bind: what it fixes (tmux, the agent CLI and
        # its login) is exactly what a session can't start without, and after
        # uvicorn.run() below there is no coming back here. It runs *after* the
        # double-launch guard above so nobody is walked through setup for a
        # server that then refuses the port. Its exit code is deliberately
        # ignored — the user asked to serve, and declining an install is not a
        # reason to refuse them a server.
        try:
            from backend import init_wizard

            # serving=True: this process is the server the wizard would otherwise
            # sign off by telling the user to start.
            init_wizard.run(serving=True)
        except Exception:  # noqa: BLE001 — setup is a courtesy, serving is the job
            pass
        print()
    # Export the resolved mode + port (CLI args win over the env) so the
    # server's startup banner knows local mode — skipping the tailnet URLs +
    # QR that a 127.0.0.1 bind can never serve (F7) — and prints the right
    # port when it was given positionally rather than via env/--port.
    os.environ["CS_WEB_MODE"] = mode
    os.environ["UVICORN_PORT"] = str(port)
    # 0.0.0.0 isn't a connectable address, so show a usable one. The address is
    # what the desktop app connects to (MINDFLOCK_URL); the server's own
    # startup banner prints the /m mobile URL(s) + a QR for tailscale mode.
    # Every bind includes loopback.
    url = f"http://127.0.0.1:{port}"
    cwd = Path(os.getcwd())
    print(f"MindFlock is running  ->  {url}   (mode: {mode}, bind: {bind})")
    if why == _tailnet_bind.WHY_NO_TAILNET:
        print(
            "  Tailscale isn't running, so this binds every interface (0.0.0.0) "
            "for now — your LAN can reach\n  this port too. Once Tailscale is up "
            "the server restarts itself onto this machine + its\n  Tailscale "
            "addresses only.",
            file=sys.stderr,
        )
    elif why == _tailnet_bind.WHY_UNBINDABLE:
        print(
            "  This machine's Tailscale addresses can't be bound here (userspace "
            "networking, or WSL with\n  Tailscale on the Windows side), so this "
            "binds every interface (0.0.0.0) — your LAN can\n  reach this port "
            "too.",
            file=sys.stderr,
        )
    # Sharp edge: a non-loopback bind with the auth gate resolved OFF (someone
    # set Settings -> Security -> Off, or MINDFLOCK_AUTH=0) puts the control API
    # — create sessions, drive agent terminals with repo write access — on the
    # LAN with no token. Exposure without auth must never be silent; warn loudly
    # (never abort: an explicit Off is the operator's call to make).
    if hosts != [_tailnet_bind.LOOPBACK]:
        try:
            from backend.web.core import auth as _auth

            gate_on = _auth.auth_enabled()
        except Exception:  # noqa: BLE001 — a broken check must not block serving
            gate_on = True
        if not gate_on:
            print(
                "\n\033[1;31m[mindflock] SECURITY WARNING:\033[0m bound to "
                f"{bind} with the access-token gate OFF.\n"
                "  The control API is reachable UNAUTHENTICATED by anything that "
                "can route to\n  this host. Turn auth on before exposing it: "
                "Settings -> Security -> Always on\n  (or run with MINDFLOCK_AUTH=1).\n",
                file=sys.stderr,
            )
    if _is_mindflock_source_repo(cwd):
        print(
            "note: started inside the MindFlock source itself — folder "
            "suggestions start here; cd into your project first if that isn't "
            "what you want."
        )
    print("Press Ctrl-C to stop.")

    # The three steps to a first agent (init_wizard.report — the same block
    # `mindflock init` and install.sh end on) with step 3 the boxed browser
    # address; once all three are done, just the address. Deliberately a
    # report and never the wizard: the desktop app auto-starts this server,
    # and a serve that waited on stdin before binding its port would look like
    # a hung app. `mindflock serve --setup` runs the wizard above instead.
    first_run = not _is_onboarded()
    phone_hint = _phone_hint_here(mode)
    if phone_hint:
        os.environ[PHONE_HINT_ENV] = "1"
    else:
        os.environ.pop(PHONE_HINT_ENV, None)

    # On a background thread so binding isn't delayed: even the `run` checks
    # shell out (git, tmux, the agent and its sign-in), and on a cold box or a
    # stalled mount that is seconds in which the desktop app is polling a port
    # nobody has opened yet and retrying onto offline.html.
    def _preflight() -> None:
        try:
            from backend import init_wizard, pathenv

            # PATH first (idempotent; the server's startup does the same): this
            # thread races it, and an agent in ~/.local/bin (Copilot's npm
            # prefix) read as missing made the report say "missing Claude Code"
            # on a machine whose only agent is installed and is the default.
            pathenv.ensure_enriched()
            # Rendered into a buffer and written once: the "Press Ctrl-C" line
            # above is racing this thread, and a block printed line by line
            # would let that line land in the middle of it.
            buf = io.StringIO()
            init_wizard.report(buf, serving=True, url=url)
            text = buf.getvalue()
            if first_run:
                # Keep it for GET /api/setup: when the desktop app starts this
                # server the text lands in ~/.mindflock/desktop-server.log,
                # which nobody reads — the checklist shows it instead.
                try:
                    from backend.web.core import setup_steps

                    setup_steps.set_first_run_report(text)
                except Exception:  # noqa: BLE001 — the report is advice
                    pass
            if phone_hint:
                # In this one write, not from the server's startup banner:
                # that runs concurrently and split the block (server.py).
                text = text.rstrip("\n") + "\n" + LOCAL_PHONE_HINT + "\n"
            sys.stdout.write("\n" + text)
            sys.stdout.flush()
        except Exception:  # noqa: BLE001 — preflight must never break serving
            # Silence, not a substitute message: init_wizard.report is the one
            # layer that owns degrading this text, and a second copy of its
            # wording here would only rot out of sync with it. This catch is
            # what keeps an unwritable stdout or a failed import from throwing a
            # thread traceback across the banner.
            if phone_hint:  # the server left this line to us; still say it
                try:
                    sys.stdout.write(LOCAL_PHONE_HINT + "\n")
                    sys.stdout.flush()
                except Exception:  # noqa: BLE001
                    pass

    threading.Thread(target=_preflight, daemon=True).start()

    # This process is now the server, and nothing else is: the only place that
    # can honestly say so is right here, one line before uvicorn takes over.
    # core.restart requires it before it will re-exec the process by itself
    # (chasing a tailscale mode that isn't in effect) — importing the app must
    # never be enough to get yourself replaced by a server.
    try:
        from backend.web.core import restart as _restart

        _restart.mark_serving()
    except Exception:  # noqa: BLE001 — never block the boot on a marker
        pass

    # Never open a browser: the desktop app (Electron) is the client, and it
    # auto-starts/connects to this server itself. (The retired CS_WEB_OPEN
    # browser auto-open left with browser mode.)
    # proxy_headers=False: the app applies uvicorn's X-Forwarded-* rewrite
    # itself (tailnet_trust.PeerCaptureMiddleware), AFTER recording the real
    # transport peer — the Tailscale trust check needs to know a request came
    # over loopback from tailscaled, which the rewrite would erase.
    if host:
        uvicorn.run(app, host=host, port=port, log_level="warning", proxy_headers=False)
        return
    # Several addresses: uvicorn binds one host, so hand it the sockets.
    try:
        socks = _tailnet_bind.open_sockets(hosts, port)
    except OSError as err:
        print(f"Couldn't bind {bind} port {port}: {err}", file=sys.stderr)
        raise SystemExit(1) from err
    # An adapter MTU with no room for Tailscale's headers blackholes large
    # responses to other devices: cap the tailnet sockets' segment size
    # before uvicorn listens on them (core/tailnet_mtu; loopback untouched).
    try:
        from backend.web.core import tailnet_mtu as _tailnet_mtu

        clamped = _tailnet_mtu.clamp_listeners(socks)
    except Exception:  # noqa: BLE001 — never block the boot on a tuning knob
        clamped = ""
    if clamped:
        print("  " + clamped, flush=True)
    _serve_sockets(app, socks)


def _serve_sockets(app, socks) -> None:
    """uvicorn on pre-bound sockets (tests replace this)."""
    import uvicorn

    config = uvicorn.Config(app, log_level="warning", proxy_headers=False)
    uvicorn.Server(config).run(sockets=socks)


if __name__ == "__main__":
    main()
