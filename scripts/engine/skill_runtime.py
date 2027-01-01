"""Self-contained skill commands and isolated dependency installation."""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pro_common import BRAND, VERSION

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "data" / "requirements.txt"
if (
    sys.implementation.cache_tag == "cpython-313"
    and sys.platform == "win32"
    and platform.machine().lower() == "amd64"
    and sys.maxsize > 2**32
    and not hasattr(sys, "abiflags")
):
    REQUIREMENTS = ROOT / "data" / "windows-313.lock"
elif (
    sys.implementation.cache_tag == "cpython-314"
    and sys.platform == "linux"
    and platform.machine() == "x86_64"
    and platform.libc_ver()[0] == "glibc"
    and not sys.abiflags
):
    REQUIREMENTS = ROOT / "data" / "linux-314.lock"
BUILD_ID = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()[:12]
if REQUIREMENTS.suffix == ".lock":
    BUILD_ID += "-local1"


def profile():
    value = os.getenv("SLIDEMUSE_PPT_HOME")
    if value:
        return Path(value).expanduser().resolve()
    return Path.home() / ".slidemuse-ppt"


def storage():
    if os.getenv("SLIDEMUSE_PPT_DEPS"):
        return Path(os.environ["SLIDEMUSE_PPT_DEPS"]).expanduser().resolve()
    if os.name == "nt" and Path("D:/").is_dir():
        import getpass

        sid = hashlib.sha256(
            (str(Path.home()) + getpass.getuser()).encode()
        ).hexdigest()[:14]
        for candidate in [
            Path("D:/Program Files/Slidemuse PPT") / sid,
            Path("D:/tools/Slidemuse PPT") / sid,
        ]:
            if candidate.is_dir():
                return candidate
            try:
                candidate.mkdir(parents=True, exist_ok=True)
                return candidate
            except OSError:
                continue
    return profile() / "runtime"


def tag():
    return "-".join(
        [
            sys.implementation.cache_tag,
            sys.platform,
            platform.machine().lower(),
            BUILD_ID,
        ]
    )


def location(base=None):
    base = base or storage() / tag()
    pointer = base / "current"
    if pointer.is_file():
        name = pointer.read_text(encoding="ascii").strip()
        if (
            name.startswith("env-")
            and "/" not in name
            and "\\" not in name
            and ":" not in name
            and (base / name).is_dir()
        ):
            return base / name
    return None


def boot():
    if len(sys.argv) < 2:
        sys.argv.append("welcome")
    if "--offline" in sys.argv[1:]:
        os.environ["SLIDEMUSE_OFFLINE"] = "1"
        if sys.argv[1] not in ("install", "安装"):
            sys.argv.remove("--offline")
    if sys.argv[1] == "安装":
        sys.argv[1] = "install"
    if sys.argv[1:3] == ["generate", "image"]:
        if sys.argv[3:4] in (["generate"], ["edit"]):
            del sys.argv[2]
        else:
            sys.argv[2] = "generate"
    from skill_interpreter import select

    exit_code = select(sys.modules[__name__])
    if exit_code is not None:
        return exit_code
    if sys.argv[1] not in (
        "install",
        "welcome",
        "shown",
        "choose",
        "intake",
        "verify",
        "guide",
        "-h",
        "--help",
        "--version",
    ):
        target = location()
        if (
            not target
            and REQUIREMENTS.suffix == ".lock"
            and sys.argv[1]
            in {"workflow", "scan", "images", "build", "prepare", "draft"}
            and not set(sys.argv[2:]).intersection({"-h", "--help"})
        ):
            # Self-test the same local selection and OCR used by the workflow.
            from types import SimpleNamespace

            outcome = install(SimpleNamespace(offline=offline(), repair=False))
            if not outcome.get("installed"):
                print(json.dumps(outcome, ensure_ascii=False))
                return 3
            target = location()
        if target:
            sys.path.insert(1, str(target))
    from pro_cli import main

    return main()


