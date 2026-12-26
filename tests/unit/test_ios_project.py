"""The iPhone app's project files agree with each other (T-155).

The Xcode project under ``ios/`` is hand-written (no generator, no packages),
so nothing else checks that its pieces line up: every object the project file
names exists, the folders it builds from exist, the bundle id and team live
only in ``ios/Config/MindFlock.xcconfig``, Info.plist asks for no transport
exception, every colour and image the Swift code names is in the asset
catalog in the 1.0 tokens' values, the icon is a 1024 px opaque PNG, nothing
logs a secret, and ``docs/ios-bridge.md`` names every call the bridge reads.
Runs anywhere: no Xcode needed.
"""

from __future__ import annotations

import json
import plistlib
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "ios"
PBX = IOS / "MindFlock.xcodeproj" / "project.pbxproj"
SCHEME = (
    IOS / "MindFlock.xcodeproj" / "xcshareddata" / "xcschemes" / "MindFlock.xcscheme"
)
XCCONFIG = IOS / "Config" / "MindFlock.xcconfig"
INFO = IOS / "Config" / "Info.plist"
ASSETS = IOS / "MindFlock" / "Resources" / "Assets.xcassets"
TOKENS = ROOT / "frontend" / "src" / "styles" / "tokens.css"
BRIDGE_DOC = ROOT / "docs" / "ios-bridge.md"


def swift_sources() -> list[Path]:
    return sorted((IOS / "MindFlock").rglob("*.swift"))


def pbx_text() -> str:
    return PBX.read_text(encoding="utf-8")


def pbx_objects() -> dict[str, str]:
    """``{id: isa}`` for every object the project file defines."""
    text = pbx_text()
    return dict(
        re.findall(
            r"^\t\t([0-9A-F]{24}) (?:/\*[^*]*\*/ )?= \{\s*isa = (\w+);", text, re.M
        )
    )


def test_every_object_the_project_names_is_defined():
    text = pbx_text()
    defined = pbx_objects()
    assert defined, "no objects parsed"
    referenced = set(re.findall(r"\b([0-9A-F]{24})\b", text))
    assert referenced - set(defined) == set()
    assert re.search(r"rootObject = ([0-9A-F]{24})", text).group(1) in defined


def test_the_project_has_the_app_and_its_tests():
    objs = pbx_objects()
    text = pbx_text()
    targets = re.findall(
        r"isa = PBXNativeTarget;.*?name = (\w+);.*?productType = \"([^\"]+)\"",
        text,
        re.S,
    )
    assert ("MindFlock", "com.apple.product-type.application") in targets
    assert ("MindFlockTests", "com.apple.product-type.bundle.unit-test") in targets
    assert list(objs.values()).count("PBXNativeTarget") == 2
    assert "objectVersion = 77;" in text  # folder-synchronised groups


def test_the_synchronised_folders_and_config_files_exist():
    text = pbx_text()
    groups = re.findall(
        r"isa = PBXFileSystemSynchronizedRootGroup;\s*path = ([\w./-]+);", text
    )
    assert sorted(groups) == ["MindFlock", "MindFlockTests"]
    for g in groups:
        assert (IOS / g).is_dir(), g
    for path in re.findall(
        r"isa = PBXFileReference;[^}]*?path = ([\w.-]+); sourceTree = \"<group>\"", text
    ):
        assert (IOS / "Config" / path).is_file(), path
    for plist in set(re.findall(r"\sINFOPLIST_FILE = ([\w./-]+);", text)):
        assert (IOS / plist).is_file(), plist


def test_the_ticket_folders_exist():
    # T-155 owns these; T-156, T-157 and T-158 add their own beside them
    # (Connection, Lock, FirstLaunch, Demo, Notifications, Widgets, Share,
    # Intents), compiled with no project-file edit.
    for name in ("App", "Pairing", "Connection", "Lock", "FirstLaunch", "Demo"):
        assert list((IOS / "MindFlock" / name).glob("*.swift")), name


def test_the_shared_scheme_points_at_the_project_targets():
    objs = pbx_objects()
    scheme = SCHEME.read_text(encoding="utf-8")
    ids = set(re.findall(r'BlueprintIdentifier = "([0-9A-F]{24})"', scheme))
    assert ids and ids <= set(objs)
    assert all(objs[i] == "PBXNativeTarget" for i in ids)
    assert "container:MindFlock.xcodeproj" in scheme


def xcconfig() -> dict[str, str]:
    out = {}
    for line in XCCONFIG.read_text(encoding="utf-8").splitlines():
        line = (
            line.split("//", 1)[0].strip()
            if not re.match(r"^\s*MF_PUSH_RELAY_URL", line)
            else line.strip()
        )
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def test_bundle_id_and_team_live_only_in_the_xcconfig():
    cfg = xcconfig()
    assert "DEVELOPMENT_TEAM" in cfg and "MF_BUNDLE_ID" in cfg
    assert cfg["PRODUCT_BUNDLE_IDENTIFIER"] == "$(MF_BUNDLE_ID)"
    assert cfg["DEVELOPMENT_TEAM"] == "", "the committed team stays a placeholder"
    text = pbx_text()
    assert "DEVELOPMENT_TEAM" not in text
    for value in re.findall(r"PRODUCT_BUNDLE_IDENTIFIER = ([^;]+);", text):
        assert value.strip('"').startswith("$(MF_BUNDLE_ID)"), value
    assert "baseConfigurationReference" in text
    info = plistlib.loads(INFO.read_bytes())
    assert info["CFBundleIdentifier"] == "$(PRODUCT_BUNDLE_IDENTIFIER)"
    assert info["CFBundleDisplayName"] == "$(MF_DISPLAY_NAME)"
    assert info["MFPushRelayURL"] == "$(MF_PUSH_RELAY_URL)"
    for f in [INFO, SCHEME, *swift_sources()]:
        assert cfg["MF_BUNDLE_ID"] not in f.read_text(encoding="utf-8"), f


