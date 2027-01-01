"""Choose a compatible local interpreter before starting a command. Never retry the command."""

from __future__ import annotations

import hashlib
import importlib.machinery
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

MODULES = [
    "PIL",
    "pptx",
    "filelock",
    "jsonschema",
    "numpy",
    "cv2",
    "pypdfium2",
    "rapidocr",
    "onnxruntime",
    "fontTools",
]
AUTO = {"workflow", "scan", "images", "build", "prepare", "draft"}
SKIP = {
    "welcome",
    "shown",
    "choose",
    "intake",
    "verify",
    "guide",
    "--version",
    "--help",
    "-h",
}
SEARCH = []


def _commands(minor):
    # Do not look for interpreters in a customer's deck or read project-specific uv settings.
    path = os.pathsep.join(
        x
        for x in os.get_exec_path()
        if os.path.isabs(x) and Path(x).resolve() != Path.cwd().resolve()
    )

    def find(name):
        result = shutil.which(name, path=path)
        if (
            result
            and Path(result).is_absolute()
            and Path(result).resolve().parent != Path.cwd().resolve()
        ):
            return result

    name = f"3.{minor}"
    if native := find("python" + name):
        yield [native]
    if os.name == "nt" and (launcher := find("py")):
        yield [launcher, "-" + name]
    if uv := find("uv"):
        try:
            path_result = subprocess.run(
                [
                    uv,
                    "python",
                    "find",
                    "--no-python-downloads",
                    "--system",
                    "--no-project",
                    "--no-config",
                    name,
                ],
                capture_output=True,
                check=True,
                timeout=6,
                encoding="utf-8",
            ).stdout.strip()
            if Path(path_result).is_absolute() and Path(path_result).is_file():
                yield [path_result]
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    if os.name == "nt":
        import winreg

        for key in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(
                    key, "Software\\Python\\PythonCore\\" + name + "\\InstallPath"
                ) as handle:
                    exe = Path(winreg.QueryValueEx(handle, "")[0]) / "python.exe"
                if exe.is_absolute() and exe.is_file():
                    yield [str(exe)]
            except (OSError, ValueError):
                pass
    for name in ("python3", "python"):
        if other := find(name):
            yield [other]


_PROBE = """import importlib.machinery as m,json,sys,platform
tag=sys.implementation.cache_tag
paths=[sys.argv[1]] if sys.argv[1] else sys.path
ok=(not getattr(sys,"abiflags","") and not hasattr(sys,"gettotalrefcount") and sys.maxsize>2**32
    and (sys.platform=="win32" and not hasattr(sys,"abiflags") or sys.platform=="linux" and platform.libc_ver()[0]=="glibc"))
print(json.dumps([tag,platform.machine().lower(),ok,sys.executable,[k for k in sys.argv[2:] if not m.PathFinder.find_spec(k,paths)]]))
"""


def select(rt):
    SEARCH.clear()
    cmd = sys.argv[1]
    if (
        cmd in SKIP
        or set(sys.argv[2:]) & {"--help", "-h"}
        or rt.REQUIREMENTS.suffix == ".lock"
    ):
        return
    machine = platform.machine().lower()
    supported = {
        ("win32", "amd64"): (13, "windows-313.lock"),
        ("linux", "x86_64"): (14, "linux-314.lock"),
    }
    if (sys.platform, machine) not in supported:
        return
    current = rt.location()
    paths = ([str(current)] if current else []) + sys.path
    missing = [
        k for k in MODULES if not importlib.machinery.PathFinder.find_spec(k, paths)
    ]
    if not missing:
        return
    minor, lock = supported[sys.platform, machine]
    tag = "cpython-3" + str(minor)
    version = (
        hashlib.sha256((rt.ROOT / "data" / lock).read_bytes()).hexdigest()[:12]
        + "-local1"
    )
    target = rt.location(rt.storage() / f"{tag}-{sys.platform}-{machine}-{version}")
    available = False
    seen = set()
    for command in _commands(minor):
        if tuple(command) in seen:
            continue
        seen.add(tuple(command))
        if (
            len(command) == 1
            and Path(command[0]).resolve() == Path(sys.executable).resolve()
        ):
            continue
        options = ["-I", *(["-S"] if target else []), "-B", "-X", "utf8"]
        try:
            p = subprocess.run(
                [*command, *options, "-c", _PROBE, str(target or ""), *MODULES],
                timeout=10,
                capture_output=True,
                check=True,
            )
            code, arch, ok, executable, gaps = json.loads(p.stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
        if (
            not ok
            or code != tag
            or arch != machine
            or not Path(executable).is_absolute()
        ):
            continue
        available = True
        if gaps and cmd != "install" and not (cmd in AUTO and not target):
            SEARCH.append({"python": executable, "missing": gaps})
            continue
        # A probe has no business-side effects. The actual command is run once, with the original cwd.
        flags = ["-E", "-s", *(["-S"] if target else []), "-B", "-X", "utf8"]
        return subprocess.run(
            [executable, *flags, str(rt.ROOT / "slidemuse.py"), *sys.argv[1:]],
            check=False,
        ).returncode
    if not available:
        SEARCH.append({"python": f"3.{minor}", "error": "未找到同平台可用的解释器"})