def commands(add):
    add(
        "reference-map",
        "量取参考拼图的候选页并输出裁片，核对后按页使用",
        "source",
        "out",
    )
    inherit = add(
        "inherit-style",
        "扩页或重新构图时把已定画风带入新副本",
        "source",
        "draft",
        "out",
    )
    inherit.add_argument("--reply", required=True)
    inherit.add_argument("--gallery", type=Path)
    add(
        "split-picture",
        "在副本中按核对过的轮廓拆图、还原可编辑路径",
        "source",
        "plan",
        "out",
    )
    swap = add(
        "replace-picture",
        "在副本中换图，按文字下方的实际画面调整字色",
        "source",
        "replacement",
        "out",
        backend=True,
    )
    swap.add_argument("--page", type=int, required=True)
    swap.add_argument("--picture", required=True)
    revise = add(
        "revise-page",
        "在副本里替换一张整页图，复用未变页的核对记录",
        "draft",
        "jobs",
        "images",
        "review",
        "out",
    )
    revise.add_argument("--page", required=True)
    revise.add_argument("--replacement", type=Path, required=True)
    revise.add_argument("--cache", type=Path)
    compare = add(
        "compare-page",
        "框选局部并放大核对修订前后的两张图",
        "source",
        "replacement",
        "out",
    )
    compare.add_argument("--draft", type=Path)
    compare.add_argument("--page")
    compare.add_argument("--restore", action="store_true", help="按原图还原")
    for p in (revise, compare):
        p.add_argument(
            "--region", type=int, nargs=4, action="append", metavar=("X", "Y", "W", "H")
        )
        p.add_argument("--detail", action="append", help="补充本页须复看的细节")
    objects = add(
        "objects", "逐页核对成品的文字、独立图件、原生形状、图表及工作簿", "source"
    )
    objects.add_argument("--spec", type=Path, help="原图片稿的 image-deck.pages.json")
    objects.add_argument("--project", type=Path, help="已核对的 scan 目录")
    objects.add_argument("--out", type=Path, help="另存一份对象核对 JSON")

    # Selection and guidance run here. Only an explicit image command may call a provider.
    task = add("workflow", "新建或继续一份图片优先的新稿，逐项核实进度和最终图片版")
    task.add_argument("draft", type=Path, nargs="?")
    note_mode = task.add_mutually_exclusive_group()
    note_mode.add_argument(
        "--drop-notes", dest="drop_notes", action="store_true", default=None
    )
    note_mode.add_argument("--keep-notes", dest="drop_notes", action="store_false")
    task.add_argument(
        "--editable-asked",
        action="store_true",
        help="只在已发出图片版和可编辑版询问后登记",
    )
    task.add_argument(
        "--editable-reply",
        help="用户明确指定交付版本的原话。新稿可随 --work 提前记录，也可在图片版核对后登记答复",
    )
    task.add_argument(
        "--advance",
        action="store_true",
        help="按需完成准备、本地选版和本地识字，需指定 --work，不代选风格、不生图、不计费",
    )
    task.add_argument(
        "--work",
        type=Path,
        help="只读检查本轮任务目录，返回下一步和参数，不自动出图或付费",
    )
    task.add_argument(
        "--images", type=Path, help="配合 --work 核对本轮成图目录，默认 art"
    )
    for field in ("gallery", "jobs", "review", "deck"):
        task.add_argument("--" + field, type=Path)
    add("queue", "查看尚未检查的页、待核实位置与保留的图", "draft", "jobs")
    fix = add(
        "fix-word",
        "目视确认后在副本中局部修正一个正文错字",
        "draft",
        "jobs",
        "images",
        "review",
        "out",
    )
    fix.add_argument("--page", required=True)
    fix.add_argument("--line", required=True)
    fix.add_argument("--seen", required=True, help="确认原图实际写出的单个汉字")
    fix.add_argument("--to", required=True, help="确认稿里的对应汉字")
    add("verify", "检查技能包和当前 Python 版本")
    from skill_guidance import TOPICS

    add("guide", "读取本地单项操作说明").add_argument("topic", choices=TOPICS)
    setup = add("install", "在独立目录一次配齐组件，实测中文 OCR 和 PPTX")
    setup.add_argument("--repair", action="store_true")
    source = setup.add_mutually_exclusive_group()
    source.add_argument(
        "--offline", action="store_true", help="只使用本机已有依赖、缓存或离线组件"
    )
    source.add_argument(
        "--allow-download",
        action="store_true",
        help="允许按需从当前环境的软件源安装组件",
    )
    doctor = add("doctor", "自检所需组件和办公软件")
    doctor.add_argument("--test", action="store_true")
    welcome = add("welcome", "获得首次提示及生图工具选择状态")
    welcome.add_argument(
        "--task", choices=["draw", "restore", "other"], default="other"
    )
    add("shown", "已向用户实际展示首次提示")
    add("choose", "记录用户明确选择的生图方式").add_argument(
        "provider", choices=["current", "fyai", "compatible"]
    )
    budget = add("density", "按阅读用途、证据图和有效陈述评估正文篇幅")
    budget.add_argument("draft", type=Path, nargs="?")
    budget.add_argument("--purpose", choices=["reading", "talk"], default="reading")
    budget.add_argument("--with-figure", action="store_true")
    budget.add_argument("--detailed", action="store_true")
    from skill_provider import parser

    parser(add("generate", "生图工具配置、试算、风格预览、生成、参考图编辑和逐页重试"))


