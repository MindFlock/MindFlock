"""``mindflock settings get|set|list|reset``: every setting from a terminal
(SPEC §9.5; docs/cli.md).

The CLI keeps no list of its own. It reads the settings registry
(:mod:`backend.config.settings_schema`) — the same list that drives Settings
search and Changed from default — through ``GET /api/settings/schema`` when a
server is running, else straight from the module and the local
``settings.json``. An id is the settings.json key (``group.field``), what a
row's ⋯ › Copy key copies; notification rules are
``notifications.rule.<id>``.

Writes prefer the running server (``POST /api/settings``, or
``POST /api/notify/rules/<id>`` for a rule), so the app sees the change at
once and the server's own checks apply. With no server they go to
``settings.json`` through the same save function the server uses
(:func:`backend.web.addons.settings._apply_post`). An address given with
``--host``/``--port`` that answers nothing is an error, never a quiet switch to
the files.

Settings kept in a browser (``browser.*``) are listed, but each browser holds
its own value: the CLI can neither read nor change them.
"""

from __future__ import annotations

import argparse
import difflib
import getpass
import json
import sys
from typing import Any, List, Optional

from backend import client

_RULE_PREFIX = "notifications.rule."

#: The scope chip words (SPEC §9.1), keyed by the registry's scope ids.
_SCOPE_WORDS = {
    "computer": "This computer",
    "browser": "This browser",
    "synced": "All computers",
}

_TRUE = ("on", "true", "yes", "1", "enabled")
_FALSE = ("off", "false", "no", "0", "disabled")

#: How wide a value may print in ``list`` before it is cut.
_VALUE_WIDTH = 32


class SettingsError(Exception):
    """A refusal in the CLI's own words: printed as ``error: …``, exit 1."""


# --------------------------------------------------------------------------- #
# The parser
# --------------------------------------------------------------------------- #


def add_parser(sub, server_opts, server_opts_nested) -> None:
    p = sub.add_parser(
        "settings",
        parents=[server_opts],
        help="read and change any setting by its id (get, set, list, reset)",
        description=(
            "Every setting by its id: the settings.json key, which a row's "
            "⋯ › Copy key in Settings copies (ui.accent, cleanup.after_days, "
            "notifications.rule.<id>). Reads and writes go through the running "
            "MindFlock when there is one, so the app sees a change at once; "
            "with none they use ~/.mindflock/settings.json. Settings kept in a "
            "browser (browser.*) are listed but can only be changed in that "
            "browser."
        ),
    )
    s_sub = p.add_subparsers(dest="settings_command", metavar="COMMAND")

    g = s_sub.add_parser(
        "get",
        parents=[server_opts_nested],
        help="print one setting's value",
        description=(
            "Print the value MindFlock uses: the saved one, else the default. "
            "Strings print as they are, other values as JSON. A secret prints "
            "•••set or nothing; it is never shown."
        ),
    )
    g.add_argument("id", metavar="ID", help="the setting's id, e.g. ui.accent")
    g.add_argument(
        "--json",
        action="store_true",
        help="print the whole entry: label, help, default, value, changed, scope…",
    )

    st = s_sub.add_parser(
        "set",
        parents=[server_opts_nested],
        help="change one setting",
        description=(
            "Save a new value. Switches take on/off (true/false, yes/no, 1/0); "
            "numbers are checked against their limits; a choice must be one of "
            "its options; lists take a JSON array or comma-separated items; "
            "tables take JSON. VALUE '-' reads it from the terminal without "
            "showing it (or from a pipe), for a token."
        ),
    )
    st.add_argument("id", metavar="ID", help="the setting's id")
    st.add_argument("value", metavar="VALUE", help="the new value ('-' = read it)")

    ls = s_sub.add_parser(
        "list",
        parents=[server_opts_nested],
        help="list settings with their values, grouped by section (the default)",
        description=(
            "Every setting, in the order of the Settings nav. --changed keeps "
            "the ones that differ from their default, as Changed from default "
            "shows them; --section keeps one section (its id or its name)."
        ),
    )
    ls.add_argument(
        "--changed",
        action="store_true",
        help="only settings that differ from their default",
    )
    ls.add_argument(
        "--section",
        metavar="SECTION",
        default="",
        help="only one section: its id (appearance, new-work) or its name",
    )
    ls.add_argument("--json", action="store_true", help="print the entries as JSON")

    rs = s_sub.add_parser(
        "reset",
        parents=[server_opts_nested],
        help="put one setting back to its default",
    )
    rs.add_argument("id", metavar="ID", help="the setting's id")


