"""This device's capability report (``GET /api/placement/capabilities``;
docs/placement.md "The capability report").

What another device needs to decide "should this task run there?", and
nothing else::

    {"v": 1, "device": key, "host": name, "label": person-set, "tags": [...],
     "os": {"system": "linux"|"darwin"|"windows", "wsl": bool, "arch"},
     "cpu": {"cores": n}, "ram_mb": total,
     "headroom": <placement_headroom.headroom()>,
     "gpu": {"present": bool, "on": bool | None, "kind": "nvidia"|"metal"|"",
             "devices": [{"name", "vram_mb", "used_mb", "util_pct"}],
             "why": "plain words"},
     "power": {"battery": bool, "on_battery": bool | None, "percent": n|None},
     "seat": {"here": bool, "why": "plain words"},
     "agents": [{"name", "installed", "signed_in"}],
     "accounts": [{"id", "label", "provider"}],     # names only
     "usage": {"claude": {"percent_used", "window"}} ,
     "pools": {"claude": {"room": bool | None, "why": "plain words"}},
     "repos": [{"key", "name"}],                    # keys, never URLs/paths
     "creds": {"aws_profiles": [...], "gh": bool, "docker": bool,
               "docker_running": bool, "gcloud": [...], "azure": bool,
               "kube": bool},
     "tools": ["nvcc", "cargo", ...],               # on PATH
     "rules": {"stays": [repo keys], "hints": {repo key: hint}},
     "sessions": {"total": n, "by_repo": {repo key: n}},
     "at": epoch}

**Never a secret.** Credentials are reported as NAMES only: the section
headers of ``~/.aws/config`` / ``~/.aws/credentials`` (the parser never
looks past a ``[header]`` line), ``gh auth status``'s exit code, whether a
docker CLI/socket exists, gcloud configuration FILE NAMES, whether an Azure
CLI folder exists. Repos are reported by key (``host/owner/repo``), which
``parse_remote`` builds without the URL's user/token part; local paths never
leave the device (``path:`` keys are dropped from the report).

Static parts (agents, tools, creds, repos) are re-probed every
:data:`STATIC_TTL` s, dynamic ones (headroom, GPU use, battery, seat) every
:data:`DYNAMIC_TTL` s. Every probe is a replaceable function in
:data:`PROBES` so tests feed fakes. Never raises.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Dict, List, Optional

REPORT_VERSION = 1
STATIC_TTL = 600.0
DYNAMIC_TTL = 20.0
#: "The person is sitting here": a local UI request within this many seconds.
SEAT_WINDOW = 600.0

#: Where WSL keeps the Windows driver's nvidia-smi (not on PATH by default).
WSL_NVIDIA_SMI = "/usr/lib/wsl/lib/nvidia-smi"

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"static": None, "static_at": 0.0, "dyn": None, "dyn_at": 0.0}
#: Last local (seat) UI request, epoch seconds.
_SEAT: Dict[str, float] = {"at": 0.0}


# --------------------------------------------------------------------------- #
# Pure parsers (tested with fake probe output)
# --------------------------------------------------------------------------- #
_AWS_HEADER = re.compile(r"^\s*\[\s*(?:profile\s+)?([A-Za-z0-9._@+-]{1,64})\s*\]\s*$")


def parse_aws_profiles(*texts: str) -> List[str]:
    """Profile NAMES from ``~/.aws/config`` / ``~/.aws/credentials`` text.
    Only ``[name]`` / ``[profile name]`` header lines are read; every other
    line (keys, tokens, regions) is skipped unread. ``sso-session`` and
    ``services`` blocks are not profiles."""
    names: List[str] = []
    for text in texts:
        for line in str(text or "").splitlines():
            if not line.lstrip().startswith("["):
                continue
            if re.match(r"^\s*\[\s*(sso-session|services)\s", line):
                continue
            m = _AWS_HEADER.match(line)
            if m and m.group(1) not in names:
                names.append(m.group(1))
    return sorted(names)[:50]


def parse_nvidia_smi(rc: Optional[int], out: str, err: str = "") -> Dict[str, Any]:
    """``nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu
    --format=csv,noheader,nounits`` → the ``gpu`` block.

    ``rc`` None = no nvidia-smi at all (no NVIDIA GPU known). A non-zero exit
    or no rows WITH the binary present = the GPU exists but is switched off
    (Windows "code 43", a disabled adapter, the driver not answering) — the
    owner's laptop on battery."""
    if rc is None:
        return {
            "present": False,
            "on": None,
            "kind": "",
            "devices": [],
            "why": "no NVIDIA driver",
        }
    devices = []
    if rc == 0:
        for line in str(out or "").splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2 or not parts[0]:
                continue

            def num(i: int) -> Optional[int]:
                try:
                    return int(float(parts[i]))
                except (IndexError, ValueError):
                    return None

            devices.append(
                {
                    "name": parts[0][:80],
                    "vram_mb": num(1),
                    "used_mb": num(2),
                    "util_pct": num(3),
                }
            )
    if devices:
        total = sum(d["vram_mb"] or 0 for d in devices)
        return {
            "present": True,
            "on": True,
            "kind": "nvidia",
            "devices": devices,
            "why": (
                "%s, %d GB" % (devices[0]["name"], round(total / 1024))
                if total
                else devices[0]["name"]
            ),
        }
    text = (str(err or "") + " " + str(out or "")).strip().lower()
    why = "the GPU is switched off"
    if "no devices were found" in text:
        why = "the NVIDIA driver is installed but the GPU is switched off"
    elif "failed" in text or "couldn't communicate" in text:
        why = "the NVIDIA driver is not answering (GPU switched off?)"
    return {"present": True, "on": False, "kind": "nvidia", "devices": [], "why": why}


