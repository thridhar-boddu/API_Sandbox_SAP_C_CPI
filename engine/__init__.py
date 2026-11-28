"""Local Integration & Transformation Lab Engine."""
from __future__ import annotations

import sys
from pathlib import Path


def get_sftp_root() -> Path:
    """Return a persistent sftp_drop directory both in source mode and PyInstaller .exe mode."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent.parent
    root = base / "sftp_drop"
    root.mkdir(parents=True, exist_ok=True)
    return root
