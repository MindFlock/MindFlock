"""The transcript: each step's PASS/FAIL with its evidence."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


class Run:
    def __init__(self, part: str) -> None:
        self.part = part
        self.steps: List[Dict[str, Any]] = []
        self.t0 = time.time()

    def step(self, name: str, ok: bool, **evidence: Any) -> bool:
        ok = bool(ok)
        self.steps.append(
            {
                "part": self.part,
                "step": name,
                "ok": ok,
                "at_s": round(time.time() - self.t0, 1),
                "evidence": evidence,
            }
        )
        print("%s  %s" % ("PASS" if ok else "FAIL", name), flush=True)
        if not ok or evidence.get("_show"):
            for k, v in evidence.items():
                text = json.dumps(v, default=str)
                print("        %s: %s" % (k, text[:1200]), flush=True)
        return ok

    def note(self, text: str) -> None:
        print("      · " + text, flush=True)

    def write(self, path: Optional[str]) -> None:
        if path:
            Path(path).write_text(json.dumps(self.steps, indent=2, default=str))

    @property
    def failed(self) -> List[Dict[str, Any]]:
        return [s for s in self.steps if not s["ok"]]


def wait(what: str, fn: Callable[[], Any], timeout: float = 90.0, every: float = 0.5):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            last = fn()
        except (
            Exception
        ) as err:  # noqa: BLE001 — keep polling, say what last went wrong
            last = None
            why = repr(err)
        else:
            why = ""
        if last:
            return last
        time.sleep(every)
    raise TimeoutError("timed out waiting for %s (%s)" % (what, why or repr(last)))
