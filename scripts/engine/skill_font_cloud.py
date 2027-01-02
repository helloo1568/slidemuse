"""On-demand licensed families. Looking up an alias or checking coverage never opens a socket."""

from __future__ import annotations

import base64
import hashlib
import json
import lzma
import os
import re
import tempfile
import time
import zlib
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path

ORIGIN = (
    "https://raw.githubusercontent.com/helloo1568/slidemuse/v5.0.2/resources/fonts/"
)
HEAD = b"SMFONT1\n"
WIDE = "Slidemuse Atlas"
_limit = 32 << 20
_failures = {}
UNAVAILABLE = "扩展字体暂未取得或校验未通过"


@lru_cache(maxsize=1)
def catalog():
    from skill_runtime import ROOT

    rows = json.loads((ROOT / "data" / "font-cloud.json").read_bytes())
    for family, entry in rows.items():
        if not (
            re.fullmatch(r"Slidemuse [A-Za-z]+", family)
            and 0 < entry["bytes"] <= _limit
            and 0 < entry["raw_bytes"] <= _limit
            and 0 < entry["notice_bytes"] <= 65536
            and all(
                re.fullmatch("[a-f0-9]{64}", entry[k])
                for k in ("raw_sha256", "sha256", "notice_sha256")
            )
        ):
            raise ValueError("扩展字库清单无效，请重新安装原包")
    return rows


@lru_cache(maxsize=128)
def _coverage(family):
    row = catalog()[family]
    ref = row.get("coverage_ref")
    if ref and (ref not in catalog() or catalog()[ref].get("coverage_ref")):
        raise ValueError("字体覆盖清单引用无效")
    stream = zlib.decompressobj(zdict=_coverage(ref)) if ref else zlib.decompressobj()
    mask = stream.decompress(base64.b64decode(row["coverage"], validate=True), 8193)
    if (
        len(mask) != 8192
        or not stream.eof
        or stream.unused_data
        or stream.unconsumed_tail
    ):
        raise ValueError("字体覆盖清单无效")
    return mask


def can_cover(family, text):
    if not text or family not in catalog():
        return True
    mask = _coverage(family)
    return all(
        c.isspace() or (ord(c) < 65536 and mask[ord(c) >> 3] & 1 << (ord(c) & 7))
        for c in set(text)
    )


def _paths(family):
    from skill_runtime import storage

    folder = storage() / "fonts" / "cloud-v1"
    file = family.replace(" ", "") + "-" + catalog()[family]["raw_sha256"][:20]
    return folder, folder / (file + ".ttf")


def _safe(folder):
    return all(
        not d.is_symlink() and not getattr(d, "is_junction", lambda: False)()
        for d in (folder.parent, folder)
    )


def _valid(path, size, digest):
    return (
        not path.is_symlink()
        and path.is_file()
        and path.stat().st_size == size
        and hashlib.sha256(path.read_bytes()).hexdigest() == digest
    )


def cached(family):
    folder, target = _paths(family)
    row = catalog()[family]
    try:
        return _safe(folder) and _valid(target, row["raw_bytes"], row["raw_sha256"])
    except OSError:
        return False


def listing():
    return [
        {
            "font": family,
            "name": m["label"],
            "bold": False,
            "italic": False,
            "origin": "cloud",
            "style": m["kind"],
            "cjk": True,
            "editable_embedding": True,
            "reason": "",
            "hanzi": m["hanzi"],
            "short_title": m["short_title"],
            "cached": cached(family),
            "download_bytes": m["bytes"],
        }
        for family, m in catalog().items()
    ]


def summary(rows=None):
    if rows is None:
        rows = listing()
    return {
        "cloud_chinese_families": len(catalog()),
        "cached_cloud_families": sum(
            bool(row["cached"]) for row in rows if row["origin"] == "cloud"
        ),
    }


def retry_page(meta):
    """Re-measure only a page that fell back because a remote face was unavailable."""
    return any(
        UNAVAILABLE in (line.get("font_match", {}).get("fallback") or "")
        for line in meta.get("measurements", ())
    )


