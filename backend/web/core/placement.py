"""Where should a task run? Automatic placement across your devices
(docs/placement.md "Scoring").

Pure functions over capability reports (:mod:`placement_caps` for this
device, :mod:`placement_exchange` for the others):

* :func:`infer_needs` — what a task needs, from its prompt, its repo and the
  repo's hints (per repo, :mod:`placement_store`; or said by another device
  in its report) plus any per-session hints the caller passes.
* :func:`decide` — hard constraints first (the repo is there, the
  credentials are there, a GPU if needed, the agent is installed and signed
  in, nothing pinned elsewhere, the device answering), then a score: CPU and
  memory headroom, heavy work kept OFF the device the person sits at when
  another qualifies, same-repo sessions grouped, battery, GPU on vs off,
  link speed for interactive work. The answer carries ONE sentence of why
  ("Auto → ML-Rig-2023: has a GPU, 22 GB free") and every candidate's
  score and exclusion, for the Devices view and the decision log.
* :func:`where` — the in-process entry fair-share's admission (and every
  start path) calls: ``None`` when there is only one device to choose from.

Never raises from :func:`where`; :func:`decide` is total over its inputs.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

#: A remote device must beat this device by this many points to be picked:
#: moving work has a cost (a fetch, a slower link) and flapping is worse.
MARGIN = 6.0

#: Per-signal points. Kept here, named, so a test can pin each one.
W_CORE = 2.5  # per free core, up to CORE_CAP
CORE_CAP = 8.0
W_GB = 1.2  # per free GB, up to GB_CAP
GB_CAP = 24.0
P_CPU_BUSY = -6.0
P_CPU_OVERLOADED = -18.0
P_NO_ROOM = -14.0
P_SEAT_HEAVY = -22.0
P_SEAT_BACKGROUND = -10.0
P_BATTERY = -10.0
P_BATTERY_HEAVY = -18.0
P_BATTERY_LOW = -8.0
B_GPU_ON = 14.0
P_GPU_OFF = -16.0
W_TOPIC = 4.0  # per live session of the same repo, up to TOPIC_CAP
TOPIC_CAP = 12.0
B_PREFER = 15.0
B_HERE = 2.0
P_SLOW_LINK = -8.0
P_VERY_SLOW_LINK = -16.0
P_USAGE_HIGH = -10.0

SLOW_MS = 300
VERY_SLOW_MS = 1000

# --------------------------------------------------------------------------- #
# What a task needs
# --------------------------------------------------------------------------- #
_GPU_RE = re.compile(
    r"\b(gpu|cuda|nvidia|vram|train(?:ing)?\s+(?:a|the|our)?\s*(?:model|network|net|policy)|"
    r"fine[- ]?tun\w*|pytorch|torch\b|jax\b|tensorflow|inference\s+(?:on|with)|"
    r"llm\s+inference|stable\s+diffusion|lora\b|rl\s+training|run\s+the\s+model)",
    re.IGNORECASE,
)
_HEAVY_RE = re.compile(
    r"\b(build\s+(?:the\s+)?(?:whole|full|entire|release|docker)|full\s+test\s+suite|"
    r"run\s+(?:all|the\s+whole|the\s+full|every)\s+tests?|test\s+suite|benchmark\w*|"
    r"compile|docker\s+build|rebuild|profil(?:e|ing)|load\s+test|e2e|end[- ]to[- ]end|"
    r"bisect|train\w*|transcod\w*|index\s+the)",
    re.IGNORECASE,
)
_AWS_RE = re.compile(
    r"\b(aws|s3\b|lambda\b|cloudformation|ec2\b|boto3?|dynamodb|ecs\b|eks\b|sqs\b|iam\b)",
    re.IGNORECASE,
)
_AWS_PROFILE_RE = re.compile(
    r"(?:\baws[_ -]?profile|--profile)[=\s]+([A-Za-z0-9._@+-]{1,64})", re.IGNORECASE
)
_GH_RE = re.compile(
    r"\b(open\s+a\s+pr|pull\s+request|gh\s+pr|github\s+issue)", re.IGNORECASE
)
_DOCKER_RE = re.compile(r"\b(docker|container|compose\s+up)", re.IGNORECASE)
_GCLOUD_RE = re.compile(r"\b(gcloud|gcp\b|bigquery|google\s+cloud)", re.IGNORECASE)
_AZURE_RE = re.compile(r"\b(azure|az\s+\w+)", re.IGNORECASE)
_KUBE_RE = re.compile(r"\b(kubectl|kubernetes|k8s|helm\b)", re.IGNORECASE)


def infer_needs(
    prompt: str = "",
    *,
    repo: str = "",
    repo_name: str = "",
    general: bool = False,
    program: str = "",
    interactive: bool = True,
    rule: Optional[Dict[str, Any]] = None,
    hints: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """The task's needs: ``{repo, repo_name, general, program, gpu, heavy,
    creds, interactive, pin, prefer, why}``. ``rule`` is the repo's own hint
    (placement_store / a peer's report), ``hints`` the caller's per-session
    ones (``{gpu, heavy, creds, device}``) — both win over the words."""
    text = str(prompt or "")
    rule = rule or {}
    hints = hints or {}
    why: List[str] = []
    gpu = bool(_GPU_RE.search(text))
    if gpu:
        why.append("the task mentions GPU work")
    heavy = bool(_HEAVY_RE.search(text)) or gpu
    if heavy and not gpu:
        why.append("the task sounds CPU-heavy")
    creds: List[str] = []
    if _AWS_RE.search(text):
        m = _AWS_PROFILE_RE.search(text)
        creds.append("aws:" + m.group(1) if m else "aws")
    if _GH_RE.search(text):
        creds.append("gh")
    if _DOCKER_RE.search(text):
        creds.append("docker")
    if _GCLOUD_RE.search(text):
        creds.append("gcloud")
    if _AZURE_RE.search(text):
        creds.append("azure")
    if _KUBE_RE.search(text):
        creds.append("kube")
    if creds:
        why.append("it needs " + ", ".join(creds))
    for src, label in ((rule, "the repo's hint"), (hints, "you said so")):
        if src.get("gpu") and not gpu:
            gpu = heavy = True
            why.append("GPU: " + label)
        if src.get("heavy") and not heavy:
            heavy = True
            why.append("heavy: " + label)
        for c in src.get("creds") or []:
            if c not in creds:
                creds.append(str(c))
    pin = str(hints.get("device") or rule.get("pin") or "").strip().lower()
    return {
        "repo": str(repo or ""),
        "repo_name": str(repo_name or ""),
        "general": bool(general),
        "program": str(program or ""),
        "gpu": gpu,
        "heavy": heavy,
        "creds": creds,
        "interactive": bool(interactive),
        "pin": pin,
        "prefer": str(rule.get("prefer") or "").strip().lower(),
        "why": why,
    }


# --------------------------------------------------------------------------- #
# Constraints and score
# --------------------------------------------------------------------------- #
def name_of(c: Dict[str, Any]) -> str:
    rep = c.get("report") or {}
    return str(rep.get("label") or rep.get("host") or c.get("device") or "this device")


def has_cred(rep: Dict[str, Any], cred: str) -> bool:
    """Whether the report's credential NAMES cover ``cred``."""
    kind, _, name = str(cred).partition(":")
    creds = rep.get("creds") or {}
    tags = [str(t).lower() for t in rep.get("tags") or []]
    if kind == "aws":
        profiles = creds.get("aws_profiles") or []
        return (name in profiles) if name else bool(profiles)
    if kind == "gh":
        return bool(creds.get("gh"))
    if kind == "docker":
        return bool(creds.get("docker_running") or creds.get("docker"))
    if kind == "gcloud":
        g = creds.get("gcloud") or []
        return (name in g) if name else bool(g)
    if kind == "azure":
        return bool(creds.get("azure"))
    if kind == "kube":
        return bool(creds.get("kube"))
    # vpn:<x>, tag:<x>, anything else: a person-set tag says the device has it.
    want = str(cred).lower()
    return want in tags or (kind == "tag" and name.lower() in tags)


def _agent_ok(rep: Dict[str, Any], program: str) -> Tuple[bool, str]:
    if not program:
        return True, ""
    for a in rep.get("agents") or []:
        if a.get("name") == program:
            if a.get("signed_in") is False:
                return False, "%s is not signed in there" % program
            return True, ""
    return False, "%s is not installed there" % program


def _stays_owner(task: Dict[str, Any], cands: List[Dict[str, Any]]) -> str:
    """THIS device, when its OWN rules keep ``task``'s repo here; else "".
    Only this device's rules decide its choices: a peer's "stays" is about
    work on the peer (it does not send that repo's work away), so it never
    excludes this device nor pulls work over there."""
    repo = task.get("repo") or ""
    if not repo:
        return ""
    for c in cands:
        if not c.get("here"):
            continue
        if repo in ((c.get("report") or {}).get("rules") or {}).get("stays", []):
            return str(c.get("device") or "")
    return ""


def constraints(task: Dict[str, Any], c: Dict[str, Any], stays_owner: str = "") -> str:
    """Why ``c`` cannot take ``task`` ("" = it can). Hard rules only."""
    rep = c.get("report") or {}
    here = bool(c.get("here"))
    dev = str(c.get("device") or "")
    if not here:
        if not c.get("linked", True):
            return "is not one of your linked devices"
        kept = str(task.get("kept_here") or "")
        if kept:
            return "can't take it: %s" % kept
        if not c.get("supported", True):
            return "runs an older MindFlock without capability reports"
        if c.get("stale"):
            return "is offline or not answering"
        if rep.get("auto") == "off":
            return "takes no automatic placements"
    pin = task.get("pin") or ""
    if pin:
        if pin == "here":
            if not here:
                return "the repo is pinned to the device you start it from"
        elif pin != dev and not (here and pin in ("", dev)):
            return "the repo is pinned to %s" % pin
    if stays_owner and stays_owner != dev:
        return "the repo's data stays on %s" % stays_owner
    if task.get("repo") and not task.get("general") and not here:
        keys = {r.get("key") for r in rep.get("repos") or []}
        if task["repo"] not in keys:
            return "has no checkout of %s" % (task.get("repo_name") or task["repo"])
    ok, why = _agent_ok(rep, task.get("program") or "")
    if not ok:
        return why
    for cred in task.get("creds") or []:
        if not has_cred(rep, cred):
            return "has no %s credentials" % cred
    if task.get("gpu"):
        gpu = rep.get("gpu") or {}
        if not gpu.get("present"):
            return "has no GPU"
    return ""


def score(
    task: Dict[str, Any], c: Dict[str, Any]
) -> Tuple[float, List[Tuple[float, str]]]:
    """``(points, factors)`` for an eligible candidate; each factor is
    ``(points, plain words)`` — what the reason sentence is built from."""
    rep = c.get("report") or {}
    here = bool(c.get("here"))
    name = name_of(c)
    f: List[Tuple[float, str]] = []
    h = rep.get("headroom") or {}
    cpu = h.get("cpu") or {}
    mem = h.get("memory") or {}
    fc = cpu.get("free_cores")
    if isinstance(fc, (int, float)):
        f.append(
            (W_CORE * min(float(fc), CORE_CAP), "%g free cores" % round(float(fc)))
        )
    lvl = cpu.get("level")
    if lvl == "busy":
        f.append((P_CPU_BUSY, "its CPU is busy"))
    elif lvl == "overloaded":
        f.append((P_CPU_OVERLOADED, "its CPU is overloaded"))
    free_mb = mem.get("free_mb")
    if isinstance(free_mb, (int, float)):
        gb = max(0.0, (float(free_mb) - float(mem.get("reserve_mb") or 0)) / 1024.0)
        f.append((W_GB * min(gb, GB_CAP), "%d GB free" % round(gb)))
    if h.get("room_for") == 0:
        f.append((P_NO_ROOM, "no room for another session there now"))
    seat = (rep.get("seat") or {}).get("here")
    if seat and task.get("heavy"):
        f.append((P_SEAT_HEAVY, "keeps heavy work off %s, where you are" % name))
    elif seat and not task.get("interactive", True):
        f.append(
            (P_SEAT_BACKGROUND, "keeps background work off %s, where you are" % name)
        )
    power = rep.get("power") or {}
    if power.get("on_battery"):
        f.append(
            (
                P_BATTERY_HEAVY if task.get("heavy") else P_BATTERY,
                "%s is on battery" % name,
            )
        )
        pct = power.get("percent")
        if isinstance(pct, (int, float)) and pct < 25:
            f.append((P_BATTERY_LOW, "its battery is at %d%%" % pct))
    if task.get("gpu"):
        gpu = rep.get("gpu") or {}
        if gpu.get("on"):
            vram = sum((d.get("vram_mb") or 0) for d in gpu.get("devices") or [])
            f.append(
                (
                    B_GPU_ON,
                    "has a GPU" + (" (%d GB)" % round(vram / 1024) if vram else ""),
                )
            )
        else:
            f.append((P_GPU_OFF, "its GPU is switched off — turn it on first"))
    repo = task.get("repo") or ""
    if repo:
        n = int(((rep.get("sessions") or {}).get("by_repo") or {}).get(repo) or 0)
        if n:
            f.append(
                (
                    min(W_TOPIC * n, TOPIC_CAP),
                    "already runs %d session%s of %s"
                    % (n, "" if n == 1 else "s", task.get("repo_name") or "this repo"),
                )
            )
    if task.get("prefer") and task["prefer"] == c.get("device"):
        f.append((B_PREFER, "the repo prefers it"))
    if here:
        f.append((B_HERE, "no transfer needed"))
    else:
        rtt = c.get("rtt_ms")
        if task.get("interactive", True) and isinstance(rtt, (int, float)):
            if rtt > VERY_SLOW_MS:
                f.append((P_VERY_SLOW_LINK, "its link is very slow (%d ms)" % rtt))
            elif rtt > SLOW_MS:
                f.append((P_SLOW_LINK, "its link is slow (%d ms)" % rtt))
    prog = task.get("program") or ""
    if prog == "claude":
        pct = ((rep.get("usage") or {}).get("claude") or {}).get("percent_used")
        if isinstance(pct, (int, float)) and pct >= 90:
            f.append((P_USAGE_HIGH, "its Claude plan is %d%% used" % pct))
    return round(sum(p for p, _ in f), 1), f


def _reason_words(
    win: Dict[str, Any], here_c: Optional[Dict[str, Any]], task: Dict[str, Any]
) -> str:
    """The short why: the winner's two best positive factors, plus the
    sitting-here or battery penalty that pushed work away from this device."""
    # What makes the winner DIFFERENT leads (a GPU, its sessions of the repo,
    # a preference); plain headroom follows.
    distinct = ("has a GPU", "already runs", "the repo prefers")
    pos = sorted(
        # A factor worth naming: "0 free cores" scores a little, says nothing.
        (x for x in win["factors"] if x[0] >= 2.0 and x[1] != "no transfer needed"),
        key=lambda x: (not x[1].startswith(distinct), -x[0]),
    )
    parts = [w for _, w in pos[:2]]
    if here_c is not None and not win.get("here"):
        for p, w in sorted(here_c.get("factors") or [], key=lambda x: x[0]):
            if p < 0 and (
                "where you are" in w or "on battery" in w or "overloaded" in w
            ):
                parts.append(w)
                break
    if not parts:
        if win.get("here"):
            return "no other device does better"
        return "the best fit"
    return ", ".join(parts)


def decide(task: Dict[str, Any], cands: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Pick a device for ``task`` among ``cands`` (each ``{device, here,
    report, rtt_ms, stale, supported}``; exactly one should be ``here``).

    → ``{"device": key, "here": bool, "label", "reason": "Auto → X: …",
    "why": the part after the colon, "needs": task, "candidates": [{device,
    label, here, eligible, excluded, score, factors}], "blocked": bool}``.
    ``blocked``: no device qualifies at all (the answer is then this device,
    with the exclusion as the reason)."""
    owner = _stays_owner(task, cands)
    rows = []
    for c in cands:
        why = constraints(task, c, owner)
        row = {
            "device": str(c.get("device") or ""),
            "label": name_of(c),
            "here": bool(c.get("here")),
            "eligible": not why,
            "excluded": why,
            "score": None,
            "factors": [],
        }
        if not why:
            row["score"], row["factors"] = score(task, c)
        rows.append(row)
    here_row = next((r for r in rows if r["here"]), None)
    eligible = [r for r in rows if r["eligible"]]
    blocked = not eligible
    if blocked:
        win = here_row or (
            rows[0]
            if rows
            else {"device": "", "label": "this device", "here": True, "factors": []}
        )
        why = "no device qualifies: " + "; ".join(
            "%s %s" % (r["label"], r["excluded"]) for r in rows if r["excluded"]
        )
    else:
        eligible.sort(key=lambda r: (-(r["score"] or 0), not r["here"], r["device"]))
        win = eligible[0]
        if here_row is not None and here_row["eligible"] and not win["here"]:
            if (win["score"] or 0) - (here_row["score"] or 0) < MARGIN:
                win = here_row
        why = _reason_words(
            win, here_row if here_row and here_row["eligible"] else here_row, task
        )
        if not win["here"] and here_row is not None and not here_row["eligible"]:
            why = (
                "%s %s; %s" % (here_row["label"], here_row["excluded"], why)
                if why
                else here_row["excluded"]
            )
    kept = str(task.get("kept_here") or "")
    if kept and not blocked and win.get("here"):
        why = kept  # the one reason that decided it
    label = "this device" if win.get("here") else win["label"]
    out = {
        "device": "" if win.get("here") else win["device"],
        "here": bool(win.get("here")),
        "label": win["label"],
        "reason": "Auto → %s: %s" % (label, why),
        "why": why,
        "needs": task,
        "candidates": rows,
        "blocked": blocked,
    }
    if kept:
        out["kept_here"] = kept
    return out


# --------------------------------------------------------------------------- #
# The live entry point
# --------------------------------------------------------------------------- #
def candidates() -> List[Dict[str, Any]]:
    """This device (its report now) plus every exchanged peer."""
    from backend.web.core import placement_caps as _caps
    from backend.web.core import placement_exchange as _ex

    here = _caps.collect()
    out = [
        {
            "device": here.get("device", ""),
            "here": True,
            "report": here,
            "rtt_ms": 0,
            "stale": False,
            "supported": True,
        }
    ]
    for key, e in _ex.peers().items():
        if key == here.get("device"):
            continue
        out.append(
            {
                "device": key,
                "here": False,
                "report": e.get("report") or {"host": e.get("host") or key},
                "rtt_ms": e.get("rtt_ms"),
                "stale": bool(e.get("stale")),
                "supported": e.get("supported", True),
                # Checked at every decision, not just at the exchange tick:
                # a device unlinked since is never a candidate.
                "linked": _ex.is_linked_key(key),
            }
        )
    return out


def reachable_count(cands: Optional[List[Dict[str, Any]]] = None) -> int:
    cands = candidates() if cands is None else cands
    return sum(
        1
        for c in cands
        if c.get("here") or (not c.get("stale") and c.get("supported", True))
    )


def repo_rule_for(repo: str, cands: List[Dict[str, Any]]) -> Dict[str, Any]:
    """THIS device's rule for ``repo`` (pins, hints, preference), or {}.
    A peer's hints never steer this device's choices: each device's rules
    apply to the work started there (``cands`` is kept for the callers)."""
    from backend.web.core import placement_store as _store

    own = _store.repo_rule(repo) if repo else None
    return dict(own) if own else {}


def task_for(
    payload: Dict[str, Any], cands: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """A create payload (``prompt``, ``repo_path``/``repo``, ``general``,
    ``program``, ``placement_hints``, ``spawned``) → its needs. Blocking (a
    git config read for the repo key)."""
    from backend.web.core import placement_store as _store
    import os

    cands = candidates() if cands is None else cands
    repo = str(payload.get("repo") or "")
    path = str(payload.get("repo_path") or "")
    if not repo and path:
        repo = _store.repo_key_for_path(path)
    name = (
        os.path.basename(path.rstrip("/"))
        if path
        else (repo.rsplit("/", 1)[-1] if repo else "")
    )
    hints = (
        payload.get("placement_hints")
        if isinstance(payload.get("placement_hints"), dict)
        else {}
    )
    needs = infer_needs(
        str(payload.get("prompt") or ""),
        repo=repo,
        repo_name=name,
        general=bool(payload.get("general")),
        program=str(payload.get("program") or ""),
        interactive=not bool(payload.get("spawned"))
        and not bool(payload.get("background")),
        rule=repo_rule_for(repo, cands),
        hints=hints,
    )
    # Every path that decides goes through here (the create, the New
    # dialog's line, spawn_session(device="auto"), the gate): what the
    # create asked for that only this device can honour keeps it here.
    kept = asked_here(payload)
    if kept:
        needs["kept_here"] = kept
    return needs


#: What a create asked for that only THIS device can honour (its branches,
#: its folder, its accounts, its flags, its fences): Auto keeps such a start
#: here and says why, rather than forward it without them.
_ASKED_HERE = (
    ("continue_branch", "it continues a branch of this checkout"),
    ("base_ref", "it starts from a branch you picked here"),
    ("base_branch", "it starts from a branch you picked here"),
    ("in_place", "it works in this folder itself"),
    ("init_repo", "it makes a new repository here"),
    ("provisioned", "it is a provisioned session"),
    ("fence", "it has a fence (red zones) set here"),
    ("only", "it has a fence (red zones) set here"),
    ("keep_out", "it has a fence (red zones) set here"),
    ("playbook", "it runs a playbook from here"),
    ("launch_args", "it has launch flags for this device"),
    ("extra_launch_args", "it has launch flags for this device"),
    ("profile_id", "it uses an account picked here"),
    ("profile_model", "it uses a model picked here"),
)


def asked_here(payload: Dict[str, Any]) -> str:
    """Why ``payload`` must start on this device ("" = it may go anywhere):
    the first thing it asked for that only this device can honour."""
    for key, why in _ASKED_HERE:
        v = payload.get(key)
        if v not in (None, "", False, [], {}, ()):
            return why
    return ""


def advise(task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Where should this new task run? ``task`` is a create payload or an
    already-inferred needs dict → the decision, or ``None`` when Auto is off
    here or there is only one device to choose from (the caller then just
    runs it locally). Decides only; starts nothing. Never raises; no network
    (it reads the exchanged reports)."""
    try:
        from backend.web.core import placement_store as _store

        if _store.load().get("auto") == "off":
            return None
        cands = candidates()
        if reachable_count(cands) < 2:
            return None
        is_needs = "heavy" in task and "creds" in task
        needs = task if is_needs else task_for(task, cands)
        return decide(needs, cands)
    except Exception:  # noqa: BLE001 — placement never blocks a start
        return None


#: Titles placement took from the gate whose forward failed: started here
#: instead, and never offered again (no gate → where → gate loop).
_GATE_DECLINED: Dict[str, float] = {}


def _gate_payload(task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The create payload inside fair-share's gate task, when it carries one
    as plain data (``creates`` / ``args`` / ``payload``)."""
    for k in ("payload", "creates", "args"):
        v = task.get(k)
        if isinstance(v, dict) and (
            "prompt" in v or "repo_path" in v or "general" in v
        ):
            return dict(v)
    return None


def where(task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """fair-share's question from its launch gate, asked only when an
    AUTOMATIC start would queue on this machine for lack of room: should it
    run elsewhere? ``None`` = no, queue it here. ``{"device", "reason"}`` =
    placement TOOK the start and launches it on that device itself (the gate
    then launches nothing). Taken only when the task carries its create
    payload as data, has no local parent (a worker stays with its lead), and
    another device clearly does better. Never raises; never blocks (the
    forward runs on the server loop)."""
    import time as _time

    try:
        payload = _gate_payload(task or {})
        title = str((task or {}).get("title") or (payload or {}).get("title") or "")
        if payload is None or payload.get("parent") or (task or {}).get("parent"):
            return None
        if title and _time.time() - _GATE_DECLINED.get(title, 0.0) < 3600:
            return None
        # The gate only asks about AUTOMATIC starts: nobody is typing into
        # it, so it is scored as unattended work (link speed matters less).
        decision = advise(dict(payload, spawned=True))
        if not decision or decision.get("here") or decision.get("blocked"):
            return None
        from backend.web.core import placement_apply as _apply

        if not _apply.launch_elsewhere(
            payload,
            decision,
            on_fail=lambda: _GATE_DECLINED.__setitem__(title, _time.time()),
        ):
            return None
        return {"device": decision["device"], "reason": decision["reason"]}
    except Exception:  # noqa: BLE001
        return None


def offer_offload(heavy: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """fair-share's call when this machine stays overloaded: ``heavy`` are
    background sessions at a turn boundary. Placement decides whether and
    where to move each (:mod:`placement_offload`). Returns the proposals it
    made (``[{title, device, reason, mode}]``). Never raises."""
    try:
        from backend.web.core import placement_offload as _off

        return _off.consider(heavy)
    except Exception:  # noqa: BLE001
        return []
