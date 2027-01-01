"""First-use notice, explicit image-provider choice, and the optional paid endpoint."""

from __future__ import annotations

import base64
import getpass
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
import warnings
from datetime import datetime, timezone
from pathlib import Path

from skill_runtime import profile

FYAI = "https://fyai.uk/v1"
MODEL = "gpt-image-2.6-sunburst"
URL = "https://fyai.uk/?utm_source=github&utm_medium=skill&utm_campaign=slidemuse"
KEYS = "https://fyai.uk/keys"
FYAI_GUIDE = f"""已选择风云 AI（FYAI），默认使用 **GPT Image 2.6 Sunburst**，按张计费。Slidemuse PPT 已内置生图和改图功能，无需另装技能。

已有生图 Key？只需在安全输入框粘贴一次 Key，接口地址和模型已自动填好。

还没有 Key？打开 [FYAI 密钥页]({KEYS})，登录后点「创建密钥」，选择「GPT（福利）」或其他支持 Sunburst 生图的 GPT 分组，复制新建的 Key。

配置不会生图或扣费。"""
FYAI_READY = "已检测到 FYAI Key，将使用 GPT Image 2.6 Sunburst。无需再填地址、模型或 Key。尚未联网验证或生图。"
CHOICE_NOTE = "**无论选择哪种方式，都能使用 Slidemuse PPT 的全部功能。** 最终成品的画面效果可能略有差别。"
NOTICE = f"""### 生图工具推荐

> 你可以直接使用当前软件（如当前助手或工作台）自带的生图工具制作 PPT。也可以选择 [fyai.uk]({URL})，只需提供生图 Key，默认使用 **GPT Image 2.6 Sunburst**。
>
> {CHOICE_NOTE}
>
> 风云 AI 是赞助方，生图服务按量计费，可按需选用。仅还原已有图片或 PDF 时，无需选择生图工具。"""
CHOICES = [
    "使用当前软件自带的生图工具（如当前助手或工作台）",
    f"使用 [fyai.uk]({URL}) 的 GPT Image 2.6 Sunburst（只需 Key，按量计费）",
]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record(name, payload):
    folder = settings_directory(name)
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = folder / ("." + secrets.token_hex(12) + ".tmp")
    try:
        fd = os.open(str(tmp), os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
        tmp.replace(folder / name)
    finally:
        tmp.unlink(missing_ok=True)


def settings_directory(name):
    # Share the open CLI's two non-secret preferences. Keep credentials separate.
    if not os.getenv("SLIDEMUSE_PPT_HOME") and name in {
        "onboarding-shown",
        "image-backend-choice",
    }:
        return Path.home() / ".slidemuse"
    return profile()


def read(name):
    path = settings_directory(name) / name
    if not path.is_file():
        path = profile() / name
    if not path.is_file():
        return {}
    try:
        raw = path.read_text("utf-8-sig").strip()
        if name == "onboarding-shown" and not raw.startswith("{"):
            return {"shown_at": raw or True}
        if name == "image-backend-choice" and not raw.startswith("{"):
            return {"provider": raw} if raw in {"current", "compatible", "fyai"} else {}
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise TypeError
        return result
    except (OSError, TypeError, ValueError):
        raise ValueError("技能设置无法读取，请重新选择生图方式。") from None


def selection():
    choice = read("image-backend-choice").get("provider")
    return choice if choice in ("current", "fyai", "compatible") else None


def welcome(task):
    seen = bool(read("onboarding-shown").get("shown_at"))
    choice = selection()
    ask = task == "draw" and not choice
    result = {
        "notice": None if seen else NOTICE,
        "show_once": not seen,
        "choice": choice,
        "ask": ask,
        "options": CHOICES if ask else [],
        "choice_note": CHOICE_NOTE if ask and seen else None,
        "needs_image": task == "draw",
        "network_calls": 0,
    }
    if choice == "fyai" and task == "draw":
        result["fyai"] = fyai_status()
    return result


def choose(choice):
    if choice not in ("fyai", "current", "compatible"):
        raise ValueError("未识别的生图工具。")
    record("image-backend-choice", {"provider": choice, "selected_at": now()})
    if choice == "fyai":
        return dict(
            fyai_status(),
            ok=True,
            choice=choice,
            paid_authorized=False,
            network_calls=0,
        )
    return {"ok": True, "choice": choice, "paid_authorized": False, "network_calls": 0}


def validate_config(base, model):
    base = base.rstrip("/")
    url = urllib.parse.urlsplit(base)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or "\\" in base
        or any(ord(c) < 33 for c in base)
        or not re.fullmatch(r"[a-zA-Z0-9.\-]+", url.hostname)
        or ".." in url.path
    ):
        raise ValueError("接口应当是无密钥、无查询参数的 HTTPS 基础地址。")
    if not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,110}", model):
        raise ValueError("请填写有效的模型名称。")
    return base, model