def office():
    ppt = wps = False
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CLSID"
            ) as key:
                ppt = bool(winreg.QueryValue(key, None))
        except OSError:
            pass
        try:
            with winreg.OpenKey(
                winreg.HKEY_CLASSES_ROOT, r"kwpp.Application\CLSID"
            ) as key:
                wps = bool(winreg.QueryValue(key, None))
        except OSError:
            pass
    libre = shutil.which("soffice") or shutil.which("libreoffice")
    can_render = bool(
        ppt or wps or (libre and shutil.which("pdfinfo") and shutil.which("pdftoppm"))
    )
    return {
        "powerpoint_registered": ppt,
        "wps_registered": wps,
        "libreoffice": libre,
        "renderer_detected": can_render,
        "note": "实际渲染须在制稿时核对。"
        if can_render
        else "可导出 PPTX，实渲染和试改验收需要 WPS 演示、PowerPoint 或 LibreOffice 与 Poppler。",
    }


def check(test=False):
    import importlib

    import skill_provider

    report = {
        "product": BRAND,
        "version": VERSION,
        "python": sys.version.split()[0],
        "python_path": sys.executable,
        "office": office(),
        "image_backend": skill_provider.info(),
        "ok": False,
    }
    try:
        for name in (
            "PIL.Image",
            "pptx",
            "filelock",
            "jsonschema",
            "numpy",
            "cv2",
            "pypdfium2",
            "rapidocr",
            "onnxruntime",
            "fontTools.ttLib",
            "pro_content",
            "pro_images",
            "pro_qa",
            "pro_artwork",
            "skill_image",
        ):
            importlib.import_module(name)
        from pro_ocr import doctor

        report["ocr"] = doctor(test)
        if test:
            import cv2
            import numpy as np
            from PIL import Image
            from pptx import Presentation
            from pptx.util import Inches
            from pro_plan import plan_page

            result = plan_page(
                {},
                {},
                {
                    "role": "cover",
                    "items": [{"role": "title", "id": "_title", "text": "版式 123"}],
                    "visual_plan": {"kind": "typography"},
                    "text_density": {
                        "mode": "structure",
                        "body_units": 0,
                        "statements": 0,
                    },
                },
            )
            if not result["fits"]:
                raise ValueError("版面测量未通过")
            from skill_guidance import TOPICS, note

            for topic in TOPICS:
                note(topic)
            report.update(
                layout_backend="local",
                guidance="verified",
                guidance_backend="local",
                guidance_topics=len(TOPICS),
            )
            if not report["ocr"].get("ready"):
                raise ValueError(report["ocr"].get("message") or "识字实测未通过")
            sample_text = report["ocr"]["smoke"]["recognized"]
            deck = Presentation()
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            box = slide.shapes.add_textbox(0, 0, Inches(4), Inches(1))
            box.text = sample_text
            from build_editable_ppt import east_asian_font
            from pro_type import supports
            from skill_font_catalog import chinese, family_faces
            from skill_font_embed import audit, embed
            from skill_font_embed import prepare as plan_fonts

            samples = {family: "听芯智检 研发进度 2026" for family in chinese()}
            samples.update({"Slidemuse Tech": "ABC 123", "Slidemuse Serif": "Book"})
            for family, sample in samples.items():
                local = [f for f in family_faces(family) if f.source == "bundled"]
                if len(local) != (2 if family == "Slidemuse Tech" else 1) or any(
                    f.skip or not supports(f.file, sample) for f in local
                ):
                    raise ValueError("随包字体缺失或无法显示 " + family)
            east_asian_font(box.text_frame.paragraphs[0].font, "Slidemuse Hei")
            plan = plan_fonts(
                {
                    "slides": [
                        {
                            "id": "check",
                            "elements": [
                                {
                                    "type": "text",
                                    "id": "t",
                                    "text": sample_text,
                                    "font": "Slidemuse Hei",
                                }
                            ],
                        }
                    ]
                }
            )
            if plan.changed or ("Slidemuse Hei", "regular") not in plan.assets:
                raise ValueError("随包黑体测量未通过")
            embed(deck, plan)
            buf = io.BytesIO()
            Image.new("RGB", (24, 24), "#223344").save(buf, "PNG")
            if cv2.imdecode(
                np.frombuffer(buf.getvalue(), dtype=np.uint8), cv2.IMREAD_COLOR
            ).shape != (24, 24, 3):
                raise ValueError("本地图像读取未通过")
            buf.seek(0)
            slide.shapes.add_picture(buf, 0, Inches(1))
            out = io.BytesIO()
            deck.save(out)
            out.seek(0)
            checked = Presentation(out)
            audit(checked, plan)
            report["fonts"] = "verified"
            report["bundled_chinese_families"] = len(chinese())
            from skill_font_cloud import catalog

            report["cloud_chinese_families"] = len(catalog())
            shapes = checked.slides[0].shapes
            if (
                len(shapes) != 2
                or shapes[0].text != sample_text
                or shapes[1].image.size != (24, 24)
            ):
                raise ValueError("PPTX 回读未通过")
            report.update(
                pptx="verified",
                layout="verified",
                picture="verified",
                pptx_readback=shapes[0].text,
            )
        report["ok"] = report["ocr"]["ready"]
        if not report["ok"]:
            report["error"] = report["ocr"]["message"]
    except Exception as exc:  # noqa: BLE001 - report native library loading and test errors as a single readiness result.
        report["error"] = str(exc) or type(exc).__name__
        from skill_interpreter import SEARCH

        if SEARCH:
            report["other_environments"] = SEARCH
        report["repair"] = "请将原 ZIP 发给我并说“安装”，会自动选择合适的组件。"
    return report


