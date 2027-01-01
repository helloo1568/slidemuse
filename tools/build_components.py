"""Turn exactly the locked wheels into offline site-packages, never copy a live host."""

from __future__ import annotations

import concurrent.futures
import hashlib
import io
import json
import lzma
import os
import re
import stat
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "scripts/data"
DOWNLOADS = Path(os.getenv("SLIDEMUSE_BUILD_WHEELS", ROOT / "work/wheels"))
TARGETS = {"windows-313": "pip", "linux-314": "linux-pip"}
REQUIRED_MODELS = {
    "rapidocr/models/PP-OCRv6_det_small.onnx": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "rapidocr/models/PP-OCRv6_rec_small.onnx": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}


def hashfile(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def locked(name):
    result = {}
    for line in (HERE / (name + ".lock")).read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(
            r"([a-zA-Z0-9_.-]+)==(\S+) --hash=sha256:([0-9a-f]{64})", line.strip()
        )
        if not match or match[3] in result:
            raise ValueError(f"需要锁定每个组件的版本和文件校验值 {name}")
        result[match[3]] = match[1] + "==" + match[2]
    return result


def find_wheels(wanted):
    result = {}
    sources = [DOWNLOADS / k for k in TARGETS.values()] + [DOWNLOADS / "wheels"]
    for directory in sources:
        for file in sorted(directory.rglob("*")):
            if file.suffix not in (".whl", ".body") or not file.is_file():
                continue
            sha = hashfile(file)
            if sha in wanted:
                result[sha] = file
    missing = [value for key, value in wanted.items() if key not in result]
    if missing:
        raise FileNotFoundError(
            f"缺少锁定的组件，已停止打包 {missing}。可将匹配的 wheel 放到 {DOWNLOADS / 'wheels'}"
        )
    return result


def check_name(info):
    path = PurePosixPath(info.filename)
    mode = (info.external_attr >> 16) & 0o170000
    if (
        mode not in (0, stat.S_IFREG)
        or path.is_absolute()
        or ".." in path.parts
        or not path.parts
        or path.as_posix() != info.filename
        or any(c in info.filename for c in "\\:\0")
        or info.filename.casefold().endswith(
            (".pth", ".key", ".exe", ".bat", ".cmd", ".pfx", ".pyc")
        )
    ):
        raise ValueError(f"组件带有未允许的文件 {path}")
    return path.as_posix()


def emit_part(name, keys, wheels, cache):
    """Keep all licenses, image codecs and models. Exclude only optional Windows video I/O."""
    paths = {}
    skipped = {}
    names = set()
    licenses = {}
    for digest, spec in sorted(keys.items(), key=lambda row: row[1].casefold()):
        file = wheels[digest]
        with zipfile.ZipFile(file) as wheel:
            licenses[spec] = []
            for item in wheel.infolist():
                if item.is_dir():
                    continue
                path = check_name(item)
                if (
                    name == "windows-313"
                    and spec.lower().startswith("opencv-python-headless==")
                    and re.fullmatch(r"cv2/opencv_videoio_ffmpeg[0-9]+_64\.dll", path)
                ):
                    skipped[digest] = path
                    continue
                if path.casefold() in names:
                    raise ValueError(f"重复文件 {path}")
                names.add(path.casefold())
                paths[path] = digest
                if any(
                    text in path.lower()
                    for text in ("license", "notice", "copyright", "copying")
                ):
                    licenses[spec].append(path)
                if (
                    path in REQUIRED_MODELS
                    and hashlib.sha256(wheel.read(path)).hexdigest()
                    != REQUIRED_MODELS[path]
                ):
                    raise ValueError("随包识字模型校验失败")
            if not licenses[spec]:
                raise ValueError("没有组件许可文件 " + spec)

    part = cache / f"{name}.tar.xz"
    tmp = part.with_suffix(".partial")
    total = 0
    content = hashlib.sha256()
    ordered = sorted(
        paths,
        key=lambda path: (
            not path.endswith((".py", ".pyi", ".txt", ".h", ".md")),
            path,
        ),
    )
    filters = [{"id": lzma.FILTER_X86}, {"id": lzma.FILTER_LZMA2, "preset": 8}]
    with (
        lzma.open(tmp, "wb", filters=filters) as compressed,
        tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as out,
    ):
        wheel = None
        prev = None
        try:
            for path in ordered:
                digest = paths[path]
                if prev != digest:
                    if wheel is not None:
                        wheel.close()
                    wheel = zipfile.ZipFile(wheels[digest])
                    prev = digest
                data = wheel.read(path)
                if digest in skipped and path.endswith(".dist-info/RECORD"):
                    omitted = skipped[digest].encode("utf8") + b","
                    data = b"".join(
                        line
                        for line in data.splitlines(True)
                        if not line.startswith(omitted)
                    )
                entry = tarfile.TarInfo(path)
                entry.mode = 0o644
                entry.size = len(data)
                entry.mtime = 0
                out.addfile(entry, io.BytesIO(data))
                total += len(data)
                content.update(
                    path.encode("utf-8") + b"\0" + hashlib.sha256(data).digest()
                )
        finally:
            if wheel is not None:
                wheel.close()
    tmp.replace(part)
    print("offline", name, len(paths), part.stat().st_size, flush=True)
    return {
        "file": part.name,
        "bytes": part.stat().st_size,
        "sha256": hashfile(part),
        "contents": content.hexdigest(),
        "unpacked": total,
        "files": len(paths),
        "components": sorted(keys.values()),
        "license_files": sum(len(v) for v in licenses.values()),
        "omitted_optional_video": sorted(skipped.values()),
    }, names


def create(work):
    locksets = {target: locked(target) for target in TARGETS}
    common = set.intersection(*(set(v) for v in locksets.values()))
    all_wheels = {k: v for locks in locksets.values() for k, v in locks.items()}
    groups = {"common": {k: all_wheels[k] for k in common}}
    groups.update(
        {
            target: {k: v for k, v in locks.items() if k not in common}
            for target, locks in locksets.items()
        }
    )
    cache = work / "offline-cache"
    cache.mkdir(parents=True, exist_ok=True)
    summary = cache / "offline.json"
    version = hashlib.sha256(
        (hashfile(Path(__file__)) + json.dumps(locksets, sort_keys=True)).encode(
            "ascii"
        )
    ).hexdigest()
    if summary.is_file():
        old = json.loads(summary.read_text("utf-8"))
        if (
            old.get("build") == version
            and set(old["parts"]) == set(groups)
            and all(
                p["file"] == name + ".tar.xz"
                and (cache / p["file"]).is_file()
                and p["sha256"] == hashfile(cache / p["file"])
                for name, p in old["parts"].items()
            )
        ):
            return old
    wheels = find_wheels(all_wheels)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {
            k: pool.submit(emit_part, k, group, wheels, cache)
            for k, group in groups.items()
        }
        parts = {k: job.result() for k, job in jobs.items()}
    targets = {}
    for name, rules in locksets.items():
        paths = parts["common"][1] | parts[name][1]
        if (
            parts["common"][1] & parts[name][1]
            or not {p.casefold() for p in REQUIRED_MODELS}.issubset(paths)
            or not all(
                file in paths
                for file in (
                    "pptx/__init__.py",
                    "cv2/__init__.py",
                    "pil/image.py",
                    "pypdfium2/__init__.py",
                    "onnxruntime/__init__.py",
                )
            )
        ):
            raise ValueError("组件缺失或冲突 " + name)
        targets[name] = {
            "lock": hashfile(HERE / (name + ".lock")),
            "parts": ["common", name],
            "wheels": len(rules),
            "files": len(paths),
            "models": len(REQUIRED_MODELS),
        }
    manifest = {
        "format": 1,
        "build": version,
        "targets": targets,
        "parts": {k: v[0] for k, v in parts.items()},
    }
    summary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


if __name__ == "__main__":
    result = create(ROOT / "work")
    print("Archive folder:", ROOT / "work/offline-cache")
    print("Total bytes:", sum(row["bytes"] for row in result["parts"].values()))
