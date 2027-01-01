"""Job-aware image delivery. A run only spends on explicitly approved, unfinished pages."""

from __future__ import annotations

import base64
import binascii
import io
import json
import re
import secrets
from pathlib import Path

from filelock import FileLock, Timeout
from PIL import Image, ImageOps
from pro_common import child, digest, get, safe_id, sha
from skill_provider import api, config, credential, fyai_status, now, selection

MAX_INPUT = 50 * 1024 * 1024


def prompt_text(s):
    if not isinstance(s, str) or not s.strip() or len(s) > 100000:
        raise ValueError("生图指令为空或过长。")
    return s.strip()


def snapshot(path, expected=None, mask=False):
    path = Path(path).resolve()
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_INPUT:
        raise ValueError("参考图缺失或过大。")
    if expected and sha(path) != expected:
        raise ValueError("参考图已变更，请重新准备生图任务。")
    with Image.open(path) as im:
        if (
            im.format not in ("PNG", "JPEG", "WEBP")
            or getattr(im, "n_frames", 1) != 1
            or im.width * im.height > 48000000
        ):
            raise ValueError("参考图需为单帧 PNG、JPEG 或 WebP。")
        if mask and (im.format != "PNG" or "A" not in im.getbands()):
            raise ValueError("编辑蒙版需要带透明通道的 PNG。")
        im.verify()
    return {"path": path, "sha256": expected or sha(path)}


def encoded(ref):
    # Never send a local filename, EXIF, or unrelated document metadata.
    data = ref["path"].read_bytes()
    import hashlib

    if hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise ValueError("参考图片已更换，请复核本次上传范围。")
    buf = io.BytesIO()
    with Image.open(io.BytesIO(data)) as im:
        clean = ImageOps.exif_transpose(im).convert("RGBA")
        clean.info.clear()
        clean.save(buf, "PNG")
        size = clean.size
    return buf.getvalue(), size


def multipart(payload, refs, mask):
    boundary = ("Slidemuse" + secrets.token_hex(18)).encode("ascii")
    out = io.BytesIO()

    def part(field, value, filename=None):
        out.write(b"--" + boundary + b"\r\n")
        head = f'Content-Disposition: form-data; name="{field}"'
        if filename:
            head += f'; filename="{filename}"\r\nContent-Type: image/png'
        out.write(head.encode("ascii") + b"\r\n\r\n")
        out.write(value)
        out.write(b"\r\n")

    for name, val in payload.items():
        part(name, str(val).encode("utf8"))
    first = None
    for i, ref in enumerate(refs):
        data, size = encoded(ref)
        if first is None:
            first = size
        part("image[]" if len(refs) > 1 else "image", data, f"reference-{i + 1}.png")
        if out.tell() > MAX_INPUT:
            raise ValueError("参考图合计过大，请缩小原图后再提交。")
    if mask:
        data, size = encoded(mask)
        if size != first:
            raise ValueError("蒙版要与首张参考图同尺寸。")
        part("mask", data, "mask.png")
    out.write(b"--" + boundary + b"--\r\n")
    if out.tell() > MAX_INPUT:
        raise ValueError("参考图与蒙版合计过大。")
    return out.getvalue(), "multipart/form-data; boundary=" + boundary.decode("ascii")


