"""The iPhone app's App Store files agree with the code and with Apple (T-159).

Runs anywhere, no Xcode: the privacy manifest lists exactly the
required-reason APIs the Swift code uses and the data docs/ios-privacy.md
declares; the app's copy of the relay's paragraph is the relay's, word for
word; the export-compliance key matches an app that links only Apple's
frameworks; the privacy policy's address comes from the xcconfig; the listing
fits Apple's limits and says it needs a computer; every owner blank is listed;
and the committed screenshots are sizes App Store Connect accepts, with no
alpha channel.
"""

from __future__ import annotations

import importlib.util
import plistlib
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "ios"
MANIFEST = IOS / "Shared" / "PrivacyInfo.xcprivacy"
PBX = IOS / "MindFlock.xcodeproj" / "project.pbxproj"
INFO = IOS / "Config" / "Info.plist"
XCCONFIG = IOS / "Config" / "MindFlock.xcconfig"
ABOUT = IOS / "MindFlock" / "App" / "AboutView.swift"
META = IOS / "fastlane" / "metadata"
SHOTS = IOS / "fastlane" / "screenshots" / "en-US"
APP_STORE_DOC = IOS / "APP-STORE.md"
PRIVACY_DOC = ROOT / "docs" / "ios-privacy.md"
#: Everything compiled into the app or an extension (not the tests).
APP_SOURCES = (
    "MindFlock",
    "Shared",
    "NotificationService",
    "Glance",
    "WidgetExtension",
    "ShareExtension",
)


def swift_sources() -> list[Path]:
    return sorted(p for d in APP_SOURCES for p in (IOS / d).rglob("*.swift"))


def code(path: Path) -> str:
    """The file without // comments, so a comment naming an API is not a use."""
    return "\n".join(
        line.split("//", 1)[0] for line in path.read_text("utf-8").splitlines()
    )


def manifest() -> dict:
    return plistlib.loads(MANIFEST.read_bytes())


# ---------------------------------------------------------------------------
# The privacy manifest


#: Apple's required-reason API categories, and how each shows in Swift
#: (developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api).
REQUIRED_REASON = {
    "NSPrivacyAccessedAPICategoryUserDefaults": r"\bUserDefaults\b|@AppStorage|NSUserDefaults",
    "NSPrivacyAccessedAPICategoryFileTimestamp": (
        r"creationDate|modificationDate|contentModificationDate|\.attributesOfItem|"
        r"getattrlist|\bstat\(|\bfstat\(|\blstat\(|NSFileCreationDate|NSFileModificationDate|"
        r"fileModificationDate|resourceValues\(forKeys"
    ),
    "NSPrivacyAccessedAPICategorySystemBootTime": (
        r"systemUptime|mach_absolute_time|kern\.boottime|clock_gettime|"
        r"ContinuousClock|SuspendingClock|DispatchTime\.now"
    ),
    "NSPrivacyAccessedAPICategoryDiskSpace": (
        r"volumeAvailableCapacity|volumeTotalCapacity|systemFreeSize|systemSize|"
        r"\bstatfs\b|\bstatvfs\b|NSFileSystemFreeSize|NSFileSystemSize"
    ),
    "NSPrivacyAccessedAPICategoryActiveKeyboards": r"activeInputModes",
}


def used_categories() -> set[str]:
    text = "\n".join(code(p) for p in swift_sources())
    return {cat for cat, rx in REQUIRED_REASON.items() if re.search(rx, text)}


def test_the_manifest_lists_exactly_the_required_reason_apis_the_code_uses():
    declared = {
        d["NSPrivacyAccessedAPIType"]: d["NSPrivacyAccessedAPITypeReasons"]
        for d in manifest()["NSPrivacyAccessedAPITypes"]
    }
    assert set(declared) == used_categories()
    assert declared["NSPrivacyAccessedAPICategoryUserDefaults"] == ["CA92.1"]


def test_user_defaults_are_only_the_apps_own():
    # CA92.1 covers defaults only the app itself reads; an app-group suite
    # (shared with the extensions) would need 1C8F.1 as well.
    for p in swift_sources():
        assert "suiteName" not in code(p), p


