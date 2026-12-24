"""Bubblewrap sandbox for a peer-link shared session (Linux; on macOS the
same contract is kept by a Seatbelt profile — :mod:`backend.peer.seatbelt`).

The shared-folder agent is the one process a remote peer can talk to, so it
is assumed hostile once prompt-injected. It runs under ``bwrap`` with its own
mount, PID, IPC, UTS, cgroup, user and network namespaces, every capability
dropped and nested user namespaces disabled. Inside it sees only:

* ``/usr`` (+ the merged-usr symlinks) and a small ``/etc`` allow-list, all
  read-only;
* a fresh ``/proc``, a minimal ``/dev``, and tmpfs ``/tmp``, ``/home``,
  ``/run`` (and ``/root``, ``/mnt``, ``/media``, ``/srv``);
* the agent's own runtime (executable, install dir, interpreter, Python, the
  ``backend`` package), read-only;
* the share: ``work/`` read-write, ``work/.git`` and ``repo.git/`` read-only
  (bound *after* ``work/`` so they cover it), ``home/`` read-write and
  ``run/`` read-only (its sockets stay connectable).

The environment is cleared and rebuilt from a whitelist. Network goes only
through ``run/egress.sock`` (see :mod:`backend.peer.egress`) via the
in-sandbox :mod:`backend.peer.bridge`.

See ``docs/peer-link.md`` ("The sandbox — CONTRACT").
"""

from __future__ import annotations

import functools
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys

from backend import osflags

__all__ = [
    "SandboxError",
    "profile_for",
    "sandboxable",
    "DEFAULT_BRIDGE_PORT",
    "available",
    "find_bwrap",
    "build_argv",
    "build_options",
    "build_seatbelt",
    "install_links",
    "keep_parts",
    "prepare_home",
    "egress_allow",
    "safe_write",
    "seccomp_program",
    "open_seccomp_fd",
    "share_dirs",
]

DEFAULT_BRIDGE_PORT = 3128
FALLBACK_BWRAP = "~/.local/opt/bwrap/root/usr/bin/bwrap"
UNAVAILABLE_OS = "peer sandbox needs Linux (bubblewrap) or macOS (sandbox-exec)"
#: Native Windows has neither bubblewrap nor Seatbelt (docs/windows.md).
UNAVAILABLE_WINDOWS = "The sandboxed shared folder needs Linux or macOS for now"

ETC_ALLOW = (
    "ssl",
    "ca-certificates",
    "passwd",
    "group",
    "hosts",
    "nsswitch.conf",
    "localtime",
    "alternatives",
    "ld.so.cache",
    "ld.so.conf",
    "ld.so.conf.d",
    "resolv.conf",
)
MERGED_USR = ("bin", "sbin", "lib", "lib64", "lib32", "libx32")
EXTRA_TMPFS = ("root", "mnt", "media", "srv")
# In-sandbox dir (on the /run tmpfs) holding symlinks to the agent runtime.
SANDBOX_BIN = "/run/mindflock-bin"

# What a CLI needs inside (its binary, API hosts, config dir, login files) is
# the PROVIDER's to declare — ``BaseProvider.sandbox_profile`` — not a table
# here; ``profile_for`` fetches it and validates every field before any of it
# reaches a bwrap argv, an env var or a file write.
_BIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")


def _safe_rel(rel) -> bool:
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\0" in rel:
        return False
    parts = [p for p in rel.split("/") if p]
    return bool(parts) and not any(p in (".", "..") for p in parts)


def profile_for(provider: str):
    """``provider``'s validated :class:`~backend.providers.base.SandboxProfile`.
    Raises :class:`SandboxError` when it has none, or one this sandbox would not
    honour as written (a path in ``bin``, an env name on the deny lists, a seed
    path that climbs out of its directory)."""
    from backend import providers

    try:
        p = providers.get(provider or "")
        prof = p.sandbox_profile() if p is not None else None
    except Exception as err:  # noqa: BLE001 — a broken provider is "no profile"
        raise SandboxError(f"provider {provider}: {err}") from None
    if prof is None:
        raise SandboxError(f"provider {provider} has no sandbox profile")
    if not _BIN_RE.match(str(prof.bin or "")):
        raise SandboxError(f"provider {provider}: bad sandbox binary {prof.bin!r}")
    names = (
        list(prof.passthrough_env)
        + [k for k, _v in prof.env]
        + list(getattr(prof, "tmpdir_env", ()) or ())
    )
    if prof.config_env:
        names.append(prof.config_env)
    for key in names:
        if not isinstance(key, str) or not _env_ok(key):
            raise SandboxError(f"provider {provider}: env {key!r} may not enter")
    if prof.config_dir and not _safe_rel(prof.config_dir):
        raise SandboxError(f"provider {provider}: bad config dir")
    for rel in prof.seed_files:
        if not _safe_rel(rel):
            raise SandboxError(f"provider {provider}: bad seed file {rel!r}")
    for pair in getattr(prof, "seed_keep", ()) or ():
        if (
            not isinstance(pair, (tuple, list))
            or len(pair) != 2
            or pair[0] not in prof.seed_files
            or _parse_rule(pair[1]) is None
        ):
            raise SandboxError(f"provider {provider}: bad seed rule {pair!r}")
    expiry = getattr(prof, "seed_expiry", ()) or ()
    if expiry and (
        len(expiry) != 2
        or expiry[0] not in {f for f, _r in prof.seed_keep}
        or _parse_rule(expiry[1]) is None
    ):
        raise SandboxError(f"provider {provider}: bad seed expiry {expiry!r}")
    for _k, v in prof.env:
        if not isinstance(v, str) or "\0" in v:
            raise SandboxError(f"provider {provider}: bad env value")
    return prof


def sandboxable() -> list[str]:
    """Names of the registered providers with a valid sandbox profile."""
    from backend import providers

    out: list[str] = []
    for p in providers.all_providers():
        try:
            profile_for(p.name)
        except SandboxError:
            continue
        if p.name not in out:
            out.append(p.name)
    return out