def parse_system_profiler(doc: Any) -> Dict[str, Any]:
    """``system_profiler SPDisplaysDataType -json`` → the ``gpu`` block (Mac:
    Metal). Apple silicon shares RAM with the GPU, so ``vram_mb`` is None."""
    items = []
    if isinstance(doc, dict):
        items = doc.get("SPDisplaysDataType") or []
    devices = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("sppci_model") or it.get("_name") or "")[:80]
        metal = str(
            it.get("spdisplays_mtlgpufamilysupport") or it.get("spdisplays_metal") or ""
        )
        vram = str(it.get("spdisplays_vram") or it.get("spdisplays_vram_shared") or "")
        m = re.match(r"(\d+)\s*(GB|MB)", vram)
        vram_mb = (int(m.group(1)) * (1024 if m.group(2) == "GB" else 1)) if m else None
        if name:
            devices.append(
                {
                    "name": name,
                    "vram_mb": vram_mb,
                    "used_mb": None,
                    "util_pct": None,
                    "metal": bool(metal),
                }
            )
    if not devices:
        return {
            "present": False,
            "on": None,
            "kind": "",
            "devices": [],
            "why": "no GPU reported",
        }
    metal = any(d.get("metal") for d in devices)
    return {
        "present": True,
        "on": True,
        "kind": "metal" if metal else "other",
        "devices": devices,
        "why": devices[0]["name"] + (" (Metal)" if metal else ""),
    }


def parse_power_supply(entries: List[Dict[str, str]]) -> Dict[str, Any]:
    """``/sys/class/power_supply/*`` (each a dict of its ``type``,
    ``status``, ``online``, ``capacity`` files) → the ``power`` block."""
    battery = [
        e for e in entries if str(e.get("type", "")).strip().lower() == "battery"
    ]
    mains = [
        e
        for e in entries
        if str(e.get("type", "")).strip().lower() in ("mains", "usb", "ups")
    ]
    if not battery:
        return {
            "battery": False,
            "on_battery": False if entries else None,
            "percent": None,
        }
    b = battery[0]
    try:
        pct: Optional[int] = int(str(b.get("capacity", "")).strip())
    except ValueError:
        pct = None
    status = str(b.get("status", "")).strip().lower()
    on_batt: Optional[bool]
    if mains:
        on_batt = not any(str(m.get("online", "")).strip() == "1" for m in mains)
    elif status:
        on_batt = status == "discharging"
    else:
        on_batt = None
    return {"battery": True, "on_battery": on_batt, "percent": pct}


def parse_pmset(text: str) -> Dict[str, Any]:
    """``pmset -g batt`` (macOS) → the ``power`` block."""
    t = str(text or "")
    if "InternalBattery" not in t:
        return {
            "battery": False,
            "on_battery": False if "Power" in t else None,
            "percent": None,
        }
    m = re.search(r"(\d{1,3})%", t)
    return {
        "battery": True,
        "on_battery": "Battery Power" in t,
        "percent": int(m.group(1)) if m else None,
    }