def request(payload, refs, mask):
    if refs:
        body, kind = multipart(payload, refs, mask)
        reply, rid = api("/images/edits", body, kind)
    else:
        reply, rid = api(
            "/images/generations",
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        )
    try:
        if len(reply["data"]) != 1:
            raise ValueError
        original = base64.b64decode(reply["data"][0]["b64_json"], validate=True)
        with Image.open(io.BytesIO(original)) as im:
            if (
                im.format not in ("JPEG", "PNG", "WEBP")
                or im.width * im.height > 48000000
            ):
                raise ValueError
            transparent = payload.get("background") == "transparent"
            if transparent and (
                im.format != "PNG"
                or ("A" not in im.getbands() and "transparency" not in im.info)
            ):
                raise ValueError("缺少透明图层")
            clean = ImageOps.exif_transpose(im).convert(
                "RGBA" if transparent else "RGB"
            )
            if transparent:
                low, high = clean.getchannel("A").getextrema()
                if low or not high:
                    raise ValueError("未返回有效透明像素")
            clean.info.clear()
            out = io.BytesIO()
            clean.save(out, "PNG")
            result = out.getvalue()
            width, height = clean.size
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        OSError,
        binascii.Error,
        Image.DecompressionBombError,
    ):
        if payload.get("background") == "transparent":
            raise ValueError(
                "回图缺失或不是有效的透明 PNG 组件板，先检查已有回图，不自动重试。"
            ) from None
        raise ValueError(
            "服务没有返回一张有效的 Base64 图片。请先检查服务记录，不自动重试。"
        ) from None
    return result, width, height, rid


def get_jobs(a):
    if a.action in ("generate", "edit"):
        from skill_people import authorized, rule

        if a.out.suffix.lower() != ".png":
            raise ValueError("单图请指定新的 PNG 文件。")
        original = prompt_text(a.prompt_file.read_text(encoding="utf-8-sig"))
        policy = rule(authorized(getattr(a, "people_request", None)))
        prompt = prompt_text(
            original + "\n以下只约束新增画面，优先于相冲突的配图说明，不印字。" + policy
        )
        refs = [snapshot(p) for p in getattr(a, "image", [])]
        mask = snapshot(a.mask, mask=True) if getattr(a, "mask", None) else None
        return (
            a.out.parent,
            [
                (
                    safe_id(a.out.stem),
                    prompt,
                    refs,
                    mask,
                )
            ],
            {},
        )
    if a.out.suffix.lower() in {".png", ".pptx", ".json"}:
        raise ValueError("整套出图请指定输出文件夹。")
    from pro_images import check_jobs
    from skill_pilot import phase, prompt_for_page
    from skill_queue import load

    report = check_jobs(a.draft, a.jobs)
    keys = [s["id"] for s in report["slides"]]
    selected = a.only or keys
    if (
        not selected
        or len(set(selected)) != len(selected)
        or not set(selected) <= set(keys)
    ):
        raise ValueError("请核对要生成的页码。")
    state = load(a.jobs)
    repaint = bool(getattr(a, "redraw_reviewed", False))
    if repaint:
        if len(selected) != 1 or selected[0] not in state["pages"]:
            raise ValueError("整页修图只能明确指定一张已检查的页。")
        decision = {"stage": "correction", "next_batch": list(selected), "pilot": None}
    else:
        decision = phase(report, state, selected)
    if decision["stage"] == "reference_review":
        raise ValueError(decision["next"])
    if decision["stage"] == "reference_sample":
        selected = decision["next_batch"]
    if decision["stage"] == "pilot" and (
        a.confirm_paid or getattr(a, "export_plan", False)
    ):
        selected = decision["next_batch"]
    guidance = (decision.get("pilot_result") or {}).get("follow_up", "")
    lookup = {row["id"]: row for row in report["slides"]}
    jobs = []
    for key in selected:
        item = get(child(a.jobs, safe_id(key) + ".json"))
        from skill_reference_review import render_input

        item, assets = render_input(item, decision)
        refs = [snapshot(x["image"], x["sha256"]) for x in assets]
        current = {**item, "items": lookup[key]["items"]}
        jobs.append((key, prompt_text(prompt_for_page(current, guidance)), refs, None))
    return a.out, jobs, decision


