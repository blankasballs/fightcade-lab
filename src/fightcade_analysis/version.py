"""Canonical Fightcade Lab Companion version and strict semver comparison helpers."""

from __future__ import annotations

import re

COMPANION_VERSION = "0.1.10"

_SEMVER_RE = re.compile(r"^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$", re.IGNORECASE)


def parse_semver(raw: object) -> tuple[int, int, int]:
    """Parse a strict `major.minor.patch` (optional leading `v`) version string.

    Rejects empty strings, prerelease tags, build metadata, or malformed numbers.
    """
    text = str(raw or "").strip()
    m = _SEMVER_RE.match(text)
    if not m:
        raise ValueError(f"Invalid semantic version: {raw!r}")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def is_version_older(current: object, target: object) -> bool:
    """Return True strictly when `current < target` under 3-part semver ordering."""
    return parse_semver(current) < parse_semver(target)