def parse_win_battery(text: str) -> Dict[str, Any]:
    """PowerShell ``Get-CimInstance Win32_Battery`` → ``"<status>,<pct>"``
    (one line per battery; status 1 = discharging, 2 = on AC)."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return {"battery": False, "on_battery": False, "percent": None}
    status, _, pct = lines[0].partition(",")
    try:
        p: Optional[int] = int(pct)
    except ValueError:
        p = None
    return {"battery": True, "on_battery": status.strip() == "1", "percent": p}


def gcloud_configs(names: List[str]) -> List[str]:
    """gcloud configuration names from ``~/.config/gcloud/configurations``
    file names (``config_<name>``)."""
    out = []
    for n in names:
        if n.startswith("config_") and len(n) > 7:
            out.append(n[7:][:64])
    return sorted(out)[:20]


# --------------------------------------------------------------------------- #
# Probes (each replaceable; each never raises)
# --------------------------------------------------------------------------- #
def _run(argv: List[str], timeout: float = 6.0) -> tuple:
    try:
        cp = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
        return cp.returncode, cp.stdout or "", cp.stderr or ""
    except FileNotFoundError:
        return None, "", ""
    except (OSError, subprocess.TimeoutExpired) as err:
        return 1, "", str(err)


def _is_wsl() -> bool:
    try:
        from backend import osenv

        return bool(osenv.is_wsl())
    except Exception:  # noqa: BLE001
        return False


def probe_os() -> Dict[str, Any]:
    return {
        "system": platform.system().lower() or "unknown",
        "wsl": _is_wsl(),
        "arch": platform.machine().lower(),
    }


def probe_cores() -> int:
    try:
        from backend import cpu_pressure

        return int(cpu_pressure.cores())
    except Exception:  # noqa: BLE001
        return int(os.cpu_count() or 1)


def probe_ram_mb() -> Optional[int]:
    try:
        from backend import memory_pressure

        snap = memory_pressure.snapshot()
        host = snap.get("host") or {}
        total = host.get("total") or snap.get("total")
        return int(float(total) / (1024 * 1024)) if total else None
    except Exception:  # noqa: BLE001
        return None


def probe_gpu() -> Dict[str, Any]:
    system = platform.system().lower()
    if system == "darwin":
        rc, out, _ = _run(["system_profiler", "SPDisplaysDataType", "-json"], 15.0)
        try:
            return parse_system_profiler(json.loads(out) if rc == 0 else {})
        except ValueError:
            return parse_system_profiler({})
    binary = shutil.which("nvidia-smi")
    if not binary and os.path.exists(WSL_NVIDIA_SMI):
        binary = WSL_NVIDIA_SMI
    if not binary:
        return parse_nvidia_smi(None, "")
    rc, out, err = _run(
        [
            binary,
            "--query-gpu=name,memory.total,memory.used,utilization.gpu",
            "--format=csv,noheader,nounits",
        ]
    )
    return parse_nvidia_smi(1 if rc is None else rc, out, err)


def probe_power() -> Dict[str, Any]:
    # A sandboxed server (scripts/mfpreview) stands for a computer of its own:
    # read from the laptop it runs on, an unplugged one takes no automatic start.
    said = os.environ.get("MINDFLOCK_POWER", "").strip().lower()
    if said in ("ac", "battery"):
        on = said == "battery"
        return {"battery": on, "on_battery": on, "percent": None}
    system = platform.system().lower()
    if system == "darwin":
        rc, out, _ = _run(["pmset", "-g", "batt"])
        return parse_pmset(out if rc == 0 else "")
    root = "/sys/class/power_supply"
    entries: List[Dict[str, str]] = []
    try:
        for name in sorted(os.listdir(root))[:10]:
            e: Dict[str, str] = {}
            for f in ("type", "status", "online", "capacity"):
                try:
                    with open(os.path.join(root, name, f)) as fh:
                        e[f] = fh.read(64)
                except OSError:
                    pass
            entries.append(e)
    except OSError:
        entries = []
    got = parse_power_supply(entries)
    if got["battery"] or not _is_wsl():
        return got
    # WSL2 shows no battery of its own: ask Windows (slow — the static TTL).
    ps = shutil.which("powershell.exe")
    if not ps:
        return got
    rc, out, _ = _run(
        [
            ps,
            "-NoProfile",
            "-Command",
            'Get-CimInstance Win32_Battery | ForEach-Object { "$($_.BatteryStatus),$($_.EstimatedChargeRemaining)" }',
        ],
        10.0,
    )
    return parse_win_battery(out if rc == 0 else "")


def probe_agents() -> List[Dict[str, Any]]:
    try:
        from backend.web.core import setup_steps

        rows = setup_steps.provider_logins()
    except Exception:  # noqa: BLE001
        rows = []
    return [
        {
            "name": str(r.get("name")),
            "installed": bool(r.get("installed")),
            "signed_in": r.get("logged_in"),
        }
        for r in rows
        if r.get("installed")
    ][:60]


def probe_accounts() -> List[Dict[str, str]]:
    try:
        from backend.config.settings import load_settings

        s = load_settings()
        profiles = getattr(getattr(s, "auth_profiles", None), "profiles", None) or []
    except Exception:  # noqa: BLE001
        profiles = []
    out = []
    for p in profiles[:30]:
        out.append(
            {
                "id": str(getattr(p, "id", "") or "")[:64],
                "label": str(getattr(p, "label", "") or "")[:64],
                "provider": str(getattr(p, "provider", "") or "")[:32],
                "kind": str(getattr(p, "kind", "") or "")[:16],
            }
        )
    return out


def probe_usage() -> Dict[str, Any]:
    """Claude plan usage from the machine-wide shared reading (no fetch)."""
    try:
        from backend.providers import claude_usage_api

        doc = claude_usage_api._shared().load()
    except Exception:  # noqa: BLE001
        return {}
    reading = None
    for k in ("good", "reading", "last"):
        if isinstance(doc.get(k), dict):
            reading = doc[k]
            break
    if reading is None and "percent_used" in doc:
        reading = doc
    if not isinstance(reading, dict) or reading.get("percent_used") is None:
        return {}
    try:
        pct = float(reading.get("percent_used"))
    except (TypeError, ValueError):
        return {}
    return {
        "claude": {
            "percent_used": round(pct, 1),
            "window": str(reading.get("window_kind") or ""),
        }
    }


#: An account id no pool holds: asking the pool's chooser for the account
#: after THIS one walks the whole pool from the top, with no "same login".
_ROOM_PROBE_ID = "placement-room-check"
#: What ruled an account out (profile_home's causes), in words.
_POOL_CAUSE = {
    "limit": "at its limit",
    "signed_out": "signed out",
    "left_out": "left out of rotation",
    "kept": "kept for sessions you start",
    "same_login": "the same login",
}


def _signed_in_elsewhere(agent: str) -> bool:
    """Whether ``agent`` is signed in here some way its pool can't hold (an
    API key, a cloud's login): what :func:`probe_agents` reports of it."""
    return any(r["name"] == agent and r["signed_in"] is True for r in probe_agents())