def check_fresh(target=None):
    # Run the self-test in a fresh interpreter. Failed imports must not contaminate the installed environment.
    script = (
        "import sys;sys.path[:0]=sys.argv[1:];sys.argv=['slidemuse.py','doctor','--test'];"
        "from pro_cli import main;raise SystemExit(main())"
    )
    flags = ["-I", "-S"] if target and REQUIREMENTS.suffix == ".lock" else []
    cmd = [
        sys.executable,
        *flags,
        "-B",
        "-X",
        "utf8",
        "-c",
        script,
        str(ROOT / "engine"),
        str(ROOT),
    ]
    if target:
        cmd.append(str(target))
    result = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True, timeout=180, check=False
    )
    try:
        data = json.loads(result.stdout.decode("utf8"))
        if result.returncode:
            data["ok"] = False
        return data
    except (ValueError, UnicodeError):
        return {
            "ok": False,
            "error": "自检进程未完成，请检查当前任务环境可用的内存和运行组件。",
            "exit": result.returncode,
        }


def _complete(result):
    ocr = result.get("ocr", {})
    smoke = ocr.get("smoke")
    return bool(
        result.get("ok")
        and all(
            result.get(k) == "verified"
            for k in ("pptx", "picture", "layout", "fonts", "guidance")
        )
        and ocr.get("ready")
        and isinstance(smoke, dict)
        and smoke.get("recognized")
        and smoke["recognized"] == result.get("pptx_readback")
    )


def _checked(target=None):
    result = check_fresh(target)
    result["ok"] = _complete(result)
    return result


def _install_report(result, *, mode, path=None, bundle=None, previous=None, stats=None):
    from skill_provider import welcome

    ok = _complete(result)
    response = dict(
        result, product=BRAND, version=VERSION, installed=ok, ok=ok, dependencies=mode
    )
    if bundle:
        response["bundle"] = {
            key: value for key, value in bundle.items() if key != "parts"
        }
    if stats is not None:
        response.update(stats)
    elif mode != "prepared":
        response["downloaded_bytes"] = 0
    if ok:
        response["path"] = str(path or "host")
        response["welcome"] = welcome("other")
        response["message"] = (
            f"{BRAND} {VERSION} 的文字识别、图片处理、本地指引、选版与排版、字体嵌入和 PPT 文件读写已通过自检。"
        )
    else:
        response["previous_kept"] = bool(previous)
        response["error"] = response.get("error") or "自检未完成，不能确认技能已就绪。"
    return response


