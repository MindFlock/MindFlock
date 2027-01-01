#!/usr/bin/env python3
"""Generate JSON Schemas for the provider TOML and the extension manifest,
and the settings registry.

Both schemas are read off the code that parses those formats, so they cannot
drift from it by hand:

* ``docs/schemas/provider.schema.json`` — a custom agent CLI's TOML file
  (``~/.mindflock-assistant/providers/<name>.toml``). The tables, keys and
  defaults come from walking the syntax tree of
  ``backend.providers.config._config_from_toml`` (every ``<table>.get("key",
  default)`` and ``<table>["key"]`` it does); each key's type comes from the
  ``ProviderConfig`` field it fills, or from the validator it passes through
  (``validate_launch_args`` → a list of strings, ``validate_env_table`` → a
  table of strings, ``validate_dialog_layout`` → one of
  ``backend.providers.dialogs.LAYOUTS``); its description is the ``#:``
  comment on that field.
* ``docs/schemas/extension-manifest.schema.json`` — the ``extension`` object an
  addon's ``ExtensionSpec`` serializes to in ``GET /api/addons``. Built from the
  ``ExtensionSpec`` / ``ExtensionButton`` / ``ExtensionCommand`` /
  ``ExtensionSurface`` dataclasses in ``backend.web.addons.base``, with
  ``EXTENSION_ID_RE`` and ``EXTENSION_SURFACE_KINDS``.

* ``docs/schemas/settings.registry.json`` — every setting as
  :mod:`backend.config.settings_schema` lists it (the registry behind settings
  search, Changed from default and ``mindflock settings``), without values.

What a JSON Schema cannot say is listed in each file's ``$comment`` instead of
being guessed at (cross-references between commands, buttons and surfaces; the
provider loader ignoring keys it does not read).

Usage::

    uv run python scripts/gen_schemas.py          # rewrite docs/schemas/
    uv run python scripts/gen_schemas.py --check  # exit 1 when a file is stale

``tests/unit/test_docs_schemas.py`` runs the ``--check`` comparison.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import inspect
import json
import re
import sys
import textwrap
import typing
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCHEMA_DIR = ROOT / "docs" / "schemas"
DRAFT = "https://json-schema.org/draft/2020-12/schema"
BASE_ID = "https://github.com/MindFlock/MindFlock/blob/main/docs/schemas/"


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


def field_docs(cls: type) -> Dict[str, str]:
    """``{field: description}`` from a dataclass's source: the ``#:`` comment
    block above a field, else a trailing ``# comment`` on its line."""
    out: Dict[str, str] = {}
    pending: List[str] = []
    field_re = re.compile(
        r"^\s+([A-Za-z_][A-Za-z0-9_]*)\s*:[^=]*?(?:=.*?)?(?:#\s*(.*))?$"
    )
    for line in inspect.getsource(cls).splitlines():
        stripped = line.strip()
        if stripped.startswith("#:"):
            pending.append(stripped[2:].strip())
            continue
        m = field_re.match(line)
        if m and not stripped.startswith(("def ", "return ", "@", '"""')):
            name = m.group(1)
            if pending:
                out[name] = _clean_doc(" ".join(p for p in pending if p))
            elif m.group(2):
                out[name] = _clean_doc(m.group(2))
        pending = []
    return out


def _clean_doc(text: str) -> str:
    """Sphinx roles and double backticks → plain text with single backticks."""
    text = re.sub(r":(?:class|meth|func|data|attr|mod):`~?([^`]+)`", r"`\1`", text)
    text = text.replace("``", "`")
    return re.sub(r"\s+", " ", text).strip()


def type_schema(tp: Any) -> Dict[str, Any]:
    """A JSON Schema fragment for a Python annotation (the subset these
    dataclasses use)."""
    origin = typing.get_origin(tp)
    args = typing.get_args(tp)
    if tp is str:
        return {"type": "string"}
    if tp is bool:
        return {"type": "boolean"}
    if tp is int:
        return {"type": "integer"}
    if tp is float:
        return {"type": "number"}
    if origin is typing.Union and type(None) in args:
        inner = [a for a in args if a is not type(None)]
        return type_schema(inner[0]) if len(inner) == 1 else {}
    if origin in (tuple, list):
        if origin is tuple and len(args) == 2 and args[1] is Ellipsis:
            return {"type": "array", "items": type_schema(args[0])}
        if origin is list and args:
            return {"type": "array", "items": type_schema(args[0])}
        if origin is tuple and args:
            return {"type": "array", "prefixItems": [type_schema(a) for a in args]}
    raise TypeError("no JSON Schema mapping for annotation %r" % (tp,))


