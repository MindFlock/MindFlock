"""The iPhone app's project files agree with each other (T-155).

The Xcode project under ``ios/`` is hand-written (no generator, no packages),
so nothing else checks that its pieces line up: every object the project file
names exists, the folders it builds from exist, the bundle id and team live
only in ``ios/Config/MindFlock.xcconfig``, Info.plist asks for no transport
exception, every colour and image the Swift code names is in the asset
catalog in the 1.0 tokens' values, the icon is a 1024 px opaque PNG, nothing
logs a secret, and ``docs/ios-bridge.md`` names every call the bridge reads.
T-157 adds the notification service extension (a third target, sharing the
``Shared`` folder with the app), its entitlements, and checks that the Swift
tests use ``relay/contract/vectors.toml`` as it is now. T-158 adds the
widget extension (widgets and the Live Activity, sharing ``Glance`` with the
app) and the share extension, each with its own entitlements and Info.plist,
and a copy of the app's colour sets for both.
Runs anywhere: no Xcode needed.
"""

from __future__ import annotations

import json
import plistlib
import re
import struct
import tomllib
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
EXT_INFO = IOS / "Config" / "NotificationService-Info.plist"
WIDGETS_INFO = IOS / "Config" / "Widgets-Info.plist"
SHARE_INFO = IOS / "Config" / "Share-Info.plist"
EXT_ASSETS = IOS / "ExtensionAssets" / "Colors.xcassets"
VECTORS = ROOT / "relay" / "contract" / "vectors.toml"
#: The folders the app's and the extension's code is built from.
SOURCE_FOLDERS = (
    "MindFlock",
    "Shared",
    "NotificationService",
    "Glance",
    "WidgetExtension",
    "ShareExtension",
)


def swift_sources() -> list[Path]:
    return sorted(p for d in SOURCE_FOLDERS for p in (IOS / d).rglob("*.swift"))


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
    # T-157: the notification service extension that opens sealed notes.
    assert ("NotificationService", "com.apple.product-type.app-extension") in targets
    # T-158: widgets and the Live Activity; the share sheet.
    assert ("Widgets", "com.apple.product-type.app-extension") in targets
    assert ("Share", "com.apple.product-type.app-extension") in targets
    # T-159: the reviewer's path through the demo, from a fresh install, and
    # the App Store screenshots (ios/scripts/app_store_shots.sh).
    assert ("MindFlockUITests", "com.apple.product-type.bundle.ui-testing") in targets
    assert list(objs.values()).count("PBXNativeTarget") == 6
    assert "objectVersion = 77;" in text  # folder-synchronised groups


def test_the_synchronised_folders_and_config_files_exist():
    text = pbx_text()
    groups = re.findall(
        r"isa = PBXFileSystemSynchronizedRootGroup;\s*path = ([\w./-]+);", text
    )
    assert sorted(groups) == [
        "ExtensionAssets",
        "Glance",
        "MindFlock",
        "MindFlockTests",
        "MindFlockUITests",
        "NotificationService",
        "ShareExtension",
        "Shared",
        "WidgetExtension",
    ]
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
    for name in (
        "App",
        "Pairing",
        "Connection",
        "Lock",
        "FirstLaunch",
        "Demo",
        "Notifications",
        "Widgets",
        "Share",
        "Intents",
    ):
        assert list((IOS / "MindFlock" / name).glob("*.swift")), name


def target_block(name: str) -> str:
    text = pbx_text()
    return re.search(
        r"isa = PBXNativeTarget;(?:(?!isa = PBXNativeTarget;).)*?name = %s;.*?productType"
        % name,
        text,
        re.S,
    ).group(0)


def test_the_extension_is_embedded_and_shares_the_shared_folder():
    text = pbx_text()
    app, ext = target_block("MindFlock"), target_block("NotificationService")
    # Both compile Shared (keys, sealed notes, categories); only the app
    # embeds the extension, and builds it first.
    assert "/* Shared */" in app and "/* Shared */" in ext
    assert "/* NotificationService */" in ext and "/* MindFlock */" not in ext
    assert "Embed Foundation Extensions" in app
    assert "PBXTargetDependency" in app
    assert re.search(r"dstSubfolderSpec = 13;", text)
    assert "NotificationService.appex in Embed Foundation Extensions" in text
    assert '"$(MF_BUNDLE_ID).NotificationService"' in text
    # Debug and Release of each of the three extensions.
    assert text.count("APPLICATION_EXTENSION_API_ONLY = YES;") == 6


