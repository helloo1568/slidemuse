"""Render a portable, offline review of actual exported frames, with a readable fallback."""

from __future__ import annotations

import base64
import json
from io import BytesIO
from pathlib import Path

from json_io import read_json
from PIL import Image
from pro_common import child, get


def report_file(
    candidate,
    inspection,
    report,
    target,
    previous=None,
    notes=None,
    title="还原逐页核对",
):
    target = Path(target)
    candidate = Path(candidate)
    inspection = Path(inspection)
    previous = Path(previous) if previous else None
    data = []
    photos = target.parent / (target.stem + "-images")
    external = len(report["pages"]) > 18
    if external:
        photos.mkdir(parents=True, exist_ok=False)

    def encode(path, name, limit=1640, *, transparent=False, area=None):
        out = BytesIO()
        with Image.open(path) as image:
            if area is not None:
                image = image.crop(
                    tuple(round(v * size) for v, size in zip(area, image.size * 2))
                )
            image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            if transparent:
                image.convert("RGBA").save(out, "PNG")
            else:
                image.convert("RGB").save(out, "JPEG", quality=90, subsampling=0)
        if external:
            dest = photos / (name + (".png" if transparent else ".jpg"))
            dest.write_bytes(out.getvalue())
            return photos.name + "/" + dest.name
        mime = "png" if transparent else "jpeg"
        return f"data:image/{mime};base64," + base64.b64encode(out.getvalue()).decode(
            "ascii"
        )

    trial = inspection / "probe"
    tests = (
        get(trial / "probe.json")["pages"] if (trial / "probe.json").is_file() else []
    )
    for i, row in enumerate(report["pages"], 1):
        folder = child(candidate, row["id"])
        file = f"{i:03}.png"
        original = folder / "original.png"
        render = candidate / "candidate-render" / file
        src = {
            "orig": encode(original, f"{i}-original"),
            "new": encode(render, f"{i}-render"),
            "plate": encode(folder / "plate.png", f"{i}-plate"),
        }
        hints = {}
        if tests:
            src["edits"] = encode(trial / "after" / file, f"{i}-probe")
            rounds = {}
            for item in tests[i - 1]["edits"]:
                seq = item.get("isolation_round")
                if seq:
                    changed = item["isolated_changed_pixels"]
                    rounds.setdefault(int(seq), []).append(
                        str(item["object"][1])
                        + "（"
                        + str(changed)
                        + " 个独立变化像素）"
                    )
            for seq, labels in rounds.items():
                key = "isolate" + str(seq)
                src[key] = encode(
                    trial / f"isolated-{seq}" / file, f"{i}-{key}", transparent=True
                )
                hints[key] = (
                    "本组单独试改了 "
                    + "、".join(labels)
                    + "。请核对其他内容是否保持原样。"
                )
        for j, detail in enumerate(row.get("brush_details", []), 1):
            key = "hair" + str(j)
            area = detail["area"]
            src["ref" + key] = encode(
                original, f"{i}-ref{key}", transparent=True, area=area
            )
            src[key] = encode(render, f"{i}-{key}", transparent=True, area=area)
            hints[key] = (
                "题字“"
                + detail["text"]
                + "”的局部放大。对照细线的明暗、连接处和末梢，观察是否断笔或明显变粗。"
            )

        board_file = folder / "components.json"
        if board_file.is_file():
            for number, sheet in enumerate(
                read_json(board_file, expect_object=False), 1
            ):
                key = f"board{number}"
                src[key] = encode(
                    child(folder, sheet["board"]), f"{i}-{key}", transparent=True
                )
        old = None
        if previous:
            from pro_qa import compare_layout
            from pro_rebuild import pixels, resize

            prev = previous / file
            src["old"] = encode(prev, f"{i}-old")
            old = compare_layout(
                pixels(original), resize(pixels(prev), pixels(render).shape[1::-1])
            )["mean_abs_rgb"]
        data.append(
            {
                "src": src,
                "hints": hints,
                "page": i,
                "thumb": encode(render, f"{i}-tiny", 182),
                "objects": row["objects"],
                "edits": len(tests[i - 1]["edits"]) if tests else 0,
                "new": row["layout"]["mean_abs_rgb"],
                "old": old,
                "review": row["review"],
                "errors": row["errors"],
                "notes": notes[i - 1] if notes else "",
            }
        )
    payload = json.dumps(
        {
            "title": title,
            "data": data,
            "renderer": report["renderer"],
            "notes": bool(notes),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", r"\u003c")
    html = (Path(__file__).resolve().parents[1] / "data" / "pro_report.html").read_text(
        encoding="utf8"
    )
    with target.open("x", encoding="utf8") as f:
        f.write(html.replace("/*DATA*/null", payload))
    return data
