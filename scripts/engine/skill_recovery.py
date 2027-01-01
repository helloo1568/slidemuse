"""Keep validated pages of the current task across Office interruptions."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from pro_common import VERSION, digest, fresh, sha, write

_CURRENT = ContextVar("slidemuse_render_cache", default=None)


@contextmanager
def recovery(args):
    out = getattr(args, "out", None)
    if (
        not out
        or args.cmd
        not in {
            "build",
            "inspect",
            "images",
            "probe",
            "render-proof",
            "layer-check",
            "stabilize",
            "probe-length",
            "batch-edit",
            "chapter-links",
        }
        or getattr(args, "backend", None) == "file"
        or _CURRENT.get()
    ):
        yield []
        return
    state = {
        "root": Path(out).resolve().parent / ".slidemuse-recovery",
        "log": [],
        "env": {},
    }
    token = _CURRENT.set(state)
    try:
        yield state["log"]
    finally:
        _CURRENT.reset(token)


def dependency_keys(deck, numbers):
    """Include slide relationships, master, theme, artwork, workbook and embedded fonts."""
    memo = {}

    def walk(part, found):
        name = str(part.partname)
        if name in found:
            return
        if name not in memo:
            raw = part.blob
            refs, children = [], []
            if (
                name.endswith(".xml")
                and b"<a:fld" in raw
                and b"datetime" in raw.lower()
            ):
                # The default slide master also carries an unused date placeholder.
                # Invalidate active fields, not all decks based on that master.
                import re

                frames = re.findall(rb"<p:sp[ >].*?</p:sp>", raw, re.DOTALL)
                clocks = [
                    f for f in frames if b"<a:fld" in f and b"datetime" in f.lower()
                ]
                if (
                    name.startswith("/ppt/slides/")
                    or not clocks
                    or any(
                        not re.search(rb'<p:ph\b[^>]*\btype="dt"', f) for f in clocks
                    )
                ):
                    raise ValueError("动态日期需重新放映")
            for rel in part.rels.values():
                kind = rel.reltype.rsplit("/", 1)[-1]
                if rel.is_external and kind != "hyperlink":
                    raise ValueError("外部对象需重新放映")
                refs.append((rel.rId, rel.reltype, rel.target_ref))
                if not rel.is_external and kind not in {
                    "slide",
                    "notesSlide",
                    "notesMaster",
                    "comments",
                }:
                    children.append(rel.target_part)
            memo[name] = (
                digest([hashlib.sha256(raw).hexdigest(), sorted(refs)]),
                children,
            )
        found[name] = memo[name][0]
        for other in memo[name][1]:
            walk(other, found)

    common = {}
    walk(deck.part, common)
    keys = {}
    for i in numbers:
        found = common.copy()
        try:
            walk(deck.slides[i - 1].part, found)
        except ValueError:
            continue
        keys[i] = digest([i, len(deck.slides), found])
    return keys


def _environment(host, state):
    from render_environment import environment_key, file_identity, fingerprint

    if host not in state["env"]:
        if "snapshot" not in state:
            state["snapshot"] = fingerprint()
        snapshot = state["snapshot"]
        if snapshot["font_scan_problems"]:
            return None
        info = [environment_key(snapshot, host)]
        if host in ("powerpoint", "wps"):
            if os.name != "nt":
                return None
            import re
            import winreg

            if host == "wps":
                with winreg.OpenKey(
                    winreg.HKEY_CLASSES_ROOT, r"kwpp.Application\CLSID"
                ) as key:
                    clsid = winreg.QueryValue(key, None)
                with winreg.OpenKey(
                    winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32"
                ) as key:
                    cmd = winreg.QueryValue(key, None)
                executable = Path(re.search(r'(?i)^\s*"?([^"]*?\.exe)', cmd).group(1))
                binaries = [
                    executable,
                    executable.with_name("wpp.exe"),
                    executable.with_name("wppcore.dll"),
                ]
            else:
                with winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\POWERPNT.EXE",
                ) as key:
                    executable = Path(winreg.QueryValue(key, None).strip('"'))
                binaries = [executable, executable.with_name("PPCORE.DLL")]
            if not executable.is_file():
                return None
            info.extend(file_identity(p) for p in binaries)
        state["env"][host] = digest(info)
    return state["env"][host]


class Checkpoint:
    def __init__(self, prs, output, width, height, host, pages):
        self.state, self.refs = _CURRENT.get(), {}
        self.width, self.height, self.output = width, height, output
        self.event = {"host": host, "pages": list(pages), "reused": [], "saved": []}
        if self.state is None:
            return
        self.state["log"].append(self.event)
        from render_process import OPTIONS

        self.measure = OPTIONS.get()["measure_text"] and host in ("powerpoint", "wps")
        try:
            env = _environment(host, self.state)
            root = self.state["root"]
            if not env or root.is_symlink() or root.resolve() != root:
                return
            inputs = dependency_keys(prs, pages)
            for n, token in inputs.items():
                key = digest(
                    [VERSION, host, env, token, self.width, self.height, self.measure]
                )
                self.refs[n] = root / key
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            RuntimeError,
        ) as exc:
            self.event["cache_unavailable"] = type(exc).__name__

    def _files(self, page):
        return [f"{page:03}.png"] + ([f"{page:03}.layout.json"] if self.measure else [])

    def _validate(self, directory, page):
        from render_deck import verify_pages

        verify_pages(directory, [page], self.width, self.height)
        if self.measure:
            data = json.loads(
                (directory / f"{page:03}.layout.json").read_text("utf-8-sig")
            )
            if (
                not isinstance(data, dict)
                or data.get("page_number") != page
                or not isinstance(data.get("items"), list)
            ):
                raise ValueError("页面测量不完整")
        return {f: sha(directory / f) for f in self._files(page)}

    def restore(self):
        from render_deck import clear_rendered_pages

        for n, folder in self.refs.items():
            if not folder.is_dir() or folder.is_symlink() or folder.resolve() != folder:
                continue
            try:
                data = json.loads((folder / "stamp.json").read_text("utf8"))
                if data != {"key": folder.name, "files": self._validate(folder, n)}:
                    continue
                for file in self._files(n):
                    shutil.copyfile(folder / file, self.output / file)
                if self._validate(self.output, n) != data["files"]:
                    raise ValueError("复用时文件有变化")
                self.event["reused"].append(n)
            except (OSError, ValueError, SyntaxError, TypeError, KeyError):
                clear_rendered_pages(self.output, [n])
        return [i for i in self.event["pages"] if i not in self.event["reused"]]

    def save(self, error=None):
        if error:
            self.event["error"] = str(error)[:400]
        for n, folder in self.refs.items():
            if n in self.event["reused"]:
                continue
            try:
                files = self._validate(self.output, n)
                folder.parent.mkdir(parents=True, exist_ok=True)
                if folder.is_symlink() or folder.resolve() != folder:
                    continue
                folder.mkdir(exist_ok=True)
                with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
                    tmp = Path(tmp)
                    for name in files:
                        shutil.copyfile(self.output / name, tmp / name)
                    write(tmp / "stamp.json", {"key": folder.name, "files": files})
                    for name in (*files, "stamp.json"):
                        os.replace(tmp / name, folder / name)
                self.event["saved"].append(n)
            except (OSError, ValueError, SyntaxError, TypeError, KeyError):
                continue


def proof(source, out, pages=None, width=1600, backend="auto", font_proof=False):
    from pptx import Presentation
    from render_deck import render_selected
    from render_process import rendering_options
    from skill_brush import needs_proof
    from skill_isolation import _finish

    source, out = Path(source).resolve(), fresh(out)
    before = sha(source)
    if backend == "file" or not 480 <= width <= 5000:
        raise ValueError("请选择实际演示软件，宽度在 480 和 5000 之间")
    pages = pages or list(range(1, len(Presentation(source).slides) + 1))
    result = {
        "source_sha256": before,
        "pages": pages,
        "embedded": needs_proof(source),
        "errors": [],
        "font_proof": "not_requested",
        "renderer": None,
        "rendered": False,
    }
    with (
        tempfile.TemporaryDirectory(dir=out.parent) as temp,
        rendering_options(timeout=360, retries=1, measure_text=True),
    ):
        stage = Path(temp) / "proof"
        stage.mkdir()
        try:
            result["renderer"] = render_selected(
                source, stage / "slides", width, backend, pages
            )
            result["rendered"] = True
        except (RuntimeError, OSError, ValueError) as exc:
            result["errors"].append(f"放映导出未完成。{exc}")
        if font_proof and result["rendered"]:
            if not result["embedded"]:
                result["font_proof"] = "not_applicable"
            else:
                try:
                    if result["renderer"] != "powerpoint":
                        render_selected(
                            source, stage / "lettering", width, "powerpoint", pages
                        )
                    result["font_proof"] = "powerpoint_pdf_rendered"
                except (RuntimeError, OSError, ValueError, ImportError) as exc:
                    result["font_proof"] = "pending"
                    result["errors"].append(f"放映图已保留，嵌入字形复核未完成。{exc}")
        if before != sha(source):
            raise ValueError("实际放映过程中原稿已更改")
        result["ok"] = not result["errors"]
        result["render_history"] = (_CURRENT.get() or {}).get("log", [])
        write(stage / "proof.json", result)
        _finish(stage, out)
    return result