def test_info_plist_asks_for_no_transport_exception():
    info = plistlib.loads(INFO.read_bytes())
    # The app reaches computers over https only (notes/iphone-spikes.md,
    # spike 1); loopback needs no key.
    assert "NSAppTransportSecurity" not in info
    assert "WKAppBoundDomains" not in info
    assert info["ITSAppUsesNonExemptEncryption"] is False
    schemes = [s for t in info["CFBundleURLTypes"] for s in t["CFBundleURLSchemes"]]
    assert schemes == ["mindflock"]
    assert "pairing code" in info["NSCameraUsageDescription"]
    # The lock (T-156) asks for Face ID; iOS stops an app that asks without this.
    assert "Face ID" in info["NSFaceIDUsageDescription"]
    assert info["UILaunchScreen"]["UIColorName"] == "Background"


def hex_of(component: dict) -> str:
    c = component["color"]["components"]
    return "#" + "".join("%02x" % int(c[k], 16) for k in ("red", "green", "blue"))


def tokens() -> tuple[dict[str, str], dict[str, str]]:
    css = TOKENS.read_text(encoding="utf-8")
    dark_block = css.split(":root,", 1)[1].split("}", 1)[0]
    light_block = css.split("\n.light,", 1)[1].split("}", 1)[0]
    rx = re.compile(r"--([\w-]+):\s*(#[0-9a-fA-F]{6});")
    return dict(rx.findall(dark_block)), dict(rx.findall(light_block))


COLOR_TOKENS = {
    "Background": "bg",
    "Panel": "panel",
    "Border": "border",
    "Text": "text",
    "Muted": "muted",
    "AccentColor": "accent",
    "Attn": "attn",
    "Danger": "danger",
}


def test_colours_are_the_1_0_tokens_light_and_dark():
    dark, light = tokens()
    for name, token in COLOR_TOKENS.items():
        doc = json.loads((ASSETS / f"{name}.colorset" / "Contents.json").read_text())
        plain = [c for c in doc["colors"] if "appearances" not in c]
        darks = [
            c
            for c in doc["colors"]
            if c.get("appearances") == [{"appearance": "luminosity", "value": "dark"}]
        ]
        assert len(plain) == 1 and len(darks) == 1, name
        assert hex_of(plain[0]) == light[token].lower(), name
        assert hex_of(darks[0]) == dark[token].lower(), name


def test_every_named_colour_and_image_is_in_the_catalog():
    names = set()
    for f in swift_sources():
        text = f.read_text(encoding="utf-8")
        names |= {("colorset", n) for n in re.findall(r'Color\("(\w+)"\)', text)}
        names |= {
            ("colorset", n) for n in re.findall(r'UIColor\(named: "(\w+)"\)', text)
        }
        names |= {("imageset", n) for n in re.findall(r'Image\("(\w+)"\)', text)}
    assert names
    for kind, n in names:
        assert (ASSETS / f"{n}.{kind}" / "Contents.json").is_file(), n
    logo = ASSETS / "Logo.imageset" / "logo.png"
    assert (
        logo.read_bytes()
        == (ROOT / "backend" / "web" / "static" / "logo.png").read_bytes()
    )


def png_header(path: Path) -> tuple[int, int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    width, height, _depth, color_type = struct.unpack(">IIBB", data[16:26])
    return width, height, color_type


def test_the_icon_is_1024_and_opaque():
    doc = json.loads((ASSETS / "AppIcon.appiconset" / "Contents.json").read_text())
    files = [i["filename"] for i in doc["images"]]
    assert len(files) == 3
    for name in files:
        w, h, color_type = png_header(ASSETS / "AppIcon.appiconset" / name)
        assert (w, h) == (1024, 1024), name
        assert color_type == 2, f"{name}: an App Store icon has no alpha"


SECRET_WORDS = re.compile(r"credential|ticket|secret|cookie|token|link\b", re.I)


@pytest.mark.parametrize("path", swift_sources(), ids=lambda p: p.name)
def test_nothing_logs_a_secret(path):
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if re.search(r"\bLog\.\w+\.\w+\(|\bprint\(|NSLog\(|os_log\(", line):
            assert not SECRET_WORDS.search(line), f"{path.name}:{n}: {line.strip()}"


def test_the_bridge_doc_names_every_call_and_cap():
    swift = (IOS / "MindFlock" / "App" / "Bridge.swift").read_text(encoding="utf-8")
    doc = BRIDGE_DOC.read_text(encoding="utf-8")
    calls = re.findall(r'case "([\w.]+)":', swift)
    assert {
        "haptic",
        "scan",
        "speech.start",
        "speech.stop",
        "shareIn.take",
        "follow",
        "unfollow",
        "openComputers",
    } <= set(calls)
    for c in calls:
        assert f"`{c}`" in doc, c
    caps = re.search(r"var json: \[String: Bool\] \{\s*\[(.*?)\]", swift, re.S).group(1)
    for cap in re.findall(r'"(\w+)":', caps):
        assert f"`{cap}`" in doc, cap
    version = re.search(r"static let version = (\d+)", swift).group(1)
    assert f"Version {version}" in doc