def _jsonable(value: Any) -> Any:
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


# --------------------------------------------------------------------------- #
# Provider TOML: read _config_from_toml's syntax tree
# --------------------------------------------------------------------------- #


@dataclasses.dataclass
class _Read:
    """One key the parser reads from one TOML table."""

    table: Tuple[str, ...]
    key: str
    required: bool = False
    default: Any = dataclasses.field(default=None)
    has_default: bool = False
    fields: List[str] = dataclasses.field(default_factory=list)
    wrappers: List[str] = dataclasses.field(default_factory=list)
    item_keys: Dict[str, bool] = dataclasses.field(
        default_factory=dict
    )  # key → required
    item_defaults: Dict[str, Any] = dataclasses.field(default_factory=dict)
    is_map: bool = False
    map_enum: Optional[List[str]] = None
    union_str: bool = False
    direct: bool = False  # read straight into a ProviderConfig keyword


def _get_call(node: ast.AST) -> Optional[Tuple[str, str, Optional[ast.AST]]]:
    """``<name>.get("key"[, default])`` → (name, key, default node)."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and isinstance(node.func.value, ast.Name)
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    ):
        default = node.args[1] if len(node.args) > 1 else None
        return node.func.value.id, node.args[0].value, default
    return None


def _subscript(node: ast.AST) -> Optional[Tuple[str, str]]:
    """``<name>["key"]`` → (name, key)."""
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and isinstance(node.slice, ast.Constant)
        and isinstance(node.slice.value, str)
    ):
        return node.value.id, node.slice.value
    return None


def _literal(node: Optional[ast.AST], module: Any) -> Tuple[bool, Any]:
    if node is None:
        return False, None
    if isinstance(node, ast.Name) and hasattr(module, node.id):
        return True, _jsonable(getattr(module, node.id))
    try:
        return True, _jsonable(ast.literal_eval(node))
    except ValueError:
        return False, None


def _wrappers_around(target: ast.AST, root: ast.AST) -> List[str]:
    """Names of the calls that enclose ``target`` inside ``root``, innermost
    first (``bool(launch.get(...))`` → ``["bool"]``)."""
    chain: List[str] = []

    def visit(node: ast.AST, stack: List[str]) -> bool:
        if node is target:
            chain.extend(reversed(stack))
            return True
        here = stack
        if isinstance(node, ast.Call):
            fn = node.func
            name = (
                fn.id
                if isinstance(fn, ast.Name)
                else (fn.attr if isinstance(fn, ast.Attribute) else "")
            )
            if name and name != "get":
                here = stack + [name]
        return any(visit(child, here) for child in ast.iter_child_nodes(node))

    visit(root, [])
    return chain


def _is_table_assign(value: ast.AST) -> Optional[ast.AST]:
    """``x.get("k", {}) or {}`` (a sub-table) → the get call, else None."""
    if (
        isinstance(value, ast.BoolOp)
        and isinstance(value.op, ast.Or)
        and isinstance(value.values[-1], ast.Dict)
        and not value.values[-1].keys
    ):
        return value.values[0]
    return None


def provider_reads() -> Tuple[List[_Read], Dict[str, List[str]]]:
    """Every (table, key) ``_config_from_toml`` reads, with the fields it
    fills. Also returns ``{local variable: [(table, key) ids]}`` for locals
    the parser builds from reads (``program``)."""
    from backend.providers import config as pconfig

    func = ast.parse(
        textwrap.dedent(inspect.getsource(pconfig._config_from_toml))
    ).body[0]
    assert isinstance(func, ast.FunctionDef)
    raw_name = func.args.args[0].arg
    tables: Dict[str, Tuple[str, ...]] = {raw_name: ()}
    reads: Dict[Tuple[Tuple[str, ...], str], _Read] = {}
    local_reads: Dict[str, List[Tuple[Tuple[str, ...], str]]] = {}
    isinstance_list: set = set()

    def note(table: Tuple[str, ...], key: str) -> _Read:
        return reads.setdefault((table, key), _Read(table=table, key=key))

    def collect(
        node: ast.AST, field: Optional[str], root: ast.AST
    ) -> List[Tuple[Tuple[str, ...], str]]:
        found: List[Tuple[Tuple[str, ...], str]] = []
        for sub in ast.walk(node):
            g = _get_call(sub)
            s = _subscript(sub)
            if g and g[0] in tables:
                r = note(tables[g[0]], g[1])
                ok, val = _literal(g[2], pconfig)
                if ok and not r.has_default:
                    r.has_default, r.default = True, val
                if field:
                    r.fields.append(field)
                    r.direct = True
                    r.wrappers = r.wrappers or _wrappers_around(sub, root)
                found.append((r.table, r.key))
            elif s and s[0] in tables:
                r = note(tables[s[0]], s[1])
                r.required = True
                if field:
                    r.fields.append(field)
                    r.direct = True
                found.append((r.table, r.key))
            elif isinstance(sub, ast.Name) and sub.id in local_reads and field:
                for tk in local_reads[sub.id]:
                    reads[tk].fields.append(field)
        return found

    def comprehensions(node: ast.AST) -> None:
        """Item keys of a list of tables, and maps iterated with .items()."""
        for comp in ast.walk(node):
            if not isinstance(comp, (ast.GeneratorExp, ast.ListComp)):
                continue
            for gen in comp.generators:
                it = gen.iter
                is_items = (
                    isinstance(it, ast.Call)
                    and isinstance(it.func, ast.Attribute)
                    and it.func.attr == "items"
                )
                source = None
                for sub in ast.walk(it):
                    g = _get_call(sub)
                    if g and g[0] in tables:
                        source = reads.get((tables[g[0]], g[1]))
                        break
                if source is None:
                    continue
                if is_items:
                    source.is_map = True
                    for cond in gen.ifs:
                        if (
                            isinstance(cond, ast.Compare)
                            and isinstance(cond.ops[0], ast.In)
                            and isinstance(cond.comparators[0], ast.Tuple)
                        ):
                            source.map_enum = [
                                e.value
                                for e in cond.comparators[0].elts
                                if isinstance(e, ast.Constant)
                            ]
                elif isinstance(gen.target, ast.Name):
                    var = gen.target.id
                    for sub in ast.walk(comp):
                        g = _get_call(sub)
                        s = _subscript(sub)
                        if g and g[0] == var:
                            source.item_keys.setdefault(g[1], False)
                            ok, val = _literal(g[2], pconfig)
                            if ok:
                                source.item_defaults[g[1]] = val
                        elif s and s[0] == var:
                            source.item_keys[s[1]] = True

    for stmt in func.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            name = stmt.targets[0].id
            sub_table = _is_table_assign(stmt.value)
            g = _get_call(sub_table) if sub_table is not None else None
            if g and g[0] in tables:
                tables[name] = tables[g[0]] + (g[1],)
                continue
            found = collect(stmt.value, None, stmt.value)
            # A local built from other locals inherits their reads.
            for sub in ast.walk(stmt.value):
                if isinstance(sub, ast.Name) and sub.id in local_reads:
                    found.extend(local_reads[sub.id])
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id == "isinstance"
                    and isinstance(sub.args[0], ast.Name)
                ):
                    isinstance_list.add(sub.args[0].id)
            if found:
                local_reads[name] = found
        elif isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Call):
            for kw in stmt.value.keywords:
                if kw.arg:
                    collect(kw.value, kw.arg, kw.value)
                    comprehensions(kw.value)

    # A local the parser checks with isinstance(x, (list, tuple)) accepts a
    # string or a list of strings (`program`) — unless that key is also read
    # straight into a field, which takes it as it is (`name`).
    for name in isinstance_list:
        for tk in local_reads.get(name, []):
            if not reads[tk].direct:
                reads[tk].union_str = True
    return list(reads.values()), {
        k: [".".join(t + (key,)) for t, key in v] for k, v in local_reads.items()
    }


def _provider_key_schema(
    r: _Read, hints: Dict[str, Any], docs: Dict[str, str]
) -> Dict[str, Any]:
    from backend.providers import config as pconfig
    from backend.providers.dialogs import LAYOUTS

    field = r.fields[0] if r.fields else ""
    wrappers = set(r.wrappers)
    schema: Dict[str, Any]
    if "validate_dialog_layout" in wrappers:
        schema = {"type": "string", "enum": [""] + sorted(LAYOUTS)}
    elif "_validate_lacks" in wrappers:
        from backend.providers.capabilities import CAPABILITIES

        schema = {
            "type": "array",
            "items": {"type": "string", "enum": list(CAPABILITIES)},
            "uniqueItems": True,
            "examples": [["plan", "usage"]],
        }
    elif "_validate_lack_words" in wrappers:
        from backend.providers.capabilities import CAPABILITIES

        schema = {
            "type": "object",
            "propertyNames": {"pattern": "^(?:%s)$" % "|".join(CAPABILITIES)},
            "additionalProperties": {
                "type": "string",
                "minLength": 1,
                "maxLength": 240,
            },
            "examples": [{"plan": "My CLI has no plan step: it starts right away."}],
        }
    elif "validate_env_table" in wrappers:
        schema = {
            "type": "object",
            "propertyNames": {"pattern": pconfig._ENV_NAME_RE.pattern},
            "additionalProperties": {"type": ["string", "number", "boolean"]},
        }
    elif wrappers & {"validate_launch_args", "_validate_model_args"}:
        schema = {
            "type": "array",
            "items": {"type": "string", "minLength": 1, "maxLength": 512},
        }
    elif "validate_label" in wrappers:
        schema = {
            "type": "string",
            "maxLength": pconfig.LABEL_MAX,
            "pattern": r"^[^\u0000-\u001f\u007f]*$",
            "examples": ["My CLI"],
        }
    elif "validate_logo" in wrappers:
        schema = {
            "type": "string",
            "pattern": "^$|" + pconfig._LOGO_RE.pattern,
            "examples": ["mycli.svg"],
        }
    elif "validate_session_id_flag" in wrappers:
        schema = {
            "type": "string",
            "maxLength": 200,
            "pattern": r"^$|^[^{}]*\{id\}[^{}]*$",
            "examples": ["--session-id {id}"],
        }
    elif "validate_session_glob" in wrappers:
        schema = {
            "type": "string",
            "maxLength": 300,
            "examples": ["~/.mycli/sessions/*.json"],
        }
    elif "validate_session_id_pattern" in wrappers:
        schema = {
            "type": "string",
            "maxLength": 200,
            "format": "regex",
            "examples": [r"^(.+)\.json$"],
        }
    elif field == "prompt_subcommand":
        schema = {
            "anyOf": [
                {"type": "string"},
                {"type": "array", "items": {"type": "string"}},
            ],
            "examples": ["chat"],
        }
    elif field == "sandbox_seed_keep":
        # [peer] seed_keep = { "auth.json" = ["OPENAI_API_KEY"] }: a file's
        # rules, one string or a list (backend/peer/sandbox.keep_parts).
        schema = {
            "type": "object",
            "additionalProperties": {
                "anyOf": [
                    {"type": "string"},
                    {"type": "array", "items": {"type": "string"}},
                ]
            },
            "examples": [{"auth.json": ["OPENAI_API_KEY", "?version"]}],
        }
    elif "parse_patterns" in wrappers:
        # [[classify.start_failures]] (providers/start_failures.parse_patterns)
        from backend.providers import start_failures as sf

        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "format": "regex", "minLength": 1},
                    "name": {"type": "string"},
                    "cause": {"type": "string", "enum": [""] + sorted(sf.CAUSES)},
                    "retry": {"type": "boolean"},
                    "on": {
                        "type": "string",
                        "enum": list(sf.WHENS),
                        "default": sf.EXIT,
                    },
                },
                "required": ["pattern"],
            },
            "examples": [
                [
                    {
                        "name": "config-read",
                        "pattern": r"cannot read (?P<path>/\S+): (?P<errno>E[A-Z]+)",
                    }
                ]
            ],
        }
    elif "parse_paths" in wrappers:
        schema = {
            "type": "array",
            "items": {"type": "string", "pattern": r"^(?:/|[A-Za-z]:[\\/]|\\\\)"},
            "examples": [
                ["/mnt/c/MyCli/policy.json", "C:\\ProgramData\\MyCli\\policy.json"]
            ],
        }
    elif "validate_ready_pattern" in wrappers:
        schema = {"type": "string", "maxLength": 200, "format": "regex"}
    elif r.is_map:
        values: Dict[str, Any] = {"type": "string"}
        if r.map_enum:
            values["enum"] = r.map_enum
        schema = {"type": "object", "additionalProperties": values}
    elif r.item_keys:
        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    k: dict(
                        {"type": "string"},
                        **(
                            {"default": r.item_defaults[k]}
                            if k in r.item_defaults
                            else {}
                        ),
                    )
                    for k in r.item_keys
                },
                "required": sorted(k for k, req in r.item_keys.items() if req),
            },
        }
    elif r.union_str:
        schema = {
            "anyOf": [
                {"type": "string"},
                {"type": "array", "items": {"type": "string"}},
            ]
        }
    elif "bool" in wrappers:
        schema = {"type": "boolean"}
    elif "float" in wrappers:
        schema = {"type": "number"}
    elif "int" in wrappers:
        schema = {"type": "integer"}
    elif field and field in hints:
        hint = hints[field]
        try:
            schema = type_schema(hint)
        except TypeError:
            schema = {}
        # A field that holds several keys (a sub-table's pair) gets one
        # string per key.
        if r.table and len(r.table) > 1:
            schema = {"type": "string"}
    else:
        schema = {"type": "string"}
    if r.has_default and r.default not in (None,):
        schema["default"] = r.default
    if field == "trust_keystroke":
        schema["examples"] = sorted(pconfig.KEYSTROKES)
    doc = docs.get(field, "")
    filled = sorted(set(r.fields))
    note = "Fills `ProviderConfig.%s`." % ", ".join(filled) if filled else ""
    schema["description"] = (doc + " " + note).strip() if doc else note
    return schema


def provider_schema() -> Dict[str, Any]:
    from backend.providers.config import ProviderConfig

    hints = typing.get_type_hints(ProviderConfig)
    docs = field_docs(ProviderConfig)
    reads, _locals = provider_reads()

    tables: Dict[Tuple[str, ...], List[_Read]] = {}
    for r in reads:
        tables.setdefault(r.table, []).append(r)

    def table_schema(path: Tuple[str, ...]) -> Dict[str, Any]:
        props: Dict[str, Any] = {}
        required: List[str] = []
        for r in sorted(tables.get(path, []), key=lambda x: x.key):
            props[r.key] = _provider_key_schema(r, hints, docs)
            if r.required:
                required.append(r.key)
        children = sorted(
            {
                t[len(path)]
                for t in tables
                if len(t) > len(path) and t[: len(path)] == path
            }
        )
        for child in children:
            if child not in props:
                props[child] = table_schema(path + (child,))
            else:
                props[child] = dict(
                    table_schema(path + (child,)),
                    description=props[child].get("description", ""),
                )
        out: Dict[str, Any] = {"type": "object", "properties": props}
        if required:
            out["required"] = required
        return out

    top = table_schema(())
    return {
        "$schema": DRAFT,
        "$id": BASE_ID + "provider.schema.json",
        "title": "MindFlock provider TOML",
        "description": (
            "A custom agent CLI for MindFlock: one TOML file per CLI in the providers "
            "directory (~/.mindflock-assistant/providers/). See docs/providers.md, "
            "'Adding a CLI with a TOML file'."
        ),
        "$comment": (
            "Generated by scripts/gen_schemas.py from backend.providers.config._config_from_toml "
            "and the ProviderConfig dataclass; do not edit by hand. The loader ignores keys it does "
            "not read, so this schema does not forbid extra keys. A file that fails the loader's own "
            "checks is skipped and listed under GET /api/providers/status -> errors."
        ),
        "type": "object",
        "properties": top["properties"],
        "required": ["provider"],
    }


# --------------------------------------------------------------------------- #
# Extension manifest: the ExtensionSpec dataclasses
# --------------------------------------------------------------------------- #


def _dataclass_schema(
    cls: type, overrides: Dict[str, Dict[str, Any]]
) -> Dict[str, Any]:
    hints = typing.get_type_hints(cls)
    docs = field_docs(cls)
    props: Dict[str, Any] = {}
    required: List[str] = []
    for f in dataclasses.fields(cls):
        if f.name in overrides:
            schema = dict(overrides[f.name])
        else:
            schema = type_schema(hints[f.name])
        if typing.get_origin(hints[f.name]) is typing.Union:
            schema = {"anyOf": [schema, {"type": "null"}]}
        if f.default is not dataclasses.MISSING:
            schema["default"] = _jsonable(f.default)
        elif f.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
            schema["default"] = _jsonable(f.default_factory())  # type: ignore[misc]
        else:
            required.append(f.name)
        if docs.get(f.name):
            schema["description"] = docs[f.name]
        props[f.name] = schema
    out: Dict[str, Any] = {
        "type": "object",
        "properties": props,
        "additionalProperties": False,
    }
    if required:
        out["required"] = required
    doc = inspect.getdoc(cls)
    if doc:
        out["description"] = _clean_doc(doc)
    return out


def extension_schema() -> Dict[str, Any]:
    from backend.web.addons import base

    slug = {"type": "string", "pattern": base.EXTENSION_ID_RE.pattern}
    command_id = {
        "type": "string",
        "pattern": r"^[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$",
    }
    defs = {
        "button": _dataclass_schema(base.ExtensionButton, {"command": command_id}),
        "command": _dataclass_schema(
            base.ExtensionCommand, {"id": command_id, "surface": slug}
        ),
        "surface": _dataclass_schema(
            base.ExtensionSurface,
            {
                "id": slug,
                "kind": {"type": "string", "enum": list(base.EXTENSION_SURFACE_KINDS)},
                "back_command": command_id,
            },
        ),
    }
    spec = _dataclass_schema(
        base.ExtensionSpec,
        {
            "buttons": {"type": "array", "items": {"$ref": "#/$defs/button"}},
            "commands": {"type": "array", "items": {"$ref": "#/$defs/command"}},
            "surfaces": {"type": "array", "items": {"$ref": "#/$defs/surface"}},
            "api_version": {"type": "integer", "minimum": 1},
            "badge": {"type": "string", "pattern": "^/api/"},
        },
    )
    spec_doc = spec.pop("description", "")
    return {
        "$schema": DRAFT,
        "$id": BASE_ID + "extension-manifest.schema.json",
        "title": "MindFlock extension manifest (ExtensionSpec)",
        **spec,
        "description": (
            "The `extension` object of an addon row in GET /api/addons: what an extension's "
            "`Addon.extension()` returns, serialized with ExtensionSpec.to_dict(). Extensions write it "
            "in Python (backend/web/addons/base.py); this schema describes its JSON form. See "
            "docs/extensions.md, 'The manifest'. " + spec_doc
        ).strip(),
        "$comment": (
            "Generated by scripts/gen_schemas.py from the ExtensionSpec dataclasses, EXTENSION_ID_RE and "
            "EXTENSION_SURFACE_KINDS; do not edit by hand. Rules validate_extension_spec() also enforces "
            "that a JSON Schema cannot express: command ids start with '<extension id>.'; ids are unique; "
            "a button's command, a command's surface and a surface's back_command must exist; ref needs "
            "surface; a command opening a multi surface needs a ref; multi and back_command are pane-only."
        ),
        "$defs": defs,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def settings_registry() -> Dict[str, Any]:
    """The settings registry (:mod:`backend.config.settings_schema`) without
    values: every setting's id, 1.0 section, card, label, help, aliases,
    control, default, scope and the rest. ``GET /api/settings/schema`` serves
    the same entries with each one's current value and ``changed``."""
    from backend.config import settings_schema

    doc = settings_schema.registry_document()
    doc["$comment"] = (
        "Generated by scripts/gen_schemas.py from backend/config/settings_schema.py "
        "(settings.json fields, the notification rules, this browser's own keys). "
        "Do not edit by hand. GET /api/settings/schema serves these entries with "
        "value, changed and set_by_env added."
    )
    return {"$comment": doc.pop("$comment"), **doc}


SCHEMAS = {
    "provider.schema.json": provider_schema,
    "extension-manifest.schema.json": extension_schema,
    "settings.registry.json": settings_registry,
}


def render(name: str) -> str:
    return json.dumps(SCHEMAS[name](), indent=2, ensure_ascii=False) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--check", action="store_true", help="exit 1 if a committed schema is stale"
    )
    args = ap.parse_args(argv)
    stale = []
    for name in SCHEMAS:
        path = SCHEMA_DIR / name
        text = render(name)
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if args.check:
            stale.append(name)
        else:
            SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print("wrote", path.relative_to(ROOT))
    if stale:
        print(
            "stale: %s — run: uv run python scripts/gen_schemas.py" % ", ".join(stale),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