def probe_pools() -> Dict[str, Any]:
    """Per agent with an account pool here: could an AUTOMATIC session start
    on one of its accounts now (``room``), and if not, why — what another
    device reads before moving a session here (SPEC §13.1 "Where it goes":
    the agent signed in with pool room). Read through the pool's own chooser
    (profile_home.limit_swap_target, which changes nothing). ``room`` is
    None when the pool couldn't be checked: unknown counts as room."""
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    out: Dict[str, Any] = {}
    for agent in ap.POOL_AGENTS:
        if ph.spec_for(agent) is None or ap.pool(agent) is None:
            continue
        got = ph.limit_swap_target(agent, _ROOM_PROBE_ID, automatic=True)
        if got.get("profile_id"):
            out[agent] = {"room": True, "why": ""}
            continue
        if str(got.get("reason") or "").startswith("Couldn't check"):
            out[agent] = {"room": None, "why": ""}
            continue
        causes = sorted(
            {_POOL_CAUSE.get(c, c) for c in (got.get("skipped") or {}).values()}
        )
        if not causes and _signed_in_elsewhere(agent):
            # No account in the pool, yet the agent is signed in: with an API
            # key, a cloud's login, a helper. No quota to read, so not known.
            out[agent] = {"room": None, "why": ""}
            continue
        if not causes:
            why = "no account is signed in"
        elif len(causes) == 1:
            why = "every account is " + causes[0]
        else:
            why = "each account is " + ", ".join(causes[:-1]) + " or " + causes[-1]
        out[agent] = {"room": False, "why": why}
    return out


