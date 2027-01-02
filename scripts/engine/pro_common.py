"""Shared, path-safe project primitives for Slidemuse PPT."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path

from json_io import read_json, write_json

VERSION = "5.0.2"
BRAND = "Slidemuse PPT"
ROOT = Path(__file__).resolve().parents[2]
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}


def sha(path):
    with Path(path).open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()


def digest(obj):
    return hashlib.sha256(
        json.dumps(
            obj,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def get(path):
    return read_json(Path(path), expect_object=True)


def write(path, value):
    json.dumps(value, allow_nan=False)
    write_json(Path(path), value)


def child(root, rel):
    root, rel = Path(root).resolve(), Path(rel)
    target = (root / rel).resolve()
    if rel.is_absolute() or not target.is_relative_to(root) or target == root:
        raise ValueError(f"文件应在任务目录内，实际收到 {rel}")
    return target


def fresh(dest):
    dest = Path(dest)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"保留已有文件，请换一个新目录 {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    return dest.resolve()


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w][\w.\-]{0,95}", value):
        raise ValueError(f"对象编号无效 {value!r}")
    if value.endswith(".") or value.split(".")[0].upper() in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"{k}{i}" for k in ("LPT", "COM") for i in range(1, 10)),
    }:
        raise ValueError("请避开系统保留文件名")
    return value


def box(value, size):
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 4
        or any(type(v) not in (int, float) or not math.isfinite(v) for v in value)
    ):
        raise ValueError(f"需要 [左,上,宽,高] 像素坐标 {value!r}")
    x, y, w, h = map(round, value)
    if min(x, y) < 0 or min(w, h) < 1 or x + w > size[0] or y + h > size[1]:
        raise ValueError(f"区域超出原图 {value!r}，画布 {size!r}")
    return x, y, w, h


def region(rect, size, pad=0):
    x, y, w, h = box(rect, size)
    return (
        slice(max(0, y - pad), min(size[1], y + h + pad)),
        slice(max(0, x - pad), min(size[0], x + w + pad)),
    )


def norm(value):
    return re.sub(
        r"\s+", "", unicodedata.normalize("NFKC", str(value)).casefold()
    ).replace("−", "-")


def natural(p):
    return [
        int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", Path(p).name)
    ]


def file_state(root, paths):
    return {Path(p).relative_to(root).as_posix(): sha(p) for p in sorted(set(paths))}


def check_state(root, records):
    if not isinstance(records, dict) or not records:
        raise ValueError("缺少文件核对记录")
    for rel, expected in records.items():
        if sha(child(root, rel)) != expected:
            raise ValueError(f"{rel} 已改动，需要重新核对")


def clean_word(value):
    return "".join(ch for ch in norm(value) if ch.isalnum() or ch in "-%+‰.℃")