def offline():
    return os.getenv("SLIDEMUSE_OFFLINE", "").lower() in {"1", "true", "yes"}


def install(a):
    """Reuse tested environments, then try local archives, then the configured package index."""
    import skill_offline

    local_only = a.offline or offline()
    if local_only:
        os.environ["SLIDEMUSE_OFFLINE"] = "1"
    old = location()
    skill_offline.progress("正在检查本机已有的组件。")
    if not a.repair:
        ready = _checked(old)
        if ready["ok"]:
            return _install_report(ready, mode="reused", path=old, previous=old)

    bundle = skill_offline.plan(ROOT, REQUIREMENTS)
    if bundle:
        base = storage()
        cache = base / "downloads"
        if (
            os.name == "nt"
            and Path("D:/").is_dir()
            and not os.getenv("SLIDEMUSE_PPT_DEPS")
        ):
            cache = Path("D:/Downloads/Slidemuse PPT") / base.name
        source = Path(os.getenv("SLIDEMUSE_PPT_COMPONENTS", ROOT / "offline"))
        archives = [source / p["file"] for p in bundle["parts"]]
        if not all(p.is_file() for p in archives):
            archives = [cache / (p["sha256"] + ".bin") for p in bundle["parts"]]
        available = all(p.is_file() for p in archives)
        if available or (not local_only and os.getenv("SLIDEMUSE_PPT_MIRROR")):
            stats = {"downloaded_bytes": 0, "cached_parts": 0, "retries": 0}
            try:
                ready, env_path = skill_offline.prepare(
                    bundle,
                    base / tag(),
                    _checked,
                    cache,
                    stats,
                    paths=archives if available else None,
                )
            except (OSError, ValueError, EOFError, subprocess.TimeoutExpired) as error:
                ready, env_path = {"ok": False, "error": str(error)}, None
            return _install_report(
                ready,
                mode="local_archives" if available else "verified_download",
                path=env_path,
                bundle=bundle,
                previous=old,
                stats=stats,
            )
    if local_only and not os.getenv("SLIDEMUSE_WHEELHOUSE"):
        reason = "缺少可用的本地组件。可提供离线组件目录，或允许从软件源安装依赖。"
        if not a.repair and ready.get("error"):
            reason = ready["error"] + " " + reason
        return _install_report(
            {"ok": False, "error": reason}, mode="offline", previous=old
        )
    skill_offline.progress("正在通过本地文件或当前环境的软件源准备兼容组件。")
    try:
        return _install_online(old)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return _install_report(
            {"ok": False, "error": str(error)}, mode="prepared", previous=old
        )