def journal(file, data):
    tmp = file.with_name(file.name + "." + secrets.token_hex(5) + ".tmp")
    try:
        with tmp.open("x", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(file)
    finally:
        tmp.unlink(missing_ok=True)


def progress(folder):
    directory = folder / ".slidemuse-jobs"
    rows = []
    for path in sorted(directory.glob("*.json")):
        row = get(path)
        image = folder / (safe_id(path.stem) + ".png")
        state = row["state"]
        if state == "done" and (not image.is_file() or sha(image) != row.get("sha256")):
            state = "changed"
        rows.append(
            {
                "id": path.stem,
                "state": state,
                "updated": row["time"],
                "attempts": row["attempts"],
            }
        )
    return {"ok": True, "jobs": rows, "network_calls": 0}


def run(a):
    if a.action == "status":
        return progress(a.out if a.out.is_dir() else a.out.parent)
    extra = {}
    if a.action == "preview":
        from skill_grid import plan, store_plan, summary

        info, jobs = plan(a)
        folder = a.out
        extra = summary(info)
        if a.only:
            jobs = [jobs[a.only - 1]]
    else:
        folder, jobs, decision = get_jobs(a)
        if a.action in ("pages", "retry"):
            from skill_queue import allow_requests

            jobs, retained = allow_requests(a, jobs)
            extra.update(decision, can_deliver=False)
            if retained:
                extra["retained_after_review"] = retained
            if not jobs:
                return {
                    "ok": True,
                    "image_calls": 0,
                    "network_calls": 0,
                    "results": [],
                    "requests": [],
                    "dry_run": not a.confirm_paid,
                    **extra,
                    "next": "已保留这些页。用 queue 查看待做页和待修项，不重复发起生图。",
                }
    if any(len(refs) > 16 for _, _, refs, _ in jobs):
        raise ValueError("参考图超过单次图像接口容量，请先整理材料。")
    details = [
        {
            "id": k,
            "route": "edits" if refs else "generations",
            "references": len(refs),
            "mask": mask is not None,
            "characters": len(text),
            "transparent": bool(getattr(a, "transparent", False)),
        }
        for k, text, refs, mask in jobs
    ]
    which = selection()
    if getattr(a, "export_plan", False):
        if a.action == "pages":
            from skill_pilot import request_bundle

            if which != "current":
                raise ValueError(
                    "当前工具的任务导出只在用户选择当前工具后使用。没有发送请求。"
                )
            return {
                **extra,
                "choice": which,
                "requests": details,
                **request_bundle(folder, jobs, decision, a.draft, a.jobs, a.size),
            }
        exported = store_plan(folder, info, jobs, export=True)
        pending = [item for item in details if item["id"] not in exported["retained"]]
        return {
            "ok": True,
            "choice": which,
            "network_calls": 0,
            "requests": pending,
            **extra,
            **exported,
            "next": "用选定工具按 request_files 里尚缺的套号各生成一张六宫格，按原编号保存。逐格核对后运行 gallery。"
            if pending
            else "这批图片已存在，直接核对原图，不要重复生图。",
        }
    if not a.confirm_paid:
        return {
            "ok": True,
            "dry_run": True,
            **extra,
            **({"fyai": fyai_status()} if which == "fyai" else {}),
            "choice": which,
            "requests": details,
            "network_calls": 0,
            "note": (
                "本次只会准备试做页。requests 是全部计划，next_batch 是当次可以执行的页。"
                if extra.get("stage") == "pilot"
                else ""
            )
            + "仅检查请求计划，未调用生图。实际生成须有该服务、张数和费用的明确授权。",
        }
    if which not in ("fyai", "compatible"):
        raise ValueError("用户没有选择外部生图接口。请沿用当前工具，不会发送请求。")
    if any(refs for _, _, refs, _ in jobs) and not a.allow_reference_upload:
        raise ValueError("需要先取得这些参考图的上传许可。没有发送请求。")
    base, model = config(which)
    credential(which, base)
    folder = folder.resolve()
    if a.action == "preview":
        extra.update(store_plan(folder, info, jobs))
    records = child(folder, ".slidemuse-jobs")
    records.mkdir(exist_ok=True, parents=True)
    results = []
    calls = 0
    for key, prompt, refs, mask in jobs:
        target = child(folder, key + ".png")
        log = child(records, key + ".json")
        layout_prompt = (
            prompt.replace("画幅 2048×1152", "画幅 " + a.size.replace("x", "×"))
            if a.action not in ("generate", "edit")
            else prompt
        )
        payload = {
            "model": model,
            "prompt": layout_prompt,
            "size": a.size,
            "quality": a.quality,
            "n": 1,
            "output_format": "png",
        }
        if getattr(a, "transparent", False):
            payload["background"] = "transparent"
        job = digest(
            [base, payload, [p["sha256"] for p in refs], mask and mask["sha256"]]
        )
        try:
            with FileLock(str(log) + ".lock", timeout=0):
                prev = get(log) if log.is_file() else {}
                if target.exists() or target.is_symlink():
                    if (
                        prev.get("job") == job
                        and prev.get("state") == "done"
                        and prev.get("sha256") == sha(target)
                    ):
                        results.append(
                            {"id": key, "state": "reused", "path": str(target)}
                        )
                        continue
                    raise FileExistsError(f"{key} 已有成图，保留原件。修订请换新目录。")
                if prev.get("state") == "done":
                    raise ValueError(key + " 上次已成功，请先找回原图，避免重复扣费。")
                if a.action == "retry" and not prev:
                    raise ValueError(key + " 没有失败任务。")
                if prev and not a.check_retry:
                    raise ValueError(
                        key
                        + " 上次未确认结果。先查服务记录，确认需要重试后再提交这一页。"
                    )
                if prev and prev.get("job") != job:
                    raise ValueError(key + " 的指令、模型或图片已经变更，请用新目录。")
                row = {
                    "id": key,
                    **({"plan_id": info["plan_id"]} if a.action == "preview" else {}),
                    "job": job,
                    "time": now(),
                    "model": model,
                    "state": "pending",
                    "attempts": 1 + prev.get("attempts", 0),
                }
                if getattr(a, "redraw_reviewed", False):
                    from skill_queue import reserve_repaint

                    reserve_repaint(a, key)
                if a.action in ("pages", "retry"):
                    from skill_pilot import reserve

                    reserve(a.jobs, decision, key, folder)
                journal(log, row)
                try:
                    calls += 1
                    data, w, h, rid = request(payload, refs, mask)
                    temp = records / (key + "-" + secrets.token_hex(5) + ".tmp")
                    try:
                        with temp.open("xb") as f:
                            f.write(data)
                        if target.exists():
                            raise FileExistsError("已有结果，保留原文件。")
                        temp.rename(target)
                    finally:
                        temp.unlink(missing_ok=True)
                    row.update(
                        state="done", time=now(), sha256=sha(target), size=[w, h]
                    )
                    if rid and re.fullmatch(r"[a-zA-Z0-9._-]{3,100}", rid):
                        row["request_id"] = rid
                    journal(log, row)
                    results.append(
                        {
                            "id": key,
                            "state": "done",
                            "path": str(target),
                            "size": [w, h],
                            "ready_for_review": bool(getattr(a, "transparent", False))
                            or (w >= 960 and abs(w - h * 16 / 9) <= 2),
                        }
                    )
                except Exception:
                    journal(log, dict(row, state="check_required", time=now()))
                    raise
        except Timeout:
            raise ValueError(key + " 正在处理，不要重复提交。") from None
    if a.action in ("pages", "retry"):
        from skill_pilot import check_args

        extra["after_drawing"] = check_args(
            a.draft, a.jobs, folder, [r["id"] for r in results]
        )
    return {
        "ok": True,
        "image_calls": calls,
        **extra,
        "results": results,
        "next": (
            "试做页已保留。先按 after_drawing 执行一次 image-check，再处理下一批。"
            if extra.get("stage") == "pilot"
            else "按真实成图执行 gallery 或 image-check，未自动判为通过。"
        ),
    }
