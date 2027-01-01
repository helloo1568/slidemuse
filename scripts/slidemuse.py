#!/usr/bin/env python3
"""Run the local engine from Python source. No generated code or signing step."""

import json
import sys
from pathlib import Path


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.version_info < (3, 10):  # noqa: UP036 - show a readable error before imports
        raise ValueError("请使用 Python 3.10 或更新版本。")
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts / "engine"), str(scripts)]
    from skill_runtime import boot

    return boot()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:  # noqa: BLE001 - emit structured failures at the CLI boundary
        print(
            json.dumps(
                {"ok": False, "error": str(error) or type(error).__name__},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        raise SystemExit(2)