def test_the_manifest_declares_no_tracking_and_the_documented_data():
    m = manifest()
    assert m["NSPrivacyTracking"] is False
    assert m["NSPrivacyTrackingDomains"] == []
    kinds = {}
    for d in m["NSPrivacyCollectedDataTypes"]:
        assert d["NSPrivacyCollectedDataTypeLinked"] is False
        assert d["NSPrivacyCollectedDataTypeTracking"] is False
        assert d["NSPrivacyCollectedDataTypePurposes"] == [
            "NSPrivacyCollectedDataTypePurposeAppFunctionality"
        ]
        kinds[d["NSPrivacyCollectedDataType"]] = d
    assert set(kinds) == {
        "NSPrivacyCollectedDataTypeDeviceID",
        "NSPrivacyCollectedDataTypeOtherDiagnosticData",
    }
    # The label's answers in docs/ios-privacy.md say the same.
    doc = PRIVACY_DOC.read_text("utf-8")
    for words in ("Device ID", "Other Diagnostic Data"):
        assert re.search(rf"\*\*{words}\*\*[^|]*\|\s*\*\*Collected\*\*", doc), words
    for name in kinds:
        assert f"`{name}`" in doc, name


def test_the_manifest_reaches_the_app_and_every_extension():
    # It sits in Shared/, a synchronised folder: every target that builds
    # from Shared copies it into its own bundle.
    text = PBX.read_text("utf-8")
    shared = re.search(
        r"([0-9A-F]{24}) /\* Shared \*/ = \{\s*isa = PBXFileSystemSynchronizedRootGroup;",
        text,
    ).group(1)
    targets = re.findall(
        r"isa = PBXNativeTarget;.*?fileSystemSynchronizedGroups = \((.*?)\);"
        r".*?name = (\w+);.*?productType = \"([^\"]+)\"",
        text,
        re.S,
    )
    shipped = {
        name: shared in groups
        for groups, name, kind in targets
        if kind.endswith(("application", "app-extension"))
    }
    assert shipped == {
        "MindFlock": True,
        "NotificationService": True,
        "Widgets": True,
        "Share": True,
    }
    assert not list(
        (IOS / "MindFlock").rglob("PrivacyInfo.xcprivacy")
    ), "a second copy in the app's own folder would collide in the bundle"


# ---------------------------------------------------------------------------
# Settings › About