def _extract(data, m):
    if len(data) != m["bytes"] or hashlib.sha256(data).hexdigest() != m["sha256"]:
        raise ValueError("下载文件与字体清单不一致")
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=64 << 20)
    length = len(HEAD) + m["notice_bytes"] + 1 + m["raw_bytes"]
    decoded = dec.decompress(data, max_length=length + 1)
    if (
        len(decoded) != length
        or not dec.eof
        or dec.unused_data
        or not decoded.startswith(HEAD)
    ):
        raise ValueError("字体压缩文件无效")
    notice, sep, raw = decoded[len(HEAD) :].partition(b"\0")
    if (
        not sep
        or len(notice) != m["notice_bytes"]
        or len(raw) != m["raw_bytes"]
        or hashlib.sha256(notice).hexdigest() != m["notice_sha256"]
        or hashlib.sha256(raw).hexdigest() != m["raw_sha256"]
    ):
        raise ValueError("字体内容或许可校验失败")
    return raw


def _materialize(family):
    from skill_fetch import acquire, exclusive

    folder, target = _paths(family)
    row = catalog()[family]
    if not _safe(folder):
        raise ValueError("字体缓存目录不可用")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = target.with_suffix(".lock")
    if target.is_symlink() or lock.is_symlink():
        raise ValueError("字体缓存路径异常")
    deadline = time.monotonic() + 130
    with ExitStack() as held:
        while True:
            if cached(family):
                return target
            try:
                held.enter_context(exclusive(lock))
                break
            except ValueError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("正在准备同一字体")
                time.sleep(0.15)
        if cached(family):
            return target
        stats = {"downloaded_bytes": 0, "cached_parts": 0, "retries": 0}
        # A source checkout includes the full library. A compact skill install
        # can also point at a local mirror. Only fetch if neither is present.
        library = Path(
            os.getenv(
                "SLIDEMUSE_FONT_LIBRARY",
                Path(__file__).resolve().parents[2] / "resources/fonts",
            )
        )
        packed = library / (row["sha256"] + ".bin")
        local = _valid(packed, row["bytes"], row["sha256"])
        if not local:
            from skill_runtime import offline

            if offline():
                raise ValueError("本地扩展字库缺少所选字体")
            packed = acquire(folder, row, stats, label="扩展字体", font_origin=ORIGIN)
        raw = _extract(packed.read_bytes(), row)
        with tempfile.NamedTemporaryFile(
            dir=folder, delete=False, suffix=".tmp"
        ) as out:
            tmp = Path(out.name)
            try:
                out.write(raw)
            except OSError:
                out.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp, target)
            if not local:
                packed.unlink(missing_ok=True)
        finally:
            tmp.unlink(missing_ok=True)
        return target


@lru_cache(maxsize=128)
def _read_verified(family, path, fingerprint):
    from skill_font_catalog import read_faces

    m = catalog()[family]
    if not _valid(path, m["raw_bytes"], m["raw_sha256"]):
        raise ValueError("字体缓存校验失败")
    (face,) = read_faces("cloud", path)
    if face.family != family or face.skip or face.bold or face.italic or not face.cjk:
        raise ValueError("扩展字体名称、轮廓或嵌入标志无效")
    return (face,)


def faces(family, text=None, fetch=True):
    if family not in catalog() or not can_cover(family, text):
        return ()
    try:
        folder, path = _paths(family)
        if not _safe(folder) or path.is_symlink():
            raise ValueError("字体缓存路径异常")
        if path.is_file():
            stat = path.stat()
            try:
                result = _read_verified(
                    family, path, (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                )
            except ValueError:
                pass
            else:
                _failures.pop(family, None)
                return result
        if not fetch or time.monotonic() < _failures.get(family, 0):
            return ()
        path = _materialize(family)
        stat = path.stat()
        return _read_verified(
            family, path, (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        )
    except (OSError, ValueError, lzma.LZMAError, EOFError):
        # This is an optional resource. Allow the next command to retry it.
        _failures[family] = time.monotonic() + 45
        return ()


def reason(family, text, fallback="未安装或缺字"):
    if family in catalog():
        if not can_cover(family, text):
            return "未覆盖全部文字"
        if family in _failures:
            return UNAVAILABLE
    return fallback
