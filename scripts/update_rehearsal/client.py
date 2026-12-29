"""HTTP calls with an optional bearer token or cookie (the gate may be on)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


def call(
    base: str,
    method: str,
    path: str,
    body: Any = None,
    timeout: float = 60.0,
    token: str = "",
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, Any]:
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    h.update(headers or {})
    req = urllib.request.Request(
        base + path,
        data=None if body is None else json.dumps(body).encode(),
        headers=h,
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, status = r.read(), r.status
    except urllib.error.HTTPError as err:
        raw, status = err.read(), err.code
    except (urllib.error.URLError, OSError) as err:
        return 0, {"error": str(err)}
    try:
        return status, json.loads(raw or b"{}")
    except ValueError:
        return status, {"raw": raw.decode("utf-8", "replace")[:500]}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # noqa: D401
        return None


def raw(
    base: str, path: str, headers: Optional[Dict[str, str]] = None, timeout=30.0
) -> Tuple[int, List[Tuple[str, str]], bytes]:
    """A GET that follows no redirect: ``(status, [(header, value)], body)``
    (a list: a response may set several cookies)."""
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, list(r.headers.items()), r.read()
    except urllib.error.HTTPError as err:
        return err.code, list(err.headers.items()), err.read()
    except (urllib.error.URLError, OSError) as err:
        return 0, [], str(err).encode()