# --------------------------------------------------------------------------- #
# Where the schema and the writes go
# --------------------------------------------------------------------------- #


class _Backend:
    """The running server (``base``) or the local files (``base is None``)."""

    def __init__(self, base: Optional[str]) -> None:
        self.base = base

    @property
    def local(self) -> bool:
        return self.base is None

    def schema(self, *, changed: bool = False, section: str = "") -> dict:
        if self.base is not None:
            query = []
            if changed:
                query.append("changed=1")
            if section:
                query.append("section=%s" % section)
            path = "/api/settings/schema" + ("?" + "&".join(query) if query else "")
            return client.get(self.base, path) or {}
        from backend.config import settings as settings_store
        from backend.config import settings_schema

        settings_store.invalidate()  # the server may have written it meanwhile
        current = settings_store.load_settings_strict()
        return settings_schema.schema_payload(
            current, changed_only=changed, section=section
        )

    def save(self, sid: str, value: Any) -> None:
        """Write one settings.json field (``None`` clears it), or one entry
        kept in a store of its own (Ideas' rule, the Router's switch) through
        that store's own writer (``None`` puts its default back)."""
        from backend.config import settings_schema

        d = settings_schema.get_def(sid)
        if d is not None and d.storage in ("ideas.json", "router.json"):
            self._save_store(d, d.default if value is None else value)
            return
        group, _, fld = sid.partition(".")
        payload = {group: {fld: value}}
        if self.base is not None:
            client.post(self.base, "/api/settings", payload)
            return
        from backend.web.addons import settings as settings_addon

        try:
            wrote = settings_addon._apply_post(payload)
        except ValueError as err:
            raise SettingsError(str(err)) from None
        settings_addon._stamp_for_sync(*wrote)

    def _save_store(self, d: Any, value: Any) -> None:
        if d.storage == "ideas.json":
            if self.base is not None:
                client.put(self.base, "/api/ideas/settings", {d.storage_field: value})
                return
            from backend.web.core import idea_backlog

            try:
                idea_backlog.put_settings({d.storage_field: value})
            except idea_backlog.IdeaError as err:
                raise SettingsError(str(err)) from None
            return
        if self.base is not None:
            client.post(self.base, "/api/router/settings", {"ask_first": bool(value)})
            return
        from backend.web.core import prompt_router

        prompt_router.set_ask_first(bool(value))

    def save_rule(self, rule_id: str, enabled: bool) -> None:
        """Turn one notification rule on or off, the way its switch does."""
        if self.base is not None:
            client.post(
                self.base, "/api/notify/rules/%s" % rule_id, {"enabled": enabled}
            )
            return
        from backend.config import settings as settings_store
        from backend.web.addons import notify
        from backend.web.addons import settings as settings_addon

        rule = next((r for r in notify.NOTIFY_RULES if r["id"] == rule_id), None)
        if rule is None:
            raise SettingsError("no notification rule called %r" % rule_id)
        n = settings_store.load_settings_strict().notifications
        # The server's own writer, for both channels: every other rule keeps
        # the effect it had, on a first saved choice too.
        muted, opted_in = notify._write_rule_states(
            list(n.muted_rules),
            list(n.enabled_rules),
            {rule_id: {ch: enabled for ch in notify.CHANNELS}},
        )
        settings_store.update_settings(
            notifications={"muted_rules": muted, "enabled_rules": opted_in}
        )
        settings_addon._stamp_for_sync(
            "notifications.muted_rules", "notifications.enabled_rules"
        )


def _backend(args) -> _Backend:
    host = getattr(args, "host", None)
    port = getattr(args, "port", None)
    try:
        return _Backend(client.discover(host, port))
    except client.AuthRejected:
        raise  # a server is there: never edit its files behind its back
    except client.ServerNotFound:
        if host or port:
            raise  # an address was named: say it answers nothing
        return _Backend(None)


