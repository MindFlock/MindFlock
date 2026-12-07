"""Pinned third-party installers the engine may run.

The uv installer pin lives in TWO places that must agree: ``install.sh``
(which runs before any Python exists) and here (the doctor's uv fix, see
:func:`backend.doctor.check_uv`). The weekly ``bump-uv-pin`` workflow rewrites
both, and ``tests/unit/test_pins.py`` fails the moment they drift.
"""

# sha256 of https://astral.sh/uv/<UV_PINNED_VERSION>/install.sh
UV_PINNED_VERSION = "0.13.13"
UV_INSTALLER_SHA256 = "6a1d7a83617dc91eaf8a991bc49a9995582d729805fb49eccc4706e9066c0f4d"  # pragma: allowlist secret
