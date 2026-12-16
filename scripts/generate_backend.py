#!/usr/bin/env python3
"""Run the complete pinned codex-ppt image-generation backend inside SlideMuse."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = Path("vendor/codex-ppt")
SKILL = Path("skills/codex-ppt")
MODULES = {"python-pptx": "pptx", "Pillow": "PIL", "openai": "openai", "filelock": "filelock"}
FEATURES = ["outline-driven-slide-jobs", "per-slide-prompt-preparation",
            "slide-dispatch-and-result-state", "slide-blocker-recording", "blocked-slide-retry-with-history",
            "image-deck-assembly", "speech-md-to-slide-notes", "slide-status-summary",
            "shared-runtime-venv-and-env-configuration", "optional-api-image-generation",
            "optional-chroma-key-matte-removal"]
SCRIPTS = {
    "status": "scripts/slide_job_status.py",
    "prepare": "scripts/prepare_slide_prompts.py",
    "dispatch": "scripts/record_slide_dispatch.py",
    "result": "scripts/record_slide_result.py",
    "blocker": "scripts/record_slide_blocker.py",
    "assemble": "scripts/assemble_ppt.py",
    "chroma": "scripts/remove_chroma_key.py",
    "runtime": "scripts/codex_ppt_runtime.py",
    "image": "scripts/image_gen.py",
}
FYAI_DEFAULT_BASE_URL = "https://fyai.uk/v1"
FYAI_DEFAULT_MODEL = "gpt-image-2.6-sunburst"
COMPATIBLE_API_DEFAULT_MODEL = "gpt-image-2.6"


def prepare(argv, script, env, *, production=False):
    from generation_delivery import (
        from_page_spec,
        prepare_spec,
        prepared_contract_files,
    )
    from json_io import read_json
    if "--help" in argv or "-h" in argv:
        print("SlideMuse additions: --page-spec <approved Page Spec> instead of --spec; current content rules are checked before writing jobs.")
        return subprocess.run([sys.executable, str(script), *argv], env=env, check=False).returncode
    parser = argparse.ArgumentParser(description="Prepare generation jobs from approved, role-aware content.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--spec", type=Path)
    source.add_argument("--page-spec", type=Path)
    source.add_argument("--write-template", type=Path)
    parser.add_argument("--out-dir", type=Path)
    args, extra = parser.parse_known_args(argv)
    if args.write_template:
        if args.write_template.exists():
            raise ValueError("Template already exists")
        from generation_delivery import write
        write(args.write_template, read_json(ROOT / "examples/generation-content.example.json"))
        return 0
    if args.out_dir is None:
        raise ValueError("--out-dir is required")
    spec = from_page_spec(args.page_spec.resolve()) if args.page_spec else read_json(args.spec)
    spec.pop("production_source", None)
    if production:
        spec["production_source"] = args.page_spec.name
    spec = prepare_spec(spec)
    source_path = (args.page_spec or args.spec).resolve()
    def resolve_images(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "path" and isinstance(item, str) and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", item.strip()):
                    value[key] = str((source_path.parent / item).resolve())
                else:
                    resolve_images(item)
        elif isinstance(value, list):
            for item in value:
                resolve_images(item)
    for slide in spec["slides"]:
        resolve_images(slide.get("required_images", []))
    resolve_images(spec.get("approved_style_reference", {}))
    # Original relative paths in Markdown image references must keep their base.
    # Stage beside the source, so the vendored helper resolves every path as before.
    fd, temporary = tempfile.mkstemp(prefix=".slidemuse-generation-", suffix=".json", dir=source_path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(spec, stream, ensure_ascii=False)
        # The helper builds every output in memory, then commits its prompts,
        # jobs, run state and our content/notes companions under the same lock.
        # Loading this deterministic helper never loads provider credentials.
        previous_path = sys.path[:]
        try:
            sys.path.insert(0, str(script.parent))
            helper = runpy.run_path(str(script))
            result = helper["main"](["--spec", temporary, "--out-dir", str(args.out_dir), *extra],
                                    companion=prepared_contract_files)
        finally:
            sys.path[:] = previous_path
    finally:
        Path(temporary).unlink(missing_ok=True)
    return result


def start(argv, *, root):
    """Choose one production workspace from the approved Page Spec, independent of client."""
    from page_production import execute, workspace
    from validate_page_spec import load_page_spec

    parser = argparse.ArgumentParser(description="Prepare Codex PPT jobs without contacting an image service.")
    parser.add_argument("page_spec", type=Path)
    parser.add_argument("--workers", type=int, default=1, help="Actual available slide workers (default: one host)")
    parser.add_argument("--backend", choices=("builtin", "api"), default="builtin")
    parser.add_argument("--local-composition", action="store_true", help="Use Page Spec for authorized pixel corrections")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be positive")
    path = args.page_spec.resolve()
    spec, _ = load_page_spec(path, strict=True, content=True)
    deck = path.parent / "image-deck"
    if deck.resolve() != deck:
        raise ValueError("Generation directory must not redirect to another location")
    if (deck / "slide_jobs.json").exists():
        raise ValueError(f'Existing deck: resume with generate status "{deck}" --json or use a new workspace')
    if (path.parent / "image-deck.pages.json").exists():
        raise ValueError("Existing image-deck.pages.json: use a new workspace for a new deck")
    reasons = []
    if (workspace(path) / "state.json").exists():
        reasons.append("existing-production")
    if any(s.get("image_origin") or s["image_status"] != "pending" for s in spec["slides"]):
        reasons.append("existing-images")
    if any("preserve_asset" in e for s in spec["slides"] for e in s["elements"]):
        reasons.append("protected-evidence")
    if args.local_composition:
        reasons.append("local-composition")
    if reasons:
        result = execute(path, "prepare")
        print(json.dumps({"engine": "produce", "reasons": reasons, "state": result["state"]}))
        return 0
    if spec["style"].get("decision") == "locked-reference" and not spec["style"].get("tokens", {}).get("reference_images"):
        raise ValueError("A locked template needs a single-page image in style.tokens.reference_images")
    if importlib.util.find_spec("filelock") is None:
        raise ValueError("Missing filelock: install requirements.txt in the SlideMuse environment")
    backend = "built-in image tool" if args.backend == "builtin" else "scripts/image_gen.py"
    with contextlib.redirect_stdout(sys.stderr):
        code = prepare(["--page-spec", str(path), "--out-dir", str(deck),
                        "--selected-backend", backend, "--max-concurrent-slides", str(args.workers)],
                       root / VENDOR / SKILL / SCRIPTS["prepare"], {}, production=True)
    if not code:
        print(json.dumps({"engine": "codex-ppt", "deck": str(deck), "backend": backend,
                          "workers": args.workers, "next": "generate status"}))
    return code


def command_prefix(root=ROOT):
    parts = [sys.executable, str(root / "slidemuse.py"), "generate"]
    if os.name == "nt":
        return "& " + " ".join("'" + part.replace("'", "''") + "'" for part in parts)
    return shlex.join(parts)


def content_sha256(path):
    """Hash text as stored in Git, so verification does not depend on checkout line endings."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def capabilities(root=ROOT, verify=False):
    vendor = root / VENDOR
    provenance = json.loads((vendor / "upstream.json").read_text(encoding="utf-8"))
    dependencies = {name: importlib.util.find_spec(module) is not None
                    for name, module in MODULES.items()}
    result = {"backend": "codex-ppt", "upstream": provenance["repository"],
              "commit": provenance["commit"], "license": provenance["license"],
              "commands": sorted([*SCRIPTS, "start", "review", "retry"]), "features": FEATURES, "dependencies": dependencies,
              "dependencies_ready": all(dependencies.values()),
              "core_ready": all(ok for name, ok in dependencies.items() if name != "openai"),
              "scope": "Availability only; the host agent generates slide images and no network provider is exercised."}
    if verify:
        mismatches = []
        for name, expected in provenance["files"].items():
            expected = provenance.get("patches", {}).get(name, {}).get("sha256", expected)
            path = (vendor / name).resolve()
            if (not path.is_relative_to(vendor.resolve()) or not path.is_file()
                    or content_sha256(path) != expected):
                mismatches.append(name)
        result["source_integrity"] = {"checked": len(provenance["files"]), "mismatches": mismatches}
    return result