# --------------------------------------------------------------------------- #
# Finding a setting, reading and writing values
# --------------------------------------------------------------------------- #


def _find(doc: dict, sid: str) -> dict:
    rows = doc.get("settings") or []
    for row in rows:
        if row.get("id") == sid:
            return row
    raise SettingsError(_not_found(rows, sid))


def _not_found(rows: List[dict], sid: str) -> str:
    """ "No setting called X" plus the ids it may have meant: close spellings
    first, then settings whose label, help or aliases hold the word."""
    ids = [r.get("id", "") for r in rows]
    hits = difflib.get_close_matches(sid, ids, n=5, cutoff=0.6)
    # A field name on its own ("density", "accnet") against each id's last part.
    tail = sid.split(".")[-1]
    by_field = {}
    for i in ids:
        by_field.setdefault(i.split(".")[-1], []).append(i)
    for name in difflib.get_close_matches(tail, list(by_field), n=5, cutoff=0.75):
        hits.extend(i for i in by_field[name] if i not in hits)
    word = sid.split(".")[-1].replace("_", " ").lower()
    for r in rows:
        text = " ".join(
            [r.get("id", ""), r.get("label", ""), r.get("help", "")]
            + list(r.get("aliases") or [])
        ).lower()
        if word and word in text and r.get("id") not in hits:
            hits.append(r.get("id"))
    msg = "no setting called %r." % sid
    if hits:
        msg += " Did you mean: %s?" % ", ".join(hits[:8])
    msg += " `mindflock settings list` shows every id."
    return msg


def _is_unset(v: Any) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _effective(row: dict) -> Any:
    """The value MindFlock uses: the saved one, else the default."""
    v = row.get("value")
    if row.get("secret"):
        return v
    return row.get("default") if _is_unset(v) else v


def _show(v: Any) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "on" if v else "off"
    if v is None:
        return ""
    return json.dumps(v, ensure_ascii=False)


def _show_json(v: Any) -> str:
    """``get``'s scalar output: strings as they are, everything else JSON."""
    if isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False)


def _refuse_browser(row: dict) -> None:
    if row.get("storage") == "localStorage":
        raise SettingsError(
            "%s (%s) is kept by each browser on its own: change it in Settings "
            "in that browser." % (row["id"], row.get("label") or row["id"])
        )


def _read_secret(row: dict) -> str:
    if sys.stdin.isatty():
        return getpass.getpass("%s: " % (row.get("label") or row["id"]))
    return sys.stdin.read().strip()


def parse_value(row: dict, text: str) -> Any:
    """``text`` as the value ``row``'s control saves, or :class:`SettingsError`."""
    control = row.get("control") or "text"
    sid = row["id"]
    if control == "switch":
        t = text.strip().lower()
        if t in _TRUE:
            return True
        if t in _FALSE:
            return False
        raise SettingsError("%s is a switch: give on or off." % sid)
    if control == "number":
        t = text.strip()
        try:
            num: Any = float(t)
        except ValueError:
            raise SettingsError("%s takes a number, not %r." % (sid, text)) from None
        if num != num or num in (float("inf"), float("-inf")):
            raise SettingsError("%s takes a number, not %r." % (sid, text))
        whole = "." not in t and "e" not in t.lower()
        if num.is_integer() and (whole or isinstance(row.get("default"), int)):
            num = int(num)
        lo, hi = row.get("min"), row.get("max")
        unit = (" " + row["unit"]) if row.get("unit") else ""
        if lo is not None and num < lo:
            raise SettingsError("%s is at least %s%s." % (sid, _num(lo), unit))
        if hi is not None and num > hi:
            raise SettingsError("%s is at most %s%s." % (sid, _num(hi), unit))
        return num
    if control == "select":
        options = row.get("options")
        if options:
            for opt in options:
                if text == opt or text.strip().lower() == str(opt).lower():
                    return opt
            shown = ", ".join(o for o in options if o) or "(none)"
            raise SettingsError("%s is one of: %s." % (sid, shown))
        return text
    if control == "list":
        t = text.strip()
        if t.startswith("["):
            value = _json(sid, t)
            if not isinstance(value, list):
                raise SettingsError("%s takes a list." % sid)
            return value
        return [part.strip() for part in t.split(",") if part.strip()]
    if control == "editor":
        return _json(sid, text)
    return text  # text, path, secret