# Never let these into the sandbox, even through the explicit ``env`` dict.
_ENV_DENY_EXACT = {
    "TMUX",
    "TMUX_PANE",
    "TMUX_TMPDIR",
    "SSH_AUTH_SOCK",
    "SSH_AGENT_PID",
    "SSH_CONNECTION",
    "SSH_CLIENT",
    "XDG_RUNTIME_DIR",
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "WSL_INTEROP",
    "MINDFLOCK_AUTH_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GIT_ASKPASS",
    "SSH_ASKPASS",
}
_ENV_DENY_PREFIX = (
    "TMUX_",
    "DBUS_",
    "AWS_",
    "AZURE_",
    "GOOGLE_",
    "GCP_",
    "GPG_",
    "GNUPG",
    "KUBE",
    "DOCKER_",
    "MINDFLOCK_AUTH",
    "MINDFLOCK_WEB",
    "CS_WEB",
    "LD_",
    # git's per-process config: the host's GitHub sign-in rides on it as a
    # credential helper (backend/git_auth_hints.py), and a shared folder's
    # agent must not be able to ask it for the token.
    "GIT_CONFIG_",
)
# Set by build_argv itself; the explicit env may not override them.
_ENV_RESERVED = {
    "HOME",
    "PATH",
    "TMPDIR",
    "USER",
    "LOGNAME",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "https_proxy",
    "http_proxy",
    "NO_PROXY",
    "no_proxy",
    "ALL_PROXY",
    "all_proxy",
}
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}\Z")
_LC_RE = re.compile(r"^LC_[A-Z_]{1,32}\Z")
_HOST_RE = re.compile(
    r"^(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]\Z"
)

_MAX_SOURCE_JSON = 64 * 1024 * 1024
_MAX_CREDENTIAL = 1024 * 1024


class SandboxError(Exception):
    """The sandbox can't be built safely. Callers fail closed."""


# --------------------------------------------------------------------------
# availability


def find_bwrap() -> str | None:
    """``$MINDFLOCK_BWRAP``, then ``PATH``, then the per-user fallback."""
    cand = os.environ.get("MINDFLOCK_BWRAP", "").strip()
    if cand:
        return cand if os.path.isabs(cand) and os.access(cand, os.X_OK) else None
    found = shutil.which("bwrap")
    if found:
        return os.path.abspath(found)
    fb = os.path.expanduser(FALLBACK_BWRAP)
    if os.path.isfile(fb) and os.access(fb, os.X_OK):
        return fb
    return None