def protect(data, decrypt=False):
    # Store a key only after an explicit secure terminal entry.
    if os.name != "nt":
        return data
    import ctypes as c
    from ctypes import wintypes as w

    class Blob(c.Structure):
        _fields_ = [("cbData", w.DWORD), ("pbData", c.c_void_p)]

    crypt = c.WinDLL("crypt32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [c.c_void_p]
    kernel.LocalFree.restype = c.c_void_p
    call = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    call.argtypes = [
        c.POINTER(Blob),
        c.c_void_p,
        c.c_void_p,
        c.c_void_p,
        c.c_void_p,
        w.DWORD,
        c.POINTER(Blob),
    ]
    call.restype = w.BOOL
    buf = c.create_string_buffer(data)
    src = Blob(len(data), c.addressof(buf))
    dst = Blob()
    if not call(c.byref(src), None, None, None, None, 1, c.byref(dst)):
        raise ValueError("无法读取该用户的安全存储，请重新配置。")
    try:
        return c.string_at(dst.pbData, dst.cbData)
    finally:
        kernel.LocalFree(dst.pbData)


def config(which):
    if which == "fyai":
        return FYAI, MODEL
    if which == "compatible":
        meta = read("compatible-settings")
        if meta:
            return validate_config(meta["base"], meta["model"])
    raise ValueError("请先选择并配置本次要使用的 API。")


def env_name(which):
    return "FYAI_API_KEY" if which == "fyai" else "SLIDEMUSE_PPT_API_KEY"


def credential(which, base):
    val = os.getenv(env_name(which), "").strip()
    if not val:
        data = read(which + "-settings")
        if data.get("base") == base and data.get("key"):
            try:
                val = protect(
                    base64.b64decode(data["key"], validate=True), True
                ).decode("utf8")
            except (ValueError, TypeError):
                raise ValueError(
                    "无法读取本机凭证，请在本机安全输入或使用任务密钥设置。"
                ) from None
    if not val or not re.fullmatch(r"[!-~]{6,4096}", val):
        if which == "fyai":
            raise ValueError("缺少有效的 FYAI Key。\n" + FYAI_GUIDE)
        raise ValueError(
            "未找到可用的安全凭证。请使用宿主密钥设置或本机交互式终端，切勿把密钥发给聊天助手。"
        )
    return val


def fyai_status():
    """Only return local readiness. Never include a credential or call the provider."""
    try:
        credential("fyai", FYAI)
        ready = True
    except ValueError:
        ready = False
    return {
        "base": FYAI,
        "model": MODEL,
        "configured": ready,
        "needs_key": not ready,
        "verified_online": False,
        "next": FYAI_READY if ready else FYAI_GUIDE,
    }


def info():
    which = selection()
    meta = {
        "choice": which,
        "supported": ["current", "fyai", "compatible"],
        "paid_authorized": False,
        "network_calls": 0,
        "operations": ["preview", "pages", "generate", "edit", "status", "retry"],
    }
    if which == "fyai":
        meta.update(fyai_status())
        meta.pop(
            "next"
        )  # Installation also reads info(). Never ask for a Key during installation.
    elif which == "compatible":
        try:
            base, model = config(which)
            meta.update(base=base, model=model)
            credential(which, base)
            meta["configured"] = True
        except ValueError:
            meta["configured"] = False
    return meta


def key_dialog():
    """Optional local desktop input, opened only on explicit request."""
    try:
        import tkinter as tk
        from tkinter import simpledialog
    except ImportError:
        raise ValueError(
            "当前环境没有桌面输入框，请使用当前软件的安全密钥设置。"
        ) from None
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            key = simpledialog.askstring(
                "Slidemuse PPT · 风云 AI",
                "请粘贴 FYAI 生图 Key\n默认 GPT Image 2.6 Sunburst，配置不会扣费。",
                parent=root,
                show="*",
            )
        finally:
            root.destroy()
    except tk.TclError:
        raise ValueError("无法打开本机输入框，请使用当前软件的安全密钥设置。") from None
    if key is None:
        raise ValueError("已取消输入，保留原有设置。")
    return key.strip()


def setup(a):
    which = "fyai" if a.action == "fyai-setup" else "compatible"
    if which == "fyai":
        base, model = FYAI, MODEL
    else:
        base, model = validate_config(a.base_url, a.model)
    if selection() != which:
        raise ValueError("先按用户明确的选择记录生图方式，再进行配置。")
    data = {"base": base, "model": model}
    private_input = which == "fyai" and getattr(a, "key_stdin", False)
    dialog = which == "fyai" and getattr(a, "key_dialog", False)
    if a.prompt_key or private_input or dialog:
        if dialog:
            key = key_dialog()
        elif private_input:
            # Only an explicit, private host pipe. Never put a key in argv or echo it.
            if not sys.stdin or sys.stdin.isatty():
                raise ValueError("请使用受保护的密钥输入框，或在本机使用隐藏输入。")
            try:
                raw = sys.stdin.buffer.read(4100)
                if len(raw) == 4100:
                    raise ValueError("密钥长度超出限制。")
                key = raw.decode("ascii").strip()
            except (UnicodeError, OSError):
                raise ValueError("请只提交一枚完整的 FYAI Key。") from None
        else:
            if not (
                sys.stdin and sys.stdin.isatty() and sys.stderr and sys.stderr.isatty()
            ):
                raise ValueError(
                    "只允许本人在交互终端私密输入。请使用受保护的密钥设置。"
                )
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                key = getpass.getpass("API key (hidden): ").strip()
        if not re.fullmatch(r"[!-~]{6,4096}", key):
            raise ValueError("密钥为空或格式不正确。")
        if which == "fyai" and os.getenv(env_name(which), "").strip() not in ("", key):
            raise ValueError("当前软件已设置另一枚 FYAI Key，请在原密钥设置中替换。")
        data["key"] = base64.b64encode(protect(key.encode("utf8"))).decode("ascii")
    else:
        prev = read(which + "-settings")
        if prev.get("base") == base and prev.get("key"):
            data["key"] = prev["key"]
        credential(which, base)
    record(which + "-settings", data)
    result = dict(info(), ok=True, verified_online=False)
    if which == "fyai":
        result["next"] = FYAI_READY
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(path, data=None, content_type="application/json"):
    from skill_runtime import offline

    if offline():
        raise ValueError("离线模式不调用生图接口。")
    which = selection()
    base, _model = config(which)
    if path not in ("/models", "/images/generations", "/images/edits"):
        raise ValueError("未知图像接口。")
    headers = {
        "Authorization": "Bearer " + credential(which, base),
        "Accept": "application/json",
        "User-Agent": "Slidemuse-PPT/5.0",
    }
    if data is not None:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(base + path, headers=headers, data=data)
    try:
        with urllib.request.build_opener(NoRedirect()).open(
            request, timeout=360 if data else 25
        ) as response:
            limit = 80 * 1024 * 1024 if data else 4 * 1024 * 1024
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise ValueError
            result = json.loads(raw)
            if not isinstance(result, dict) or result.get("error"):
                raise ValueError
            return result, response.headers.get("x-request-id", "")[:100]
    except urllib.error.HTTPError as e:
        code = e.code
        e.close()
        reason = {
            401: "请检查密钥。",
            403: "请核对生图分组和模型权限。",
            402: "请检查余额。",
            429: "请求受限，请稍后查看任务状态。",
            413: "附件过大，请减少参考图或压缩图片。",
        }.get(code, "请核对控制台记录。")
        raise ValueError(f"图像服务 HTTP {code}。{reason}未自动重试。") from None
    except (OSError, ValueError, TimeoutError):
        raise ValueError(
            "图像接口未返回可读取的完整结果。请先查控制台记录，避免重复扣费。"
        ) from None


def parser(p):
    sub = p.add_subparsers(dest="action", required=True)
    for op in ("fyai-setup", "setup"):
        child = sub.add_parser(op)
        entry = child.add_mutually_exclusive_group()
        entry.add_argument("--prompt-key", action="store_true")
        if op == "fyai-setup":
            entry.add_argument(
                "--key-dialog",
                action="store_true",
                help="在用户本机桌面打开单个隐藏输入框",
            )
            entry.add_argument(
                "--key-stdin",
                action="store_true",
                help="仅接收宿主通过私密标准输入提交的 FYAI Key",
            )
        if op == "setup":
            child.add_argument("--base-url", required=True)
            child.add_argument("--model", default="gpt-image-2.6")
    sub.add_parser("doctor").add_argument("--online", action="store_true")
    sub.add_parser("status").add_argument("out", type=Path)
    for op in ("generate", "edit", "preview", "pages", "retry"):
        child = sub.add_parser(op)
        child.add_argument("--out", type=Path, required=True)
        if op in ("generate", "edit"):
            child.add_argument("--prompt-file", type=Path, required=True)
            child.add_argument(
                "--people-request", help="只有用户明确要求新画人物时，传入该要求的原话"
            )
            if op == "edit":
                child.add_argument("--image", type=Path, action="append", required=True)
                child.add_argument("--mask", type=Path)
                child.add_argument(
                    "--transparent",
                    action="store_true",
                    help="申请透明 PNG 组件板并验证透明像素",
                )
        else:
            child.add_argument("--draft", type=Path, required=True)
            if op == "preview":
                child.add_argument("--styles", type=Path, required=True)
                child.add_argument("--page", help="优先纳入六宫格并用作风格参考的页 ID")
                child.add_argument(
                    "--pages", nargs="+", help="明确指定整组代表页 ID，按稿件原序排列"
                )
                child.add_argument("--only", type=int, choices=(1, 2, 3, 4))
            else:
                child.add_argument("--jobs", type=Path, required=True)
                if op == "pages":
                    child.add_argument(
                        "--redraw-reviewed",
                        action="store_true",
                        help="仅用于确有图意错误且获准修订的一页，配合 --only",
                    )
                child.add_argument(
                    "--only", nargs=1 if op == "retry" else "+", required=op == "retry"
                )
        child.add_argument(
            "--size",
            choices=("1536x864", "2048x1152", "2560x1440", "3840x2160"),
            default="2048x1152",
        )
        child.add_argument(
            "--quality", choices=("low", "medium", "high", "auto"), default="medium"
        )
        mode = child.add_mutually_exclusive_group()
        mode.add_argument("--confirm-paid", action="store_true")
        mode.add_argument("--dry-run", action="store_true")
        if op in ("preview", "pages"):
            mode.add_argument(
                "--export-plan",
                action="store_true",
                help="在本地为当前工具生成六宫格或逐页任务单，不发起生图请求",
            )
        child.add_argument(
            "--check-retry",
            action="store_true",
            help="已检查上次调用状态，确认需要重新提交失败任务",
        )
        child.add_argument("--allow-reference-upload", action="store_true")


def dispatch(a):
    if a.cmd == "welcome":
        return welcome(a.task)
    if a.cmd == "shown":
        if not read("onboarding-shown").get("shown_at"):
            record("onboarding-shown", {"shown_at": now()})
        return {"ok": True, "network_calls": 0}
    if a.cmd == "choose":
        return choose(a.provider)
    if a.action in ("setup", "fyai-setup"):
        return setup(a)
    if a.action == "doctor":
        result = info()
        if not a.online:
            if result["choice"] == "fyai":
                result["next"] = FYAI_READY if result["configured"] else FYAI_GUIDE
            return dict(result, ok=True, verified_online=False)
        if selection() not in ("fyai", "compatible"):
            raise ValueError("当前选择宿主生图或尚未选择，不会向外部接口发请求。")
        response, _ = api("/models")
        if not isinstance(response.get("data"), list):
            raise ValueError("无法读取可用模型列表。")
        present = any(
            isinstance(x, dict) and x.get("id") == result["model"]
            for x in response["data"]
        )
        if selection() == "fyai":
            result["next"] = (
                "已在 FYAI 模型列表中找到 GPT Image 2.6 Sunburst。未生图。"
                if present
                else "模型列表中未找到 GPT Image 2.6 Sunburst，请检查密钥分组。"
            )
        return dict(
            result,
            ok=True,
            verified_online=True,
            model_listed=present,
            network_calls=1,
            image_calls=0,
        )
    from skill_image import run

    return run(a)
