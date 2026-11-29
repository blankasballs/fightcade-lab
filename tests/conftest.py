"""Pytest session configuration for Fightcade Lab."""
from __future__ import annotations

import os

# Prevent any unit/integration test from posting diagnostic reports to live production Cloud D1.
# Tests that explicitly verify send_diagnostic_report() can unset FC_DISABLE_DIAGNOSTICS via monkeypatch.
os.environ.setdefault("FC_DISABLE_DIAGNOSTICS", "1")