def probe_repos() -> List[Dict[str, str]]:
    """Repo KEYS of the checkouts this device knows (recent sessions' repos,
    the launch folder, the depth-1 sweep). Paths never leave the device."""
    from backend.web.core import placement_store as _store

    try:
        from backend.web.core.repo_picker import suggest_repos

        recent: List[str] = []
        try:
            from backend.web import server as _srv

            recent = list(_srv._recent_repo_paths())
        except Exception:  # noqa: BLE001
            recent = []
        rows = suggest_repos(recent_paths=recent, cwd=os.getcwd(), limit=60)
    except Exception:  # noqa: BLE001
        rows = []
    out: List[Dict[str, str]] = []
    seen = set()
    for r in rows:
        p = str((r or {}).get("path") or "")
        if not p:
            continue
        key = _store.repo_key_for_path(p)
        if not key or key.startswith("path:") or key in seen:
            continue
        seen.add(key)
        out.append({"key": key, "name": os.path.basename(p.rstrip("/")) or key})
    return out


def probe_creds() -> Dict[str, Any]:
    home = os.path.expanduser("~")
    texts = []
    for f in ("config", "credentials"):
        p = os.path.join(
            os.environ.get("AWS_CONFIG_DIR", os.path.join(home, ".aws")), f
        )
        try:
            # Read line by line; parse_aws_profiles only keeps [headers].
            with open(p, encoding="utf-8", errors="replace") as fh:
                texts.append("".join(ln for ln in fh if ln.lstrip().startswith("[")))
        except OSError:
            pass
    gh = False
    if shutil.which("gh"):
        rc, _, _ = _run(["gh", "auth", "status", "--hostname", "github.com"], 8.0)
        gh = rc == 0
    docker = bool(shutil.which("docker"))
    docker_running = docker and (
        os.path.exists("/var/run/docker.sock")
        or os.path.exists(os.path.join(home, ".docker", "run", "docker.sock"))
    )
    try:
        gnames = os.listdir(os.path.join(home, ".config", "gcloud", "configurations"))
    except OSError:
        gnames = []
    return {
        "aws_profiles": parse_aws_profiles(*texts),
        "gh": gh,
        "docker": docker,
        "docker_running": bool(docker_running),
        "gcloud": gcloud_configs(gnames) if shutil.which("gcloud") else [],
        "azure": bool(shutil.which("az"))
        and os.path.isdir(os.path.join(home, ".azure")),
        "kube": bool(shutil.which("kubectl"))
        and os.path.exists(os.path.join(home, ".kube", "config")),
    }


#: Tools whose presence says something about what a device can do.
TOOLS = (
    "nvcc",
    "python3",
    "node",
    "cargo",
    "go",
    "java",
    "docker",
    "terraform",
    "xcodebuild",
    "uv",
)


def probe_tools() -> List[str]:
    return [t for t in TOOLS if shutil.which(t)]


def note_seat_request() -> None:
    """A person's own UI asked this server something from this machine."""
    _SEAT["at"] = time.time()


