"""Validate every extra font and its original license without using a network or cache."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts/engine"), str(ROOT / "scripts")]


def verify():
    from skill_font_cloud import _coverage, _extract, catalog

    library = ROOT / "resources/fonts"
    data = ROOT / "scripts/data"
    entries = catalog()
    expected = {r["sha256"] + ".bin" for r in entries.values()}
    actual = {p.name for p in library.glob("*.bin")}
    if not expected or expected != actual:
        raise ValueError(
            f"Unexpected or missing font packs: {sorted(actual ^ expected)}"
        )
    total = 0
    for name, row in entries.items():
        filename = library / (row["sha256"] + ".bin")
        if filename.is_symlink():
            raise ValueError(f"Unexpected link for {name}")
        raw = _extract(filename.read_bytes(), row)
        notices = list(data.glob(name.replace(" ", "") + "-*.txt"))
        if (
            len(notices) != 1
            or hashlib.sha256(notices[0].read_bytes()).hexdigest()
            != row["notice_sha256"]
        ):
            raise ValueError(f"License mismatch for {name}")
        if not raw.startswith(b"\x00\x01\x00\x00") or len(_coverage(name)) != 8192:
            raise ValueError(f"Invalid font data for {name}")
        total += filename.stat().st_size
    print(f"{len(entries)} font families and licenses verified ({total:,} bytes).")


if __name__ == "__main__":
    verify()
