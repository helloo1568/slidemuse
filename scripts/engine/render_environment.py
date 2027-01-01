"""Read-only renderer, dependency and installed-font fingerprints for render caches."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

_HASHES = {}


def file_identity(path):
    path = Path(path)
    try:
        stat = path.stat()
        key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if key not in _HASHES:
            value = hashlib.sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    value.update(block)
            _HASHES[key] = value.hexdigest()
        return {"path": str(path.resolve()), "sha256": _HASHES[key]}
    except OSError as error:
        return {"path": str(path), "unavailable": type(error).__name__}


def font_directories():
    if os.name == "nt":
        return [
            Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
            Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            / "Microsoft/Windows/Fonts",
        ]
    return [
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        Path.home() / ".fonts",
        Path.home() / ".local/share/fonts",
        Path("/System/Library/Fonts"),
        Path("/Library/Fonts"),
    ]


def powerpoint_binary():
    if os.name != "nt":
        return None
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CLSID"
        ) as key:
            clsid = winreg.QueryValue(key, None)
        with winreg.OpenKey(
            winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32"
        ) as key:
            command = winreg.QueryValue(key, None)
        match = re.match(
            r'^\s*"([^"]+)"|^\s*(.*?\.exe)(?:\s|$)', command, re.IGNORECASE
        )
        return Path(match.group(1) or match.group(2)) if match else None
    except OSError:
        return None


def fingerprint():
    binaries = {
        name: file_identity(path) if path else None
        for name, path in (
            ("powerpoint", powerpoint_binary()),
            ("libreoffice", shutil.which("soffice") or shutil.which("libreoffice")),
            ("pdftoppm", shutil.which("pdftoppm")),
            ("pdfinfo", shutil.which("pdfinfo")),
            (
                "powershell",
                shutil.which("powershell.exe") or shutil.which("powershell"),
            ),
        )
    }
    for name, filenames in (
        ("powerpoint", ("PPCORE.DLL", "MSO.DLL", "MSOINTL.DLL")),
        ("libreoffice", ("soffice.bin", "libmergedlo.so", "mergedlo.dll")),
    ):
        if binaries[name]:
            parent = Path(binaries[name]["path"]).parent
            binaries[name]["components"] = {
                filename: file_identity(parent / filename)
                for filename in filenames
                if (parent / filename).is_file()
            }
    fonts, problems = {}, []
    for directory in font_directories():
        if directory.exists():
            try:
                for path in sorted(directory.rglob("*")):
                    if (
                        path.suffix.lower() in (".ttf", ".otf", ".ttc", ".otc")
                        and path.is_file()
                    ):
                        fonts[str(path.resolve())] = file_identity(path)
            except OSError as error:
                problems.append(f"{directory}: {type(error).__name__}")
    dependencies = {}
    for name in ("Pillow", "python-pptx", "jsonschema"):
        try:
            dependencies[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            dependencies[name] = None
    return {
        "version": "1.0",
        "system": platform.platform(),
        "python": platform.python_version(),
        "binaries": binaries,
        "dependencies": dependencies,
        "fonts": fonts,
        "font_scan_problems": problems,
        "scope": "Installed font inventory and executable bytes; not a guarantee of Office layout or font selection.",
    }


def environment_key(snapshot, backend):
    names = (
        ("powerpoint", "powershell")
        if backend in ("powerpoint", "wps")
        else ("libreoffice", "pdftoppm", "pdfinfo")
    )
    value = {
        **snapshot,
        "binaries": {name: snapshot["binaries"].get(name) for name in names},
    }
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def installed_font_families():
    """Return the active Fontconfig family names (including localized aliases)."""
    if os.name == "nt" or not (tool := shutil.which("fc-list")):
        return None
    try:
        result = subprocess.run(
            [tool, "--format", "%{family}\n"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    families = {
        name.strip().casefold()
        for row in result.stdout.splitlines()
        for name in row.split(",")
        if name.strip()
    }
    return families or None


def font_preflight(presentation, backend):
    """Find explicitly declared font families absent from this render host.

    Inventory absence is a substitution risk, not proof of what the renderer
    selected. Unresolved theme fonts and missing characters are not measured.
    """
    inventory = installed_font_families() if backend == "libreoffice" else None
    if inventory is None:
        return {
            "status": "unverified",
            "pages": [],
            "scope": "No local Fontconfig inventory for this renderer.",
        }
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    def fonts(shapes):
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from fonts(shape.shapes)
            else:
                for name in shape._element.xpath(
                    ".//a:latin/@typeface | .//a:ea/@typeface | .//a:cs/@typeface"
                ):
                    if name.strip() and not name.startswith("+"):
                        yield name.strip()

    pages = []
    for index, slide in enumerate(presentation.slides, 1):
        missing = sorted(
            {name for name in fonts(slide.shapes) if name.casefold() not in inventory},
            key=lambda name: (name.casefold(), name),
        )
        if missing:
            pages.append({"slide": index, "missing_families": missing})
    return {
        "status": "warning" if pages else "no_missing_explicit_families",
        "pages": pages,
        "scope": "Explicit shape fonts only; substitution, theme fonts, chart fonts, and glyph coverage require visual review.",
    }