def _num(v: Any) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def _json(sid: str, text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        raise SettingsError(
            '%s takes JSON (e.g. \'["a", "b"]\' or \'{"key": 1}\').' % sid
        ) from None


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if not isinstance(a, bool) and not isinstance(b, bool):
            return float(a) == float(b)
    return a == b


# --------------------------------------------------------------------------- #
# The commands
# --------------------------------------------------------------------------- #


def _cmd_get(args, be: _Backend) -> int:
    row = _find(be.schema(), args.id)
    if args.json:
        print(json.dumps(row, indent=2, ensure_ascii=False))
        return 0
    if row.get("storage") == "localStorage":
        print(
            "%s is kept by each browser on its own (default: %s)."
            % (row["id"], _show(row.get("default"))),
            file=sys.stderr,
        )
        return 1
    print(_show_json(_effective(row)))
    if row.get("set_by_env"):
        print(
            "! %s overrides it on this computer right now." % row.get("env_override"),
            file=sys.stderr,
        )
    return 0


def _cmd_set(args, be: _Backend) -> int:
    before = _find(be.schema(), args.id)
    _refuse_browser(before)
    sid = before["id"]
    text = args.value
    if text == "-":
        text = _read_secret(before)
    value = parse_value(before, text)
    if sid.startswith(_RULE_PREFIX):
        be.save_rule(sid[len(_RULE_PREFIX) :], bool(value))
    else:
        be.save(sid, value)
    after = _find(be.schema(section=before.get("section", "")), sid)
    return _report_write(before, after, value, be)


def _cmd_reset(args, be: _Backend) -> int:
    before = _find(be.schema(), args.id)
    _refuse_browser(before)
    sid = before["id"]
    if before.get("secret"):
        raise SettingsError(
            "%s is a secret: MindFlock keeps a saved one when it is cleared from "
            "here. Save a new one with `mindflock settings set %s -`." % (sid, sid)
        )
    if sid.startswith(_RULE_PREFIX):
        be.save_rule(sid[len(_RULE_PREFIX) :], bool(before.get("default")))
    else:
        be.save(sid, None)
    after = _find(be.schema(section=before.get("section", "")), sid)
    if after.get("changed"):
        print(
            "error: %s is still %s: MindFlock did not take the reset. Change it "
            "where it is edited (%s)."
            % (sid, _show(after.get("value")), _where(after)),
            file=sys.stderr,
        )
        return 1
    print("%s reset to its default: %s" % (sid, _show(_effective(after)) or '""'))
    _notes_after_write(after, be)
    return 0


def _report_write(before: dict, after: dict, value: Any, be: _Backend) -> int:
    sid = after["id"]
    if after.get("secret"):
        print("%s saved." % sid)
        _notes_after_write(after, be)
        return 0
    got = _effective(after)
    want = after.get("default") if _is_unset(value) else value
    if not _same(got, want):
        if _same(got, _effective(before)):
            print(
                "error: MindFlock kept %s at %s. It is changed where it is "
                "edited (%s)." % (sid, _show(got) or '""', _where(after)),
                file=sys.stderr,
            )
            return 1
        print("%s saved as %s (MindFlock adjusted it)." % (sid, _show(got) or '""'))
    else:
        print("%s = %s" % (sid, _show(got) or '""'))
    _notes_after_write(after, be)
    return 0


def _where(row: dict) -> str:
    surface = row.get("editor_surface") or "settings"
    page = {
        "incoming": "the Incoming page",
        "accounts": "Settings › Accounts & limits",
        "layout": "Settings › Appearance › Layout",
        "keyboard": "Settings › Keyboard",
        "project": "the project's page in Settings",
        "routes": "the Routes page",
    }.get(surface)
    return page or "Settings › %s" % (row.get("card") or row.get("section") or "")


def _notes_after_write(row: dict, be: _Backend) -> None:
    if row.get("set_by_env"):
        print(
            "! %s overrides it on this computer until it is unset."
            % row.get("env_override"),
            file=sys.stderr,
        )
    if be.local:
        print(
            "MindFlock isn't running: saved to settings.json; it is used from "
            "the next start."
        )


def _section_id(doc: dict, wanted: str) -> str:
    """A section id from its id or its name (any case)."""
    w = wanted.strip()
    sections = doc.get("sections") or []
    for s in sections:
        if w == s.get("id") or w.lower() == str(s.get("label", "")).lower():
            return s["id"]
    names = ", ".join(s.get("id", "") for s in sections)
    raise SettingsError("no settings section called %r. Sections: %s." % (w, names))


def _cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _cmd_list(args, be: _Backend) -> int:
    section = ""
    if args.section:
        section = _section_id(be.schema(changed=True), args.section)
    doc = be.schema(changed=args.changed, section=section)
    rows = doc.get("settings") or []
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    sections = {s["id"]: s for s in doc.get("sections") or []}
    if args.changed:
        n = len(rows)
        print(
            "%d setting%s changed from default%s"
            % (
                n,
                "" if n == 1 else "s",
                (" in %s" % sections[section]["label"]) if section else "",
            )
        )
    if not rows:
        if not args.changed:
            print("No settings.")
        return 0
    id_w = min(max(len(r["id"]) for r in rows), 44)
    val_w = min(
        max(len(_cut(_show(_effective(r)), _VALUE_WIDTH)) for r in rows), _VALUE_WIDTH
    )
    current = None
    for r in rows:
        if r.get("section") != current:
            current = r.get("section")
            sec = sections.get(current) or {}
            print()
            norm = "" if args.changed else _SCOPE_WORDS.get(sec.get("norm", ""), "")
            print(
                "%s%s" % (sec.get("label") or current, (" · " + norm) if norm else "")
            )
        chips = []
        if r.get("changed"):
            chips.append("changed (default %s)" % (_show(r.get("default")) or '""'))
        # A mixed list (Changed from default) puts a scope chip on every row;
        # a section list only where the row differs from the section's norm.
        if args.changed or r.get("scope") != sec.get("norm"):
            chips.append(_SCOPE_WORDS.get(r.get("scope", ""), r.get("scope", "")))
        if r.get("set_by_env"):
            chips.append("set by environment (%s)" % r.get("env_override"))
        if r.get("file_only"):
            chips.append("file only")
        value = (
            "(each browser)"
            if r.get("storage") == "localStorage"
            else _cut(_show(_effective(r)), _VALUE_WIDTH)
        )
        line = "  %s  %s  %s" % (
            r["id"].ljust(id_w),
            value.ljust(val_w),
            r.get("label", ""),
        )
        if chips:
            line += "  · " + " · ".join(chips)
        print(line.rstrip())
    if args.changed:
        print()
        print(
            "Settings kept in a browser are not counted here: Changed from "
            "default in that browser shows them."
        )
    return 0


_COMMANDS = {
    None: _cmd_list,
    "list": _cmd_list,
    "get": _cmd_get,
    "set": _cmd_set,
    "reset": _cmd_reset,
}


def cmd_settings(args: argparse.Namespace) -> int:
    """Run ``mindflock settings …``; returns the exit code."""
    from backend.config import settings as settings_store

    handler = _COMMANDS.get(getattr(args, "settings_command", None), _cmd_list)
    if not hasattr(args, "changed"):  # bare `mindflock settings`
        args.changed, args.section, args.json = False, "", False
    try:
        return handler(args, _backend(args))
    except SettingsError as err:
        print("error: %s" % err, file=sys.stderr)
        return 1
    except client.ServerNotFound as err:
        print(str(err), file=sys.stderr)
        return 1
    except client.ClientError as err:
        print("error: %s" % (getattr(err, "message", "") or err), file=sys.stderr)
        return 1
    except settings_store.SettingsUnreadable:
        print("error: %s" % settings_store.UNREADABLE_HINT, file=sys.stderr)
        return 1