def test_the_t158_extensions_are_embedded_with_what_they_need():
    text = pbx_text()
    app = target_block("MindFlock")
    widgets, share = target_block("Widgets"), target_block("Share")
    # The app draws the Live Activity's view model too (Glance); the
    # extensions never compile the app's own folder.
    assert "/* Glance */" in app
    for block, own in ((widgets, "WidgetExtension"), (share, "ShareExtension")):
        assert f"/* {own} */" in block
        assert "/* Shared */" in block and "/* ExtensionAssets */" in block
        assert "/* MindFlock */" not in block
    assert "/* Glance */" in widgets and "/* Glance */" not in share
    for name in ("Widgets", "Share"):
        assert f"{name}.appex in Embed Foundation Extensions" in text
        assert f'"$(MF_BUNDLE_ID).{name}"' in text
    assert app.count("PBXTargetDependency") == 3
    # The tests also compile the share sheet, to draw it and read its items.
    assert "/* ShareExtension */" in target_block("MindFlockTests")


def test_the_t158_extension_info_plists():
    widgets = plistlib.loads(WIDGETS_INFO.read_bytes())
    assert widgets["NSExtension"] == {
        "NSExtensionPointIdentifier": "com.apple.widgetkit-extension"
    }
    share = plistlib.loads(SHARE_INFO.read_bytes())["NSExtension"]
    assert share["NSExtensionPointIdentifier"] == "com.apple.share-services"
    assert share["NSExtensionPrincipalClass"] == (
        "$(PRODUCT_MODULE_NAME).ShareViewController"
    )
    # Text and one web link; no pictures or files (they are not sent).
    assert share["NSExtensionAttributes"]["NSExtensionActivationRule"] == {
        "NSExtensionActivationSupportsText": True,
        "NSExtensionActivationSupportsWebURLWithMaxCount": 1,
    }
    for info in (widgets, plistlib.loads(SHARE_INFO.read_bytes())):
        assert info["MFAppBundleID"] == "$(MF_BUNDLE_ID)"
        assert info["CFBundleIdentifier"] == "$(PRODUCT_BUNDLE_IDENTIFIER)"
    app = plistlib.loads(INFO.read_bytes())
    assert app["NSSupportsLiveActivities"] is True
    assert "on this iPhone" in app["NSSpeechRecognitionUsageDescription"]


def test_the_extension_colours_are_the_apps():
    # The extensions cannot read the app's catalog: a copy, kept equal.
    sets = sorted(p.name for p in EXT_ASSETS.glob("*.colorset"))
    assert sets, "no colour sets"
    for name in sets:
        mine = json.loads((EXT_ASSETS / name / "Contents.json").read_text())
        apps = json.loads((ASSETS / name / "Contents.json").read_text())
        assert mine == apps, name
    names = set()
    for d in ("Glance", "WidgetExtension", "ShareExtension"):
        for p in (IOS / d).rglob("*.swift"):
            names |= set(re.findall(r'Color\("(\w+)"\)', p.read_text()))
    assert names <= {n.removesuffix(".colorset") for n in sets}, names


def test_the_entitlements_share_one_app_group_and_keychain_group():
    text = pbx_text()
    files = set(re.findall(r"CODE_SIGN_ENTITLEMENTS = ([\w./-]+);", text))
    assert files == {
        "Config/MindFlock.entitlements",
        "Config/NotificationService.entitlements",
        "Config/Widgets.entitlements",
        "Config/Share.entitlements",
    }
    for f in files:
        ent = plistlib.loads((IOS / f).read_bytes())
        # The app group id doubles as the Keychain access group: no team prefix
        # is written anywhere (CONTRACT.md §2.1: the extension reads the keys).
        assert ent["com.apple.security.application-groups"] == [
            "group.$(MF_BUNDLE_ID)"
        ], f
        assert ent["keychain-access-groups"] == ["group.$(MF_BUNDLE_ID)"], f
    app = plistlib.loads((IOS / "Config" / "MindFlock.entitlements").read_bytes())
    assert app["aps-environment"] == "$(MF_APS_ENVIRONMENT)"
    assert xcconfig()["MF_APS_ENVIRONMENT"] == "development"