def available() -> tuple[bool, str]:
    """``(True, path)`` when the sandbox works here — bubblewrap on Linux,
    ``sandbox-exec`` on macOS — else ``(False, reason)``."""
    if sys.platform == "darwin":
        from backend.peer import seatbelt

        return seatbelt.available()
    if sys.platform == "win32":
        return False, UNAVAILABLE_WINDOWS
    if not sys.platform.startswith("linux"):
        return False, UNAVAILABLE_OS
    bwrap = find_bwrap()
    if not bwrap:
        return False, "bubblewrap (bwrap) not found; set MINDFLOCK_BWRAP or install it"
    try:
        proc = subprocess.run(
            [bwrap, "--unshare-all", "--ro-bind", "/", "/", "true"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=15,
            env={"PATH": "/usr/bin:/bin"},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"bwrap self-test failed: {type(exc).__name__}"
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        return False, "bwrap self-test failed: " + (
            msg[-1][:200] if msg else f"exit {proc.returncode}"
        )
    return True, bwrap


@functools.lru_cache(maxsize=8)
def _bwrap_supports(bwrap: str, flag: str) -> bool:
    try:
        out = subprocess.run(
            [bwrap, "--help"], capture_output=True, timeout=10, stdin=subprocess.DEVNULL
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return flag.encode() in out.stdout + out.stderr


def _tiocsti_disabled() -> bool:
    try:
        with open("/proc/sys/dev/tty/legacy_tiocsti") as fh:
            return fh.read().strip() == "0"
    except OSError:
        return False


# --------------------------------------------------------------------------
# seccomp
#
# A small classic-BPF filter, loaded by ``bwrap --seccomp FD``. It blocks the
# TTY input-injection ioctls (TIOCSTI, TIOCLINUX) so the sandbox can keep the
# tmux pane as its controlling terminal (``--new-session`` would stop SIGWINCH,
# breaking TUI resize), plus a few syscalls that are pure kernel attack
# surface for a coding agent (the same ones Docker's default profile blocks).
# socket() is limited to AF_UNIX/INET/INET6/NETLINK: network namespaces do
# not cover AF_VSOCK, which reaches the hypervisor host (on WSL2 a vsock
# connect to CID 2 succeeds from inside a fresh netns) and would bypass the
# egress proxy. Any non-native ABI (i386 via int 0x80, x32) gets ENOSYS for
# everything.

_SECCOMP_ARCH = {
    # machine: (AUDIT_ARCH, ioctl nr, socket nr, {blocked nr}, x32 bit check)
    "x86_64": (
        0xC000003E,
        16,
        41,
        {250, 248, 249, 321, 298, 323, 246, 320, 175, 313, 176, 425, 426, 427},
        True,
    ),
    "aarch64": (
        0xC00000B7,
        29,
        198,
        {219, 217, 218, 280, 241, 282, 104, 294, 105, 273, 106, 425, 426, 427},
        False,
    ),
}
_TIOCSTI = 0x5412
_TIOCLINUX = 0x541C
_EPERM = 1
_ENOSYS = 38
_EAFNOSUPPORT = 97
_SOCKET_FAMILIES = (1, 2, 10, 16)  # AF_UNIX, AF_INET, AF_INET6, AF_NETLINK


def seccomp_program(machine: str | None = None) -> bytes | None:
    """The compiled filter (``struct sock_filter[]``) for this machine, or
    None when the architecture isn't supported (then build_options falls
    back to ``--new-session``)."""
    import struct

    machine = machine or os.uname().machine
    spec = _SECCOMP_ARCH.get(machine)
    if spec is None:
        return None
    audit_arch, ioctl_nr, socket_nr, blocked, x32 = spec
    LD_ABS, JEQ, JGE, RET = 0x20, 0x15, 0x35, 0x06
    ALLOW = 0x7FFF0000
    # Assemble with symbolic jump targets, then resolve to relative offsets.
    prog: list[tuple] = [
        (LD_ABS, 0, 0, 4),  # seccomp_data.arch
        (JEQ, 0, "nosys", audit_arch),
        (LD_ABS, 0, 0, 0),  # seccomp_data.nr
    ]
    if x32:
        prog.append((JGE, "nosys", 0, 0x40000000))
    prog.append((JEQ, "ioctl", 0, ioctl_nr))
    prog.append((JEQ, "socket", 0, socket_nr))
    for nr in sorted(blocked):
        prog.append((JEQ, "eperm", 0, nr))
    prog.append((RET, 0, 0, ALLOW))
    labels = {"ioctl": len(prog)}
    prog += [
        (LD_ABS, 0, 0, 24),  # low 32 bits of args[1] (the ioctl request; LE)
        (JEQ, "eperm", 0, _TIOCSTI),
        (JEQ, "eperm", 0, _TIOCLINUX),
        (RET, 0, 0, ALLOW),
    ]
    labels["socket"] = len(prog)
    prog.append((LD_ABS, 0, 0, 16))  # low 32 bits of args[0] (the family)
    for fam in _SOCKET_FAMILIES:
        prog.append((JEQ, "allow", 0, fam))
    prog.append((RET, 0, 0, 0x00050000 | _EAFNOSUPPORT))
    labels["allow"] = len(prog)
    prog.append((RET, 0, 0, ALLOW))
    labels["eperm"] = len(prog)
    prog.append((RET, 0, 0, 0x00050000 | _EPERM))
    labels["nosys"] = len(prog)
    prog.append((RET, 0, 0, 0x00050000 | _ENOSYS))
    out = b""
    for i, (code, jt, jf, k) in enumerate(prog):
        jt = labels[jt] - i - 1 if isinstance(jt, str) else jt
        jf = labels[jf] - i - 1 if isinstance(jf, str) else jf
        if not (0 <= jt < 256 and 0 <= jf < 256):
            raise SandboxError("seccomp jump out of range")
        out += struct.pack("=HBBI", code, jt, jf, k)
    return out


def open_seccomp_fd() -> int | None:
    """An inheritable memfd holding :func:`seccomp_program`, positioned at 0,
    for ``build_options(..., seccomp_fd=fd)``; None if unsupported. The
    caller closes it (or lets the exec inherit it)."""
    prog = seccomp_program()
    if prog is None:
        return None
    fd = os.memfd_create("mindflock-seccomp", 0)
    os.write(fd, prog)
    os.lseek(fd, 0, os.SEEK_SET)
    os.set_inheritable(fd, True)
    return fd


# --------------------------------------------------------------------------
# share validation


def share_dirs(share) -> dict:
    """Normalize a Share object or dict into checked absolute paths.

    Every share dir must be a real directory (no symlink anywhere in its
    path), owned by us, inside ``paths.shares_dir()``; ``work/.git`` must be a
    regular file. Anything else raises :class:`SandboxError`.
    """
    from backend.peer import paths

    def get(key):
        val = share.get(key) if isinstance(share, dict) else getattr(share, key, None)
        if not isinstance(val, str) or not val:
            raise SandboxError(f"share has no {key}")
        return val

    d = {k: get(k) for k in ("root", "work", "gitdir", "home", "run")}
    shares = os.path.realpath(paths.shares_dir())
    root = d["root"]
    if not (os.path.isabs(root) and os.path.realpath(root) == root):
        raise SandboxError("share root must be a canonical absolute path")
    if os.path.dirname(root) != shares or not paths.SHARE_ID_RE.match(
        os.path.basename(root)
    ):
        raise SandboxError("share root is not under the peer shares dir")
    uid = os.getuid()
    for key, p in d.items():
        if os.path.realpath(p) != p:
            raise SandboxError(f"share {key} is not a canonical path")
        if key != "root" and os.path.dirname(p) != root:
            raise SandboxError(f"share {key} is not directly under the share root")
        try:
            st = os.lstat(p)
        except OSError:
            raise SandboxError(f"share {key} is missing") from None
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid:
            raise SandboxError(f"share {key} is not a directory we own")
    gitfile = os.path.join(d["work"], ".git")
    try:
        st = os.lstat(gitfile)
    except OSError:
        raise SandboxError("share work/.git is missing") from None
    if not stat.S_ISREG(st.st_mode) or st.st_uid != uid:
        raise SandboxError("share work/.git is not a regular gitfile")
    d["gitfile"] = gitfile
    return d


# --------------------------------------------------------------------------
# agent runtime discovery


def _user_home() -> str:
    try:
        return osflags.home_dir()
    except KeyError:
        return os.path.realpath(os.path.expanduser("~"))


def _generic_dirs() -> set[str]:
    homes = {_user_home(), os.path.realpath(os.path.expanduser("~"))}
    out = {"/", "/usr", "/usr/local", "/opt", "/usr/bin", "/usr/local/bin", "/bin"}
    for h in homes:
        out |= {
            h,
            h + "/.local",
            h + "/.local/bin",
            h + "/bin",
            h + "/.local/share",
            h + "/.local/lib",
        }
    return out


def _install_dir(real: str) -> str | None:
    """The directory an executable was installed into, or None when it sits
    in a generic bin dir (then only the file itself is bound)."""
    parts = real.split(os.sep)
    if "node_modules" in parts:
        idx = len(parts) - 1 - parts[::-1].index("node_modules")
        end = idx + 2
        if end < len(parts) and parts[idx + 1].startswith("@"):
            end += 1
        if end < len(parts):
            return os.sep.join(parts[:end])
    d = os.path.dirname(real)
    generic = _generic_dirs()
    if os.path.basename(d) == "bin" and os.path.dirname(d) not in generic:
        d = os.path.dirname(d)
    return None if d in generic else d


def _shebang(path: str) -> list[str] | None:
    try:
        with open(path, "rb") as fh:
            head = fh.read(256)
    except OSError:
        return None
    if not head.startswith(b"#!"):
        return None
    line = head[2:].split(b"\n", 1)[0].decode("utf-8", "replace").strip()
    return line.split() or None


def _interpreter(script: str, host_path: str) -> str | None:
    sb = _shebang(script)
    if not sb:
        return None
    prog, args = sb[0], sb[1:]
    if os.path.basename(prog) == "env":
        names = [a for a in args if not a.startswith("-") and "=" not in a]
        if not names:
            return None
        found = shutil.which(names[0], path=host_path)
        return os.path.realpath(found) if found else None
    return (
        os.path.realpath(prog) if os.path.isabs(prog) and os.path.exists(prog) else None
    )


_NEVER_EXPOSE = (
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/etc",
    "/var/run",
    "/boot",
    # macOS
    "/private/etc",
    "/private/var/run",
    "/private/var/db",
    "/private/var/root",
    "/private/tmp",
    "/Library/Keychains",
)


def _system_covered(p: str) -> bool:
    """Already readable inside without a runtime grant: all of ``/usr`` on
    Linux (bound whole), the system dirs the Seatbelt profile allows on
    macOS (``/usr/local`` is NOT among them — Homebrew lives there)."""
    if sys.platform == "darwin":
        from backend.peer import seatbelt

        system = ("/System", "/usr/lib", "/usr/share", *seatbelt.SYSTEM_READ_SUBPATHS)
        return any(_under(p, q) for q in system)
    return _under(p, "/usr")


def _check_runtime_path(p: str, share_root: str) -> None:
    """Refuse binding anything that would expose more than the runtime."""
    from backend.peer import paths

    if not os.path.isabs(p) or not os.path.exists(p):
        raise SandboxError(f"runtime path missing: {p}")
    if p == "/" or os.path.dirname(p) == "/" and p != "/usr":
        raise SandboxError(f"refusing to expose top-level dir {p}")
    for bad in _NEVER_EXPOSE:
        if p == bad or p.startswith(bad + "/"):
            raise SandboxError(f"refusing to expose {p}")
    protect = [
        _user_home(),
        os.path.realpath(os.path.expanduser("~")),
        paths.peer_root(),
        share_root,
    ]
    for q in protect:
        if q == p or q.startswith(p.rstrip("/") + "/"):
            raise SandboxError(f"refusing to expose {p}: it contains {q}")
    root = paths.peer_root()
    if p.startswith(root + "/"):
        raise SandboxError(f"refusing to expose {p}: inside the peer root")


def _under(p: str, base: str) -> bool:
    return p == base or p.startswith(base.rstrip("/") + "/")


def _runtime(provider: str, share_root: str) -> tuple[list[str], dict[str, str]]:
    """Read-only paths for the agent runtime, and in-sandbox PATH symlinks
    ``{name: realpath}``."""
    prof = profile_for(provider)
    host_path = os.environ.get("PATH", os.defpath)
    exe = shutil.which(prof.bin, path=host_path)
    if not exe:
        raise SandboxError(f"{prof.bin} not found on PATH")
    real = os.path.realpath(exe)
    binds = [real]
    links = {prof.bin: real}
    inst = _install_dir(real)
    if inst:
        binds.append(inst)
    interp = _interpreter(real, host_path)
    if interp:
        binds.append(interp)
        links[os.path.basename(interp)] = interp
        sb = _shebang(real) or []
        if sb and os.path.basename(sb[0]) == "env":
            names = [a for a in sb[1:] if not a.startswith("-") and "=" not in a]
            if names:
                links[names[0]] = interp
        idir = _install_dir(interp)
        if idir:
            binds.append(idir)
    py = os.path.realpath(sys.executable)
    binds += [py, os.path.realpath(sys.base_prefix), os.path.realpath(sys.prefix)]
    links.setdefault("python3", py)
    # Only the backend package itself, never the checkout/site dir around it
    # (a dev checkout holds config.toml, state.json, logs/ ...).
    binds.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

    if sys.platform == "darwin":
        from backend.peer import seatbelt

        binds += seatbelt.homebrew_paths([os.path.realpath(b) for b in binds])

    out: list[str] = []
    for p in binds:
        p = os.path.realpath(p)
        if _system_covered(p):
            continue
        _check_runtime_path(p, share_root)
        if p not in out:
            out.append(p)
    # Drop paths already covered by a bound ancestor.
    out = [p for p in out if not any(q != p and _under(p, q) for q in out)]
    return out, links


# --------------------------------------------------------------------------
# argv


def _env_ok(key: str) -> bool:
    if not _ENV_KEY_RE.match(key):
        return False
    up = key.upper()
    if up in _ENV_DENY_EXACT or key in _ENV_RESERVED:
        return False
    return not any(up.startswith(p) for p in _ENV_DENY_PREFIX)


def _sandbox_env(
    d: dict, prof, env: dict | None, bridge_port: int, path: str, tmpdir: str
) -> dict[str, str]:
    """The agent's whole environment, built from scratch: the fixed
    variables, a whitelist of the host's locale/terminal ones, the provider
    profile's, then the caller's explicit ``env`` (checked against the deny
    lists; it may not override anything set before it)."""
    proxy = f"http://127.0.0.1:{bridge_port}"
    try:
        user = osflags.user_name()
    except KeyError:
        user = "peer"
    final: dict[str, str] = {
        "HOME": d["home"],
        "PATH": path,
        "TMPDIR": tmpdir,
        "USER": user,
        "LOGNAME": user,
        "HTTPS_PROXY": proxy,
        "HTTP_PROXY": proxy,
        "https_proxy": proxy,
        "http_proxy": proxy,
        "NO_PROXY": "localhost,127.0.0.1",
        "no_proxy": "localhost,127.0.0.1",
    }
    for key, val in os.environ.items():
        if key in ("TERM", "COLORTERM", "LANG", "TZ") or _LC_RE.match(key):
            final[key] = val
    if prof.config_env and prof.config_dir:
        final[prof.config_env] = os.path.join(d["home"], prof.config_dir)
    for key, val in prof.env:
        final[key] = val
    for key in prof.passthrough_env:
        if os.environ.get(key):
            final[key] = os.environ[key]
    tmp_keys = tuple(getattr(prof, "tmpdir_env", ()) or ())
    for key in tmp_keys:
        final[key] = tmpdir
    # The profile's own variables (its config dir, its fixed env, its temp
    # dir pointers) are set above and may not be overridden by the caller.
    profile_keys = {prof.config_env, *(k for k, _v in prof.env), *tmp_keys} - {""}
    for key, val in (env or {}).items():
        if (
            not isinstance(key, str)
            or not isinstance(val, str)
            or "\0" in val
            or not _env_ok(key)
            or key in profile_keys
        ):
            raise SandboxError(f"env var {key!r} may not enter the sandbox")
        final[key] = val
    for key, val in final.items():
        if "\0" in val:
            raise SandboxError(f"env var {key} contains NUL")
    return final


def build_argv(
    share,
    inner_argv: list[str],
    provider: str,
    env: dict | None = None,
    *,
    bridge_port: int = DEFAULT_BRIDGE_PORT,
    bwrap: str | None = None,
    seccomp_fd: int | None = None,
) -> list[str]:
    """The full ``bwrap … -- <inner_argv>`` argv for a shared session."""
    exe, opts = build_options(
        share,
        inner_argv,
        provider,
        env,
        bridge_port=bridge_port,
        bwrap=bwrap,
        seccomp_fd=seccomp_fd,
    )
    return [exe, *opts, "--", *inner_argv]


def build_options(
    share,
    inner_argv: list[str],
    provider: str,
    env: dict | None = None,
    *,
    bridge_port: int = DEFAULT_BRIDGE_PORT,
    bwrap: str | None = None,
    seccomp_fd: int | None = None,
) -> tuple[str, list[str]]:
    """``(bwrap path, options)`` — :func:`build_argv` without the inner
    command, for callers that pass the options via ``--args FD``."""
    prof = profile_for(provider)
    if not inner_argv or not all(
        isinstance(a, str) and "\0" not in a for a in inner_argv
    ):
        raise SandboxError("bad inner argv")
    if not isinstance(bridge_port, int) or not 1024 <= bridge_port <= 65535:
        raise SandboxError("bad bridge port")
    bwrap = bwrap or find_bwrap()
    if not bwrap:
        raise SandboxError("bubblewrap (bwrap) not found")
    d = share_dirs(share)
    runtime, links = _runtime(provider, d["root"])

    a: list[str] = ["--die-with-parent", "--unshare-all", "--cap-drop", "ALL"]
    if _bwrap_supports(bwrap, "--disable-userns"):
        a += ["--unshare-user", "--disable-userns"]
    if seccomp_fd is not None:
        # The filter blocks TIOCSTI/TIOCLINUX, so the pane can stay the
        # controlling tty (keeps SIGWINCH / TUI resize working).
        a += ["--seccomp", str(seccomp_fd)]
    elif not _tiocsti_disabled():
        a.append("--new-session")
    a += ["--hostname", "mindflock-peer"]

    # System: /usr, merged-usr links, the /etc allow-list.
    a += ["--ro-bind", "/usr", "/usr"]
    for name in MERGED_USR:
        p = "/" + name
        if os.path.islink(p):
            a += ["--symlink", os.readlink(p), p]
        elif os.path.isdir(p):
            a += ["--ro-bind", p, p]
    for name in ETC_ALLOW:
        p = "/etc/" + name
        if os.path.islink(p):
            a += ["--symlink", os.readlink(p), p]
        elif os.path.exists(p):
            a += ["--ro-bind", p, p]
    a += ["--proc", "/proc", "--dev", "/dev"]
    for p in ("/tmp", "/home", "/run"):
        a += ["--tmpfs", p]
    for name in EXTRA_TMPFS:
        if os.path.isdir("/" + name):
            a += ["--tmpfs", "/" + name]
    a += ["--dir", SANDBOX_BIN]
    for name, target in sorted(links.items()):
        a += ["--symlink", target, f"{SANDBOX_BIN}/{name}"]

    # Agent runtime, read-only.
    for p in runtime:
        a += ["--ro-bind", p, p]

    # The share. The read-only gitfile/gitdir binds MUST follow the rw work
    # bind so they cover it.
    a += ["--bind", d["work"], d["work"]]
    a += ["--ro-bind", d["gitfile"], d["gitfile"]]
    a += ["--ro-bind", d["gitdir"], d["gitdir"]]
    a += ["--bind", d["home"], d["home"]]
    a += ["--ro-bind", d["run"], d["run"]]

    # Environment: cleared, then whitelisted.
    path = ":".join(
        [
            SANDBOX_BIN,
            os.path.dirname(sys.executable),
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
        ]
    )
    final = _sandbox_env(d, prof, env, bridge_port, path, "/tmp")
    a.append("--clearenv")
    for key, val in final.items():
        if "\0" in val:
            raise SandboxError(f"env var {key} contains NUL")
        a += ["--setenv", key, val]

    a += ["--chdir", d["work"]]
    return bwrap, a


#: The in-sandbox PATH dir on macOS: ``run/bin`` (read-only inside), holding
#: the same name → runtime symlinks bwrap creates at :data:`SANDBOX_BIN`.
SEATBELT_BIN = "bin"
#: The sandbox's TMPDIR on macOS, under its writable home (``/tmp`` is the
#: host's own there, and stays unwritable).
SEATBELT_TMP = ".tmp"


def build_seatbelt(
    share,
    inner_argv: list[str],
    provider: str,
    env: dict | None = None,
    *,
    bridge_port: int = DEFAULT_BRIDGE_PORT,
    tty: str | None = None,
) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """macOS: ``(sandbox-exec argv, its environment, PATH links)`` for a
    shared session. The caller installs the links (:func:`install_links`),
    creates ``home/.tmp``, chdirs into ``work`` and execs the argv with
    exactly that environment. Same validation, runtime discovery and
    environment as :func:`build_options`; the profile is
    :func:`backend.peer.seatbelt.build_profile`."""
    from backend.peer import seatbelt

    prof = profile_for(provider)
    if not inner_argv or not all(
        isinstance(a, str) and "\0" not in a for a in inner_argv
    ):
        raise SandboxError("bad inner argv")
    if inner_argv[0].startswith("-"):
        raise SandboxError("bad inner argv")
    if not isinstance(bridge_port, int) or not 1024 <= bridge_port <= 65535:
        raise SandboxError("bad bridge port")
    d = share_dirs(share)
    runtime, links = _runtime(provider, d["root"])
    try:
        profile = seatbelt.build_profile(
            dirs=d, runtime=runtime, bridge_port=bridge_port, tty=tty
        )
    except seatbelt.SeatbeltError as err:
        raise SandboxError(str(err)) from None
    path = ":".join(
        [
            os.path.join(d["run"], SEATBELT_BIN),
            os.path.dirname(sys.executable),
            "/usr/bin",
            "/bin",
            "/usr/sbin",
            "/sbin",
        ]
    )
    tmpdir = os.path.join(d["home"], SEATBELT_TMP)
    final = _sandbox_env(d, prof, env, bridge_port, path, tmpdir)
    return [seatbelt.SANDBOX_EXEC, "-p", profile, *inner_argv], final, links


def install_links(run: str, links: dict[str, str]) -> str:
    """(Re)create ``run/bin`` holding one symlink per ``{name: target}``,
    without following a symlink at ``run/bin``. Returns the dir."""
    fd = os.open(run, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        try:
            os.mkdir(SEATBELT_BIN, 0o700, dir_fd=fd)
        except FileExistsError:
            pass
        try:
            bfd = os.open(
                SEATBELT_BIN,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                dir_fd=fd,
            )
        except OSError:
            raise SandboxError("run/bin is not a plain directory") from None
        try:
            if os.fstat(bfd).st_uid != os.getuid():
                raise SandboxError("run/bin is not ours")
            for name in os.listdir(bfd):
                os.unlink(name, dir_fd=bfd)
            for name, target in sorted(links.items()):
                if not _BIN_RE.match(name) or not os.path.isabs(target):
                    raise SandboxError(f"bad PATH link {name!r}")
                os.symlink(target, name, dir_fd=bfd)
        finally:
            os.close(bfd)
    finally:
        os.close(fd)
    return os.path.join(run, SEATBELT_BIN)


# --------------------------------------------------------------------------
# provider home


def safe_write(base: str, rel: str, data: bytes, mode: int = 0o600) -> str:
    """Write ``base/rel`` without following any symlink under ``base``.

    ``base`` is trusted; everything below it may have been shaped by the
    sandboxed agent (``home/`` is writable inside), so each component is
    opened with ``O_NOFOLLOW`` and the leaf is replaced atomically by
    ``rename`` (which replaces a planted symlink instead of writing through
    it).
    """
    parts = [p for p in rel.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise SandboxError("bad relative path")
    uid = os.getuid()
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        for comp in parts[:-1]:
            try:
                os.mkdir(comp, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            try:
                nfd = os.open(
                    comp,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                    dir_fd=fd,
                )
            except OSError:
                raise SandboxError(f"{comp} is not a plain directory") from None
            os.close(fd)
            fd = nfd
            if os.fstat(fd).st_uid != uid:
                raise SandboxError(f"{comp} is not ours")
            os.fchmod(fd, 0o700)
        leaf = parts[-1]
        tmp = f".{leaf}.mf-{secrets.token_hex(6)}"
        wfd = os.open(
            tmp,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            mode,
            dir_fd=fd,
        )
        try:
            os.fchmod(wfd, mode)
            view = memoryview(data)
            while view:
                n = os.write(wfd, view)
                view = view[n:]
            os.fsync(wfd)
        finally:
            os.close(wfd)
        try:
            os.replace(tmp, leaf, src_dir_fd=fd, dst_dir_fd=fd)
        except OSError:
            try:
                os.unlink(tmp, dir_fd=fd)
            except OSError:
                pass
            raise SandboxError(f"cannot replace {leaf}") from None
    finally:
        os.close(fd)
    return os.path.join(base, *parts)


def _read_capped(path: str, cap: int) -> bytes | None:
    try:
        with open(path, "rb") as fh:
            data = fh.read(cap + 1)
    except OSError:
        return None
    return data if len(data) <= cap else None


# --------------------------------------------------------------------------
# login seeding: only what can't renew itself

#: A kept access token must have at least this long left (as claude's does).
_MIN_TOKEN_LIFE_S = 600
_SEG_RE = re.compile(r"([^.\[\]]+)((?:\[[^\[\]]+\])*)")
_COND_RE = re.compile(r"\[(!?)([^\[\]=!]+)(?:(!?=)([^\[\]]*))?\]")


def _parse_rule(rule):
    """``"providers.*[tokenSource!=oauth][!settings.auth]"`` →
    ``(optional, [(glob, [(neg, keypath, op, value), …]), …])``, or ``None``
    when the rule is malformed."""
    if not isinstance(rule, str) or not rule or len(rule) > 256 or "\0" in rule:
        return None
    optional = rule.startswith("?")
    body = rule[1:] if optional else rule
    segs, pos = [], 0
    while pos < len(body):
        m = _SEG_RE.match(body, pos)
        if not m:
            return None
        conds = []
        for c in _COND_RE.finditer(m.group(2)):
            neg, key, op, val = c.group(1), c.group(2), c.group(3), c.group(4)
            if neg and op:  # "[!k=v]" means nothing
                return None
            conds.append((bool(neg), key.split("."), op or "", val or ""))
        if "".join(c.group(0) for c in _COND_RE.finditer(m.group(2))) != m.group(2):
            return None
        segs.append((m.group(1), conds))
        pos = m.end()
        if pos < len(body):
            if body[pos] != ".":
                return None
            pos += 1
            if pos == len(body):
                return None
    return (optional, segs) if segs else None


def _dig(node, keypath):
    for k in keypath:
        if not isinstance(node, dict) or k not in node:
            return None
        node = node[k]
    return node


def _cond_ok(value, conds) -> bool:
    for neg, keypath, op, want in conds:
        got = _dig(value, keypath)
        if neg:
            if got is not None:
                return False
        elif op == "=" and got != want:
            return False
        elif op == "!=" and got == want:
            return False
        elif not op and got is None:
            return False
    return True


def _pick(node, segs):
    if not segs:
        return None if node in (None, "", {}, []) else node
    if not isinstance(node, dict):
        return None
    import fnmatch

    glob, conds = segs[0]
    out = {}
    for key, val in node.items():
        if not isinstance(key, str) or not fnmatch.fnmatchcase(key, glob):
            continue
        if conds and not (isinstance(val, dict) and _cond_ok(val, conds)):
            continue
        sub = _pick(val, segs[1:])
        if sub is not None:
            out[key] = sub
    return out or None


def _merge(into: dict, add: dict) -> None:
    for k, v in add.items():
        if isinstance(v, dict) and isinstance(into.get(k), dict):
            _merge(into[k], v)
        else:
            into[k] = v


def keep_parts(doc, rules) -> tuple[dict, bool]:
    """The parts of ``doc`` that ``rules`` keep, and whether any of them is a
    login (kept by a rule without the ``?`` mark).

    A rule is a path of key globs (``fnmatch``, case-sensitive) joined by
    ``.``; each step may test the value it matched with ``[key=value]``,
    ``[key!=value]``, ``[key]`` (present) or ``[!key]`` (absent), where
    ``key`` may itself be a dotted path. Empty values (``null``, ``""``)
    are never kept. Everything no rule names is dropped."""
    out: dict = {}
    login = False
    for rule in rules:
        parsed = _parse_rule(rule)
        if parsed is None:
            raise SandboxError(f"bad seed rule {rule!r}")
        optional, segs = parsed
        got = _pick(doc, segs)
        if got:
            _merge(out, got)
            login = login or not optional
    return out, login


def _is_yaml(rel: str) -> bool:
    return rel.lower().endswith((".yaml", ".yml"))


def _flat_yaml(text: str) -> dict:
    """The top-level ``KEY: scalar`` lines of a flat YAML map (goose's
    ``secrets.yaml``). Nested or multi-line values are skipped, not guessed."""
    out: dict = {}
    for line in text.splitlines():
        if not line or line[0] in " \t#-" or ":" not in line:
            continue
        key, _sep, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if key[:1] in ("'", '"'):
            continue
        if not val or val[0] in "|>{[&*!":
            continue
        if val[0] == '"':
            try:
                parsed = json.loads(val)
            except ValueError:
                continue
            if isinstance(parsed, str):
                out[key] = parsed
        elif val[0] == "'":
            if len(val) < 2 or val[-1] != "'":
                continue
            out[key] = val[1:-1].replace("''", "'")
        else:
            out[key] = val.split(" #", 1)[0].rstrip()
    return out


def _dump(rel: str, doc: dict) -> bytes:
    if _is_yaml(rel):
        # JSON strings are YAML double-quoted scalars.
        return "".join(
            f"{k}: {json.dumps(v if isinstance(v, str) else str(v))}\n"
            for k, v in doc.items()
        ).encode()
    return json.dumps(doc, indent=2).encode() + b"\n"


def _parse(rel: str, data: bytes):
    try:
        text = data.decode("utf-8")
        return _flat_yaml(text) if _is_yaml(rel) else json.loads(text)
    except (UnicodeDecodeError, ValueError):
        return None


def _seconds_left(value) -> float | None:
    """Seconds until ``value`` — an RFC 3339 time, or epoch seconds or ms."""
    import datetime
    import time

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        secs = value / 1000 if value > 1e11 else value
        return secs - time.time()
    if isinstance(value, str) and value:
        try:
            when = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        return when.timestamp() - time.time()
    return None


def _safe_unlink(base: str, rel: str) -> bool:
    """Remove ``base/rel`` (a file, or a symlink itself) without following any
    symlink under ``base``. False when it wasn't there."""
    parts = [p for p in rel.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise SandboxError("bad relative path")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(base, flags)
    try:
        for comp in parts[:-1]:
            try:
                nfd = os.open(comp, flags, dir_fd=fd)
            except OSError:
                return False
            os.close(fd)
            fd = nfd
        try:
            os.unlink(parts[-1], dir_fd=fd)
        except FileNotFoundError:
            return False
        except IsADirectoryError:
            raise SandboxError(f"{parts[-1]} is a directory") from None
        except PermissionError:
            # macOS (and POSIX) unlink of a directory fails with EPERM, not
            # EISDIR: tell that apart from a real permission problem.
            st = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode):
                raise SandboxError(f"{parts[-1]} is a directory") from None
            raise
        return True
    finally:
        os.close(fd)


#: Where :func:`prepare_home` leaves claude's access-only login in a share's
#: home (``ClaudeProvider.sandbox_extra_seed``).
CLAUDE_SEEDED_LOGIN = ".claude/.credentials.json"


def claude_login_seeded() -> bool:
    """True when a shared folder's sandbox home holds a Claude login seeded
    from this computer whose access token has not expired (or whose expiry
    can't be read): a second copy of that login that a renewal here could
    cut off. One left from a launch whose token has since expired counts for
    nothing. Read only, no network; an unreadable shares dir raises."""
    from backend.peer import paths

    root = paths.shares_dir()
    try:
        names = os.listdir(root)
    except FileNotFoundError:
        return False
    for name in names:
        if not paths.SHARE_ID_RE.match(name):
            continue
        p = os.path.join(root, name, "home", CLAUDE_SEEDED_LOGIN)
        if os.path.islink(p) or not os.path.isfile(p):
            continue
        data = _read_capped(p, _MAX_CREDENTIAL)
        try:
            doc = json.loads(data) if data else None
        except ValueError:
            doc = None
        left = _seconds_left(_dig(doc, ["claudeAiOauth", "expiresAt"]))
        if left is None or left > 0:
            return True
    return False


def _label(provider: str) -> str:
    from backend import providers

    p = providers.get(provider)
    return getattr(getattr(p, "cfg", None), "label", "") or provider


def _no_login_message(provider: str, fix: str) -> str:
    name = _label(provider)
    return (
        f"{name} can't start in the shared folder: it needs a login that"
        " doesn't renew itself, such as an API key, and this computer has"
        f" none saved for it. A sign-in that renews itself is never copied"
        f" into a shared folder, because a copy that renewed would sign {name}"
        f" out on this computer. {fix}"
    ).rstrip()


def _expiring_message(provider: str, fix: str) -> str:
    name = _label(provider)
    return (
        f"{name}'s sign-in on this computer is about to expire, and the part"
        " that renews it is never copied into a shared folder. "
        f"{fix}"
    ).rstrip()


def prepare_home(share, provider: str) -> list[str]:
    """Seed ``<home>`` with only what ``provider`` needs to log in (0600).

    The profile's ``seed_files`` come from the CLI's host config dir
    (``$config_env``, else ``~/config_dir``) to the same place under the
    sandbox home, each capped in size and skipped when absent. A file with
    ``seed_keep`` rules is never copied whole: only the parts the rules keep
    (an API key, a bare access token) are written into a fresh file, and an
    earlier copy is removed when nothing is kept. A login that renews itself
    rotates its refresh token, so a copy that renewed would sign the CLI out
    on this computer. When the profile has rules, none keeps a login and no
    ``passthrough_env`` is set, the launch is refused (``SandboxError``)
    with a sentence saying why and the provider's ``login_fix``; likewise
    when ``seed_expiry`` says the kept token is about to run out. Then the
    provider's :meth:`sandbox_extra_seed` (e.g. claude's minimal
    ``.claude.json`` and access-only credentials). Returns the written paths.
    Never copies history, projects, settings or any other provider state.
    """
    from backend import providers

    prof = profile_for(provider)
    d = share_dirs(share)
    home = d["home"]
    written: list[str] = []
    keep: dict[str, list[str]] = {}
    for rel, rule in prof.seed_keep:
        keep.setdefault(rel, []).append(rule)
    expiry = tuple(prof.seed_expiry)
    has_login = any(os.environ.get(k) for k in prof.passthrough_env)
    if prof.seed_files:
        host_dir = ""
        if prof.config_env:
            host_dir = os.environ.get(prof.config_env, "").strip()
        if not host_dir and prof.config_dir:
            host_dir = os.path.join(os.path.expanduser("~"), prof.config_dir)
        for rel in prof.seed_files:
            dest = os.path.join(prof.config_dir, rel) if prof.config_dir else rel
            data = _read_capped(os.path.join(host_dir, rel), _MAX_CREDENTIAL)
            if rel not in keep:
                if data is not None:
                    written.append(safe_write(home, dest, data))
                continue
            doc = _parse(rel, data) if data is not None else None
            kept, login = keep_parts(doc, keep[rel]) if doc is not None else ({}, False)
            if login and expiry and expiry[0] == rel:
                left = _seconds_left(_dig(kept, expiry[1].split(".")))
                if left is not None and left < _MIN_TOKEN_LIFE_S:
                    login, kept = False, {}
                    if not has_login:
                        _safe_unlink(home, dest)
                        raise SandboxError(_expiring_message(provider, prof.login_fix))
            if login:
                written.append(safe_write(home, dest, _dump(rel, kept)))
                has_login = True
            else:
                # Never leave an earlier whole copy (or a half login) behind.
                _safe_unlink(home, dest)
    if keep and not has_login:
        raise SandboxError(_no_login_message(provider, prof.login_fix))
    extra = providers.get(provider).sandbox_extra_seed(d["work"]) or {}
    for rel, data in sorted(extra.items()):
        if not _safe_rel(rel) or not isinstance(data, (bytes, bytearray)):
            raise SandboxError(f"provider {provider}: bad extra seed {rel!r}")
        if len(data) > _MAX_SOURCE_JSON:
            raise SandboxError(f"provider {provider}: extra seed {rel!r} too large")
        written.append(safe_write(home, rel, bytes(data)))
    return written


# --------------------------------------------------------------------------
# egress


def _valid_allow_entry(entry: str) -> str | None:
    if not isinstance(entry, str):
        return None
    e = entry.strip().lower()
    if e.startswith("."):
        body = e[1:]
        # A suffix needs two labels: ".com" or "." would allow the world.
        return e if _HOST_RE.match(body) and body.count(".") >= 1 else None
    return e if _HOST_RE.match(e) else None


def egress_allow(provider: str, extra: list | None = None) -> list[str]:
    """The provider's default egress hosts plus ``extra`` (the user's
    ``peer.egress_allow`` setting, passed in by the caller). Invalid entries
    (IP literals, bare TLDs, wildcards) are dropped."""
    prof = profile_for(provider)
    out: list[str] = []
    for e in list(prof.egress) + list(extra or []):
        v = _valid_allow_entry(e)
        if v and v not in out:
            out.append(v)
    return out
