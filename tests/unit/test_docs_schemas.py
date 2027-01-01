"""docs/schemas/ is generated from the parsers and stays in step with them.

``scripts/gen_schemas.py`` reads the provider TOML schema off
``backend.providers.config._config_from_toml`` and the extension manifest off
the ``ExtensionSpec`` dataclasses. These tests fail when a committed schema is
stale, and check the schemas against real inputs: the TOML examples in
docs/providers.md, every built-in extension's manifest, and a TOML built from
every key the schema names (the loader must accept it).
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "docs" / "schemas"


def _gen():
    spec = importlib.util.spec_from_file_location(
        "gen_schemas", ROOT / "scripts" / "gen_schemas.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gen_schemas"] = mod  # dataclasses look their module up here
    spec.loader.exec_module(mod)
    return mod


GEN = _gen()


# --- a small validator for the subset of JSON Schema the generator emits ---- #

_TYPES = {
    "string": str,
    "boolean": bool,
    "object": dict,
    "array": list,
    "null": type(None),
}


def _is_type(value, name):
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[name])


def validate(value, schema, root, path="$"):
    """Problems with ``value`` against ``schema`` (empty = valid)."""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return validate(value, root["$defs"][name], root, path)
    if "anyOf" in schema:
        if any(not validate(value, s, root, path) for s in schema["anyOf"]):
            return []
        return ["%s: matches none of anyOf" % path]
    problems = []
    t = schema.get("type")
    if t is not None:
        names = t if isinstance(t, list) else [t]
        if not any(_is_type(value, n) for n in names):
            return ["%s: %r is not %s" % (path, value, t)]
    if "enum" in schema and value not in schema["enum"]:
        problems.append("%s: %r not in %s" % (path, value, schema["enum"]))
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            problems.append(
                "%s: %r does not match %s" % (path, value, schema["pattern"])
            )
        if len(value) > schema.get("maxLength", 1 << 30) or len(value) < schema.get(
            "minLength", 0
        ):
            problems.append("%s: length out of range" % path)
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            problems += validate(item, schema["items"], root, "%s[%d]" % (path, i))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                problems.append("%s: missing %s" % (path, key))
        for key, item in value.items():
            if key in props:
                problems += validate(item, props[key], root, "%s.%s" % (path, key))
            elif schema.get("additionalProperties") is False:
                problems.append("%s: unexpected key %s" % (path, key))
            elif isinstance(schema.get("additionalProperties"), dict):
                problems += validate(
                    item, schema["additionalProperties"], root, "%s.%s" % (path, key)
                )
            if "propertyNames" in schema and not re.search(
                schema["propertyNames"]["pattern"], key
            ):
                problems.append("%s: bad key %s" % (path, key))
    return problems


# --- freshness ------------------------------------------------------------- #


@pytest.mark.parametrize("name", sorted(GEN.SCHEMAS))
def test_committed_schema_is_current(name):
    committed = (SCHEMAS / name).read_text(encoding="utf-8")
    assert committed == GEN.render(name), (
        "docs/schemas/%s is stale: run `uv run python scripts/gen_schemas.py`" % name
    )


def test_check_flag_passes_on_a_clean_tree():
    assert GEN.main(["--check"]) == 0


# --- provider TOML ----------------------------------------------------------- #


def _provider_schema():
    return json.loads((SCHEMAS / "provider.schema.json").read_text(encoding="utf-8"))


def test_every_key_the_parser_reads_is_in_the_schema():
    schema = _provider_schema()
    reads, _ = GEN.provider_reads()
    assert len(reads) > 50  # the walk found the parser's reads, not an empty shell
    for r in reads:
        node = schema
        for part in r.table:
            node = node["properties"][part]
        assert r.key in node["properties"], "%s.%s missing" % (".".join(r.table), r.key)


def test_schema_tables_match_the_parser():
    tables = set(_provider_schema()["properties"])
    assert tables == {
        "provider",
        "launch",
        "exit",
        "classify",
        "usage",
        "activity",
        "connect",
        "peer",
        "capabilities",
    }


def test_docs_toml_examples_validate():
    text = (ROOT / "docs" / "providers.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```toml\n(.*?)```", text, re.DOTALL)
    checked = 0
    schema = _provider_schema()
    for block in blocks:
        try:
            raw = tomllib.loads(block)
        except tomllib.TOMLDecodeError:
            continue  # a fragment, not a whole file
        if "provider" not in raw:
            continue
        assert validate(raw, schema, schema) == [], block[:200]
        checked += 1
    assert checked >= 1


def _sample(schema):
    """A value for every key: its default, else a plausible one."""
    if "default" in schema and schema["default"] not in ("", [], {}, None):
        return schema["default"]
    if schema.get("examples"):
        return schema["examples"][0]
    if "anyOf" in schema:
        return _sample(schema["anyOf"][0])
    if "enum" in schema:
        return (
            [e for e in schema["enum"] if e][0]
            if any(schema["enum"])
            else schema["enum"][0]
        )
    t = schema.get("type")
    if t == "object" and "properties" in schema:
        return {k: _sample(v) for k, v in schema["properties"].items()}
    if t == "object":
        inner = schema.get("additionalProperties", {"type": "string"})
        return {"MY_VAR": _sample(inner) if isinstance(inner, dict) else "x"}
    if t == "array":
        item = schema.get("items", {"type": "string"})
        if item.get("type") == "object":
            return [{k: "x" for k in item.get("properties", {})}]
        return ["x"] if item.get("type") != "integer" else [0]
    if t == "boolean":
        return False
    if t == "integer":
        return 0
    if t == "number":
        return 0.0
    return "x"


def test_the_loader_accepts_every_key_the_schema_names():
    from backend.providers.config import _config_from_toml

    schema = _provider_schema()
    raw = {table: _sample(sub) for table, sub in schema["properties"].items()}
    raw["provider"]["name"] = "schema-check"
    raw["launch"]["model_args"] = ["--model", "{model}"]
    raw["launch"]["ready_pattern"] = "ready"
    assert validate(raw, schema, schema) == []
    cfg = _config_from_toml(raw)
    assert cfg.name == "schema-check"
    assert cfg.model_args == ("--model", "{model}")


def test_schema_refuses_what_the_loader_refuses():
    from backend.providers.config import _config_from_toml

    schema = _provider_schema()
    bad = {"provider": {"name": "x"}, "launch": {"args": "--yolo"}}
    assert validate(bad, schema, schema)  # a string, not a list
    with pytest.raises(ValueError):
        _config_from_toml(bad)
    bad_layout = {"provider": {"name": "x"}, "classify": {"dialog_layout": "nope"}}
    assert validate(bad_layout, schema, schema)
    with pytest.raises(ValueError):
        _config_from_toml(bad_layout)


# --- extension manifest ---------------------------------------------------- #


def _builtin_specs():
    from backend.web.addons.dbclient import DbClientAddon
    from backend.web.addons.optimizer import OptimizerAddon
    from backend.web.addons.todo import TodoAddon
    from backend.web.addons.workflow import WorkflowAddon

    out = []
    for cls in (DbClientAddon, OptimizerAddon, TodoAddon, WorkflowAddon):
        # extension() is static data; skip __init__ so no addon opens a file.
        spec = cls.extension(object.__new__(cls))
        out.append((cls.__name__, spec))
    return out


@pytest.mark.parametrize("name,spec", _builtin_specs())
def test_builtin_extension_manifests_validate(name, spec):
    schema = json.loads(
        (SCHEMAS / "extension-manifest.schema.json").read_text(encoding="utf-8")
    )
    assert validate(spec.to_dict(), schema, schema) == [], name


def test_extension_schema_rejects_a_bad_surface_kind():
    schema = json.loads(
        (SCHEMAS / "extension-manifest.schema.json").read_text(encoding="utf-8")
    )
    bad = {
        "module": "/extensions/x/index.js",
        "bar_label": "X",
        "surfaces": [{"id": "main", "kind": "popup", "title": "X"}],
    }
    assert validate(bad, schema, schema)