def fyai_setup(argv, root=ROOT, offline=False):
    """One-step API image backend setup: bootstrap -> config -> doctor.

    Defaults to the sponsor FengYun AI endpoint; --base-url/--model accept any
    OpenAI-compatible provider. The API key is written to the user-level .env
    and never printed by this wrapper.
    """
    if offline:
        print("SlideMuse: --offline does not support fyai-setup (it needs network).", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(
        description="Configure the API image backend in one step (defaults to sponsor FengYun AI).")
    key = parser.add_mutually_exclusive_group(required=True)
    key.add_argument("--prompt-key", action="store_true", help="Enter the key privately in a terminal.")
    key.add_argument("--api-key",
                     help="Provider API key; stored in the user-level .env, never printed.")
    parser.add_argument("--base-url", default=FYAI_DEFAULT_BASE_URL,
                        help="OpenAI-compatible base URL ending at /v1.")
    parser.add_argument("--model", help=f"Image model name (FengYun default: {FYAI_DEFAULT_MODEL}).")
    args = parser.parse_args(argv)
    if args.prompt_key and not sys.stdin.isatty():
        parser.error("Use --prompt-key in an interactive terminal.")
    runtime = root / VENDOR / SKILL / SCRIPTS["runtime"]
    if not runtime.is_file():
        print("SlideMuse: packaged image-generation backend is missing; reinstall the skill.", file=sys.stderr)
        return 2
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    key_args = ["--prompt-key"] if args.prompt_key else ["--api-key", args.api_key]
    config = ["config", *key_args, "--base-url", args.base_url]
    model = args.model
    if model is None:
        is_fyai = args.base_url.strip().rstrip("/").lower() == FYAI_DEFAULT_BASE_URL
        model = FYAI_DEFAULT_MODEL if is_fyai else COMPATIBLE_API_DEFAULT_MODEL
    config.extend(["--model", model])
    steps = [
        ("bootstrap", ["bootstrap"]),
        ("config", config),
        ("doctor", ["doctor", "--check-api"]),
    ]
    for label, step in steps:
        print(f"SlideMuse fyai-setup: {label}...", flush=True)
        completed = subprocess.run([sys.executable, str(runtime), *step], env=env, check=False)
        if completed.returncode != 0:
            print(f"SlideMuse fyai-setup: {label} failed (exit {completed.returncode}); stopped.", file=sys.stderr)
            return completed.returncode
    print("SlideMuse fyai-setup: done. API image backend configured and verified.")
    return 0


def image_runtime_python(env):
    """Use the same environment that runtime bootstrap and doctor prepare."""
    home = Path(env.get("CODEX_PPT_HOME", "~/.codex-ppt-skill")).expanduser()
    python = home / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # Preserve a POSIX venv symlink path: resolving it would lose pyvenv.cfg.
    # Without a shared runtime, --with-generate installs remain self-contained.
    return python.absolute() if python.is_file() else Path(sys.executable)


def run_backend(argv, root=ROOT, offline=False):
    name = argv[0] if argv else ""
    if name in ("", "--help", "-h"):
        print("SlideMuse generate: " + ", ".join(["start", *sorted(SCRIPTS), "review", "retry", "capabilities", "fyai-setup"]))
        print("Default: start <page-spec.json> [--workers N] [--backend builtin|api]")
        print("prepare --spec <deck.json> OR --page-spec <approved.json> --out-dir <deck>; review <deck> [--init]")
        print("retry <deck> --slide ID --reason TEXT: requeue one blocked page and retain its previous attempt.")
        print("fyai-setup (--prompt-key | --api-key <key>) [--base-url URL] [--model NAME]: one-step API image backend setup.")
        return 0
    if name == "start":
        return start(argv[1:], root=root)
    if name == "review":
        from generation_delivery import REVIEW, review
        parser = argparse.ArgumentParser(description="Create or verify observations of actual generated pages; never auto-approve.")
        parser.add_argument("deck", type=Path)
        parser.add_argument("--record", type=Path)
        parser.add_argument("--init", action="store_true")
        args = parser.parse_args(argv[1:])
        record = args.record or args.deck / REVIEW
        result = review(args.deck.resolve(), record.resolve(), args.init)
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0 if result["status"] in ("pass", "awaiting_review") else 1
    if name == "retry":
        from generation_delivery import retry
        parser = argparse.ArgumentParser(description="Retry one blocked page, retaining its prior attempt and other completed pages.")
        parser.add_argument("deck", type=Path)
        parser.add_argument("--slide", required=True)
        parser.add_argument("--reason", required=True)
        args = parser.parse_args(argv[1:])
        print(json.dumps(retry(args.deck, args.slide, args.reason), ensure_ascii=True, indent=2))
        return 0
    if name == "fyai-setup":
        return fyai_setup(argv[1:], root=root, offline=offline)
    if name not in SCRIPTS:
        print(f"SlideMuse: choose one of: {', '.join([*sorted(SCRIPTS), 'review', 'retry', 'fyai-setup'])}", file=sys.stderr)
        return 2
    if offline and name in ("runtime", "image"):
        # The shared runtime creates a venv, writes user-level credentials and can probe an API.
        print("SlideMuse: --offline does not support the networked runtime commands.", file=sys.stderr)
        return 2
    if name == "image" and (len(argv) < 2 or argv[1] not in ("generate", "edit", "--help", "-h")):
        raise ValueError("Use image generate or image edit for one independent image request")
    script = root / VENDOR / SKILL / SCRIPTS[name]
    if not script.is_file():
        print("SlideMuse: packaged image-generation backend is missing; reinstall the skill.", file=sys.stderr)
        return 2
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    if offline:
        # Isolate every config and credential path the backend could discover.
        env["CODEX_PPT_HOME"] = os.path.join(tempfile.gettempdir(), "slidemuse-offline-codex-ppt")
        for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_PPT_IMAGE_MODEL"):
            env.pop(key, None)
    try:
        if name == "prepare":
            return prepare(argv[1:], script, env)
        if name == "assemble":
            from generation_delivery import assemble
            return assemble(argv[1:], script)
        python = image_runtime_python(env) if name == "image" else Path(sys.executable)
        return subprocess.run([str(python), str(script), *argv[1:]], env=env, check=False).returncode
    except KeyboardInterrupt:
        return 130


def main(argv=None):
    # Keep wrapper diagnostics consistent with its UTF-8 backend, including
    # rejected commands containing Chinese paths on legacy Windows locales.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argv = list(sys.argv[1:] if argv is None else argv)
    offline = bool(argv and argv[0] == "--offline")
    if offline:
        argv.pop(0)
    if argv[:1] == ["capabilities"]:
        parser = argparse.ArgumentParser(description="Inspect backend capabilities without reading credentials.")
        parser.add_argument("--verify-source", action="store_true")
        args = parser.parse_args(argv[1:])
        result = capabilities(verify=args.verify_source)
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 1 if result.get("source_integrity", {}).get("mismatches") else 0
    try:
        return run_backend(argv, offline=offline)
    except (ValueError, TypeError, OSError, KeyError, AttributeError) as error:
        print(f"SlideMuse generation: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