def probe_seat(mode: str) -> Dict[str, Any]:
    if mode == "yes":
        return {"here": True, "why": "set as the computer you sit at"}
    if mode == "no":
        return {"here": False, "why": "set as not the computer you sit at"}
    age = time.time() - _SEAT["at"]
    if _SEAT["at"] and age < SEAT_WINDOW:
        return {
            "here": True,
            "why": "used from this computer %d min ago" % max(1, int(age // 60)),
        }
    return {
        "here": False,
        "why": "no use from this computer in the last %d min" % int(SEAT_WINDOW // 60),
    }


def probe_sessions() -> Dict[str, Any]:
    """This device's own live sessions, counted per repo key (topic)."""
    from backend.web.core import placement_store as _store

    by_repo: Dict[str, int] = {}
    total = 0
    try:
        from backend.web import server as _srv

        insts = list(_srv.ENGINE.instances.items())
    except Exception:  # noqa: BLE001
        insts = []
    paths: Dict[str, str] = {}
    for title, inst in insts:
        if "::" in str(title):
            continue
        total += 1
        try:
            p = str(getattr(inst, "Path", "") or "")
        except Exception:  # noqa: BLE001
            p = ""
        if not p:
            continue
        key = paths.get(p)
        if key is None:
            key = _store.repo_key_for_path(p)
            paths[p] = key
        if key and not key.startswith("path:"):
            by_repo[key] = by_repo.get(key, 0) + 1
    return {"total": total, "by_repo": by_repo}


def probe_identity() -> Dict[str, str]:
    try:
        from backend.web.core import remote as _remote

        ident = _remote.self_identity()
        return {
            "device": str(ident.get("key") or ""),
            "host": str(ident.get("host") or ""),
        }
    except Exception:  # noqa: BLE001
        import socket

        h = socket.gethostname()
        return {"device": h.lower(), "host": h}


def probe_headroom() -> Dict[str, Any]:
    from backend.web.core import placement_headroom

    return placement_headroom.headroom()


PROBES: Dict[str, Callable[..., Any]] = {
    "os": probe_os,
    "cores": probe_cores,
    "ram_mb": probe_ram_mb,
    "gpu": probe_gpu,
    "power": probe_power,
    "agents": probe_agents,
    "accounts": probe_accounts,
    "usage": probe_usage,
    "pools": probe_pools,
    "repos": probe_repos,
    "creds": probe_creds,
    "tools": probe_tools,
    "seat": probe_seat,
    "sessions": probe_sessions,
    "identity": probe_identity,
    "headroom": probe_headroom,
}

_STATIC = ("os", "cores", "agents", "accounts", "repos", "creds", "tools", "power")
_DYNAMIC = ("ram_mb", "gpu", "usage", "pools", "sessions", "headroom")


def _safe(name: str, *args: Any) -> Any:
    try:
        return PROBES[name](*args)
    except Exception:  # noqa: BLE001 — one probe never sinks the report
        return None


def _rules(store: Dict[str, Any]) -> Dict[str, Any]:
    """What this device says about repos to the others: the keys whose data
    stays here, and every repo's hints (no paths: ``path:`` keys stay home)."""
    stays = []
    hints: Dict[str, Any] = {}
    for key, rule in (store.get("repos") or {}).items():
        if key.startswith("path:"):
            continue
        if rule.get("stays"):
            stays.append(key)
        h = {
            k: rule.get(k)
            for k in ("gpu", "heavy", "creds", "pin", "prefer")
            if rule.get(k)
        }
        if h:
            hints[key] = h
    return {"stays": sorted(stays), "hints": hints}


def collect(*, fresh: bool = False) -> Dict[str, Any]:
    """The report now (cached per part; ``fresh`` re-probes everything)."""
    from backend.web.core import placement_store as _store

    now = time.time()
    store = _store.load()
    with _LOCK:
        static = _CACHE["static"]
        static_due = fresh or static is None or now - _CACHE["static_at"] > STATIC_TTL
        dyn = _CACHE["dyn"]
        dyn_due = fresh or dyn is None or now - _CACHE["dyn_at"] > DYNAMIC_TTL
    if static_due:
        static = {k: _safe(k) for k in _STATIC}
        with _LOCK:
            _CACHE.update(static=static, static_at=now)
    if dyn_due:
        dyn = {k: _safe(k) for k in _DYNAMIC}
        with _LOCK:
            _CACHE.update(dyn=dyn, dyn_at=now)
    ident = _safe("identity") or {}
    seat = _safe("seat", store.get("seat") or "auto") or {"here": False, "why": ""}
    static = static or {}
    dyn = dyn or {}
    return {
        "v": REPORT_VERSION,
        "device": ident.get("device", ""),
        "host": ident.get("host", ""),
        "label": store.get("label") or "",
        "tags": list(store.get("tags") or []),
        "os": static.get("os") or {},
        "cpu": {"cores": static.get("cores")},
        "ram_mb": dyn.get("ram_mb"),
        "headroom": dyn.get("headroom") or {},
        "gpu": dyn.get("gpu")
        or {"present": False, "on": None, "kind": "", "devices": [], "why": ""},
        "power": static.get("power")
        or {"battery": False, "on_battery": None, "percent": None},
        "seat": seat,
        "agents": static.get("agents") or [],
        "accounts": static.get("accounts") or [],
        "usage": dyn.get("usage") or {},
        "pools": dyn.get("pools") or {},
        "repos": static.get("repos") or [],
        "creds": static.get("creds") or {},
        "tools": static.get("tools") or [],
        "rules": _rules(store),
        "sessions": dyn.get("sessions") or {"total": 0, "by_repo": {}},
        "auto": store.get("auto") or "on",
        # What a start forwarded here may carry (core.placement_apply
        # STARTS): its route, a ticket, a ticket's effort level and launch
        # flags. An older MindFlock lists none (or fewer), and is never sent
        # what it does not list.
        "starts": _starts(),
        "at": now,
    }


def _starts() -> list:
    from backend.web.core.placement_apply import STARTS

    return list(STARTS)


def _reset_for_tests() -> None:
    with _LOCK:
        _CACHE.update(static=None, static_at=0.0, dyn=None, dyn_at=0.0)
    _SEAT["at"] = 0.0