def _install_online(old):
    base = storage() / tag()
    base.mkdir(parents=True, exist_ok=True)
    # Unique directories allow simultaneous installs without mutating a running task.
    pending = Path(tempfile.mkdtemp(prefix="env-", dir=base))
    env = dict(os.environ)
    downloads = (
        Path("D:/Downloads/Slidemuse PPT")
        if os.name == "nt" and Path("D:/").is_dir()
        else base / "downloads"
    )
    if "SLIDEMUSE_PPT_DEPS" in env:
        downloads = (
            Path(env.get("PIP_CACHE_DIR", str(storage() / "downloads")))
            .resolve()
            .parent
            / "setup"
        )
    downloads.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="install-", dir=downloads) as temp:
        env.update(
            TMP=temp,
            TEMP=temp,
            TMPDIR=temp,
            PIP_NO_INPUT="1",
            PIP_DISABLE_PIP_VERSION_CHECK="1",
        )
        if not env.get("PIP_CACHE_DIR"):
            env["PIP_CACHE_DIR"] = str(Path(temp) / "pip-cache")
        import importlib.util

        if importlib.util.find_spec("pip"):
            command = [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--no-compile",
                "--progress-bar",
                "off",
                "--retries",
                "2",
                "--timeout",
                "100",
            ]
        elif shutil.which("uv"):
            env["UV_CACHE_DIR"] = str(Path(temp) / "uv-cache")
            command = [shutil.which("uv"), "pip", "install", "--python", sys.executable]
        else:
            return {
                "ok": False,
                "installed": False,
                "error": "当前任务环境没有 pip 或 uv，请使用允许安装依赖的任务环境。",
            }
        if os.getenv("SLIDEMUSE_WHEELHOUSE"):
            wheels = (
                Path(os.environ["SLIDEMUSE_WHEELHOUSE"])
                .expanduser()
                .resolve(strict=True)
            )
            if not wheels.is_dir():
                raise ValueError("离线依赖目录不存在。")
            command.extend(["--no-index", "--find-links", str(wheels)])
            env.update(PIP_NO_INDEX="1", PIP_FIND_LINKS=str(wheels), UV_OFFLINE="1")
        if REQUIREMENTS.suffix == ".lock":
            command.extend(["--require-hashes", "--no-deps"])
        result = subprocess.run(
            command
            + [
                "--only-binary=:all:",
                "--target",
                str(pending),
                "-r",
                str(REQUIREMENTS),
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            timeout=1350,
            check=False,
        )
    if result.returncode:
        import re

        errors = result.stderr.decode("utf-8", "replace")
        package = re.search(
            r"No matching distribution found for ([A-Za-z0-9_.-]+)", errors
        )
        reason = (
            "找不到适配当前环境的包 " + package[1]
            if package
            else "下载组件失败，请检查任务的联网权限、软件源和可用空间。"
        )
        return {
            "ok": False,
            "installed": False,
            "error": reason,
            "exit": result.returncode,
            "previous_kept": bool(old),
        }
    ready = _checked(pending)
    if not ready["ok"]:
        return dict(ready, installed=False, previous_kept=bool(old))
    pointer = base / (pending.name + ".ready")
    pointer.write_text(pending.name, encoding="ascii")
    pointer.replace(base / "current")
    return _install_report(ready, mode="prepared", path=pending, previous=old)


def custom(a):
    if a.cmd == "reference-map":
        from skill_reference_map import map_image

        return map_image(a)
    if a.cmd == "inherit-style":
        from skill_reference import inherit

        return inherit(a)
    if a.cmd == "guide":
        from skill_guidance import note

        return {
            "ok": True,
            "can_deliver": False,
            "task_notes": note(a.topic),
            "task_phase": a.topic,
            "task_notes_source": "local",
            "task_notes_ready": True,
        }
    if a.cmd == "split-picture":
        from skill_scene_parts import split_picture

        return split_picture(a.source, a.plan, a.out)
    if a.cmd == "replace-picture":
        from skill_contrast import replace_and_adapt

        return replace_and_adapt(
            a.source, a.page, a.picture, a.replacement, a.out, a.backend
        )
    if a.cmd == "compare-page":
        from skill_compare import run

        return run(a)
    if a.cmd == "revise-page":
        from skill_review import revise_page

        return revise_page(a)
    if a.cmd == "objects":
        from skill_objects import audit

        return audit(a)
    if a.cmd == "workflow":
        from skill_workflow import workflow

        return {"product": BRAND, "version": VERSION, **workflow(a)}
    if a.cmd == "queue":
        from skill_queue import queue

        return queue(a.draft, a.jobs)
    if a.cmd == "fix-word":
        from skill_typo import repair

        return repair(a)
    if a.cmd == "density":
        from skill_density import density

        return density(a)
    if a.cmd == "install":
        return install(a)
    if a.cmd == "doctor":
        return check(a.test)
    if a.cmd == "verify":
        from skill_guidance import TOPICS, note

        for topic in TOPICS:
            note(topic)
        for filename in (
            "layout_selection.py",
            "pro_plan.py",
            "skill_workflow.py",
            "pro_scan.py",
        ):
            file = ROOT / "engine" / filename
            compile(file.read_bytes(), str(file), "exec")
        return {
            "source": "local",
            "guidance_topics": len(TOPICS),
            "ok": True,
            "product": BRAND,
            "version": VERSION,
            "engine": sys.implementation.cache_tag,
        }
    if a.cmd == "intake":
        return {
            "message": "把 PDF、论文、报告、书籍、Word、Markdown、图片或文字直接发给我即可。"
        }
    if a.cmd in ("welcome", "shown", "choose", "generate"):
        from skill_provider import dispatch

        return dispatch(a)
    return None
