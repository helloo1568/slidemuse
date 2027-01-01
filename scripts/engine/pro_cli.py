"""User-facing entry point for the local presentation engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pro_common import BRAND, VERSION


def parser():
    cmd = argparse.ArgumentParser(
        prog="slidemuse.py", description=f"{BRAND} {VERSION} · 图片稿与原图还原"
    )
    cmd.add_argument("--version", action="version", version=f"{BRAND} {VERSION}")
    sub = cmd.add_subparsers(dest="cmd", required=True)

    def add(name, title, *paths, backend=False):
        p = sub.add_parser(name, help=title, description=title)
        for field in paths:
            p.add_argument(field, type=Path)
        if backend:
            p.add_argument(
                "--backend",
                choices=("auto", "wps", "powerpoint", "libreoffice")
                + (() if name == "probe" else ("file",)),
                default="auto",
            )
        return p

    from skill_runtime import commands

    commands(add)
    add("intake", "缺材料时的简短提示")
    p = add("gallery", "将四套六宫格做成图片附件和离线放大页", "out")
    p.add_argument("--images", type=Path, nargs=4, required=True)
    p.add_argument("--names", nargs=4, required=True)
    p.add_argument(
        "--grid", type=Path, help="本轮 grid.json，默认取第一张原图同目录的文件"
    )
    p.add_argument(
        "--boxes",
        type=Path,
        help="按 01 至 04 登记的六格实测框 JSON，仅需提供有偏差的套号",
    )
    p.add_argument("--title", default="四套六宫格风格预览")
    p.add_argument(
        "--check-layout", action="store_true", help="先检查四张原图是否都把正文挤在一侧"
    )
    p.add_argument("--cache", type=Path)
    add("preview", "补发图片与离线预览文件", "gallery")
    p = add("display", "登记客户端真实展示回执", "gallery")
    p.add_argument("--id", required=True)
    p.add_argument(
        "--via",
        required=True,
        choices=["attached_png", "inline_four", "user_saw_images", "opened_gallery"],
    )
    p.add_argument("--receipt", required=True)
    p = add("select", "记录看图后的实际选择", "gallery")
    p.add_argument("--number", type=int, required=True)
    p.add_argument("--reply", required=True)
    p.add_argument(
        "--slot",
        type=int,
        choices=range(1, 7),
        help="选中套中用于制作的参考格，默认取正文",
    )
    p.add_argument("--box", nargs=4, type=int, help="按原图实测左、上、宽、高")
    add("draft", "检查上屏内容、来源与未完成步骤", "draft").add_argument(
        "--gallery", type=Path
    )
    add("fonts", "列出随包、云端和本机字体及用途，不下载字库")
    p = add("plan", "试排整套稿件并对比阅读和投影", "draft", "out")
    p.add_argument(
        "--artwork", type=Path, help="按参考素材的实际宽高比规划整页构图，仅输出预览"
    )
    p = add("prepare", "核对文稿和风格决定，生成逐页生图任务", "draft", "out")
    p.add_argument("--gallery", type=Path)
    p = add(
        "image-check", "检查真实图片，生成看图核对表", "draft", "jobs", "images", "out"
    )
    p.add_argument("--cache", type=Path)
    p.add_argument(
        "--only", nargs="+", help="只验指定生图页，可用 --only s05。正式交付时核对整套"
    )
    p.add_argument(
        "--reuse",
        nargs="+",
        type=Path,
        help="之前核对过的目录。仅保留输入、原图、识别与检查结果均未变化且完整的逐页记录",
    )
    add(
        "images",
        "组装图片版并用实际办公软件渲染",
        "draft",
        "jobs",
        "images",
        "review",
        "out",
        backend=True,
    )
    p = add(
        "scan", "从图片、目录、PDF 或 PPTX 获取页面，按两种尺寸识别", "source", "out"
    )
    p.add_argument("--spec", type=Path)
    p.add_argument("--only", nargs="+", type=int, help="原稿页码，从 1 开始")
    p.add_argument("--cache", type=Path)
    p.add_argument(
        "--text-only", action="store_true", help="仅在用户明确只改字、保留底图时使用"
    )
    notes = p.add_mutually_exclusive_group()
    notes.add_argument(
        "--keep-notes",
        dest="keep_notes",
        action="store_true",
        default=None,
        help="沿用已有备注",
    )
    notes.add_argument(
        "--drop-notes", dest="keep_notes", action="store_false", help="明确不保留备注"
    )
    p.add_argument("--review", type=Path, help="对应图片版的核对记录")
    p.add_argument(
        "--reuse-scan", type=Path, help="沿用同图同字、已核过的校字及同一行合并"
    )
    p = add(
        "build",
        "依据逐页决定分层还原，制作可编辑候选稿",
        "project",
        "out",
        backend=True,
    )
    p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--width", type=int)
    p.add_argument("--keep-trials", action="store_true")
    p.add_argument(
        "--inspect-out",
        type=Path,
        help="在另一新目录接着执行 inspect，保留逐页人工核对",
    )
    p.add_argument(
        "--reuse", type=Path, help="复用同版本的候选稿或中断目录，局部重建后复核整套"
    )
    add("inspect", "核查图层、文字、关系与渲染，真的修改一份副本", "candidate", "out")
    add("publish", "逐页核对后输出可编辑文件", "candidate", "inspection", "out")
    p = add("probe", "单独试改已有的可编辑 PPTX", "source", "out", backend=True)
    p.add_argument("--width", type=int, default=1600)
    p.add_argument("--replacement", type=Path)
    p.add_argument("--picture-roles", type=Path)
    add("paragraph-plan", "按校字结果重算分栏和可合并的段落", "project")
    p = add("layer-check", "检查图片裁切和移图后的残留", "source", "out", backend=True)
    p.add_argument("--pages", type=int, nargs="+")
    p.add_argument("--width", type=int, default=1400)
    p.add_argument("--picture-roles", type=Path)
    p.set_defaults(backend="file")
    p = add("render-proof", "实渲染并保留可复用页面", "source", "out", backend=True)
    p.add_argument("--pages", type=int, nargs="+")
    p.add_argument("--width", type=int, default=1600)
    p.add_argument("--font-proof", action="store_true")
    p = add(
        "stabilize",
        "按原图指定单列题签与描边数字，在副本修正和复验",
        "source",
        "spec",
        "out",
        backend=True,
    )
    p.add_argument("--width", type=int, default=1600)
    p.add_argument("--compare", action="store_true")
    add("font-check", "离线逐框检查中英文混排和繁体字覆盖", "source")
    add("object-list", "列出页码、对象编号及原有目录目标", "source")
    for name in ("batch-edit", "chapter-links"):
        p = add(
            name,
            "在副本批量修改或按章名建立目录",
            "source",
            "spec",
            "out",
            backend=True,
        )
        p.add_argument("--except-pages", type=int, nargs="+")
        p.add_argument("--width", type=int, default=1400)
        p.set_defaults(backend="file")
    p = add(
        "probe-length", "在副本试加字并检查邻栏和断行", "source", "out", backend=True
    )
    p.add_argument("--spec", type=Path)
    p.add_argument("--pages", nargs="+", type=int)
    p.add_argument("--width", type=int, default=1400)
    add(
        "refresh-preview", "按放映首页更新副本的内嵌预览", "source", "out", backend=True
    )
    p = add(
        "poster",
        "按实际放映画面选取一大四小，生成竖版推广主图",
        "source",
        "out",
        backend=True,
    )
    p.add_argument("--title", required=True)
    p.add_argument("--subtitle", required=True)
    p.add_argument("--pages", type=int, nargs=5, required=True)
    p.add_argument(
        "--archive-name", help="按作品编号、名称和风格将原稿副本与主图配对收录"
    )
    p.add_argument("--color", help="底色，格式 #RRGGBB")
    return cmd


def dispatch(a):
    cmd = a.cmd
    from skill_runtime import custom

    value = custom(a)
    if value is not None:
        return value
    if cmd in {"gallery", "preview", "display", "select"}:
        from pro_gallery import gallery, handoff, record, select

        if cmd == "gallery":
            return gallery(
                a.images,
                a.names,
                a.out,
                a.title,
                check_layout=a.check_layout,
                grid=a.grid,
                boxes=a.boxes,
                cache=a.cache,
            )
        if cmd == "preview":
            return handoff(a.gallery)
        if cmd == "display":
            return record(a.gallery, a.id, a.via, a.receipt)
        return select(a.gallery, a.number, a.reply, a.slot, a.box)
    if cmd == "fonts":
        from pro_type import issued_faces
        from skill_font_catalog import chinese
        from skill_font_cloud import summary

        listed = issued_faces()

        return {
            "fonts": listed,
            "bundled_chinese_families": len(chinese()),
            **summary(listed),
            "note": "随包字体可直接使用。云端字体首次选用时下载，cached 表示已缓存。列表不下载字体。设备字体单独列出。",
        }
    if cmd == "plan":
        from pro_plan import preview

        report = preview(a.draft, a.out, a.artwork)
        return {
            **report,
            "can_deliver": False,
            "next": "这是排版计划。执行 workflow 核对授权、六宫格选型和逐页生图进度。",
        }
    if cmd in {"draft", "prepare"}:
        from pro_content import prepare

        if cmd == "draft":
            from skill_workflow import inspect_draft

            return inspect_draft(a.draft, a.gallery)
        return prepare(a.draft, a.out, a.gallery)
    if cmd in {"image-check", "images"}:
        from pro_images import assemble, image_check

        if cmd == "image-check":
            return image_check(
                a.draft, a.jobs, a.images, a.out, a.cache, a.only, a.reuse
            )
        from skill_workflow import seal

        result = assemble(a.draft, a.jobs, a.images, a.review, a.out, a.backend)
        return seal(result, a.draft, a.jobs, a.review, a.out)
    if cmd == "scan":
        from pro_scan import scan

        return scan(
            a.source,
            a.out,
            cache=a.cache,
            spec_path=a.spec,
            keep_notes=a.keep_notes,
            review_path=a.review,
            reuse_scan=a.reuse_scan,
            text_only=a.text_only,
            only=a.only,
        )
    if cmd == "build":
        if getattr(a, "inspect_out", None) is not None:
            from skill_export import build_and_inspect

            return build_and_inspect(a, dispatch)
        from pro_rebuild import candidate

        return candidate(
            a.project,
            a.out,
            backend=a.backend,
            rounds=a.rounds,
            width=a.width,
            keep_trials=a.keep_trials,
            reuse=a.reuse,
        )
    if cmd == "inspect":
        from pro_qa import inspect

        report = inspect(a.candidate, a.out)
        return {
            "folder": str(a.out.resolve()),
            "ok": report["can_review"],
            "editability": report["editability"],
            "fonts": report.get("fonts"),
            "errors": report["errors"],
            "next": "逐页查看还原对照与试改效果，再如实填写 review.json。文件发生变化要重新检查。"
            if report["can_review"]
            else "请按逐页问题返回 decisions.json 补齐对象、修正图层，再实测。",
            "review": [
                {"id": p["id"], "warnings": p["review"]}
                for p in report["pages"]
                if p["review"]
            ],
        }
    if cmd == "publish":
        from pro_qa import publish

        return publish(a.candidate, a.inspection, a.out)
    if cmd in ("refresh-preview", "poster"):
        from skill_preview import export

        return export(a)
    if cmd == "font-check":
        from skill_font_check import font_check

        return font_check(a.source)
    if cmd == "object-list":
        from skill_batch import inventory

        return inventory(a.source)
    if cmd in ("chapter-links", "batch-edit"):
        from skill_batch import run

        return run(a)
    if cmd == "probe-length":
        from skill_growth import probe_length

        return probe_length(a.source, a.out, a.spec, a.pages, a.backend, a.width)
    if cmd == "paragraph-plan":
        from skill_edit import paragraph_plan

        return paragraph_plan(a.project)
    if cmd == "render-proof":
        from skill_recovery import proof

        return proof(a.source, a.out, a.pages, a.width, a.backend, a.font_proof)
    if cmd == "stabilize":
        from skill_stability import stabilize

        return stabilize(a.source, a.spec, a.out, a.backend, a.width, a.compare)
    if cmd == "layer-check":
        from skill_residue import layer_check

        return layer_check(
            a.source, a.out, a.pages, a.backend, a.width, a.picture_roles
        )
    if cmd == "probe":
        from skill_isolation import probe

        return probe(
            a.source,
            a.out,
            a.backend,
            a.width,
            replacement=a.replacement,
            picture_roles=a.picture_roles,
        )
    raise ValueError(cmd)


def main():
    for stream in [sys.stdout, sys.stderr]:
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    a = parser().parse_args()
    try:
        from skill_office import session
        from skill_recovery import recovery

        with session(a.cmd), recovery(a) as history:
            result = dispatch(a)
        if history and isinstance(result, dict):
            result["render_history"] = history
        from skill_guidance import attach

        attach(a.cmd, result, a)
        if a.cmd in {
            "draft",
            "plan",
            "prepare",
            "gallery",
            "display",
            "select",
            "preview",
            "generate",
            "image-check",
            "images",
            "scan",
            "install",
            "doctor",
            "density",
            "queue",
            "fix-word",
            "verify",
        }:
            result["can_deliver"] = False
            if a.cmd in {"scan", "images", "plan", "draft", "image-check"}:
                result["delivery_scope"] = (
                    "仅完成当前步骤。完整新稿交付使用 workflow 核对图片版。已有原图还原按原图还原手册另验。"
                )
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        if result.get("ok") is False or result.get("status") == "repair":
            return 3
        return 0
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - stable JSON at the process boundary
        reason = str(exc).strip() or type(exc).__name__
        print(
            json.dumps(
                {"ok": False, "command": a.cmd, "error": reason}, ensure_ascii=False
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
