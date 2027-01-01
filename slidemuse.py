#!/usr/bin/env python3
"""One entry point for SlideMuse's existing local tools (no new dependencies)."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMMANDS = {
    "local": ("scripts/slidemuse.py", (), "Local layout, OCR, editing, guides and real render checks. See local --help"),
    "workbuddy": ("scripts/workbuddy_delivery.py", (), "Set up and check WorkBuddy's preview and delivery hooks"),
    "style-overview": ("scripts/build_style_overview.py", (), "Label style cards or compare four in one image"),
    "style-reference": ("scripts/style_reference.py", (), "Bind a single-page visual reference to the selected style"),
    "produce": ("scripts/page_production.py", (), "Compose, resume and review Page Spec image production"),
    "doctor": ("scripts/doctor.py", (), "Check Python, dependencies and renderer discovery"),
    "init": ("scripts/init_deck.py", (), "Create a job from prepared specifications"),
    "check": ("scripts/run_deck.py", ("--check",), "Read-only job preflight"),
    "run": ("scripts/run_deck.py", (), "Build, render, evaluate or resume a job"),
    "render": ("scripts/render_deck.py", (), "Render an existing PPTX for review"),
    "validate": ("scripts/validate_page_spec.py", (), "Validate a Page Spec"),
    "audit": ("scripts/audit_editability.py", (), "Audit native PPTX objects"),
    "review": ("scripts/review_panel.py", (), "Export a review panel or import its records"),
    "rebuild": ("scripts/editable_backend.py", (), "Complete image-to-editable backend; see references/editable-backend.md"),
    "generate": ("scripts/generate_backend.py", (), "Default slide production: generate start <page-spec>; see references/generate-backend.md"),
}


# Keep original Page Spec/Scene command names. Commands shared by both engines
# (e.g. doctor, generate) use the local prefix to select the new implementation.
for _name in (
    "install", "安装", "workflow", "guide", "density", "draft", "plan", "prepare",
    "scan", "images", "build", "probe", "objects", "verify", "fonts", "reference-map",
    "batch-edit", "chapter-links", "compare-page", "layer-check", "probe-length",
    "inherit-style", "split-picture", "replace-picture", "revise-page", "queue",
    "fix-word", "welcome", "shown", "choose", "intake", "gallery", "preview",
    "display", "select", "image-check", "inspect", "publish", "paragraph-plan",
    "render-proof", "stabilize", "font-check", "object-list", "refresh-preview", "poster",
):
    COMMANDS[_name] = ("scripts/slidemuse.py", (_name,), f"Alias for local {_name}")


def skill_version(root: Path) -> str:
    try:
        text = (root / "manifest.yaml").read_text(encoding="utf-8-sig")
    except OSError:
        return "unknown"
    match = re.search(r"^version:\s*(\d+\.\d+\.\d+)\s*$", text, re.MULTILINE)
    return match.group(1) if match else "unknown"


def runtime_python(root: Path) -> Path:
    """Use this installation's environment, even after the directory is moved."""
    candidate = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # Do not resolve POSIX venv symlinks: their path selects pyvenv.cfg.
    return candidate.absolute() if candidate.is_file() else Path(sys.executable)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Common tasks:
  install (安装)                    Prepare local components after registration
  workflow --work ./deck --advance  Start or resume a deck
  scan INPUT ./scan                 Read pages for reconstruction
  object-list INPUT.pptx            Inspect editable objects
  local --help                      Browse local tools, including local doctor and local generate

Page Spec / Scene: init, validate, generate, produce, rebuild, run, render, audit.
Use <command> --help for options or --list-commands for all commands and aliases.""",
    )
    parser.add_argument("--version", action="version", version="SlideMuse " + skill_version(ROOT))
    parser.add_argument("--list-commands", action="store_true", help="show every command and alias")
    parser.add_argument("command", nargs="?", choices=COMMANDS, metavar="command")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.list_commands:
        for name, (_, _, description) in COMMANDS.items():
            print(f"  {name:18} {description}")
        return 0
    if args.command is None:
        parser.print_help()
        return 0
    relative, extra, _ = COMMANDS[args.command]
    script = ROOT / relative
    if not script.is_file():
        parser.exit(2, f"slidemuse: missing packaged tool: {relative}. Reinstall SlideMuse.\n")
    command = [str(runtime_python(ROOT)), str(script)]
    if relative == "scripts/slidemuse.py":
        command.extend([*extra, *args.arguments])
    else:
        command.extend([*args.arguments, *extra])
    try:
        # Keep cwd, stdin/stdout/stderr and exit codes identical to direct scripts.
        return subprocess.run(command, check=False).returncode
    except OSError as error:
        parser.exit(2, f"slidemuse: cannot start {command[0]}: {error}\n")
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    # The Chinese install alias is included in argparse help and error output.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
