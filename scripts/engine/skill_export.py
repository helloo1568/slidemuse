"""Return a usable, explicitly unrendered candidate on hosts without an Office renderer."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from pptx import Presentation
from pro_common import sha, write


def save_trial(prs, path):
    """Write only short-lived calibration decks without recompressing resources."""
    import pptx

    if pptx.__version__ != "1.0.2":
        # The optimized path uses the pinned serializer's private writer API.
        return prs.save(path)
    from pptx.opc.serialized import PackageWriter

    package = prs.part.package
    writer = PackageWriter(path, package._rels, tuple(package.iter_parts()))

    class Parts:
        def write(self, uri, data):
            archive.writestr(uri.membername, data)

    # ZIP_STORED keeps every OPC part byte-for-byte. Production files, retained
    # trials, and the save/reopen check use the original path.
    with ZipFile(path, "w") as archive:
        parts = Parts()
        writer._write_content_types_stream(parts)
        writer._write_pkg_rels(parts)
        writer._write_parts(parts)


def build_and_inspect(args, dispatch):
    """Use the existing two commands in one process. Never approve or publish."""
    from argparse import Namespace
    from time import perf_counter

    candidate_path = Path(args.out).resolve()
    target = Path(args.inspect_out)
    review_path = target.resolve()
    if candidate_path.is_relative_to(review_path) or review_path.is_relative_to(
        candidate_path
    ):
        raise ValueError("候选稿与核对结果请使用两个互不包含的新目录")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"请保留已有核对结果，另选新目录 {target}")
    start = perf_counter()
    result = dispatch(Namespace(**{**vars(args), "inspect_out": None}))
    built = perf_counter()
    result["can_deliver"] = False
    if result.get("status") != "candidate":
        # A host without an Office renderer can only return the read-back file.
        result["inspection"] = None
        return result
    try:
        review = dispatch(
            Namespace(cmd="inspect", candidate=candidate_path, out=target)
        )
    except (OSError, ValueError, RuntimeError) as error:
        raise RuntimeError(
            f"候选已保存在 {candidate_path}。核对未完成，处理后可单独运行 inspect。{error}"
        ) from error
    result.update(
        inspection=review,
        ok=review["ok"],
        next=review["next"],
        seconds={
            "build": round(built - start, 4),
            "inspect": round(perf_counter() - built, 4),
        },
    )
    return result


def file_only(backend):
    if backend == "file":
        return True
    if backend != "auto":
        return False
    from skill_runtime import office

    return not office()["renderer_detected"]


def finish(stage, destination, file, count, fonts=None):
    with ZipFile(file) as package:
        if package.testzip() is not None:
            raise ValueError("PPTX 文件写入未通过。")
    check = Presentation(file)
    if len(check.slides) != count or any(len(s.shapes) == 0 for s in check.slides):
        raise ValueError("候选文件回读时发现空页或页数变化。")
    report = {
        "status": "candidate_only",
        "file": Path(file).name,
        "sha256": sha(file),
        "pages": count,
        "renderer": None,
        "rendered": False,
        "verified": ["package", "slide_count", "nonempty_slides"],
        "next": "已回读 PPTX 文件，尚未用办公软件放映核对。请将其标明为待看图核对的候选稿。",
    }
    if fonts is not None:
        report["fonts"] = fonts
        report["verified"].append("embedded_fonts")
        write(stage / "fonts.json", fonts)
    if (stage / "inventory.json").is_file() and (stage / "decisions.json").is_file():
        from skill_objects import from_candidate

        report["editability"] = from_candidate(stage, check)
        write(stage / "editability.json", report["editability"])
    write(stage / "unrendered.json", report)
    stage.rename(destination)
    return dict(report, file=str(destination / file.name))


def candidate(scene, stage, destination, stem, replacements=()):
    from build_editable_ppt import build_deck

    doc = stage / (stem + ".json")
    ppt = stage / (stem + ".pptx")
    write(doc, scene)
    fonts = build_deck(doc, ppt)["fonts"]
    fonts["replacements"] = [*replacements, *fonts["replacements"]]
    return finish(stage, destination, ppt, len(scene["slides"]), fonts)