def relay_disclosure():
    spec = importlib.util.spec_from_file_location(
        "relay_disclosure", ROOT / "relay" / "mindflock_relay" / "disclosure.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_apps_relay_paragraph_is_the_relays_word_for_word():
    d = relay_disclosure()
    swift = ABOUT.read_text("utf-8")
    paragraph = re.search(r'static let paragraph = #"(.*?)"#', swift, re.S).group(1)
    title = re.search(r'static let title = "([^"]*)"', swift).group(1)
    assert paragraph == d.WHAT_THE_RELAY_SEES
    assert title == d.TITLE
    assert d.OFF_SWITCH_SENTENCE not in paragraph


@pytest.mark.parametrize("doc", ["docs/iphone.md", "docs/ios-privacy.md"])
def test_the_docs_quote_the_relay_paragraph_word_for_word(doc):
    assert relay_disclosure().WHAT_THE_RELAY_SEES in (ROOT / doc).read_text("utf-8")


def test_the_privacy_policy_address_comes_from_the_xcconfig():
    info = plistlib.loads(INFO.read_bytes())
    assert info["MFPrivacyPolicyURL"] == "$(MF_PRIVACY_POLICY_URL)"
    assert re.search(r"^MF_PRIVACY_POLICY_URL =", XCCONFIG.read_text("utf-8"), re.M)
    assert '"MFPrivacyPolicyURL"' in ABOUT.read_text("utf-8")


# ---------------------------------------------------------------------------
# Export compliance

#: Apple's own frameworks: the only modules the app and its extensions import.
APPLE_MODULES = {
    "ActivityKit",
    "AppIntents",
    "AVFoundation",
    "Combine",
    "CryptoKit",
    "Foundation",
    "ImageIO",
    "LocalAuthentication",
    "Network",
    "os",
    "Security",
    "Speech",
    "SwiftUI",
    "UIKit",
    "UniformTypeIdentifiers",
    "UserNotifications",
    "WebKit",
    "WidgetKit",
}


def test_encryption_is_only_apples_so_the_key_says_exempt():
    info = plistlib.loads(INFO.read_bytes())
    assert info["ITSAppUsesNonExemptEncryption"] is False
    imported = set()
    for p in swift_sources():
        imported |= set(re.findall(r"^\s*import\s+(\w+)", p.read_text("utf-8"), re.M))
    assert imported <= APPLE_MODULES, imported - APPLE_MODULES
    pbx = PBX.read_text("utf-8")
    assert "XCRemoteSwiftPackageReference" not in pbx, "no packages"
    assert "XCLocalSwiftPackageReference" not in pbx, "no packages"


# ---------------------------------------------------------------------------
# The listing

OWNER = "[OWNER"


def text(rel: str) -> str:
    return (META / rel).read_text("utf-8").rstrip("\n")


#: Apple's limits (App Store Connect help, read 2026-12-26).
LIMITS = {
    "en-US/name.txt": 30,
    "en-US/subtitle.txt": 30,
    "en-US/promotional_text.txt": 170,
    "en-US/description.txt": 4000,
    "en-US/release_notes.txt": 4000,
}


@pytest.mark.parametrize("rel,limit", sorted(LIMITS.items()))
def test_the_listing_fits_apples_limits(rel, limit):
    t = text(rel)
    if t.startswith(OWNER):
        return
    assert 0 < len(t) <= limit, (rel, len(t))


def test_keywords_and_review_notes_fit_in_bytes():
    kw = text("en-US/keywords.txt")
    assert len(kw.encode()) <= 100
    assert all(len(k.strip()) > 2 for k in kw.split(","))
    assert len(text("review_information/notes.txt").encode()) <= 4000


def test_the_listing_says_plainly_it_needs_your_computer():
    for rel in ("en-US/description.txt", "en-US/promotional_text.txt"):
        assert "needs mindflock running on your computer" in text(rel).lower(), rel
    assert "Try a demo flock" in text("review_information/notes.txt")


def test_every_owner_blank_is_listed_for_the_owner():
    doc = APP_STORE_DOC.read_text("utf-8")
    blanks = sorted(
        str(p.relative_to(IOS))
        for p in META.rglob("*.txt")
        if OWNER in p.read_text("utf-8")
    )
    assert blanks, "the blanks are expected until the owner fills them"
    for rel in blanks:
        assert (
            f"`{rel}`" in doc
        ), f"{rel} has a blank that ios/APP-STORE.md does not list"


# ---------------------------------------------------------------------------
# Screenshots

#: iPhone sizes App Store Connect accepts, portrait (screenshot specifications).
ACCEPTED = {
    (1320, 2868),
    (1290, 2796),
    (1260, 2736),  # Dynamic Island, large
    (1206, 2622),
    (1179, 2556),  # Dynamic Island, medium (the required set)
    (1284, 2778),
    (1242, 2688),  # Face ID, large
    (1170, 2532),
    (1125, 2436),
    (1080, 2340),  # Face ID, medium
}


def png_header(path: Path) -> tuple[int, int, int]:
    raw = path.read_bytes()[:26]
    assert raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR", path
    width, height = struct.unpack(">II", raw[16:24])
    return width, height, raw[25]


def test_the_screenshots_are_accepted_sizes_with_no_alpha():
    shots = sorted(SHOTS.glob("*.png"))
    assert shots, "ios/scripts/app_store_shots.sh writes them"
    sizes = set()
    for p in shots:
        w, h, colour = png_header(p)
        assert (w, h) in ACCEPTED, (p.name, w, h)
        assert colour in (
            0,
            2,
        ), f"{p.name} has an alpha channel (PNG colour type {colour})"
        sizes.add((w, h))
    assert (1206, 2622) in sizes or (1179, 2556) in sizes, "the required medium set"
