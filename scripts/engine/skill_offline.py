"""Plan a locked installation and test a private staged directory before activation."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import threading
from pathlib import PurePosixPath

_PROGRESS_LOCK = threading.Lock()


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def plan(root, lock):
    """Resolve only the native variant selected by the runtime, never guess an ABI."""
    if lock.suffix != ".lock":
        return None
    info = json.loads((root / "data/components.json").read_text(encoding="utf8"))
    target = info["targets"].get(lock.stem)
    if (
        not target
        or info["format"] != 1
        or target["lock"] != digest(lock)
        or target["parts"] != ["common", lock.stem]
    ):
        raise ValueError("安装组件与版本不一致，请从原始 ZIP 重新导入。")
    parts = []
    for name in target["parts"]:
        record = info["parts"][name]
        if record["file"] != name + ".tar.xz":
            raise ValueError("组件清单异常。")
        parts.append(record)
    return {
        "platform": lock.stem,
        "files": target["files"],
        "components": target["wheels"],
        "models": target["models"],
        "size": sum(meta["unpacked"] for meta in parts),
        "parts": parts,
        "transfer_bytes": sum(meta["bytes"] for meta in parts),
    }


def verify_part(path, meta):
    if (
        not path.is_file()
        or path.stat().st_size != meta["bytes"]
        or digest(path) != meta["sha256"]
    ):
        raise ValueError("组件下载后校验失败，未继续安装。")


def safe_path(folder, item, seen):
    rel = PurePosixPath(item.name)
    key = item.name.casefold()
    if (
        not item.isreg()
        or item.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
        or rel.is_absolute()
        or not rel.parts
        or rel.as_posix() != item.name
        or ".." in rel.parts
        or any(c in item.name for c in "\\:\0")
        or any(p.rstrip(" .") != p or not p for p in rel.parts)
        or item.size < 0
        or key in seen
    ):
        raise ValueError("组件文件名或类型异常。")
    seen.add(key)
    return folder.joinpath(*rel.parts)


def unpack(path, meta, target, seen):
    """Read regular members only, in order, into an empty private directory."""
    checksum = hashlib.sha256()
    count = size = 0
    # Avoid thousands of repeated mkdir/stat calls on Windows and mounted drives.
    # Only remember directories created for this archive, never across installs.
    directories = set()
    with tarfile.open(path, mode="r:xz") as archive:
        for item in archive:
            dest = safe_path(target, item, seen)
            count += 1
            size += item.size
            if count > meta["files"] or size > meta["unpacked"]:
                raise ValueError("组件超出声明的范围。")
            parent = dest.parent
            if parent not in directories:
                parent.mkdir(parents=True, exist_ok=True)
                directories.add(parent)
            content = hashlib.sha256()
            with archive.extractfile(item) as src, dest.open("xb") as out:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    content.update(chunk)
                    out.write(chunk)
                if out.tell() != item.size:
                    raise ValueError("组件写入不完整。")
            checksum.update(item.name.encode("utf8") + b"\0" + content.digest())
    if (
        count != meta["files"]
        or size != meta["unpacked"]
        or checksum.hexdigest() != meta["contents"]
    ):
        raise ValueError("组件展开校验失败。")


def progress(text):
    with _PROGRESS_LOCK:
        print(text, file=sys.stderr, flush=True)


def prepare(bundle, base, test, cache, stats, *, paths=None):
    """Validate, stage, smoke-test and publish an immutable environment atomically."""
    from skill_fetch import acquire_parts

    base.mkdir(parents=True, exist_ok=True)
    space = bundle["size"] + (16 << 20)
    if paths is None:
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        need = sum(
            m["bytes"]
            for m in bundle["parts"]
            if not (cache / (m["sha256"] + ".bin")).is_file()
        )
        if base.stat().st_dev == cache.stat().st_dev:
            space += need
        if shutil.disk_usage(cache).free < need:
            raise ValueError("组件缓存空间不足。")
    if shutil.disk_usage(base).free < space:
        raise ValueError(f"请为组件留出至少 {space // (1 << 20) + 1} MiB。")
    if paths is None:
        paths = acquire_parts(cache, bundle["parts"], stats)
    else:
        stats["cached_parts"] = len(paths)
    archives = list(zip(paths, bundle["parts"], strict=True))
    progress("正在校验和展开识字、图片和 PPT 组件。")
    for path, meta in archives:
        verify_part(path, meta)
    with tempfile.TemporaryDirectory(prefix="setup-", dir=base) as staging:
        from pathlib import Path

        temp = Path(staging)
        dest = temp / "components"
        dest.mkdir()
        seen = set()
        for path, meta in archives:
            unpack(path, meta, dest, seen)
        if len(seen) != bundle["files"]:
            raise ValueError("组件数量不符。")
        progress("正在实测中文和数字识别、图片、排版及 PPT 文件读写。")
        report = test(dest)
        if not report.get("ok"):
            return report, None
        # Use the tested directory unchanged. Replace only the small 'current' pointer.
        final = base / ("env-" + temp.name.removeprefix("setup-"))
        if final.exists():
            raise ValueError("安装目录冲突，保留原来的环境。")
        pointer = temp / "current"
        pointer.write_text(final.name, encoding="ascii")
        dest.rename(final)
        try:
            os.replace(pointer, base / "current")
        except OSError:
            final.rename(dest)
            raise
    return report, final