def test_the_extension_info_plist():
    info = plistlib.loads(EXT_INFO.read_bytes())
    ext = info["NSExtension"]
    assert ext["NSExtensionPointIdentifier"] == "com.apple.usernotifications.service"
    assert (
        ext["NSExtensionPrincipalClass"] == "$(PRODUCT_MODULE_NAME).NotificationService"
    )
    assert info["MFAppBundleID"] == "$(MF_BUNDLE_ID)"
    assert info["CFBundleVersion"] == "$(CURRENT_PROJECT_VERSION)"
    app = plistlib.loads(INFO.read_bytes())
    assert app["MFAppBundleID"] == "$(MF_BUNDLE_ID)"
    # A background `clear` push (CONTRACT.md §4.5) wakes the app.
    assert app["UIBackgroundModes"] == ["remote-notification"]


def vectors() -> dict:
    return tomllib.loads(VECTORS.read_text(encoding="utf-8"))


def test_the_swift_tests_use_the_contract_vectors_as_they_are_now():
    # The phone's crypto is checked byte for byte against vectors.toml
    # (CONTRACT.md: "check against the regenerated vectors"); a regenerated
    # file must not leave the Swift tests on old values.
    v = vectors()
    assert v["contract_version"] == 3
    tests = IOS / "MindFlockTests"
    push = (tests / "PushPairingTests.swift").read_text(encoding="utf-8")
    for key in (
        "phone_private_hex",
        "phone_public_hex",
        "computer_public_hex",
        "shared_secret_hex",
        "push_secret_hex",
        "phone_uid_hex",
        "phone_key_proof_hex",
        "computer_key_proof_hex",
        "hkdf_info_aead_hex",
        "aead_key_hex",
        "sender_token_hex",
        "sender_token_sha256_hex",
    ):
        assert f'"{v[key]}"' in push, key
    for key in ("pair_request_push_json", "pair_response_push_json"):
        assert json.dumps(v[key]) in push, key
    notes = (tests / "SealedNoteTests.swift").read_text(encoding="utf-8")
    for key in (
        "blob_base64",
        "activity_state_blob_base64",
        "activity_attributes_blob_base64",
        "activity_id",
    ):
        assert f'"{v[key]}"' in notes, key
    assert json.dumps(v["message_json"]) in notes
    assert v["aead_key_hex"] in notes


def _relay_config():
    """The relay's config module, loaded from its file: ``relay`` is a
    namespace package, so what ``import relay`` finds depends on sys.path
    (tests/unit/relay is a package too), and on what ran before."""
    import importlib.util
    import sys

    name = "_ios_test_relay_config"
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "relay" / "mindflock_relay" / "config.py"
    )
    mod = importlib.util.module_from_spec(spec)
    # Its dataclasses look their module up while it runs: listed for that
    # moment only, so nothing of this load is left for another test.
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(name, None)
    return mod


def test_the_app_knows_every_card_kind_the_relay_sends():
    # One notification category per kind, with that id (CONTRACT.md §4.3).
    relay_config = _relay_config()

    # The relay delivers open-only kinds too (the phone decrypts them and
    # shows "Open in MindFlock"); only the answered ones get Yes / No.
    swift = (IOS / "Shared" / "CardNote.swift").read_text(encoding="utf-8")
    listed = re.search(r"static let alertKinds = \[(.*?)\]", swift, re.S).group(1)
    kinds = set(re.findall(r'"([\w-]+)"', listed))
    only = re.search(r"static let openOnlyKinds = \[(.*?)\]", swift, re.S).group(1)
    open_only = set(re.findall(r'"([\w-]+)"', only))
    assert open_only == {"k-finish"}
    assert open_only <= set(
        relay_config.DEFAULT_KINDS
    ), "an open-only kind the relay never sends"
    assert (
        kinds
        == set(relay_config.DEFAULT_KINDS)
        - set(relay_config.DEFAULT_BACKGROUND_KINDS)
        - open_only
    )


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
